"""VANTA's look: the palette, the vector icons and the widgets every page shares.

No theme engine and no images: every card, icon and bar is drawn on a Tk canvas
from the same handful of colours, so the app stays one small windowed exe.
"""
from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont

# The shapes live in their own module; the app still draws through these
# names, so every call site keeps its import.
from .shapes import (  # noqa: F401
    ARC_STEPS,
    LIGHT_INSET,
    glow_steps,
    lit_corner_points,
    lit_edge_points,
    rounded,
    rounded_points,
    stroke_for,
)

# ---------------------------------------------------------------- palette
# One dark neutral ramp and one accent. The page, the rail and the cards
# are three steps of the same grey; the orange is only an action or a
# focus. Green and red are status marks, never decoration.
BG = "#0E0F11"          # page
STAGE = "#0E0F11"       # the floor every page sits on, under its grid
RAIL = "#111214"        # sidebar
SURFACE = "#15171A"     # card
SURFACE2 = "#1B1E22"    # raised: buttons, active rows
SURFACE3 = "#24282D"    # hover on raised, and the static inset
RAISED = SURFACE3
LINE = "#34383E"
LINE_SOFT = "#24272C"
EDGE = "#42474E"
CONTROL = "#6E747D"
TEXT = "#ECEEF0"
MUTED = "#C0C6CC"
DIM = "#AEB4BB"
ACCENT = "#FF6A3D"
ACCENT_HI = "#FF8158"
ACCENT_INK = "#1A0C06"
ACCENT_TINT = "#2A1A13"
OK = "#4FD08A"
BAD = "#FF6262"
INFO = "#A4A9B0"         # a neutral, so the accent stays singular
FOCUS = "#FF6A3D"

# The palette is one table per theme, and the names above are its dark row.
# A theme switch reassigns those module names; every page reads them through
# `T.` at build time, so a window built after the switch is already in the
# new theme. The app saves the choice and starts with it, like the language.
_COLOR_NAMES = ("BG", "STAGE", "RAIL", "SURFACE", "SURFACE2", "SURFACE3",
                "LINE", "LINE_SOFT", "EDGE", "CONTROL", "TEXT", "MUTED",
                "DIM", "ACCENT", "ACCENT_HI", "ACCENT_INK", "ACCENT_TINT",
                "OK", "BAD", "INFO", "FOCUS")

_PALETTE_DARK = {name: globals()[name] for name in _COLOR_NAMES}

# The light row keeps the same meaning for every name: the page is the paper,
# the card is white and one step of grey separates the rows. The accent is a
# deeper orange, because the dark one on white fails contrast for small text.
_PALETTE_LIGHT = {
    "BG": "#F5F6F8",
    "STAGE": "#F5F6F8",
    "RAIL": "#ECEEF2",
    "SURFACE": "#FFFFFF",
    "SURFACE2": "#F1F3F6",
    "SURFACE3": "#E6EAEF",
    "LINE": "#D2D8DF",
    "LINE_SOFT": "#E2E6EB",
    "EDGE": "#B7BFC8",
    "CONTROL": "#5B636C",
    "TEXT": "#14171A",
    "MUTED": "#3E454D",
    "DIM": "#5A626B",
    "ACCENT": "#C2410C",
    "ACCENT_HI": "#DC5314",
    "ACCENT_INK": "#FFFFFF",
    "ACCENT_TINT": "#FDE8DE",
    "OK": "#12703C",
    "BAD": "#B42318",
    "INFO": "#5A626B",
    "FOCUS": "#C2410C",
}

PALETTE = "dark"       # what the next window is built in
PALETTES = ("dark", "light")


def use_palette(name: str) -> str:
    """Make `name` the palette for every widget built after this call."""
    global PALETTE, RAISED
    chosen = "light" if str(name).strip().lower() == "light" else "dark"
    row = _PALETTE_LIGHT if chosen == "light" else _PALETTE_DARK
    for key, value in row.items():
        globals()[key] = value
    RAISED = SURFACE3
    PALETTE = chosen
    return chosen


def is_dark() -> bool:
    return PALETTE == "dark"

# One family for the whole window: titles, body, controls and numbers.
# FALLBACK is the Windows 10 substitute.
FONT = "Segoe UI Variable"
FONT_TEXT = FONT
FALLBACK = "Segoe UI"                # Windows 10, or a missing face
MONO = FONT                          # one family: no fixed-width face
MONO_FALLBACK = FALLBACK

