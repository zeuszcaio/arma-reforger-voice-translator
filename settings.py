# -*- coding: utf-8 -*-
"""
Simple settings window (opens from the icon next to the clock).
Saves to config.ini keeping the comments, then restarts the translator.
"""

import os
import sys
import re
import tkinter as tk
from tkinter import ttk

import ui_text
from services import LANGUAGES, VERSION, find_language, is_yes
from ui_text import t

# Folder with config.ini, vocabulary.txt and the key. When running as the .exe,
# that is the folder of the .exe (not the temporary folder PyInstaller unpacks to).
FOLDER = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
FILE = os.path.join(FOLDER, "config.ini")

# (section, key, label on screen [key in ui_text.py], type, extra)
FIELDS = [
    ("sec_languages", None, None, "title", None),
    ("overlay", "menu_language", "cfg_menu_language", "menus", None),
    ("service", "input_language", "cfg_input_language", "language", "auto"),
    ("service", "output_language", "cfg_output_language", "language", "portuguese"),
    ("sec_overlay", None, None, "title", None),
    ("overlay", "opacity", "cfg_opacity", "scale", (0.2, 1.0, 0.05)),
    ("overlay", "font_size", "cfg_font_size", "scale", (10, 28, 1)),
    ("overlay", "lines", "cfg_lines", "scale", (1, 8, 1)),
    ("overlay", "hide_after", "cfg_hide_after", "scale", (3, 30, 1)),
    ("overlay", "new_line_flash", "cfg_new_line_flash", "scale", (0, 2, 0.1)),
    ("overlay", "show_original", "cfg_show_original", "yesno", None),
    ("overlay", "hide_output_language", "cfg_hide_output_language", "yesno", None),
    ("overlay", "only_with_game", "cfg_only_with_game", "yesno", None),
    ("overlay", "always_show", "cfg_always_show", "yesno", None),
    ("sec_hotkeys", None, None, "title", None),
    ("overlay", "hotkey_toggle", "cfg_hotkey_toggle", "text", None),
    ("overlay", "hotkey_lock_move", "cfg_hotkey_lock_move", "text", None),
    ("overlay", "hotkey_clear", "cfg_hotkey_clear", "text", None),
    ("sec_detection", None, None, "title", None),
    ("audio", "min_voice_pitch", "cfg_min_voice_pitch", "scale", (0.3, 0.8, 0.05)),
    ("audio", "above_background", "cfg_above_background", "scale", (1.0, 4.0, 0.1)),
    ("audio", "min_volume", "cfg_min_volume", "scale", (50, 1500, 50)),
    ("audio", "device", "cfg_device", "text", None),
    ("service", "allowed_languages", "cfg_allowed_languages", "text", None),
    ("service", "ignore_words", "cfg_ignore_words", "text", None),
]


def read_values():
    values, section = {}, None
    with open(FILE, "r", encoding="utf-8-sig") as f:
        for line in f:
            l = line.strip()
            m = re.match(r"^\[(\w+)\]$", l)
            if m:
                section = m.group(1)
                continue
            m = re.match(r"^(\w+)\s*=\s*(.*)$", l)
            if m and section:
                values[(section, m.group(1))] = m.group(2).strip()
    return values


