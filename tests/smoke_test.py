# -*- coding: utf-8 -*-
"""
Automatic checks of the source code, run on Windows by .github/workflows/test.yml.
They don't need the game, a microphone or a Groq key. Run locally with:
    python tests/smoke_test.py
"""

import configparser
import os
import re
import string
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

results = []


def test(name):
    def wrap(fn):
        try:
            fn()
            results.append((True, name, ""))
        except Exception:
            results.append((False, name, traceback.format_exc().strip().splitlines()[-1]))
        return fn
    return wrap


@test("all modules import")
def _():
    import paths, config, ui_text, winutil, theme, services, window, settings, checkup, translator  # noqa: F401
    if sys.platform == "win32":
        import overlay, tray  # noqa: F401


@test("paths: source mode keeps files next to the code")
def _():
    import paths
    assert paths.DATA_DIR == ROOT, paths.DATA_DIR
    assert paths.CONFIG_FILE.endswith("config.ini")


@test("ui_text: every text exists in the 12 languages with the same {placeholders}")
def _():
    import ui_text
    langs = list(ui_text.LANGUAGES)
    assert len(langs) == 12
    fields = lambda s: sorted(f for _, f, _, _ in string.Formatter().parse(s) if f)
    for key, d in ui_text.TEXTS.items():
        missing = [l for l in langs if not d.get(l)]
        assert not missing, f"{key} missing {missing}"
        for l in langs:
            assert fields(d[l]) == fields(d["en"]), f"{key}/{l} placeholders differ"


@test("ui_text: language names in config.ini are understood")
def _():
    import ui_text
    for c in ui_text.LANGUAGES:
        assert ui_text.code(ui_text.config_name(c)) == c, c


@test("config.ini parses and has the main sections")
def _():
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(ROOT, "config.ini"), encoding="utf-8")
    for section in ("service", "audio", "overlay"):
        assert cfg.has_section(section), section
    assert cfg.get("overlay", "setup_check_done") == "no"


@test("vocabulary.txt loads and builds the Whisper prompt")
def _():
    import services
    v = services.Vocabulary(os.path.join(ROOT, "vocabulary.txt"))
    prompt = v.whisper_prompt()
    assert prompt and len(prompt) <= 400, len(prompt)
    v.fix("we are going to Saint Pierre")
    v.translation_hints("enemy BTR near Levie")


@test("languages: names and auto detection")
def _():
    import services
    assert services.find_language("auto", default="auto") == "auto"
    assert services.find_language("english") != services.find_language("russian")
    assert services.is_yes("yes") and not services.is_yes("no")


@test("speech detector: voice-like sound has pitch, noise does not")
def _():
    import numpy as np
    import translator
    t = np.arange(480) / 16000
    voice = sum(np.sin(2 * np.pi * 150 * k * t) / k for k in range(1, 8)).astype(np.float32)
    noise = np.random.default_rng(1).normal(0, 0.3, 480).astype(np.float32)
    assert translator.periodicity(voice) > translator.periodicity(noise)


@test("audio conversion: 48 kHz stereo -> 16 kHz mono -> WAV")
def _():
    import numpy as np
    import translator
    block = (np.random.default_rng(2).normal(0, 3000, 4800 * 2)).astype(np.int16)
    mono = translator.to_16k_mono(block, 2, 48000)
    assert abs(len(mono) - 1600) <= 2, len(mono)
    wav = translator.to_wav(mono)
    assert wav[:4] == b"RIFF"


@test("phantom-phrase filter drops Whisper hallucinations")
def _():
    import translator
    assert translator.is_ghost("Thank you for watching!", "english", [], [])
    assert translator.is_ghost("Arma Reforger radio chatter. Everon, Montignac", "english", [], [])
    assert not translator.is_ghost("Enemy tank moving north of the town", "english", [], [])
    assert not translator.is_ghost("Enemy tank moving north", "en", ["english"], [])
    assert translator.is_ghost("Enemy tank moving north", "ko", ["english"], [])


@test("installation check runs without crashing")
def _():
    import checkup
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(ROOT, "config.ini"), encoding="utf-8")
    res = checkup.run_checks(cfg)
    assert len(res) >= 7
    for status, text in res:
        print(f"    [{status}] {text}")
    if sys.platform == "win32":
        assert res[0][0] == "ok", res[0]          # Windows 10/11 64-bit
        assert any("gravação" in x or "written" in x for _, x in res)


@test("windows open and close (Settings, installation check)")
def _():
    import tkinter as tk
    import checkup
    import settings
    import theme
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(ROOT, "config.ini"), encoding="utf-8")
    root = tk.Tk()
    root.withdraw()
    theme.setup(root)
    s = settings.SettingsWindow(root, lambda: None)
    c = checkup.CheckWindow(root, cfg)
    root.update()
    s.window.destroy()
    c.window.destroy()
    root.destroy()