# ---------------------------------------------------------------- rhythm
# One scale, read by every page: the page margin, the inset inside a card,
# the gap between two cards and the gap between two rows. Pages used to
# invent their own numbers (16, 12, 14, 18) for the same distance, which is
# why two headers that should start on one line did not.
# The side margin is wider than the top one: the dense pages have no vertical
# slack left (the situation footer fits by 2 px at the opening size), so the
# air goes where it cannot hide a reading.
PAD_PAGE = 16          # the page margin, one number for every page
PAD_PAGE_X = 24        # the same margin on the sides, with a little more air
PAD_CARD = 16          # the inset inside a page-level card
PAD_TIGHT = 12          # the inset inside a small card or a strip
GAP_CARD = 12           # between two cards
GAP_TIGHT = 4           # between cards in a dense column
GAP_CONTROL = 8         # between two controls of equal weight
GAP_ROW = 4             # between two rows of a list
GAP_SECTION = 8          # between a page's header and its first block

# The buttons' height ladder: a button's height says where it sits. A page
# header carries 30, a card's own button (or segmented option) 28 and an
# action beside a card's heading 24; Home's hero Start is its own 56, and a
# button with no height of its own is a page header's 30. The ladder has
# one owner here, so two pages cannot pick two heights for the same kind
# of button.
BUTTON_H = 30
BUTTON_H_CARD = 28
BUTTON_H_TINY = 24

# The type scale is six steps, and nothing picks a size between them. An
# eyebrow is a caption, the body is reading copy, a control's word is the
# third step, a card title the fourth, the page title and its one big figure
# the fifth, and Home's greeting the sixth. The names below are roles; the
# tuple is the ladder itself, so a new role has to reuse a step instead of
# inventing a seventh.
TYPE_STEPS = (8, 9, 10, 12, 18, 30)
EYEBROW = TYPE_STEPS[0]  # the small label above a block
SMALL = TYPE_STEPS[1]    # a caption, a timestamp, a quiet note
BODY = TYPE_STEPS[2]     # reading copy and a control's ordinary word
LABEL = TYPE_STEPS[3]    # a control's own strong word
TITLE = TYPE_STEPS[4]    # a mode's or a card's title
DISPLAY = TYPE_STEPS[4]  # the page's own title in the top bar
METRIC = TYPE_STEPS[4]   # the one big number a card shows
HERO = TYPE_STEPS[4]     # a page's hero figure
GREETING = TYPE_STEPS[5]  # Home's one loud line: the part of the day and
                          # the account, above the page's title and the
                          # wordmark, so the first screen reads as a greeting
                          # instead of a second header


def is_scaled(widget, floor=1.5):
    """Whether the display is at least `floor` times the 96 dpi layout.

    Reading a font's linespace as a proxy for the display fixed five
    different thresholds that disagreed at 150%: Tk's font metrics are not
    linear in DPI. The display itself is.
    """
    try:
        return widget.winfo_fpixels("1i") / 96.0 >= floor - 0.01
    except tk.TclError:
        return False
# One radius scale for panels: the page badge, an inset inside a card, a
# page card or control, and the Home hero. A button's corner follows its
# height; rows and avatars keep their own small radii; a pill is half its
# height.
RADIUS_BADGE = 6
RADIUS_INSET = 8
RADIUS_CARD = 12
RADIUS_HERO = 16

_FONT_CACHE: dict = {}
_FONT_ROOT = None


def clear_fonts() -> None:
    """Drop cached Font objects while their interpreter is still alive."""
    global _FONT_ROOT, _FAMILY, _TEXT, _MONO
    _FONT_CACHE.clear()
    _FONT_ROOT = None
    _FAMILY = None
    _TEXT = None
    _MONO = None


_FAMILY: str | None = None
_TEXT: str | None = None
_MONO: str | None = None


