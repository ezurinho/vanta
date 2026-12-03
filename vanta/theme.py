"""VANTA's look: the palette, the vector icons and the widgets every page shares.

No theme engine and no images: every card, icon and bar is drawn on a Tk canvas
from the same handful of colours, so the app stays one small windowed exe.
"""
from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont

# ---------------------------------------------------------------- palette
BG = "#07090E"          # page, a shade deeper than the old flat black
RAIL = "#0A0C12"        # sidebar
SURFACE = "#0F131B"     # card
SURFACE2 = "#151A24"    # raised: buttons, active rows
SURFACE3 = "#1D2430"    # hover on raised
# A static inset inside a card or the rail (the Home mode switch, the
# session pick row, the rail version card): one clear step above its
# parent, no outline.
RAISED = SURFACE3
LINE = "#242D3B"
LINE_SOFT = "#171E29"
# The card edge: 1.5:1 against the card fill and 1.6:1 against the page,
# the floor where a 1 px contour reads as a shape instead of noise. Rows
# stay on LINE_SOFT; controls stay on LINE.
EDGE = "#2C3644"
TEXT = "#F2F4F8"
MUTED = "#94A0B0"
DIM = "#828E9D"        # the 7 px labels: 5.6:1 on a card, 4.7:1 on a raised surface
ACCENT = "#FF7A4D"      # copper, the VvokAI warmth
ACCENT_HI = "#FFA07A"
ACCENT_INK = "#1A0A05"
ACCENT_TINT = "#2E1811"
OK = "#5CE0A0"
BAD = "#FF6B6B"
WARN = "#F4C666"
INFO = "#78B7FF"
# The keyboard's ring. Cool on purpose: copper already means "this is the
# action", so the ring that says "the keyboard is here" cannot borrow it.
FOCUS = "#8FB7FF"

FONT = "Segoe UI Variable Display"   # Windows 11's display face
FALLBACK = "Segoe UI"                # Windows 10, or a missing face
MONO = "Cascadia Mono"   # Windows 11's fixed-width face
MONO_FALLBACK = "Consolas"  # Windows 10, or a missing face

# ---------------------------------------------------------------- rhythm
# One scale, read by every page: the page margin, the inset inside a card,
# the gap between two cards and the gap between two rows. Pages used to
# invent their own numbers (16, 12, 14, 18) for the same distance, which is
# why two headers that should start on one line did not.
# The side margin is wider than the top one: the dense pages have no vertical
# slack left (the situation footer fits by 2 px at the opening size), so the
# air goes where it cannot hide a reading.
PAD_PAGE = 16          # the page margin, one number for every page
PAD_PAGE_X = 20        # the same margin on the sides, with a little more air
PAD_CARD = 16          # the inset inside a page-level card
PAD_TIGHT = 12          # the inset inside a small card or a strip
GAP_CARD = 12           # between two cards
GAP_ROW = 4             # between two rows of a list
# The type scale. An eyebrow is the 7 px label above a block, then the
# small copy, the body copy, the label on a control, the title above it,
# the page's own title, a page metric and a page headline. A block picks
# one of these instead of its own size, so a control, a card and a page
# share one ladder instead of three guesses at the same numbers.
EYEBROW = 7
SMALL = 8
BODY = 9
LABEL = 11               # a control's own word: an arrow, a compact button
TITLE = 13               # a mode's or a card's title above its label
DISPLAY = 17             # the page's own title in the top bar
METRIC = 20             # the one big number a card shows
HERO = 25                # a page's hero figure
# One radius scale for panels: the page badge, an inset inside a card, a
# page card or control, and the Home hero. A button's corner follows its
# height; rows and avatars keep their own small radii; a pill is half its
# height.
RADIUS_BADGE = 7
RADIUS_INSET = 10
RADIUS_CARD = 14
RADIUS_HERO = 22

_FONT_CACHE: dict = {}
_FONT_ROOT = None


def clear_fonts() -> None:
    """Drop cached Font objects while their interpreter is still alive."""
    global _FONT_ROOT, _FAMILY, _MONO
    _FONT_CACHE.clear()
    _FONT_ROOT = None
    _FAMILY = None
    _MONO = None


_FAMILY: str | None = None
_MONO: str | None = None


