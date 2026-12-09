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
BG = "#090A0C"          # page, warm black instead of blue-black
STAGE = "#0B0C0F"       # the floor every page sits on, under its grid
RAIL = "#0D0E12"        # sidebar
SURFACE = "#131418"     # card
SURFACE2 = "#1B1C21"    # raised: buttons, active rows
SURFACE3 = "#282A33"    # hover on raised, and the static inset
# A static inset inside a card or the rail (the Home mode switch, the
# session pick row, the rail version card): one clear step above its
# parent, no outline.
RAISED = SURFACE3
LINE = "#3B3D45"
LINE_SOFT = "#26282F"
# The card edge: 2.2:1 against the card fill and 2.4:1 against the page,
# so a 1 px contour reads as a shape instead of noise. Rows stay on
# LINE_SOFT; controls stay on LINE.
EDGE = "#4C4E57"
# A control's own contour: 3.7:1 against its raised fill and 4.0:1
# against a card, so a secondary button, a toggle and a pill read as
# controls and not as another flat rectangle.
CONTROL = "#73757F"
TEXT = "#FAF7EF"
MUTED = "#C6C0B6"
DIM = "#BCB7AD"        # the 8 pt captions: 8.8:1 on a card, 7.2:1 on a raised surface
ACCENT = "#FF966C"      # copper, the VvokAI warmth
ACCENT_HI = "#FFC0A0"
ACCENT_INK = "#1B0A05"
ACCENT_TINT = "#332016"
OK = "#78E3B2"
BAD = "#FF9292"
INFO = "#9FCBFF"
# The keyboard's ring. Cool on purpose: copper already means "this is the
# action", so the ring that says "the keyboard is here" cannot borrow it.
FOCUS = "#9FC3FF"