def _pick(names, unix=()) -> str:
    """The first name this machine has, or a real face as the floor.

    `names` is the Windows order. When none of those faces exists, a Linux
    build would otherwise ask Tk for a font nobody installed and get a
    bitmap substitute: the shell then loses its type scale. The `unix`
    list is tried next, and the last step is Tk's own UI face, which exists
    on every platform. A headless run has no Tk root, so it keeps returning
    the Windows floor the layout contracts were measured on.
    """
    faces: set = set()
    root = tk._default_root
    if root is not None:
        try:
            faces = set(tkfont.families(root))
        except tk.TclError:
            faces = set()
    for name in names:
        if name in faces:
            return name
    if root is not None:
        for name in unix:
            if name in faces:
                return name
        try:
            return tkfont.nametofont("TkDefaultFont").actual("family")
        except tk.TclError:
            pass
    return names[-1]


_UNIX_SANS = ("DejaVu Sans", "Liberation Sans", "Noto Sans", "Cantarell")
_UNIX_MONO = ("DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Hack")


def family() -> str:
    """The crispest display face this machine has, resolved once."""
    global _FAMILY
    if _FAMILY is None:
        _FAMILY = _pick((FONT, FALLBACK), _UNIX_SANS)
    return _FAMILY


def text_family() -> str:
    """The reading face, resolved once: same fallback as the display face."""
    global _TEXT
    if _TEXT is None:
        _TEXT = _pick((FONT_TEXT, FONT, FALLBACK), _UNIX_SANS)
    return _TEXT


def mono() -> str:
    """The crispest fixed-width face this machine has, resolved once."""
    global _MONO
    if _MONO is None:
        _MONO = _pick((MONO, MONO_FALLBACK), _UNIX_MONO)
    return _MONO


def display_size(size: int) -> bool:
    """Whether a size is a title's; kept for callers that ask.

    The window has one family now, so this no longer picks a face. It
    remains the one place the title boundary is named.
    """
    return size > LABEL


def font(size: int, weight: str = "normal", face: str | None = None):
    """Cache fonts per interpreter: a Font dies with the Tk that made it.

    The ladder is read in two faces: Display carries titles, metrics and the
    page headline; Text carries the body, controls and their small labels.
    That pairing is the hierarchy, so a header, a button and a paragraph are
    never the only difference in weight at the same size. An explicit face
    is exact; only the fixed-width face resolves through its fallback.
    """
    global _FONT_ROOT
    root = tk._default_root
    if root is not _FONT_ROOT:
        _FONT_ROOT = root
        _FONT_CACHE.clear()
    if face in (MONO, MONO_FALLBACK):
        picked = mono()
    else:
        # One family for every role: an explicit face no longer changes it.
        picked = family()
    key = (picked, size, weight)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = tkfont.Font(family=picked, size=size, weight=weight)
    return _FONT_CACHE[key]


# Tests can inject the recorded Windows table here. It answers only for the
# strings in the table; every other call keeps the live Tk font.
_INJECTED = None


def inject_metrics(metrics) -> None:
    global _INJECTED
    _INJECTED = metrics


def measure(text: str, size: int = BODY, weight: str = "normal",
            face: str | None = None) -> int:
    if _INJECTED is not None and face is None:
        width = _INJECTED.width(text, size)
        if width is not None:
            return width
    return font(size, weight, face).measure(text)


def mix(c1: str, c2: str, t: float) -> str:
    """Blend two #rrggbb colours; t=0 is c1."""
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


# The two instrument lines sit above the decorative floor: the radar rings
# and the resting scroll thumb are read at a glance, not only when hovered.
RADAR_RING = mix(LINE, TEXT, 0.30)
SCROLL_THUMB = mix(SURFACE3, ACCENT, 0.52)


def ease(current: float, target: float, k: float = 0.28) -> float:
    return current + (target - current) * k


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def inside(control, event=None) -> bool:
    """A release that lands outside the control is not a click."""
    if event is None:
        return True
    return (0 <= event.x < max(1, control.winfo_width())
            and 0 <= event.y < max(1, control.winfo_height()))


