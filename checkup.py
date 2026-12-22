# -*- coding: utf-8 -*-
"""
Installation check ("is my PC ready for the translator?").

Opens by itself the first time the translator runs, whenever the Groq key is
missing, and from the tray menu ("Check installation...").

It tests, and explains in simple words (in the menu language):
  - Windows 10/11, 64-bit
  - internet + connection to Groq, and whether the key is valid
  - the Deepgram key, if there is one (optional, for long sessions)
  - the sound output that will be listened to (warns about virtual audio: Voicemeeter, CABLE...)
  - permission to write in the translator folder
  - tips: borderless window in the game, SmartScreen/antivirus

Nothing here sends audio or text: only a test request to Groq (/models) and Deepgram (/projects).
"""

import os
import platform
import queue
import sys
import threading
import tkinter as tk
import webbrowser

import config
import theme
from paths import DATA_DIR as FOLDER
from theme import px
from ui_text import t

KEY_PAGES = {"groq": "https://console.groq.com/keys", "deepgram": "https://console.deepgram.com/"}
KEY_PROMPTS = {"groq": "key_prompt", "deepgram": "key_prompt_deepgram"}
VIRTUAL_AUDIO = ("voicemeeter", "cable", "vb-audio", "virtual", "vaio", "steam streaming")

OK, WARN, BAD, TIP = "ok", "warn", "bad", "tip"
COLORS = {OK: theme.GREEN, WARN: theme.YELLOW, BAD: theme.RED, TIP: theme.LILAC}


# ----------------------------------------------------------------------------
# The checks. Each returns (status, text).
# ----------------------------------------------------------------------------

def check_windows():
    try:
        build = sys.getwindowsversion().build
    except AttributeError:
        return BAD, t("chk_windows_old", v=platform.system())
    name = "11" if build >= 22000 else "10" if build >= 10240 else platform.release()
    is_64 = platform.machine().upper() in ("AMD64", "X86_64", "ARM64") or bool(os.environ.get("PROCESSOR_ARCHITEW6432"))
    if not is_64:
        return BAD, t("chk_windows_32")
    if build < 10240:
        return BAD, t("chk_windows_old", v=name)
    return OK, t("chk_windows_ok", v=name)


def check_groq(cfg, key):
    """Returns two results: internet/Groq and the key."""
    import requests
    address = cfg.get("service", "address", fallback="https://api.groq.com/openai/v1").rstrip("/")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        resp = requests.get(f"{address}/models", headers=headers, timeout=10)
    except Exception:
        # without internet the key can't be tested: only say something if it is missing
        return [(BAD, t("chk_net_bad"))] + ([] if key else [(BAD, t("chk_key_missing"))])
    net = (OK, t("chk_net_ok"))
    if not key:
        return [net, (BAD, t("chk_key_missing"))]
    if resp.status_code == 200:
        return [net, (OK, t("chk_key_ok"))]
    if resp.status_code == 403 and "country" in resp.text.lower():
        return [(BAD, t("chk_net_bad"))]
    if resp.status_code in (401, 403):
        return [net, (BAD, t("chk_key_bad"))]
    return [net, (WARN, t("chk_key_unknown", code=resp.status_code))]


def check_deepgram(key):
    import requests
    try:
        resp = requests.get("https://api.deepgram.com/v1/projects", timeout=10,
                            headers={"Authorization": f"Token {key}"})
    except requests.RequestException:
        return []                    # without internet: already said in the Groq line
    if resp.status_code == 401:
        return BAD, t("chk_deepgram_bad")
    return OK, t("chk_deepgram_ok")  # a key that can only transcribe answers 403 here


def check_audio(cfg):
    wanted = cfg.get("audio", "device", fallback="").strip().lower()
    try:
        import pyaudiowpatch as pyaudio
    except Exception as e:
        return BAD, t("chk_audio_bad", e=e)
    p = pyaudio.PyAudio()
    try:
        name = None
        if wanted:
            for dev in p.get_loopback_device_info_generator():
                if wanted in dev["name"].lower():
                    name = dev["name"]
                    break
        if name is None:
            name = p.get_default_wasapi_loopback()["name"]
    except Exception as e:
        return BAD, t("chk_audio_bad", e=e)
    finally:
        try:
            p.terminate()
        except Exception:
            pass
    name = name.replace(" [Loopback]", "")
    if any(v in name.lower() for v in VIRTUAL_AUDIO):
        return WARN, t("chk_audio_virtual", name=name)
    return OK, t("chk_audio_ok", name=name)


