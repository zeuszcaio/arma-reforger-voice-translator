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
import threading
import time
import tkinter as tk
from ctypes import wintypes

import theme
import winutil
from config import is_yes
from ui_text import t
from window import language_tag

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
user32.GetParent.restype = wintypes.HWND
user32.GetParent.argtypes = [wintypes.HWND]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]

BACK = "#07060f"           # black with a hint of violet


# ----------------------------------------------------------------------------
# Global hotkeys
# ----------------------------------------------------------------------------

def parse_hotkey(text):
    """'ctrl+f8' -> (modifiers, key_code)."""
    mods, vk, is_f = 0, None, False
    for part in text.lower().replace(" ", "").split("+"):
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", part):
            vk, is_f = 0x70 + int(part[1:]) - 1, True          # F1 = 0x70
        elif re.fullmatch(r"[a-z0-9]", part):
            vk = ord(part.upper())
        else:
            raise ValueError(t("hotkey_invalid", k=text))
    # A plain letter would stop working in every other program, so it needs Ctrl, Alt or Shift.
    if vk is None or not (mods or is_f):
        raise ValueError(t("hotkey_invalid", k=text))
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
                    self.screen_queue.put(("notice", t("hotkey_in_use", k=text)))
            except ValueError as e:
                self.screen_queue.put(("notice", str(e)))
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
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
        """True, False, or None when Windows didn't answer (then nothing changes)."""
        programs = winutil.running_programs()
        return None if programs is None else any(p in programs for p in self.processes)

    def run(self):
        state = None
        while True:
            try:
                running = self.game_running()
            except Exception as e:
                print("[game] could not read the list of programs:", e)
                running = None
            if running is not None and running != state:
                state = running
                self.screen_queue.put(("game", running))
            time.sleep(3)


