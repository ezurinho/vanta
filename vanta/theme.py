"""VANTA's look: the palette, the vector icons and the widgets every page shares.

No theme engine and no images: every card, icon and bar is drawn on a Tk canvas
from the same handful of colours, so the app stays one small windowed exe.
"""
from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont

# ---------------------------------------------------------------- palette
BG = "#0A0B0E"          # page
RAIL = "#0C0E12"        # sidebar
SURFACE = "#11141A"     # card
SURFACE2 = "#171B22"    # raised: buttons, active rows
SURFACE3 = "#1E232C"    # hover on raised
LINE = "#222833"
LINE_SOFT = "#1A1F28"
TEXT = "#EDEFF3"
MUTED = "#8B94A1"
DIM = "#6B7480"        # the 7 px labels: 3.9:1 on a card, not 2.9:1
ACCENT = "#F2764A"      # copper, the VvokAI warmth
ACCENT_HI = "#FF9166"
ACCENT_INK = "#180B06"
ACCENT_TINT = "#2A1710"
OK = "#63D69B"
BAD = "#F16A66"
WARN = "#F2C15C"
INFO = "#7FB2F0"

FONT = "Segoe UI"
MONO = "Consolas"

_FONT_CACHE: dict = {}
_FONT_ROOT = None


def clear_fonts() -> None:
    """Drop cached Font objects while their interpreter is still alive."""
    global _FONT_ROOT
    _FONT_CACHE.clear()
    _FONT_ROOT = None


def font(size: int, weight: str = "normal", family: str = FONT):
    """Cache fonts per interpreter: a Font dies with the Tk that made it."""
    global _FONT_ROOT
    root = tk._default_root
    if root is not _FONT_ROOT:
        _FONT_ROOT = root
        _FONT_CACHE.clear()
    key = (family, size, weight)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = tkfont.Font(family=family, size=size, weight=weight)
    return _FONT_CACHE[key]


def measure(text: str, size: int = 9, weight: str = "normal", family: str = FONT) -> int:
    return font(size, weight, family).measure(text)


def mix(c1: str, c2: str, t: float) -> str:
    """Blend two #rrggbb colours; t=0 is c1."""
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def ease(current: float, target: float, k: float = 0.28) -> float:
    return current + (target - current) * k


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


# ---------------------------------------------------------------- shapes
def rounded_points(x1, y1, x2, y2, r) -> list:
    r = max(0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
            x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]


def rounded(cv, x1, y1, x2, y2, r, **kw):
    return cv.create_polygon(rounded_points(x1, y1, x2, y2, r), smooth=True, **kw)


def label(parent, text, size=9, weight="normal", fg=TEXT, bg=None, **kw):
    if bg is None:
        try:
            bg = parent.cget("bg")
        except tk.TclError:
            bg = SURFACE
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=(FONT, size, weight),
                    anchor="w", justify="left", **kw)


# ---------------------------------------------------------------- icons
def _stroke(cv, points, color, width):
    cv.create_line(*points, fill=color, width=width, capstyle=tk.ROUND,
                   joinstyle=tk.ROUND)


def _icon_dashboard(cv, x, y, s, color, w):
    for dx, dy in ((0, 0), (12, 0), (0, 12), (12, 12)):
        cv.create_rectangle(x + 2 + dx, y + 2 + dy, x + 10 + dx, y + 10 + dy,
                            outline=color, width=w)


def _icon_queue(cv, x, y, s, color, w):
    for i, dy in enumerate((4, 11, 18)):
        cv.create_rectangle(x + 2, y + dy - 1.5, x + 5, y + dy + 1.5, fill=color,
                            outline="")
        _stroke(cv, (x + 8, y + dy, x + 22, y + dy), color, w)


def _icon_playstyle(cv, x, y, s, color, w):
    _stroke(cv, (x + 12, y + 2.5, x + 3.5, y + 7.5, x + 12, y + 12.5,
                 x + 20.5, y + 7.5, x + 12, y + 2.5), color, w)
    _stroke(cv, (x + 3.5, y + 13, x + 12, y + 18, x + 20.5, y + 13), color, w)


def _icon_history(cv, x, y, s, color, w):
    cv.create_oval(x + 3, y + 3, x + 21, y + 21, outline=color, width=w)
    _stroke(cv, (x + 12, y + 7, x + 12, y + 12.5, x + 16, y + 15), color, w)