@test("no function hides the t() text function with a variable named t")
def _():
    import ast
    for name in ("translator.py", "services.py", "settings.py", "checkup.py", "overlay.py", "tray.py", "window.py", "theme.py"):
        tree = ast.parse(open(os.path.join(ROOT, name), encoding="utf-8").read())
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            stores, calls = False, False
            stack = list(fn.body)
            while stack:          # this function only, not nested functions/comprehensions
                node = stack.pop()
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                                     ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    continue
                if isinstance(node, ast.Name) and node.id == "t":
                    stores |= isinstance(node.ctx, ast.Store)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "t":
                    calls = True
                stack.extend(ast.iter_child_nodes(node))
            assert not (stores and calls), f"{name}: {fn.name}() uses t() and also a variable t"


# ----------------------------------------------------------------------------
# config.ini written by people
# ----------------------------------------------------------------------------

def temp_config(data):
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "config.ini")
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


@test("config: the defaults in config.py and in config.ini are the same")
def _():
    import config
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(os.path.join(ROOT, "config.ini"), encoding="utf-8")
    for section, values in config.DEFAULTS.items():
        for key, value in values.items():
            assert cfg.has_option(section, key), f"config.ini misses {section}/{key}"
            if key != "ignore_words":
                assert cfg.get(section, key) == value, f"{section}/{key}: {cfg.get(section, key)!r} != {value!r}"


@test("config: wrong values, BOM, %, repeated keys and missing options don't stop the program")
def _():
    import config
    path = temp_config("\ufeff[overlay]\nopacity = 0,5\nlines = four\nfont_size = 900\nlines = 3\n"
                       "[audio]\ndevice = Headset 100%\n")
    cfg = config.load(path)
    assert cfg.getfloat("overlay", "opacity") == 0.5
    assert cfg.getint("overlay", "lines") == 3 and cfg.getint("overlay", "font_size") == 48
    assert cfg.get("audio", "device") == "Headset 100%"
    assert "ArmaReforgerSteam.exe" in cfg.get("overlay", "game_processes")
    assert config.load(temp_config("[overlay]\nopacity = 0.6".encode("utf-16"))).getfloat("overlay", "opacity") == 0.6


@test("config: an unreadable file is kept as config.broken.ini and the defaults are used")
def _():
    import config
    path = temp_config("this is not\na config file")
    assert config.load(path).getint("overlay", "lines") == 4
    assert os.path.exists(os.path.join(os.path.dirname(path), "config.broken.ini"))


@test("config: saving keeps the comments and adds missing options and sections")
def _():
    import config
    path = temp_config("; my comment\n[overlay]\nopacity = 0.5\n")
    config.save_values({("overlay", "opacity"): "0.9", ("overlay", "lines"): "2", ("audio", "device"): "Fone"}, path)
    text = open(path, encoding="utf-8").read()
    cfg = config.load(path)
    assert "; my comment" in text and cfg.get("overlay", "opacity") == "0.9"
    assert cfg.getint("overlay", "lines") == 2 and cfg.get("audio", "device") == "Fone"


@test("keys: quotes, spaces and 'Bearer' pasted with the key are removed")
def _():
    import config
    assert config.clean_key(' "gsk_abc" ') == "gsk_abc"
    assert config.clean_key("Bearer gsk_abc\n") == "gsk_abc"
    assert config.clean_key("ключ") == ""


# ----------------------------------------------------------------------------
# Online services, with a fake server on this PC (nothing goes to the internet)
# ----------------------------------------------------------------------------

import http.server      # noqa: E402
import json             # noqa: E402
import threading        # noqa: E402


class Fake(http.server.BaseHTTPRequestHandler):
    answers = None           # function(handler, body) -> (status, headers, json)
    seen = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        status, headers, data = Fake.answers(self, body)
        data = json.dumps(data).encode()
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, str(v))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()
FAKE_URL = f"http://127.0.0.1:{server.server_port}"


def fake_service(answers, deepgram=None, **options):
    import config
    import services
    cfg = config.load(os.path.join(ROOT, "config.ini"))
    for key, value in options.items():
        cfg.set("service", key, value)
    s = services.Service(cfg, "gsk_test", deepgram)
    s.address, services.DEEPGRAM_URL = FAKE_URL, FAKE_URL + "/deepgram"
    s._translate_google = lambda text: "google:" + text
    Fake.answers, Fake.seen = answers, []
    return s


def model_of(handler, body):
    if handler.path == "/chat/completions":
        name = json.loads(body)["model"]
    else:
        name = re.search(rb'name="model"\r\n\r\n([^\r]+)', body).group(1).decode()
    Fake.seen.append(name)
    return name


