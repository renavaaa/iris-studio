"""Penjaga satu instance IRIS Studio.

Dua salinan aplikasi yang berjalan bersamaan berarti dua ikon tray, dua
pembaca tombol, dan dua penulis ke handle HID yang sama. Yang terlihat oleh
pengguna: pengaturan yang "kembali sendiri" karena salinan yang lain menulis
draf lamanya. Handle HID juga eksklusif, jadi salinan kedua biasanya gagal
terhubung dan hanya menampilkan "Tidak terdeteksi" — membingungkan.

Cara kerja: named mutex Win32 per sesi pengguna. Kalau mutex sudah ada,
instance kedua memanggil `find_window()` untuk memunculkan jendela yang sudah
jalan, lalu keluar.

Mutual exclusion berbasis mutex juga dipakai auto-switch? Tidak — dijaga di
sini saja, sekali di awal main().
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sys

MUTEX_NAME = "Local\\IrisStudioSingleInstance"
ERROR_ALREADY_EXISTS = 183

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
_user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None

if _kernel32:
    _kernel32.CreateMutexW.restype = wt.HANDLE
    _kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]

# Jendela Tk tidak punya class name yang mudah dicari; judulnya stabil dan
# sudah memuat nama perangkat, jadi itu yang dicari.
_TITLE_PREFIX = "IRIS Studio"

_handle: int | None = None


def acquire() -> bool:
    """True kalau instance ini yang boleh jalan. Handle disimpan di modul
    supaya mutex hidup selama proses (kalau di-GC, mutex dilepas)."""
    global _handle
    if _kernel32 is None:
        return True                      # bukan Windows: jangan menghalangi
    h = _kernel32.CreateMutexW(None, False, MUTEX_NAME)
    err = ctypes.get_last_error()
    if not h:
        return True                      # gagal membuat mutex: izinkan
    if err == ERROR_ALREADY_EXISTS:
        try:
            _kernel32.CloseHandle(h)
        except Exception:  # noqa: BLE001
            pass
        return False
    _handle = h
    return True


def release() -> None:
    global _handle
    if _handle and _kernel32:
        try:
            _kernel32.CloseHandle(_handle)
        except Exception:  # noqa: BLE001
            pass
    _handle = None


def find_window():
    """HWND jendela IRIS Studio yang sudah berjalan, atau None."""
    if _user32 is None:
        return None
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def enum_proc(hwnd, _lparam):
        n = _user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        _user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value.startswith(_TITLE_PREFIX) and _user32.IsWindowVisible(hwnd):
            found.append(hwnd)
            return False
        return True

    try:
        _user32.EnumWindows(enum_proc, 0)
    except Exception:  # noqa: BLE001
        return None
    return found[0] if found else None


def focus_existing() -> bool:
    """Munculkan jendela instance yang sudah jalan. True kalau berhasil."""
    if _user32 is None:
        return False
    hwnd = find_window()
    if not hwnd:
        return False
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, 9)         # SW_RESTORE
        _user32.ShowWindow(hwnd, 5)             # SW_SHOW
        _user32.SetForegroundWindow(hwnd)
        return True
    except Exception:  # noqa: BLE001
        return False