def check_folder():
    test = os.path.join(FOLDER, "_write_test.tmp")
    try:
        with open(test, "w") as f:
            f.write("ok")
        os.remove(test)
        return OK, t("chk_folder_ok")
    except OSError:
        return BAD, t("chk_folder_bad")


def run_checks(cfg):
    """Runs everything. Returns a list of (status, text). Never raises."""
    results = []
    key, deepgram = config.read_key(cfg), config.read_key(cfg, "deepgram")
    groq = lambda: [r for r in check_groq(cfg, key)
                    if key or not deepgram or r[1] != t("chk_key_missing")]     # one key is enough
    for check in (check_windows, groq, lambda: check_deepgram(deepgram) if deepgram else [],
                  lambda: check_audio(cfg), check_folder):
        try:
            r = check()
        except Exception as e:    # a check must never break the translator
            r = (WARN, f"{type(e).__name__}: {e}")
        results.extend(r if isinstance(r, list) else [r])
    tips = [t("chk_game_tip")] + ([] if deepgram else [t("chk_quota_tip")])
    # The log only gets the result of each line (no key, nothing personal).
    print("[check] " + ", ".join(s for s, _ in results))
    return results + [(TIP, tip) for tip in tips]


# ----------------------------------------------------------------------------
# The window
# ----------------------------------------------------------------------------

