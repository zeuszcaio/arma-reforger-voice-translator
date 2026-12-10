# -*- coding: utf-8 -*-
"""
Talks to the online service.

Uses the "OpenAI-compatible" API format, which Groq (the default) and many other
services accept. To switch services, you usually only need to change the address
and the models in config.ini.
"""

import difflib
import os
import sys
import re
import time

import requests

from ui_text import t

# Program version (each update adds 0.01). Also the GitHub Release number.
VERSION = "1.04"


CONNECTION_ERRORS = (requests.exceptions.ConnectionError, requests.exceptions.Timeout)


class RateLimitError(Exception):
    def __init__(self, wait):
        super().__init__(f"rate limit reached, wait {wait}s")
        self.wait = wait


# Folder with config.ini, vocabulary.txt and the key. When running as the .exe,
# that is the folder of the .exe (not the temporary folder PyInstaller unpacks to).
FOLDER = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))


class Vocabulary:
    """Reads vocabulary.txt: game names and fixed translations."""

    def __init__(self, path=os.path.join(FOLDER, "vocabulary.txt")):
        self.names = []          # never translate these
        self.fixed = {}          # term -> translation (Brazilian Portuguese)
        self.places = []         # used to fix misspelled place names
        category = ""
        try:
            lines = open(path, "r", encoding="utf-8-sig").read().splitlines()
        except OSError:
            lines = []
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                category = line.upper()
                continue
            if "=" in line:
                term, trans = (p.strip() for p in line.split("=", 1))
                if term and trans:
                    self.fixed[term] = trans
                    if term[0].isupper():
                        self.names.append(term)
            else:
                self.names.append(line)
                if "PLACES" in category and len(line) >= 5:
                    self.places.append(line)

    def whisper_prompt(self, limit=400):
        """Short text with the most important names (Whisper only accepts a little text)."""
        text = "Arma Reforger radio chatter."
        for name in self.places + self.names:
            if name in text:
                continue
            if len(text) + len(name) + 2 > limit:
                break
            text += " " + name + ","
        return text.rstrip(",") + "."

    def fix(self, text):
        """Fixes place names that sound similar (e.g. 'Montiniac' -> 'Montignac')."""
        if not self.places:
            return text
        words = text.split(" ")
        target = {p.lower().replace("-", " "): p for p in self.places}
        i = 0
        out = []
        while i < len(words):
            replaced = False
            for n in (3, 2, 1):
                if i + n > len(words):
                    continue
                chunk = " ".join(words[i:i + n])
                clean = re.sub(r"[^\w\s-]", "", chunk).lower().replace("-", " ")
                if len(clean) < 5 or clean in target:
                    continue
                # Only compare with names that have the same number of words and a similar
                # length, so common words are not replaced (e.g. "provinces" must not become "Provins").
                candidates = [k for k in target if len(k.replace("-", " ").split()) == n
                              and abs(len(k) - len(clean)) <= 1]
                cutoff = 0.85 if n == 1 else 0.8
                found = difflib.get_close_matches(clean, candidates, n=1, cutoff=cutoff)
                if found:
                    punct = re.search(r"[^\w]+$", chunk)
                    out.append(target[found[0]] + (punct.group(0) if punct else ""))
                    i += n
                    replaced = True
                    break
            if not replaced:
                out.append(words[i])
                i += 1
        return " ".join(out)

    def translation_hints(self, text, glossary=True):
        """Only the terms that appear in this sentence (saves the free-plan quota)."""
        lower = text.lower()

        def appears(t):
            return re.search(r"(?<![\w-])" + re.escape(t.lower()) + r"(?![\w-])", lower) is not None

        fixed = [f"'{t}' = '{tr}'" for t, tr in self.fixed.items() if appears(t)]
        names = [n for n in self.names if n not in self.fixed and appears(n)]
        hints = ""
        if names:
            hints += " Do not translate these game names: " + ", ".join(names) + "."
        if fixed and glossary:
            hints += " Game glossary (use when it makes sense): " + "; ".join(fixed) + "."
        return hints


VOCAB = Vocabulary()