def _icon_logs(cv, x, y, s, color, w):
    _stroke(cv, (x + 3, y + 4, x + 21, y + 4, x + 21, y + 20, x + 3, y + 20,
                 x + 3, y + 4), color, w)
    _stroke(cv, (x + 7, y + 9, x + 10, y + 12, x + 7, y + 15), color, w)
    _stroke(cv, (x + 13, y + 15, x + 18, y + 15), color, w)


def _icon_settings(cv, x, y, s, color, w):
    for row, knob in ((6, 15), (12, 8), (18, 17)):
        _stroke(cv, (x + 3, y + row, x + 21, y + row), color, w)
        cv.create_oval(x + knob - 2.6, y + row - 2.6, x + knob + 2.6, y + row + 2.6,
                       fill=color, outline=BG)


def _icon_play(cv, x, y, s, color, w):
    cv.create_polygon(x + 7, y + 4, x + 20, y + 12, x + 7, y + 20, fill=color,
                      outline="")


def _icon_stop(cv, x, y, s, color, w):
    rounded(cv, x + 6, y + 6, x + 18, y + 18, 2.5, fill=color, outline="")


def _icon_pause(cv, x, y, s, color, w):
    rounded(cv, x + 6, y + 5, x + 10, y + 19, 1.5, fill=color, outline="")
    rounded(cv, x + 14, y + 5, x + 18, y + 19, 1.5, fill=color, outline="")


def _icon_profile(cv, x, y, s, color, w):
    # A rising result line: the coach page is about what the sessions taught.
    _stroke(cv, (x + 3, y + 19, x + 8, y + 13, x + 12, y + 16, x + 20, y + 5),
            color, w)
    _stroke(cv, (x + 15, y + 5, x + 20, y + 5, x + 20, y + 10), color, w)
    cv.create_oval(x + 4.5, y + 17.5, x + 8.5, y + 21.5, fill=color, outline="")


def _icon_search(cv, x, y, s, color, w):
    cv.create_oval(x + 3, y + 3, x + 15, y + 15, outline=color, width=w)
    _stroke(cv, (x + 14, y + 14, x + 20, y + 20), color, w)


def _icon_folder(cv, x, y, s, color, w):
    _stroke(cv, (x + 3, y + 6, x + 10, y + 6, x + 12, y + 8, x + 21, y + 8,
                 x + 21, y + 19, x + 3, y + 19, x + 3, y + 6), color, w)


def _icon_external(cv, x, y, s, color, w):
    _stroke(cv, (x + 13, y + 4, x + 20, y + 4, x + 20, y + 11), color, w)
    _stroke(cv, (x + 20, y + 4, x + 11, y + 13), color, w)
    _stroke(cv, (x + 17, y + 14, x + 17, y + 20, x + 4, y + 20, x + 4, y + 7,
                 x + 10, y + 7), color, w)


def _icon_power(cv, x, y, s, color, w):
    cv.create_arc(x + 4, y + 4, x + 20, y + 20, start=300, extent=300,
                  style=tk.ARC, outline=color, width=w)
    _stroke(cv, (x + 12, y + 3, x + 12, y + 11), color, w)


def _icon_chevron(cv, x, y, s, color, w):
    _stroke(cv, (x + 9, y + 7, x + 15, y + 12, x + 9, y + 17), color, w)


def _icon_chevron_down(cv, x, y, s, color, w):
    _stroke(cv, (x + 7, y + 10, x + 12, y + 15, x + 17, y + 10), color, w)


def _icon_check(cv, x, y, s, color, w):
    _stroke(cv, (x + 5, y + 12, x + 10, y + 17, x + 19, y + 7), color, w)


def _icon_refresh(cv, x, y, s, color, w):
    cv.create_arc(x + 4, y + 4, x + 20, y + 20, start=40, extent=280,
                  style=tk.ARC, outline=color, width=w)
    cv.create_polygon(x + 20, y + 3, x + 21, y + 10, x + 15, y + 7, fill=color,
                      outline="")


def _icon_ball(cv, x, y, s, color, w):
    cv.create_oval(x + 3, y + 3, x + 21, y + 21, outline=color, width=w)
    cv.create_arc(x + 5, y + 5, x + 19, y + 19, start=210, extent=120,
                  style=tk.ARC, outline=color, width=w)