def _pick(names) -> str:
    """The first name this Windows has, or the last one as the floor.

    `names` is a preference order: the crisp face of Windows 11 first and
    the one Windows 10 answers last, so a missing face never leaves Tk to
    substitute a font nobody chose.
    """
    faces: set = set()
    root = tk._default_root
    if root is not None:
        try:
            faces = set(tkfont.families(root))
        except tk.TclError:
            faces = set()
    return next((name for name in names if name in faces), names[-1])


def family() -> str:
    """The crispest face this Windows has, resolved once."""
    global _FAMILY
    if _FAMILY is None:
        _FAMILY = _pick((FONT, FALLBACK))
    return _FAMILY


def mono() -> str:
    """The crispest fixed-width face this Windows has, resolved once."""
    global _MONO
    if _MONO is None:
        _MONO = _pick((MONO, MONO_FALLBACK))
    return _MONO


def font(size: int, weight: str = "normal", face: str | None = None):
    """Cache fonts per interpreter: a Font dies with the Tk that made it."""
    global _FONT_ROOT
    root = tk._default_root
    if root is not _FONT_ROOT:
        _FONT_ROOT = root
        _FONT_CACHE.clear()
    picked = face or family()
    if picked == MONO:
        picked = mono()
    key = (picked, size, weight)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = tkfont.Font(family=picked, size=size, weight=weight)
    return _FONT_CACHE[key]


def measure(text: str, size: int = BODY, weight: str = "normal",
            face: str | None = None) -> int:
    return font(size, weight, face).measure(text)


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


DEPTH = 1.5        # the card's shadow step: two pixels, one inset
DEPTH_INK = 0.55   # how far the shadow drops into the page's own colour
VIGNETTE = 0.40     # how dark the stage's frame goes at the edge
VIGNETTE_EDGE = 0.035  # the frame's share of the smaller side
VIGNETTE_MIN = 9    # its floor: a small window still gets a visible edge


def elevation_points(w: int, h: int, r: int, drop: float = DEPTH) -> list:
    """The points of a card's shadow: the card's own shape, pushed down.

    The shadow ends inside the card's own box, so it never bleeds past the
    card on any side, and it keeps the same step at every size: a big card
    does not get a thicker one than a small card.
    """
    return rounded_points(drop, drop + 0.5, max(2.0, w - 1.0),
                          max(2.0, h - 1.0), r)


def rounded(cv, x1, y1, x2, y2, r, **kw):
    return cv.create_polygon(rounded_points(x1, y1, x2, y2, r), smooth=True, **kw)


def divider(master, *, bg=None):
    """One 1 px rule. Every place that draws a rule uses this height."""
    return tk.Frame(master, bg=LINE_SOFT if bg is None else bg, height=1)


# ---------------------------------------------------------------- focus
def focusable(canvas, activate, repaint, *, radius=11, inset=2.0):
    """Make a drawn control a keyboard control.

    A Tk canvas is not focusable and does not answer Space, so every control
    this app draws was reachable with a mouse only. This installs the three
    things Tab needs once: the widget joins the focus chain, a focus event
    repaints it (the ring itself is drawn by `draw_ring`), and Space, Return
    and the keypad's Enter run the same command a click runs. A disabled
    control ignores the keys, exactly as it ignores a click.
    """
    canvas.configure(takefocus=True)
    canvas._focused = False
    canvas._ring = (radius, inset)

    def enter(_event=None):
        canvas._focused = True
        repaint()

    def leave(_event=None):
        canvas._focused = False
        repaint()

    def key(_event=None):
        if getattr(canvas, "_enabled", True) and activate is not None:
            activate()
        return "break"

    canvas.bind("<FocusIn>", enter, add="+")
    canvas.bind("<FocusOut>", leave, add="+")
    canvas.bind("<space>", key, add="+")
    canvas.bind("<Return>", key, add="+")
    canvas.bind("<KP_Enter>", key, add="+")
    return canvas


def focus_ring(cv, w, h, radius=11, inset=2.0):
    """Draw the keyboard's ring inside a control, in one place."""
    if w <= 2 * inset + 2 or h <= 2 * inset + 2:
        return
    rounded(cv, inset, inset, w - inset, h - inset, radius,
             fill="", outline=FOCUS, width=2, tags="focus")


def draw_ring(control, w, h, radius=None, inset=None):
    """The ring for this control, only while it has focus."""
    if not getattr(control, "_focused", False):
        return
    default_radius, default_inset = getattr(control, "_ring", (11, 2.0))
    focus_ring(control, w, h,
               default_radius if radius is None else radius,
               default_inset if inset is None else inset)


