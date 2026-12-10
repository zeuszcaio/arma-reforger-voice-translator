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
    import paths, ui_text, services, settings, checkup, translator, overlay  # noqa: F401
    if sys.platform == "win32":
        import tray  # noqa: F401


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
    assert not translator.is_ghost("Enemy tank moving north of the town", "english", [], [])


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
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(ROOT, "config.ini"), encoding="utf-8")
    root = tk.Tk()
    root.withdraw()
    s = settings.SettingsWindow(root, lambda: None)
    c = checkup.CheckWindow(root, cfg)
    root.update()
    s.window.destroy()
    c.window.destroy()
    root.destroy()


@test("no function hides the t() text function with a variable named t")
def _():
    import ast
    for name in ("translator.py", "services.py", "settings.py", "checkup.py", "overlay.py", "tray.py"):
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


if __name__ == "__main__":
    failed = 0
    for ok, name, err in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else "\n     " + err))
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {err}")
        failed += not ok
    print(f"\n{len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
