# -*- coding: utf-8 -*-
"""
Settings window: a side menu with one page per subject.
Saves to config.ini keeping the comments, then restarts the translator.
"""

import re
import tkinter as tk

import config
import theme
import ui_text
from config import is_yes
from services import LANGUAGES, VERSION, find_language
from theme import px
from ui_text import t
from window import nice_hotkey

# page: (title, icon, options). Each option: (section, key, label [key in ui_text.py], type, extra)
PAGES = [
    ("sec_languages", "languages", [
        ("overlay", "menu_language", "cfg_menu_language", "menus", None),
        ("service", "input_language", "cfg_input_language", "language", "auto"),
        ("service", "output_language", "cfg_output_language", "language", "portuguese"),
        ("service", "allowed_languages", "cfg_allowed_languages", "text", None),
    ]),
    ("sec_overlay", "overlay", [
        ("overlay", "opacity", "cfg_opacity", "scale", (0.2, 1.0, 0.05)),
        ("overlay", "font_size", "cfg_font_size", "scale", (10, 28, 1)),
        ("overlay", "lines", "cfg_lines", "scale", (1, 8, 1)),
        ("overlay", "hide_after", "cfg_hide_after", "scale", (3, 30, 1)),
        ("overlay", "new_line_flash", "cfg_new_line_flash", "scale", (0, 2, 0.1)),
        ("overlay", "show_original", "cfg_show_original", "yesno", None),
        ("overlay", "hide_output_language", "cfg_hide_output_language", "yesno", None),
        ("overlay", "only_with_game", "cfg_only_with_game", "yesno", None),
        ("overlay", "always_show", "cfg_always_show", "yesno", None),
        ("overlay", "close_with_game", "cfg_close_with_game", "yesno", None),
        ("overlay", "show_window_on_start", "cfg_show_window_on_start", "yesno", None),
    ]),
    ("sec_hotkeys", "hotkeys", [
        ("overlay", "hotkey_toggle", "cfg_hotkey_toggle", "hotkey", None),
        ("overlay", "hotkey_lock_move", "cfg_hotkey_lock_move", "hotkey", None),
        ("overlay", "hotkey_clear", "cfg_hotkey_clear", "hotkey", None),
    ]),
    ("sec_detection", "detection", [
        ("audio", "device", "cfg_output_device", "device", None),
        ("audio", "min_voice_pitch", "cfg_min_voice_pitch", "scale", (0.3, 0.8, 0.05)),
        ("audio", "above_background", "cfg_above_background", "scale", (1.0, 4.0, 0.1)),
        ("audio", "min_volume", "cfg_min_volume", "scale", (50, 1500, 50)),
        ("service", "ignore_words", "cfg_ignore_words", "text", None),
    ]),
    ("sec_service", "service", [
        ("service", "transcription_service", "cfg_service", "choice",
         (("auto", "service_auto"), ("groq", "Groq"))),
        ("service", "live_updates", "cfg_live_updates", "choice",
         (("auto", "live_auto"), ("yes", "opt_yes"), ("no", "opt_no"))),
    ]),
]


def sound_outputs():
    """Names of the sound outputs that can be listened to."""
    try:
        import pyaudiowpatch as pyaudio
        p = pyaudio.PyAudio()
        try:
            names = [d["name"].replace(" [Loopback]", "") for d in p.get_loopback_device_info_generator()]
            return list(dict.fromkeys(names))
        finally:
            p.terminate()
    except Exception as e:
        print("[settings] could not list the sound outputs:", e)
        return []


def hotkey_from_event(event):
    """Turns a key press into 'ctrl+alt+f8'. None = not a complete shortcut yet."""
    key = event.keysym.lower()
    if not re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", key):
        # letters and numbers by key code: works with Shift and with non-Latin keyboards
        key = chr(event.keycode).lower() if 48 <= event.keycode <= 90 else ""
        if not re.fullmatch(r"[a-z0-9]", key):
            return None
    mods = [name for bit, name in ((0x4, "ctrl"), (0x20000, "alt"), (0x1, "shift")) if event.state & bit]
    if not mods and len(key) == 1:
        return None
    return "+".join(mods + [key])