def _icon_gem(cv, x, y, s, color, w):
    cv.create_polygon(x + 12, y + 3, x + 20, y + 10, x + 12, y + 21,
                      x + 4, y + 10, fill="", outline=color, width=w)
    _stroke(cv, (x + 4, y + 10, x + 20, y + 10), color, w)


def _icon_star(cv, x, y, s, color, w):
    pts = []
    for i in range(10):
        radius = 9.5 if i % 2 == 0 else 4.0
        angle = -math.pi / 2 + i * math.pi / 5
        pts.extend((x + 12 + math.cos(angle) * radius,
                    y + 12 + math.sin(angle) * radius))
    cv.create_polygon(pts, fill="", outline=color, width=w)


def _icon_brawler(cv, x, y, s, color, w):
    cv.create_oval(x + 8, y + 3, x + 16, y + 11, outline=color, width=w)
    _stroke(cv, (x + 4, y + 21, x + 4, y + 18, x + 7, y + 14, x + 17, y + 14,
                 x + 20, y + 18, x + 20, y + 21), color, w)


def _icon_safe(cv, x, y, s, color, w):
    _stroke(cv, (x + 12, y + 2.5, x + 20, y + 6, x + 20, y + 12,
                 x + 12, y + 21, x + 4, y + 12, x + 4, y + 6, x + 12, y + 2.5),
            color, w)
    cv.create_oval(x + 9, y + 9, x + 15, y + 15, outline=color, width=w)


def _icon_zone(cv, x, y, s, color, w):
    cv.create_oval(x + 3, y + 3, x + 21, y + 21, outline=color, width=w)
    cv.create_oval(x + 9.5, y + 9.5, x + 14.5, y + 14.5, fill=color, outline="")


def _icon_crown(cv, x, y, s, color, w):
    cv.create_polygon(x + 3, y + 18, x + 4, y + 7, x + 9, y + 12, x + 12, y + 5,
                      x + 15, y + 12, x + 20, y + 7, x + 21, y + 18,
                      fill="", outline=color, width=w)


def _icon_cup(cv, x, y, s, color, w):
    _stroke(cv, (x + 7, y + 3, x + 17, y + 3, x + 16, y + 11, x + 12, y + 15,
                 x + 8, y + 11, x + 7, y + 3), color, w)
    _stroke(cv, (x + 12, y + 15, x + 12, y + 19), color, w)
    _stroke(cv, (x + 7, y + 20, x + 17, y + 20), color, w)
    _stroke(cv, (x + 7, y + 5, x + 3, y + 7, x + 7, y + 11), color, w)
    _stroke(cv, (x + 17, y + 5, x + 21, y + 7, x + 17, y + 11), color, w)


def _icon_target(cv, x, y, s, color, w):
    cv.create_oval(x + 4, y + 4, x + 20, y + 20, outline=color, width=w)
    _stroke(cv, (x + 12, y + 2, x + 12, y + 6), color, w)
    _stroke(cv, (x + 12, y + 18, x + 12, y + 22), color, w)
    _stroke(cv, (x + 2, y + 12, x + 6, y + 12), color, w)
    _stroke(cv, (x + 18, y + 12, x + 22, y + 12), color, w)


def _icon_monitor(cv, x, y, s, color, w):
    cv.create_rectangle(x + 3, y + 4, x + 21, y + 16, outline=color, width=w)
    _stroke(cv, (x + 9, y + 20, x + 15, y + 20), color, w)
    _stroke(cv, (x + 12, y + 16, x + 12, y + 20), color, w)


def _icon_code(cv, x, y, s, color, w):
    _stroke(cv, (x + 9, y + 5, x + 3, y + 12, x + 9, y + 19), color, w)
    _stroke(cv, (x + 15, y + 5, x + 21, y + 12, x + 15, y + 19), color, w)


def _icon_trash(cv, x, y, s, color, w):
    _stroke(cv, (x + 4, y + 6, x + 20, y + 6), color, w)
    _stroke(cv, (x + 6, y + 6, x + 7, y + 20, x + 17, y + 20, x + 18, y + 6),
            color, w)
    _stroke(cv, (x + 9, y + 3, x + 15, y + 3), color, w)


