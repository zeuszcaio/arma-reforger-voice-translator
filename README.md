# Arma Reforger Voice Translator

![Current version](https://img.shields.io/badge/version-v2.00-7c6cff) ![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)

**Current version: v2.00**. See [CHANGELOG.md](CHANGELOG.md) for what changed.

<p align="center">
  <a href="https://github.com/zeuszcaio/arma-reforger-voice-translator/releases/latest/download/ReforgerVoiceTranslator-Setup.exe"><img alt="Download for Windows" src="https://img.shields.io/badge/%E2%AC%87%20Download%20for%20Windows-Installer%20(.exe)-0078D4?style=for-the-badge&logo=windows&logoColor=white" height="56"></a>
</p>
<p align="center"><b><a href="https://github.com/zeuszcaio/arma-reforger-voice-translator/releases/latest/download/ReforgerVoiceTranslator-Setup.exe">Download ReforgerVoiceTranslator-Setup.exe</a></b> (Windows 10/11, 64-bit) · <a href="https://github.com/zeuszcaio/arma-reforger-voice-translator/releases/latest">all releases</a></p>

A lightweight Windows tool that listens to the voice chat of **Arma Reforger**, figures out the language of whoever is speaking, translates it into your language (**Brazilian Portuguese by default**, 20+ languages available), and shows the result as a translucent subtitle overlay on top of the game.

<p align="center"><img src="docs/main.png" width="720" alt="Main window"></p>
<p align="center"><img src="docs/overlay.png" width="560" alt="Subtitles on top of the game"></p>

> [!IMPORTANT]
> **Groq cut its free plan on December 14, 2026.** It now gives **100 requests per day to each model** (it was 2,000) and 10 per minute ([official table](https://console.groq.com/docs/rate-limits)). With the free Groq key alone, the translator handles **about 200 phrases per day**.
>
> **Going to play for hours? Add a free Deepgram key too.** It comes with US$ 200 of credit and needs no credit card. It is optional: open **Installation check → Deepgram (optional)**. More in [Free-tier limits](#free-tier-limits).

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
3. **Live partial subtitles, when the quota allows.** While someone is still talking, the whole phrase so far is re-sent every ~3 s and shows in yellow with `...`. When the speaker stops, the full phrase is translated once more and the line turns white. On Groq's small free plan this is off by default, and only finished phrases are sent (`live_updates`).
4. **Transcription.** It uses Groq's `whisper-large-v3-turbo`, then `whisper-large-v3` when the first one reaches its daily limit, or Deepgram Nova-3 if you add a Deepgram key. The input language is detected automatically (**Auto**, the default) or can be fixed in Settings. The prompt includes Arma Reforger place names and vehicle names so the model spells them right.
5. **Hallucination filtering.** Whisper can "invent" text from noise. The program drops segments with a high `no_speech_prob`, a low `avg_logprob` or a high `compression_ratio`. It also drops known phantom phrases ("Thank you for watching", "Subtitles by Amara.org"...), repeated words, filler-only utterances ("ok", "yeah"), and immediate duplicates.
6. **Translation.** It uses a Groq-hosted LLM (`openai/gpt-oss-20b` by default) to translate into the chosen output language, with a military radio-operator style prompt: full translation, no summarizing, swearing kept as-is. Game names are passed per sentence (only the terms that actually appear in it, to save tokens) so they are never translated. When the output is Portuguese, a fixed glossary of game terms is added too. If Groq hits its limit or fails, it falls back to Google Translate.
7. **Overlay.** It draws a borderless, translucent, always-on-top mini chat. Each line has a language tag like `[EN]`, game names are highlighted in green, and new lines flash briefly. The overlay is click-through when locked, so it never steals focus from the game.

## Features

- Shows up automatically when Arma Reforger starts, and closes 1 minute after the game closes (unless it comes back, for example after a crash).
- Global hotkeys:
  | Hotkey | Action |
  |---|---|
  | `Ctrl+F8` | Turn the overlay on or off. When off, it also stops listening, so no API quota is used. A small red dot marks that it is off. |
  | `Ctrl+F9` | Unlock to move or resize the overlay (drag it, use the ◢ corner), or lock it (click-through). |
  | `Ctrl+F10` | Clear the overlay. |
- Runs without a console window. A **system tray icon** offers Show window, Toggle overlay, Settings, Technical info, Check installation, Open my settings folder and Quit. **Technical info** opens a black console window with live diagnostics: connection, which sound output is captured, detected phrases, Groq timing and errors. It shows language and word counts, never what was said, and closing it doesn't close the translator.
- **Menus in 12 languages**: English, Português (Brasil), Español, Русский, Deutsch, Français, Polski, Čeština, Українська, 简体中文, Italiano and Türkçe. Pick one in Settings ("Menu language"). Texts live in `ui_text.py`, so fixing or adding a translation is easy.
- **Settings window** (from the tray icon) for the **input language** (Auto or a fixed one) and **output language**, opacity, font size, number of lines, display time, hotkeys and noise-rejection strength. It also has bars showing how much of today's **free Groq quota** has been used.
- **Main window**: on/off button, latest translations, sound level and free quota left.
- Follows the Windows sound output: you can plug in or change the headset while playing.
- **Installation check**: on the first run (and whenever the Groq key is missing) a window checks Windows 10/11 64-bit, the internet and Groq connection, whether the key is valid, which sound output will be captured (with a warning for virtual audio such as Voicemeeter or VB-CABLE) and write permission in the folder. It explains every problem in simple words in the menu language, has a box to paste the key and a button to create one, and reminds you about borderless window mode. Open it again any time from the tray icon (**Check installation...**).
- If the program crashes or a library is missing, a **cmd window opens by itself** showing the error and the log.
- On-overlay warnings: orange when the free quota is running low, red for errors, and a persistent "NO INTERNET CONNECTION" banner until the connection comes back.
- Can hide sentences that are already in the output language (e.g. people who speak your language).
- **Privacy:** no conversation history is saved. `log.txt` only records diagnostics (timestamp, language and word count), never what was said. Your own microphone is never captured.
- A **game vocabulary** of about 440 terms in `vocabulary.txt`: places on Everon, Arland and Kolguyev, vehicles, weapons, equipment, ranks, game modes, radio and tactical slang, and the NATO phonetic alphabet. You can edit it.

## Screens

| Settings | Installation check |
|---|---|
| <img src="docs/settings.png" width="430" alt="Settings"> | <img src="docs/check.png" width="380" alt="Installation check"> |

## Requirements

- Windows 10 or 11, **64-bit**. 32-bit Windows is not supported (Arma Reforger itself also needs 64-bit). The program is 64-bit.
- A free **Groq** API key from <https://console.groq.com>. No credit card needed.
- Optional, for long sessions: a free **Deepgram** key from <https://console.deepgram.com> (US$ 200 of credit, no card).
- Arma Reforger in **Borderless Windowed** mode. Windows doesn't allow overlays on top of exclusive fullscreen.

The tool is light: the audio analysis takes under 1% of a single CPU core on an i7-3770. Transcription and translation run in the cloud.

## Install (one file)

No Python needed.

1. Click the blue **Download for Windows** button at the top (or [this link](https://github.com/zeuszcaio/arma-reforger-voice-translator/releases/latest/download/ReforgerVoiceTranslator-Setup.exe)). It always downloads the latest installer, `ReforgerVoiceTranslator-Setup.exe`.
2. Run it. Pick your language, click **Next** until it finishes. No admin rights needed.
   - It installs the program in `%LOCALAPPDATA%\Programs\ReforgerVoiceTranslator` and creates icons on the **Desktop** and in the **Start menu**.
   - The language you pick in the installer becomes the menu language and the subtitle language. You can change both later in Settings.
3. The translator opens with the **installation check**. Click **Get a free key**, create a key on the Groq site, paste it in the box and click **Save**. Fix anything shown in red, then click **Close**.
4. The icon shows up next to the clock. Next time, just open **Reforger Voice Translator** from the Desktop or the Start menu.

**Updating:** download the new Setup and run it. Your settings and key are kept.

**Uninstalling:** Windows **Settings → Apps → Reforger Voice Translator → Uninstall** (or the uninstall icon in the Start menu). It asks whether to delete your settings and key too.

**Where your files are:** `config.ini`, your Groq key (`groq_key.txt`), `vocabulary.txt` and `log.txt` are in `%APPDATA%\ReforgerVoiceTranslator`. The tray menu has **Open my settings folder**.

**Windows SmartScreen or your antivirus may warn about the installer.** That is normal for small programs that are not code-signed. On the blue SmartScreen window, click **More info → Run anyway**.

The installer is built automatically by GitHub Actions (`.github/workflows/build-exe.yml`, with PyInstaller and Inno Setup) every time a Release is published. It can also be built by hand from the **Actions** tab (**Build Windows installer → Run workflow**); the installer is then available as an artifact of that run.

## Running from the source code (developers)

1. Install Python 3.10+ from <https://www.python.org/downloads/windows/> and tick **"Add python.exe to PATH"**.
2. Clone this repository and, in its folder, run `pip install -r requirements.txt` (optionally also `pip install webrtcvad-wheels`).
3. Run `pythonw translator.py` (or `python translator.py` to see the console). In this mode `config.ini`, the key and the log stay in the repository folder.
   - Optional but recommended: in the Groq console, go to **Settings → Data Controls** and turn on **Zero Data Retention**.

**Never commit `groq_key.txt`.** It is already in `.gitignore`.

## Testing without the game

With the game closed, the tool waits, to save quota. Click **Turn on** in the window (or press `Ctrl+F8`), then play a YouTube video of people talking in another language. The **Sound** bar should move, and subtitles should appear a few seconds after each phrase.

## Configuration

All options are in `config.ini` (in `%APPDATA%\ReforgerVoiceTranslator`; tray menu → **Open my settings folder**), with comments explaining each one. Most of them can also be changed in the Settings window. Key options:

| Section | Key | Meaning |
|---|---|---|
| `overlay` | `menu_language` | Language of the menus, Settings and warnings (default `english`) |
| `service` | `input_language` | Language of the speakers: `auto` (default) or e.g. `english`, `russian` |
| `service` | `output_language` | Subtitle language (default `portuguese`) |
| `service` | `transcription_model`, `translation_model` | Groq model IDs |
| `service` | `transcription_service` | `auto` (Deepgram if there is a key) or `groq` |
| `service` | `live_updates` | Translate while the person is still talking: `auto`, `yes` or `no` |
| `service` | `google_fallback` | Use Google Translate when Groq fails or hits its limit |
| `service` | `allowed_languages` | Only accept these languages (e.g. `english, russian`) |
| `service` | `ignore_words` | Ignore utterances made only of these words |
| `audio` | `min_voice_pitch` | Pitch strength needed to count as voice. Raise it if game noise gets through. |
| `audio` | `above_background` | How many times louder than the background noise a voice must be |
| `audio` | `min_pitch_variation` | Minimum pitch variation. Below this, the sound is treated as an engine. |
| `audio` | `update_every` | Seconds between partial-subtitle updates (only when `live_updates` allows it) |
| `overlay` | `opacity`, `font_size`, `lines`, `hide_after` | Overlay look |
| `overlay` | `hide_output_language` | Hide lines already in the output language |
| `overlay` | `game_processes` | Process names that count as "game running" |
| `overlay` | `only_with_game` | Only listen while the game is running |
| `overlay` | `close_with_game` | Close the translator 1 minute after the game closes |

The overlay position is saved in `overlay_position.json`.

## Free-tier limits

Since December 14, 2026, Groq's free plan gives **10 requests per minute and 100 per day to each model** ([official table](https://console.groq.com/docs/rate-limits)). One phrase uses one voice request and one translation request. To make them last, the program:

- sends only finished phrases, at least 6 s apart
- uses two models for voice and two for translation, about 200 phrases per day in total
- translates with Google when the Groq translation models run out
- reads Groq's `x-ratelimit-*` headers, shows what is left in the window and in Settings, and adapts by itself if your account has a bigger limit

If that is not enough, add a **Deepgram** key: **Installation check → Deepgram (optional)**. Its free credit is US$ 200, which at the [current price](https://deepgram.com/pricing) is hundreds of hours of speech, with no small daily limit. The translation keeps using Groq and Google.

## Project files

| File | Purpose |
|---|---|
| `translator.py` | Entry point: audio capture, speech detection, transcription and translation threads |
| `window.py` | Main window. Receives the messages from the other parts |
| `theme.py` | Colors, fonts and the drawn controls (buttons, switches, sliders) |
| `config.py` | Reads and saves `config.ini` and the key files, with a default for every option |
| `winutil.py` | Small Windows helpers: single instance, running programs, default sound output |
| `services.py` | Groq (OpenAI-compatible) and Deepgram clients, free quota, Google fallback, languages, game vocabulary handling |
| `overlay.py` | Overlay window, global hotkeys, game process watcher |
| `tray.py` | System tray icon, using pure `ctypes` with no extra dependencies |
| `settings.py` | Settings window |
| `checkup.py` | Installation check window (first run, missing key, tray menu) |
| `ui_text.py` | All menu/Settings/warning texts in 12 languages |
| `config.ini` | Settings |
| `vocabulary.txt` | Game vocabulary. Format: `term` or `term = fixed translation` (Portuguese). |
| `groq_key.example.txt` | Template for your key file (`groq_key.txt`, never committed) |
| `paths.py` | Where the program and your files live (`%APPDATA%\ReforgerVoiceTranslator` when installed) |
| `installer/translator.spec` | PyInstaller recipe for the `.exe` |
| `tests/` | Automatic tests, run on Windows by GitHub Actions |
| `installer/installer.iss` | Inno Setup script for the Windows installer |
| `.github/workflows/build-exe.yml` | Builds the `.exe` (PyInstaller) and the installer (Inno Setup) |

## Switching services

`services.py` talks to any **OpenAI-compatible** API. To use another provider, change `address`, `transcription_model` and `translation_model` in `config.ini`, and put that provider's key in `groq_key.txt`.

## Troubleshooting

- **Not sure what is wrong:** open **Check installation...** from the tray icon.
- **Nothing appears:** open the window (double-click the icon next to the clock) and look at the **Sound** bar while the game is making noise. If it doesn't move, pick your headset in **Settings → Speech detection → Sound output**.
- **It stops after a while with "free quota for today is over":** see [Free-tier limits](#free-tier-limits).
- **Game noise turns into text:** raise `min_voice_pitch` (e.g. to `0.6`) or `above_background` (e.g. to `2.5`).
- **Quiet or distant voices are missed:** lower `above_background` and `min_volume`.
- **The overlay doesn't show in game:** switch the game to Borderless Windowed.

## Versions

Small updates add 0.01 to the version. The version shows in the main window, the Settings window and the tray icon tooltip. See [CHANGELOG.md](CHANGELOG.md) and the Releases page for what changed in each one.

## License

MIT. See [LICENSE](LICENSE).

## Disclaimer

This is an unofficial fan tool. It is not affiliated with or endorsed by Bohemia Interactive. Arma Reforger is a trademark of Bohemia Interactive a.s.
