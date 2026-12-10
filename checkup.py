# -*- coding: utf-8 -*-
"""
Installation check ("is my PC ready for the translator?").

Opens by itself the first time the translator runs, whenever the Groq key is
missing, and from the tray menu ("Check installation...").

It tests, and explains in simple words (in the menu language):
  - Windows 10/11, 64-bit
  - Visual C++ Redistributable
  - internet + connection to Groq, and whether the key is valid
  - the sound output that will be listened to (warns about virtual audio: Voicemeeter, CABLE...)
  - permission to write in the translator folder
  - tips: borderless window in the game, SmartScreen/antivirus

Nothing here sends anything except a test request to Groq's /models (no audio, no text).
"""

import os
import platform
import queue
import sys
import threading
import tkinter as tk
import webbrowser

from ui_text import t

FOLDER = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
GROQ_KEYS_URL = "https://console.groq.com/keys"
VCPP_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
VIRTUAL_AUDIO = ("voicemeeter", "cable", "vb-audio", "virtual", "vaio", "steam streaming")

OK, WARN, BAD, TIP = "ok", "warn", "bad", "tip"
COLORS = {OK: "#6fdc6f", WARN: "#ffd866", BAD: "#ff6b6b", TIP: "#8ab4f8"}
ICONS = {OK: "✔", WARN: "⚠", BAD: "✖", TIP: "ℹ"}


# ----------------------------------------------------------------------------
# Key file
# ----------------------------------------------------------------------------

def key_path(cfg):
    return os.path.join(FOLDER, cfg.get("service", "key_file", fallback="groq_key.txt"))


def read_key(cfg):
    path = key_path(cfg)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    return line
    except OSError:
        pass
    return None


def save_key(cfg, key):
    """Writes the key in the key file (keeps the # comment lines that are already there)."""
    path = key_path(cfg)
    comments = []
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            comments = [l.rstrip("\n") for l in f if l.strip().startswith("#")]
    except OSError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(comments + [key.strip()]) + "\n")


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


def check_vcpp():
    try:
        import winreg
    except ImportError:
        return WARN, t("chk_vcpp_bad")
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
                               0, winreg.KEY_READ | view)
            installed, _ = winreg.QueryValueEx(k, "Installed")
            if installed:
                return OK, t("chk_vcpp_ok")
        except OSError:
            continue
    return WARN, t("chk_vcpp_bad")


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
    if resp.status_code in (401, 403):
        return [net, (BAD, t("chk_key_bad"))]
    return [net, (WARN, t("chk_key_unknown", code=resp.status_code))]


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
    key = read_key(cfg)
    for check in (check_windows, check_vcpp, lambda: check_groq(cfg, key),
                  lambda: check_audio(cfg), check_folder):
        try:
            r = check()
        except Exception as e:    # a check must never break the translator
            r = (WARN, f"{type(e).__name__}: {e}")
        results.extend(r if isinstance(r, list) else [r])
    results.append((TIP, t("chk_game_tip")))
    results.append((TIP, t("chk_av_tip")))
    # The log only gets the result of each line (no key, nothing personal).
    print("[check] " + ", ".join(s for s, _ in results[:-2]))
    return results


# ----------------------------------------------------------------------------
# The window
# ----------------------------------------------------------------------------

