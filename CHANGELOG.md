# Changelog

Each update adds 0.01 to the version. **Bold** items are big changes.

## v1.06
- **Fixed a crash on startup.** Since v1.02 the translator closed with an error right after starting (when creating the tray icon), because a variable hid the function that translates the menus. It now starts normally.
- **New automatic tests on Windows** (GitHub Actions, `.github/workflows/test.yml`), run on every change:
  - source code checks: texts in all 12 languages, config, vocabulary, speech detector, audio conversion, installation check, windows (`tests/smoke_test.py`)
  - the installer is installed silently, the program is opened twice, files, icons, languages and log are checked, then it is uninstalled (`tests/installer_test.ps1`)
- A test now catches this kind of bug (a variable named like the text function).

## v1.05.1
- **Big blue "Download for Windows" button at the top of the README.** It always downloads the latest installer.
- Each Release now also gets the installer with a fixed name, `ReforgerVoiceTranslator-Setup.exe`, so the download link never changes (the versioned file is still attached too).

## v1.05
- **One installer, no more .bat files.** Download `ReforgerVoiceTranslator-Setup-v1.05.exe`, run it and it is done: no Python, no admin rights. It creates icons on the Desktop and in the Start menu, can open the translator at the end, and has an uninstaller (Windows Settings → Apps).
- **The installer is in 11 languages, and the language you pick becomes the menu and subtitle language** the first time.
- **Your settings, Groq key, vocabulary and log now live in `%APPDATA%\ReforgerVoiceTranslator`**, so updating or reinstalling keeps them. The program itself goes to `%LOCALAPPDATA%\Programs\ReforgerVoiceTranslator`. When uninstalling, it asks whether to delete your settings and key too.
- Updating: just run the new installer. It closes the translator if it is open.
- New tray option **Open my settings folder**.
- `install.bat` and `Start Translator.bat` were removed. Developers run from the source with `pip install -r requirements.txt` and `python translator.py` (the README explains it).
- The GitHub Actions workflow now builds the installer (PyInstaller + Inno Setup) instead of a zip.
- The error window also shows where `log.txt` is.

## v1.04
- **New installation check.** It opens by itself on the first run and whenever the Groq key is missing, and from the tray icon at any time (**Check installation...**). In simple words and in the menu language, it checks:
  - Windows 10/11, 64-bit
  - Visual C++ Redistributable (with a download button if it is missing)
  - internet and connection to Groq
  - whether the Groq key exists and is valid
  - which sound output will be captured, with a warning for virtual audio (Voicemeeter, VB-CABLE...)
  - write permission in the translator folder
  - tips: borderless window mode in the game, and what to do if SmartScreen/antivirus blocks the `.exe`
- **Paste the Groq key right in the window** (hidden while typing), with a button that opens the Groq page to create a free key. No need to edit `groq_key.txt` by hand anymore. A key pasted from the tray menu is used right away, without restarting.
- A missing key no longer opens the error window: the installation check opens instead.
- New `config.ini` option `setup_check_done` in `[overlay]` (set to `yes` after the first check).
- The check texts are translated into all 12 menu languages.

## v1.03
- **Windows .exe: no Python needed.** Download the zip from the Releases page, extract it and run `ReforgerVoiceTranslator.exe`.
- **The .exe is built automatically by GitHub Actions when a Release is published** (and on demand from the Actions tab), and attached to the Release.
- The program finds `config.ini`, `vocabulary.txt` and the key next to the `.exe`, and "Save and restart" in Settings works in the `.exe` too.
- README: how to download the `.exe` and what to do about the SmartScreen/antivirus warning.
- README: only 64-bit Windows is supported.

## v1.02
- **Menus in 12 languages: English, Portuguese (Brazil), Spanish, Russian, German, French, Polish, Czech, Ukrainian, Simplified Chinese, Italian and Turkish.** Pick one in Settings ("Menu language"). It covers the main window, the Settings window, the tray menu, the overlay warnings and the error messages.
- All interface texts are now in one file, `ui_text.py`, so translations are easy to fix or add.
- Input and output language lists now show each language written in itself (e.g. Deutsch, Русский, 日本語).
- Current version shown at the top of the README.
- The technical info window (log) stays in English.

## v1.01
- **On a crash or a missing library, a cmd window opens by itself with the error and the log.**
- **New tray option "Technical info window (log)": a live diagnostics console** (connection, captured sound output, detected phrases, Groq timing, filter drops, errors). It never shows what was said.
- Version number in the window title, the Settings window and the tray icon tooltip.

## v1.00
- **First version: WASAPI loopback capture, speech detection tuned for Arma Reforger noise, Groq Whisper transcription, Groq LLM translation with Google Translate fallback.**
- **Translucent in-game overlay with hotkeys (Ctrl+F8 / Ctrl+F9 / Ctrl+F10), tray icon and Settings window.**
- Input language (Auto or fixed) and output language (Brazilian Portuguese by default).
- Game vocabulary with about 440 Arma Reforger terms.
