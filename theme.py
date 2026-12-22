# -*- coding: utf-8 -*-
"""
The look of the program: colors, fonts and the drawn controls (buttons, switches,
sliders, lists...). Dark "deep space" theme, from blue to violet.

Tkinter has no rounded or smooth shapes, so they are drawn with Pillow and shown as images.
"""

import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageTk

import winutil

BG = "#0a0b18"             # window
PANEL = "#0f1022"          # lists, side menu
CARD = "#161731"           # boxes on top of a panel
FIELD = "#1e2042"          # text boxes, switches turned off
BORDER = "#2a2d57"
TEXT = "#eceaff"
SOFT = "#a9abd2"           # secondary text
FAINT = "#7477a3"          # hints
BLUE = "#4f7dff"
VIOLET = "#9a5cff"
ACCENT = "#7c6cff"
LILAC = "#c3b5ff"
GREEN = "#5fe3a1"
YELLOW = "#ffd479"
RED = "#ff6b8b"

_scale = 1.0
_cache = {}
_family = "Segoe UI"
_semibold = ("Segoe UI Semibold", "normal")


def setup(root):
    """Call once per Tk(): screen scaling, fonts and the style of the drop-down lists."""
    global _scale, _family, _semibold
    _cache.clear()             # images belong to one Tk()
    _scale = max(1.0, root.winfo_fpixels("1i") / 96)
    families = set(tkfont.families(root))
    _family = next((f for f in ("Segoe UI", "Selawik", "Inter", "Noto Sans") if f in families), "TkDefaultFont")
    _semibold = (_family + " Semibold", "normal") if _family + " Semibold" in families else (_family, "bold")
    root.configure(bg=BG)
    try:
        root.iconphoto(True, app_icon(256), app_icon(48), app_icon(32), app_icon(16))
    except tk.TclError:
        pass
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Space.TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                    arrowcolor=LILAC, bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD,
                    selectbackground=FIELD, selectforeground=TEXT, insertcolor=TEXT,
                    padding=(px(8), px(5)), arrowsize=px(13))
    style.map("Space.TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)],
              background=[("active", BORDER), ("readonly", FIELD)],
              bordercolor=[("focus", ACCENT), ("hover", ACCENT)])
    for option, value in (("background", CARD), ("foreground", TEXT), ("selectBackground", ACCENT),
                          ("selectForeground", "#ffffff"), ("borderWidth", 0), ("font", font(10))):
        root.option_add(f"*TCombobox*Listbox.{option}", value)
    # scroll bars: only the thumb, without the two arrows, and invisible when everything fits
    for name, back in (("Panel.Vertical.TScrollbar", PANEL), ("Space.Vertical.TScrollbar", BG)):
        style.configure(name, background=BORDER, troughcolor=back, bordercolor=back, lightcolor=BORDER,
                        darkcolor=BORDER, arrowcolor=back, relief="flat", width=px(8), arrowsize=px(8))
        style.layout(name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.map(name, background=[("disabled", back), ("active", ACCENT)],
                  lightcolor=[("disabled", back)], darkcolor=[("disabled", back)])


def px(n):
    """Size in pixels for this screen (150% scaling -> 1.5 times bigger)."""
    return int(round(n * _scale))


def font(size, bold=False):
    if bold:
        return (_semibold[0], size, _semibold[1])
    return (_family, size)


def window(win, title, width, height, min_size=None):
    """Title, dark title bar, and a size that always fits on the screen, centered."""
    win.title(title)
    win.configure(bg=BG)
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    w, h = min(px(width), sw - 40), min(px(height), sh - 100)
    win.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(10, (sh - h) // 2 - 20)}")
    if min_size:
        win.minsize(min(px(min_size[0]), w), min(px(min_size[1]), h))
    winutil.dark_title_bar(win)


# ----------------------------------------------------------------------------
# Drawing
# ----------------------------------------------------------------------------

def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, amount):
    """Color between a and b (amount 0 = a, 1 = b)."""
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * amount) for x, y in zip(rgb(a), rgb(b)))


def gradient(w, h, a=BLUE, b=VIOLET):
    line = np.linspace(0, 1, max(1, w))[:, None]
    row = np.array(rgb(a)) * (1 - line) + np.array(rgb(b)) * line
    return Image.fromarray(np.repeat(row[None].astype(np.uint8), max(1, h), axis=0), "RGB")


