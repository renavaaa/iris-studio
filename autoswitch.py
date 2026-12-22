"""Deteksi proses aktif + aturan auto-switch profil.

Tanpa dependensi tambahan: memakai Win32 lewat ctypes (GetForegroundWindow →
GetWindowThreadProcessId → OpenProcess → QueryFullProcessImageNameW).

Aturan disimpan sebagai JSON kecil di samping aplikasi:

    {
      "enabled": true,
      "default_profile": "" ,          # nama file di folder profil/, "" = jangan apa-apa
      "rules": [
        {"exe": "aces.exe", "profile": "fps.json", "note": "Apex Legends"}
      ]
    }

Pencocokan: nama exe persis (case-insensitive) ATAU path lengkap mengandung
pola (kalau polanya memuat "\\" atau "/").
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAX_PATH = 32768

_user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None

if _kernel32:
    _kernel32.OpenProcess.restype = wt.HANDLE
    _kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]


def app_dir() -> str:
    """Folder tempat file konfigurasi pengguna disimpan.

    Saat dibungkus PyInstaller, sys.executable ada di dist/, sedangkan modul
    berada di folder temp yang hilang setelah keluar — jadi konfigurasi harus
    ikut exe-nya.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def profiles_dir() -> str:
    d = os.path.join(app_dir(), "profil")
    os.makedirs(d, exist_ok=True)
    return d


def rules_path() -> str:
    return os.path.join(app_dir(), "autoswitch.json")


def list_profiles() -> list[str]:
    d = profiles_dir()
    try:
        return sorted(f for f in os.listdir(d) if f.lower().endswith(".json"))
    except OSError:
        return []


# ---------------------------------------------------------------- foreground
@dataclass
class Foreground:
    pid: int = 0
    exe: str = ""
    path: str = ""

    @property
    def key(self) -> str:
        return f"{self.pid}:{self.path}".lower()


def foreground_window() -> Foreground:
    """Proses pemilik jendela aktif. Mengembalikan Foreground kosong kalau gagal."""
    if _user32 is None:
        return Foreground()
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return Foreground()
    pid = wt.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return Foreground()
    h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h:
        return Foreground()
    try:
        buf = ctypes.create_unicode_buffer(MAX_PATH)
        size = wt.DWORD(MAX_PATH)
        if not _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return Foreground(pid=pid.value)
        path = buf.value
        return Foreground(pid=pid.value, exe=os.path.basename(path).lower(), path=path)
    finally:
        _kernel32.CloseHandle(h)


# ---------------------------------------------------------------- rules
@dataclass
class Rule:
    exe: str = ""
    profile: str = ""
    note: str = ""

    def matches(self, fg: Foreground) -> bool:
        pat = (self.exe or "").strip().lower()
        if not pat:
            return False
        if "\\" in pat or "/" in pat:
            return pat.replace("/", "\\") in (fg.path or "").lower()
        return pat == fg.exe


@dataclass
class RuleSet:
    enabled: bool = False
    default_profile: str = ""
    rules: list[Rule] = field(default_factory=list)

    def match(self, fg: Foreground) -> Optional[str]:
        for r in self.rules:
            if r.matches(fg) and r.profile:
                return r.profile
        return None

    def to_json(self) -> dict:
        return {
            "enabled": self.enabled,
            "default_profile": self.default_profile,
            "rules": [asdict(r) for r in self.rules],
        }

    @classmethod
    def load(cls, path: Optional[str] = None) -> "RuleSet":
        p = path or rules_path()
        try:
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return cls()
        rules = []
        for item in data.get("rules", []):
            if isinstance(item, dict) and item.get("exe"):
                rules.append(Rule(str(item.get("exe", "")),
                                  str(item.get("profile", "")),
                                  str(item.get("note", ""))))
        return cls(bool(data.get("enabled")), str(data.get("default_profile", "")), rules)

    def save(self, path: Optional[str] = None) -> None:
        p = path or rules_path()
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.to_json(), fh, indent=2, ensure_ascii=False)
        os.replace(tmp, p)


# ---------------------------------------------------------------- watcher
class Watcher(threading.Thread):
    """Pantau jendela aktif; panggil on_switch(nama_file_profil) saat berubah.

    on_switch dijalankan di thread ini — pemanggil bertanggung jawab
    mengantrikan pekerjaan ke UI/HID dengan aman.
    """

    def __init__(self, ruleset: RuleSet, on_switch: Callable[[str], None],
                 on_tick: Optional[Callable[[Foreground], None]] = None,
                 interval: float = 1.0):
        super().__init__(name="iris-autoswitch", daemon=True)
        self.ruleset = ruleset
        self.on_switch = on_switch
        self.on_tick = on_tick
        self.interval = interval
        self._stop = threading.Event()
        self._last_applied = ""
        self._last_key = ""
        self.last_fg = Foreground()
        self.last_note = ""

    def stop(self):
        self._stop.set()

    def reset(self):
        """Paksa evaluasi ulang (mis. setelah aturan diubah)."""
        self._last_applied = ""
        self._last_key = ""

    def run(self):
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001
                self.last_note = f"error: {exc}"
            self._stop.wait(self.interval)

    def tick(self):
        fg = foreground_window()
        self.last_fg = fg
        if self.on_tick:
            self.on_tick(fg)
        if not self.ruleset.enabled:
            return
        # hanya evaluasi saat jendela aktif benar-benar berganti
        if fg.key == self._last_key:
            return
        self._last_key = fg.key

        target = self.ruleset.match(fg)
        if target is None:
            target = self.ruleset.default_profile
            if not target:
                self.last_note = f"tidak ada aturan untuk {fg.exe or 'jendela ini'}"
                return
        elif target == self._last_applied:
            self.last_note = f"profil {target} sudah aktif"
            return

        if target == self._last_applied:
            return
        self._last_applied = target
        self.last_note = f"menerapkan {target} untuk {fg.exe}"
        self.on_switch(target)
