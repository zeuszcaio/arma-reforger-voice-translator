# -*- coding: utf-8 -*-
"""
Arma Reforger Voice Translator

How it works:
 1. Listens to the sound coming OUT of the PC (Windows loopback / WASAPI). It never touches the game.
 2. Splits out the parts with speech and ignores silence and noise.
 3. Sends each part to the online service: transcribes it (detects the language) and
    translates it into the output language (default: Brazilian Portuguese).
 4. Shows the original text and the translation in a window and on the in-game overlay.

Settings live in config.ini. The key lives in groq_key.txt.
"""

import configparser
import io
import os
import queue
import re
import sys
import threading
import time
import wave
import tkinter as tk
from tkinter import scrolledtext

from ui_text import t   # user interface texts in the chosen language (ui_text.py)

# Your files (config.ini, key, vocabulary.txt, log.txt) live in paths.DATA_DIR:
# %APPDATA%\ReforgerVoiceTranslator for the installed program. See paths.py.
from paths import APP_DIR, DATA_DIR as FOLDER, LOG_FILE, DEFAULTS_DIR
_log_started = False
_error_console_open = False


# ----------------------------------------------------------------------------
# Errors: the program runs without a console window, so when something goes
# wrong it opens a cmd window showing what happened and the log.
# ----------------------------------------------------------------------------

def open_cmd(command, title):
    import subprocess
    subprocess.Popen(f'cmd /k "chcp 65001 >nul & title {title} & {command}"',
                     creationflags=0x00000010, cwd=FOLDER)   # 0x10 = new console window


def open_log():
    """Black window with live technical info (option in the icon next to the clock).
    Closing this window does not close the translator."""
    open_cmd("color 0A & powershell -NoProfile -Command \"Get-Content -LiteralPath '" + LOG_FILE +
             "' -Encoding UTF8 -Wait -Tail 300\"", t("app") + " - " + t("cmd_log_title"))


def show_error(text):
    """Writes the error to log.txt and opens cmd with the error and the log (once per run)."""
    global _error_console_open
    if _log_started:
        print("\n===== ERROR =====\n" + text)
    else:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n===== ERROR =====\n" + text + "\n")
        except Exception:
            pass
    if _error_console_open:
        return
    _error_console_open = True
    try:
        open_cmd(f'type "{LOG_FILE}" & echo. & echo ======================================== & '
                 f'echo {t("cmd_error_line1")} & echo {t("cmd_error_line2")} & echo {LOG_FILE}',
                 t("app") + " - " + t("cmd_error_title"))
    except Exception:
        warn(text)


try:
    import numpy as np
    import pyaudiowpatch as pyaudio
    import services
    from services import is_yes
except ImportError as e:
    show_error(t("err_missing_lib", e=e, bat="pip install -r requirements.txt"))
    sys.exit(1)

try:
    import webrtcvad  # comes from the webrtcvad-wheels package (optional)
except ImportError:
    webrtcvad = None
TARGET_RATE = 16000        # the transcription service works with 16 kHz
FRAME_MS = 30              # the speech detector looks at 30 ms pieces
FRAME_SAMPLES = TARGET_RATE * FRAME_MS // 1000
_freqs = np.fft.rfftfreq(FRAME_SAMPLES, 1.0 / TARGET_RATE)
VOICE_BAND = (_freqs >= 300) & (_freqs <= 3400)
_MIN_LAG = TARGET_RATE // 400     # 400 Hz
_MAX_LAG = TARGET_RATE // 80      # 80 Hz


def periodicity(frame):
    """Returns (value, period). value: 0 = noise without rhythm, 1 = sound that repeats
    perfectly (voice/tone). period: how often (in samples) it repeats."""
    x = frame - frame.mean()
    n = len(x)
    spec = np.fft.rfft(x, 2 * n)
    auto = np.fft.irfft(spec * np.conj(spec))[:n]
    if auto[0] <= 0:
        return 0.0, 0
    # normalize by the overlap size so short lags are not favored
    auto = auto / auto[0] * (n / (n - np.arange(n)))
    part = auto[_MIN_LAG:_MAX_LAG]
    i = int(np.argmax(part))
    return float(part[i]), _MIN_LAG + i