ICONS = {
    "dashboard": _icon_dashboard, "queue": _icon_queue,
    "brawler": _icon_brawler,
    "playstyle": _icon_playstyle, "history": _icon_history,
    "logs": _icon_logs, "settings": _icon_settings, "play": _icon_play,
    "stop": _icon_stop, "pause": _icon_pause, "profile": _icon_profile,
    "search": _icon_search, "folder": _icon_folder,
    "external": _icon_external, "power": _icon_power, "chevron": _icon_chevron,
    "chevron_down": _icon_chevron_down, "check": _icon_check,
    "refresh": _icon_refresh, "ball": _icon_ball, "gem": _icon_gem,
    "star": _icon_star, "safe": _icon_safe, "zone": _icon_zone,
    "crown": _icon_crown, "cup": _icon_cup, "target": _icon_target,
    "monitor": _icon_monitor, "code": _icon_code, "trash": _icon_trash,
}

OBJECTIVE_ICONS = {
    "ball": "ball", "gems": "gem", "stars": "star", "safe": "safe",
    "zone": "zone", "survive": "safe", "score": "cup", "boss": "crown",
}


class _Scaled:
    """A canvas that maps a 24 x 24 icon box onto (x, y, size)."""

    __slots__ = ("c", "ox", "oy", "k")

    def __init__(self, canvas, ox, oy, k):
        self.c = canvas
        self.ox = ox
        self.oy = oy
        self.k = k

    def _pts(self, pts):
        flat = []
        for item in pts:
            if isinstance(item, (list, tuple)):
                flat.extend(item)
            else:
                flat.append(item)
        out = []
        for i, value in enumerate(flat):
            out.append(self.ox + value * self.k if i % 2 == 0
                       else self.oy + value * self.k)
        return out

    def create_line(self, *pts, **kw):
        return self.c.create_line(*self._pts(pts), **kw)

    def create_rectangle(self, x1, y1, x2, y2, **kw):
        return self.c.create_rectangle(self.ox + x1 * self.k, self.oy + y1 * self.k,
                                       self.ox + x2 * self.k, self.oy + y2 * self.k,
                                       **kw)

    def create_oval(self, x1, y1, x2, y2, **kw):
        return self.c.create_oval(self.ox + x1 * self.k, self.oy + y1 * self.k,
                                  self.ox + x2 * self.k, self.oy + y2 * self.k, **kw)

    def create_polygon(self, *pts, **kw):
        return self.c.create_polygon(*self._pts(pts), **kw)

    def create_arc(self, x1, y1, x2, y2, **kw):
        return self.c.create_arc(self.ox + x1 * self.k, self.oy + y1 * self.k,
                                 self.ox + x2 * self.k, self.oy + y2 * self.k, **kw)


def icon(cv, name, x, y, size=18, color=MUTED, width=1.6):
    """Draw one icon centred on (x, y). Unknown names draw nothing."""
    draw = ICONS.get(name)
    if draw is None:
        return
    k = size / 24.0
    draw(_Scaled(cv, x - 12 * k, y - 12 * k, k), 0.0, 0.0, size, color, width)


# ---------------------------------------------------------------- widgets
class Panel(tk.Frame):
    """A rounded card. Put children in `.body`, not in the panel itself."""

    def __init__(self, master, *, fill=SURFACE, border=LINE, radius=14, pad=18,
                 bg=BG, height=None):
        super().__init__(master, bg=bg)
        self.fill = fill
        self.border = border
        self.radius = radius
        self.pad = pad
        # A 1 px requested size: the cell decides, not the canvas default. An
        # explicit height is for panels packed inside another card.
        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0,
                                 width=1, height=height or 1)
        self._canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self._canvas, bg=fill)
        self._win = self._canvas.create_window(pad, pad, anchor="nw", window=self.body)
        self._shape = None
        self._canvas.bind("<Configure>", self._resize)

    def _resize(self, event):
        w, h = event.width, event.height
        if self._shape is not None:
            self._canvas.delete("shape")
        self._shape = rounded(self._canvas, 0.5, 0.5, max(2, w - 1), max(2, h - 1),
                              self.radius, fill=self.fill, outline=self.border,
                              tags="shape")
        # One catch of light on the top edge, just inside the border: the whole
        # difference between a card and a flat rectangle. It is the only
        # gradient in the theme, and it costs one line.
        if w > self.radius * 2 + 6:
            self._canvas.create_line(self.radius, 1.5, w - self.radius, 1.5,
                                     fill=mix(self.border, TEXT, 0.10),
                                     tags="shape")
        self._canvas.tag_lower("shape")
        self._canvas.coords(self._win, self.pad, self.pad)
        self._canvas.itemconfigure(self._win, width=max(1, w - 2 * self.pad),
                                   height=max(1, h - 2 * self.pad))

    def fit(self):
        """Size a packed panel to its content. Grid cells size themselves."""
        self.update_idletasks()
        height = self.body.winfo_reqheight() + 2 * self.pad
        self._canvas.configure(height=height)


