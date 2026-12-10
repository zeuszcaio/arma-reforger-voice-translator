# -*- coding: utf-8 -*-
"""
Stage 2: subtitle mini chat on top of the game.

- Borderless, translucent window, always on top (run the game in "borderless window").
- LOCKED mode: the mouse goes "through" the overlay and it never steals the game's focus.
- MOVE mode: you can drag the overlay and resize it (bottom corner).
- Global hotkeys (work while the game is open) via Windows RegisterHotKey.
- Shows up by itself when the game process is running.

None of this touches the game: it only reads the list of running programs and draws
a window of its own.
"""

import ctypes
import json
import os
import re
import subprocess
import threading
import time
import tkinter as tk
from ctypes import wintypes

user32 = ctypes.windll.user32

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000

_get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
_set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
_get_long.restype = ctypes.c_ssize_t
_get_long.argtypes = [wintypes.HWND, ctypes.c_int]
_set_long.restype = ctypes.c_ssize_t
_set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]


def is_yes(value):
    return (value or "").strip().lower() in ("yes", "y", "1", "true", "on", "sim", "s")


# ----------------------------------------------------------------------------
# Global hotkeys
# ----------------------------------------------------------------------------

def parse_hotkey(text):
    """'ctrl+f8' -> (modifiers, key_code)."""
    mods, vk = 0, None
    for part in text.lower().replace(" ", "").split("+"):
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part.startswith("f") and part[1:].isdigit():
            vk = 0x70 + int(part[1:]) - 1          # F1 = 0x70
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
    if vk is None:
        raise ValueError(f"invalid hotkey: {text}")
    return mods | MOD_NOREPEAT, vk


class Hotkeys(threading.Thread):
    """Listens for keyboard shortcuts across all of Windows and tells the window via the queue."""

    def __init__(self, hotkeys, screen_queue):
        super().__init__(daemon=True)
        self.hotkeys = hotkeys          # {"name": "ctrl+f8", ...}
        self.screen_queue = screen_queue

    def run(self):
        names = {}
        for i, (name, text) in enumerate(self.hotkeys.items(), start=1):
            try:
                mods, vk = parse_hotkey(text)
                if user32.RegisterHotKey(None, i, mods, vk):
                    names[i] = name
                    print(f"[hotkey] {text} ready ({name})")
                else:
                    self.screen_queue.put(("status", f"Hotkey {text} is already used by another program."))
            except ValueError as e:
                self.screen_queue.put(("status", str(e)))
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY and msg.wParam in names:
                self.screen_queue.put(("key", names[msg.wParam]))


# ----------------------------------------------------------------------------
# Game detection (only reads the list of running programs)
# ----------------------------------------------------------------------------

class GameWatcher(threading.Thread):
    def __init__(self, processes, screen_queue):
        super().__init__(daemon=True)
        self.processes = [p.strip().lower() for p in processes if p.strip()]
        self.screen_queue = screen_queue

    def game_running(self):
        try:
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                                 text=True, creationflags=0x08000000).stdout.lower()
        except Exception:
            return False
        return any(f'"{p}"' in out for p in self.processes)

    def run(self):
        state = None
        while True:
            running = self.game_running()
            if running != state:
                state = running
                self.screen_queue.put(("game", running))
            time.sleep(5)


# ----------------------------------------------------------------------------
# Language tags and game names
# ----------------------------------------------------------------------------

TAGS = {"english": "EN", "russian": "RU", "spanish": "ES", "german": "DE", "french": "FR",
        "polish": "PL", "czech": "CZ", "ukrainian": "UA", "italian": "IT", "dutch": "NL",
        "turkish": "TR", "portuguese": "PT", "chinese": "ZH", "japanese": "JA", "korean": "KO",
        "swedish": "SV", "finnish": "FI", "hungarian": "HU", "romanian": "RO", "greek": "EL",
        "arabic": "AR", "slovak": "SK", "danish": "DA", "norwegian": "NO", "serbian": "SR",
        "croatian": "HR", "bulgarian": "BG", "lithuanian": "LT", "latvian": "LV",
        "estonian": "ET", "hebrew": "HE", "persian": "FA", "hindi": "HI", "indonesian": "ID"}


def language_tag(language):
    language = (language or "").strip().lower()
    if not language or language == "?":
        return "??"
    return TAGS.get(language, language[:2].upper())


def load_names():
    """Builds a search pattern with all names from vocabulary.txt (the ones that start with
    an uppercase letter or a number: proper names, vehicles and weapons)."""
    try:
        import services
        names = [n for n in services.VOCAB.names if n[:1].isupper() or n[:1].isdigit()]
    except Exception:
        return None
    if not names:
        return None
    names.sort(key=len, reverse=True)
    return re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in names) + r")(?![\w-])")


# ----------------------------------------------------------------------------
# The overlay
# ----------------------------------------------------------------------------

