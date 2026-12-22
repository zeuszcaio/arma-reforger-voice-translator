# -*- coding: utf-8 -*-
"""
Translator icon next to the Windows clock (system tray).

Right click: Show window / Turn overlay on-off / Settings / Technical info / Quit translator.
Double click: shows the window.
Built only with Windows itself (ctypes), nothing to install.
"""

import ctypes
import os
import threading
from ctypes import wintypes

user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32
kernel32 = ctypes.windll.kernel32

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

WM_DESTROY, WM_CLOSE, WM_NULL = 0x0002, 0x0010, 0x0000
WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0203, 0x0205
NIN_BALLOONUSERCLICK = 0x0405
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 16
TPM_RIGHTBUTTON, TPM_RETURNCMD = 0x0002, 0x0100
MF_STRING, MF_SEPARATOR = 0x0, 0x800
IDI_APPLICATION = 32512


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON)]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.CreateWindowExW.restype = wintypes.HWND
user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadIconW.restype = wintypes.HICON
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wintypes.HWND, ctypes.c_void_p]
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.argtypes = [wintypes.HWND]
shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.LoadImageW.restype = wintypes.HANDLE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

from paths import DEFAULTS_DIR
from ui_text import t
from winutil import TRAY_CLASS, WM_SHOW_WINDOW

# (code, text key in ui_text.py, action). The text is translated when the menu opens.
OPTIONS = [(1, "tray_show", "show"), (2, "tray_toggle", "toggle"),
           (4, "tray_settings", "settings"), (5, "tray_log", "log"),
           (6, "tray_check", "check"), (7, "tray_folder", "folder"),
           (None, None, None), (3, "tray_quit", "quit")]


class Tray(threading.Thread):
    def __init__(self, screen_queue, tip="Reforger Voice Translator", toggle_key="Ctrl+F8"):
        super().__init__(daemon=True, name="Tray")
        self.toggle_key = toggle_key
        self.waiting = None          # balloon asked for before the icon existed
        self.taskbar_created = 0
        self.screen_queue = screen_queue
        self.tip = tip
        self.hwnd = None
        self.ready = False
        self._proc = WNDPROC(self._wndproc)    # keep the reference (otherwise Python frees it)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY:
            if lparam in (WM_LBUTTONDBLCLK, NIN_BALLOONUSERCLICK):
                self.screen_queue.put(("tray", "show"))
            elif lparam == WM_RBUTTONUP:
                self._menu(hwnd)
            return 0
        if msg == WM_SHOW_WINDOW:            # the program was opened again: show this one
            self.screen_queue.put(("tray", "show"))
            return 0
        if msg and msg == self.taskbar_created:      # Windows Explorer restarted: the icon is gone
            self._add_icon()
            return 0
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            self._remove_icon()
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _menu(self, hwnd):
        menu = user32.CreatePopupMenu()
        for code, text, action in OPTIONS:
            if code is None:
                user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            else:
                user32.AppendMenuW(menu, MF_STRING, code, t(text) + (f" ({self.toggle_key})" if action == "toggle" else ""))
        pos = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pos))
        user32.SetForegroundWindow(hwnd)     # needed so the menu closes when clicking outside
        choice = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD,
                                       pos.x, pos.y, 0, hwnd, None)
        user32.PostMessageW(hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)
        for code, _, action in OPTIONS:
            if code and code == choice:
                self.screen_queue.put(("tray", action))

    def _data(self):
        d = NOTIFYICONDATAW()
        d.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        d.hWnd = self.hwnd
        d.uID = 1
        return d

    def _remove_icon(self):
        if self.hwnd:
            d = self._data()
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(d))

    def _add_icon(self):
        path = os.path.join(DEFAULTS_DIR, "assets", "icon.ico")
        icon = user32.LoadImageW(None, path, 1, user32.GetSystemMetrics(49), user32.GetSystemMetrics(50), 0x10)
        d = self._data()
        d.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        d.uCallbackMessage = WM_TRAY
        d.hIcon = icon or user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
        d.szTip = self.tip[:127]
        if shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(d)):
            print("[tray] icon created next to the clock")
            self.ready = True
        else:
            print("[tray] could not create the icon next to the clock")

    def notify(self, text):
        """Windows notification coming from the icon."""
        if not self.ready:
            self.waiting = text
            return
        d = self._data()
        d.uFlags = NIF_INFO
        d.szInfo = text[:255]
        d.szInfoTitle = t("app")[:63]
        d.dwInfoFlags = 0x10          # no sound
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(d))

    def run(self):
        inst = kernel32.GetModuleHandleW(None)
        wclass = WNDCLASSW()
        wclass.lpfnWndProc = self._proc
        wclass.hInstance = inst
        wclass.lpszClassName = TRAY_CLASS
        user32.RegisterClassW(ctypes.byref(wclass))
        self.hwnd = user32.CreateWindowExW(0, wclass.lpszClassName, "Reforger Voice Translator", 0,
                                           0, 0, 0, 0, None, None, inst, None)
        self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._add_icon()
        if self.waiting:
            self.notify(self.waiting)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def close(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