# Phrases Whisper tends to "invent" when it only hears noise.
GHOST_PHRASES = {
    "obrigado", "obrigada", "obrigado por assistir", "thank you", "thanks", "thank you very much",
    "thank you for watching", "thanks for watching", "please subscribe", "subscribe",
    "you", "bye", "bye bye", "tchau", "okay", "ok", "oh", "ah", "uh", "um", "hmm", "mm",
    "so", "i'm sorry", "sorry", "yeah", "music", "applause", "laughter", "silence",
    "legendas pela comunidade amara.org", "subtitles by the amara.org community",
    "sous-titres réalisés para la communauté d'amara.org", "продолжение следует",
    "спасибо", "спасибо за просмотр", "gracias", "gracias por ver", "danke", "merci",
    "ご視聴ありがとうございました", "감사합니다", "谢谢观看", "字幕",
}


def normalize(text):
    t = text.lower().strip()
    t = re.sub(r"[\[\]\(\)♪*.,!?¡¿…\-\"']", " ", t)
    return " ".join(t.split())


def is_ghost(text, language, allowed_languages, recent, ignore=()):
    """True if the text looks invented by Whisper out of noise,
    or if it is just a short line with no content ("ok", "yeah")."""
    t = normalize(text)
    if len(t) < 2 or t in GHOST_PHRASES:
        return True
    if ignore and all(w in ignore for w in t.split()):
        return True
    if allowed_languages and language and language.lower() not in allowed_languages:
        return True
    words = t.split()
    # the same word repeated many times ("go go go go go go")
    if len(words) >= 6 and len(set(words)) <= 2:
        return True
    # exactly the same phrase as the last few times
    if len(words) <= 4 and recent.count(text.lower()) >= 2:
        return True
    return False


class Tee:
    """Sends everything printed to the console to log.txt as well."""

    def __init__(self, original, file):
        self.original = original
        self.file = file

    def write(self, text):
        for f in (self.original, self.file):
            try:
                f.write(text)
                f.flush()
            except Exception:
                pass

    def flush(self):
        pass