class Overlay:
    def __init__(self, root, cfg, folder):
        c = cfg["overlay"]
        self.position_file = os.path.join(folder, "overlay_position.json")
        self.max_lines = c.getint("lines", 4)
        self.hide_after = c.getfloat("hide_after", 8.0)
        self.show_original = is_yes(c.get("show_original", "yes"))
        size = c.getint("font_size", 15)
        opacity = max(0.2, min(1.0, c.getfloat("opacity", 0.75)))

        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.opacity = opacity
        self.window.attributes("-alpha", 0.0)          # starts invisible
        self.window.configure(bg="#000000")

        self.window.geometry(self.read_position(root))

        self.banner = tk.Label(self.window, text="MOVE MODE: drag it. The bottom corner resizes. "
                                                 "Press the move hotkey again to lock.",
                               bg="#ffd866", fg="#000000", font=("Segoe UI", 9), anchor="w")
        self.text = tk.Text(self.window, wrap="word", bg="#000000", fg="#ffffff", bd=0,
                            highlightthickness=0, font=("Segoe UI", size, "bold"),
                            cursor="arrow", padx=8, pady=6)
        self.text.pack(fill="both", expand=True)
        self.text.tag_config("original", foreground="#aaaaaa", font=("Segoe UI", max(8, size - 5)))
        self.text.tag_config("translation", foreground="#ffffff")
        self.text.tag_config("partial", foreground="#ffd866")
        self.text.tag_config("flash", background="#3a6ea5", foreground="#ffffff")
        self.text.tag_config("language", foreground="#7fb3ff", font=("Segoe UI", max(8, size - 5), "bold"))
        self.text.tag_config("name", foreground="#8ee07a")
        self.text.tag_raise("name")
        self.names = load_names()
        self.text.tag_raise("flash")
        self.flashing = None
        self.flash_ms = int(c.getfloat("new_line_flash", 0.7) * 1000)
        self.text.configure(state="disabled")

        # Free-plan limit warning (only shows up when it is running out)
        self.limit = tk.Label(self.window, text="", bg="#000000", fg="#ff8c42",
                              font=("Segoe UI", 9, "bold"), anchor="e")
        self.limit_text = ""
        self.error = tk.Label(self.window, text="", bg="#000000", fg="#ff5555",
                              font=("Segoe UI", 9, "bold"), anchor="w")
        self._error_id = None
        self.offline = tk.Label(self.window, text="⚠ NO INTERNET CONNECTION", bg="#5a0000",
                                fg="#ffffff", font=("Segoe UI", 10, "bold"))

        self.grip = tk.Label(self.window, text="◢", bg="#000000", fg="#ffd866",
                             font=("Segoe UI", 12), cursor="size_nw_se")

        for w in (self.window, self.text, self.banner):
            w.bind("<ButtonPress-1>", self.start_drag)
            w.bind("<B1-Motion>", self.drag)
            w.bind("<ButtonRelease-1>", lambda e: self.save_position())
        self.grip.bind("<ButtonPress-1>", self.start_drag)
        self.grip.bind("<B1-Motion>", self.resize)
        self.grip.bind("<ButtonRelease-1>", lambda e: self.save_position())

        self.lines = {}           # id -> [time_received, final, original, translation, language]
        self.visible = False
        self.locked = True
        self.window.deiconify()   # always exists, but stays invisible until turned on
        self.window.update_idletasks()
        print("[overlay] created at", self.window.geometry())
        self.hwnd = user32.GetParent(self.window.winfo_id()) or self.window.winfo_id()
        self.apply_style()

        # Small "off" dot (10x10 window, the mouse goes through it)
        self.dot_window = tk.Toplevel(root)
        self.dot_window.overrideredirect(True)
        self.dot_window.attributes("-topmost", True)
        self.dot_window.attributes("-alpha", 0.0)
        tk.Frame(self.dot_window, bg="#ff5555", width=10, height=10).pack()
        self.dot_window.update_idletasks()
        self.dot_hwnd = user32.GetParent(self.dot_window.winfo_id()) or self.dot_window.winfo_id()
        e = _get_long(self.dot_hwnd, GWL_EXSTYLE)
        _set_long(self.dot_hwnd, GWL_EXSTYLE,
                  e | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        root.after(1000, self.maintenance)

    # ---- position ----
    def read_position(self, root):
        try:
            with open(self.position_file, "r", encoding="utf-8") as f:
                return json.load(f)["geometry"]
        except Exception:
            width, height = 560, 170
            x = (root.winfo_screenwidth() - width) // 2     # top center,
            y = 110                                         # below the game's compass
            return f"{width}x{height}+{x}+{y}"

    def save_position(self):
        try:
            with open(self.position_file, "w", encoding="utf-8") as f:
                json.dump({"geometry": self.window.geometry()}, f)
        except Exception:
            pass

    def start_drag(self, e):
        self._x, self._y = e.x_root, e.y_root
        self._gx, self._gy = self.window.winfo_x(), self.window.winfo_y()
        self._w, self._h = self.window.winfo_width(), self.window.winfo_height()
        return "break"   # don't select text on click

    def drag(self, e):
        if self.locked:
            return
        x = self._gx + e.x_root - self._x
        y = self._gy + e.y_root - self._y
        self.window.geometry(f"+{x}+{y}")
        return "break"

    def resize(self, e):
        if self.locked:
            return
        w = max(220, self._w + e.x_root - self._x)
        h = max(60, self._h + e.y_root - self._y)
        self.window.geometry(f"{w}x{h}")
        return "break"

    # ---- style (click-through / never steal focus) ----
    def apply_style(self):
        style = _get_long(self.hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
        if self.locked or not self.visible:
            style |= WS_EX_TRANSPARENT
        else:
            style &= ~WS_EX_TRANSPARENT
        _set_long(self.hwnd, GWL_EXSTYLE, style)

    def toggle_lock(self):
        self.locked = not self.locked
        if self.locked:
            self.banner.pack_forget()
            self.grip.place_forget()
            self.save_position()
        else:
            self.banner.pack(fill="x", side="top", before=self.text)
            self.grip.place(relx=1.0, rely=1.0, anchor="se")
            self.show(True)
        self.apply_style()

    def show(self, yes):
        # Hide/show by changing the transparency (not by closing the window),
        # so the overlay never "steals" the game's focus when it appears.
        self.visible = bool(yes)
        print("[overlay]", "showing" if yes else "hidden", "at", self.window.geometry())
        self.window.attributes("-alpha", self.opacity if yes else 0.0)
        self.apply_style()
        self.on_top()

    def on_top(self, hwnd=None):
        HWND_TOPMOST = -1
        SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
        user32.SetWindowPos(hwnd or self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)

    def dot(self, show):
        """Small discreet dot in the overlay's corner while the translator is turned off."""
        if show:
            x = self.window.winfo_x()
            y = self.window.winfo_y()
            self.dot_window.geometry(f"10x10+{x}+{y}")
            self.dot_window.attributes("-alpha", 0.8)
            self.on_top(self.dot_hwnd)
        else:
            self.dot_window.attributes("-alpha", 0.0)

    def connection_warning(self, ok):
        """'No connection' stays on screen until the internet is back."""
        if ok:
            self.offline.pack_forget()
        else:
            self.offline.pack(fill="x", side="top", before=self.text)

    def error_warning(self, text):
        """Shows an error in red for 10 seconds."""
        self.error.configure(text="✖ " + text[:90])
        self.error.pack(fill="x", side="bottom", before=self.text)
        if self._error_id:
            self.window.after_cancel(self._error_id)
        self._error_id = self.window.after(10000, self.error.pack_forget)

    def limit_warning(self, text):
        if text == self.limit_text:
            return
        self.limit_text = text
        if text:
            self.limit.configure(text=text)
            self.limit.pack(fill="x", side="bottom", before=self.text)
        else:
            self.limit.pack_forget()

    # ---- text ----
    def phrase(self, phrase_id, final, language, original, translation):
        old = self.lines.get(phrase_id)
        if old and old[1] and not final:
            return
        if old is None:
            # New line: flashes for a moment to catch your eye.
            self.flashing = phrase_id
            self.window.after(self.flash_ms, self.stop_flash, phrase_id)
        self.lines[phrase_id] = [time.time(), final, original, translation, language]
        while len(self.lines) > self.max_lines:
            self.lines.pop(min(self.lines))
        self.draw()

    def stop_flash(self, phrase_id):
        if self.flashing == phrase_id:
            self.flashing = None
            self.draw()

    def remove(self, phrase_id):
        if self.lines.pop(phrase_id, None) is not None:
            self.draw()

    def clear(self):
        self.lines.clear()
        self.draw()

    def draw(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for phrase_id in sorted(self.lines):
            _, final, original, translation, language = self.lines[phrase_id]
            tag = "[" + language_tag(language) + "] "
            if self.show_original:
                self.text.insert("end", tag, "language")
                self.insert_with_names(original, "original")
                self.text.insert("end", "\n", "original")
            style = "translation" if final else "partial"
            extra = (style, "flash") if phrase_id == self.flashing else (style,)
            if not self.show_original:
                self.text.insert("end", tag, "language")
            self.insert_with_names(translation if final else translation + " ...", extra)
            self.text.insert("end", "\n", style)
        self.text.see("end")
        self.text.configure(state="disabled")

    def insert_with_names(self, text, tags):
        """Writes the text, painting game names (towns, vehicles, weapons) green."""
        if isinstance(tags, str):
            tags = (tags,)
        pos = 0
        if self.names is not None:
            for m in self.names.finditer(text):
                if m.start() > pos:
                    self.text.insert("end", text[pos:m.start()], tags)
                self.text.insert("end", m.group(0), tags + ("name",))
                pos = m.end()
        self.text.insert("end", text[pos:], tags)

    def maintenance(self):
        # Old lines disappear, and the overlay goes back on top in case the game covers it.
        now = time.time()
        old = [i for i, f in self.lines.items() if f[1] and now - f[0] > self.hide_after]
        for i in old:
            self.lines.pop(i)
        if old:
            self.draw()
        if self.visible:
            self.on_top()
        self.window.after(1000, self.maintenance)