class Button(tk.Canvas):
    """Rounded button that glides on hover and springs on press."""

    def __init__(self, master, text, command=None, *, variant="primary", width=132,
                 height=38, icon_name=None, font_size=10, bg=BG):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.text = text
        self.command = command
        self.variant = variant
        self.font_size = font_size
        self.icon_name = icon_name
        self.w, self.h = width, height
        self._hover = 0.0
        self._target = 0.0
        self._enabled = True
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def _colors(self):
        if self.variant == "primary":
            return mix(ACCENT, ACCENT_HI, 0.65 * self._hover), ACCENT_INK
        if self.variant == "danger":
            return mix("#3A1B1C", "#4A2224", self._hover), BAD
        if self.variant == "quiet":
            # Rest on the widget's own background: a quiet button inside a card
            # must read as part of the card, not as a page-coloured hole in it.
            rest = str(self.cget("bg"))
            return mix(rest, SURFACE2, self._hover), TEXT if self._hover else MUTED
        return mix(SURFACE2, SURFACE3, self._hover), TEXT

    def _draw(self):
        self.delete("all")
        if self._enabled:
            fill, ink = self._colors()
        else:
            fill, ink = SURFACE2, DIM
        outline = fill if self.variant in ("primary", "quiet") else LINE
        if not self._enabled:
            outline = LINE_SOFT
        rounded(self, 0.5, 0.5, self.w - 0.5, self.h - 0.5, 9, fill=fill,
                outline=outline)
        weight = "bold" if self.variant == "primary" else "normal"
        if self.icon_name:
            text_w = measure(self.text, self.font_size, weight)
            start = (self.w - (13 + 7 + text_w)) / 2.0
            icon(self, self.icon_name, start + 6.5, self.h / 2, size=13,
                 color=ink, width=1.5)
            self.create_text(start + 20, self.h / 2 + 0.5, text=self.text,
                             anchor="w", fill=ink,
                             font=(FONT, self.font_size, weight))
        else:
            self.create_text(self.w / 2, self.h / 2 + 0.5, text=self.text, fill=ink,
                             font=(FONT, self.font_size, weight))

    def _enter(self, _):
        self._target = 1.0
        self._glide()

    def _leave(self, _):
        self._target = 0.0
        self._glide()

    def _glide(self):
        self._hover = ease(self._hover, self._target, 0.35)
        self._draw()
        if abs(self._hover - self._target) > 0.02:
            self.after(16, self._glide)

    def _press(self, _):
        self.move("all", 0, 1)

    def _release(self, _):
        self._draw()
        if self._enabled and self.command:
            self.command()

    def set_label(self, text, icon_name=None):
        """Resume and Pause are the same button with a different face."""
        self.text = text
        if icon_name is not None:
            self.icon_name = icon_name
        self._draw()

    def set_text(self, text):
        self.text = text
        self._draw()

    def set_enabled(self, on: bool):
        self._enabled = bool(on)
        self.configure(cursor="hand2" if on else "arrow")
        self._draw()


class IconButton(tk.Canvas):
    def __init__(self, master, icon_name, command=None, *, size=34, tone=MUTED,
                 bg=BG, tooltip=""):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.command = command
        self.size = size
        self.tone = tone
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: command and command())
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _draw(self):
        self.delete("all")
        if self._hover:
            rounded(self, 1, 1, self.size - 1, self.size - 1, 9, fill=SURFACE2,
                    outline=LINE)
        icon(self, self.icon_name, self.size / 2, self.size / 2, size=self.size * 0.5,
             color=TEXT if self._hover else self.tone, width=1.7)