LIMITS = {"x-ratelimit-limit-requests": 100, "x-ratelimit-remaining-requests": 40}
HEARD = {"text": "Enemy north", "language": "English"}


@test("quota: when one model reaches its daily limit, the next one is used")
def _():
    def answers(h, body):
        if model_of(h, body) == "whisper-large-v3-turbo":
            return 429, {"retry-after": 40000, **LIMITS, "x-ratelimit-remaining-requests": 0}, {}
        return 200, LIMITS, HEARD
    s = fake_service(answers)
    assert s.saving() and not s.live_updates() and s.interval() >= 6
    assert s.transcribe(b"x") == ("Enemy north", "English")
    s.transcribe(b"x")
    assert Fake.seen == ["whisper-large-v3-turbo", "whisper-large-v3", "whisper-large-v3"], Fake.seen
    assert s.quota["transcription"] == (40, 200), s.quota


@test("quota: when every model is at its daily limit, it says so")
def _():
    import services
    import ui_text
    s = fake_service(lambda h, b: (model_of(h, b), (429, {"retry-after": 40000}, {}))[1])
    try:
        s.transcribe(b"x")
        raise AssertionError("no error")
    except services.RateLimitError as e:
        assert e.daily and e.wait > 1000
    assert s.limit_warning() == ui_text.t("limit_day")


@test("quota: a bigger plan turns the live subtitles back on")
def _():
    s = fake_service(lambda h, b: (200, {"x-ratelimit-limit-requests": 2000, "x-ratelimit-remaining-requests": 1999}, HEARD))
    s.transcribe(b"x")
    assert not s.saving() and s.live_updates() and s.interval() == 3


@test("service: a model that was removed is skipped, a refused key is reported")
def _():
    import services
    def answers(h, body):
        gone = model_of(h, body) == "old-model"
        return (404, {}, {"error": {"code": "model_not_found"}}) if gone else (200, {}, HEARD)
    s = fake_service(answers, transcription_model="old-model")
    assert s.transcribe(b"x")[0] == "Enemy north"
    s = fake_service(lambda h, b: (401, {}, {}))
    try:
        s.transcribe(b"x")
        raise AssertionError("no error")
    except services.KeyRejected:
        assert not s.ready()
    s.set_key("groq", "gsk_new")
    assert s.ready()


@test("translation: Groq for final phrases, Google for live ones, refusals and limits")
def _():
    reply = {"choices": [{"message": {"content": "Inimigo ao norte"}}]}
    s = fake_service(lambda h, b: (200, LIMITS, reply))
    assert s.translate("Enemy north", "english", final=True) == ("Inimigo ao norte", "Groq")
    assert s.translate("Enemy", "english", final=False) == ("google:Enemy", "Google")
    reply = {"choices": [{"message": {"content": "I'm sorry, but I can't help with that."}}]}
    s = fake_service(lambda h, b: (200, LIMITS, reply))
    assert s.translate("Damn it", "english")[1] == "Google"
    s = fake_service(lambda h, b: (429, {"retry-after": 40000}, {}))
    assert s.translate("Enemy", "english")[1] == "Google"


@test("Deepgram: used when there is a key, and Groq takes over if it fails")
def _():
    def answers(h, body):
        if h.path.startswith("/deepgram"):
            assert h.headers["Authorization"] == "Token dg_key" and "mip_opt_out=true" in h.path
            return 200, {}, {"results": {"channels": [{"detected_language": "ru", "alternatives": [
                {"transcript": "Враг на севере", "confidence": 0.9}]}]}}
        return 200, LIMITS, HEARD
    s = fake_service(answers, "dg_key")
    assert s.live_updates() and s.transcribe(b"x") == ("Враг на севере", "russian")
    s = fake_service(lambda h, b: (402, {}, {}) if h.path.startswith("/deepgram") else (200, LIMITS, HEARD), "dg_key")
    assert s.transcribe(b"x") == ("Enemy north", "English") and not s.use_deepgram()


# ----------------------------------------------------------------------------
# From sound to text
# ----------------------------------------------------------------------------

def peak_limit(out):
    return abs(out).max() * len(out) / 4 * 0.01