def label(parent, text, size=BODY, weight="normal", fg=TEXT, bg=None,
          anchor="w", justify="left", **kw):
    if bg is None:
        try:
            bg = parent.cget("bg")
        except tk.TclError:
            bg = SURFACE
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=font(size, weight),
                    anchor=anchor, justify=justify, **kw)


# ---------------------------------------------------------------- icons
def _stroke(cv, points, color, width):
    cv.create_line(*points, fill=color, width=width, capstyle=tk.ROUND,
                   joinstyle=tk.ROUND)


def _icon_dashboard(cv, x, y, s, color, w):
    for dx, dy in ((0, 0), (12, 0), (0, 12), (12, 12)):
        cv.create_rectangle(x + 2 + dx, y + 2 + dy, x + 10 + dx, y + 10 + dy,
                            outline=color, width=w)


def _icon_queue(cv, x, y, s, color, w):
    for dy in (4, 11, 18):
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

    def __init__(self, master, *, fill=SURFACE, border=EDGE, radius=RADIUS_CARD,
                 pad=PAD_CARD,
                 bg=BG, height=None, depth=True):
        super().__init__(master, bg=bg)
        self.fill = fill
        self.depth = depth and bg == BG and not isinstance(master, Panel)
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
            self._canvas.delete("shadow")
        # The card floats a step above the page: a shadow two pixels below
        # the shape, mixed out of the page's own colour, so the card lifts
        # off it instead of sharing its flat plane. A card on a raised
        # parent gets no shadow at all, or the two steps would stack.
        if self.depth:
            drop = mix(self.cget("bg"), "#000000", DEPTH_INK)
            # The shadow is not the card: it gets its own tag, or a test that
            # asks for one shape finds two and reads the shadow's outline.
            shadow = self._canvas.create_polygon(
                elevation_points(w, h, self.radius), fill=drop,
                outline="", tags="shadow")
            self._canvas.tag_lower(shadow)
        self._shape = rounded(self._canvas, 0.5, 0.5, max(2, w - 1), max(2, h - 1),
                              self.radius, fill=self.fill,
                              outline=self.border or "", tags="shape")
        # A catch of light that fades from the copper edge into the border:
        # the card reads lit from the left, not outlined by a uniform line.
        # A borderless card has no edge to catch it, so it stays a clean fill.
        if self.border and w > self.radius * 2 + 6:
            x0, x1 = self.radius, w - self.radius
            steps = 28
            for i in range(steps):
                t = i / (steps - 1.0)
                start = x0 + (x1 - x0) * i / steps
                end = x0 + (x1 - x0) * (i + 1) / steps + 0.6
                glow = mix(self.border, TEXT, 0.10)
                glow = mix(glow, ACCENT, 0.34 * (1.0 - t) ** 2)
                self._canvas.create_line(start, 1.5, end, 1.5, fill=glow,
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
                 height=38, icon_name=None, font_size=LABEL, bg=BG, ambient=False):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.text = text
        self.command = command
        self.variant = variant
        self.font_size = font_size
        self.icon_name = icon_name
        self.w, self.h = width, height
        # The corner follows the control's height: the hero button used to
        # carry the same 9 px corner as a 24 px chip.
        self._radius = max(7, min(14, round(height * 0.30)))
        self._hover = 0.0
        self._target = 0.0
        self._enabled = True
        self._glide_job = None
        self._halo_item = None
        self._shine_item = None
        self.ambient = bool(ambient)
        self._phase = 0.0
        self._ambient_job = None
        self.bind("<Destroy>", self._stop_glide, add="+")
        if self.ambient:
            self.bind("<Destroy>", self._stop_ambient, add="+")
            self.bind("<Unmap>", self._stop_ambient, add="+")
            self.bind("<Map>", self.resume_ambient, add="+")
            self._ambient_job = self.after(40, self._ambient_loop)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        focusable(self, self.invoke, self._draw,
                  radius=max(4, round(self._radius - 1.5)))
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
        # The ambient phase changes two items per frame. Keep their ids and
        # update them in place instead of deleting and rebuilding the button.
        self._halo_item = None
        self._shine_item = None
        ambient_on = (self.ambient and self._enabled
                      and self.variant == "primary")
        pad = 3.0 if ambient_on else 0.5
        if ambient_on:
            wave = 0.5 + 0.5 * math.sin(self._phase * math.tau)
            glow = mix(str(self.cget("bg")), ACCENT, 0.24 + 0.18 * wave)
            self._halo_item = rounded(self, 0.5, 0.5, self.w - 0.5,
                                      self.h - 0.5, self._radius + 3, fill="",
                                      outline=glow, width=2)
        rounded(self, pad, pad, self.w - pad, self.h - pad, self._radius,
                fill=fill, outline=outline)
        if ambient_on:
            # A slow specular band. It is drawn before the words, so the label
            # stays crisp; the band only ever crosses the fill.
            span = max(1.0, self.w - 2 * pad)
            sx = pad + (self._phase * span) % span
            visible = 22 < sx < self.w - pad - 22
            self._shine_item = self.create_polygon(
                sx - 18, pad + 2, sx - 2, pad + 2,
                sx - 18, self.h - pad - 2, sx - 34, self.h - pad - 2,
                fill=mix(fill, TEXT, 0.16), outline="",
                state="normal" if visible else "hidden", tags="shine")
        # A lit edge, not a second border: the top of the fill catches the
        # light and its foot falls into the card. Drawn on the straight spans
        # only, so the corners keep the silhouette.
        if (self._enabled and self.variant != "quiet"
                and self.w - 2 * pad > 2 * self._radius + 2):
            if self.variant == "primary":
                lit, foot = mix(fill, TEXT, 0.20), mix(fill, ACCENT_INK, 0.35)
            else:
                lit, foot = mix(fill, TEXT, 0.10), mix(fill, BG, 0.45)
            # A bordered button keeps a pixel of fill between its LINE and
            # the lit edge, so the two do not merge into one 2 px rim.
            edge = 0.6 if self.variant == "primary" else 1.5
            self.create_line(pad + self._radius, pad + edge,
                             self.w - pad - self._radius, pad + edge,
                             fill=lit)
            self.create_line(pad + self._radius, self.h - pad - edge,
                             self.w - pad - self._radius, self.h - pad - edge,
                             fill=foot)
        weight = "bold" if self.variant == "primary" else "normal"
        if self.icon_name:
            text_w = measure(self.text, self.font_size, weight)
            start = (self.w - (13 + 7 + text_w)) / 2.0
            icon(self, self.icon_name, start + 6.5, self.h / 2, size=13,
                 color=ink, width=1.5)
            self.create_text(start + 20, self.h / 2 + 0.5, text=self.text,
                             anchor="w", fill=ink,
                             font=font(self.font_size, weight))
        else:
            self.create_text(self.w / 2, self.h / 2 + 0.5, text=self.text, fill=ink,
                             font=font(self.font_size, weight))
        draw_ring(self, self.w, self.h)

    def invoke(self):
        """What a click and Space both do: run the command when enabled."""
        if self._enabled and self.command:
            self.command()

    def _enter(self, _):
        self._target = 1.0
        self._glide()

    def _leave(self, _):
        self._target = 0.0
        self._glide()

    def _glide(self):
        if self._glide_job is not None:
            try:
                self.after_cancel(self._glide_job)
            except tk.TclError:
                pass
            self._glide_job = None
        self._hover = ease(self._hover, self._target, 0.35)
        self._draw()
        if abs(self._hover - self._target) > 0.02:
            self._glide_job = self.after(16, self._glide)

    def _stop_glide(self, _event=None):
        if self._glide_job is not None:
            try:
                self.after_cancel(self._glide_job)
            except tk.TclError:
                pass
            self._glide_job = None

    def _press(self, _):
        self.move("all", 0, 1)

    def _release(self, _):
        self._draw()
        self.invoke()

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
        if self.ambient:
            if on:
                self.resume_ambient()
            else:
                self._stop_ambient()
        self._draw()

    def _ambient_loop(self):
        try:
            if not self.winfo_exists():
                return
            if not self._enabled:
                # A disabled Start/Restart button does not need a 25 Hz job.
                self._ambient_job = None
                return
            if not self.winfo_ismapped():
                self._ambient_job = self.after(250, self._ambient_loop)
                return
            self._phase = (self._phase + 0.018) % 1.0
            ambient_on = (self.ambient and self._enabled
                          and self.variant == "primary")
            if ambient_on and self._halo_item is not None:
                wave = 0.5 + 0.5 * math.sin(self._phase * math.tau)
                glow = mix(str(self.cget("bg")), ACCENT, 0.24 + 0.18 * wave)
                self.itemconfigure(self._halo_item, outline=glow)
            if ambient_on and self._shine_item is not None:
                pad = 3.0
                span = max(1.0, self.w - 2 * pad)
                sx = pad + (self._phase * span) % span
                visible = 22 < sx < self.w - pad - 22
                self.itemconfigure(self._shine_item,
                                   state="normal" if visible else "hidden")
                if visible:
                    self.coords(self._shine_item,
                                sx - 18, pad + 2, sx - 2, pad + 2,
                                sx - 18, self.h - pad - 2,
                                sx - 34, self.h - pad - 2)
            self._ambient_job = self.after(40, self._ambient_loop)
        except tk.TclError:
            self._ambient_job = None

    def _stop_ambient(self, _event=None):
        if self._ambient_job is not None:
            try:
                self.after_cancel(self._ambient_job)
            except tk.TclError:
                pass
            self._ambient_job = None

    def pause_ambient(self):
        self._stop_ambient()

    def resume_ambient(self, _event=None):
        if (self.ambient and self._enabled and self._ambient_job is None
                and self.winfo_exists() and self.winfo_ismapped()):
            self._ambient_job = self.after(40, self._ambient_loop)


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
        self.bind("<Button-1>", self._click)
        focusable(self, self._click, self._draw, radius=8)
        self._draw()

    def _click(self, _event=None):
        if self.command:
            self.command()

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
        draw_ring(self, self.size, self.size, 8)


