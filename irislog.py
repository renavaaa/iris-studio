"""Log sederhana yang berputar (rotating) untuk IRIS Studio.

Tanpa dependensi: satu file teks di samping aplikasi (`iris.log`), diputar
sendiri kalau melewati batas ukuran, dengan satu cadangan (`iris.log.1`).

Dipakai terutama untuk jalur tulis ke mouse: firmware 1.0.13 kadang tidak
membalas pada percobaan pertama, dan tanpa catatan "perintah apa, berapa kali,
berhasil atau gagal" satu laporan bug hanya bisa ditebak. Kesalahan baca juga
dicatat; pembacaan yang berhasil TIDAK dicatat supaya file tidak dipenuhi
polling baterai tiap 5 detik.

Kalau folder aplikasi tidak bisa ditulis (mis. dipasang di Program Files),
log pindah ke %LOCALAPPDATA%\\IRIS Studio\\.
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

MAX_BYTES = 200_000
NAME = "iris.log"

_lock = threading.Lock()
_path: str | None = None
_ready = False
_error = ""


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _candidates() -> list[str]:
    here = os.path.join(app_dir(), NAME)
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return [here, os.path.join(base, "IRIS Studio", NAME)]


def setup(path: str | None = None) -> str:
    """Tentukan lokasi log dan putar file kalau sudah besar. Aman dipanggil
    berkali-kali."""
    global _path, _ready, _error
    with _lock:
        if _ready and _path:
            return _path
        for cand in ([path] if path else _candidates()):
            try:
                os.makedirs(os.path.dirname(os.path.abspath(cand)), exist_ok=True)
                _rotate(cand)
                with open(cand, "a", encoding="utf-8"):
                    pass
                _path = cand
                _ready = True
                return cand
            except OSError as exc:
                _error = str(exc)
        _path = None
        _ready = True
        return ""


def _rotate(path: str) -> None:
    try:
        if os.path.getsize(path) <= MAX_BYTES:
            return
    except OSError:
        return
    old = path + ".1"
    try:
        if os.path.exists(old):
            os.remove(old)
        os.replace(path, old)
    except OSError:
        pass


def path() -> str:
    return _path or ""


def log(msg: str) -> None:
    """Tulis satu baris berwaktu. Tidak pernah melempar exception."""
    p = _path or setup()
    if not p:
        return
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n"
    try:
        with _lock:
            if os.path.getsize(p) > MAX_BYTES:
                _rotate(p)
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(line)
    except (OSError, ValueError):
        pass