@test("audio conversion: a tone survives block by block, sounds above 8 kHz are removed, 7.1 is not quieter")
def _():
    import numpy as np
    import translator
    def convert(freq, rate, channels=2, used=2):
        t = np.arange(rate) / rate
        wave = np.zeros((rate, channels))
        wave[:, :used] = (8000 * np.sin(2 * np.pi * freq * t))[:, None]
        data = wave.astype(np.int16).reshape(-1)
        r = translator.Resampler(channels, rate)
        size = rate // 10 * channels
        out = np.concatenate([r.process(data[i:i + size]) for i in range(0, len(data), size)])
        return out[2000:-2000], len(out)
    for rate in (44100, 48000, 96000, 192000):
        out, total = convert(440, rate)
        assert abs(total - 16000) < 30, (rate, total)
        assert abs(np.sqrt(np.mean(out ** 2)) - 8000 / 2 ** .5) < 60, rate
        spectrum = np.abs(np.fft.rfft(out * np.hanning(len(out))))
        peak = int(np.argmax(spectrum))
        assert abs(peak * 16000 / len(out) - 440) < 3, rate
        spectrum[max(0, peak - 5):peak + 6] = 0
        assert spectrum.max() < peak_limit(out), rate              # no clicks between blocks
        high, _ = convert(11000, rate)
        assert np.sqrt(np.mean(high ** 2)) < 60, rate
    surround, _ = convert(440, 48000, channels=8, used=2)
    assert abs(np.sqrt(np.mean(surround ** 2)) - 8000 / 2 ** .5) < 60


@test("phrases: a phrase is closed even when Windows sends no more audio, and dropped ones are reported")
def _():
    import queue
    import time
    import numpy as np
    import config
    import translator
    cfg = config.load(os.path.join(ROOT, "config.ini"))
    audio, phrases, screen = queue.Queue(), translator.PhraseQueue(), queue.Queue()
    listener = translator.Listener(cfg, audio, phrases, screen)
    t = np.arange(16000 * 2) / 16000
    pitch = 150 + 25 * np.sin(2 * np.pi * 2 * t)                    # a voice goes up and down
    phase = 2 * np.pi * np.cumsum(pitch) / 16000
    voice = sum(np.sin(k * phase) / 2 for k in range(1, 12)) * 2500
    listener.start()
    for block in np.array_split(voice.astype(np.int16), 20):
        audio.put((block.tobytes(), 1, 16000))
    limit = time.time() + 8
    while not phrases.items and time.time() < limit:
        time.sleep(0.1)
    phrase_id, final, wav = phrases.get()
    listener.stop = True
    assert final and wav[:4] == b"RIFF"
    q = translator.PhraseQueue(maximum=2)
    assert q.put(1, True, "a") == [] and q.put(2, True, "b") == [] and q.put(3, True, "c") == [1]


@test("no internet: the same phrase is tried again instead of being lost")
def _():
    import queue
    import config
    import services
    import translator
    cfg = config.load(os.path.join(ROOT, "config.ini"))
    tries = []

    class Service:
        limit_until, allowed, output = 0, [], "portuguese"
        ready = lambda self: True
        interval = lambda self: 0
        limit_warning = lambda self: ""

        def transcribe(self, wav, context):
            tries.append(wav)
            if len(tries) == 1:
                raise services.requests.exceptions.ConnectionError("offline")
            return "Enemy tank moving north", "english"
    sound, text, screen = translator.PhraseQueue(), translator.PhraseQueue(), queue.Queue()
    sound.put(1, True, b"wav")
    translator.Transcriber(cfg, Service(), sound, text, screen).start()
    assert text.get() == (1, True, ("english", "Enemy tank moving north"))
    assert tries == [b"wav", b"wav"]


@test("window: game closing and reopening, messages, on/off, errors don't freeze it")
def _():
    import queue
    import tkinter as tk
    import config
    import theme
    import window
    cfg = config.load(os.path.join(ROOT, "config.ini"))
    root = tk.Tk()
    root.withdraw()
    theme.setup(root)

    class Listener:
        paused, level, last_sound = True, 0.5, 0
    q = queue.Queue()
    w = window.Window(root, Listener(), q, None, cfg, fake_service(None), None, None)
    problems = []
    root.report_callback_exception = lambda *a: problems.append(a[1])
    q.put(("game", True))
    w.update()
    assert not w.listener.paused and w.close_at is None
    q.put(("game", False))
    w.update()
    assert w.listener.paused and w.close_at          # waits before closing
    q.put(("game", True))
    w.update()
    assert not w.listener.paused and w.close_at is None
    q.put(("phrase", 1, False, "english", "Enemy", "Inimigo"))
    q.put(("phrase", 1, True, "english", "Enemy north", "Inimigo ao norte"))
    q.put(("phrase", 1, False, "english", "late", "atrasado"))
    w.update()
    assert w.lines[1][4] == "Inimigo ao norte" and "Inimigo ao norte" in w.text.get("1.0", "end")
    w.hotkey("toggle")
    assert w.listener.paused and w.turned_off_manually
    q.put(("game", False))
    w.update()
    w.close_at = 1
    w.update_footer()                                # the time is over: closes without an error
    assert w.closing and not problems, problems


if __name__ == "__main__":
    failed = 0
    for ok, name, err in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else "\n     " + err))
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {err}")
        failed += not ok
    print(f"\n{len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