class NavItem(tk.Canvas):
    HEIGHT = 38
    QUIET_HEIGHT = 34

    def __init__(self, master, icon_name, text, command, *, badge="", quiet=False,
                 animate=False):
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
        self._ap = 0.0
        self._hp = 0.0
        self._job = None
        self.animate = bool(animate)
        self.w = 200
        self.bind("<Configure>", self._resize)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.bind("<Destroy>", self._stop_glide, add="+")
        focusable(self, self._click, self._draw, radius=9)
        self._draw()

    def _resize(self, event):
        self.w = event.width
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._glide()

    def _leave(self, _):
        self._hover = False
        self._glide()

    def _click(self, _event=None):
        if self.command:
            self.command()

    def _targets(self):
        return (1.0 if self.active else 0.0, 1.0 if self._hover else 0.0)

    def _glide(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        if not self.animate:
            self._ap, self._hp = self._targets()
            self._draw()
            return
        ap, hp = self._targets()
        self._ap = ease(self._ap, ap, 0.24)
        self._hp = ease(self._hp, hp, 0.30)
        self._draw()
        if self.winfo_exists() and (abs(self._ap - ap) > 0.02
                                    or abs(self._hp - hp) > 0.02):
            self._job = self.after(16, self._glide)

    def _stop_glide(self, _event=None):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def set_active(self, active: bool):
        active = bool(active)
        target = 1.0 if active else 0.0
        if (active == self.active and self._job is None
                and abs(self._ap - target) < 0.001):
            return
        self.active = active
        self._glide()

    def _draw(self):
        self.delete("all")
        w = max(40, self.w)
        h = self.h
        a, hover = self._ap, self._hp
        if a > 0.01:
            # A warm tint, not a grey plate: the rail keeps the copper story.
            fill = mix(RAIL, SURFACE2, 0.60)
            fill = mix(fill, ACCENT, 0.10 * a)
            rounded(self, 1, 2, w - 1, h - 2, 9, fill=fill, outline="")
            bar = 18.0 * a
            rounded(self, 0, h / 2 - bar / 2, 2.5, h / 2 + bar / 2, 1.2,
                    fill=ACCENT, outline="")
        elif hover > 0.01:
            rounded(self, 1, 2, w - 1, h - 2, 9,
                    fill=mix(RAIL, SURFACE2, 0.60 * hover), outline="")
        rest = DIM if self.quiet else MUTED
        tone = mix(rest, ACCENT, a)
        if hover > a:
            tone = mix(tone, TEXT, 0.55 * hover)
        icon(self, self.icon_name, 21, h / 2, size=16 if self.quiet else 17,
             color=tone, width=1.6)
        self.create_text(38, h / 2 + 0.5, text=self.text, anchor="w",
                         fill=mix(rest, TEXT, max(a, hover * 0.85)),
                         font=font(SMALL if self.quiet else BODY,
                               "bold" if a > 0.5 else "normal"))
        if self.badge:
            self.create_text(w - 12, h / 2, text=self.badge, anchor="e",
                             fill=DIM, font=font(SMALL, face=MONO))
        draw_ring(self, w, h, 9)


class Pill(tk.Canvas):
    """A small status chip. `set` recolours it in place."""

    def __init__(self, master, text="", *, tone=MUTED, fill=SURFACE2,
                 border=LINE, dot=True, bg=BG, size=SMALL):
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

    def beat(self, phase):
        """Breathe the dot without rebuilding the chip."""
        if not self.dot or not self.winfo_ismapped():
            return
        radius = 3.0 + 1.15 * (0.5 + 0.5 * math.sin(phase * 4.0))
        try:
            self.coords("dot", 12 - radius, 12 - radius, 12 + radius, 12 + radius)
        except tk.TclError:
            pass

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
                         font=font(self.size, "bold"))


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
                             font=font(SMALL), anchor="w")
        self.name.pack(side="left")
        self.val = tk.Label(self.top, text=text, bg=bg, fg=TEXT,
                            font=font(SMALL, face=MONO), anchor="e")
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
                                fg=MUTED, font=font(SMALL, "bold"), anchor="w")
        self.caption.pack(anchor="w")
        # Monospaced on purpose: a counting figure is redrawn every frame,
        # and proportional digits make the number jump sideways as it counts.
        self.value = tk.Label(labels, text=value, bg=SURFACE, fg=tone,
                              font=font(HERO, "bold", face=MONO), anchor="w")
        self.value.pack(anchor="w", pady=(1, 0))
        self.spark = None
        if spark:
            self.spark = Sparkline(row, width=60, height=28, bg=SURFACE)
            self.spark.pack(side="right", fill="x", expand=True, padx=(10, 0),
                            pady=(12, 0))
        # A summary row shares one figure size (fit_stat_row, below): a row
        # whose numbers differ in size reads as a mistake, not as hierarchy.
        self._value_size = HERO
        # The big figure is the card's point: ask for the height its own font
        # needs. The grid's row minimum used to cut the digits in half when
        # the display scaled the font above 100%.
        self.fit()

    def value_text(self):
        return str(self.value.cget("text"))

    def value_room(self):
        """The figure's share of the card, in pixels.

        A sparkline takes 60 px plus its 10 px gap on the right; the label's
        own padding and two pixels of slack account for the rest.
        """
        room = self.body.winfo_width() - (70 if self.spark else 0) - 6
        return max(24, room)

    def set_value_font(self, size):
        if size != self._value_size:
            self._value_size = size
            self.value.configure(font=font(size, "bold", face=MONO))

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


