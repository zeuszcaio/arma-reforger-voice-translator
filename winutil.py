# -*- coding: utf-8 -*-
"""
Small helpers that talk to Windows itself (ctypes, nothing to install).
Outside Windows every function does nothing, so the code can be tested anywhere.

None of this touches the game: it reads the list of running programs, the same one
the Task Manager shows.
"""

import ctypes
import sys
import uuid

WINDOWS = sys.platform == "win32"
if WINDOWS:
    from ctypes import wintypes

MUTEX_NAME = "ReforgerVoiceTranslator_running"
TRAY_CLASS = "ReforgerVoiceTranslatorTray"
WM_SHOW_WINDOW = 0x8000 + 2          # sent to the translator that is already open
_mutex = None


def set_dpi_aware():
    """Sharp text on screens with 125%, 150%... scaling."""
    if not WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def set_app_id():
    """Own icon in the taskbar (instead of Python's)."""
    if WINDOWS:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("zeuszcaio.ReforgerVoiceTranslator")
        except Exception:
            pass


def only_instance():
    """True if no other translator is open. (Two at once would use the free quota twice.)"""
    global _mutex
    if not WINDOWS:
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if handle and ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False
    _mutex = handle                  # kept open until the program ends
    return True


def show_other_instance():
    """Asks the translator that is already open to show its window."""
    if not WINDOWS:
        return False
    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    hwnd = user32.FindWindowW(TRAY_CLASS, None)
    if hwnd:
        user32.AllowSetForegroundWindow(-1)
        user32.PostMessageW(hwnd, WM_SHOW_WINDOW, 0, 0)
    return bool(hwnd)


def running_programs():
    """Names (lowercase) of the running programs, or None if Windows didn't answer."""
    if not WINDOWS:
        return None

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        names = set()
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            names.add(entry.szExeFile.lower())
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return names or None
    finally:
        kernel32.CloseHandle(snapshot)


def exclusive_fullscreen():
    """True if a game is in exclusive fullscreen: nothing can be drawn on top of it."""
    if not WINDOWS:
        return False
    try:
        state = ctypes.c_int()
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
            return state.value == 3      # QUNS_RUNNING_D3D_FULL_SCREEN
    except Exception:
        pass
    return False


def virtual_screen(root):
    """(x, y, width, height) of all monitors together."""
    if WINDOWS:
        m = ctypes.windll.user32.GetSystemMetrics
        area = m(76), m(77), m(78), m(79)
        if area[2] > 0 and area[3] > 0:
            return area
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def dark_title_bar(window):
    """Dark title bar (Windows 10 2004+) in the program's own color (Windows 11)."""
    if not WINDOWS:
        return
    try:
        window.update_idletasks()
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        user32.GetParent.restype = wintypes.HWND
        user32.GetParent.argtypes = [wintypes.HWND]
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD]
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        # 20 = dark mode, 35 = title bar color (0x00BBGGRR)
        for attribute, value in ((20, 1), (35, 0x00180B0A)):
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


def round_corners(hwnd):
    """Rounded corners for a window without borders (Windows 11; ignored on Windows 10)."""
    if not WINDOWS:
        return
    try:
        v = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


# ----------------------------------------------------------------------------
# Default sound output (to notice when the headset is plugged in or changed)
# ----------------------------------------------------------------------------

def _guid(text):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def default_output_id():
    """Identifier of the default Windows sound output, or None if there is none."""
    if not WINDOWS:
        return None
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    def call(obj, index, *args):
        """Calls method number `index` of a COM object."""
        table = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        kinds = [ctypes.c_void_p] + [type(a) if not isinstance(a, type(ctypes.byref(ctypes.c_int())))
                                     else ctypes.c_void_p for a in args]
        return ctypes.WINFUNCTYPE(ctypes.c_long, *kinds)(table[index])(obj, *args)

    ole32.CoInitializeEx(None, 0)
    enumerator, device, name = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if ole32.CoCreateInstance(ctypes.byref(_guid("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23,
                                  ctypes.byref(_guid("A95664D2-9614-4F35-A746-DE8DB63617E6")),
                                  ctypes.byref(enumerator)) != 0:
            return None
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint(eRender, eConsole)
        if call(enumerator, 4, ctypes.c_int(0), ctypes.c_int(0), ctypes.byref(device)) != 0:
            return None
        # IMMDevice::GetId
        if call(device, 5, ctypes.byref(name)) != 0:
            return None
        return ctypes.wstring_at(name.value)
    except Exception:
        return None
    finally:
        if name.value:
            ole32.CoTaskMemFree(name)
        for obj in (device, enumerator):
            if obj.value:
                call(obj, 2)             # Release