class HoverMotion:
    """One pointer state for the canvas rows, cards and map tiles.

    These controls all answer the same two questions: how far the pointer
    has entered, and whether a press is still waiting for its release. The
    owner only draws; the shared methods own the timer, cancellation and
    the rule that an action fires on release, inside the control.
    """

    RATE = 0.32

    def _hover_setup(self):
        self._hover = 0.0
        self._hover_target = 0.0
        self._hover_job = None
        self._pressed = False
        self._press_action = None
        self.bind("<Enter>", self._enter, add="+")
        self.bind("<Leave>", self._leave, add="+")
        self.bind("<Destroy>", self._stop_hover, add="+")

    def _press_setup(self, action):
        self._press_action = action
        self.bind("<ButtonPress-1>", self._press, add="+")
        self.bind("<ButtonRelease-1>", self._release, add="+")

    def _enter(self, _event=None):
        self._hover_target = 1.0
        self._glide_hover()

    def _leave(self, _event=None):
        self._hover_target = 0.0
        self._glide_hover()

    def _glide_hover(self):
        self._stop_hover()
        self._hover = ease(self._hover, self._hover_target, self.RATE)
        self._draw()
        if abs(self._hover - self._hover_target) > 0.02:
            self._hover_job = self.after(16, self._glide_hover)

    def _stop_hover(self, _event=None):
        cancel(self, self._hover_job)
        self._hover_job = None

    def _press(self, _event=None):
        self._pressed = True
        self._draw()

    def _release(self, event=None):
        waiting = self._pressed
        self._pressed = False
        self._draw()
        if waiting and self._inside(event) and self._press_action is not None:
            self._press_action()

    def _inside(self, event) -> bool:
        return inside(self, event)


class DipMotion:
    """The press a control shows, and the action it owes on release.

    A Button, an IconButton and a Toggle all answer the same gesture: go
    down with the pointer, come back up, and act only if the pointer is
    still on the control. Sharing it keeps those three from drifting, and
    an action can no longer fire after a drag has left the control.
    """

    RATE = 0.4

    def _dip_setup(self, action):
        self._dip = 0.0
        self._dip_target = 0.0
        self._dip_job = None
        self._down = False
        self._dip_action = action
        self.bind("<ButtonPress-1>", self._press, add="+")
        self.bind("<ButtonRelease-1>", self._release, add="+")
        self.bind("<Destroy>", self._stop_dip, add="+")

    def _press(self, _event=None):
        if not getattr(self, "_enabled", True):
            return
        self._down = True
        self._dip = 1.0
        self._dip_target = 1.0
        self._draw()

    def _release(self, event=None):
        was_down = self._down
        self._down = False
        self._dip_target = 0.0
        self._glide_dip()
        if (was_down and getattr(self, "_enabled", True)
                and inside(self, event)):
            self._dip_action()

    def _glide_dip(self):
        self._stop_dip()
        self._dip = ease(self._dip, self._dip_target, self.RATE)
        self._draw()
        if abs(self._dip - self._dip_target) > 0.02:
            self._dip_job = self.after(16, self._glide_dip)

    def _stop_dip(self, _event=None):
        cancel(self, self._dip_job)
        self._dip_job = None


class ColorFade:
    """A chip's three colours, eased towards the state it is entering.

    A pure step keeps the easing out of Tk: a hidden test can check that the
    first frame is still the old colour and the last frame is exactly the
    target, without opening a window. `Pill` and the session state label only
    own the timer.
    """

    STEPS = 8
    FACTOR = 0.36

    def __init__(self, ink, fill, border):
        self.target = (ink, fill, border)
        self.shown = self.target
        self.left = 0

    def to(self, ink, fill, border):
        """Start a fade; `False` when the colours already match."""
        target = (ink, fill, border)
        if target == self.target and not self.left:
            return False
        self.target = target
        self.left = self.STEPS
        return True

    def step(self):
        """Move one frame; `False` at rest."""
        if not self.left:
            return False
        self.left -= 1
        if self.left:
            self.shown = tuple(mix(old, new, self.FACTOR) for old, new
                                 in zip(self.shown, self.target, strict=True))
        else:
            self.shown = self.target
        return True

    def finish(self):
        """Land on the target, after a close or an interrupted slide."""
        self.shown = self.target
        self.left = 0


def lit_mix(border, ink, accent, t: float) -> str:
    """Kept for the API: the flat design draws no lit edge.

    The surface is its own colour from corner to corner, so the only tone
    a card edge can be is its border.
    """
    return border


def divider(master, *, bg=None):
    """One 1 px rule. Every place that draws a rule uses this height."""
    return tk.Frame(master, bg=LINE_SOFT if bg is None else bg, height=1)


# ---------------------------------------------------------------- focus
def focusable(canvas, activate, repaint, *, radius=11, inset=2.0, tone=None):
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
    # A focus ring has to be visible against the fill it sits on. The cool
    # ring reads on every dark surface, but not on the copper primary
    # button; that control names its own dark ring instead.
    canvas._focus_tone = tone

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