# One UI family, two optical sizes: Display carries the title and up, Text
# the body and every control. MONO is the keycap/metric utility; FALLBACK
# is the Windows 10 substitute.
FONT = "Segoe UI Variable"
FONT_TEXT = FONT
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
TYPE_STEPS = (8, 9, 10, 12, 18, 34)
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
RADIUS_BADGE = 8
RADIUS_INSET = 12
RADIUS_CARD = 16
RADIUS_HERO = 24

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
    """A title and up is set in Display; body and controls in Text.

    This is the split itself, named once and tested without a window: a
    title's face is not a weight, and a control's face is not a title's
    smaller copy.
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
    if face is None:
        picked = family() if display_size(size) else text_family()
    elif face in (MONO, MONO_FALLBACK):
        picked = mono()
    else:
        picked = face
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
    """The light's own colour at `t`: the border at the end, lit at the start.

    The base fades out with the accent too, or the last span stayed at its
    strength and ended the light in a step of twenty levels short of the
    corner.
    """
    base = mix(border, ink, 0.10 * (1.0 - t) ** 2)
    return mix(base, accent, 0.34 * (1.0 - t) ** 2)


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


# ---------------------------------------------------------------- widgets
def floor(master) -> str:
    """The colour a widget stands on, as #rrggbb.

    A card or a chip that paints its own box in the page's colour instead
    of its parent's leaves a rectangle of the wrong floor around every
    rounded corner. Tk answers a *named* system colour for a widget whose
    root never set one ("SystemButtonFace"), and a named colour cannot be
    mixed, so it is resolved to the hex Tk reports for it.
    """
    try:
        raw = str(master.cget("bg"))
        r, g, b = master.winfo_rgb(raw)
    except (tk.TclError, ValueError):
        return BG
    return "#%02x%02x%02x" % (r >> 8, g >> 8, b >> 8)


class Panel(tk.Frame):
    """A rounded card. Put children in `.body`, not in the panel itself."""

    def __init__(self, master, *, fill=SURFACE, border=EDGE, radius=RADIUS_CARD,
                 pad=PAD_CARD, bg=None, height=None):
        bg = floor(master) if bg is None else bg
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
        self._size = (0, 0)
        self._canvas.bind("<Configure>", self._resize)

    def _resize(self, event):
        w, h = event.width, event.height
        # A Configure also arrives when the card is only moved or re-ordered:
        # the shape and its glow are the size's, so they are not redrawn
        # until the size really changes.
        if (w, h) == self._size:
            return
        self._size = (w, h)
        if self._shape is not None:
            self._canvas.delete("shape")
        self._shape = rounded(self._canvas, 0, 0, max(2, w - 1), max(2, h - 1),
                              self.radius, fill=self.fill,
                              outline=self.border or "", tags="shape")
        # The card's foot: a step of shade along its own bottom edge, where
        # it meets the page. Its shadow was a silhouette inside its own box,
        # which the card then covered: it painted no pixel, so the card read
        # flat, lifted by nothing.
        if self.border and w > self.radius * 2 + 6:
            foot = mix(self.fill, self.cget("bg"), 0.35)
            self._canvas.create_line(
                self.radius, h - 2, w - 1 - self.radius, h - 2,
                fill=foot, tags="shape")
        # A catch of light that fades from the copper edge into the border:
        # the card reads lit from the left, not outlined by a uniform line.
        # A borderless card has no edge to catch it, so it stays a clean fill.
        if self.border and w > self.radius * 2 + 6:
            # The light is one path: the corner's own quarter, then the
            # top edge. It runs two pixels in, clear of the border under
            # it, and its base fades out too, so it ends as the border.
            corner, spans = lit_edge_points(w, self.radius)
            steps = len(spans)
            row = LIGHT_INSET
            self._canvas.create_line(
                *corner, fill=lit_mix(self.border, TEXT, ACCENT, 0.0),
                tags="shape")
            for i, (start, end) in enumerate(spans):
                t = i / (steps - 1.0)
                self._canvas.create_line(
                    start, row, end, row, tags="shape",
                    fill=lit_mix(self.border, TEXT, ACCENT, t))
        # Below the body's window, above the shadow: lowering the shape to
        # the bottom of the canvas left the shadow over the card's surface,
        # so the card was drawn as its own shadow.
        self._canvas.tag_lower("shape", self._win)
        self._canvas.coords(self._win, self.pad, self.pad)
        self._canvas.itemconfigure(self._win, width=max(1, w - 2 * self.pad),
                                   height=max(1, h - 2 * self.pad))

    def fit(self):
        """Size a packed panel to its content. Grid cells size themselves."""
        self.update_idletasks()
        height = self.body.winfo_reqheight() + 2 * self.pad
        self._canvas.configure(height=height)


class Button(tk.Canvas, DipMotion):
    """Rounded button that glides on hover and dips on press."""

    def __init__(self, master, text, command=None, *, variant="primary", width=132,
                 height=BUTTON_H, icon_name=None, font_size=LABEL, bg=None):
        bg = floor(master) if bg is None else bg
        # A button is as wide as its own words: at 150% the literal
        # width clipped the label, and the label wrapped inside it.
        weight = "bold" if variant == "primary" else "normal"
        need = measure(text, font_size, weight) + (36 if icon_name else 16)
        width = max(width, need)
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
        self.bind("<Destroy>", self._stop_glide, add="+")
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._dip_setup(self.invoke)
        focusable(self, self.invoke, self._draw,
                  radius=max(4, round(self._radius - 1.5)),
                  tone=ACCENT_INK if variant == "primary" else None)
        self._draw()

    def _colors(self):
        if self.variant == "primary":
            return mix(ACCENT, ACCENT_HI, 0.38 * self._hover), ACCENT_INK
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
            # A disabled action is not a quiet action: its ink falls back
            # into the surface, so no one reads a dead control as a live one.
            fill, ink = SURFACE2, mix(DIM, SURFACE2, 0.42)
        dip = self._dip if self._enabled else 0.0
        if dip > 0.01:
            # Pressing deepens the body under the finger: the fill moves
            # towards the surface, not the whole button towards the page.
            if self.variant == "primary":
                fill = mix(fill, ACCENT_INK, 0.20 * dip)
            elif self.variant == "danger":
                fill = mix(fill, "#1B0D0E", 0.24 * dip)
            elif self.variant == "quiet":
                fill = mix(fill, BG, 0.14 * dip)
            else:
                fill = mix(fill, SURFACE, 0.28 * dip)
        outline = fill if self.variant in ("primary", "quiet") else CONTROL
        if self.variant == "ghost" and self._enabled:
            # A ghost control keeps its quiet body; copper on the contour is
            # what tells the pointer it is over an action, not a caption.
            outline = mix(CONTROL, ACCENT, 0.32 * self._hover)
            if dip > 0.01:
                outline = mix(outline, BG, 0.28 * dip)
        if not self._enabled:
            outline = LINE_SOFT
        rounded(self, 0, 0, self.w - 1, self.h - 1, self._radius,
                fill=fill, outline=outline)
        # A lit edge, not a second border: the top of the fill catches the
        # light and its foot falls into the card. Drawn on the straight spans
        # only, so the corners keep the silhouette.
        if (self._enabled and self.variant != "quiet"
                and self.w - 1 > 2 * self._radius + 2):
            if self.variant == "primary":
                lit, foot = mix(fill, TEXT, 0.20), mix(fill, ACCENT_INK, 0.35)
            else:
                lit, foot = mix(fill, TEXT, 0.10), mix(fill, BG, 0.45)
            if dip > 0.01:
                lit = mix(lit, fill, 0.55 * dip)
                foot = mix(foot, fill, 0.65 * dip)
            # A bordered button keeps a pixel of fill between its LINE and
            # the lit edge, so the two do not merge into one 2 px rim.
            edge = 0.6 if self.variant == "primary" else 1.5
            # The lit edge wraps its corner too: begun at the tangent
            # point, the corner's radius stayed dark.
            self.create_line(
                *lit_corner_points(0, 0, self._radius, edge), fill=lit)
            self.create_line(self._radius, edge, self.w - 1 - self._radius,
                             edge, fill=lit)
            self.create_line(self._radius, self.h - 1 - edge,
                             self.w - 1 - self._radius, self.h - 1 - edge,
                             fill=foot)
        weight = "bold" if self.variant == "primary" else "normal"
        text_y = self.h / 2 + 0.5 + 0.9 * dip
        if self.icon_name:
            text_w = measure(self.text, self.font_size, weight)
            start = (self.w - (13 + 7 + text_w)) / 2.0
            icon(self, self.icon_name, start + 6.5, self.h / 2 + 0.8 * dip,
                 size=13, color=ink, width=1.5)
            self.create_text(start + 20, text_y, text=self.text,
                             anchor="w", fill=ink,
                             font=font(self.font_size, weight))
        else:
            self.create_text(self.w / 2, text_y, text=self.text, fill=ink,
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
        cancel(self, self._glide_job)
        self._glide_job = None
        self._hover = ease(self._hover, self._target, 0.35)
        self._draw()
        if abs(self._hover - self._target) > 0.02:
            self._glide_job = self.after(16, self._glide)

    def _stop_glide(self, _event=None):
        cancel(self, self._glide_job)
        self._glide_job = None

    def set_label(self, text, icon_name=None):
        """Resume and Pause are the same button with a different face."""
        self.text = text
        if icon_name is not None:
            self.icon_name = icon_name
        self._draw()

    def set_enabled(self, on: bool):
        self._enabled = bool(on)
        self.configure(cursor="hand2" if on else "arrow")
        if not on:
            # A control that is switched off must not keep a press it was
            # given while it still answered.
            self._dip = self._dip_target = 0.0
            self._stop_dip()
        self._draw()


class Keycap(tk.Canvas):
    """A small printed key: rounded inset, mono type and no fake bevel.

    Every shortcut in the app is this one shape, so Home's SPACE, the
    dashboard's start/stop key and Settings' three shortcuts cannot look
    like three different widgets.
    """

    MIN_HEIGHT = 16

    def __init__(self, master, text, *, font_size=EYEBROW, bg=None):
        bg = floor(master) if bg is None else bg
        label = self.label = font(font_size, face=MONO)
        h = max(self.MIN_HEIGHT, label.metrics("linespace") + 4)
        w = label.measure(text) + 14
        super().__init__(master, width=w, height=h, bg=bg,
                         highlightthickness=0, bd=0)
        self.text = text
        self._bg = bg
        # `_w` is Tkinter's own Tcl path for the widget, not this
        # canvas's width: writing the width there made `delete("all")" run
        # against the command name `56` and the app could not start.
        self._key_w, self._key_h = w, h
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self._key_w, self._key_h
        rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 4,
                fill=mix(self._bg, BG, 0.55), outline=LINE)
        self.create_text(w / 2, h / 2 + 0.5, text=self.text, fill=DIM,
                         font=self.label)


class IconButton(tk.Canvas, DipMotion):
    def __init__(self, master, icon_name, command=None, *, size=34, tone=MUTED,
                 bg=None):
        bg = floor(master) if bg is None else bg
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.command = command
        self.size = size
        self.tone = tone
        self._hover = 0.0
        self._hover_target = 0.0
        self._hover_job = None
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._dip_setup(self._click)
        self.bind("<Destroy>", self._stop_motion, add="+")
        focusable(self, self._click, self._draw, radius=8)
        self._draw()

    def _click(self, _event=None):
        if self.command:
            self.command()

    def _enter(self, _):
        self._hover_target = 1.0
        self._glide_hover()

    def _leave(self, _):
        self._hover_target = 0.0
        self._glide_hover()

    def _glide_hover(self):
        cancel(self, self._hover_job)
        self._hover_job = None
        self._hover = ease(self._hover, self._hover_target, 0.32)
        self._draw()
        if abs(self._hover - self._hover_target) > 0.02:
            self._hover_job = self.after(16, self._glide_hover)

    def _stop_motion(self, _event=None):
        cancel(self, self._hover_job)
        self._hover_job = None

    def _draw(self):
        self.delete("all")
        hover = self._hover
        dip = self._dip
        floor = str(self.cget("bg"))
        fill = mix(floor, SURFACE3, hover)
        if dip > 0.01:
            fill = mix(fill, ACCENT_TINT, 0.55 * dip)
            fill = mix(fill, ACCENT, 0.10 * dip)
        outline = mix(CONTROL, ACCENT, 0.38 * hover)
        if dip > 0.01:
            outline = mix(outline, BG, 0.22 * dip)
        rounded(self, 1, 1, self.size - 1, self.size - 1, 9,
                fill=fill if (hover > 0.01 or dip > 0.01) else "",
                outline=outline)
        ink = mix(self.tone, TEXT, 0.78 * hover)
        if dip > 0.01:
            ink = mix(ink, TEXT, 0.35 * dip)
        icon(self, self.icon_name, self.size / 2,
             self.size / 2 + 0.7 * dip, size=self.size * 0.5,
             color=ink, width=1.7)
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
        cancel(self, self._job)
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
        cancel(self, self._job)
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
            fill = mix(RAIL, SURFACE3, 0.82)
            fill = mix(fill, ACCENT, 0.07 * a)
            rounded(self, 1, 2, w - 1, h - 2, 10, fill=fill, outline="")
            # A lit top edge reads the active cell as a raised surface, not
            # a darker row that happens to have copper in it.
            self.create_line(14, 2.5, w - 14, 2.5, width=1,
                             fill=mix(fill, TEXT, 0.10 * a))
            bar = 18.0 * a
            rounded(self, 0, h / 2 - bar / 2 - 1, 6.0, h / 2 + bar / 2 + 1,
                    4.0, fill=mix(fill, ACCENT, 0.22 * a), outline="")
            rounded(self, 0, h / 2 - bar / 2, 3.0, h / 2 + bar / 2, 2.0,
                    fill=ACCENT, outline="")
        elif hover > 0.01:
            rounded(self, 1, 2, w - 1, h - 2, 9,
                    fill=mix(RAIL, SURFACE2, 0.60 * hover), outline="")
        rest = DIM if self.quiet else MUTED
        tone = mix(rest, ACCENT, a)
        if hover > a:
            tone = mix(tone, TEXT, 0.55 * hover)
        icon(self, self.icon_name, 21, h / 2, size=16 if self.quiet else 17,
             color=mix(tone, ACCENT, a), width=1.6)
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

    HEIGHT = 24  # the chip's one height: its canvas and its draw both use it

    def __init__(self, master, text="", *, tone=MUTED, fill=SURFACE2,
                 border=CONTROL, dot=True, bg=None, size=SMALL):
        bg = floor(master) if bg is None else bg
        super().__init__(master, height=self.HEIGHT, bg=bg,
                         highlightthickness=0, bd=0)
        self.text = text
        self.tone = tone
        self.fill = fill
        self.border = border
        self.dot = dot
        self.size = size
        # The shown colours glide towards the targets; the text changes at
        # once, so a state is named immediately and only its body settles.
        self._shown = ColorFade(tone, fill, border)
        self._dot_tone = None
        self._fade_job = None
        self.bind("<Destroy>", self._stop_fade, add="+")
        self._draw()

    def _motion(self):
        """A plain Tk root has no app flag: it does not animate."""
        try:
            return bool(getattr(self.winfo_toplevel(), "animations", False))
        except tk.TclError:
            return False

    def _stop_fade(self, _event=None):
        job, self._fade_job = self._fade_job, None
        cancel(self, job)
        self._shown.finish()

    def _start_fade(self):
        """One short fade for a state change, not a loop on every set()."""
        if not self._motion():
            self._shown.finish()
            self._draw()
            return
        self._draw()
        if self._fade_job is None:
            self._fade_job = self.after(16, self._fade)

    def _fade(self):
        self._fade_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive:
            return
        if self._shown.step():
            self._draw()
        if self._shown.left and self._fade_job is None:
            self._fade_job = self.after(16, self._fade)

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
        after = (self.text, self.tone, self.fill, self.border, self.dot)
        if after == before:
            return
        self._dot_tone = None
        if self._shown.to(self.tone, self.fill, self.border):
            self._start_fade()
        else:
            self._draw()

    def _draw(self):
        self.delete("all")
        gap = 16 if self.dot else 0
        w = 12 + gap + measure(self.text, self.size, "bold") + 3
        h = self.HEIGHT
        self.configure(width=w)
        ink, body, edge = self._shown.shown
        rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 11, fill=body,
                outline=edge)
        dot = self._dot_tone or ink
        if self.dot:
            self.create_oval(9, h / 2 - 3, 15, h / 2 + 3, fill=dot, outline="",
                             tags="dot")
        self.create_text(10 + gap, h / 2, text=self.text, anchor="w",
                         fill=ink, font=font(self.size, "bold"))


class ScrollRail(tk.Canvas):
    """A quiet, rounded scroll rail instead of the native Windows bar.

    The native scrollbar is the one control Tk still draws with its own
    square trough, and on the dark page it reads as a piece of another
    application. This one owns its track and thumb, supports dragging and a
    click on the track, and reports through the same `set`/`moveto` pair Tk
    expects from `yscrollcommand`.
    """

    def __init__(self, master, command, *, width=10, bg=STAGE):
        # It starts with nothing to scroll: one pixel, not a ten-pixel gap
        # that the first `set` would then take away a frame later.
        super().__init__(master, width=1, height=1, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.w = width
        self._first = 0.0
        self._last = 1.0
        self._full = True
        self._drag = None
        self._drag_from = 0.0
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda e: self._draw(hover=True))
        self.bind("<Leave>", lambda e: self._draw(hover=False))
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Button-4>", self._wheel)
        self.bind("<Button-5>", self._wheel)

    def set(self, first, last):
        """Tk's scroll protocol: the visible fraction, as two strings."""
        try:
            first, last = float(first), float(last)
        except (TypeError, ValueError):
            return
        first = clamp(first)
        last = clamp(last, first, 1.0)
        if abs(first - self._first) < 1e-4 and abs(last - self._last) < 1e-4:
            return
        self._first, self._last = first, last
        # A rail over content that already fits is a lie: hide it and stop
        # accepting clicks, instead of showing a thumb that moves nothing.
        self._full = (self._last - self._first) >= 0.999
        self.configure(cursor="arrow" if self._full else "hand2",
                       width=1 if self._full else self.w)
        self._draw()

    def _track(self):
        # A canvas that is still one pixel high before its first Configure
        # must not draw an inverted track; the thumb keeps a real length.
        h = max(40, self.winfo_height())
        top, bottom = 4.0, h - 4.0
        return top, bottom

    def _thumb(self):
        top, bottom = self._track()
        span = max(1.0, bottom - top)
        y1 = top + span * self._first
        y2 = top + span * self._last
        if y2 - y1 < 24.0:
            middle = (y1 + y2) / 2.0
            y1, y2 = middle - 12.0, middle + 12.0
        return max(top, y1), min(bottom, y2)

    def _draw(self, hover=False):
        if not self.winfo_exists():
            return
        self.delete("all")
        if self._full:
            return
        w = self.w or self.winfo_width()
        x = w / 2.0
        top, bottom = self._track()
        rounded(self, x - 2, top, x + 2, bottom, 4,
                fill=mix(STAGE, LINE, 0.80), outline="")
        y1, y2 = self._thumb()
        # A rail that has to be found is not quiet, it is invisible: the
        # rest thumb carries enough copper to read against the page, and
        # hover still takes it to the full accent.
        tone = ACCENT if hover or self._drag is not None else SCROLL_THUMB
        rounded(self, x - 3, y1, x + 3, y2, 6, fill=tone, outline="")

    def _press(self, event):
        if self._full:
            return
        y1, y2 = self._thumb()
        if y1 <= event.y <= y2:
            self._drag = event.y
            self._drag_from = self._first
            self._draw()
            return
        top, bottom = self._track()
        ratio = clamp((event.y - top) / max(1.0, bottom - top))
        self.command("moveto", ratio)
        self._draw()

    def _move(self, event):
        if self._full or self._drag is None:
            return
        top, bottom = self._track()
        span = max(1.0, bottom - top)
        fraction = self._drag_from + (event.y - self._drag) / span
        self.command("moveto", clamp(fraction, 0.0, 1.0 - (self._last - self._first)))
        self._draw()

    def _release(self, _event):
        self._drag = None
        self._draw()

    def _wheel(self, event):
        if self._full:
            return "break"
        if getattr(event, "num", None) == 4:
            step = -1
        elif getattr(event, "num", None) == 5:
            step = 1
        else:
            step = -1 if event.delta > 0 else 1
        self.command("scroll", str(3 * step), "units")
        return "break"