class NavItem(tk.Canvas):
    HEIGHT = 38
    QUIET_HEIGHT = 34

    def __init__(self, master, icon_name, text, command, *, badge="", quiet=False):
        # Two weights, not two widgets: the pages you play sit at full height,
        # the record of them sits a little shorter and a shade quieter.
        self.quiet = quiet
        self.h = self.QUIET_HEIGHT if quiet else self.HEIGHT
        super().__init__(master, height=self.h, bg=RAIL,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.text = text
        self.command = command
        self.badge = badge
        self.active = False
        self._hover = False
        self.w = 200
        self.bind("<Configure>", self._resize)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self._draw()

    def _resize(self, event):
        self.w = event.width
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _):
        if self.command:
            self.command()

    def set_active(self, active: bool):
        self.active = active
        self._draw()

    def _draw(self):
        self.delete("all")
        w = max(40, self.w)
        h = self.h
        if self.active:
            # A warm tint, not a grey plate: the rail keeps the copper story.
            rounded(self, 1, 2, w - 1, h - 2, 9,
                    fill=mix(SURFACE2, ACCENT, 0.10), outline="")
            rounded(self, 0, h / 2 - 9, 2.5, h / 2 + 9, 1.2, fill=ACCENT, outline="")
        elif self._hover:
            rounded(self, 1, 2, w - 1, h - 2, 9, fill=mix(RAIL, SURFACE2, 0.60),
                    outline="")
        rest = DIM if self.quiet else MUTED
        tone = ACCENT if self.active else (TEXT if self._hover else rest)
        icon(self, self.icon_name, 21, h / 2, size=16 if self.quiet else 17,
             color=tone, width=1.6)
        self.create_text(38, h / 2 + 0.5, text=self.text, anchor="w",
                         fill=TEXT if self.active or self._hover else rest,
                         font=(FONT, 9 if self.quiet else 10,
                               "bold" if self.active else "normal"))
        if self.badge:
            self.create_text(w - 12, h / 2, text=self.badge, anchor="e",
                             fill=DIM, font=(MONO, 8))


class Pill(tk.Canvas):
    """A small status chip. `set` recolours it in place."""

    def __init__(self, master, text="", *, tone=MUTED, fill=SURFACE2,
                 border=LINE, dot=True, bg=BG, size=8):
        super().__init__(master, height=24, bg=bg, highlightthickness=0, bd=0)
        self.text = text
        self.tone = tone
        self.fill = fill
        self.border = border
        self.dot = dot
        self.size = size
        self._dot_tone = tone
        self._draw()

    def set_dot_tone(self, color):
        """Re-tint only the dot: a breathing live dot must not rebuild the chip."""
        if not self.dot or color == self._dot_tone:
            return
        self._dot_tone = color
        self.itemconfigure("dot", fill=color)

    def set(self, text=None, *, tone=None, fill=None, border=None, dot=None):
        before = (self.text, self.tone, self.fill, self.border, self.dot)
        if text is not None:
            self.text = text
        if tone is not None:
            self.tone = tone
        if fill is not None:
            self.fill = fill
        if border is not None:
            self.border = border
        if dot is not None:
            self.dot = dot
        if (self.text, self.tone, self.fill, self.border, self.dot) != before:
            self._draw()

    def _draw(self):
        self.delete("all")
        gap = 16 if self.dot else 0
        w = 12 + gap + measure(self.text, self.size, "bold") + 3
        h = 24
        self.configure(width=w)
        rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 11, fill=self.fill,
                outline=self.border)
        self._dot_tone = self.tone
        if self.dot:
            self.create_oval(9, h / 2 - 3, 15, h / 2 + 3, fill=self.tone, outline="",
                             tags="dot")
        self.create_text(10 + gap, h / 2, text=self.text, anchor="w", fill=self.tone,
                         font=(FONT, self.size, "bold"))