def shape(w, h, radius, fill, back, border=None):
    """Smooth rounded box. fill: a color, or a pair of colors (gradient).
    back: color behind it (None = transparent corners, for boxes on top of a picture)."""
    key = ("shape", w, h, radius, fill, back, border)
    if key not in _cache:
        k = 4
        img = Image.new("RGB", (w, h), back) if back else Image.new("RGBA", (w, h), (0, 0, 0, 0))
        def mask(margin):
            m = Image.new("L", (w * k, h * k), 0)
            ImageDraw.Draw(m).rounded_rectangle((margin * k, margin * k, w * k - 1 - margin * k, h * k - 1 - margin * k),
                                                max(0, radius - margin) * k, fill=255)
            return m.resize((w, h), Image.LANCZOS)
        if border:
            img.paste(Image.new(img.mode, (w, h), border), mask=mask(0))
        body = gradient(w, h, *fill) if isinstance(fill, tuple) else Image.new("RGB", (w, h), fill)
        img.paste(body.convert(img.mode), mask=mask(max(1, px(1)) if border else 0))
        _cache[key] = ImageTk.PhotoImage(img)
    return _cache[key]


def _draw_icon(name, size, color, width=1.7):
    """Simple line icons on a 24 x 24 grid."""
    k = size * 4 / 24
    img = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    line = dict(fill=color, width=max(1, round(width * k)), joint="curve")

    def path(*points):
        pts = [(x * k, y * k) for x, y in points]
        d.line(pts, **line)
        r = width * k / 2
        for x, y in (pts[0], pts[-1]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=color)

    def ring(x, y, r):
        d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), outline=color, width=max(1, round(width * k)))

    def dot(x, y, r):
        d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=color)

    def arc(x, y, r, a, b):
        d.arc(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), a, b, fill=color, width=max(1, round(width * k)))

    if name == "power":
        arc(12, 13, 7.5, -52, 232)
        path((12, 3.5), (12, 11.5))
    elif name == "clear":
        path((4.5, 7), (19.5, 7))
        path((9.5, 7), (9.5, 4), (14.5, 4), (14.5, 7))
        path((6.5, 7), (7.5, 20), (16.5, 20), (17.5, 7))
    elif name == "settings":
        for y, x in ((6, 15), (12, 8), (18, 14)):
            path((4, y), (20, y))
            dot(x, y, 2.7)
    elif name == "check":
        path((12, 3), (19.5, 6), (19.5, 12), (12, 21), (4.5, 12), (4.5, 6), (12, 3))
        path((8.5, 11.5), (11, 14), (15.5, 9))
    elif name == "languages":
        ring(12, 12, 8.5)
        path((3.5, 12), (20.5, 12))
        d.ellipse((8 * k, 3.5 * k, 16 * k, 20.5 * k), outline=color, width=max(1, round(width * k)))
    elif name == "overlay":
        path((3.5, 5), (20.5, 5), (20.5, 18.5), (3.5, 18.5), (3.5, 5))
        path((7, 14.5), (17, 14.5))
        path((7, 11), (13, 11))
    elif name == "hotkeys":
        path((3, 7), (21, 7), (21, 17.5), (3, 17.5), (3, 7))
        for x in (7, 12, 17):
            dot(x, 10.7, 1)
        path((8, 14.2), (16, 14.2))
    elif name == "detection":
        for x, h in ((4, 2.5), (8, 6), (12, 8.5), (16, 5), (20, 2.5)):
            path((x, 12 - h), (x, 12 + h))
    elif name == "service":
        arc(8, 14, 4.5, 90, 270)
        arc(12.5, 10.5, 5.5, 190, 350)
        arc(17, 14.5, 4, -90, 90)
        path((8, 18.5), (17, 18.5))
    elif name == "ok":
        path((5.5, 12.5), (10, 17), (18.5, 7.5))
    elif name == "warn":
        path((12, 5), (12, 13.5))
        dot(12, 18, 1.4)
    elif name == "bad":
        path((7, 7), (17, 17))
        path((17, 7), (7, 17))
    elif name == "tip":
        dot(12, 6, 1.4)
        path((12, 10.5), (12, 18.5))
    return img.resize((size, size), Image.LANCZOS)


def icon(name, size, color, back):
    key = ("icon", name, size, color, back)
    if key not in _cache:
        img = Image.new("RGB", (size, size), back)
        drawn = _draw_icon(name, size, color)
        img.paste(drawn, mask=drawn)
        _cache[key] = ImageTk.PhotoImage(img)
    return _cache[key]