class Meter(tk.Frame):
    """Label, value and a thin rounded bar: the VvokAI-style read-out."""

    def __init__(self, master, label_text, *, bg=SURFACE, color=ACCENT, value=0.0,
                 text="", height=5, width=150, show_value=True):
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
    def __init__(self, master, label_text, value="0", *, spark=False, tone=TEXT,
                 icon_name=None):
        # The caption and its mark share the card's width. At 150% a 12 px
        # inset left 134 px for a 124 px caption plus its mark, so the
        # caption wrapped and pushed the whole summary row down. Eight px
        # gives the caption its line back without changing the 100% card.
        inset = 8 if is_scaled(master) else 12
        super().__init__(master, pad=inset)
        row = tk.Frame(self.body, bg=SURFACE)
        row.pack(fill="both", expand=True)
        self.labels = tk.Frame(row, bg=SURFACE)
        self.labels.pack(side="left")
        labels = self.labels
        head = tk.Frame(labels, bg=SURFACE)
        head.pack(anchor="w")
        # A metric carries the same tiny mark as the page it belongs to: the
        # four numbers read as four readings, not as four unlabelled columns.
        self.mark = None
        if icon_name:
            self.mark = IconSlot(head, icon_name, size=10, bg=SURFACE,
                                 color=MUTED, stroke=1.2)
            self.mark.pack(side="left", padx=(0, 4))
        self._label_text = label_text.upper()
        self.caption = tk.Label(head, text=self._label_text, bg=SURFACE,
                                fg=MUTED, font=font(SMALL, "bold"), anchor="w",
                                justify="left", wraplength=0)
        self.caption.pack(side="left", anchor="w")
        self._mark_on = self.mark is not None
        # Monospaced on purpose: a counting figure is redrawn every frame,
        # and proportional digits make the number jump sideways as it counts.
        self.value = tk.Label(labels, text=value, bg=SURFACE, fg=tone,
                              font=font(HERO, "bold", face=MONO), anchor="w")
        self.value.pack(anchor="w", pady=(1, 0))
        self.spark = None
        self._spark_on = False
        if spark:
            self.spark = Sparkline(row, width=60, height=28, bg=SURFACE)
            self.spark.pack(side="right", fill="x", expand=True, padx=(10, 0),
                            pady=(12, 0))
            self._spark_on = True
        # At 150 % the Spanish dashboard caption is wider than its card.
        # It wraps under its own mark, and the sparkline steps aside
        # instead of shrinking to one column of pixels.
        labels.bind("<Configure>", self._fit_caption_soon, add="+")
        self._caption_job = None
        self._caption_width = -1
        self.bind("<Destroy>", self._stop_caption_fit, add="+")
        # A summary row shares one figure size (fit_stat_row, below): a row
        # whose numbers differ in size reads as a mistake, not as hierarchy.
        self._value_size = HERO
        # The big figure is the card's point: ask for the height its own font
        # needs. The grid's row minimum used to cut the digits in half when
        # the display scaled the font above 100%.
        self.fit()
        # The card is wider than its label frame, and the label frame only
        # knows its text's width: wait for the card's real width before
        # deciding whether the caption needs a second line.
        self._fit_caption_soon()

    def value_text(self):
        return str(self.value.cget("text"))

    def value_room(self):
        """The figure's share of the card, in pixels.

        A sparkline takes 60 px plus its 10 px gap on the right; the label's
        own padding and two pixels of slack account for the rest.
        """
        room = self.body.winfo_width() - (70 if self._spark_on else 0) - 6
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
        self._label_text = text.upper()
        self.caption.configure(text=self._label_text)
        if self._caption_job is None:
            self._caption_job = self.after_idle(self._fit_caption)

    def _stop_caption_fit(self, _event=None):
        job, self._caption_job = self._caption_job, None
        cancel(self, job)

    def _fit_caption(self):
        """The caption wraps before it clips or steals the sparkline."""
        self._caption_job = None
        try:
            width = self.labels.winfo_width()
        except tk.TclError:
            return
        if width <= 2:
            return
        # At 150% the mark plus a Spanish caption is wider than the card.
        # The mark is decoration; the caption is the reading's name. Hide
        # the mark before wrapping the name into a second line.
        want_mark = not is_scaled(self)
        if self.mark is not None and want_mark != self._mark_on:
            self._mark_on = want_mark
            if want_mark:
                self.mark.pack(side="left", padx=(0, 4), before=self.caption)
            else:
                self.mark.pack_forget()
        mark = (self.mark.winfo_reqwidth() + 4
                if self.mark is not None and self._mark_on else 0)
        # The caption's own border and the two-pixel slack are part of the
        # room: a wrap measured to the frame still asked three pixels too
        # many for the last Spanish profile caption.
        wrap = max(60, width - mark - 4)
        set_if_changed(self.caption, wraplength=wrap)
        # Only a caption that needs a second line takes the sparkline's
        # room: short labels keep their spark at 100 %.
        wrapped = font(SMALL, "bold").measure(self._label_text) > wrap
        want_spark = not wrapped
        if self.spark is not None and want_spark != self._spark_on:
            if want_spark:
                self.spark.pack(side="right", fill="x", expand=True,
                                padx=(10, 0), pady=(12, 0))
            else:
                self.spark.pack_forget()
            self._spark_on = want_spark
        # A wrapped caption is a second line: the card grows with it, or
        # the digits below it are cut. The height is set here directly,
        # not with `fit()`: its idle loop must not re-enter this
        # Configure, and the body's request is already up to date.
        try:
            height = self.body.winfo_reqheight() + 2 * self.pad
        except tk.TclError:
            return
        set_if_changed(self._canvas, height=height)

    def _fit_caption_soon(self, _event=None):
        """Fit once per width change, not once per Configure event.

        A hidden card is one pixel wide, and its fitting pass writes its own
        height: scheduling unconditionally made Configure feed itself and
        `update()` never drained.
        """
        try:
            width = self.labels.winfo_width()
        except tk.TclError:
            return
        if width == self._caption_width:
            return
        self._caption_width = width
        if self._caption_job is None:
            self._caption_job = self.after_idle(self._fit_caption)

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
    sizes = (HERO, METRIC, 18, 16, 14, 13, 12, 11, 10)
    size = sizes[-1]
    for candidate in sizes:
        if all(measure(text, candidate, "bold", MONO) + 2 <= room
               for text, room in zip(texts, rooms, strict=True)):
            size = candidate
            break
    for card in cards:
        card.set_value_font(size)