class Meter(tk.Frame):
    """Label, value and a thin rounded bar: the VvokAI-style read-out."""

    def __init__(self, master, label_text, *, bg=SURFACE, color=ACCENT, value=0.0,
                 text="", height=5, width=150, label_width=72, show_value=True):
        super().__init__(master, bg=bg)
        self.color = color
        self.show_value = show_value
        self._value = clamp(value)
        self._text = text
        self.top = tk.Frame(self, bg=bg)
        self.top.pack(fill="x")
        self.name = tk.Label(self.top, text=label_text, bg=bg, fg=MUTED,
                             font=(FONT, 8), anchor="w")
        self.name.pack(side="left")
        self.val = tk.Label(self.top, text=text, bg=bg, fg=TEXT,
                            font=(MONO, 8), anchor="e")
        self.val.pack(side="right")
        self.track = tk.Canvas(self, height=height + 1, bg=bg, highlightthickness=0,
                              bd=0, width=width)
        self.track.pack(fill="x", pady=(2, 0))
        self.track.bind("<Configure>", lambda e: self._draw())
        self.track.bind("<Button-1>", lambda e: self._draw())

    def set(self, value, text=None):
        self._value = clamp(value)
        if text is not None and text != self._text:
            self._text = text
            self.val.configure(text=text)
        self._draw()

    def _draw(self):
        cv = self.track
        cv.delete("all")
        w = cv.winfo_width()
        # Some Tk builds return a Tcl_Obj for this option; str() keeps the
        # drawing path working instead of raising inside a Configure callback.
        try:
            h = int(str(cv.cget("height")))
        except (TypeError, ValueError):
            h = 5
        if w <= 2:
            return
        rounded(cv, 0, 1, w, h - 1, (h - 2) / 2, fill=SURFACE3, outline="")
        fill_w = max(0.0, min(1.0, self._value)) * (w - 2)
        if fill_w >= 2:
            rounded(cv, 1, 1, 1 + fill_w, h - 1, (h - 2) / 2,
                    fill=mix(self.color, ACCENT_HI, 0.15), outline="")


class Sparkline(tk.Canvas):
    def __init__(self, master, width=214, height=34, *, bg=SURFACE, color=ACCENT):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0)
        self.w, self.h = width, height
        self.color = color
        self.data: list[float] = []
        self.bind("<Configure>", self._resize)

    def _resize(self, event):
        self.w, self.h = event.width, event.height
        self._draw()

    def push(self, value):
        self.data.append(float(value))
        if len(self.data) > 80:
            self.data.pop(0)
        self._draw()

    def clear(self):
        self.data = []
        self._draw()

    def _draw(self):
        self.delete("all")
        if len(self.data) < 2:
            return
        low, high = min(self.data), max(self.data)
        if high - low < 6.0:
            mid = (high + low) / 2.0
            low, high = mid - 3.0, mid + 3.0
        lo, hi = low - 1.0, high + 1.0
        step = self.w / (len(self.data) - 1)
        pts = []
        for i, value in enumerate(self.data):
            x = i * step
            y = self.h - (value - lo) / (hi - lo) * (self.h - 4) - 2
            pts.extend((x, y))
        area = [0, self.h] + pts + [self.w, self.h]
        self.create_polygon(area, fill=mix(SURFACE, self.color, 0.14), outline="")
        self.create_line(*pts, fill=self.color, width=1.6, smooth=True)
        self.create_oval(pts[-2] - 2, pts[-1] - 2, pts[-2] + 2, pts[-1] + 2,
                         fill=self.color, outline="")


class StatCard(Panel):
    def __init__(self, master, label_text, value="0", *, spark=False, tone=TEXT):
        super().__init__(master, pad=12)
        row = tk.Frame(self.body, bg=SURFACE)
        row.pack(fill="both", expand=True)
        labels = tk.Frame(row, bg=SURFACE)
        labels.pack(side="left")
        self.caption = tk.Label(labels, text=label_text.upper(), bg=SURFACE,
                                fg=MUTED, font=(FONT, 8, "bold"), anchor="w")
        self.caption.pack(anchor="w")
        self.value = tk.Label(labels, text=value, bg=SURFACE, fg=tone,
                              font=(FONT, 25, "bold"), anchor="w")
        self.value.pack(anchor="w", pady=(1, 0))
        self.spark = None
        if spark:
            self.spark = Sparkline(row, width=60, height=28, bg=SURFACE)
            self.spark.pack(side="right", fill="x", expand=True, padx=(10, 0),
                            pady=(12, 0))

    def set(self, value, tone=None):
        text = str(value)
        if text != self.value.cget("text"):
            self.value.configure(text=text)
        if tone is not None:
            self.value.configure(fg=tone)

    def set_label(self, text):
        self.caption.configure(text=text.upper())

    def push(self, value):
        if self.spark is not None:
            self.spark.push(value)


