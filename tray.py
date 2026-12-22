"""Tray icon Windows tanpa dependensi (ctypes + Shell_NotifyIconW).

Dipakai supaya IRIS Studio bisa ditutup ke tray dan auto-switch tetap jalan.
Semua callback dipanggil dari thread message-loop milik tray, jadi pemanggil
harus mengantrikan pekerjaan ke UI (aplikasi ini memakai _UI_Q).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
from typing import Callable, Optional

WM_USER = 0x0400
WM_TRAY = WM_USER + 20
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_QUIT = 0x0012

NIM_ADD = 0x00
NIM_MODIFY = 0x01
NIM_DELETE = 0x02
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
NIF_INFO = 0x10
NIIF_INFO = 0x01

MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
MF_CHECKED = 0x0008
MF_UNCHECKED = 0x0000
TPM_RIGHTBUTTON = 0x0002
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100

IDI_APPLICATION = 32512
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040

CS_VREDRAW = 0x0001
CS_HREDRAW = 0x0002
WS_OVERLAPPED = 0x00000000

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HICON),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wt.HICON),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.CreateWindowExW.restype = wt.HWND
user32.CreatePopupMenu.restype = wt.HANDLE
user32.LoadIconW.restype = wt.HICON
user32.LoadImageW.restype = wt.HANDLE
shell32.Shell_NotifyIconW.restype = wt.BOOL


class TrayIcon:
    """Ikon tray dengan menu klik kanan.

    menu: list of (id, label, checked) — label "-" berarti separator.
    """

    def __init__(self, tip: str, on_left_click: Optional[Callable[[], None]] = None,
                 on_menu: Optional[Callable[[int], None]] = None,
                 menu: Optional[Callable[[], list]] = None,
                 icon_path: Optional[str] = None):
        self.tip = tip[:119]
        self.on_left_click = on_left_click
        self.on_menu = on_menu
        self.menu_provider = menu
        self.icon_path = icon_path
        self.hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._nid = None
        self._wndproc = WNDPROC(self._wnd_proc)   # simpan referensi!
        self.error = ""

    # ---------------- lifecycle ----------------
    def start(self, timeout: float = 3.0) -> bool:
        self._thread = threading.Thread(target=self._run, name="iris-tray", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.hwnd is not None

    def stop(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    # ---------------- internals ----------------
    def _icon(self):
        if self.icon_path and os.path.exists(self.icon_path):
            h = user32.LoadImageW(None, self.icon_path, IMAGE_ICON, 0, 0,
                                  LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if h:
                return h
        return user32.LoadIconW(None, wt.LPCWSTR(IDI_APPLICATION))

    def _run(self):
        try:
            hinst = kernel32.GetModuleHandleW(None)
            cls = "IrisStudioTrayWnd"
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.style = CS_HREDRAW | CS_VREDRAW
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = cls
            if not user32.RegisterClassExW(ctypes.byref(wc)):
                err = ctypes.get_last_error()
                if err not in (1410,):      # 1410 = class already exists
                    self.error = f"RegisterClassEx gagal ({err})"
                    self._ready.set()
                    return
            hwnd = user32.CreateWindowExW(0, cls, "IRIS Studio", WS_OVERLAPPED,
                                          0, 0, 0, 0, None, None, hinst, None)
            if not hwnd:
                self.error = f"CreateWindowEx gagal ({ctypes.get_last_error()})"
                self._ready.set()
                return
            self.hwnd = hwnd

            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAY
            nid.hIcon = self._icon()
            nid.szTip = self.tip
            if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
                self.error = "Shell_NotifyIcon(NIM_ADD) gagal"
                self._ready.set()
                return
            self._nid = nid
            self._ready.set()

            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:  # noqa: BLE001
            self.error = f"tray error: {exc}"
        finally:
            if self._nid is not None:
                try:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                except Exception:
                    pass
            self._nid = None
            self._ready.set()

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                ev = lparam & 0xFFFF
                if ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    if self.on_left_click:
                        self.on_left_click()
                    return 0
                if ev == WM_RBUTTONUP:
                    self._show_menu(hwnd)
                    return 0
            if msg == WM_COMMAND:
                if self.on_menu:
                    self.on_menu(wparam & 0xFFFF)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:  # noqa: BLE001
            pass
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _show_menu(self, hwnd):
        if not self.menu_provider:
            return
        items = self.menu_provider()
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        try:
            for item in items:
                if item[1] == "-":
                    user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                    continue
                mid, label = item[0], item[1]
                flags = MF_STRING
                if len(item) > 2:
                    flags |= MF_CHECKED if item[2] else MF_UNCHECKED
                user32.AppendMenuW(menu, flags, mid, label)
            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            # SetForegroundWindow wajib supaya menu langsung tertutup saat klik di luar
            user32.SetForegroundWindow(hwnd)
            cid = user32.TrackPopupMenu(
                menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                pt.x, pt.y, 0, hwnd, None)
            user32.PostMessageW(hwnd, 0x0000, 0, 0)  # WM_NULL
            if cid and self.on_menu:
                self.on_menu(cid)
        finally:
            user32.DestroyMenu(menu)

    def balloon(self, title: str, text: str):
        if self._nid is None:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_INFO
        nid.szInfo = text[:255]
        nid.szInfoTitle = title[:63]
        nid.dwInfoFlags = NIIF_INFO
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def set_tip(self, tip: str):
        """Ganti tooltip tanpa memasang ulang ikon.

        Status baterai berubah tiap ~30 detik; NIM_DELETE/NIM_ADD berulang
        membuat ikon berkedip di systray, NIM_MODIFY dengan NIF_TIP tidak.
        """
        self.tip = tip[:119]
        if self._nid is None:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_TIP
        nid.szTip = self.tip
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