# Languages shown in Settings.
# key in config.ini: (name on screen, written in that language, Whisper code, name Whisper returns,
#                     name used in the translation request, Google Translate code)
LANGUAGES = {
    "portuguese": ("Português (Brasil)", "pt", "portuguese", "Brazilian Portuguese", "pt"),
    "english":    ("English", "en", "english", "English", "en"),
    "spanish":    ("Español", "es", "spanish", "Spanish", "es"),
    "russian":    ("Русский", "ru", "russian", "Russian", "ru"),
    "german":     ("Deutsch", "de", "german", "German", "de"),
    "french":     ("Français", "fr", "french", "French", "fr"),
    "italian":    ("Italiano", "it", "italian", "Italian", "it"),
    "polish":     ("Polski", "pl", "polish", "Polish", "pl"),
    "czech":      ("Čeština", "cs", "czech", "Czech", "cs"),
    "ukrainian":  ("Українська", "uk", "ukrainian", "Ukrainian", "uk"),
    "turkish":    ("Türkçe", "tr", "turkish", "Turkish", "tr"),
    "dutch":      ("Nederlands", "nl", "dutch", "Dutch", "nl"),
    "swedish":    ("Svenska", "sv", "swedish", "Swedish", "sv"),
    "finnish":    ("Suomi", "fi", "finnish", "Finnish", "fi"),
    "romanian":   ("Română", "ro", "romanian", "Romanian", "ro"),
    "hungarian":  ("Magyar", "hu", "hungarian", "Hungarian", "hu"),
    "greek":      ("Ελληνικά", "el", "greek", "Greek", "el"),
    "arabic":     ("العربية", "ar", "arabic", "Arabic", "ar"),
    "chinese":    ("中文", "zh", "chinese", "Simplified Chinese", "zh-CN"),
    "japanese":   ("日本語", "ja", "japanese", "Japanese", "ja"),
    "korean":     ("한국어", "ko", "korean", "Korean", "ko"),
}
AUTO = ("Auto", "", "", "", "auto")


def find_language(value, default="portuguese"):
    """Accepts the key (english), the code (en), the screen name or the name Whisper
    returns. Returns a key of LANGUAGES, or "auto"."""
    v = (value or "").strip().lower()
    if v in ("", "auto"):
        return "auto" if default == "auto" else default
    for key, (screen, code, whisper, _, google) in LANGUAGES.items():
        if v in (key, code, whisper, screen.lower(), google.lower()):
            return key
    return default


def same_language(detected, key):
    """Is the language Whisper detected the same as this key? (e.g. 'pt' and 'portuguese')"""
    if key not in LANGUAGES or not detected:
        return False
    return find_language(detected, default="") == key


PT_EXAMPLES = (
    " Use the radio and tactics terms Brazilian players use (e.g. contato, inimigo, "
    "cobertura, avancar, recuar, entendido, cambio, na escuta, posicao, flanco, supressao). "
    "Directions and distances like military radio (e.g. 'contato, 200 metros, norte')."
)


def translation_instruction(output):
    name = LANGUAGES[output][3]
    text = (
        f"You are the radio operator of a squad in Arma Reforger and you translate into {name} "
        "what other players say on voice chat. "
        f"Reply ONLY with the {name} translation, without quotes and without explanations. "
        "Translate the WHOLE sentence, without summarizing, leaving out or adding anything. "
        "Use a short, direct military tone, with the radio and tactics terms that players "
        "of that language use."
    )
    if output == "portuguese":
        text += PT_EXAMPLES
    text += (" Translate swearing and insults exactly as they were said, without softening or censoring. "
             f"If the text is already in {name}, repeat it unchanged.")
    return text


def is_yes(value):
    return (value or "").strip().lower() in ("yes", "y", "1", "true", "on", "sim", "s")


