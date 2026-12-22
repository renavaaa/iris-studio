"""Jalankan langkah macro di PC ini (pratinjau), memakai SendInput.

Berguna untuk memeriksa macro sebelum dipasang ke mouse — dan untuk memastikan
hasilnya sama dengan yang nanti dijalankan firmware.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
XBUTTON1 = 0x0001   # mundur
XBUTTON2 = 0x0002   # maju


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("union", _INPUTUNION)]


user32.SendInput.restype = wt.UINT
user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]

MOUSE_FLAGS = {
    ("Mouse Kiri", "down"): MOUSEEVENTF_LEFTDOWN,
    ("Mouse Kiri", "up"): MOUSEEVENTF_LEFTUP,
    ("Mouse Kanan", "down"): MOUSEEVENTF_RIGHTDOWN,
    ("Mouse Kanan", "up"): MOUSEEVENTF_RIGHTUP,
    ("Mouse Tengah", "down"): MOUSEEVENTF_MIDDLEDOWN,
    ("Mouse Tengah", "up"): MOUSEEVENTF_MIDDLEUP,
    ("Mouse Mundur", "down"): MOUSEEVENTF_XDOWN,
    ("Mouse Mundur", "up"): MOUSEEVENTF_XUP,
    ("Mouse Maju", "down"): MOUSEEVENTF_XDOWN,
    ("Mouse Maju", "up"): MOUSEEVENTF_XUP,
}
XBUTTON_FOR = {"Mouse Mundur": XBUTTON1, "Mouse Maju": XBUTTON2}


def _key_event(vk: int, up: bool) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0),
                              0 if up else 0x0001, 0, None)  # 0x0001 = EXTENDEDKEY
    if up:
        inp.union.ki.dwFlags |= KEYEVENTF_KEYUP
    return inp


def _mouse_event(name: str, up: bool) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_MOUSE
    flags = MOUSE_FLAGS[(name, "up" if up else "down")]
    data = XBUTTON_FOR.get(name, 0)
    inp.union.mi = MOUSEINPUT(0, 0, data, flags, 0, None)
    return inp


def run_steps_locally(steps: list[bytes], guard_ms: int = 1500) -> None:
    """Jalankan langkah 5-byte di mesin ini, di thread terpisah.

    Peringatan: ini benar-benar menekan tombol. Jendela IRIS Studio akan
    kehilangan fokus kalau macro menekan Alt+Tab, dsb.
    """
    def worker():
        deadline = time.time() + guard_ms / 1000.0 + 3.0
        for st in steps:
            if time.time() > deadline:
                break
            state, buf0, buf1 = st[0], st[1], st[2]
            delay = (st[3] << 8) | st[4]
            up = state == 2
            try:
                if buf0 == 0x00:
                    inp = _key_event(buf1, up)
                elif buf0 == 0x01:
                    name = {1: "Mouse Kiri", 2: "Mouse Kanan", 4: "Mouse Tengah",
                            8: "Mouse Mundur", 16: "Mouse Maju"}.get(buf1)
                    if name is None:
                        continue
                    inp = _mouse_event(name, up)
                else:
                    continue
                user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            except Exception:  # noqa: BLE001
                continue
            if delay:
                time.sleep(min(delay, 2000) / 1000.0)

    threading.Thread(target=worker, daemon=True).start()
