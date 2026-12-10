# -*- coding: utf-8 -*-
"""
Where the translator keeps its files.

APP_DIR   folder of the program (ReforgerVoiceTranslator.exe, or the .py files).
DATA_DIR  your own files: config.ini, the Groq key, vocabulary.txt, log.txt and the
          overlay position.
            - Installed .exe:  %APPDATA%\\ReforgerVoiceTranslator
              (kept when the program is updated or reinstalled)
            - Running from the source code: the same folder as the .py files.
            - A .exe with a config.ini next to it (old zip / portable): that folder.

The first time, config.ini, vocabulary.txt and the key file are created from the
defaults that come inside the program.
"""

import os
import shutil
import sys

APP_NAME = "ReforgerVoiceTranslator"
FROZEN = getattr(sys, "frozen", False)
APP_DIR = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
# default files: inside the .exe (PyInstaller unpacks them to _MEIPASS) or next to the .py files
DEFAULTS_DIR = getattr(sys, "_MEIPASS", APP_DIR)

if FROZEN and not os.path.exists(os.path.join(APP_DIR, "config.ini")):
    DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
else:
    DATA_DIR = APP_DIR

CONFIG_FILE = os.path.join(DATA_DIR, "config.ini")
LOG_FILE = os.path.join(DATA_DIR, "log.txt")
VOCABULARY_FILE = os.path.join(DATA_DIR, "vocabulary.txt")

# Language picked in the installer -> menu language and subtitle language (only for a new config.ini)
INSTALLER_LANGUAGES = {
    "english": "english", "brazilianportuguese": "portuguese", "portuguese": "portuguese",
    "spanish": "spanish", "russian": "russian", "german": "german", "french": "french",
    "polish": "polish", "czech": "czech", "ukrainian": "ukrainian", "italian": "italian",
    "turkish": "turkish",
}


def data_path(name):
    """Path of a user file. Absolute paths (e.g. key_file = C:\\...\\key.txt) are kept as they are."""
    return os.path.join(DATA_DIR, name)


def _apply_installer_language(path):
    try:
        with open(os.path.join(APP_DIR, "install_language.txt"), "r", encoding="utf-8-sig") as f:
            lang = INSTALLER_LANGUAGES.get(f.read().strip().lower())
    except OSError:
        return
    if not lang:
        return
    with open(path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    for i, line in enumerate(lines):
        key = line.split("=")[0].strip()
        if key in ("menu_language", "output_language") and not line.lstrip().startswith(";"):
            lines[i] = f"{key} = {lang}"
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")


def ensure_data():
    """Creates the data folder and the default files that are missing."""
    if DATA_DIR == DEFAULTS_DIR:
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    for name in ("config.ini", "vocabulary.txt", "groq_key.example.txt"):
        target = os.path.join(DATA_DIR, name)
        source = os.path.join(DEFAULTS_DIR, name)
        if not os.path.exists(target) and os.path.exists(source):
            shutil.copy(source, target)
            if name == "config.ini":
                _apply_installer_language(target)


try:
    ensure_data()
except Exception as e:      # never stop the program here; the installation check reports the folder
    print("Could not prepare the data folder:", e)


def open_data_folder():
    os.startfile(DATA_DIR)