class CheckWindow:
    BG = "#1e1e1e"

    def __init__(self, master, cfg, on_key_saved=None, on_close=None):
        self.cfg = cfg
        self.on_key_saved = on_key_saved
        self.on_close = on_close
        self.results = queue.Queue()
        self.window = w = tk.Toplevel(master)
        w.title(t("chk_title"))
        w.configure(bg=self.BG)
        w.geometry("660x700")
        w.minsize(520, 420)
        w.protocol("WM_DELETE_WINDOW", self.close)

        tk.Label(w, text=t("chk_title"), fg="white", bg=self.BG,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=14, pady=(12, 2))
        tk.Label(w, text=t("chk_intro"), fg="#bbbbbb", bg=self.BG, justify="left",
                 wraplength=600, font=("Segoe UI", 10)).pack(anchor="w", padx=14, pady=(0, 8))


        # key box (hidden until "Paste key..." is clicked)
        self.key_box = tk.Frame(w, bg="#2a2a2a")
        tk.Label(self.key_box, text=t("key_prompt"), fg="white", bg="#2a2a2a", justify="left",
                 wraplength=580, font=("Segoe UI", 10)).pack(anchor="w", padx=8, pady=(6, 2))
        row = tk.Frame(self.key_box, bg="#2a2a2a")
        row.pack(fill="x", padx=8, pady=(0, 4))
        self.key_entry = tk.Entry(row, show="*", font=("Segoe UI", 11))
        self.key_entry.pack(side="left", fill="x", expand=True)
        self.key_entry.bind("<Return>", lambda e: self.save_key())
        tk.Button(row, text=t("btn_save_key"), width=10, command=self.save_key).pack(side="left", padx=(6, 0))
        self.key_msg = tk.Label(self.key_box, text="", fg="#ffd866", bg="#2a2a2a", font=("Segoe UI", 9))
        self.key_msg.pack(anchor="w", padx=8, pady=(0, 6))

        buttons = tk.Frame(w, bg=self.BG)
        buttons.pack(fill="x", side="bottom", padx=14, pady=(6, 12))
        help_row = tk.Frame(buttons, bg=self.BG)      # first row: things to fix
        help_row.pack(fill="x")
        main_row = tk.Frame(buttons, bg=self.BG)      # second row: check again / close
        main_row.pack(fill="x", pady=(6, 0))
        tk.Button(help_row, text=t("btn_paste_key"), command=self.show_key_box).pack(side="left")
        tk.Button(help_row, text=t("btn_get_key"),
                  command=lambda: webbrowser.open(GROQ_KEYS_URL)).pack(side="left", padx=6)
        self.vcpp_button = tk.Button(help_row, text=t("btn_vcpp"), command=lambda: webbrowser.open(VCPP_URL))
        tk.Button(main_row, text=t("btn_close"), width=12, command=self.close).pack(side="right")
        self.again = tk.Button(main_row, text=t("btn_check_again"), command=self.start)
        self.again.pack(side="right", padx=6)
        self.buttons = buttons

        # the list goes last, so the buttons and the key box always keep their space
        self.list = tk.Frame(w, bg=self.BG)
        self.list.pack(fill="both", expand=True, padx=14)

        w.lift()
        w.focus_force()
        self.start()

    def start(self):
        for child in self.list.winfo_children():
            child.destroy()
        tk.Label(self.list, text=t("chk_checking"), fg="#bbbbbb", bg=self.BG,
                 font=("Segoe UI", 11)).pack(anchor="w", pady=4)
        self.again.configure(state="disabled")
        threading.Thread(target=lambda: self.results.put(run_checks(self.cfg)), daemon=True).start()
        self.window.after(200, self.wait_results)

    def wait_results(self):
        try:
            results = self.results.get_nowait()
        except queue.Empty:
            if self.window.winfo_exists():
                self.window.after(200, self.wait_results)
            return
        self.show(results)

    def show(self, results):
        for child in self.list.winfo_children():
            child.destroy()
        for status, text in results:
            row = tk.Frame(self.list, bg=self.BG)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=ICONS[status], fg=COLORS[status], bg=self.BG, width=2,
                     font=("Segoe UI", 12, "bold")).pack(side="left", anchor="n")
            tk.Label(row, text=text, fg=COLORS[status] if status != OK else "#dddddd", bg=self.BG,
                     justify="left", wraplength=560, font=("Segoe UI", 10)).pack(side="left", anchor="w")
        self.again.configure(state="normal")
        # the Visual C++ download button only appears when it is missing
        if any(text == t("chk_vcpp_bad") for _, text in results):
            self.vcpp_button.pack(side="left")
        else:
            self.vcpp_button.pack_forget()
        # no valid key: open the paste box right away
        if any(text in (t("chk_key_missing"), t("chk_key_bad")) for _, text in results):
            self.show_key_box()
        self.last = results

    def show_key_box(self):
        if not self.key_box.winfo_ismapped():
            self.key_box.pack(side="bottom", fill="x", padx=14, pady=(4, 0), before=self.list)
        self.key_entry.focus_set()

    def save_key(self):
        key = self.key_entry.get().strip().strip('"').strip()
        if not key:
            return
        if not key.startswith("gsk_") or " " in key:
            self.key_msg.configure(text=t("key_odd"), fg="#ffd866")
            if getattr(self, "_odd_key", None) != key:   # second click on Save keeps it anyway
                self._odd_key = key
                return
        try:
            save_key(self.cfg, key)
        except OSError as e:
            self.key_msg.configure(text=f"{t('chk_folder_bad')} ({e})", fg="#ff6b6b")
            return
        print("[check] key saved")
        self.key_entry.delete(0, "end")
        self.key_msg.configure(text=t("key_saved"), fg="#6fdc6f")
        if self.on_key_saved:
            self.on_key_saved(key)
        self.start()

    def close(self):
        try:
            self.window.destroy()
        finally:
            if self.on_close:
                self.on_close()


def run_blocking(cfg):
    """Shows the check before the translator starts (own Tk root). Returns the key, or None."""
    root = tk.Tk()
    root.withdraw()
    CheckWindow(root, cfg, on_close=root.destroy)
    root.mainloop()
    return read_key(cfg)