def logo(size):
    """The program's icon: a speech bubble with sound waves, blue to violet (RGBA image)."""
    k = 4
    s = size * k
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mask = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((s * .04, s * .07, s * .96, s * .78), s * .2, fill=255)
    d.polygon([(s * .22, s * .7), (s * .22, s * .97), (s * .5, s * .74)], fill=255)
    img.paste(gradient(s, s).convert("RGBA"), mask=mask)
    d = ImageDraw.Draw(img)
    for x, h in ((.24, .09), (.37, .19), (.5, .25), (.63, .15), (.76, .08)):
        d.rounded_rectangle((s * (x - .036), s * (.425 - h), s * (x + .036), s * (.425 + h)), s * .036, fill="white")
    return img.resize((size, size), Image.LANCZOS)


def app_icon(size):
    key = ("logo", size)
    if key not in _cache:
        _cache[key] = ImageTk.PhotoImage(logo(size))
    return _cache[key]


def space(w, h, seed=7):
    """Dark sky with blue and violet nebulas and stars (always the same picture)."""
    key = ("space", w, h, seed)
    if key in _cache:
        return _cache[key]
    rnd = np.random.default_rng(seed)
    sw, sh = max(2, w // 6), max(2, h // 6)       # the clouds are soft: a small picture is enough
    y, x = np.mgrid[0:sh, 0:sw].astype(np.float32)
    sky = np.ones((sh, sw, 3), np.float32) * np.array(rgb(BG), np.float32)
    for cx, cy, r, color, force in ((.10, .1, .9, BLUE, .42), (.30, 1.0, .8, VIOLET, .36),
                                    (.55, .1, 1.0, "#5a3cff", .30), (.78, .9, 1.0, VIOLET, .34),
                                    (.97, .1, .9, BLUE, .32)):
        far = ((x - cx * sw) ** 2 / (2.6 * r * sh) ** 2 + (y - cy * sh) ** 2 / (r * sh) ** 2)
        cloud = np.exp(-far * 1.6)[..., None] * force
        sky = sky * (1 - cloud) + np.array(rgb(color), np.float32) * cloud
    img = Image.fromarray(sky.astype(np.uint8), "RGB").resize((w, h), Image.BICUBIC)
    stars = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(stars)
    for _ in range(w * h // 1100):
        sx, sy = rnd.integers(0, w), rnd.integers(0, h)
        light = int(rnd.integers(50, 230))
        if rnd.random() < .06:
            r = px(1)
            d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=light)
        else:
            d.point((sx, sy), fill=light)
    glow = stars.filter(ImageFilter.GaussianBlur(px(1.2)))
    for layer in (glow, stars):
        img.paste(Image.new("RGB", (w, h), "#dfe3ff"), mask=layer)
    _cache[key] = ImageTk.PhotoImage(img)
    return _cache[key]


# ----------------------------------------------------------------------------
# Controls
# ----------------------------------------------------------------------------

class Button(tk.Canvas):
    """Rounded button. kind: "main" (gradient), "plain" or "quiet" (only text)."""

    def __init__(self, parent, text, command, kind="plain", icon_name=None, back=None, size=10, min_width=0):
        back = back or parent["bg"]
        self.kind, self.back, self.icon_name, self.command = kind, back, icon_name, command
        self.min_width, self.size, self.hover, self.enabled = min_width, size, False, True
        super().__init__(parent, bg=back, highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.set(text)
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<space>", lambda e: self.press())
        self.bind("<Return>", lambda e: self.press())
        self.bind("<FocusIn>", lambda e: self.draw())
        self.bind("<FocusOut>", lambda e: self.draw())

    def set(self, text=None, icon_name=None, kind=None):
        """Changes the text, the icon and/or the kind."""
        if text is not None:
            self.text = text
        self.icon_name = icon_name or self.icon_name
        self.kind = kind or self.kind
        width = tkfont.Font(self, font=font(self.size, True)).measure(self.text)
        self.w = max(px(self.min_width), width + px(28) + (px(24) if self.icon_name else 0))
        self.h = px(34 if self.size >= 10 else 28)
        self.configure(width=self.w, height=self.h)
        self.draw()

    def enable(self, yes):
        self.enabled = yes
        self.configure(cursor="hand2" if yes else "arrow")
        self.draw()

    def draw(self):
        self.delete("all")
        on = self.hover and self.enabled
        color = TEXT if self.enabled else FAINT
        focused = self.focus_get_safe()
        if self.kind == "main" and self.enabled:
            fill = (mix(BLUE, "#ffffff", .14), mix(VIOLET, "#ffffff", .14)) if on else (BLUE, VIOLET)
            border, inside, color = (LILAC if focused else None), mix(BLUE, VIOLET, .2), "#ffffff"
        elif self.kind == "quiet":
            fill, border = (CARD if on else self.back), (ACCENT if focused else None)
            inside, color = fill, (TEXT if on else SOFT)
        else:
            fill, border = (BORDER if on else FIELD), (ACCENT if on or focused else BORDER)
            inside = fill
        self.create_image(0, 0, anchor="nw", image=shape(self.w, self.h, px(9), fill, self.back, border))
        x = self.w // 2
        if self.icon_name:
            total = tkfont.Font(self, font=font(self.size, True)).measure(self.text) + px(24)
            left = (self.w - total) // 2
            self.create_image(left, self.h // 2, anchor="w", image=icon(self.icon_name, px(17), color, inside)
                              if self.kind != "main" else self._clear_icon(color))
            x = left + px(24) + (total - px(24)) // 2
        self.create_text(x, self.h // 2, text=self.text, fill=color, font=font(self.size, True))

    def _clear_icon(self, color):
        key = ("clear icon", self.icon_name, color)
        if key not in _cache:
            _cache[key] = ImageTk.PhotoImage(_draw_icon(self.icon_name, px(17), color))
        return _cache[key]

    def focus_get_safe(self):
        try:
            return self.focus_get() is self
        except (KeyError, tk.TclError):      # an open drop-down list confuses Tk here
            return False

    def _hover(self, yes):
        self.hover = yes
        self.draw()

    def _click(self, event):
        if 0 <= event.x < self.w and 0 <= event.y < self.h:
            self.press()

    def press(self):
        if self.enabled:
            self.command()


class Switch(tk.Canvas):
    """On/off switch linked to a BooleanVar."""

    def __init__(self, parent, variable):
        self.variable = variable
        self.w, self.h = px(42), px(23)
        super().__init__(parent, width=self.w, height=self.h, bg=parent["bg"], highlightthickness=0,
                         bd=0, cursor="hand2", takefocus=1)
        self.bind("<Button-1>", self.flip)
        self.bind("<space>", self.flip)
        self.bind("<FocusIn>", lambda e: self.draw(True))
        self.bind("<FocusOut>", lambda e: self.draw())
        self.draw()

    def flip(self, event=None):
        self.variable.set(not self.variable.get())
        self.draw()

    def draw(self, focused=False):
        self.delete("all")
        on = self.variable.get()
        self.create_image(0, 0, anchor="nw", image=shape(
            self.w, self.h, self.h // 2, (BLUE, VIOLET) if on else FIELD, self["bg"],
            LILAC if focused else None if on else BORDER))
        r = self.h - px(8)
        x = self.w - r - px(4) if on else px(4)
        self.create_image(x, px(4), anchor="nw", image=shape(
            r, r, r // 2, "#ffffff" if on else FAINT, mix(BLUE, VIOLET, .85) if on else FIELD))


class Slider(tk.Canvas):
    """Slider with its value on the right, linked to a DoubleVar."""

    def __init__(self, parent, variable, low, high, step, length=190):
        self.variable, self.low, self.high, self.step = variable, low, high, step
        self.length, self.h = px(length), px(24)
        super().__init__(parent, width=self.length + px(56), height=self.h, bg=parent["bg"],
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.bind("<Button-1>", self.move)
        self.bind("<B1-Motion>", self.move)
        self.bind("<Left>", lambda e: self.put(self.variable.get() - self.step))
        self.bind("<Right>", lambda e: self.put(self.variable.get() + self.step))
        self.bind("<FocusIn>", lambda e: self.draw())
        self.bind("<FocusOut>", lambda e: self.draw())
        self.put(variable.get())

    def move(self, event):
        self.focus_set()
        r = px(8)
        part = (event.x - r) / (self.length - 2 * r)
        self.put(self.low + part * (self.high - self.low))

    def put(self, value):
        value = round((value - self.low) / self.step) * self.step + self.low
        self.variable.set(round(max(self.low, min(self.high, value)), 3))
        self.draw()

    def draw(self):
        self.delete("all")
        value, r, bar = self.variable.get(), px(8), px(5)
        x = r + (value - self.low) / (self.high - self.low) * (self.length - 2 * r)
        y = self.h // 2
        back = self["bg"]
        self.create_image(0, y - bar // 2, anchor="nw", image=shape(self.length, bar, bar // 2, FIELD, back))
        if x > bar:
            self.create_rectangle(px(2), y - bar // 2, x, y - bar // 2 + bar, fill=ACCENT, width=0)
        self.create_image(x, y, image=shape(2 * r, 2 * r, r, "#ffffff", back, ACCENT))
        text = f"{value:.0f}" if float(self.step).is_integer() else f"{value:.2f}".rstrip("0").rstrip(".")
        self.create_text(self.length + px(12), y, anchor="w", text=text, fill=LILAC, font=font(10, True))


class Entry(tk.Frame):
    """Text box with a border that lights up. .entry is the real tk.Entry."""

    def __init__(self, parent, variable=None, width=30, show=None, size=10):
        super().__init__(parent, bg=FIELD, highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
        self.entry = tk.Entry(self, textvariable=variable, width=width, bg=FIELD, fg=TEXT, bd=0,
                              insertbackground=LILAC, selectbackground=ACCENT, selectforeground="#ffffff",
                              highlightthickness=0, font=font(size), show=show or "")
        self.entry.pack(fill="x", expand=True, padx=px(9), pady=px(6))
        self.entry.bind("<FocusIn>", lambda e: self.configure(highlightbackground=ACCENT))
        self.entry.bind("<FocusOut>", lambda e: self.configure(highlightbackground=BORDER))


def dropdown(parent, variable, names, width=30):
    box = ttk.Combobox(parent, textvariable=variable, values=names, state="readonly", width=width,
                       style="Space.TCombobox", font=font(10), height=14)
    # the mouse wheel must scroll the page, not change the option by accident
    box.bind("<MouseWheel>", lambda e: "break")
    box.bind("<<ComboboxSelected>>", lambda e: box.selection_clear())
    return box


class Bar(tk.Canvas):
    """Thin bar from 0 to 1 (sound level, quota)."""

    def __init__(self, parent, width, height=6, colors=(BLUE, VIOLET)):
        self.w, self.h, self.colors, self.value = px(width), px(height), colors, None
        super().__init__(parent, width=self.w, height=self.h, bg=parent["bg"], highlightthickness=0, bd=0)
        self.create_image(0, 0, anchor="nw", image=shape(self.w, self.h, self.h // 2, FIELD, self["bg"]))
        full = shape(self.w, self.h, self.h // 2, colors, self["bg"])
        self.window = tk.Canvas(self, bg=self["bg"], highlightthickness=0, bd=0, height=self.h)
        self.window.create_image(0, 0, anchor="nw", image=full)
        self.set(0)

    def set(self, value):
        wide = int(self.w * max(0.0, min(1.0, value)))
        if wide != self.value:
            self.value = wide
            if wide:
                self.window.place(x=0, y=0, width=wide, height=self.h)
            else:
                self.window.place_forget()


class Scrolled(tk.Frame):
    """Area that scrolls when its content (.body) is taller than the window."""

    def __init__(self, parent, back=BG):
        super().__init__(parent, bg=back)
        self.canvas = tk.Canvas(self, bg=back, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                 style="Space.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=back)
        item = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.body.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(item, width=e.width))
        self.bind("<Enter>", lambda e: self.bind_all("<MouseWheel>", self.wheel))
        self.bind("<Leave>", lambda e: self.unbind_all("<MouseWheel>"))
        self.bind("<Destroy>", lambda e: self.unbind_all("<MouseWheel>") if e.widget is self else None)

    def wheel(self, event):
        try:
            if self.canvas.winfo_ismapped() and self.body.winfo_height() > self.canvas.winfo_height():
                step = event.delta / 120 if sys.platform == "win32" else event.delta
                self.canvas.yview_scroll(int(-step * 2) or (-1 if step > 0 else 1), "units")
        except tk.TclError:
            pass


def label(parent, text="", size=10, color=TEXT, bold=False, wrap=None, **options):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=font(size, bold), justify="left",
                    anchor="w", wraplength=px(wrap) if wrap else 0, **options)


def card(parent, back=CARD):
    return tk.Frame(parent, bg=back, highlightthickness=1, highlightbackground=BORDER)
