# Arma Reforger Voice Translator

![Current version](https://img.shields.io/badge/version-v1.04-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)

**Current version: v1.04**. See [CHANGELOG.md](CHANGELOG.md) for what changed.

A lightweight Windows tool that listens to the voice chat of **Arma Reforger**, figures out the language of whoever is speaking, translates it into your language (**Brazilian Portuguese by default**, 20+ languages available), and shows the result as a translucent subtitle overlay on top of the game.

> **Anti-cheat safe by design.** The program never touches the game. It doesn't inject code or read game memory or files. It only listens to the PC's audio output, like a screen recorder does, and draws its own window on top. The only thing it reads about the game is the Windows process list, to know when the game is running.

---

## How it works

```
 PC audio output (WASAPI loopback)
        │
 [Thread 1] Capture ──► [Thread 2] Speech detection ──► [Thread 3] Transcription ──► [Thread 4] Translation ──► Overlay
                         (filters game noise)            (Groq Whisper, auto        (Groq LLM, Google
                                                          language detection)        Translate as fallback)
```

1. **Capture.** It records whatever the PC is playing through WASAPI loopback (`PyAudioWPatch`), so it works with a normal headset and needs no virtual audio cable.
2. **Speech detection, tuned for Arma Reforger.** The game is full of noise: helicopter rotors, truck and BTR engines, gunfire, explosions and wind. Each 30 ms frame must pass all of these checks:
   - Most of its energy is in the voice band (300–3400 Hz). The in-game VON uses Opus with a radio filter, so voices stay in this band.
   - It has a pitch (periodicity between 80 and 400 Hz). Human voices have one. Gunfire, wind and rotor noise don't.
   - It is louder than an **adaptive noise floor**, so a running engine or helicopter raises the bar.
   - The pitch varies over the phrase. Engines and turbines keep a **steady** pitch, and phrases with a near-constant pitch are thrown away.
   - Optional: `webrtcvad` must also agree, if it is installed.
3. **Live partial subtitles.** While someone is still talking, the whole phrase so far is re-sent every ~3 s. The partial translation shows in yellow with `...`. When the speaker stops, the full phrase is translated once more and the line turns white. No words get lost at chunk boundaries.
4. **Transcription.** It uses Groq's `whisper-large-v3-turbo`. The input language is detected automatically (**Auto**, the default) or can be fixed in Settings. The prompt includes Arma Reforger place names and vehicle names so the model spells them right.
5. **Hallucination filtering.** Whisper can "invent" text from noise. The program drops segments with a high `no_speech_prob`, a low `avg_logprob` or a high `compression_ratio`. It also drops known phantom phrases ("Thank you for watching", "Subtitles by Amara.org"...), repeated words, filler-only utterances ("ok", "yeah"), and immediate duplicates.
6. **Translation.** It uses a Groq-hosted LLM (`openai/gpt-oss-20b` by default) to translate into the chosen output language, with a military radio-operator style prompt: full translation, no summarizing, swearing kept as-is. Game names are passed per sentence (only the terms that actually appear in it, to save tokens) so they are never translated. When the output is Portuguese, a fixed glossary of game terms is added too. If Groq hits its limit or fails, it falls back to Google Translate through `deep-translator`.
7. **Overlay.** It draws a borderless, translucent, always-on-top mini chat. Each line has a language tag like `[EN]`, game names are highlighted in green, and new lines flash briefly. The overlay is click-through when locked, so it never steals focus from the game.

## Features

- Shows up automatically when Arma Reforger starts, and closes when the game closes.
- Global hotkeys:
  | Hotkey | Action |
  |---|---|
  | `Ctrl+F8` | Turn the overlay on or off. When off, it also stops listening, so no API quota is used. A small red dot marks that it is off. |
  | `Ctrl+F9` | Unlock to move or resize the overlay (drag it, use the ◢ corner), or lock it (click-through). |
  | `Ctrl+F10` | Clear the overlay. |
- Runs without a console window. A **system tray icon** offers Show window, Toggle overlay, Settings, Technical info, Check installation and Quit. **Technical info** opens a black console window with live diagnostics: connection, which sound output is captured, detected phrases, Groq timing and errors. It shows language and word counts, never what was said, and closing it doesn't close the translator.
- **Menus in 12 languages**: English, Português (Brasil), Español, Русский, Deutsch, Français, Polski, Čeština, Українська, 简体中文, Italiano and Türkçe. Pick one in Settings ("Menu language"). Texts live in `ui_text.py`, so fixing or adding a translation is easy.
- **Settings window** (from the tray icon) for the **input language** (Auto or a fixed one) and **output language**, opacity, font size, number of lines, display time, hotkeys and noise-rejection strength. It also has bars showing how much of today's **free Groq quota** has been used.
- **Installation check**: on the first run (and whenever the Groq key is missing) a window checks Windows 10/11 64-bit, the Visual C++ Redistributable, the internet and Groq connection, whether the key is valid, which sound output will be captured (with a warning for virtual audio such as Voicemeeter or VB-CABLE) and write permission in the folder. It explains every problem in simple words in the menu language, has a box to paste the key and a button to create one, and reminds you about borderless window mode and SmartScreen. Open it again any time from the tray icon (**Check installation...**).
- If the program crashes or a library is missing, a **cmd window opens by itself** showing the error and the log.
- On-overlay warnings: orange when the free quota is running low, red for errors, and a persistent "NO INTERNET CONNECTION" banner until the connection comes back.
- Can hide sentences that are already in the output language (e.g. people who speak your language).
- **Privacy:** no conversation history is saved. `log.txt` only records diagnostics (timestamp, language and word count), never what was said. Your own microphone is never captured.
- A **game vocabulary** of about 440 terms in `vocabulary.txt`: places on Everon, Arland and Kolguyev, vehicles, weapons, equipment, ranks, game modes, radio and tactical slang, and the NATO phonetic alphabet. You can edit it.

## Requirements

- Windows 10 or 11, **64-bit**. 32-bit Windows is not supported (Arma Reforger itself also needs 64-bit). The `.exe` is 64-bit.
- Python 3.10 or newer. Developed and used with 3.12 to 3.15.
- A free **Groq** API key from <https://console.groq.com>. No credit card needed.
- Arma Reforger in **Borderless Windowed** mode. Windows doesn't allow overlays on top of exclusive fullscreen.

The tool is light: the audio analysis takes under 1% of a single CPU core on an i7-3770. Transcription and translation run in the cloud.

## Download the .exe (easiest)

No Python needed.

1. Open the **Releases** page of this repository and download `ReforgerVoiceTranslator-vX.XX-windows.zip` from the latest release.
2. Extract the zip to a folder of your own (for example `Documents\ReforgerVoiceTranslator`). Keep `config.ini`, `vocabulary.txt` and `groq_key.example.txt` next to the `.exe`.
3. Run `ReforgerVoiceTranslator.exe`. The **installation check** opens: click **Get a free key**, create a key on the Groq site, then paste it in the box and click **Save**. Fix anything shown in red.
4. Click **Close**. The icon shows up next to the clock.

**Windows SmartScreen or your antivirus may warn about the .exe.** That is normal for small programs that are not code-signed. On the blue SmartScreen window, click **More info → Run anyway**. If you prefer, you can run from the source code instead (below), which does the same thing.

The `.exe` is built automatically by GitHub Actions (`.github/workflows/build-exe.yml`) every time a Release is published, and it can also be built by hand from the **Actions** tab (**Build Windows .exe → Run workflow**). The zip is then available as an artifact of that run.

## Installation (from source)

1. Install Python from <https://www.python.org/downloads/windows/> and tick **"Add python.exe to PATH"**.
2. Download or clone this repository.
3. Double-click **`install.bat`**. It installs `PyAudioWPatch`, `numpy`, `requests` and `deep-translator`, then tries `webrtcvad-wheels`, which is optional.
4. Create a Groq API key (**API Keys → Create API Key**). The installation check that opens on the first run has a box to paste it. You can also open `groq_key.txt` and paste the key on the last line (the program creates the file from `groq_key.example.txt` if it is missing).
   - Optional but recommended: in the Groq console, go to **Settings → Data Controls** and turn on **Zero Data Retention**.
5. Double-click **`Start Translator.bat`**. The tray icon appears next to the clock.

**Never commit `groq_key.txt`.** It is already in `.gitignore`.

## Testing without the game

With the game closed, the tool stays paused to save quota. Press `Ctrl+F8` to turn it on, then play a YouTube video of people talking in English or another language. Subtitles should appear 2–4 seconds after each phrase.

## Configuration

All options are in `config.ini`, with comments explaining each one. Most of them can also be changed in the Settings window. Key options:

| Section | Key | Meaning |
|---|---|---|
| `overlay` | `menu_language` | Language of the menus, Settings and warnings (default `english`) |
| `service` | `input_language` | Language of the speakers: `auto` (default) or e.g. `english`, `russian` |
| `service` | `output_language` | Subtitle language (default `portuguese`) |
| `service` | `transcription_model`, `translation_model` | Groq model IDs |
| `service` | `google_fallback` | Use Google Translate when Groq fails or hits its limit |
| `service` | `allowed_languages` | Only accept these languages (e.g. `english, russian`) |
| `service` | `ignore_words` | Ignore utterances made only of these words |
| `audio` | `min_voice_pitch` | Pitch strength needed to count as voice. Raise it if game noise gets through. |
| `audio` | `above_background` | How many times louder than the background noise a voice must be |
| `audio` | `min_pitch_variation` | Minimum pitch variation. Below this, the sound is treated as an engine. |
| `audio` | `update_every` | Seconds between partial-subtitle updates (keep ≥ 3 on the free tier) |
| `overlay` | `opacity`, `font_size`, `lines`, `hide_after` | Overlay look |
| `overlay` | `hide_output_language` | Hide lines already in the output language |
| `overlay` | `game_processes` | Process names that count as "game running" |
| `overlay` | `only_with_game` | Only listen while the game is running |

The overlay position is saved in `overlay_position.json`.

## Free-tier limits

The Groq free tier allows about 20 transcription requests per minute and a daily cap. The program spaces requests about 3 s apart, keeps only the newest version of each phrase in its queue, reads Groq's `x-ratelimit-*` headers to show usage, and switches translation to Google Translate when needed. Check your current limits at <https://console.groq.com/settings/limits>.

## Project files

| File | Purpose |
|---|---|
| `translator.py` | Entry point: audio capture, speech detection, transcription and translation threads, main window |
| `services.py` | Groq API client (OpenAI-compatible), Google fallback, languages, game vocabulary handling |
| `overlay.py` | Overlay window, global hotkeys, game process watcher |
| `tray.py` | System tray icon, using pure `ctypes` with no extra dependencies |
| `settings.py` | Settings window |
| `checkup.py` | Installation check window (first run, missing key, tray menu) |
| `ui_text.py` | All menu/Settings/warning texts in 12 languages |
| `config.ini` | Settings |
| `vocabulary.txt` | Game vocabulary. Format: `term` or `term = fixed translation` (Portuguese). |
| `groq_key.example.txt` | Template for your key file (`groq_key.txt`, never committed) |
| `install.bat` / `Start Translator.bat` | Installer and launcher (source version) |
| `.github/workflows/build-exe.yml` | Builds the Windows `.exe` with PyInstaller |

## Switching services

`services.py` talks to any **OpenAI-compatible** API. To use another provider, change `address`, `transcription_model` and `translation_model` in `config.ini`, and put that provider's key in `groq_key.txt`.

## Troubleshooting

- **Not sure what is wrong:** open **Check installation...** from the tray icon.
- **Nothing appears:** check that the game audio goes to your default output device. `log.txt` lists the loopback devices. To pick one by name, set `device` in `config.ini`.
- **Game noise turns into text:** raise `min_voice_pitch` (e.g. to `0.6`) or `above_background` (e.g. to `2.5`).
- **Quiet or distant voices are missed:** lower `above_background` and `min_volume`.
- **The overlay doesn't show in game:** switch the game to Borderless Windowed.

## Versions

Each update adds 0.01 to the version (v1.00, v1.01, v1.02...). The version shows in the window title, the Settings window and the tray icon tooltip. See [CHANGELOG.md](CHANGELOG.md) and the Releases page for what changed in each one.

## License

MIT. See [LICENSE](LICENSE).

## Disclaimer

This is an unofficial fan tool. It is not affiliated with or endorsed by Bohemia Interactive. Arma Reforger is a trademark of Bohemia Interactive a.s.