class Toggle(tk.Canvas):
    def __init__(self, master, value=False, command=None, *, bg=SURFACE):
        super().__init__(master, width=44, height=24, bg=bg, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.value = bool(value)
        self.command = command
        self.bg = bg
        self._pos = 1.0 if value else 0.0
        self.bind("<Button-1>", self._click)
        self._draw()

    def _click(self, _):
        self.value = not self.value
        self._target = 1.0 if self.value else 0.0
        self._animate()
        if self.command:
            self.command(self.value)

    def set(self, value):
        self.value = bool(value)
        self._pos = 1.0 if value else 0.0
        self._draw()

    def _animate(self):
        self._pos = ease(self._pos, 1.0 if self.value else 0.0, 0.4)
        self._draw()
        if abs(self._pos - (1.0 if self.value else 0.0)) > 0.03:
            self.after(16, self._animate)

    def _draw(self):
        self.delete("all")
        on = self._pos > 0.5
        rounded(self, 1, 3, 43, 21, 9, fill=mix(SURFACE3, ACCENT, self._pos * 0.9),
                outline="")
        x = 12 + self._pos * 20
        self.create_oval(x - 7, 5, x + 7, 19, fill=TEXT if on else MUTED, outline="")


class Radar(tk.Canvas):
    """Player at the centre, the world around it, at a fixed 8-tile range."""

    def __init__(self, master, size=150, *, bg=SURFACE):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0)
        self.size = size
        self.state = {}
        self.sweep = 0.0

    def set_state(self, state: dict):
        self.state = state or {}
        self._draw()

    def rotate(self, step=0.05):
        self.sweep = (self.sweep + step) % (math.pi * 2)
        self._draw()

    def _draw(self):
        self.delete("all")
        s = self.size
        c = s / 2.0
        r = c - 6
        for ring in (1.0, 0.66, 0.33):
            rr = r * ring
            self.create_oval(c - rr, c - rr, c + rr, c + rr, outline=LINE,
                             width=1)
        self.create_line(c - r, c, c + r, c, fill=LINE_SOFT)
        self.create_line(c, c - r, c, c + r, fill=LINE_SOFT)

        # A slow sweep, only while a session runs: a still radar on idle.
        if self.state.get("live"):
            for i in range(24):
                a = self.sweep - i * 0.05
                fade = 1.0 - i / 24.0
                x = c + math.cos(a) * r
                y = c + math.sin(a) * r
                self.create_line(c, c, x, y, fill=mix(SURFACE, ACCENT, fade * 0.5))

        player = self.state.get("player")
        if not player:
            return                      # rings only: a frame with no player
        span = max(1.0, float(self.state.get("range") or 500.0))

        def place(point):
            dx = (point[0] - player[0]) / span * r
            dy = (point[1] - player[1]) / span * r
            dist = math.hypot(dx, dy)
            if dist > r * 0.94:
                dx *= r * 0.94 / dist
                dy *= r * 0.94 / dist
            return c + dx, c + dy

        for enemy in self.state.get("enemies") or []:
            x, y = place(enemy)
            self.create_oval(x - 3.4, y - 3.4, x + 3.4, y + 3.4, fill=BAD, outline="")
        for mate in self.state.get("teammates") or []:
            x, y = place(mate)
            self.create_oval(x - 2.8, y - 2.8, x + 2.8, y + 2.8, fill=OK, outline="")
        if self.state.get("ball"):
            x, y = place(self.state["ball"])
            self.create_oval(x - 3.0, y - 3.0, x + 3.0, y + 3.0, fill=TEXT, outline="")
        if self.state.get("objective"):
            x, y = place(self.state["objective"])
            self.create_polygon(x, y - 6, x + 6, y, x, y + 6, x - 6, y,
                                outline=ACCENT, fill=ACCENT_TINT, width=1.4)
            self.create_line(c, c, x, y, fill=mix(SURFACE, ACCENT, 0.35), dash=(2, 3))

        self.create_oval(c - 4.5, c - 4.5, c + 4.5, c + 4.5, fill=ACCENT, outline="")
        self.create_oval(c - 8.5, c - 8.5, c + 8.5, c + 8.5, outline=mix(SURFACE, ACCENT, 0.35))