def disable_quick_edit():
    """If you click on a console window, Windows "freezes" the program until you press Esc
    (Quick Edit mode). This turns that mode off for this window only."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x40) | 0x80)
    except Exception:
        pass


def start_log():
    global _log_started
    disable_quick_edit()
    open(LOG_FILE, "w", encoding="utf-8").close()        # start a fresh log
    file = open(LOG_FILE, "a", encoding="utf-8")         # "a": the error window reads it too
    sys.stdout = Tee(sys.__stdout__, file)
    sys.stderr = Tee(sys.__stderr__, file)
    _log_started = True
    print(f"Reforger Voice Translator v{services.VERSION} started at", time.strftime("%Y-%m-%d %H:%M:%S"))

    def thread_error(args):
        import traceback
        show_error(t("err_thread", name=args.thread.name if args.thread else "?") + "\n" +
                   "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    threading.excepthook = thread_error


def read_config():
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(FOLDER, "config.ini"), encoding="utf-8")
    for section in ("service", "audio", "overlay"):
        if not cfg.has_section(section):
            cfg.add_section(section)
    return cfg


def read_key(cfg):
    file = cfg.get("service", "key_file", fallback="groq_key.txt")
    path = os.path.join(FOLDER, file)
    if not os.path.exists(path):
        # First run (e.g. downloaded from GitHub): create the file from the example.
        example = os.path.join(DEFAULTS_DIR, "groq_key.example.txt")
        if os.path.exists(example):
            import shutil
            shutil.copy(example, path)
        return None
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    return None


# ----------------------------------------------------------------------------
# Audio capture (loopback)
# ----------------------------------------------------------------------------

def find_device(p, wanted_name):
    """Finds the loopback of the sound output. If wanted_name is empty, uses the default output."""
    loopbacks = list(p.get_loopback_device_info_generator())
    print("Sound outputs found (loopback):")
    for d in loopbacks:
        print("  -", d["name"])
    if wanted_name:
        for d in loopbacks:
            if wanted_name.lower() in d["name"].lower():
                return d
        print(f"No output matching '{wanted_name}'. Using the default output.")
    return p.get_default_wasapi_loopback()


def to_16k_mono(block_int16, channels, rate):
    """Mixes the channels into one (mono) and converts to 16 kHz."""
    data = block_int16.astype(np.float32)
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    if rate != TARGET_RATE and len(data) > 0:
        n_out = int(len(data) * TARGET_RATE / rate)
        x_old = np.linspace(0.0, 1.0, num=len(data), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
        data = np.interp(x_new, x_old, data)
    return data


def to_wav(samples_float):
    """Turns the samples into an in-memory WAV file (to send to the service)."""
    samples = np.clip(samples_float, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TARGET_RATE)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


class PhraseQueue:
    """Holds what still has to be sent. For each phrase only the newest version matters:
    if the phrase grew before it was sent, the old version is replaced."""

    def __init__(self, maximum=4):
        self.items = {}            # phrase_id -> (final, data)
        self.maximum = maximum
        self.cond = threading.Condition()

    def put(self, phrase_id, final, data):
        with self.cond:
            old = self.items.get(phrase_id)
            if old and old[0] and not final:
                return             # already has the final version, ignore a late partial
            self.items[phrase_id] = (final, data)
            # If too much piled up (service is slow), drop the oldest phrases.
            while len(self.items) > self.maximum:
                self.items.pop(min(self.items))
            self.cond.notify()

    def get(self):
        with self.cond:
            while not self.items:
                self.cond.wait()
            phrase_id = min(self.items)
            final, data = self.items.pop(phrase_id)
            return phrase_id, final, data

    def refresh(self, phrase_id, final, data):
        """If a newer version of this phrase arrived while waiting, use it."""
        with self.cond:
            if phrase_id in self.items:
                return self.items.pop(phrase_id)
        return final, data


# ----------------------------------------------------------------------------
# Thread 1: capture (only reads audio, never blocks waiting for analysis)
# ----------------------------------------------------------------------------

class Capture(threading.Thread):
    def __init__(self, device_name, audio_queue, screen_queue):
        super().__init__(daemon=True)
        self.device_name = device_name
        self.audio_queue = audio_queue
        self.screen_queue = screen_queue
        self.stop = False

    def run(self):
        p = pyaudio.PyAudio()
        try:
            dev = find_device(p, self.device_name)
        except Exception as e:
            self.screen_queue.put(("error", t("err_find_output", e=e)))
            return
        channels = int(dev["maxInputChannels"])
        rate = int(dev["defaultSampleRate"])
        self.screen_queue.put(("status", t("status_listening_dev", name=dev["name"])))
        stream = p.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                        input=True, input_device_index=dev["index"],
                        frames_per_buffer=int(rate * 0.1))
        while not self.stop:
            try:
                raw = stream.read(int(rate * 0.1), exception_on_overflow=False)
            except Exception as e:
                self.screen_queue.put(("error", t("err_read_audio", e=e)))
                time.sleep(1)
                continue
            self.audio_queue.put((raw, channels, rate))
        stream.stop_stream()
        stream.close()
        p.terminate()


# ----------------------------------------------------------------------------
# Thread 2: analysis (separates spoken phrases from game noise)
# ----------------------------------------------------------------------------

class Listener(threading.Thread):
    """Receives audio from the capture thread and splits it into phrases.

    While the person is talking, every few seconds it sends the WHOLE phrase so far
    (partial). When they stop talking, it sends the complete phrase (final). This way
    no word is lost at a cut, and the subtitle keeps getting corrected.

    Filters designed for Arma Reforger:
      - voice band (300-3400 Hz): the game's VON (Opus + radio effect) sits in this band;
        rotors, wind and explosions have a lot of low-frequency energy.
      - voice pitch (80-400 Hz): a voice vibrates with a rhythm; gunfire, wind, rotors and
        radio static don't.
      - adaptive background: a running truck/BTR/helicopter engine "raises the floor";
        only what stays above that floor counts as speech.
      - changing pitch: engines have a FIXED pitch; human voices go up and down. A phrase
        whose pitch barely moves is dropped.
    """

    def __init__(self, cfg, audio_queue, out_queue, screen_queue):
        super().__init__(daemon=True)
        self.audio_queue = audio_queue
        self.out_queue = out_queue
        self.screen_queue = screen_queue
        self.paused = False
        self.stop = False

        a = cfg["audio"]
        self.min_volume = a.getfloat("min_volume", 300.0)
        self.end_silence = a.getfloat("silence_to_cut", 0.6)
        self.min_speech = a.getfloat("min_speech", 0.4)
        self.update_every = a.getfloat("update_every", 3.0)
        self.max_phrase = a.getfloat("max_phrase", 15.0)
        self.min_pitch = a.getfloat("min_voice_pitch", 0.5)
        self.above_background = a.getfloat("above_background", 2.0)
        self.min_variation = a.getfloat("min_pitch_variation", 0.03)
        sens = a.getint("detector_sensitivity", 3)
        self.vad = webrtcvad.Vad(sens) if webrtcvad else None
        self.next_id = 1
        self.background = self.min_volume / 2      # background noise level (adaptive)

    def analyze(self, frame):
        """Returns (is_speech, pitch_period). period 0 = no pitch."""
        spectrum = np.abs(np.fft.rfft(frame)) ** 2
        total = float(spectrum[1:].sum()) + 1e-9
        band = float(spectrum[VOICE_BAND].sum())
        voice_volume = (band / len(frame)) ** 0.5 * 0.7      # ~RMS of the voice band only

        # Adaptive background: drops fast when it gets quiet, rises slowly (~8 s)
        # when there is continuous noise (engine, rotor, rain).
        if voice_volume < self.background:
            self.background = 0.8 * self.background + 0.2 * voice_volume
        else:
            self.background = 0.996 * self.background + 0.004 * voice_volume
        self.background = max(self.background, 1.0)

        if voice_volume < self.min_volume:
            return False, 0
        if voice_volume < self.background * self.above_background:
            return False, 0
        if band / total < 0.5:
            return False, 0
        value, period = periodicity(frame)
        if value < self.min_pitch:
            return False, 0
        if self.vad is not None:
            pcm = np.clip(frame, -32768, 32767).astype(np.int16).tobytes()
            if not self.vad.is_speech(pcm, TARGET_RATE):
                return False, 0
        return True, period

    def engine_pitch(self, periods):
        """True if the pitch stayed practically still (engine/turbine), not a voice."""
        if len(periods) < 15:
            return False
        p = np.array(periods[-60:], dtype=float)
        p = p[np.abs(p - np.median(p)) < 0.5 * np.median(p)]    # ignore octave errors
        if len(p) < 10:
            return False
        return float(np.std(p) / np.mean(p)) < self.min_variation

    def run(self):
        per_sec = 1000 / FRAME_MS
        f_end = int(self.end_silence * per_sec)
        f_min = int(self.min_speech * per_sec)
        f_update = int(self.update_every * per_sec)
        f_max = int(self.max_phrase * per_sec)
        max_pre = int(0.3 * per_sec)

        leftover = np.zeros(0, dtype=np.float32)
        pre_speech = []        # a little bit before the speech starts
        phrase = []            # frames of the current phrase
        periods = []           # pitch of each speech frame
        talking = False
        speech_frames = silence_frames = 0
        last_sent = 0
        sent_partial = False

        def start(initial_frames):
            nonlocal phrase, talking, speech_frames, silence_frames, last_sent
            nonlocal sent_partial, periods
            phrase = list(initial_frames)
            talking = True
            speech_frames = len(phrase)
            silence_frames = 0
            last_sent = 0
            sent_partial = False
            periods = []

        def worth_sending():
            return (speech_frames >= f_min and speech_frames >= 0.3 * len(phrase)
                    and not self.engine_pitch(periods))

        while not self.stop:
            raw, channels, rate = self.audio_queue.get()
            if self.paused:
                phrase, talking, leftover = [], False, np.zeros(0, dtype=np.float32)
                continue
            block = np.frombuffer(raw, dtype=np.int16)
            leftover = np.concatenate([leftover, to_16k_mono(block, channels, rate)])

            while len(leftover) >= FRAME_SAMPLES:
                frame = leftover[:FRAME_SAMPLES]
                leftover = leftover[FRAME_SAMPLES:]
                speech, period = self.analyze(frame)

                if not talking:
                    pre_speech.append(frame)
                    if len(pre_speech) > max_pre:
                        pre_speech.pop(0)
                    if speech:
                        start(pre_speech)
                        periods.append(period)
                        pre_speech = []
                    continue

                phrase.append(frame)
                if speech:
                    speech_frames += 1
                    silence_frames = 0
                    periods.append(period)
                else:
                    silence_frames += 1

                if silence_frames >= f_end:
                    # The person stopped talking: send the complete phrase.
                    if sent_partial or worth_sending():
                        self.send(phrase, final=True)
                    talking = False
                    phrase = []
                    self.next_id += 1
                elif len(phrase) >= f_max:
                    # Phrase too long: close it at a quiet point (between words)
                    # and the rest becomes the start of the next phrase. Nothing is dropped.
                    window = min(17, len(phrase) - 1)
                    volumes = [float(np.mean(q ** 2)) for q in phrase[-window:]]
                    cut = len(phrase) - window + int(np.argmin(volumes)) + 1
                    if sent_partial or worth_sending():
                        self.send(phrase[:cut], final=True)
                    self.next_id += 1
                    start(phrase[cut:])
                elif len(phrase) - last_sent >= f_update and worth_sending():
                    # Still talking: send what we have so far to show the partial subtitle.
                    self.send(phrase, final=False)
                    last_sent = len(phrase)
                    sent_partial = True

    def send(self, frames, final):
        seconds = len(frames) * FRAME_MS / 1000
        print(f"[{time.strftime('%H:%M:%S')}] [voice] phrase {self.next_id}: "
              f"{'complete' if final else 'partial'}, {seconds:.1f}s of audio, background={self.background:.0f}")
        self.out_queue.put(self.next_id, final, to_wav(np.concatenate(frames)))


# ----------------------------------------------------------------------------
# Thread 3: transcription (audio -> text) and Thread 4: translation (text -> output language)
# Kept separate so translating one phrase never delays transcribing the next.
# ----------------------------------------------------------------------------

class Transcriber(threading.Thread):
    def __init__(self, cfg, service, in_queue, text_queue, screen_queue):
        super().__init__(daemon=True)
        self.service = service
        self.in_queue = in_queue
        self.text_queue = text_queue
        self.screen_queue = screen_queue
        self.interval = cfg["service"].getfloat("min_interval", 3.0)
        self.last = 0.0
        self.context = ""      # end of the previous phrases, helps Whisper
        self.recent = []       # last phrases, to catch invented repetitions
        self.last_final = ""
        self.last_final_time = 0.0
        self.allowed = [l.strip().lower() for l in
                        cfg["service"].get("allowed_languages", "").split(",") if l.strip()]
        self.ignore = {normalize(w) for w in cfg["service"].get(
            "ignore_words", "").split(",") if w.strip()}
        self.hide_output = is_yes(cfg["overlay"].get("hide_output_language", "yes"))

    def run(self):
        while True:
            phrase_id, final, wav = self.in_queue.get()
            self.screen_queue.put(("limit", self.service.limit_warning()))
            wait = self.interval - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)   # respect the free plan limit
                final, wav = self.in_queue.refresh(phrase_id, final, wav)
            self.last = time.time()
            try:
                started = time.time()
                text, language = self.service.transcribe(wav, self.context)
                self.screen_queue.put(("connection", True))
                text = (text or "").strip()
                # Only the language and timing are shown; what was said never goes to the log.
                print(f"[{time.strftime('%H:%M:%S')}] [groq] transcription of phrase {phrase_id}: "
                      f"{time.time() - started:.1f}s, language={language or '?'}, words={len(text.split())}")
                if is_ghost(text, language, self.allowed, self.recent, self.ignore):
                    print(f"[{time.strftime('%H:%M:%S')}] [filter] phrase {phrase_id} dropped "
                          "(noise, invented phrase or just 'ok/yeah')")
                    if final:
                        self.screen_queue.put(("remove", phrase_id))
                    continue
                if final:
                    # Same phrase repeated right after (e.g. radio and direct voice together):
                    # show it only once.
                    if (normalize(text) == self.last_final
                            and time.time() - self.last_final_time < 15):
                        self.screen_queue.put(("remove", phrase_id))
                        continue
                    self.last_final = normalize(text)
                    self.last_final_time = time.time()
                    self.context = (self.context + " " + text)[-200:]
                    self.recent = (self.recent + [text.lower()])[-5:]
                if self.hide_output and services.same_language(language, self.service.output):
                    # Already in the output language: no subtitle needed.
                    self.screen_queue.put(("remove", phrase_id))
                    continue
                self.text_queue.put(phrase_id, final, (language or "?", text))
            except services.RateLimitError as e:
                self.screen_queue.put(("status", t("limit_wait", s=f"{e.wait:.0f}")))
                self.screen_queue.put(("limit", self.service.limit_warning()))
                time.sleep(e.wait)
            except services.CONNECTION_ERRORS:
                self.screen_queue.put(("connection", False))
                time.sleep(3)
            except Exception as e:
                self.screen_queue.put(("error", t("err_transcription", e=e)))
                time.sleep(2)


class Translator(threading.Thread):
    def __init__(self, service, text_queue, screen_queue):
        super().__init__(daemon=True)
        self.service = service
        self.text_queue = text_queue
        self.screen_queue = screen_queue

    def run(self):
        while True:
            phrase_id, final, (language, text) = self.text_queue.get()
            try:
                if services.same_language(language, self.service.output):
                    translation = text
                else:
                    started = time.time()
                    translation = self.service.translate(text, language)
                    via = "Google" if translation.endswith("(G)") else "Groq"
                    print(f"[{time.strftime('%H:%M:%S')}] [translation] phrase {phrase_id} via {via}: "
                          f"{time.time() - started:.1f}s")
                if final:
                    # Never log what was said (privacy), only that a phrase arrived.
                    print(f"[phrase] {time.strftime('%H:%M:%S')} language={language} words={len(text.split())}")
                self.screen_queue.put(("phrase", phrase_id, final, language, text, translation))
                self.screen_queue.put(("status", t("status_ok")))
                self.screen_queue.put(("limit", self.service.limit_warning()))
            except services.CONNECTION_ERRORS:
                self.screen_queue.put(("connection", False))
                time.sleep(3)
            except Exception as e:
                self.screen_queue.put(("error", t("err_translation", e=e)))
                time.sleep(1)


# ----------------------------------------------------------------------------
# Window
# ----------------------------------------------------------------------------

class Window:
    MAX_LINES = 40

    def __init__(self, root, listener, screen_queue, overlay=None):
        self.root = root
        self.listener = listener
        self.screen_queue = screen_queue
        self.overlay = overlay
        self.service = None
        self.only_with_game = False
        self.turned_off_manually = False
        self.game_seen = False
        self.connected = None
        self.last_warning = ""
        self.settings_window = None
        self.check_window = None
        self.lines = {}    # id -> (time, final, language, original, translation)

        root.title(f"{t('app')} v{services.VERSION}")
        root.geometry("720x480")
        root.configure(bg="#1e1e1e")

        top = tk.Frame(root, bg="#1e1e1e")
        top.pack(fill="x", padx=8, pady=6)
        self.button = tk.Button(top, text=t("btn_pause"), width=12, command=self.toggle)
        self.button.pack(side="left")
        tk.Button(top, text=t("btn_clear"), width=12, command=self.clear).pack(side="left", padx=6)
        self.status = tk.Label(top, text=t("status_starting"), fg="#bbbbbb", bg="#1e1e1e", anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=8)

        self.text = scrolledtext.ScrolledText(root, wrap="word", bg="#111111", fg="#dddddd",
                                              font=("Segoe UI", 12), insertbackground="white")
        self.text.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.text.tag_config("original", foreground="#999999", font=("Segoe UI", 10))
        self.text.tag_config("translation", foreground="#ffffff", font=("Segoe UI", 14, "bold"))
        self.text.tag_config("partial", foreground="#ffd866", font=("Segoe UI", 14, "bold"))
        self.text.configure(state="disabled")

        root.after(100, self.update)

    def hide(self):
        self.root.withdraw()

    def open_settings(self):
        import settings
        if self.settings_window and self.settings_window.window.winfo_exists():
            self.settings_window.window.lift()
            return
        self.settings_window = settings.SettingsWindow(
            self.root, self.restart, lambda: dict(self.service.quota) if self.service else {})

    def open_check(self):
        import checkup
        if self.check_window and self.check_window.window.winfo_exists():
            self.check_window.window.lift()
            return
        self.check_window = checkup.CheckWindow(self.root, read_config(), on_key_saved=self.key_saved)

    def key_saved(self, key):
        """A new key was pasted in the installation check: use it right away."""
        if self.service:
            self.service.session.headers["Authorization"] = f"Bearer {key}"

    def restart(self):
        """Opens the translator again (with the new settings) and closes this one."""
        import subprocess
        print("[settings] saved, restarting")
        if getattr(sys, "frozen", False):       # running as the .exe
            subprocess.Popen([sys.executable, "--wait"], cwd=APP_DIR)
        else:
            subprocess.Popen([sys.executable, os.path.join(APP_DIR, "translator.py"), "--wait"], cwd=APP_DIR)
        self.root.destroy()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()

    def toggle(self, pause=None):
        self.listener.paused = (not self.listener.paused) if pause is None else pause
        self.button.configure(text=t("btn_resume") if self.listener.paused else t("btn_pause"))
        self.status.configure(text=t("status_paused") if self.listener.paused else t("status_listening"))

    def clear(self):
        self.lines.clear()
        self.draw()
        if self.overlay:
            self.overlay.clear()

    def hotkey(self, name):
        if not self.overlay:
            return
        if name == "toggle":
            if self.overlay.visible:
                self.overlay.show(False)
                self.overlay.dot(True)           # small discreet dot: "translator is off"
                self.turned_off_manually = True
                self.toggle(pause=True)          # off = does not use the free quota
            else:
                self.overlay.dot(False)
                self.overlay.show(True)
                self.turned_off_manually = False
                self.toggle(pause=False)
        elif name == "lock_move":
            self.overlay.toggle_lock()
            self.status.configure(text=t("overlay_locked") if self.overlay.locked
                                  else t("overlay_move"))
        elif name == "clear":
            self.clear()

    def game(self, running):
        if running:
            self.game_seen = True
            if not self.turned_off_manually:
                if self.overlay:
                    self.overlay.show(True)
                self.toggle(pause=False)
            self.status.configure(text=t("game_detected"))
        else:
            if self.game_seen:
                # The game was open and now it closed: the translator closes too.
                print("[game] closed, shutting down the translator")
                self.root.destroy()
                return
            if self.overlay:
                self.overlay.show(False)
            if self.only_with_game:
                self.toggle(pause=True)   # no game: don't use the quota

    def draw(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for phrase_id in sorted(self.lines):
            when, final, language, original, translation = self.lines[phrase_id]
            self.text.insert("end", f"{when} [{language}] {original}\n", "original")
            if final:
                self.text.insert("end", f"{translation}\n\n", "translation")
            else:
                self.text.insert("end", f"{translation} ...\n\n", "partial")
        self.text.see("end")
        self.text.configure(state="disabled")

    def update(self):
        changed = False
        try:
            while True:
                item = self.screen_queue.get_nowait()
                if item[0] in ("status", "error"):
                    self.status.configure(text=item[1])
                    if item[1] != t("status_ok"):
                        print("[status]", item[1])
                    if item[0] == "error" and self.overlay:
                        self.overlay.error_warning(item[1])     # errors show on the overlay
                elif item[0] == "tray":
                    print("[tray]", item[1])
                    if item[1] == "show":
                        self.show_window()
                    elif item[1] == "quit":
                        self.root.destroy()
                        return
                    elif item[1] == "settings":
                        self.open_settings()
                    elif item[1] == "log":
                        open_log()
                    elif item[1] == "check":
                        self.open_check()
                    elif item[1] == "folder":
                        os.startfile(FOLDER)      # config.ini, key, vocabulary.txt, log.txt
                    else:
                        self.hotkey(item[1])
                elif item[0] == "connection":
                    if item[1] != self.connected:
                        self.connected = item[1]
                        print(f"[{time.strftime('%H:%M:%S')}] [connection]",
                              "OK, connected to Groq" if item[1] else "LOST, no internet")
                        if self.overlay:
                            self.overlay.connection_warning(item[1])
                elif item[0] == "limit":
                    if item[1] != self.last_warning:
                        self.last_warning = item[1]
                        if item[1]:
                            print("[limit]", item[1])
                    if self.overlay:
                        self.overlay.limit_warning(item[1])
                elif item[0] == "key":
                    print("[hotkey]", item[1])
                    self.hotkey(item[1])
                elif item[0] == "game":
                    print("[game]", "running" if item[1] else "closed")
                    self.game(item[1])
                elif item[0] == "remove":
                    changed = self.lines.pop(item[1], None) is not None or changed
                    if self.overlay:
                        self.overlay.remove(item[1])
                elif item[0] == "phrase":
                    _, phrase_id, final, language, original, translation = item
                    old = self.lines.get(phrase_id)
                    if old and old[1] and not final:
                        continue   # already has the final version, ignore a late partial
                    when = old[0] if old else time.strftime("%H:%M:%S")
                    self.lines[phrase_id] = (when, final, language, original, translation)
                    if self.overlay:
                        self.overlay.phrase(phrase_id, final, language, original, translation)
                    while len(self.lines) > self.MAX_LINES:
                        self.lines.pop(min(self.lines))
                    changed = True
        except queue.Empty:
            pass
        if changed:
            self.draw()
        self.root.after(100, self.update)


def main():
    if "--wait" in sys.argv:
        time.sleep(2)     # wait for the old translator to close (restart from Settings)
    start_log()
    cfg = read_config()
    print("Settings loaded.")
    key = read_key(cfg)
    first_run = not is_yes(cfg["overlay"].get("setup_check_done", "no"))
    if not key or first_run:
        # Installation check: first run, or the key is missing (it has a box to paste the key).
        import checkup
        print("Opening the installation check" + (" (first run)." if first_run else " (no key)."))
        key = checkup.run_blocking(cfg)
        if first_run:
            try:
                import settings
                settings.save_values({("overlay", "setup_check_done"): "yes"})
            except Exception as e:
                print("Could not save setup_check_done:", e)
        if not key:
            print("Service key not found. Closing.")
            sys.exit(0)

    if webrtcvad is None:
        print("Using the simple speech detector (volume + voice band + pitch).")

    audio_queue = queue.Queue()     # capture -> analysis
    phrase_queue = PhraseQueue()    # analysis -> transcription
    text_queue = PhraseQueue()      # transcription -> translation
    screen_queue = queue.Queue()    # everything -> window

    service = services.Service(cfg, key)
    capture = Capture(cfg["audio"].get("device", "").strip(), audio_queue, screen_queue)
    listener = Listener(cfg, audio_queue, phrase_queue, screen_queue)
    only_with_game = is_yes(cfg["overlay"].get("only_with_game", "yes"))
    if only_with_game:
        listener.paused = True    # starts paused; turns on when the game opens
        print("Game-only mode: listening starts when Arma Reforger opens (or Ctrl+F8).")
    for thread in (capture, listener, Transcriber(cfg, service, phrase_queue, text_queue, screen_queue),
                   Translator(service, text_queue, screen_queue)):
        thread.start()
    print("Capture, analysis, transcription and translation started (4 threads).")

    root = tk.Tk()

    def window_error(kind, value, tb):
        import traceback
        show_error(t("err_window") + "\n" + "".join(traceback.format_exception(kind, value, tb)))
    root.report_callback_exception = window_error
    overlay = None
    try:
        import overlay as overlay_module
        overlay = overlay_module.Overlay(root, cfg, FOLDER)
        c = cfg["overlay"]
        keys = {
            "toggle": c.get("hotkey_toggle", "ctrl+f8"),
            "lock_move": c.get("hotkey_lock_move", "ctrl+f9"),
            "clear": c.get("hotkey_clear", "ctrl+f10"),
        }
        overlay_module.Hotkeys(keys, screen_queue).start()
        overlay_module.GameWatcher(c.get("game_processes", "").split(","), screen_queue).start()
        if is_yes(c.get("always_show", "no")):
            overlay.show(True)
        print("Hotkeys: %s on/off | %s lock/move | %s clear" % (
            keys["toggle"], keys["lock_move"], keys["clear"]))
    except Exception:
        import traceback
        show_error(t("err_overlay") + "\n" + traceback.format_exc())
    window = Window(root, listener, screen_queue, overlay)
    window.service = service
    window.only_with_game = only_with_game
    window.toggle(pause=listener.paused)

    tray = None
    try:
        import tray as tray_module
        tray = tray_module.Tray(screen_queue, f"{t('app')} v{services.VERSION}")
        tray.start()
    except Exception:
        import traceback
        show_error(t("err_tray") + "\n" + traceback.format_exc())
    # Closing the window with X only hides it; to quit, use the icon next to the clock.
    root.protocol("WM_DELETE_WINDOW", window.hide if tray else root.destroy)
    if tray and not is_yes(cfg["overlay"].get("show_window_on_start", "no")):
        root.withdraw()
    print("Ready. The translator icon is next to the Windows clock.")
    root.mainloop()
    capture.stop = True
    listener.stop = True
    if tray:
        tray.close()
        time.sleep(0.3)
    os._exit(0)


def warn(text):
    """Shows a Windows message box (the program runs without a console window)."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, t("app"), 0x30)
    except Exception:
        print(text)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback
        show_error(t("err_fatal") + "\n\n" + traceback.format_exc())
