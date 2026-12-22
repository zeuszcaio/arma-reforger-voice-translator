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

import io
import os
import queue
import re
import sys
import threading
import time
import wave
import tkinter as tk

from ui_text import t   # user interface texts in the chosen language (ui_text.py)

# Your files (config.ini, key, vocabulary.txt, log.txt) live in paths.DATA_DIR:
# %APPDATA%\ReforgerVoiceTranslator for the installed program. See paths.py.
from paths import APP_DIR, DATA_DIR as FOLDER, LOG_FILE
_log_started = False
_error_console_open = False


# ----------------------------------------------------------------------------
# Errors: the program runs without a console window, so when something goes
# wrong it opens a cmd window showing what happened and the log.
# ----------------------------------------------------------------------------

def open_cmd(command, title):
    import subprocess
    for c in "&|<>^%\"":            # characters with a meaning of their own in cmd
        title = title.replace(c, " ")
    subprocess.Popen(f'cmd /k "chcp 65001 >nul & title {title} & {command}"',
                     creationflags=0x00000010, cwd=FOLDER)   # 0x10 = new console window


def open_log():
    """Black window with live technical info (option in the icon next to the clock).
    Closing this window does not close the translator."""
    open_cmd("color 0A & powershell -NoProfile -Command \"Get-Content -LiteralPath '" + LOG_FILE.replace("'", "''") +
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
    import requests  # noqa: F401  (checked here so a missing library shows a clear message)
    import config
    import services
    import winutil
    from config import is_yes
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


PROMPT_START = "arma reforger radio chatter"      # Whisper may repeat its own hint back


def is_ghost(text, language, allowed_languages, recent, ignore=()):
    """True if the text looks invented by Whisper out of noise,
    or if it is just a short line with no content ("ok", "yeah")."""
    t = normalize(text)
    if len(t) < 2 or t in GHOST_PHRASES or t.startswith(PROMPT_START):
        return True
    if ignore and all(w in ignore for w in t.split()):
        return True
    if allowed_languages and language and services.language_name(language) not in allowed_languages:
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


# ----------------------------------------------------------------------------
# Audio capture (loopback)
# ----------------------------------------------------------------------------

_last_outputs = None


def find_device(p, wanted_name):
    """Finds the loopback of the sound output. If wanted_name is empty, uses the default output."""
    global _last_outputs
    loopbacks = list(p.get_loopback_device_info_generator())
    names = [d["name"] for d in loopbacks]
    if names != _last_outputs:             # it looks again every 3 s while there is no output
        _last_outputs = names
        print("Sound outputs found (loopback):", "".join("\n  - " + n for n in names) or "none")
    if wanted_name:
        for d in loopbacks:
            if wanted_name.lower() in d["name"].lower():
                return d
        print(f"No output matching '{wanted_name}'. Using the default output.")
    return p.get_default_wasapi_loopback()


class Resampler:
    """Mixes the channels into one (mono) and converts to 16 kHz, block after block, without
    clicks between blocks. Frequencies that don't fit in 16 kHz are filtered out first;
    otherwise they would come back as hiss on top of the voice."""

    def __init__(self, channels, rate):
        self.channels, self.rate = channels, rate
        self.taps = None
        if rate > TARGET_RATE:
            n = int(rate / TARGET_RATE * 12) | 1
            k = np.arange(n) - n // 2
            taps = np.sinc(2 * 7200 / rate * k) * np.hamming(n)
            self.taps = (taps / taps.sum()).astype(np.float32)
            self.tail = np.zeros(n - 1, dtype=np.float32)
        self.last = np.zeros(0, dtype=np.float32)     # samples not used yet
        self.pos = 0.0                                # where the next output sample is

    def process(self, block_int16):
        data = block_int16.astype(np.float32)
        if self.channels > 1:
            # In 5.1/7.1 headsets the voice is only in one or two channels: a plain average
            # of 8 channels would make it 4 times quieter.
            data = data[:len(data) // self.channels * self.channels].reshape(-1, self.channels)
            data = data.sum(axis=1) / 2
        if self.rate == TARGET_RATE or not len(data):
            return data
        if self.taps is not None:
            data = np.concatenate([self.tail, data])
            self.tail = data[-(len(self.taps) - 1):]
            data = np.convolve(data, self.taps, "valid")
        data = np.concatenate([self.last, data])
        step = self.rate / TARGET_RATE
        count = max(0, int(np.ceil((len(data) - 1 - self.pos) / step)))
        where = self.pos + step * np.arange(count)
        out = np.interp(where, np.arange(len(data)), data).astype(np.float32)
        following = self.pos + step * count
        used = min(int(following), len(data) - 1)
        self.last, self.pos = data[used:], following - used
        return out


def to_16k_mono(block_int16, channels, rate):
    """Converts a single block (see Resampler)."""
    return Resampler(channels, rate).process(block_int16)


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
        """Returns the ids of the phrases that were dropped because too much piled up."""
        dropped = []
        with self.cond:
            old = self.items.get(phrase_id)
            if old and old[0] and not final:
                return dropped     # already has the final version, ignore a late partial
            self.items[phrase_id] = (final, data)
            # If too much piled up (service is slow), drop the oldest phrases.
            while len(self.items) > self.maximum:
                oldest = min(self.items)
                self.items.pop(oldest)
                dropped.append(oldest)
            self.cond.notify()
        return dropped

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
    """Records what the PC plays. If the headset is unplugged, changed or not there yet,
    it opens the right sound output again by itself."""

    def __init__(self, device_name, audio_queue, screen_queue):
        super().__init__(daemon=True, name="Capture")
        self.device_name = device_name
        self.audio_queue = audio_queue
        self.screen_queue = screen_queue
        self.stop = False

    def run(self):
        last_error = None
        while not self.stop:
            try:
                self.record()
                last_error = None
                time.sleep(0.3)
            except Exception as e:
                if str(e) != last_error:         # say it once, then keep trying quietly
                    last_error = str(e)
                    self.screen_queue.put(("no_device", t("err_find_output", e=e)))
                time.sleep(3)

    def record(self):
        """Records until the sound output changes. Raises an error if it can't record."""
        p = pyaudio.PyAudio()        # a new PyAudio each time: the list of devices is only read here
        stream = None
        try:
            current = winutil.default_output_id()
            dev = find_device(p, self.device_name)
            channels = int(dev["maxInputChannels"])
            rate = int(dev["defaultSampleRate"])

            def received(data, frames, when, status):
                if self.audio_queue.qsize() < 100:       # 10 s waiting: the PC is too busy, skip
                    self.audio_queue.put((data, channels, rate))
                return None, pyaudio.paContinue

            stream = p.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                            input=True, input_device_index=dev["index"],
                            frames_per_buffer=int(rate * 0.1), stream_callback=received)
            name = dev["name"].replace(" [Loopback]", "")
            self.screen_queue.put(("device", name))
            print(f"[audio] listening to: {name} ({channels} channels, {rate} Hz)")
            while not self.stop:
                time.sleep(1)
                if not stream.is_active():
                    raise RuntimeError(t("sound_output_lost"))
                if winutil.default_output_id() != current:
                    print("[audio] the Windows sound output changed, opening the new one")
                    return
        finally:
            try:
                if stream is not None:
                    stream.close()
            finally:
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

    def __init__(self, cfg, audio_queue, out_queue, screen_queue, service=None):
        super().__init__(daemon=True, name="Listener")
        self.service = service         # says if partial subtitles fit in the free quota
        self.level = 0.0               # loudness right now, 0 to 1 (bar in the window)
        self.last_sound = 0.0          # when some sound was last heard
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

    def measure(self, block):
        """Updates the level bar of the window."""
        if not len(block):
            return
        rms = float(np.sqrt(np.mean(block ** 2)))
        if rms > 20:
            self.last_sound = time.time()
        self.level = min(1.0, max(0.0, (20 * np.log10(rms + 1) - 20) / 60))      # 20 to 80 dB -> 0 to 1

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

        resampler = None
        quiet = np.zeros(int(TARGET_RATE * 0.3), dtype=np.float32)

        while not self.stop:
            try:
                raw, channels, rate = self.audio_queue.get(timeout=0.3)
            except queue.Empty:
                # Windows sends nothing at all while the PC is silent. Count that as silence,
                # otherwise the last phrase would never be closed.
                raw = None
                self.level = 0.0
            if self.paused:
                self.level = 0.0
                if talking and sent_partial:
                    self.screen_queue.put(("remove", self.next_id))
                if talking:
                    self.next_id += 1
                phrase, talking, leftover, pre_speech = [], False, np.zeros(0, dtype=np.float32), []
                resampler = None
                continue
            if raw is None:
                if not talking:
                    continue
                block = quiet
            else:
                if resampler is None or (resampler.channels, resampler.rate) != (channels, rate):
                    resampler = Resampler(channels, rate)
                block = resampler.process(np.frombuffer(raw, dtype=np.int16))
                self.measure(block)
            leftover = np.concatenate([leftover, block])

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
                elif (len(phrase) - last_sent >= f_update and worth_sending()
                      and (self.service is None or self.service.live_updates())):
                    # Still talking: send what we have so far to show the partial subtitle.
                    self.send(phrase, final=False)
                    last_sent = len(phrase)
                    sent_partial = True

    def send(self, frames, final):
        seconds = len(frames) * FRAME_MS / 1000
        print(f"[{time.strftime('%H:%M:%S')}] [voice] phrase {self.next_id}: "
              f"{'complete' if final else 'partial'}, {seconds:.1f}s of audio, background={self.background:.0f}")
        for dropped in self.out_queue.put(self.next_id, final, to_wav(np.concatenate(frames))):
            self.screen_queue.put(("remove", dropped))


# ----------------------------------------------------------------------------
# Thread 3: transcription (audio -> text) and Thread 4: translation (text -> output language)
# Kept separate so translating one phrase never delays transcribing the next.
# ----------------------------------------------------------------------------

class Transcriber(threading.Thread):
    MAX_AGE = 25               # seconds: an older phrase is not useful in the game anymore

    def __init__(self, cfg, service, in_queue, text_queue, screen_queue):
        super().__init__(daemon=True, name="Transcriber")
        self.service = service
        self.in_queue = in_queue
        self.text_queue = text_queue
        self.screen_queue = screen_queue
        self.last = 0.0
        self.context = ""      # end of the previous phrases, helps Whisper
        self.recent = []       # last phrases, to catch invented repetitions
        self.last_final = ""
        self.last_final_time = 0.0
        self.ignore = {normalize(w) for w in cfg["service"].get(
            "ignore_words", "").split(",") if w.strip()}
        self.hide_output = is_yes(cfg["overlay"].get("hide_output_language", "yes"))

    def run(self):
        while True:
            phrase_id, final, wav = self.in_queue.get()
            started = time.time()
            while True:
                self.screen_queue.put(("limit", self.service.limit_warning()))
                wait = self.service.interval() - (time.time() - self.last)
                if wait > 0:
                    time.sleep(wait)   # respect the free plan limit
                    final, wav = self.in_queue.refresh(phrase_id, final, wav)
                self.last = time.time()
                try:
                    pause = self.send(phrase_id, final, wav)
                except Exception as e:
                    self.screen_queue.put(("error", t("err_transcription", e=e)))
                    self.screen_queue.put(("remove", phrase_id))
                    pause = None
                    time.sleep(1)
                if pause is None:
                    break
                # Limit or no internet: try this same phrase again if it is still useful.
                if time.time() + pause - started > self.MAX_AGE:
                    self.screen_queue.put(("remove", phrase_id))
                    time.sleep(min(pause, 5))
                    break
                time.sleep(pause)
                final, wav = self.in_queue.refresh(phrase_id, final, wav)

    def send(self, phrase_id, final, wav):
        """Returns None when this phrase is done, or how many seconds to wait to try again."""
        def remove():
            self.screen_queue.put(("remove", phrase_id))

        started = time.time()
        if not self.service.ready():
            remove()
            self.screen_queue.put(("key_refused",))
            return None
        if started < self.service.limit_until:
            return self.service.limit_until - started
        try:
            text, language = self.service.transcribe(wav, self.context)
        except services.RateLimitError as e:
            self.screen_queue.put(("limit", self.service.limit_warning()))
            return e.wait
        except services.KeyRejected as e:
            print("[service]", e)
            remove()
            self.screen_queue.put(("key_refused",))
            return None
        except services.CONNECTION_ERRORS:
            self.screen_queue.put(("connection", False))
            return 3
        self.screen_queue.put(("connection", True))
        text = (text or "").strip()
        # Only the language and timing are shown; what was said never goes to the log.
        print(f"[{time.strftime('%H:%M:%S')}] [voice->text] phrase {phrase_id}: "
              f"{time.time() - started:.1f}s, language={language or '?'}, words={len(text.split())}")
        if is_ghost(text, language, self.service.allowed, self.recent, self.ignore):
            print(f"[{time.strftime('%H:%M:%S')}] [filter] phrase {phrase_id} dropped "
                  "(noise, invented phrase or just 'ok/yeah')")
            if final:
                remove()
            return None
        if final:
            # Same phrase repeated right after (e.g. radio and direct voice together):
            # show it only once.
            if (normalize(text) == self.last_final
                    and time.time() - self.last_final_time < 15):
                remove()
                return None
            self.last_final = normalize(text)
            self.last_final_time = time.time()
            self.context = (self.context + " " + text)[-200:]
            self.recent = (self.recent + [text.lower()])[-5:]
        if self.hide_output and services.same_language(language, self.service.output):
            # Already in the output language: no subtitle needed.
            remove()
            return None
        for dropped in self.text_queue.put(phrase_id, final, (language or "?", text)):
            self.screen_queue.put(("remove", dropped))
        return None


class Translator(threading.Thread):
    def __init__(self, service, text_queue, screen_queue):
        super().__init__(daemon=True, name="Translator")
        self.service = service
        self.text_queue = text_queue
        self.screen_queue = screen_queue

    def run(self):
        while True:
            phrase_id, final, (language, text) = self.text_queue.get()
            for attempt in (1, 2, 3):
                try:
                    self.translate(phrase_id, final, language, text)
                    break
                except services.CONNECTION_ERRORS:
                    self.screen_queue.put(("connection", False))
                    if not final or attempt == 3:
                        self.untranslated(phrase_id, final, language, text)
                        break
                    time.sleep(2)
                except Exception as e:
                    if final:
                        self.screen_queue.put(("error", t("err_translation", e=e)))
                    self.untranslated(phrase_id, final, language, text)
                    break

    def translate(self, phrase_id, final, language, text):
        if services.same_language(language, self.service.output):
            translation = text
        else:
            started = time.time()
            translation, via = self.service.translate(text, language, final)
            print(f"[{time.strftime('%H:%M:%S')}] [translation] phrase {phrase_id} via {via}: "
                  f"{time.time() - started:.1f}s")
        if final:
            # Never log what was said (privacy), only that a phrase arrived.
            print(f"[phrase] {time.strftime('%H:%M:%S')} language={language} words={len(text.split())}")
        self.screen_queue.put(("phrase", phrase_id, final, language, text, translation))
        self.screen_queue.put(("limit", self.service.limit_warning()))

    def untranslated(self, phrase_id, final, language, text):
        """Better the original text than nothing."""
        if final:
            self.screen_queue.put(("phrase", phrase_id, final, language, text, text))


def restart():
    """Opens the translator again (with the new settings). The caller closes this one."""
    import subprocess
    print("[settings] saved, restarting")
    # Without this, the new program would use the temporary files of this one, which is closing.
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    command = [sys.executable] if getattr(sys, "frozen", False) else \
        [sys.executable, os.path.join(APP_DIR, "translator.py")]
    subprocess.Popen(command + ["--wait"], cwd=APP_DIR, env=env)


def single_instance():
    """True if this is the only translator open. Otherwise shows the one that is already open."""
    if winutil.only_instance():
        return True
    if "--wait" in sys.argv:                # restart from Settings: the old one is still closing
        for _ in range(60):
            time.sleep(0.25)
            if winutil.only_instance():
                return True
    winutil.show_other_instance()
    return False


def main():
    if not single_instance():
        return
    winutil.set_dpi_aware()
    winutil.set_app_id()
    start_log()
    cfg = config.load()
    print("Settings loaded.")
    key, deepgram_key = config.read_key(cfg), config.read_key(cfg, "deepgram")
    first_run = not is_yes(cfg["overlay"].get("setup_check_done", "no"))
    if first_run or not (key or deepgram_key):
        # Installation check: first run, or the key is missing (it has a box to paste the key).
        import checkup
        print("Opening the installation check" + (" (first run)." if first_run else " (no key)."))
        checkup.run_blocking(cfg)
        key, deepgram_key = config.read_key(cfg), config.read_key(cfg, "deepgram")
        if not (key or deepgram_key):
            print("Service key not found. Closing.")
            return
        if first_run:
            try:
                config.save_values({("overlay", "setup_check_done"): "yes"})
            except OSError as e:
                print("Could not save setup_check_done:", e)

    if webrtcvad is None:
        print("Using the simple speech detector (volume + voice band + pitch).")

    import theme
    import window as window_module
    options = cfg["overlay"]
    audio_queue = queue.Queue()     # capture -> analysis
    phrase_queue = PhraseQueue()    # analysis -> transcription
    text_queue = PhraseQueue()      # transcription -> translation
    screen_queue = queue.Queue()    # everything -> window

    service = services.Service(cfg, key, deepgram_key)
    capture = Capture(cfg["audio"].get("device", "").strip(), audio_queue, screen_queue)
    listener = Listener(cfg, audio_queue, phrase_queue, screen_queue, service)
    always_show = is_yes(options.get("always_show"))
    # starts paused and turns on when the game opens, unless the person wants it always on
    listener.paused = is_yes(options.get("only_with_game")) and not always_show
    if listener.paused:
        print("Game-only mode: listening starts when Arma Reforger opens (or with the hotkey).")

    root = tk.Tk()
    root.withdraw()

    def window_error(kind, value, tb):
        import traceback
        show_error(t("err_window") + "\n" + "".join(traceback.format_exception(kind, value, tb)))
    root.report_callback_exception = window_error
    theme.setup(root)
    overlay = None
    try:
        import overlay as overlay_module
        overlay = overlay_module.Overlay(root, cfg, FOLDER)
        keys = {"toggle": options.get("hotkey_toggle"), "lock_move": options.get("hotkey_lock_move"),
                "clear": options.get("hotkey_clear")}
        overlay_module.Hotkeys(keys, screen_queue).start()
        overlay_module.GameWatcher(options.get("game_processes").split(","), screen_queue).start()
        print("Hotkeys: %s on/off | %s lock/move | %s clear" % tuple(keys.values()))
    except Exception:
        import traceback
        show_error(t("err_overlay") + "\n" + traceback.format_exc())
    window = window_module.Window(root, listener, screen_queue, overlay, cfg, service, restart, open_log)
    if not listener.paused:
        window.set_on(True)

    try:
        import tray as tray_module
        window.tray = tray_module.Tray(screen_queue, f"{t('app')} v{services.VERSION}", window.toggle_key)
        window.tray.start()
    except Exception:
        import traceback
        show_error(t("err_tray") + "\n" + traceback.format_exc())
    for thread in (capture, listener, Transcriber(cfg, service, phrase_queue, text_queue, screen_queue),
                   Translator(service, text_queue, screen_queue)):
        thread.start()
    print("Capture, analysis, transcription and translation started (4 threads).")

    # Closing the window with X only hides it; to quit, use the icon next to the clock.
    root.protocol("WM_DELETE_WINDOW", window.hide if window.tray else window.quit)
    if first_run or not window.tray or is_yes(options.get("show_window_on_start")):
        window.show_window()
    else:
        window.tray.notify(t("tray_running"))
    print("Ready. The translator icon is next to the Windows clock.")
    root.mainloop()
    capture.stop = True
    listener.stop = True
    if window.tray:
        window.tray.close()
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
