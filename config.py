# -*- coding: utf-8 -*-
"""
Reads and writes config.ini without ever stopping the program.

- Every option has a default here, so an old or incomplete config.ini keeps working.
- Wrong values (text where a number goes, out of range...) go back to the default.
- A config.ini that can't be read is kept as config.broken.ini and a new one is created.
"""

import configparser
import os
import shutil

from paths import CONFIG_FILE, DEFAULTS_DIR

DEFAULTS = {
    "service": {
        "address": "https://api.groq.com/openai/v1",
        "transcription_service": "auto",
        "transcription_model": "whisper-large-v3-turbo",
        "translation_model": "openai/gpt-oss-20b",
        "google_fallback": "yes",
        "input_language": "auto",
        "output_language": "portuguese",
        "allowed_languages": "",
        "ignore_words": "",
        "key_file": "groq_key.txt",
        "deepgram_key_file": "deepgram_key.txt",
        "live_updates": "auto",
        "min_interval": "3.0",
    },
    "audio": {
        "device": "",
        "min_volume": "300",
        "detector_sensitivity": "3",
        "min_voice_pitch": "0.5",
        "above_background": "2.0",
        "min_pitch_variation": "0.03",
        "silence_to_cut": "0.6",
        "min_speech": "0.4",
        "update_every": "3",
        "max_phrase": "15",
    },
    "overlay": {
        "menu_language": "english",
        "hotkey_toggle": "ctrl+f8",
        "hotkey_lock_move": "ctrl+f9",
        "hotkey_clear": "ctrl+f10",
        "game_processes": "ArmaReforgerSteam.exe, ArmaReforger_BE.exe, ArmaReforger.exe",
        "always_show": "no",
        "show_window_on_start": "no",
        "only_with_game": "yes",
        "close_with_game": "yes",
        "opacity": "0.75",
        "font_size": "15",
        "lines": "4",
        "hide_after": "8",
        "show_original": "yes",
        "hide_output_language": "yes",
        "new_line_flash": "0.7",
        "setup_check_done": "no",
    },
}

# (section, key): (lowest, highest, whole number?)
RANGES = {
    ("service", "min_interval"): (0.5, 60, False),
    ("audio", "min_volume"): (1, 20000, False),
    ("audio", "detector_sensitivity"): (0, 3, True),
    ("audio", "min_voice_pitch"): (0, 0.95, False),
    ("audio", "above_background"): (1, 20, False),
    ("audio", "min_pitch_variation"): (0, 0.5, False),
    ("audio", "silence_to_cut"): (0.2, 5, False),
    ("audio", "min_speech"): (0.1, 5, False),
    ("audio", "update_every"): (1, 30, False),
    ("audio", "max_phrase"): (4, 60, False),
    ("overlay", "opacity"): (0.2, 1, False),
    ("overlay", "font_size"): (8, 48, True),
    ("overlay", "lines"): (1, 12, True),
    ("overlay", "hide_after"): (1, 120, False),
    ("overlay", "new_line_flash"): (0, 10, False),
}


def is_yes(value):
    return (value or "").strip().lower() in ("yes", "y", "1", "true", "on", "sim", "s")


def read_text(path):
    """Reads a text file however Notepad or PowerShell saved it (UTF-8, UTF-16 or ANSI)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def write_text(path, text):
    """Writes to a temporary file first: a power cut never leaves a half-written file."""
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(text)
    os.replace(temp, path)


def number(value, default, low, high, whole=False):
    """'0,75' or '0.75' -> 0.75, always inside the limits. Anything else -> default."""
    try:
        v = float(str(value).strip().replace(",", "."))
        if v != v:                       # nan
            raise ValueError
    except ValueError:
        v = float(default)
    v = max(low, min(high, v))
    return int(round(v)) if whole else v


def _parser():
    # interpolation=None: a "%" in a value is just a "%". strict=False: repeated keys are accepted.
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.read_dict(DEFAULTS)
    return cfg


def load(path=CONFIG_FILE):
    cfg = _parser()
    try:
        cfg.read_string(read_text(path))
    except OSError:
        print("[config] config.ini not found, using the defaults")
    except configparser.Error as e:
        print("[config] config.ini could not be read:", str(e).splitlines()[0])
        cfg = _parser()
        try:
            shutil.copy(path, os.path.join(os.path.dirname(path), "config.broken.ini"))
            source = os.path.join(DEFAULTS_DIR, "config.ini")
            if os.path.abspath(source) != os.path.abspath(path):
                shutil.copy(source, path)
                cfg.read_string(read_text(path))
        except (OSError, configparser.Error):
            pass
    for (section, key), (low, high, whole) in RANGES.items():
        default = DEFAULTS[section][key]
        cfg.set(section, key, str(number(cfg.get(section, key), default, low, high, whole)))
    for key in ("game_processes", "hotkey_toggle", "hotkey_lock_move", "hotkey_clear"):
        if not cfg.get("overlay", key).strip():
            cfg.set("overlay", key, DEFAULTS["overlay"][key])
    return cfg


def save_values(new, path=CONFIG_FILE):
    """Replaces only the values {(section, key): value}, keeping comments and order."""
    try:
        lines = read_text(path).splitlines()
    except OSError:
        lines = []
    section, done = None, set()
    for i, line in enumerate(lines):
        text = line.strip()
        if text.startswith("[") and text.endswith("]"):
            section = text[1:-1]
            continue
        if text.startswith((";", "#")) or "=" not in text:
            continue
        key = text.split("=", 1)[0].strip().lower()
        if (section, key) in new:
            lines[i] = f"{key} = {new[(section, key)]}"
            done.add((section, key))
    # options that were not in the file yet go to the top of their section
    for (section, key), value in new.items():
        if (section, key) in done:
            continue
        header = next((i for i, l in enumerate(lines) if l.strip() == f"[{section}]"), None)
        if header is None:
            lines += ["", f"[{section}]"]
            header = len(lines) - 1
        lines.insert(header + 1, f"{key} = {value}")
    write_text(path, "\n".join(lines) + "\n")


# ----------------------------------------------------------------------------
# Keys (each service has its own small text file, only on this PC)
# ----------------------------------------------------------------------------

KEY_OPTIONS = {"groq": "key_file", "deepgram": "deepgram_key_file"}


def key_path(cfg, service="groq"):
    option = KEY_OPTIONS[service]
    name = cfg.get("service", option, fallback="").strip() or DEFAULTS["service"][option]
    return os.path.join(os.path.dirname(CONFIG_FILE), name)      # an absolute path is kept as it is


def clean_key(text):
    """Removes what people paste together with the key: quotes, spaces, 'Bearer'."""
    text = (text or "").strip().strip("\"'`").strip()
    if text.lower().startswith("bearer "):
        text = text[7:].strip()
    text = "".join(c for c in text if c not in "\u200b\u200c\u200d\ufeff\r\n\t")
    return text if text.isascii() else ""


def read_key(cfg, service="groq"):
    try:
        lines = read_text(key_path(cfg, service)).splitlines()
    except OSError:
        return None
    for line in lines:
        if line.strip() and not line.strip().startswith("#"):
            return clean_key(line) or None
    return None


def save_key(cfg, key, service="groq"):
    """Writes the key in its file (keeps the # comment lines that are already there)."""
    path = key_path(cfg, service)
    try:
        comments = [l for l in read_text(path).splitlines() if l.strip().startswith("#")]
    except OSError:
        comments = ["# Never share this key with anyone."]
    write_text(path, "\n".join(comments + ([clean_key(key)] if key else [])) + "\n")