def focus_ring(cv, w, h, radius=11, inset=2.0, tone=None):
    """Draw the keyboard's ring inside a control, in one place.

    Two concentric strokes, not one: a dark outer edge shows over copper
    and over a light map thumbnail, and the cool inner edge shows over
    every dark surface. A single tone could only work on one of them.
    """
    if w <= 2 * inset + 4 or h <= 2 * inset + 4:
        return
    rounded(cv, inset, inset, w - inset, h - inset, radius,
             fill="", outline=ACCENT_INK, width=3, tags="focus")
    rounded(cv, inset + 1, inset + 1, w - inset - 1, h - inset - 1,
             max(1, radius - 1), fill="", outline=tone or FOCUS, width=1,
             tags="focus")


def draw_ring(control, w, h, radius=None, inset=None):
    """The ring for this control, only while it has focus."""
    if not getattr(control, "_focused", False):
        return
    default_radius, default_inset = getattr(control, "_ring", (11, 2.0))
    focus_ring(control, w, h,
               default_radius if radius is None else radius,
               default_inset if inset is None else inset,
               getattr(control, "_focus_tone", None))


def card_heading(parent, text, *, bg=SURFACE, fg=MUTED, size=SMALL,
                  side=None, bottom=1):
    """A card's heading with one quiet copper underline.

    Every card heading used to start with bare type, so a page of cards read
    as a stack of labels rather than as sections. The rule is under the
    heading and starts on its first letter, not beside it: the type keeps
    the same left edge it would have on its own.
    """
    # 9 pt is one pixel taller than the old 8 pt heading. A 1 px foot,
    # instead of a row gap, keeps that pixel from pushing Settings past
    # the declared 1120x700 floor while every section gets the bigger type.
    row = tk.Frame(parent, bg=bg)
    if side is None:
        row.pack(fill="x", pady=(0, bottom))
    else:
        row.pack(side=side)
    label_widget = label(row, text, size=size, weight="bold", fg=fg, bg=bg)
    label_widget.pack(anchor="w")
    # Placed, not packed: the rule sits on the heading's own baseline and
    # adds no height, so a card does not lose a meter or a note to it.
    rule = tk.Frame(row, bg=mix(ACCENT, fg, 0.35), height=1, width=18)
    rule.place(x=0, rely=1.0, anchor="sw")
    return label_widget


def label(parent, text, size=BODY, weight="normal", fg=TEXT, bg=None,
          anchor="w", justify="left", **kw):
    if bg is None:
        try:
            bg = parent.cget("bg")
        except tk.TclError:
            bg = SURFACE
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=font(size, weight),
                    anchor=anchor, justify=justify, **kw)


def cancel(widget, job):
    """Cancel a queued Tk job whose id is still live.

    A job that already ran cannot be cancelled again: Tk raises, and the
    page's callers treat that as nothing left to stop. So a cancelled id
    is passed here and forgotten, never cancelled twice.
    """
    if job is not None:
        try:
            widget.after_cancel(job)
        except tk.TclError:
            pass


def set_if_changed(label, **options):
    """Set a label's options only when one of them really moves.

    A ``<Configure>`` often delivers the same room, and a write that changes
    nothing still re-fits the panel above it for nothing. Tk 8.6 hands back
    a ``Tcl_Obj`` for an option on some Python builds, which prints like
    the value it holds, so the compare goes through ``str``.
    """
    for name, value in options.items():
        if str(label.cget(name)) != str(value):
            label.configure(**options)
            return True
    return False


def rewrap(label, width, floor=200):
    """Re-wrap a label to the room it has; True when its wrap moved."""
    return set_if_changed(label, wraplength=max(floor, width))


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


def _icon_chevron_left(cv, x, y, s, color, w):
    _stroke(cv, (x + 15, y + 7, x + 9, y + 12, x + 15, y + 17), color, w)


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


def _icon_copy(cv, x, y, s, color, w):
    """Two sheets: the page behind and the copy in front."""
    _stroke(cv, (x + 8, y + 4, x + 4, y + 4, x + 4, y + 16, x + 8, y + 16),
            color, w)
    cv.create_rectangle(x + 8, y + 8, x + 20, y + 20, outline=color, width=w)