class CheckWindow:
    def __init__(self, master, cfg, on_key_saved=None, on_close=None):
        self.cfg = cfg
        self.on_key_saved = on_key_saved
        self.on_close = on_close
        self.results = queue.Queue()
        self.odd_key = None
        self.window = w = tk.Toplevel(master)
        w.withdraw()
        theme.window(w, f"{t('app')} - {t('chk_title')}", 760, 740, (600, 460))
        w.protocol("WM_DELETE_WINDOW", self.close)

        header = tk.Canvas(w, height=px(84), bg=theme.BG, highlightthickness=0, bd=0)
        header.pack(fill="x")
        header.create_image(0, 0, anchor="nw", image=theme.space(max(px(760), w.winfo_screenwidth()), px(84), seed=5))
        header.create_image(px(24), px(42), anchor="w", image=theme.app_icon(px(42)))
        header.create_text(px(80), px(42), anchor="w", text=t("chk_title"), fill="#ffffff", font=theme.font(16, True))

        buttons = tk.Frame(w, bg=theme.BG)
        buttons.pack(fill="x", side="bottom", padx=px(24), pady=px(14))
        # becomes "Start the translator" when it was opened before the translator and there is a key
        self.finish = theme.Button(buttons, t("btn_close"), self.close, "main", min_width=130)
        self.finish.pack(side="right")
        self.again = theme.Button(buttons, t("btn_check_again"), self.start)
        self.again.pack(side="right", padx=px(8))

        self.build_key_box()

        # the list goes last, so the buttons and the key box always keep their space
        area = theme.Scrolled(w)
        area.pack(fill="both", expand=True, padx=(px(24), px(10)), pady=(px(12), 0))
        theme.label(area.body, t("chk_intro"), 10, theme.SOFT, wrap=690).pack(anchor="w", pady=(0, px(8)))
        self.list = theme.card(area.body)
        self.list.pack(fill="x", padx=(0, px(10)))

        w.deiconify()
        w.lift()
        w.focus_force()
        self.start()

    # ---- keys ----
    def build_key_box(self):
        box = theme.card(self.window)
        box.pack(side="bottom", fill="x", padx=px(24), pady=(px(12), 0))
        tabs = tk.Frame(box, bg=theme.CARD)
        tabs.pack(fill="x", padx=px(12), pady=(px(10), 0))
        self.tabs = {"groq": theme.Button(tabs, "Groq", lambda: self.pick("groq"), size=9),
                     "deepgram": theme.Button(tabs, t("key_optional"), lambda: self.pick("deepgram"), size=9)}
        for button in self.tabs.values():
            button.pack(side="left", padx=(0, px(6)))
        self.prompt = theme.label(box, "", 10, theme.SOFT, wrap=680)
        self.prompt.pack(anchor="w", padx=px(14), pady=px(8))
        row = tk.Frame(box, bg=theme.CARD)
        row.pack(fill="x", padx=px(14))
        theme.Button(row, t("btn_save_key"), self.save_key, "main").pack(side="right")
        # a button because Ctrl+V does not work in this box with a Russian or Ukrainian keyboard
        theme.Button(row, t("btn_paste"), self.paste).pack(side="right", padx=px(8))
        field = theme.Entry(row, show="•", size=11)
        field.pack(side="left", fill="x", expand=True)
        self.key_entry = field.entry
        self.key_entry.bind("<Return>", lambda e: self.save_key())
        last = tk.Frame(box, bg=theme.CARD)
        last.pack(fill="x", padx=px(14), pady=(px(8), px(10)))
        theme.Button(last, t("btn_get_key"), lambda: webbrowser.open(KEY_PAGES[self.service]), size=9).pack(side="left")
        self.key_msg = theme.label(last, "", 9, theme.YELLOW, wrap=480)
        self.key_msg.pack(side="left", padx=px(10))
        self.pick("groq")

    def pick(self, service):
        self.service = service
        for name, button in self.tabs.items():
            button.set(kind="plain" if name == service else "quiet")
        self.prompt.configure(text=t(KEY_PROMPTS[service]))
        self.key_msg.configure(text="")
        self.key_entry.delete(0, "end")
        self.odd_key = None

    def paste(self):
        try:
            text = self.window.clipboard_get()
        except tk.TclError:              # empty, or a picture
            return
        self.key_entry.delete(0, "end")
        self.key_entry.insert(0, config.clean_key(text))
        self.key_entry.focus_set()

    def save_key(self):
        key = config.clean_key(self.key_entry.get())
        if not key:
            return
        odd = " " in key or len(key) < 20 or (self.service == "groq" and not key.startswith("gsk_"))
        if odd and self.odd_key != key:          # a second click on Save keeps it anyway
            self.odd_key = key
            self.key_msg.configure(text=t("key_odd"), fg=theme.YELLOW)
            return
        try:
            config.save_key(self.cfg, key, self.service)
        except OSError as e:
            self.key_msg.configure(text=f"{t('chk_folder_bad')} ({e})", fg=theme.RED)
            return
        print(f"[check] {self.service} key saved")
        self.key_entry.delete(0, "end")
        self.key_msg.configure(text=t("key_saved"), fg=theme.GREEN)
        if self.on_key_saved:
            self.on_key_saved(key, self.service)
        self.start()

    # ---- list of results ----
    def start(self):
        self.fill([(TIP, t("chk_checking"))])
        self.again.enable(False)
        threading.Thread(target=lambda: self.results.put(run_checks(self.cfg)), daemon=True).start()
        self.window.after(200, self.wait_results)

    def wait_results(self):
        try:
            if not self.window.winfo_exists():
                return                   # closed before the checks ended
        except tk.TclError:
            return
        try:
            results = self.results.get_nowait()
        except queue.Empty:
            self.window.after(200, self.wait_results)
            return
        self.fill(results)
        self.again.enable(True)
        has_key = config.read_key(self.cfg) or config.read_key(self.cfg, "deepgram")
        self.finish.set(t("btn_start") if self.on_close and has_key else t("btn_close"))
        # no valid key: leave the cursor in the box where the key goes
        if any(text in (t("chk_key_missing"), t("chk_key_bad")) for _, text in results):
            self.key_entry.focus_set()

    def fill(self, results):
        for child in self.list.winfo_children():
            child.destroy()
        for i, (status, text) in enumerate(results):
            if i:
                tk.Frame(self.list, bg=theme.BORDER, height=1).pack(fill="x", padx=px(14))
            row = tk.Frame(self.list, bg=theme.CARD)
            row.pack(fill="x", padx=px(14), pady=px(8))
            tk.Label(row, image=theme.icon(status, px(18), COLORS[status], theme.CARD),
                     bg=theme.CARD).pack(side="left", anchor="n")
            theme.label(row, text, 10, COLORS[status] if status in (WARN, BAD) else theme.TEXT,
                        wrap=630).pack(side="left", padx=px(10))

    def close(self):
        try:
            self.window.destroy()
        finally:
            if self.on_close:
                self.on_close()


def run_blocking(cfg):
    """Shows the check before the translator starts (own Tk root)."""
    root = tk.Tk()
    root.withdraw()
    theme.setup(root)
    CheckWindow(root, cfg, on_close=root.quit)
    root.mainloop()
    root.destroy()