def save_values(new):
    """Replaces only the values, keeping the comments and order of config.ini."""
    with open(FILE, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    section, done = None, set()
    for i, line in enumerate(lines):
        l = line.strip()
        m = re.match(r"^\[(\w+)\]$", l)
        if m:
            section = m.group(1)
            continue
        m = re.match(r"^(\w+)\s*=", l)
        if m and (section, m.group(1)) in new:
            lines[i] = f"{m.group(1)} = {new[(section, m.group(1))]}"
            done.add((section, m.group(1)))
    # keys that were not in the file yet: add them at the start of their section
    for (sec, key), value in new.items():
        if (sec, key) in done:
            continue
        for i, line in enumerate(lines):
            if line.strip() == f"[{sec}]":
                lines.insert(i + 1, f"{key} = {value}")
                break
    with open(FILE, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")


class SettingsWindow:
    def __init__(self, root, on_save, get_quota=lambda: {}):
        self.on_save = on_save
        self.get_quota = get_quota
        self.values = read_values()
        self.vars = {}

        self.window = tk.Toplevel(root)
        self.window.title(f"{t('app')} v{VERSION} - {t('set_title')}")
        self.window.configure(bg="#1e1e1e", padx=12, pady=10)
        self.window.resizable(False, False)
        self.window.attributes("-topmost", True)

        row = 0
        for section, key, label, kind, extra in FIELDS:
            if kind == "title":
                tk.Label(self.window, text=t(section), bg="#1e1e1e", fg="#ffd866",
                         font=("Segoe UI", 11, "bold")).grid(row=row, column=0, columnspan=2,
                                                             sticky="w", pady=(10, 2))
                row += 1
                continue
            current = self.values.get((section, key), "")
            tk.Label(self.window, text=t(label), bg="#1e1e1e", fg="#dddddd",
                     font=("Segoe UI", 9)).grid(row=row, column=0, sticky="w", padx=(0, 10))
            if kind == "scale":
                low, high, step = extra
                try:
                    v = float(current)
                except ValueError:
                    v = low
                var = tk.DoubleVar(value=v)
                tk.Scale(self.window, variable=var, from_=low, to=high, resolution=step,
                         orient="horizontal", length=220, bg="#1e1e1e", fg="#dddddd",
                         highlightthickness=0, troughcolor="#333333").grid(row=row, column=1, sticky="w")
            elif kind == "language":
                # Drop-down list. The input has "Auto"; the output does not.
                options = ([("auto", t("auto_detect"))] if extra == "auto" else []) + \
                          [(k, v[0]) for k, v in LANGUAGES.items()]
                current_key = find_language(current, default=extra)
                names = [n for _, n in options]
                var = tk.StringVar(value=dict(options).get(current_key, names[0]))
                ttk.Combobox(self.window, textvariable=var, values=names, state="readonly",
                             width=31).grid(row=row, column=1, sticky="w", pady=1)
                extra = {n: k for k, n in options}
            elif kind == "menus":
                # Menu language: each language is written in itself.
                options = [(ui_text.config_name(c), name) for c, name in ui_text.LANGUAGES.items()]
                names = [n for _, n in options]
                var = tk.StringVar(value=ui_text.LANGUAGES[ui_text.code(current)])
                ttk.Combobox(self.window, textvariable=var, values=names, state="readonly",
                             width=31).grid(row=row, column=1, sticky="w", pady=1)
                extra = {n: k for k, n in options}
            elif kind == "yesno":
                var = tk.BooleanVar(value=is_yes(current))
                tk.Checkbutton(self.window, variable=var, bg="#1e1e1e", activebackground="#1e1e1e",
                               selectcolor="#333333").grid(row=row, column=1, sticky="w")
            else:
                var = tk.StringVar(value=current)
                tk.Entry(self.window, textvariable=var, width=34).grid(row=row, column=1, sticky="w")
            self.vars[(section, key)] = (kind, extra, var)
            row += 1

        # Small bars: how much of the Groq free limit was used today
        tk.Label(self.window, text=t("usage_title"), bg="#1e1e1e", fg="#ffd866",
                 font=("Segoe UI", 11, "bold")).grid(row=row, column=0, columnspan=2,
                                                     sticky="w", pady=(10, 2))
        row += 1
        self.bars = {}
        for kind, label in (("transcription", t("usage_voice")), ("translation", t("usage_translation"))):
            tk.Label(self.window, text=label, bg="#1e1e1e", fg="#dddddd",
                     font=("Segoe UI", 9)).grid(row=row, column=0, sticky="w")
            frame = tk.Frame(self.window, bg="#1e1e1e")
            frame.grid(row=row, column=1, sticky="w")
            bar = ttk.Progressbar(frame, length=160, maximum=100)
            bar.pack(side="left")
            text = tk.Label(frame, text="", bg="#1e1e1e", fg="#aaaaaa", font=("Segoe UI", 8))
            text.pack(side="left", padx=6)
            self.bars[kind] = (bar, text)
            row += 1
        self.update_bars()

        buttons = tk.Frame(self.window, bg="#1e1e1e")
        buttons.grid(row=row, column=0, columnspan=2, pady=(14, 0))
        tk.Button(buttons, text=t("btn_save"), width=22, command=self.save).pack(side="left", padx=4)
        tk.Button(buttons, text=t("btn_cancel"), width=12, command=self.window.destroy).pack(side="left", padx=4)
        tk.Label(self.window, text=t("set_footer", v=VERSION, file="vocabulary.txt"),
                 bg="#1e1e1e", fg="#888888", font=("Segoe UI", 8)).grid(row=row + 1, column=0,
                                                                         columnspan=2, pady=(6, 0))

    def update_bars(self):
        if not self.window.winfo_exists():
            return
        quota = self.get_quota()
        for kind, (bar, text) in self.bars.items():
            if kind in quota:
                rest, lim = quota[kind]
                used = max(0, lim - rest)
                bar["value"] = 100 * used / lim
                text.configure(text=t("usage_count", u=used, l=lim))
            else:
                bar["value"] = 0
                text.configure(text=t("usage_none"))
        self.window.after(5000, self.update_bars)

    def save(self):
        new = {}
        for (section, key), (kind, extra, var) in self.vars.items():
            if kind == "scale":
                step = extra[2]
                v = var.get()
                new[(section, key)] = str(int(round(v))) if float(step).is_integer() else f"{v:.2f}"
            elif kind == "yesno":
                new[(section, key)] = "yes" if var.get() else "no"
            elif kind in ("language", "menus"):
                new[(section, key)] = extra.get(var.get(), "auto" if kind == "language" else "english")
            else:
                new[(section, key)] = var.get().strip()
        save_values(new)
        self.window.destroy()
        self.on_save()