def _icon_trash(cv, x, y, s, color, w):
    _stroke(cv, (x + 4, y + 6, x + 20, y + 6), color, w)
    _stroke(cv, (x + 6, y + 6, x + 7, y + 20, x + 17, y + 20, x + 18, y + 6),
            color, w)
    _stroke(cv, (x + 9, y + 3, x + 15, y + 3), color, w)


def _icon_alert(cv, x, y, s, color, w):
    _stroke(cv, (x + 12, y + 3, x + 22, y + 21, x + 2, y + 21, x + 12, y + 3),
            color, w)
    _stroke(cv, (x + 12, y + 9, x + 12, y + 15), color, w)
    cv.create_oval(x + 11.2, y + 17.2, x + 12.8, y + 18.8, fill=color, outline="")


def _icon_disk(cv, x, y, s, color, w):
    cv.create_oval(x + 4, y + 4, x + 20, y + 9, outline=color, width=w)
    _stroke(cv, (x + 4, y + 6.5, x + 4, y + 17.5), color, w)
    _stroke(cv, (x + 20, y + 6.5, x + 20, y + 17.5), color, w)
    cv.create_arc(x + 4, y + 15, x + 20, y + 20, start=180, extent=180,
                  style=tk.ARC, outline=color, width=w)


ICONS = {
    "dashboard": _icon_dashboard, "queue": _icon_queue,
    "brawler": _icon_brawler,
    "playstyle": _icon_playstyle, "history": _icon_history,
    "logs": _icon_logs, "settings": _icon_settings, "play": _icon_play,
    "stop": _icon_stop, "pause": _icon_pause, "profile": _icon_profile,
    "search": _icon_search, "folder": _icon_folder,
    "external": _icon_external, "power": _icon_power, "chevron": _icon_chevron,
    "chevron_left": _icon_chevron_left,
    "chevron_down": _icon_chevron_down, "check": _icon_check,
    "refresh": _icon_refresh, "ball": _icon_ball, "gem": _icon_gem,
    "star": _icon_star, "safe": _icon_safe, "zone": _icon_zone,
    "crown": _icon_crown, "cup": _icon_cup, "target": _icon_target,
    "monitor": _icon_monitor, "code": _icon_code, "copy": _icon_copy,
    "trash": _icon_trash,
    "alert": _icon_alert, "disk": _icon_disk,
}

# One metric-to-mark agreement for every summary row. A page names the
# reading (`fps`, `sessions`, `disk`); the mark it draws is owned here.
METRIC_ICONS = {
    "fps": "monitor", "rendered": "play", "actions": "target",
    "errors": "alert", "sessions": "play", "won": "crown",
    "goals": "ball", "win": "star", "time": "history",
    "frames": "monitor", "disk": "disk",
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
    # The stroke is the 24 box's too: a 13 px icon gets its own hairline
    # where an 18 px one gets a line, and it is a whole pixel, so it is
    # one row instead of the two a fractional width is drawn in.
    draw(_Scaled(cv, x - 12 * k, y - 12 * k, k), 0.0, 0.0, size, color,
         stroke_for(size, width))


class IconSlot(tk.Canvas):
    """A square slot with one icon centred in it.

    The slot owns both halves of the geometry, so a small icon cannot be
    drawn from the corner again: its canvas and its centre come from the
    same size, with one pixel of breathing room for the stroke.
    """

    def __init__(self, master, name, *, size=13, pad=1, color=DIM,
                 bg=SURFACE, stroke=1.4):
        self.size = size
        self.pad = pad
        self.box = size + 2 * pad
        super().__init__(master, width=self.box, height=self.box, bg=bg,
                         highlightthickness=0, bd=0)
        icon(self, name, self.box / 2.0, self.box / 2.0, size=size,
             color=color, width=stroke)


def drop_images(widget) -> None:
    """Drop every PhotoImage a page holds, while its Tk root still runs.

    A Tk image reaches its `Tcl_AsyncDelete` when the garbage collector
    frees it from a worker thread after the root is gone. Releasing the
    images from the page tree here keeps every `image delete` on the main
    thread that still owns them.
    """
    try:
        children = widget.winfo_children()
    except tk.TclError:
        return
    for name, value in list(vars(widget).items()):
        if isinstance(value, tk.PhotoImage):
            setattr(widget, name, None)
    for child in children:
        drop_images(child)


# The controls live in one small module; theme keeps the names for every caller.
from .ui_controls import *  # noqa: E402,F401,F403,F405