# ----------------------------------------------------------------------------
# Game names
# ----------------------------------------------------------------------------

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
        self.window.configure(bg=BACK)

        self.window.geometry(self.read_position())

        self.banner = tk.Label(self.window, text=t("move_banner"),
                               bg=theme.ACCENT, fg="#ffffff", font=theme.font(9, True), anchor="w",
                               padx=theme.px(8), pady=theme.px(3))
        # thin blue-to-violet line on the left
        self.edge = tk.Frame(self.window, bg=theme.ACCENT, width=theme.px(3))
        self.edge.pack(side="left", fill="y")
        self.text = tk.Text(self.window, wrap="word", bg=BACK, fg="#ffffff", bd=0,
                            highlightthickness=0, font=theme.font(size, True),
                            cursor="arrow", padx=theme.px(10), pady=theme.px(6))
        self.text.pack(fill="both", expand=True)
        self.text.tag_config("original", foreground="#b4b5d6", font=theme.font(max(8, size - 5)))
        self.text.tag_config("translation", foreground="#ffffff")
        self.text.tag_config("partial", foreground=theme.YELLOW)
        self.text.tag_config("flash", background="#4b3bb5", foreground="#ffffff")
        self.text.tag_config("language", foreground=theme.LILAC, font=theme.font(max(8, size - 5), True))
        self.text.tag_config("name", foreground=theme.GREEN)
        self.text.tag_raise("name")
        self.names = load_names()
        self.text.tag_raise("flash")
        self.flashing = None
        self.flash_ms = int(c.getfloat("new_line_flash", 0.7) * 1000)
        self.text.configure(state="disabled")

        # Free-plan limit warning (only shows up when it is running out)
        self.limit = tk.Label(self.window, text="", bg=BACK, fg="#ff9d5c",
                              font=theme.font(9, True), anchor="e", padx=theme.px(8))
        self.limit_text = ""
        self.error = tk.Label(self.window, text="", bg=BACK, fg=theme.RED,
                              font=theme.font(9, True), anchor="w", padx=theme.px(8))
        self._error_id = None
        self.offline = tk.Label(self.window, text=t("no_internet"), bg="#5c1030",
                                fg="#ffffff", font=theme.font(10, True))

        self.grip = tk.Label(self.window, text="◢", bg=BACK, fg=theme.LILAC,
                             font=theme.font(12), cursor="size_nw_se")

        for w in (self.window, self.text, self.banner):
            w.bind("<ButtonPress-1>", self.start_drag)
            w.bind("<B1-Motion>", self.drag)
            w.bind("<ButtonRelease-1>", lambda e: self.save_position())
        self.grip.bind("<ButtonPress-1>", self.start_drag)
        self.grip.bind("<B1-Motion>", self.resize)
        self.grip.bind("<ButtonRelease-1>", lambda e: self.save_position())

        self.lines = {}           # id -> [time_received, final, original, translation, language]
        self.visible = False
        self.greet_until = 0.0
        self.warnings = set()     # warnings on screen now
        self.locked = True
        self.window.deiconify()   # always exists, but stays invisible until turned on
        self.window.update_idletasks()
        print("[overlay] created at", self.window.geometry())
        self.hwnd = user32.GetParent(self.window.winfo_id()) or self.window.winfo_id()
        winutil.round_corners(self.hwnd)
        self.apply_style()

        # Small "off" dot (10x10 window, the mouse goes through it)
        self.dot_window = tk.Toplevel(root)
        self.dot_window.overrideredirect(True)
        self.dot_window.attributes("-topmost", True)
        self.dot_window.attributes("-alpha", 0.0)
        tk.Frame(self.dot_window, bg=theme.RED, width=10, height=10).pack()
        self.dot_window.update_idletasks()
        self.dot_hwnd = user32.GetParent(self.dot_window.winfo_id()) or self.dot_window.winfo_id()
        e = _get_long(self.dot_hwnd, GWL_EXSTYLE)
        _set_long(self.dot_hwnd, GWL_EXSTYLE,
                  e | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        root.after(1000, self.maintenance)

    # ---- position ----
    def read_position(self):
        """Saved position. If that monitor is gone or the resolution changed, goes back to the
        default place: an overlay outside the screen would look like a broken program."""
        width, height = theme.px(560), theme.px(190)
        x = (self.window.winfo_screenwidth() - width) // 2      # top center,
        y = theme.px(110)                                       # below the game's compass
        try:
            with open(self.position_file, "r", encoding="utf-8") as f:
                w, h, left, top = (int(n) for n in re.fullmatch(
                    r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", json.load(f)["geometry"]).groups())
            sx, sy, sw, sh = winutil.virtual_screen(self.window)
            inside = (min(left + w, sx + sw) - max(left, sx) >= 100
                      and min(top + h, sy + sh) - max(top, sy) >= 40)
            if inside and w >= 100 and h >= 40:
                width, height, x, y = w, h, left, top
            else:
                print("[overlay] the saved position is outside the screen, using the default place")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        return f"{width}x{height}+{x}+{y}"

    def save_position(self):
        try:
            with open(self.position_file, "w", encoding="utf-8") as f:
                json.dump({"geometry": self.window.geometry()}, f)
        except OSError as e:
            print("[overlay] could not save the position:", e)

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
        self.draw()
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
            self.banner.pack(fill="x", side="top", before=self.edge)
            self.grip.place(relx=1.0, rely=1.0, anchor="se")
            self.show(True)
            self.dot(False)
        self.apply_style()
        self.refresh_opacity()

    def show(self, yes):
        if not yes and not self.locked:
            self.toggle_lock()             # never leave the move mode on while hidden
        # Hide/show by changing the transparency (not by closing the window),
        # so the overlay never "steals" the game's focus when it appears.
        if yes and not self.visible:
            self.greet_until = time.time() + 5       # says "ready" for a moment, then waits invisible
        self.visible = bool(yes)
        print("[overlay]", "on" if yes else "off", "at", self.window.geometry())
        self.draw()
        self.apply_style()
        self.on_top()

    def refresh_opacity(self):
        """With nothing to show the overlay is invisible, so there is no empty box over the game."""
        something = self.lines or self.warnings or not self.locked or time.time() < self.greet_until
        self.window.attributes("-alpha", self.opacity if self.visible and something else 0.0)

    def warn(self, name, yes):
        """Remembers which warnings are on screen."""
        (self.warnings.add if yes else self.warnings.discard)(name)
        self.refresh_opacity()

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
        self.warn("offline", not ok)

    def error_warning(self, text):
        """Shows an error in red for 10 seconds."""
        self.error.configure(text="✖ " + " ".join(text.split())[:90])
        self.error.pack(fill="x", side="bottom", before=self.text)
        if self._error_id:
            self.window.after_cancel(self._error_id)
        self._error_id = self.window.after(10000, self.hide_error)
        self.warn("error", True)

    def hide_error(self):
        self._error_id = None
        self.error.pack_forget()
        self.warn("error", False)

    def limit_warning(self, text):
        if text == self.limit_text:
            return
        self.limit_text = text
        if text:
            self.limit.configure(text=text)
            self.limit.pack(fill="x", side="bottom", before=self.text)
        else:
            self.limit.pack_forget()
        self.warn("limit", bool(text))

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
        while len(self.lines) > max(self.max_lines, 1):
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
        """Draws the phrases. If they don't all fit in the overlay, the oldest ones are left out,
        so no phrase shows up cut in half."""
        ids = sorted(self.lines)
        self.draw_phrases(ids)
        while len(ids) > 1 and self.overflows():
            ids = ids[1:]
            self.draw_phrases(ids)
        self.refresh_opacity()

    def overflows(self):
        self.text.update_idletasks()
        height = self.text.count("1.0", "end-1c", "ypixels")
        height = height[0] if isinstance(height, tuple) else height or 0
        return self.text.winfo_height() > 1 and height > self.text.winfo_height() - theme.px(8)

    def draw_phrases(self, ids):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for phrase_id in ids:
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
        if not ids and time.time() < self.greet_until:
            self.text.insert("end", t("feed_title_on"), "original")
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
        try:
            now = time.time()
            # A yellow line whose final version never came (no internet, limit) goes away too.
            old = [i for i, f in self.lines.items()
                   if now - f[0] > (self.hide_after if f[1] else max(20, self.hide_after))]
            for i in old:
                self.lines.pop(i)
            if old:
                self.draw()
            if self.greet_until and now > self.greet_until:
                self.greet_until = 0.0
                self.draw()
            if self.visible:
                self.on_top()
        finally:
            self.window.after(1000, self.maintenance)