class SettingsWindow:
    def __init__(self, root, on_save, get_quota=lambda: {}):
        self.on_save = on_save
        self.get_quota = get_quota
        self.cfg = config.load()
        self.vars = {}             # (section, key) -> (type, extra, variable, value when opened)
        self.pages = {}
        self.menu = {}

        self.window = w = tk.Toplevel(root)
        w.withdraw()
        theme.window(w, f"{t('app')} - {t('set_title')}", 860, 640, (720, 420))

        foot = tk.Frame(w, bg=theme.BG)
        foot.pack(side="bottom", fill="x", padx=px(20), pady=px(14))
        theme.Button(foot, t("btn_save"), self.save, "main", min_width=170).pack(side="right")
        theme.Button(foot, t("btn_cancel"), w.destroy, "quiet").pack(side="right", padx=px(8))
        self.message = theme.label(foot, "", 10, theme.RED, wrap=420)
        self.message.pack(side="left")

        side = tk.Frame(w, bg=theme.PANEL, width=px(212))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        top = tk.Canvas(side, width=px(212), height=px(84), bg=theme.PANEL, highlightthickness=0, bd=0)
        top.pack()
        top.create_image(0, 0, anchor="nw", image=theme.space(px(212), px(84), seed=11))
        top.create_image(px(18), px(42), anchor="w", image=theme.app_icon(px(32)))
        top.create_text(px(60), px(42), anchor="w", text=t("set_title"), fill="#ffffff", font=theme.font(12, True))
        for page, icon_name, _ in PAGES:
            self.menu_item(side, page, icon_name)
        theme.label(side, f"v{VERSION}", 9, theme.FAINT).pack(side="bottom", anchor="w", padx=px(20), pady=px(14))

        self.area = tk.Frame(w, bg=theme.BG)
        self.area.pack(side="left", fill="both", expand=True)
        for page, _, options in PAGES:
            self.build_page(page, options)
        self.open_page(PAGES[0][0])
        w.bind("<Escape>", lambda e: w.destroy())
        w.deiconify()
        w.lift()
        w.focus_force()
        self.update_bars()

    # ---- side menu ----
    def menu_item(self, side, page, icon_name):
        row = tk.Frame(side, bg=theme.PANEL, cursor="hand2")
        row.pack(fill="x", pady=(px(4), 0))
        mark = tk.Frame(row, bg=theme.PANEL, width=px(3))
        mark.pack(side="left", fill="y")
        image = tk.Label(row, bg=theme.PANEL)
        image.pack(side="left", padx=(px(15), px(10)), pady=px(9))
        name = theme.label(row, t(page), 10, theme.SOFT)
        name.pack(side="left", fill="x")
        self.menu[page] = (row, mark, image, name, icon_name)
        for widget in (row, image, name):
            widget.bind("<Button-1>", lambda e: self.open_page(page))

    def open_page(self, page):
        self.current = page
        for name, (row, mark, image, text, icon_name) in self.menu.items():
            on = name == page
            back = theme.CARD if on else theme.PANEL
            for widget in (row, image, text):
                widget.configure(bg=back)
            mark.configure(bg=theme.ACCENT if on else theme.PANEL)
            text.configure(fg=theme.TEXT if on else theme.SOFT, font=theme.font(10, on))
            image.configure(image=theme.icon(icon_name, px(18), theme.LILAC if on else theme.FAINT, back))
        for name, frame in self.pages.items():
            if name == page:
                frame.pack(fill="both", expand=True, padx=(px(24), px(8)), pady=(px(20), 0))
            else:
                frame.pack_forget()

    # ---- pages ----
    def build_page(self, page, options):
        area = theme.Scrolled(self.area)
        self.pages[page] = area
        body = area.body
        theme.label(body, t(page), 15, bold=True).pack(anchor="w", pady=(0, px(10)))
        box = theme.card(body)
        box.pack(fill="x", padx=(0, px(12)))
        for i, option in enumerate(options):
            if i:
                tk.Frame(box, bg=theme.BORDER, height=1).pack(fill="x", padx=px(16))
            self.build_option(box, *option)
        if page == "sec_hotkeys":
            theme.label(body, t("hotkey_press"), 9, theme.FAINT, wrap=540).pack(anchor="w", pady=px(10))
        if page == "sec_service":
            self.build_usage(body)

    def build_option(self, box, section, key, text, kind, extra):
        current = self.cfg.get(section, key, fallback="")
        row = tk.Frame(box, bg=theme.CARD)
        row.pack(fill="x", padx=px(16), pady=px(9))
        wide = kind == "text"
        name = theme.label(row, t(text), 10, wrap=500 if wide else 280)
        name.pack(side="top" if wide else "left", anchor="w", pady=(0, px(5) if wide else 0))
        side = dict(side="top", fill="x") if wide else dict(side="right")
        if kind == "scale":
            low, high, step = extra
            var = tk.DoubleVar(value=config.number(current, config.DEFAULTS[section][key], low, high))
            theme.Slider(row, var, low, high, step, 180).pack(**side)
        elif kind == "yesno":
            var = tk.BooleanVar(value=is_yes(current))
            theme.Switch(row, var).pack(**side)
        elif kind == "hotkey":
            var = tk.StringVar(value=nice_hotkey(current))
            field = theme.Entry(row, var, 20)
            field.pack(**side)
            field.entry.configure(justify="center", cursor="hand2")
            field.entry.bind("<KeyPress>", lambda e: self.hotkey_pressed(e, var))
        elif kind == "text":
            var = tk.StringVar(value=current)
            theme.Entry(row, var, 20).pack(**side)
        else:
            options, current = self.choices(kind, extra, current)
            var = tk.StringVar(value=dict(options).get(current, options[0][1]))
            theme.dropdown(row, var, [name for _, name in options], 29).pack(**side)
            extra = {name: value for value, name in options}
        self.vars[(section, key)] = (kind, extra, var, var.get())

    def choices(self, kind, extra, current):
        """([(value in config.ini, name on screen)...], current value) of a drop-down list."""
        if kind == "language":        # the input has "Auto"; the output does not
            auto = [("auto", t("auto_detect"))] if extra == "auto" else []
            return auto + [(k, v[0]) for k, v in LANGUAGES.items()], find_language(current, default=extra)
        if kind == "menus":           # each language is written in itself
            return ([(ui_text.config_name(c), name) for c, name in ui_text.LANGUAGES.items()],
                    ui_text.config_name(ui_text.code(current)))
        if kind == "device":
            names = sound_outputs()
            match = next((n for n in names if current and current.lower() in n.lower()), current)
            if match and match not in names:
                names.append(match)   # a headset that is unplugged right now
            return [("", t("device_default"))] + [(n, n) for n in names], match
        return [(value, t(name)) for value, name in extra], current.lower()

    def hotkey_pressed(self, event, var):
        if event.keysym in ("Tab", "Escape"):
            return None
        hotkey = hotkey_from_event(event)
        if hotkey:
            var.set(nice_hotkey(hotkey))
        return "break"

    def build_usage(self, body):
        theme.label(body, t("usage_title"), 12, bold=True).pack(anchor="w", pady=(px(18), px(8)))
        box = theme.card(body)
        box.pack(fill="x", padx=(0, px(12)))
        self.bars = {}
        for kind, name in (("transcription", "usage_voice"), ("translation", "usage_translation")):
            row = tk.Frame(box, bg=theme.CARD)
            row.pack(fill="x", padx=px(16), pady=px(9))
            theme.label(row, t(name), 10).pack(side="left")
            text = theme.label(row, "", 9, theme.SOFT)
            text.pack(side="right", padx=(px(10), 0))
            bar = theme.Bar(row, 150, 7)
            bar.pack(side="right")
            self.bars[kind] = (bar, text)
        theme.label(body, t("usage_help"), 9, theme.FAINT, wrap=540).pack(anchor="w", pady=px(10))

    def update_bars(self):
        if not self.window.winfo_exists():
            return
        quota = self.get_quota()
        for kind, (bar, text) in self.bars.items():
            if kind in quota:
                rest, limit = quota[kind]
                bar.set((limit - rest) / limit)
                text.configure(text=t("usage_count", u=limit - rest, l=limit))
            else:
                bar.set(0)
                text.configure(text=t("usage_none"))
        self.window.after(3000, self.update_bars)

    # ---- save ----
    def save(self):
        new, hotkeys = {}, []
        for (section, key), (kind, extra, var, before) in self.vars.items():
            value = var.get()
            if kind == "hotkey":
                hotkeys.append(value)
            if value == before:
                continue               # not touched: keep exactly what is in the file
            if kind == "scale":
                value = str(int(round(value))) if float(extra[2]).is_integer() else f"{value:.2f}"
            elif kind == "yesno":
                value = "yes" if value else "no"
            elif kind == "hotkey":
                value = value.lower()
            elif isinstance(extra, dict):
                value = extra.get(value, "")
            else:
                value = " ".join(value.split())
            new[(section, key)] = value
        repeated = next((k for k in hotkeys if hotkeys.count(k) > 1), None)
        if repeated:
            self.open_page("sec_hotkeys")
            self.message.configure(text=t("hotkey_repeated", k=repeated))
            return
        if not new:
            self.window.destroy()      # nothing changed, no need to restart
            return
        try:
            config.save_values(new)
        except OSError as e:
            self.message.configure(text=f"{t('chk_folder_bad')} ({e})")
            return
        self.window.destroy()
        self.on_save()
