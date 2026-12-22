# -*- coding: utf-8 -*-
"""
Main window: shows what is happening (on, off, waiting for the game), the latest
translations, the sound level and how much of the free quota is left.

It also receives everything the other parts send through screen_queue and passes it
on to the in-game overlay.
"""

import os
import queue
import time
import tkinter as tk
from tkinter import ttk

import config
import services
import theme
import winutil
from paths import DATA_DIR as FOLDER
from theme import px
from ui_text import t

CLOSE_AFTER_GAME = 60      # seconds: enough for a game that crashed or is restarting


def nice_hotkey(text):
    """'ctrl+f8' -> 'Ctrl+F8'"""
    return "+".join(part.strip().capitalize() for part in text.split("+"))


class Window:
    MAX_LINES = 60

    def __init__(self, root, listener, screen_queue, overlay, cfg, service, restart, open_log):
        self.root = root
        self.listener = listener
        self.screen_queue = screen_queue
        self.overlay = overlay
        self.cfg = cfg
        self.service = service
        self.restart_program = restart
        self.open_log = open_log
        self.tray = None
        c = cfg["overlay"]
        self.only_with_game = config.is_yes(c.get("only_with_game"))
        self.always_show = config.is_yes(c.get("always_show"))
        self.close_with_game = config.is_yes(c.get("close_with_game"))
        self.toggle_key = nice_hotkey(c.get("hotkey_toggle"))
        self.turned_off_manually = False
        self.game_running = False
        self.game_seen = False
        self.close_at = None           # when to close after the game is gone
        self.closing = False
        self.connected = None
        self.last_warning = ""
        self.key_warned = False
        self.hidden_once = False
        self.settings_window = None
        self.check_window = None
        self.device = ""
        self.device_error = ""
        self.notice = ("", theme.SOFT)
        self.lines = {}    # id -> (time, final, language, original, translation)

        theme.window(root, t("app"), 900, 620, (680, 440))
        self.build()
        self.show_state()
        self.draw()
        root.after(100, self.update)
        root.after(300, self.update_footer)

    # ---- layout ----
    def build(self):
        root = self.root
        self.header = tk.Canvas(root, height=px(112), bg=theme.BG, highlightthickness=0, bd=0)
        self.header.pack(fill="x")
        self.header.create_image(0, 0, anchor="nw", image=theme.space(max(px(900), root.winfo_screenwidth()), px(112)))
        self.header.create_image(px(24), px(56), anchor="w", image=theme.app_icon(px(56)))
        title = self.header.create_text(px(96), px(44), anchor="w", text=t("app"), fill="#ffffff",
                                        font=theme.font(18, True))
        right = self.header.bbox(title)[2]
        self.header.create_text(right + px(10), px(47), anchor="w", text=f"v{services.VERSION}",
                                fill=theme.LILAC, font=theme.font(10))
        self.subtitle = self.header.create_text(px(96), px(72), anchor="w", text=t("status_starting"),
                                                fill=theme.SOFT, font=theme.font(10))
        self.header.bind("<Configure>", lambda e: self.draw_state())

        bar = tk.Frame(root, bg=theme.BG)
        bar.pack(fill="x", padx=px(20), pady=(px(14), px(10)))
        self.power = theme.Button(bar, t("btn_on"), self.power_pressed, "main", "power", min_width=130)
        self.power.pack(side="left")
        theme.Button(bar, t("btn_clear"), self.clear, icon_name="clear").pack(side="left", padx=px(8))
        theme.Button(bar, t("set_title"), self.open_settings, icon_name="settings").pack(side="right")
        theme.Button(bar, t("chk_title"), self.open_check, icon_name="check").pack(side="right", padx=px(8))

        foot = tk.Frame(root, bg=theme.BG)
        foot.pack(side="bottom", fill="x", padx=px(22), pady=(px(10), px(14)))
        theme.label(foot, t("sound_level"), 9, theme.FAINT).pack(side="left")
        self.level = theme.Bar(foot, 110)
        self.level.pack(side="left", padx=px(8))
        self.sound_note = theme.label(foot, "", 9, theme.YELLOW)
        self.sound_note.pack(side="left")
        self.quota_note = theme.label(foot, "", 9, theme.FAINT)
        self.quota_note.pack(side="right")

        self.notice_label = theme.label(root, "", 10, theme.YELLOW)
        self.notice_label.pack(side="bottom", fill="x", padx=px(22))

        feed = theme.card(root, theme.PANEL)
        feed.pack(fill="both", expand=True, padx=px(20))
        self.text = tk.Text(feed, wrap="word", bg=theme.PANEL, fg=theme.TEXT, bd=0, highlightthickness=0,
                            font=theme.font(12), padx=px(18), pady=px(12), cursor="arrow",
                            selectbackground=theme.ACCENT, selectforeground="#ffffff", spacing1=px(1))
        scroll = ttk.Scrollbar(feed, orient="vertical", command=self.text.yview, style="Panel.Vertical.TScrollbar")
        self.text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y", padx=px(2), pady=px(4))
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_config("info", foreground=theme.FAINT, font=theme.font(9), spacing1=px(10))
        self.text.tag_config("language", foreground=theme.LILAC, font=theme.font(9, True), spacing1=px(10))
        self.text.tag_config("original", foreground=theme.SOFT, font=theme.font(10))
        self.text.tag_config("translation", foreground="#ffffff", font=theme.font(14, True))
        self.text.tag_config("partial", foreground=theme.YELLOW, font=theme.font(14, True))
        self.text.configure(state="disabled")

        self.empty = tk.Frame(feed, bg=theme.PANEL)
        tk.Label(self.empty, image=theme.app_icon(px(64)), bg=theme.PANEL).pack(pady=(0, px(14)))
        self.empty_title = tk.Label(self.empty, bg=theme.PANEL, fg=theme.TEXT, font=theme.font(15, True))
        self.empty_title.pack()
        self.empty_text = tk.Label(self.empty, bg=theme.PANEL, fg=theme.SOFT, font=theme.font(10),
                                   wraplength=px(500), justify="center")
        self.empty_text.pack(pady=(px(6), 0))

    # ---- on / off / waiting ----
    def state(self):
        """(text, color) of the indicator in the header."""
        if not self.listener.paused:
            return t("status_listening"), theme.GREEN
        if self.only_with_game and not self.turned_off_manually and not self.game_running:
            return t("state_waiting_game"), theme.YELLOW
        return t("state_off"), theme.RED

    def show_state(self):
        on = not self.listener.paused
        self.power.set(t("btn_off") if on else t("btn_on"), kind="plain" if on else "main")
        self.empty_title.configure(text=t("feed_title_on") if on else self.state()[0])
        self.empty_text.configure(text=t("feed_text_on") if on else t("feed_text_off", k=self.toggle_key))
        self.header.itemconfigure(self.subtitle, text=t("status_listening_dev", name=self.device)
                                  if self.device else self.device_error or t("status_starting"))
        self.draw_state()

    def draw_state(self):
        h = self.header
        h.delete("state")
        text, color = self.state()
        x, y = h.winfo_width() - px(26), px(56)
        item = h.create_text(x - px(14), y, anchor="e", text=text, fill="#ffffff", font=theme.font(10, True), tags="state")
        left, top, right, bottom = h.bbox(item)
        w, height = right - left + px(48), px(34)
        h.create_image(x - w, y, anchor="w", tags="state",
                       image=theme.shape(w, height, px(17), "#14152e", None, theme.BORDER))
        h.create_image(x - w + px(16), y, anchor="w", tags="state",
                       image=theme.shape(px(9), px(9), px(4), color, "#14152e"))
        h.tag_raise(item)

    def set_on(self, on, manual=False):
        """Turns the translator on or off (off = doesn't listen, doesn't use the free quota)."""
        self.listener.paused = not on
        if manual:
            self.turned_off_manually = not on
            if on:
                self.close_at = None
        if self.overlay:
            self.overlay.show(on)
            self.overlay.dot(manual and not on)      # small red dot: "you turned it off"
        self.show_state()

    def power_pressed(self):
        self.set_on(self.listener.paused, manual=True)

    def game(self, running):
        self.game_running = running
        if running:
            self.game_seen = True
            self.close_at = None
            self.say("")
            if not self.turned_off_manually:
                self.set_on(True)
            self.root.after(15000, self.check_fullscreen)
        else:
            if self.game_seen and self.close_with_game:
                # Wait a little: the game may have crashed or be restarting to load mods.
                self.close_at = time.time() + CLOSE_AFTER_GAME
            if self.only_with_game and not self.always_show:
                self.set_on(False)
        self.show_state()

    def check_fullscreen(self):
        if self.game_running and not self.closing and winutil.exclusive_fullscreen():
            print("[game] exclusive fullscreen: the overlay can't be drawn on top of the game")
            self.say(t("chk_game_tip"), theme.YELLOW)

    def hotkey(self, name):
        if name == "toggle":
            self.power_pressed()
        elif name == "lock_move" and self.overlay:
            self.overlay.toggle_lock()
        elif name == "clear":
            self.clear()

    # ---- other windows ----
    def open_settings(self):
        import settings
        if self.settings_window and self.settings_window.window.winfo_exists():
            self.settings_window.window.deiconify()
            self.settings_window.window.lift()
            return
        self.settings_window = settings.SettingsWindow(self.root, self.restart, lambda: self.service.quota)

    def open_check(self):
        import checkup
        if self.check_window and self.check_window.window.winfo_exists():
            self.check_window.window.deiconify()
            self.check_window.window.lift()
            return
        self.check_window = checkup.CheckWindow(self.root, self.cfg, on_key_saved=self.key_saved)

    def key_saved(self, key, service="groq"):
        """A new key was pasted in the installation check: use it right away."""
        self.service.set_key(service, key)
        self.key_warned = False
        self.say("")

    def restart(self):
        self.closing = True
        self.restart_program()
        self.root.destroy()

    def quit(self):
        self.closing = True
        self.root.destroy()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide(self):
        """The X only hides the window; the first time, say where the program went."""
        self.root.withdraw()
        if self.tray and not self.hidden_once:
            self.hidden_once = True
            self.tray.notify(t("tray_running"))

    # ---- content ----
    def say(self, text, color=theme.SOFT):
        """Line at the bottom of the window (warnings and errors)."""
        if (text, color) != self.notice:
            self.notice = (text, color)
            self.notice_label.configure(text=text, fg=color, wraplength=max(px(400), self.root.winfo_width() - px(50)))

    def clear(self):
        self.lines.clear()
        self.draw()
        if self.overlay:
            self.overlay.clear()

    def draw(self):
        if self.lines:
            self.empty.place_forget()
        else:
            self.empty.place(relx=.5, rely=.47, anchor="center")
        follow = self.text.yview()[1] > 0.98       # don't jump if the person scrolled up to read
        position = self.text.yview()[0]
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for phrase_id in sorted(self.lines):
            when, final, language, original, translation = self.lines[phrase_id]
            self.text.insert("end", language_tag(language), "language")
            self.text.insert("end", f"   {when}\n", "info")
            if original != translation:
                self.text.insert("end", original + "\n", "original")
            self.text.insert("end", translation + ("" if final else " ...") + "\n",
                             "translation" if final else "partial")
        self.text.configure(state="disabled")
        if follow:
            self.text.see("end")
        else:
            self.text.yview_moveto(position)

    def update_footer(self):
        try:
            self.level.set(self.listener.level)
            quiet = not self.listener.paused and self.device and time.time() - self.listener.last_sound > 15
            self.sound_note.configure(text=t("sound_none") if quiet else "")
            quota = self.service.quota.get("transcription")
            if self.service.use_deepgram():
                note = "Deepgram"
            elif quota:
                note = "Groq: " + t("usage_count", u=quota[1] - quota[0], l=quota[1])
            else:
                note = "Groq"
            self.quota_note.configure(text=note)
            if self.close_at:
                left = self.close_at - time.time()
                if left <= 0:
                    print("[game] closed, shutting down the translator")
                    self.quit()
                    return
                self.say(t("game_closed", s=f"{left:.0f}"), theme.YELLOW)
        finally:
            if not self.closing:
                self.root.after(150, self.update_footer)

    # ---- messages from the other parts ----
    def update(self):
        changed = False
        try:
            while not self.closing:
                item = self.screen_queue.get_nowait()
                changed = self.receive(item) or changed
        except queue.Empty:
            pass
        finally:
            # Even if something above failed, keep updating: otherwise the window would freeze.
            if not self.closing:
                self.root.after(100, self.update)
        if changed and not self.closing:
            self.draw()

    def receive(self, item):
        """Handles one message. Returns True if the list of translations changed."""
        kind = item[0]
        if kind == "status":
            print("[status]", item[1])
            self.say(item[1])
        elif kind == "notice":              # something the person should fix (e.g. hotkey in use)
            print("[notice]", item[1])
            self.say(item[1], theme.YELLOW)
            if self.tray:
                self.tray.notify(item[1])
        elif kind == "error":
            print("[error]", item[1])
            self.say(item[1], theme.RED)
            if self.overlay:
                self.overlay.error_warning(item[1])     # errors show on the overlay
        elif kind == "no_device":           # it keeps trying: a headset may be plugged in later
            print("[audio]", item[1])
            self.device, self.device_error = "", item[1]
            if self.overlay:
                self.overlay.error_warning(item[1])
            self.show_state()
        elif kind == "device":
            self.device, self.device_error = item[1], ""
            self.listener.last_sound = time.time()
            self.say("")
            self.show_state()
        elif kind == "tray":
            print("[tray]", item[1])
            action = {"show": self.show_window, "quit": self.quit, "settings": self.open_settings,
                      "log": self.open_log, "check": self.open_check,
                      "folder": lambda: os.startfile(FOLDER)}.get(item[1])
            if action:
                action()
            else:
                self.hotkey(item[1])
        elif kind == "connection":
            if item[1] != self.connected:
                self.connected = item[1]
                print(f"[{time.strftime('%H:%M:%S')}] [connection]", "OK" if item[1] else "LOST, no internet")
                self.say("" if item[1] else t("no_internet"), theme.RED)
                if self.overlay:
                    self.overlay.connection_warning(item[1])
        elif kind == "limit":
            if item[1] != self.last_warning:
                self.last_warning = item[1]
                self.say(item[1], theme.YELLOW)
            if self.overlay:
                self.overlay.limit_warning(item[1])
        elif kind == "key_refused":
            if not self.key_warned:
                self.key_warned = True
                print("[service] the key was refused")
                self.say(t("key_refused"), theme.RED)
                if self.overlay:
                    self.overlay.error_warning(t("key_refused"))
                if self.tray:
                    self.tray.notify(t("key_refused"))
        elif kind == "key":
            print("[hotkey]", item[1])
            self.hotkey(item[1])
        elif kind == "game":
            print("[game]", "running" if item[1] else "closed")
            self.game(item[1])
        elif kind == "remove":
            if self.overlay:
                self.overlay.remove(item[1])
            return self.lines.pop(item[1], None) is not None
        elif kind == "phrase":
            _, phrase_id, final, language, original, translation = item
            old = self.lines.get(phrase_id)
            if old and old[1] and not final:
                return False   # already has the final version, ignore a late partial
            when = old[0] if old else time.strftime("%H:%M")
            self.lines[phrase_id] = (when, final, language, original, translation)
            if self.overlay:
                self.overlay.phrase(phrase_id, final, language, original, translation)
            while len(self.lines) > self.MAX_LINES:
                self.lines.pop(min(self.lines))
            return True
        return False


# Short language tags, shown before each phrase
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
    return TAGS.get(services.language_name(language), language[:2].upper())