class Toggle(tk.Canvas, DipMotion):
    def __init__(self, master, value=False, command=None, *, bg=SURFACE):
        super().__init__(master, width=44, height=24, bg=bg, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.value = bool(value)
        self.command = command
        self.bg = bg
        self._pos = 1.0 if value else 0.0
        self._hover = False
        self._job = None
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._dip_setup(self._click)
        self.bind("<Destroy>", self._stop_animation, add="+")
        focusable(self, self._click, self._draw, radius=9)
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    @staticmethod
    def knob_tone(on: bool):
        """The knob's fill: dark over copper, light over the dark track."""
        return ACCENT_INK if on else TEXT

    def _click(self, _event=None):
        self.value = not self.value
        self._target = 1.0 if self.value else 0.0
        self._animate()
        if self.command:
            self.command(self.value)

    def set(self, value):
        self._stop_animation()
        self.value = bool(value)
        self._pos = 1.0 if value else 0.0
        self._draw()

    def _animate(self):
        self._stop_animation()
        self._pos = ease(self._pos, 1.0 if self.value else 0.0, 0.4)
        self._draw()
        if abs(self._pos - (1.0 if self.value else 0.0)) > 0.03:
            self._job = self.after(16, self._step)

    def _step(self):
        self._job = None
        self._animate()

    def _stop_animation(self, _event=None):
        cancel(self, self._job)
        self._job = None

    def _draw(self):
        self.delete("all")
        on = self._pos > 0.5
        track = mix(SURFACE3, ACCENT, self._pos * 0.9)
        if self._hover:
            track = mix(track, TEXT, 0.10)
        if self._down:
            track = mix(track, BG, 0.20)
        outline = mix(CONTROL, ACCENT, 0.40 if self._hover else 0.0)
        rounded(self, 1, 3, 43, 21, 9, fill=track, outline=outline)
        x = 12 + self._pos * 20
        radius = 7.0 + (0.7 if self._hover else 0.0) - (1.0 if self._down else 0.0)
        # A dark knob on copper is not the usual white one, but white on
        # copper was 2.34:1: the knob's own edge is what identifies it.
        self.create_oval(x - radius, 12 - radius, x + radius, 12 + radius,
                         fill=self.knob_tone(on), outline="")
        draw_ring(self, 44, 24, 9)


class Radar(tk.Canvas):
    """Player at the centre, the world around it, at a fixed 8-tile range."""

    def __init__(self, master, size=150, *, bg=SURFACE):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0)
        self.size = size
        self.state = {}
        self.sweep = 0.0
        # The column can give less than the requested square: the rings
        # are drawn for the real box, never for the size they asked for.
        self.bind("<Configure>", lambda _event: self._draw())

    def set_state(self, state: dict):
        self.state = state or {}
        self._draw()

    def rotate(self, step=0.05):
        self.sweep = (self.sweep + step) % (math.pi * 2)
        self._draw()

    def _draw(self):
        self.delete("all")
        try:
            w = self.winfo_width()
            h = self.winfo_height()
        except tk.TclError:
            return
        # A canvas that was never mapped is one pixel wide: it draws for
        # the square it asked for, and its first Configure draws it for
        # whatever column it lands in.
        if w <= 1 or h <= 1:
            w = h = self.size
        s = min(self.size, w, h)
        if s <= 2:
            return
        cx, cy = w / 2.0, h / 2.0
        r = s / 2.0 - 6
        # The glass: a disc and a rim turn the rings into an instrument set
        # into the card, not rings floating on it.
        self.create_oval(cx - r, cy - r, cx + r, cy + r,
                         fill=mix(SURFACE, BG, 0.35), outline="")
        self.create_oval(cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2,
                         outline=mix(LINE, TEXT, 0.10))
        for rr in (r, r * 0.66, r * 0.33):
            self.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                             outline=RADAR_RING, width=1)
        self.create_line(cx - r, cy, cx + r, cy, fill=LINE_SOFT)
        self.create_line(cx, cy - r, cx, cy + r, fill=LINE_SOFT)

        # A slow sweep, only while a session runs: a still radar on idle.
        # Its trail is six filled slices, not a fan of hairlines, which
        # overlap into a moire at the rim.
        if self.state.get("live"):
            for i in range(6):
                start = self.sweep - i * 0.05
                end = start - 0.05
                fade = 1.0 - i / 6.0
                self.create_polygon(
                    cx, cy,
                    cx + math.cos(start) * r, cy + math.sin(start) * r,
                    cx + math.cos(end) * r, cy + math.sin(end) * r,
                    fill=mix(SURFACE, ACCENT, fade * 0.14), outline="")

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
            return cx + dx, cy + dy

        for enemy in self.state.get("enemies") or []:
            x, y = place(enemy)
            self.create_oval(x - 3.4, y - 3.4, x + 3.4, y + 3.4, fill=BAD,
                             outline="")
        for mate in self.state.get("teammates") or []:
            x, y = place(mate)
            self.create_oval(x - 2.8, y - 2.8, x + 2.8, y + 2.8, fill=OK,
                             outline="")
        if self.state.get("ball"):
            x, y = place(self.state["ball"])
            self.create_oval(x - 3.0, y - 3.0, x + 3.0, y + 3.0, fill=TEXT,
                             outline="")
        if self.state.get("objective"):
            x, y = place(self.state["objective"])
            self.create_polygon(x, y - 6, x + 6, y, x, y + 6, x - 6, y,
                                outline=ACCENT, fill=ACCENT_TINT, width=1)
            self.create_line(cx, cy, x, y,
                             fill=mix(SURFACE, ACCENT, 0.35), dash=(2, 3))

        self.create_oval(cx - 4.5, cy - 4.5, cx + 4.5, cy + 4.5, fill=ACCENT,
                         outline="")
        self.create_oval(cx - 8.5, cy - 8.5, cx + 8.5, cy + 8.5,
                         outline=mix(SURFACE, ACCENT, 0.35))