class Service:
    def __init__(self, cfg, key):
        s = cfg["service"]
        self.address = s.get("address", "https://api.groq.com/openai/v1").rstrip("/")
        self.transcription_model = s.get("transcription_model", "whisper-large-v3-turbo")
        self.translation_model = s.get("translation_model", "openai/gpt-oss-20b")
        self.google_fallback = is_yes(s.get("google_fallback", "yes"))
        self.input = find_language(s.get("input_language", "auto"), default="auto")
        self.output = find_language(s.get("output_language", "portuguese"), default="portuguese")
        self.instruction = translation_instruction(self.output)
        self.groq_paused_until = 0.0
        self.quota = {}              # "transcription"/"translation" -> (remaining, limit) for today
        self.limit_until = 0.0       # until when transcription is blocked (rate limit)
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {key}"

    def _check(self, resp, kind=None):
        if kind:
            try:
                rest = int(resp.headers.get("x-ratelimit-remaining-requests", ""))
                lim = int(resp.headers.get("x-ratelimit-limit-requests", ""))
                if lim > 0:
                    self.quota[kind] = (rest, lim)
            except ValueError:
                pass
        if resp.status_code == 429:
            try:
                wait = float(resp.headers.get("retry-after", "10"))
            except ValueError:
                wait = 10.0
            raise RateLimitError(max(wait, 1.0))
        if resp.status_code == 401:
            raise RuntimeError("key rejected (401). Check groq_key.txt.")
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")

    def transcribe(self, wav_bytes, context=""):
        """Returns (text, language). With input_language = auto, the language is detected."""
        data = {"model": self.transcription_model, "response_format": "verbose_json",
                "temperature": "0", "prompt": VOCAB.whisper_prompt() + " " + context[-150:]}
        if self.input != "auto":
            data["language"] = LANGUAGES[self.input][1]
        resp = self.session.post(
            f"{self.address}/audio/transcriptions",
            files={"file": ("speech.wav", wav_bytes, "audio/wav")},
            data=data,
            timeout=30,
        )
        try:
            self._check(resp, "transcription")
        except RateLimitError as e:
            self.limit_until = time.time() + e.wait
            raise
        result = resp.json()
        # Drop pieces that the model itself thinks are not speech.
        segments = result.get("segments") or []
        if segments:
            good = [sg.get("text", "") for sg in segments
                    if sg.get("no_speech_prob", 0) < 0.45          # the model thinks it is speech
                    and sg.get("avg_logprob", 0) > -1.0            # and it is confident
                    and sg.get("compression_ratio", 1) < 2.4]      # and it is not a repetition
            text = " ".join(t.strip() for t in good)
        else:
            text = result.get("text", "")
        language = result.get("language", "")
        if not language and self.input != "auto":
            language = LANGUAGES[self.input][2]
        return VOCAB.fix(text), language

    def translate(self, text, language=""):
        """Translates with Groq. On error or when the limit runs out, tries Google Translate."""
        now = time.time()
        if now >= self.groq_paused_until:
            try:
                return self._translate_groq(text)
            except RateLimitError as e:
                # Groq limit reached: use only Google for a while.
                self.groq_paused_until = now + max(e.wait, 60)
                print(f"[translation] Groq limit reached, using Google for {max(e.wait, 60):.0f}s")
            except Exception as e:
                print(f"[translation] Groq error: {e}")
                if not self.google_fallback:
                    raise
        if not self.google_fallback:
            raise RuntimeError("Groq translation paused (limit)")
        return self._translate_google(text)

    def _translate_groq(self, text):
        body = {
            "model": self.translation_model,
            "temperature": 0.2,
            "max_completion_tokens": 800,
            "messages": [
                # The glossary in vocabulary.txt has Brazilian Portuguese translations,
                # so it is only sent when the output language is Portuguese.
                {"role": "system", "content": self.instruction + VOCAB.translation_hints(
                    text, glossary=(self.output == "portuguese"))},
                {"role": "user", "content": text},
            ],
        }
        if "gpt-oss" in self.translation_model:
            body["reasoning_effort"] = "low"   # less thinking = faster answer
        resp = self.session.post(f"{self.address}/chat/completions", json=body, timeout=30)
        self._check(resp, "translation")
        answer = (resp.json()["choices"][0]["message"].get("content") or "").strip()
        if not answer:
            raise RuntimeError("empty translation")
        return answer

    def _translate_google(self, text):
        from deep_translator import GoogleTranslator
        try:
            requests.head("https://translate.google.com", timeout=5)
        except CONNECTION_ERRORS:
            raise
        except Exception:
            pass
        return GoogleTranslator(source=LANGUAGES[self.input][4] if self.input != "auto" else "auto",
                                target=LANGUAGES[self.output][4]).translate(text) + "  (G)"

    def limit_warning(self, alert=0.2):
        """Short text shown on the overlay when the free plan is running out.
        Empty = all good."""
        now = time.time()
        if now < self.limit_until:
            return t("limit_reached", s=f"{self.limit_until - now:.0f}")
        warnings = []
        rest, lim = self.quota.get("transcription", (1, 1))
        if rest / lim < alert:
            warnings.append(t("limit_voice", r=rest, l=lim))
        if now < self.groq_paused_until:
            warnings.append(t("limit_google"))
        else:
            rest, lim = self.quota.get("translation", (1, 1))
            if rest / lim < alert:
                warnings.append(t("limit_translation", r=rest, l=lim))
        return "  ".join(warnings)