def fit_stat_row(cards):
    """One figure size for every metric in a summary row.

    The cards sit side by side, so they share a size: the largest hero size
    that lets every value fit its own card. The label adds a pixel of padding
    each side, so the check keeps two pixels of slack.
    """
    cards = [card for card in cards if card.value_text()]
    if not cards or any(card.body.winfo_width() <= 2 for card in cards):
        return
    texts = [card.value_text() for card in cards]
    rooms = [card.value_room() for card in cards]
    size = 14
    for candidate in (HERO, METRIC, 18, 16, 14):
        if all(measure(text, candidate, "bold", MONO) + 2 <= room
               for text, room in zip(texts, rooms, strict=True)):
            size = candidate
            break
    for card in cards:
        card.set_value_font(size)


class Toggle(tk.Canvas):
    def __init__(self, master, value=False, command=None, *, bg=SURFACE):
        super().__init__(master, width=44, height=24, bg=bg, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.value = bool(value)
        self.command = command
        self.bg = bg
        self._pos = 1.0 if value else 0.0
        self.bind("<Button-1>", self._click)
        focusable(self, self._click, self._draw, radius=9)
        self._draw()

    def _click(self, _event=None):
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
        draw_ring(self, 44, 24, 9)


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
        # The glass: a disc and a rim turn the rings into an instrument set
        # into the card, not rings floating on it.
        self.create_oval(c - r, c - r, c + r, c + r,
                         fill=mix(SURFACE, BG, 0.35), outline="")
        self.create_oval(c - r - 2, c - r - 2, c + r + 2, c + r + 2,
                         outline=mix(LINE, TEXT, 0.10))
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
