"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute.
"""
from __future__ import annotations

import ctypes
import glob
import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser

from . import APP_NAME, __version__, portraits, resources
from . import mark as markart
from . import theme as T
from .brawlers import BY_ID, ROLE_COLOR, ROSTER, TRAIT_LABEL
from .format import FIELD_KEYS, ammo, ammo_pips, banner
from .history import scan_history
from .i18n import LANGUAGES, tr
from .i18n import normalise as normalise_language
from .learning import Learning
from .modes import DEFAULT_MODE, MODES, get
from .picker import Picker, reasons_for
from .recommend import playstyle_path_for
from .resources import (
    asset_path,
    load_settings,
    logs_dir,
    playstyles_dirs,
    resolve_playstyle,
    save_settings,
    settings_path,
)
from .runner import Runner
from .sandbox import read_meta
from .sim import BUSHES, FIELD_H, FIELD_W, WALLS
from .tracking import MATCH_RADIUS, pair

REPO_URL = "https://github.com/ezurinho/vanta"
# Keys and icons only: the words live in i18n.py, one table for every
# language. A label here would be a second source of truth that drifts.
NAV = (
    ("home", "play"),
    ("dashboard", "dashboard"),
    ("queue", "queue"),
    ("brawlers", "brawler"),
    ("playstyles", "playstyle"),
    ("history", "history"),
    ("profile", "profile"),
    ("logs", "logs"),
    ("settings", "settings"),
)
# The menu is one column with one break in it: the first four pages are the
# match, the last four are what the match left behind. Four is still a menu;
# eight flat links is a directory.
NAV_SPLIT = 5
# The Home deck: one stage column and one control column, both the same
# width, with the backdrop's two lights centred on them.
HOME_HERO_W = 680
HOME_STAGE_W = 300
HOME_GAP = 28
HOME_PAD = 26
GUTTER = T.PAD_PAGE   # the page margin: theme.PAD_PAGE, the vertical edge
GUTTER_X = T.PAD_PAGE_X   # the side margin: a little more air than the top
# The situation chip is coloured by stage, so green only ever means a live
# match. Unknown and idle stay grey.
STAGE_TONE = {"match": T.OK, "result": T.ACCENT, "lobby": T.INFO}
TRAIT_KEYS = {label: key for key, label in TRAIT_LABEL.items()}


def local_role(app, role: str) -> str:
    """Role names are UI copy, not roster data."""
    return app.t("role.%s" % role) if role else role


def local_reach(app, reach: str) -> str:
    return app.t("reach.%s" % reach) if reach else reach


def local_reasons(app, reasons) -> str:
    """The picker returns English labels; show them in the app language."""
    parts = []
    for reason in reasons or ():
        key = TRAIT_KEYS.get(reason)
        parts.append(app.t("trait.%s" % key) if key else reason)
    return "  \u00b7  ".join(parts)

UI = T.FONT
MONO = T.MONO
LOG_LINES = 2000          # visible session log; the JSONL on disk is complete
LOG_TRIM = 64             # trim in batches, not once per appended line
AUTO_NEXT_MS = 1600       # pause after a decided match
RETRY_NEXT_MS = 3000      # pause after an engine failure
MAX_SESSION_FAILURES = 3  # stop auto-next instead of spinning on a broken engine
STALL_SECONDS = 15.0      # a frame gap this long is a stalled source, not slow play

# ---------------------------------------------------------------- helpers
def dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def dark_title_bar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.byref(ctypes.c_int(1))
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, on, 4)
    except Exception:
        pass


def fit(text: str, width: int, size: int = 9, weight: str = "normal") -> str:
    """Shorten to fit a pixel width, with an ellipsis. Never splits a word badly."""
    text = str(text)
    if T.measure(text, size, weight) <= width:
        return text
    while text and T.measure(text + "\u2026", size, weight) > width:
        text = text[:-1]
    return text.rstrip() + "\u2026"


def fmt_pct(value) -> str:
    return "\u2014" if value is None else "%d%%" % round(value * 100)


def fmt_ammo(value) -> str:
    return "\u2014" if value is None else ammo(value)


def fmt_time(seconds) -> str:
    if seconds is None:
        return "\u2014"
    seconds = int(max(0, seconds))
    return "%02d:%02d" % (seconds // 60, seconds % 60)


def fmt_size(size: float) -> str:
    if size >= 1024 * 1024:
        return "%.1f MB" % (size / (1024 * 1024))
    return "%.0f KB" % max(1, size / 1024)


def fmt_duration(seconds: float) -> str:
    """A length of time in the words a person reads, not a stopwatch.

    '1 h 12 min', '4 min 12 s', '42 s': History and Profile both show
    durations, and two spellings of the same half hour is one of the details
    that made the pages look assembled instead of designed.
    """
    seconds = int(max(0, seconds))
    if seconds >= 3600:
        return "%d h %02d min" % (seconds // 3600, seconds % 3600 // 60)
    if seconds >= 60:
        return "%d min %02d s" % (seconds // 60, seconds % 60)
    return "%d s" % seconds


def fmt_count(value) -> str:
    """A whole number grouped by a thin space: 1 234 567.

    None is an unknown number, not a zero: a page that has never run has no
    frames, and a dash is the difference between "none" and "measured none".
    """
    if value is None:
        return "\u2014"
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return "\u2014"
    return "{:,}".format(number).replace(",", " ")


# The enemy sprite: a 9 px halo with a 6 px core. The health bar must clear
# it, or the fill reads as part of the sprite instead of as a fraction.
HALO_R = 9.0
CORE_R = 6.0

# Bar geometry in field pixels. The canvas scale is applied, but the floors
# keep it readable on the 520 px pitch as well as on a resized window: at the
# default scale a 3 * s bar was 1.2 px tall, which is a red smudge.
BAR_W = 30.0
BAR_H = 4.5
BAR_LIFT = 13.0
BAR_MIN_W = 20.0
BAR_MIN_H = 3.5


def mark(raw):
    """(x, y, health) from a snapshot mark; anything unusable is None."""
    try:
        hp = raw[2] if len(raw) > 2 else None
        return (float(raw[0]), float(raw[1]), hp)
    except (TypeError, IndexError, KeyError, ValueError):
        return None


def normalise_snap(snap) -> dict:
    """A snapshot the canvas can draw: every enemy mark is a 3-tuple.

    Marks already in that shape are passed through, so the 60 Hz redraw does
    not rebuild the list for nothing.
    """
    out = snap or {}
    marks = out.get("enemies") or []
    if all(isinstance(m, tuple) and len(m) == 3 for m in marks):
        return out
    out = dict(out)
    out["enemies"] = [m for m in (mark(raw) for raw in marks) if m is not None]
    return out


def ease_enemies(old, new, k: float = 0.34, radius: float = MATCH_RADIUS) -> list:
    """Glide each enemy towards the detection that is actually it.

    Identity is position: NMS can reorder the list, and pairing by index
    would animate one enemy's health onto another. An enemy that leaves the
    frame is dropped and a new one appears where it is; one count change
    must not snap every survivor to its target, which is what the old
    all-or-nothing pairing did.
    """
    old = [m for m in (mark(raw) for raw in old or []) if m is not None]
    new = [m for m in (mark(raw) for raw in new or []) if m is not None]
    if not old:
        return list(new)
    matches, appeared = pair([(o[0], o[1]) for o in old],
                             [(n[0], n[1]) for n in new], radius)
    out = []
    for oi, ni in matches:
        ox, oy, old_hp = old[oi]
        nx, ny, hp = new[ni]
        # The health glides too: a bar that snaps every frame flickers, and
        # the number beside it would jump while its fill eased.
        if old_hp is not None and hp is not None:
            hp = old_hp + (hp - old_hp) * k
        out.append((ox + (nx - ox) * k, oy + (ny - oy) * k, hp))
    for ni in appeared:
        out.append(new[ni])          # it appears there, it does not fly in
    return out


def bar_boxes(cx: float, cy: float, s: float, hp: float):
    """(track, fill) rectangles in canvas pixels for one enemy health bar.

    The track is the full bar, so a wounded enemy still shows how much is
    missing; the fill is the health fraction inside it.
    """
    w = max(BAR_MIN_W, BAR_W * s)
    h = max(BAR_MIN_H, BAR_H * s)
    bottom = cy - max(HALO_R + 2.0, BAR_LIFT * s)
    top = bottom - h
    fill = w * max(0.0, min(1.0, hp))
    return ((cx - w / 2.0, top, cx + w / 2.0, bottom),
            (cx - w / 2.0, top, cx - w / 2.0 + fill, bottom))


def field_view(snap) -> dict:
    """The declared snapshot fields, and nothing the field cannot draw."""
    return {key: snap.get(key) for key in FIELD_KEYS}


def _clamp01(value) -> float:
    return max(0.0, min(1.0, float(value)))


# The shades this detail adds, derived from the palette: a bar track that
# stays visible on the arena, an empty pip that still reads as a slot, and the
# low ends of the two health ramps. The arena keeps its own stage colours.
ARENA = "#0E1217"
BODY_HALO = "#1A1309"
BAR_TRACK = T.mix(T.SURFACE3, T.TEXT, 0.26)
BAR_TRACK_EDGE = T.mix(BAR_TRACK, T.TEXT, 0.10)
PIP_EMPTY = T.mix(T.SURFACE3, T.TEXT, 0.28)
PLAYER_LOW = T.mix(T.OK, T.SURFACE, 0.38)
ENEMY_LOW = T.mix(T.BAD, T.SURFACE, 0.78)


def held_style(held: bool) -> dict:
    """The one mark for a reading the HUD served from its hold: dashed."""
    return {"dash": (2, 2)} if held else {}


def held_tone(color: str) -> str:
    """A held mark's colour: the same hue, dimmed toward the field's surface."""
    return T.mix(color, T.SURFACE3, 0.45)


def hp_tone(hp) -> str:
    """The player's green family: bright at full health, never fading at 0.

    Green is the player (and the teammate's cyan); the enemy's red family is
    `enemy_tone`, and the two must never trade places. The low end stays a
    mid green so a dying player's ring does not fade into the field.
    """
    return T.mix(PLAYER_LOW, T.OK, _clamp01(hp))


def enemy_tone(hp) -> str:
    """The enemy's red family: dark when nearly dead, the bar's red at full."""
    return T.mix(ENEMY_LOW, T.BAD, _clamp01(hp))


# The number over a bar is the only cue left when the bar is nearly empty: a
# legible red at every health, not the dark end of the fill's ramp.
ENEMY_NUMBER = T.mix(T.BAD, T.TEXT, 0.22)


class PageHeader(tk.Frame):
    """The same header block on every page: an eyebrow, a sentence, controls.

    Six pages each built this by hand with four different bottom margins, so
    the first row of every page started on a different line, and the count or
    the button beside the sentence moved with it. One class means a header
    cannot drift again: the page's title lives in the top bar, and this block
    is the eyebrow, the one sentence under it and the controls on the right.
    """

    def __init__(self, master, eyebrow, sub):
        super().__init__(master, bg=T.BG)
        self.columnconfigure(0, weight=1)
        left = tk.Frame(self, bg=T.BG)
        left.grid(row=0, column=0, sticky="w")
        T.label(left, eyebrow, size=T.EYEBROW, weight="bold",
                fg=T.DIM).pack(anchor="w")
        self.sub = T.label(left, sub, size=T.BODY, fg=T.MUTED)
        self.sub.pack(anchor="w", pady=(2, 0))
        # The controls sit on the eyebrow's own line, so a pill or a button
        # never pushes the sentence down.
        self.right = tk.Frame(self, bg=T.BG)
        self.right.grid(row=0, column=1, sticky="e")


class EmptyState(tk.Frame):
    """What a page says before it has anything to show.

    A blank rectangle reads as a page that failed to load, and a bare sentence
    in the middle of it does not say what to do next. Every page uses this
    block: an icon, a title, one sentence and, when there is one, the control
    that starts the thing the page is waiting for.
    """

    def __init__(self, master, icon_name, title, hint, *, bg=T.BG,
                 tone=T.MUTED, action="", command=None, pad=T.PAD_CARD):
        super().__init__(master, bg=bg)
        row = tk.Frame(self, bg=bg)
        row.pack(anchor="center", padx=pad, pady=pad)
        mark = tk.Canvas(row, width=34, height=34, bg=bg, highlightthickness=0,
                         bd=0)
        mark.pack(side="left", padx=(0, 12))
        T.rounded(mark, 1, 1, 33, 33, 10, fill=T.SURFACE2, outline=T.LINE_SOFT)
        T.icon(mark, icon_name, 17, 17, size=17, color=tone, width=1.6)
        words = tk.Frame(row, bg=bg)
        words.pack(side="left", fill="x")
        self.title = T.label(words, title, size=T.BODY, weight="bold",
                             fg=T.TEXT, bg=bg)
        self.title.pack(anchor="w")
        # 380, not 440: the profile's coach column leaves the hint 398 px at
        # the 1120 minimum, and a wider wrap cut the sentence at its edge.
        self.hint = T.label(words, hint, size=T.SMALL, fg=T.MUTED, bg=bg,
                            wraplength=380)
        self.hint.pack(anchor="w", pady=(2, 0))
        self.button = None
        if command is not None and action:
            self.button = T.Button(words, action, command, variant="ghost",
                                   width=136, height=28, font_size=T.SMALL, bg=bg)
            self.button.pack(anchor="w", pady=(9, 0))


class LinkRow(tk.Canvas):
    """A quiet rail link: an icon, two words, hover and the keyboard.

    It is a canvas, not a label, so it takes the same focus ring as every
    other control the app draws, and Space runs it the way a click does.
    """

    W, H = 206, 24

    def __init__(self, master, icon_name, text, command, *, bg=T.RAIL):
        super().__init__(master, width=self.W, height=self.H, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.text = text
        self.command = command
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=7, inset=1.0)
        self._draw()

    def _click(self, _event=None):
        self.command()

    def _enter(self, _event=None):
        self._hover = True
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        self._draw()

    def _draw(self):
        self.delete("all")
        w = max(self.W, self.winfo_width() or self.W)
        h = self.H
        tone = T.MUTED if self._hover else T.DIM
        T.icon(self, self.icon_name, 9, h / 2, size=13, color=tone, width=1.4)
        self.create_text(26, h / 2, text=fit(self.text, w - 30, T.SMALL),
                         anchor="w", fill=tone, font=(UI, T.SMALL))
        T.draw_ring(self, w, h, 7, 1.0)


class Pitch(tk.Canvas):
    """The field: what the bot sees, and where it is looking."""

    MARGIN = 14.0

    @classmethod
    def arena_scale(cls, width, height):
        """The pixels per field unit for a canvas of this size."""
        return min(max(0.0, width - cls.MARGIN) / FIELD_W,
                   max(0.0, height - cls.MARGIN) / FIELD_H)

    @classmethod
    def arena_size(cls, width, height):
        """The arena a canvas of this size draws, in pixels."""
        s = cls.arena_scale(width, height)
        return FIELD_W * s, FIELD_H * s

    def __init__(self, master, width=520, height=300):
        super().__init__(master, width=width, height=height, bg=T.SURFACE,
                         highlightthickness=0, bd=0)
        self.w, self.h = width, height
        self.snap = None
        self.trail = []
        self.goal_alpha = 0.0
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        self.w, self.h = event.width, event.height
        self._draw()

    def set_view(self, snap, trail, goal_alpha):
        self.snap = snap
        self.trail = trail
        self.goal_alpha = goal_alpha
        self._draw()

    def _scale(self):
        s = self.arena_scale(self.w, self.h)
        ox = (self.w - FIELD_W * s) / 2
        oy = (self.h - FIELD_H * s) / 2
        return s, ox, oy

    def _shadow(self, a, b, shade, ox, oy, w, h):
        x1 = max(ox + 2, a[0] + 2)
        y1 = max(oy + 2, a[1] + 2.5)
        x2 = min(ox + w - 2, b[0] + 2)
        y2 = min(oy + h - 2, b[1] + 2.5)
        if x2 > x1 and y2 > y1:
            self.create_rectangle(x1, y1, x2, y2, fill=shade, outline="")

    def _draw(self):
        self.delete("all")
        self._number_boxes = []
        s, ox, oy = self._scale()
        if s <= 0:
            return

        def pt(p):
            return (ox + p[0] * s, oy + p[1] * s)

        w, h = 1280 * s, 720 * s
        T.rounded(self, ox, oy, ox + w, oy + h, 10,
                  fill=ARENA, outline=T.LINE)
        self.create_rectangle(ox, oy, ox + w, oy + h, outline="")

        # The arena is a surface, not a flat fill: mowing bands run across
        # it, full width (the side inset would read as a pinstripe) and clear
        # of the rounded corners. The border is redrawn after them, because
        # a band covers the 1 px edge it crosses.
        band = T.mix(ARENA, T.LINE, 0.22)
        for top in range(0, 720, 360):
            y1 = max(oy + 12, oy + top * s)
            y2 = min(oy + h - 12, oy + (top + 180) * s)
            if y2 > y1:
                self.create_rectangle(ox, y1, ox + w, y2,
                                      fill=band, outline="")
        T.rounded(self, ox, oy, ox + w, oy + h, 10, fill="",
                  outline=T.LINE)

        # One line every three tiles, barely there.
        step = 108 * s
        x = ox + step
        while x < ox + w - 1:
            self.create_line(x, oy + 1, x, oy + h - 1, fill="#11151B")
            x += step
        y = oy + step
        while y < oy + h - 1:
            self.create_line(ox + 1, y, ox + w - 1, y, fill="#11151B")
            y += step

        # The two goals, tinted by side: theirs cold, yours warm.
        for gy, fill, edge in ((0, "#1B1215", "#3A2529"),
                               (720 - 56, "#1B1509", "#3D3218")):
            a, b = pt((640 - 100, gy)), pt((640 + 100, gy + 56))
            self.create_rectangle(a[0], a[1], b[0], b[1], outline=edge, fill=fill)

        self.create_line(*pt((0, 360)), *pt((1280, 360)), fill="#171C22")
        cx, cy = pt((640, 360))
        r = 90 * s
        self.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#171C22")
        self.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill="#171C22",
                         outline="")
        # The lit rim belongs to the whole top edge, so it is drawn after the
        # goals: a goal box must not interrupt the arena's own light.
        self.create_line(ox + 12, oy + 1.4, ox + w - 12, oy + 1.4,
                         fill=T.mix(ARENA, T.TEXT, 0.05))

        # Every block sits in its own contact shadow, clamped to the arena:
        # a 2 px drop grounds the geometry without drawing a second outline.
        shade = T.mix(ARENA, "#000000", 0.55)
        for x1, y1, x2, y2 in BUSHES:
            a, b = pt((x1, y1)), pt((x2, y2))
            self._shadow(a, b, shade, ox, oy, w, h)
            self.create_rectangle(a[0], a[1], b[0], b[1], fill="#101A14",
                                  outline="#1A261D")
        for x1, y1, x2, y2 in WALLS:
            a, b = pt((x1, y1)), pt((x2, y2))
            self._shadow(a, b, shade, ox, oy, w, h)
            self.create_rectangle(a[0], a[1], b[0], b[1], fill="#1D232B",
                                  outline="#262D37")

        snap = normalise_snap(self.snap)
        if self.snap is None:
            self._idle_overlay()
            return

        for zone in snap.get("safes", []):
            a, b = pt((zone[0] - 20, zone[1] - 10)), pt((zone[0] + 20, zone[1] + 10))
            self.create_rectangle(a[0], a[1], b[0], b[1], outline=T.MUTED, dash=(2, 2))
        if snap.get("zone"):
            zx, zy = pt((snap["zone"][0] - 100, snap["zone"][1] - 100))
            zw = 200 * s
            self.create_rectangle(zx, zy, zx + zw, zy + zw, outline="#2C3A2E",
                                  fill="#111A14")
        if snap.get("objective"):
            ox2, oy2 = pt(snap["objective"])
            self.create_polygon(ox2, oy2 - 7, ox2 + 7, oy2, ox2, oy2 + 7,
                                ox2 - 7, oy2, outline=T.ACCENT, fill="",
                                dash=(2, 2))
        for gx, gy in snap.get("gems", []):
            x, y = pt((gx, gy))
            self.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y,
                                fill="#8ED7FF", outline="")
        if snap.get("ball"):
            for i in range(1, len(self.trail)):
                a, b = pt(self.trail[i - 1]), pt(self.trail[i])
                fade = i / max(1, len(self.trail))
                self.create_line(*a, *b, fill=T.mix("#11151B", T.TEXT, fade * 0.55),
                                 width=2)
            x, y = pt(snap["ball"])
            self.create_oval(x - 7, y - 7, x + 7, y + 7,
                             outline=T.mix("#0E1217", T.TEXT, 0.25))
            self.create_oval(x - 3.5, y - 3.5, x + 3.5, y + 3.5, fill=T.TEXT,
                             outline="")
        for mx, my in snap.get("teammates") or []:
            x, y = pt((mx, my))
            self.create_oval(x - 15, y - 15, x + 15, y + 15, fill="#0E1712",
                             outline="#22402F", tags="mate")
            self.create_oval(x - 6, y - 6, x + 6, y + 6, fill=T.OK, outline="",
                             tags="mate")
        for ex, ey, hp in snap.get("enemies", []):
            x, y = pt((ex, ey))
            self.create_oval(x - HALO_R, y - HALO_R, x + HALO_R, y + HALO_R,
                             fill=T.mix("#0E1217", T.BAD, 0.16), outline="",
                             tags="enemy")
            self.create_oval(x - CORE_R, y - CORE_R, x + CORE_R, y + CORE_R,
                             fill=T.BAD, outline="", tags="enemy")
            if hp is not None:
                track, fill = bar_boxes(x, y, s, hp)
                self.create_rectangle(*track, fill=BAR_TRACK,
                                      outline=BAR_TRACK_EDGE,
                                      tags="enemy_hp_track")
                self.create_rectangle(*fill, fill=enemy_tone(hp), outline="",
                                      tags="enemy_hp")
                # The number is the detail the bar cannot give: 40% and 60% are
                # two fills that look alike at 30 px wide.
                self._enemy_percent(track, hp)
        if snap.get("player"):
            x, y = pt(snap["player"])
            mx, my = snap.get("move") or (0.0, 0.0)
            mag = math.hypot(mx, my) or 1.0
            self.create_oval(x - 17, y - 17, x + 17, y + 17, fill=BODY_HALO,
                             outline="", tags="player_body")
            ball = snap.get("ball")
            if ball:
                px, py = snap["player"]
                if (px - ball[0]) ** 2 + (py - ball[1]) ** 2 < 3600:
                    self.create_oval(x - 12, y - 12, x + 12, y + 12,
                                     outline=T.mix(T.ACCENT, "#FFFFFF", 0.45))
            # 17 px, not 22: the pips sit 20 px under the body and the tick
            # would die beneath the middle one when the player moves down.
            self.create_line(x, y, x + mx / mag * 17, y + my / mag * 17,
                             fill=T.mix(ARENA, T.ACCENT, 0.55), width=1.5,
                             tags="player_move")
            self.create_oval(x - 7, y - 7, x + 7, y + 7, fill=T.ACCENT,
                             outline="", tags="player_core")
            aim = snap.get("aim")
            if aim:
                ax, ay = pt(aim)
                self.create_line(x, y, ax, ay, fill=T.mix("#0E1217", T.ACCENT, 0.30),
                                 width=1, dash=(2, 3), tags="aim")
                self.create_oval(ax - 3, ay - 3, ax + 3, ay + 3,
                                 outline=T.mix("#0E1217", T.ACCENT, 0.55),
                                 tags="aim")
            # The readings go on top of the body: a filled body drawn after
            # them would hide the health ring inside its own halo.
            self._draw_player_detail(x, y, snap)

        if self.goal_alpha > 0.01:
            self.create_text(self.w / 2, 26, text="GOAL",
                             fill=T.mix("#0E1217", T.ACCENT, self.goal_alpha),
                             font=(MONO, 12, "bold"))

    def _enemy_percent(self, track, hp):
        """The % of a health bar: above it if it fits, else beside it.

        Placement is measured, never assumed: Tk scales the font with the
        display, so a fixed pixel guess put the number on the bar at 125%.
        Two enemies standing together get their numbers side by side rather
        than printed on top of each other.
        """
        text = "%d" % round(hp * 100)
        side_y = max((track[1] + track[3]) / 2.0, 5.0)
        item = self._enemy_number((track[0] + track[2]) / 2.0,
                                  track[1] - 2.0, text, "s")
        if self.bbox(item)[1] < 1.0:
            self.delete(item)
            item = self._enemy_number(track[2] + 3.0, side_y, text, "w")
            if self.bbox(item)[2] > self.w - 1.0:
                self.delete(item)
                item = self._enemy_number(track[0] - 3.0, side_y, text, "e")
        self._keep_inside(item)
        for _attempt in range(3):
            box = self.bbox(item)
            clash = next((b for b in self._number_boxes
                          if box[0] < b[2] and box[2] > b[0]
                          and box[1] < b[3] and box[3] > b[1]), None)
            if clash is None:
                break
            self.move(item, clash[2] + 2 - box[0], 0)
            self._keep_inside(item)
        self._number_boxes.append(self.bbox(item))
        return item

    def _enemy_number(self, x, y, text, anchor):
        return self.create_text(x, y, text=text, anchor=anchor,
                                fill=ENEMY_NUMBER, font=(MONO, 6),
                                tags="enemy_hp_number")

    def _keep_inside(self, item):
        """Move a text item fully into the canvas, never off the edge."""
        x1, y1, x2, y2 = self.bbox(item)
        dx = 0.0
        if x2 > self.w - 1.0:
            dx = self.w - 1.0 - x2
        if x1 + dx < 1.0:
            dx = 1.0 - x1
        dy = 0.0
        if y1 < 1.0:
            dy = 1.0 - y1
        if y2 + dy > self.h - 1.0:
            dy = self.h - 1.0 - y2
        if dx or dy:
            self.move(item, dx, dy)
        return item

    def _draw_player_detail(self, x: float, y: float, snap) -> None:
        """The player's own reading on the body: a health ring, super, pips.

        The situation card states the numbers; this says where they are on the
        field. A number the HUD served from its hold is drawn dashed and
        dimmed, so a held reading is never shown as the truth.
        """
        stale = snap.get("stale") or ()
        ring = CORE_R + 9.0
        hp = snap.get("hp")
        # Unknown is not zero: without a reading the field draws no gauge at
        # all, as the card shows a dash and not 0%. A held zero still shows
        # its track dashed, so a hold is not silenced by a zero-length arc.
        if hp is not None:
            held = "hp" in stale
            # The track is not a reading: it keeps its visible tone and only
            # the dash says held, or the empty half would fade away.
            self.create_oval(x - ring, y - ring, x + ring, y + ring,
                             outline=BAR_TRACK, width=2,
                             tags="player_hp_track", **held_style(held))
            if hp > 0.005:
                self.create_arc(x - ring, y - ring, x + ring, y + ring,
                                start=90, extent=-359.9 * min(1.0, hp),
                                style="arc",
                                outline=(held_tone(hp_tone(hp)) if held
                                         else hp_tone(hp)),
                                width=2, tags="player_hp",
                                **held_style(held))
        # The super is a halo over the top half, not a full ring: the pips
        # sit directly under the body, where a full ring would run through
        # them and read as three beads on one string.
        charge = snap.get("super")
        outer = ring + 4.0
        # The halo has a track like the health ring: an empty super is a
        # visible empty gauge and an unknown one draws nothing at all. The
        # track is not a reading, so held dashes it and keeps its tone.
        if charge is not None:
            held = "super" in stale
            self.create_arc(x - outer, y - outer, x + outer, y + outer,
                            start=180, extent=-180, style="arc",
                            outline=BAR_TRACK, width=1,
                            tags="player_super_track", **held_style(held))
            if charge > 0.005:
                self.create_arc(x - outer, y - outer, x + outer, y + outer,
                                start=180, extent=-180 * min(1.0, charge),
                                style="arc",
                                outline=(held_tone(T.INFO) if held else T.INFO),
                                width=1, tags="player_super",
                                **held_style(held))
        # The three readings the HUD holds are the three drawn here, so all
        # three say when they were served from a hold instead of a fresh read.
        held_ammo = "ammo" in stale
        for index, filled in enumerate(ammo_pips(snap.get("ammo"))):
            # Half-pixel centring: three 5 px pips on an 8 px pitch are 21 px
            # wide, and the body's centre is at 10.5, not 10.
            left = x - 10.5 + index * 8.0
            lit = held_tone(T.TEXT) if held_ammo else T.TEXT
            T.rounded(self, left, y + ring + 5.0, left + 5.0, y + ring + 8.0, 2,
                      fill=lit if filled else PIP_EMPTY, outline="",
                      tags="player_ammo")
        if held_ammo:
            # A held empty magazine shows the same three empty pips as a fresh
            # 0/3; the dashed rule under them is the hold, not the count.
            self.create_line(x - 10.5, y + ring + 12.0, x + 10.5,
                             y + ring + 12.0, fill=held_tone(T.TEXT), width=1,
                             dash=(2, 2), tags="player_ammo_held")

    def _idle_overlay(self):
        markart.draw(self, 46, self.w / 2 - 23, self.h / 2 - 52, color="#1C222B")
        self.create_text(self.w / 2, self.h / 2 + 8, text="No session yet",
                         fill=T.MUTED, font=(UI, 11, "bold"))
        self.create_text(self.w / 2, self.h / 2 + 30,
                         text="Press start and the sandbox plays here",
                         fill=T.DIM, font=(UI, 8))


# A Tk image whose __del__ runs after its root is gone calls into a dead
# interpreter (and can abort Python with Tcl_AsyncDelete). Delete the image
# while the root lives, then point it at this no-op so its finalizer is safe.
class _OrphanImageTk:
    def call(self, *args, **kwargs):
        return ""


_ORPHAN_IMAGE_TK = _OrphanImageTk()


# ---------------------------------------------------------------- widgets
class CommandPill(tk.Canvas):
    def __init__(self, master, command):
        super().__init__(master, width=170, height=30, bg=T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: command())
        T.focusable(self, command, self._draw, radius=9)
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _draw(self):
        self.delete("all")
        fill = T.SURFACE2 if self._hover else T.SURFACE
        T.rounded(self, 0.5, 0.5, 169.5, 29.5, 9, fill=fill, outline=T.LINE)
        T.icon(self, "search", 17, 15, size=14, color=T.MUTED, width=1.5)
        self.create_text(30, 15.5, text="Commands", anchor="w", fill=T.MUTED,
                         font=(UI, T.BODY))
        T.rounded(self, 118, 7, 163, 23, 5, fill=T.BG, outline=T.LINE)
        self.create_text(140, 15.5, text="Ctrl K", fill=T.DIM, font=(MONO, 7))
        T.draw_ring(self, 170, 30, 9)


class SessionCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        self._note_shown = True
        self._sub_shown = True
        self._live = False
        self._paused = False
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, "SESSION", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.badge = T.Pill(head, "IDLE", tone=T.MUTED)
        self.badge.pack(side="right")

        row = self.row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(6, 0))
        self.state = T.label(row, "Ready", size=T.METRIC, weight="bold", fg=T.TEXT)
        self.state.pack(side="left", anchor="s")
        clock = tk.Frame(row, bg=T.SURFACE)
        clock.pack(side="right", anchor="s")
        self.clock = tk.Label(clock, text="0:00", bg=T.SURFACE, fg=T.TEXT,
                              font=(MONO, 15, "bold"), anchor="e")
        self.clock.pack(anchor="e")
        self.clock_note = tk.Label(clock, text="match clock", bg=T.SURFACE,
                                   fg=T.DIM, font=(UI, 7), anchor="e")
        self.clock_note.pack(anchor="e")

        self.sub = T.label(b, "", size=8, fg=T.MUTED)
        self.sub.pack(fill="x", pady=(2, 0))

        # A raised pick row on the session card: one clear fill step, no
        # outline, so it reads as an inset instead of a second box.
        mini_fill = T.RAISED
        card = self.mini_card = T.Panel(b, fill=mini_fill, border=None,
                                        radius=T.RADIUS_INSET, pad=4,
                                        bg=T.SURFACE, height=52)
        card.pack(fill="x", pady=(8, 0))
        inner = card.body
        avatar = tk.Canvas(inner, width=36, height=36, bg=mini_fill,
                           highlightthickness=0, bd=0)
        avatar.pack(side="left")
        T.rounded(avatar, 1, 1, 35, 35, 9, fill=T.ACCENT_TINT, outline="")
        markart.draw(avatar, 24, 6, 6, color=T.ACCENT)
        names = tk.Frame(inner, bg=mini_fill)
        names.pack(side="left", padx=(10, 0), fill="y")
        self.brawler = tk.Label(names, text="Bull", bg=mini_fill, fg=T.TEXT,
                                font=(UI, 11, "bold"), anchor="w")
        self.brawler.pack(anchor="w")
        self.playstyle = tk.Label(names, text="universal.pyla", bg=mini_fill,
                                  fg=T.DIM, font=(UI, 8), anchor="w")
        self.playstyle.pack(anchor="w")
        self._playstyle_shown = True
        inner.bind("<Configure>", self._fit_playstyle)
        goals = tk.Frame(inner, bg=mini_fill)
        goals.pack(side="right")
        self.goals = tk.Label(goals, text="0", bg=mini_fill, fg=T.TEXT,
                              font=(UI, 14, "bold"))
        self.goals.pack(side="left")
        tk.Label(goals, text="GOALS", bg=mini_fill, fg=T.DIM,
                 font=(UI, 7, "bold")).pack(side="left", padx=(5, 0))

        self.progress = tk.Canvas(b, height=4, bg=T.SURFACE, highlightthickness=0,
                                  bd=0)
        self.progress.pack(fill="x", pady=(4, 0))
        self.progress.bind("<Configure>", lambda e: self._draw_progress())
        self._progress = 0.0

        self.note = tk.Label(b, text="Sandbox \u00b7 no device attached, nothing reaches the game",
                             bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
        self.note.pack(side="bottom", fill="x", pady=(5, 0))
        self.buttons = tk.Frame(b, bg=T.SURFACE)
        self.buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.start_btn = T.Button(self.buttons, "Start", app.start, width=116,
                                  height=30, icon_name="play", bg=T.SURFACE)
        self.start_btn.pack(side="left")
        self.pause_btn = T.Button(self.buttons, "Pause", app.toggle_pause,
                                  variant="ghost", width=86, height=30,
                                  icon_name="pause", bg=T.SURFACE)
        self.pause_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = T.Button(self.buttons, "Stop", app.stop, variant="ghost",
                                 width=100, height=30, icon_name="stop",
                                 bg=T.SURFACE)
        self.stop_btn.pack(side="left", padx=(8, 0))
        tk.Label(self.buttons, text="space", bg=T.SURFACE, fg=T.DIM,
                 font=(MONO, 7)).pack(side="right")
        tk.Label(self.buttons, text="start / stop", bg=T.SURFACE, fg=T.DIM,
                 font=(UI, 7)).pack(side="right", padx=(0, 4))
        self.bind("<Configure>", self._fit_note)

    def _fit_playstyle(self, event):
        """The file name goes before it is cut through the middle."""
        room = event.height - self.brawler.winfo_reqheight()
        want = room >= self.playstyle.winfo_reqheight() * 0.75
        if want == self._playstyle_shown:
            return
        self._playstyle_shown = want
        if want:
            self.playstyle.pack(anchor="w")
        else:
            self.playstyle.pack_forget()

    def _fit_note(self, event):
        """The note goes first, then the mode line: the buttons keep their edge."""
        body = event.height - 2 * self.pad
        need = (self.head.winfo_reqheight() + 6 + self.row.winfo_reqheight()
                + 2 + self.sub.winfo_reqheight() + 8
                + self.mini_card.winfo_reqheight() + 4
                + self.progress.winfo_reqheight() + 6
                + self.buttons.winfo_reqheight())
        want = body >= need + self.note.winfo_reqheight() + 5
        if want != self._note_shown:
            self._note_shown = want
            if want:
                self.note.pack(side="bottom", fill="x", pady=(5, 0),
                               before=self.buttons)
            else:
                self.note.pack_forget()
        want_sub = body >= need
        if want_sub != self._sub_shown:
            self._sub_shown = want_sub
            if want_sub:
                self.sub.pack(fill="x", pady=(2, 0), before=self.mini_card)
            else:
                self.sub.pack_forget()

    def set_mode(self, mode):
        self.sub.configure(text=fit("%s \u00b7 %s" % (mode.name, mode.win), 540, 8))

    def set_brawler(self, name):
        self.brawler.configure(text=name)

    def set_playstyle(self, label):
        self.playstyle.configure(text=fit(label, 240, 8))

    def set_clock(self, text, fraction):
        self.clock.configure(text=text)
        self._progress = max(0.0, min(1.0, fraction))
        self._draw_progress()

    def set_goals(self, goals):
        self.goals.configure(text=str(goals))

    def _draw_progress(self):
        cv = self.progress
        cv.delete("all")
        w = cv.winfo_width()
        if w <= 2:
            return
        T.rounded(cv, 0, 1, w, 5, 2, fill=T.SURFACE3, outline="")
        if self._progress > 0.01:
            T.rounded(cv, 0, 1, max(3, w * self._progress), 5, 2,
                      fill=T.ACCENT, outline="")

    def set_live(self, live: bool):
        self._live = bool(live)
        if not live:
            self._paused = False
        self.state.configure(text="Running" if live else "Ready")
        self.state.configure(fg=T.TEXT)
        self.badge.set("LIVE" if live else "IDLE",
                       tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        self.start_btn.set_enabled(not live)
        self.stop_btn.set_enabled(live)
        self.pause_btn.set_enabled(live)
        if live:
            self.stop_btn.set_label("Stop", "stop")
        if not live:
            self.pause_btn.set_label("Pause", "pause")
        elif self._paused:
            # A tick must not relabel a held clock as running.
            self.set_paused(True)

    def set_result(self, result: str, ended: bool = False, pending: bool = False,
                   failed: bool = False):
        """A finished sandbox match leaves its result on the card.

        `open` with `ended` is a clock timeout with no decidable winner: the
        match is over, but it is not a loss. Without `ended` it is an early
        Stop and the card simply goes back to Ready. A failed engine owns the
        card just as it owns the top status: Retrying while a retry is queued,
        Failed when it is not.
        """
        if result not in ("win", "loss", "open"):
            result = "open"
        # One row per terminal state: (text, text colour, badge, badge tone,
        # badge fill, badge border). The buttons and the pending-next tail are
        # the same for all of them, so they are written once below.
        if failed:
            row = ("Retrying" if pending else "Failed",
                   T.ACCENT if pending else T.BAD,
                   "RETRY" if pending else "FAIL",
                   T.ACCENT if pending else T.BAD,
                   T.ACCENT_TINT if pending else T.mix(T.SURFACE, T.BAD, 0.10),
                   (T.mix(T.LINE, T.ACCENT, 0.4) if pending
                    else T.mix(T.LINE, T.BAD, 0.35)))
        elif result == "open" and not ended:
            # An early Stop returns to Ready; an engine failure with auto-next
            # on is a Retry, and the same Stop button cancels the wait.
            row = ("Retrying" if pending else "Ready",
                   T.ACCENT if pending else T.TEXT,
                   "RETRY" if pending else "IDLE",
                   T.ACCENT if pending else T.MUTED,
                   T.ACCENT_TINT if pending else T.SURFACE2,
                   T.mix(T.LINE, T.ACCENT, 0.4) if pending else T.LINE)
        elif result == "open":
            row = ("Open", T.MUTED, "OPEN", T.MUTED, T.SURFACE2, T.LINE)
        else:
            color = T.OK if result == "win" else T.BAD
            row = ("Won" if result == "win" else "Lost", color,
                   "WIN" if result == "win" else "LOSS", color,
                   T.mix(T.SURFACE, color, 0.10),
                   T.mix(T.LINE, color, 0.35))
        text, fg, badge, tone, fill, border = row
        self.state.configure(text=text, fg=fg)
        self.badge.set(badge, tone=tone, fill=fill, border=border)
        self.start_btn.set_enabled(True)
        self.stop_btn.set_enabled(False)
        self.pause_btn.set_enabled(False)
        self.pause_btn.set_label("Pause", "pause")
        self.set_pending_next(pending)

    def set_pending_next(self, pending: bool):
        """During the auto-next wait, Stop means cancel the next match."""
        if pending:
            self.stop_btn.set_enabled(True)
            self.stop_btn.set_label("Cancel", "stop")
        elif not self._live:
            self.stop_btn.set_enabled(False)
            self.stop_btn.set_label("Stop", "stop")

    def set_paused(self, paused: bool):
        """Pause is a state, not a second stop: the world holds its clock."""
        if not self._live:
            return
        self._paused = bool(paused)
        if paused:
            self.state.configure(text="Paused")
            self.badge.set("PAUSED", tone=T.ACCENT,
                           fill=T.ACCENT_TINT,
                           border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.pause_btn.set_label("Resume", "play")
        else:
            self.state.configure(text="Running")
            self.badge.set("LIVE", tone=T.OK,
                           fill=T.mix(T.SURFACE, T.OK, 0.10),
                           border=T.mix(T.LINE, T.OK, 0.35))
            self.pause_btn.set_label("Pause", "pause")


class SituationCard(T.Panel):
    def __init__(self, master, app):
        # Same inset as SessionCard beside it, so both eyebrows start on one line.
        super().__init__(master, pad=16)
        self.app = app
        self._footer_shown = True
        self._meters_shown = ()
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, "SITUATION", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.badge = T.Pill(head, "IDLE", tone=T.MUTED, size=7)
        self.badge.pack(side="right")

        mid = self.mid = tk.Frame(b, bg=T.SURFACE)
        mid.pack(fill="x", pady=(4, 2))
        left = tk.Frame(mid, bg=T.SURFACE)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(left, text="OBJECTIVE", bg=T.SURFACE, fg=T.MUTED,
                 font=(UI, 8), anchor="w").pack(anchor="w", pady=(6, 0))
        self.big = tk.Label(left, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                            font=(UI, T.METRIC, "bold"), anchor="w")
        self.big.pack(anchor="w")
        self.big_note = tk.Label(left, text="waiting for a frame", bg=T.SURFACE,
                                 fg=T.DIM, font=(UI, 7), anchor="w")
        self.big_note.pack(anchor="w")
        self.radar = T.Radar(mid, size=76, bg=T.SURFACE)
        self.radar.pack(side="right", padx=(6, 0))

        self.meters = {}
        for key, label_text, color in (("objective", "Objective", T.ACCENT),
                                       ("threat", "Threat", T.BAD),
                                       ("health", "Health", T.OK),
                                       ("super", "Super", T.INFO)):
            meter = T.Meter(b, label_text, bg=T.SURFACE, color=color, height=4)
            meter.pack(fill="x", pady=(1, 0))
            self.meters[key] = meter
        self._meters_shown = tuple(self.meters)

        self.footer = tk.Label(b, text="Health \u2014  \u00b7  Ammo \u2014  \u00b7  Pressure 0.0",
                               bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
        self.footer.pack(side="bottom", fill="x", pady=(4, 0))
        self.bind("<Configure>", self._fit_footer)

    # What a short card gives up, in order. Health is the reading a player
    # acts on, so it outlives Threat and Super; Objective is the plan.
    METER_DROP = ("super", "threat")

    def _fit_footer(self, event):
        # The meters keep their full height: meters go before a scale loses
        # its name. Two pixels of slack let the bottom meter stay on a 100%
        # display, where the loss is invisible; anything more is a cut.
        body = event.height - 2 * self.pad
        meters = self.meters
        head = self.head.winfo_reqheight() + 6 + self.mid.winfo_reqheight()
        hidden = set()
        while len(hidden) < len(self.METER_DROP):
            total = head + sum(m.winfo_reqheight() + 1
                               for key, m in meters.items() if key not in hidden)
            if body >= total - 2:
                break
            hidden.add(self.METER_DROP[len(hidden)])
        shown = tuple(key for key in meters if key not in hidden)
        if shown != self._meters_shown:
            self._meters_shown = shown
            for meter in meters.values():
                meter.pack_forget()
            for key in shown:
                meters[key].pack(fill="x", pady=(1, 0))
        # The footer only returns when every meter and the footer fit.
        need = (head + sum(m.winfo_reqheight() + 1 for m in meters.values())
                + self.footer.winfo_reqheight() + 4)
        want = len(shown) == len(meters) and body >= need - 2
        if want == self._footer_shown:
            return
        self._footer_shown = want
        if want:
            self.footer.pack(side="bottom", fill="x", pady=(4, 0))
        else:
            self.footer.pack_forget()

    def set_idle(self):
        self.badge.set("IDLE", tone=T.MUTED, fill=T.SURFACE2, border=T.LINE)
        self.big.configure(text="\u2014")
        self.big_note.configure(text="waiting for a frame")
        for meter in self.meters.values():
            meter.set(0.0, "\u2014")
            # A session that ended while a reading was held must not leave the
            # card looking held into the next idle.
            meter.val.configure(fg=T.TEXT)
        self.radar.set_state({})
        self.footer.configure(text="Health \u2014  \u00b7  Ammo \u2014  \u00b7  Pressure 0.0")

    def update_from(self, msg):
        # The chip says which stage the bot is in, so its colour must mean that
        # and not "a session is running": green is a live match, copper is a
        # decided one, blue is the lobby, and nothing else is grey.
        stage = msg.get("stage")
        tone = STAGE_TONE.get(stage, T.MUTED)
        self.badge.set("Thinking" if stage == "match" else
                       (stage or "idle").title(), tone=tone,
                       fill=T.mix(T.SURFACE, tone, 0.10),
                       border=T.mix(T.LINE, tone, 0.35))
        urgency = msg.get("urgency")
        if urgency is not None:
            self.big.configure(text="%d%%" % round(urgency * 100))
        distance = msg.get("distance")
        self.big_note.configure(
            text="\u2014" if distance is None else "%.1f tiles to the objective" % distance)
        self.meters["objective"].set(urgency or 0.0,
                                     fmt_pct(urgency))
        threat = msg.get("threat") or 0.0
        self.meters["threat"].set(threat, fmt_pct(threat))
        self._update_readings(msg)
        self.radar.set_state({
            "live": True,
            "player": msg.get("player"),
            "enemies": [e[:2] for e in msg.get("enemies") or []],
            "teammates": msg.get("teammates") or [],
            "ball": msg.get("ball"),
            "objective": msg.get("objective"),
            "range": msg.get("range") or 300.0,
        })

    def _update_readings(self, msg):
        """The card's half of the reading: same numbers, same held state.

        The card dims the readings the field dashes: held is a state of the
        reading, not of one surface. An unreadable bar is unknown, not empty:
        the dash the field shows by drawing no ring, never a 0% as death.
        """
        held = msg.get("stale") or ()
        hp = msg.get("hp")
        self.meters["health"].set(hp or 0.0, fmt_pct(hp))
        self.meters["health"].val.configure(
            fg=T.MUTED if "hp" in held else T.TEXT)
        sup = msg.get("super")
        self.meters["super"].set(sup or 0.0, fmt_pct(sup))
        self.meters["super"].val.configure(
            fg=T.MUTED if "super" in held else T.TEXT)
        suffix = "  \u00b7  held: %s" % ", ".join(held) if held else ""
        self.footer.configure(text="Health %s  \u00b7  Ammo %s  \u00b7  Pressure %.1f%s"
                                   % (fmt_pct(hp), fmt_ammo(msg.get("ammo")),
                                      msg.get("pressure") or 0.0, suffix))


class LiveCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 10))
        T.label(self.head, "LIVE FIELD", size=7, weight="bold",
                fg=T.DIM).pack(side="left")
        self.hint = tk.Label(self.head, text="simulator", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7))
        self.hint.pack(side="right")
        self.badge = T.Pill(self.head, "IDLE", tone=T.MUTED, size=7)
        self.badge.pack(side="right", padx=(0, 8))
        # The field is 16:9 and the card is not: the key can sit under the
        # field (full width, one row less height) or beside it (full height,
        # one column less width). Which one leaves a bigger arena depends on
        # the card, so the card measures both and picks the winner.
        self.pitch = Pitch(b)
        self.legend = tk.Label(b, text=app.t("live.legend"), bg=T.SURFACE,
                               fg=T.DIM, font=(UI, 7), justify="left",
                               anchor="nw")
        self._legend_beside = None
        self._legend_font = tkfont.Font(font=self.legend.cget("font"))
        self._place_legend(False)
        b.bind("<Configure>", self._fit)

    def _key_metrics(self, width):
        """The key wrapped at this width: (widest line, height) in pixels."""
        lines, line = [], ""
        for word in self.legend.cget("text").split():
            trial = (line + " " + word).strip()
            if line and self._legend_font.measure(trial) > width - 4:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        return (max(self._legend_font.measure(part) for part in lines),
                len(lines) * self._legend_font.metrics("linespace") + 6)

    def _fit(self, event):
        """Give the key the side that leaves the bigger field."""
        if event.width <= 2 or event.height <= 2:
            return
        key_w = self._key_metrics(140)[0] + 10
        legend_h = self._key_metrics(event.width)[1]
        head = self.head.winfo_reqheight() + 10
        # The body loses a few pixels before pack hands the rest over.
        inside = 6
        bottom = Pitch.arena_size(event.width,
                                  event.height - head - legend_h - inside)
        beside = Pitch.arena_size(event.width - key_w,
                                  event.height - head - inside)
        self._place_legend(beside[0] * beside[1] > bottom[0] * bottom[1])

    def _place_legend(self, beside):
        if beside == self._legend_beside:
            if not beside:
                self.legend.configure(wraplength=max(120, self.body.winfo_width() - 4))
            return
        self._legend_beside = beside
        self.pitch.pack_forget()
        self.legend.pack_forget()
        if beside:
            self.legend.configure(wraplength=140)
            self.legend.pack(side="right", fill="y", padx=(10, 0))
            self.pitch.pack(side="left", fill="both", expand=True)
        else:
            self.legend.configure(wraplength=max(120, self.body.winfo_width() - 4))
            self.legend.pack(side="bottom", fill="x", pady=(6, 0))
            self.pitch.pack(fill="both", expand=True)

    def set_live(self, live: bool):
        # Same fill and border rule as the session chip, so the three chips on
        # the dashboard read as one family.
        self.badge.set("LIVE" if live else "IDLE", tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        # The frame rate lives on the stat card above, once and at one size.
        # This line says where the field comes from, which that card cannot.
        self.hint.configure(text=self.app.t("live.field" if live
                                           else "live.sandbox"))


class ModeMini(tk.Canvas):
    H = 36

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=7)
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _event=None):
        if self.mode is not None:
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active: bool):
        self.mode = mode
        self.active = active
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.mode is None:
            return
        if self.active:
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.30))
        elif self._hover:
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8, fill=T.SURFACE2,
                      outline=T.LINE)
        tile = T.ACCENT_TINT if self.active else T.SURFACE2
        T.rounded(self, 7, 8, 33, self.H - 8, 7, fill=tile, outline="")
        T.icon(self, T.OBJECTIVE_ICONS.get(self.mode.objective, "target"),
               20, self.H / 2, size=14, color=T.ACCENT if self.active else T.MUTED)
        name = fit(self.mode.name, w - 120, 9, "bold" if self.active else "normal")
        self.create_text(40, 13, text=name, anchor="w",
                         fill=T.TEXT if self.active else T.MUTED,
                         font=(UI, 9, "bold" if self.active else "normal"))
        self.create_text(40, 27, text="%s \u00b7 %s" % (self.mode.team.upper(),
                                                       self.mode.objective.upper()),
                         anchor="w", fill=T.DIM, font=(UI, 7))
        weight = float(self.mode.weights.get("objective", 1.0))
        bar_w = 42
        T.rounded(self, w - bar_w - 10, self.H - 16, w - 10, self.H - 12, 2,
                  fill=T.SURFACE3, outline="")
        T.rounded(self, w - bar_w - 10, self.H - 16,
                  w - 10 - bar_w * (1.0 - weight), self.H - 12, 2,
                  fill=T.ACCENT if self.active else T.MUTED, outline="")
        self.create_text(w - 10, 12, text="%.1f" % weight, anchor="e",
                         fill=T.MUTED, font=(MONO, 7))
        T.draw_ring(self, w, self.H, 7)


class WeightsStrip(tk.Canvas):
    """The mode's four drives as tiny bars: data the brain really reads."""

    def __init__(self, master):
        super().__init__(master, height=48, bg=T.SURFACE, highlightthickness=0, bd=0)
        self.weights = {}
        self.bind("<Configure>", lambda e: self._draw())

    def set_weights(self, weights):
        self.weights = dict(weights or {})
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or not self.weights:
            return
        items = (("objective", "OBJECTIVE", T.ACCENT), ("fight", "FIGHT", T.BAD),
                 ("defend", "DEFEND", T.OK), ("survive", "SURVIVE", T.INFO))
        cell_w = w / 2.0
        cell_h = 24.0
        for index, (key, text, color) in enumerate(items):
            x = (index % 2) * cell_w
            y = (index // 2) * cell_h
            value = max(0.0, min(1.0, float(self.weights.get(key, 0.0))))
            self.create_text(x, y, text=text, anchor="nw", fill=T.DIM,
                             font=(UI, 7, "bold"))
            self.create_text(x + cell_w - 14, y, text="%.2f" % value, anchor="ne",
                             fill=T.MUTED, font=(MONO, 7))
            bar = cell_w - 14
            T.rounded(self, x, y + 15, x + bar, y + 19, 2, fill=T.SURFACE3,
                      outline="")
            if value > 0.01:
                T.rounded(self, x, y + 15, x + max(2, bar * value), y + 19, 2,
                          fill=color, outline="")


class QueueCard(T.Panel):
    ROWS = 5

    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 8))
        T.label(self.head, "QUEUE", size=7, weight="bold",
                fg=T.DIM).pack(side="left")
        T.Button(self.head, "Edit", lambda: app.show_page("queue"),
                 variant="quiet", width=54, height=24, font_size=8,
                 bg=T.SURFACE).pack(side="right")

        self.minis = []
        for _ in range(self.ROWS):
            mini = ModeMini(b, app)
            mini.pack(fill="x")
            self.minis.append(mini)

        self.more = tk.Label(b, text="", bg=T.SURFACE, fg=T.ACCENT,
                             font=(UI, 7, "bold"), anchor="w", cursor="hand2")
        self.more.pack(side="bottom", fill="x", pady=(6, 0))
        self.more.bind("<Button-1>", lambda e: app.show_page("queue"))
        self._more_shown = True
        self._slots = self.ROWS

        self.detail = tk.Frame(b, bg=T.SURFACE)
        self.detail_name = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.TEXT,
                                    font=(UI, 9, "bold"), anchor="w")
        self.detail_name.pack(fill="x")
        self.detail_win = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.DIM,
                                   font=(UI, 7), anchor="w", justify="left",
                                   wraplength=290)
        self.detail_win.pack(fill="x", pady=(2, 0))
        self.weights = WeightsStrip(self.detail)
        self.weights.pack(fill="x", pady=(8, 0))
        self._detail_shown = False
        self.bind("<Configure>", self._fit_detail)

    def _fit_detail(self, event):
        """The note and the last modes only appear when they truly fit."""
        # event.height is the card's; the pack cavity is inside the padding.
        body_h = event.height - 2 * self.pad
        slots = (body_h - self.head.winfo_reqheight() - 8) // ModeMini.H
        slots = max(1, min(self.ROWS, int(slots)))
        if slots != self._slots:
            self._slots = slots
            for mini in self.minis:
                mini.pack_forget()
            for mini in self.minis[:slots]:
                mini.pack(fill="x")
        room = body_h - self.head.winfo_reqheight() - 8 - slots * ModeMini.H
        want_more = room >= self.more.winfo_reqheight() + 6
        if want_more != self._more_shown:
            self._more_shown = want_more
            if want_more:
                self.more.pack(side="bottom", fill="x", pady=(6, 0))
            else:
                self.more.pack_forget()
        # The note needs its real, font-scaled height: the four bars cannot
        # be cut in half by a threshold that assumes 100%.
        more_room = self.more.winfo_reqheight() + 6 if want_more else 0
        want = (room - more_room >= self.detail.winfo_reqheight() + 8
                and self.detail.winfo_reqheight() > 1)
        if want and not self._detail_shown:
            self.detail.pack(side="bottom", fill="x", pady=(8, 0))
            self._detail_shown = True
        elif not want and self._detail_shown:
            self.detail.pack_forget()
            self._detail_shown = False

    def refresh(self):
        active = get(self.app.mode_id)
        order = [active] + [m for m in MODES.values() if m.id != active.id]
        for mini, mode in zip(self.minis, order[:self.ROWS], strict=False):
            mini.set_mode(mode, mode.id == active.id)
        self.detail_name.configure(text=active.name)
        self.detail_win.configure(text=active.win)
        self.weights.set_weights(active.weights)
        rest = len(MODES) - self.ROWS
        self.more.configure(text="+%d more modes  \u2192" % max(0, rest))


class ModeRow(tk.Canvas):
    H = 52

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=9)

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _event=None):
        if self.mode is not None and not self.active:
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active):
        self.mode = mode
        self.active = active
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.mode is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        if self.active:
            T.rounded(self, 1, 1, w - 1, h - 1, 10, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.35))
            T.rounded(self, 0, 14, 2.5, h - 14, 1.2, fill=T.ACCENT, outline="")
        elif self._hover:
            T.rounded(self, 1, 1, w - 1, h - 1, 10, fill=T.SURFACE, outline=T.LINE)
        T.rounded(self, 12, 12, 40, h - 12, 8,
                  fill=T.ACCENT_TINT if self.active else T.SURFACE2, outline="")
        T.icon(self, T.OBJECTIVE_ICONS.get(self.mode.objective, "target"),
               26, h / 2, size=16, color=T.ACCENT if self.active else T.MUTED)
        self.create_text(50, 18, text=self.mode.name, anchor="w",
                         fill=T.TEXT, font=(UI, 10, "bold"))
        self.create_text(50, 35, text=fit(self.mode.win, w - 190, 7), anchor="w",
                         fill=T.MUTED, font=(UI, 7))
        self.create_text(w - 14, 15, text=self.mode.team, anchor="e",
                         fill=T.MUTED, font=(MONO, 8))
        weight = float(self.mode.weights.get("objective", 1.0))
        bar_w = 54
        T.rounded(self, w - bar_w - 14, 27, w - 14, 31, 2, fill=T.SURFACE3,
                  outline="")
        T.rounded(self, w - bar_w - 14, 27, w - 14 - bar_w * (1.0 - weight), 31,
                  2, fill=T.ACCENT if self.active else T.MUTED, outline="")
        self.create_text(w - 14, 40, text="objective %.1f" % weight, anchor="e",
                         fill=T.DIM, font=(MONO, 7))
        T.draw_ring(self, w, h, 9)


class PlaystyleRow(tk.Canvas):
    H = 78

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self.active = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=11)

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _event=None):
        if self.entry is not None and not self.active:
            self.app.set_playstyle(self.entry["path"])

    def set_entry(self, entry, active):
        self.entry = entry
        self.active = active
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.entry is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        T.rounded(self, 1, 1, w - 1, h - 1, 12,
                  fill=T.SURFACE if (self.active or self._hover) else T.BG,
                  outline=T.mix(T.LINE, T.ACCENT, 0.35) if self.active
                  else (T.LINE if self._hover else T.LINE_SOFT))
        T.rounded(self, 14, 16, 56, h - 16, 10,
                  fill=T.ACCENT_TINT if self.active else T.SURFACE2, outline="")
        T.icon(self, "playstyle", 35, h / 2, size=22,
               color=T.ACCENT if self.active else T.MUTED)
        entry = self.entry
        self.create_text(70, 20, text=entry["name"], anchor="w", fill=T.TEXT,
                         font=(UI, 11, "bold"))
        self.create_text(70, 40, text=fit(entry["description"] or "No description.",
                                          w - 210, 8), anchor="w", fill=T.MUTED,
                         font=(UI, 8))
        meta = "%s%s  \u00b7  %s" % (entry["author"], "  \u00b7  " + entry["date"]
                                      if entry["date"] else "", fmt_size(entry["size"]))
        self.create_text(70, 58, text=meta, anchor="w", fill=T.DIM,
                         font=(MONO, 7))
        if self.active:
            T.rounded(self, w - 86, 18, w - 14, 36, 9, fill=T.mix(T.SURFACE, T.OK, 0.12),
                      outline=T.mix(T.LINE, T.OK, 0.35))
            self.create_text(w - 50, 27, text="ACTIVE", fill=T.OK,
                             font=(UI, 7, "bold"))
        else:
            self.create_text(w - 16, h / 2, text="use", anchor="e", fill=T.DIM,
                             font=(UI, 8))
        T.draw_ring(self, w, h, 11)


class HistoryRow(tk.Canvas):
    """One recorded session. It opens the file it stands for.

    A row is a record, so it is not a control with nothing to do: it is the
    only way to reach the JSONL that session wrote, and Space opens it the
    way a double click would.
    """

    H = 54

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._open)
        T.focusable(self, self._open, self._draw, radius=10)

    def _open(self, _event=None):
        if self.entry is not None:
            self.app.open_session(self.entry.get("path"))

    def _enter(self, _event=None):
        self._hover = True
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        self._draw()

    def set_entry(self, entry):
        self.entry = entry
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.entry is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        T.rounded(self, 1, 1, w - 1, h - 1, 10,
                  fill=T.mix(T.SURFACE, T.SURFACE2, 0.5 if self._hover else 0.0),
                  outline=T.mix(T.LINE_SOFT, T.LINE, 0.6 if self._hover else 0.0))
        self.create_text(14, 18, text=self.entry["day"], anchor="w", fill=T.DIM,
                         font=(UI, T.EYEBROW, "bold"))
        self.create_text(14, 35, text=self.entry["time"], anchor="w", fill=T.MUTED,
                         font=(MONO, T.SMALL))
        self.create_text(84, 19, text=self.entry["mode"], anchor="w", fill=T.TEXT,
                         font=(UI, 10, "bold"))
        self.create_text(84, 36, text="%s frames  \u00b7  %s" %
                         (fmt_count(self.entry["frames"]), fmt_size(self.entry["size"])),
                         anchor="w", fill=T.DIM, font=(MONO, 7))
        self.create_text(w - 90, 19, text=fmt_duration(self.entry["seconds"]),
                         anchor="e", fill=T.TEXT, font=(MONO, 9))
        T.draw_ring(self, w, h, 9)
        self.create_text(w - 16, 19, text="REC", anchor="e", fill=T.DIM,
                         font=(UI, 7, "bold"))
        T.rounded(self, w - 90, 32, w - 16, 36, 2, fill=T.SURFACE3, outline="")
        share = min(1.0, self.entry["seconds"] / 210.0)
        if share > 0.01:
            T.rounded(self, w - 90, 32, w - 90 + 74 * share, 36, 2, fill=T.ACCENT,
                      outline="")


class SettingRow(tk.Frame):
    def __init__(self, master, label_text, value=""):
        super().__init__(master, bg=T.SURFACE)
        self.pack(fill="x", pady=6)
        self.left = tk.Frame(self, bg=T.SURFACE)
        self.left.pack(side="left", fill="x", expand=True)
        T.label(self.left, label_text, size=9, fg=T.TEXT).pack(anchor="w")
        self.value = T.label(self.left, value, size=7, fg=T.DIM)
        self.value.pack(anchor="w")
        self.control = None

    def attach(self, control):
        """Pack the control before the labels, or the expanding half eats it."""
        control.pack(side="right", before=self.left)
        self.control = control
        return control

    def set(self, value):
        self.value.configure(text=value)


class CommandPalette(tk.Frame):
    """A real Ctrl+K: every page, the session, and every mode by name."""

    def __init__(self, app):
        # Square on purpose: Tk cannot make a widget's corners transparent,
        # and a rounded sheet left dark notches over the Home backdrop.
        super().__init__(app, bg=T.SURFACE, highlightthickness=1,
                         highlightbackground=T.EDGE)
        self.app = app
        self.commands = []
        self.visible_rows = []
        self.selected = 0

        # The sheet catches the cards' light along its top edge.
        tk.Frame(self, bg=T.mix(T.EDGE, T.TEXT, 0.10), height=1).pack(fill="x")
        head = tk.Frame(self, bg=T.SURFACE, height=52)
        head.pack(fill="x")
        head.pack_propagate(False)
        search = tk.Canvas(head, width=18, height=18, bg=T.SURFACE,
                           highlightthickness=0)
        search.pack(side="left", padx=(18, 0))
        T.icon(search, "search", 9, 9, size=15, color=T.MUTED)
        self.entry = tk.Entry(head, bg=T.SURFACE, fg=T.TEXT,
                              insertbackground=T.ACCENT,
                              selectbackground=T.SURFACE3,
                              selectforeground=T.TEXT,
                              relief="flat", bd=0, highlightthickness=0,
                              font=(UI, 11))
        self.entry.pack(side="left", fill="both", expand=True, padx=(10, 14), pady=12)
        self.entry.bind("<KeyRelease>", self._refresh)
        self._bind_keys(self.entry)
        T.divider(self).pack(fill="x")

        self.list = tk.Frame(self, bg=T.SURFACE)
        self.list.pack(fill="both", expand=True, pady=6)
        self._bind_keys(self)
        self._bind_keys(self.list)
        self.hint = tk.Label(self, text="Type to filter  \u00b7  \u2191\u2193 to move  \u00b7  "
                                        "Enter to run  \u00b7  Esc to close",
                             bg=T.SURFACE, fg=T.DIM, font=(UI, T.EYEBROW),
                             anchor="w")
        self.hint.pack(fill="x", padx=16, pady=(0, 10))

    def build_commands(self):
        app = self.app
        self._query = None
        commands = [
            ("Start session", "SESSION", app.start),
            ("Stop session", "SESSION", app.stop),
            ("Open Dashboard", "PAGE", lambda: app.show_page("dashboard")),
            ("Open Queue", "PAGE", lambda: app.show_page("queue")),
            ("Open Brawlers", "PAGE", lambda: app.show_page("brawlers")),
            ("Auto pick on", "BRAWLER", lambda: app.set_autopick(True)),
            ("Auto pick off", "BRAWLER", lambda: app.set_autopick(False)),
            ("Open Playstyles", "PAGE", lambda: app.show_page("playstyles")),
            ("Open History", "PAGE", lambda: app.show_page("history")),
            ("Open Profile", "PAGE", lambda: app.show_page("profile")),
            ("Open Logs", "PAGE", lambda: app.show_page("logs")),
            ("Open Settings", "PAGE", lambda: app.show_page("settings")),
            ("Open the logs folder", "ACTION", app.open_logs),
            ("Open the data folder", "ACTION", app.open_data),
            ("Reload playstyles", "ACTION", app.reload_playstyles),
            ("Open the GitHub page", "ACTION", app.open_repo),
        ]
        for mode in MODES.values():
            commands.append(("Play %s" % mode.name, "MODE",
                             lambda m=mode.id: app.set_mode(m)))
        self.commands = commands
        return commands

    def _escape(self, _event=None):
        self.app.close_palette()
        return "break"

    def _bind_keys(self, widget):
        """The palette's keys, on every part of it a click can land on.

        A binding on the entry alone dies the moment focus leaves it: a click
        on a row, or the window taking focus back, left the arrows and Esc
        doing nothing until the entry was clicked again.
        """
        widget.bind("<Return>", self._run_selected)
        widget.bind("<Up>", lambda e: self._move(-1))
        widget.bind("<Down>", lambda e: self._move(1))
        widget.bind("<Tab>", lambda e: self._move(1))
        widget.bind("<Shift-Tab>", lambda e: self._move(-1))
        widget.bind("<Escape>", self._escape)
        return widget

    def open(self):
        self.build_commands()
        self.entry.delete(0, "end")
        self._query = None
        self.selected = 0          # the first row, not last time's row
        self._refresh()
        self.place(relx=0.5, rely=0.12, anchor="n", width=560, height=410)
        self.lift()
        self.entry.focus_set()
        self.app.palette_open = True

    def close(self):
        self.place_forget()
        self.app.palette_open = False
        self.app.focus_set()

    def _refresh(self, _event=None):
        query = self.entry.get().strip().lower()
        if query != getattr(self, "_query", None):
            self._query = query
            self.selected = 0
        for row in self.visible_rows:
            row.destroy()
        self.visible_rows = []
        matches = [c for c in self.commands if query in c[0].lower()
                   or query in c[1].lower()]
        if not matches:
            matches = [("No command matches that", "", lambda: None)]
        self.selected = min(self.selected, min(len(matches), 8) - 1)
        self.selected = max(0, self.selected)
        for index, (label, hint, run) in enumerate(matches[:8]):
            self.visible_rows.append(self._row(index, label, hint, run))

    def _row(self, index, label, hint, run):
        selected = index == self.selected
        row = tk.Frame(self.list, bg=T.SURFACE2 if selected else T.SURFACE,
                       height=36, cursor="hand2")
        row.pack(fill="x", padx=8, pady=1)
        row.pack_propagate(False)
        if selected:
            tk.Frame(row, bg=T.ACCENT, width=2).pack(side="left", fill="y")
        text = tk.Label(row, text=label, bg=row.cget("bg"), fg=T.TEXT,
                        font=(UI, T.BODY), anchor="w")
        text.pack(side="left", padx=(12, 0))
        tag = tk.Label(row, text=hint, bg=row.cget("bg"), fg=T.DIM,
                       font=(MONO, T.EYEBROW), anchor="e")
        tag.pack(side="right", padx=12)
        for widget in (row, text, tag):
            widget.bind("<Button-1>", lambda e, r=run: self._run(r))
            self._bind_keys(widget)
        return row

    def _move(self, step):
        count = max(1, len(self.visible_rows))
        self.selected = (self.selected + step) % count
        self._refresh()
        return "break"

    def _run_selected(self, _event=None):
        if self.visible_rows:
            self._run(self._visible_run(self.selected))
        return "break"

    def _visible_run(self, index):
        query = self.entry.get().strip().lower()
        matches = [c for c in self.commands if query in c[0].lower()
                   or query in c[1].lower()] or [("", "", lambda: None)]
        return matches[index][2]

    def _run(self, run):
        self.close()
        run()


class HomeBackdrop(tk.Canvas):
    """The stage behind Home: a deep gradient, a faint grid and two soft lights.

    The whole scene is static on purpose. Moving two 500 px ovals invalidated
    a huge part of the canvas every frame; the hero, button and sheen carry
    the motion instead, and the page stays smooth on a laptop.
    """

    def __init__(self, master):
        super().__init__(master, bg=T.BG, highlightthickness=0, bd=0)
        self._resize_job = None
        self.bind("<Configure>", self._resize)

    def _resize(self, event):
        if event.width < 120 or event.height < 120:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = self.after(90, self._build)

    def _build(self):
        self._resize_job = None
        if not self.winfo_exists():
            return
        self.delete("all")
        w, h = max(2, self.winfo_width()), max(2, self.winfo_height())
        # Vertical wash: near-black at the edges, a little blue in the middle.
        for y in range(0, h, 4):
            t = y / float(max(1, h))
            wash = T.mix(T.BG, "#0D1420", 0.55 * (1.0 - abs(t - 0.42)))
            self.create_rectangle(0, y, w, y + 4, fill=wash, outline="")
        grid = T.mix(T.BG, T.LINE, 0.32)
        for x in range(0, w, 64):
            self.create_line(x, 0, x, h, fill=grid)
        for y in range(0, h, 64):
            self.create_line(0, y, w, y, fill=grid)
        spread = (HOME_STAGE_W + HOME_GAP) / 2.0
        self._add_glow(w / 2.0 - spread, h * 0.30, min(w, h) * 0.52, T.ACCENT)
        self._add_glow(w / 2.0 + spread, h * 0.76, min(w, h) * 0.44, T.INFO)
        for i in range(16):
            x = (i * 137.0 + 41.0) % max(1, w)
            y = (i * 83.0 + 19.0) % max(1, h)
            color = T.ACCENT if i % 3 == 0 else (T.INFO if i % 4 == 0 else T.TEXT)
            color = T.mix(T.BG, color, 0.28)
            self.create_oval(x - 1, y - 1, x + 1, y + 1, fill=color, outline="")

    def _add_glow(self, cx, cy, radius, color):
        rings = 24
        for i in range(rings):
            t = (i + 1) / float(rings)
            r = radius * (1.0 - 0.76 * t)
            wash = T.mix(T.BG, color, 0.025 + 0.095 * t)
            self.create_oval(cx - r, cy - r, cx + r, cy + r,
                             fill=wash, outline="")


class HeroStage(tk.Canvas):
    """Animated mark and wordmark: the one piece of theatre in the app."""

    def __init__(self, master, app):
        super().__init__(master, width=HOME_STAGE_W, height=158,
                         bg=T.SURFACE, highlightthickness=0, bd=0)
        self.app = app
        self.phase = 0.0
        self.live = False
        self._job = None
        self._stage_w = 0
        self._halos = []
        self._dots = []
        self._letters = []
        self._arc_main = None
        self._arc_echo = None
        self._mark_y = 50.0
        self.bind("<Destroy>", self._stop, add="+")
        self.bind("<Unmap>", self.pause, add="+")
        self.bind("<Map>", self.resume, add="+")
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()
        if self.app.animations:
            self._job = self.after(50, self._loop)

    def set_live(self, live):
        self.live = bool(live)

    def _loop(self):
        try:
            if not self.winfo_exists():
                return
            if not self.winfo_ismapped():
                self._job = self.after(250, self._loop)
                return
            self.phase += 0.045 if self.live else 0.020
            self._draw()
            self._job = self.after(50, self._loop)
        except tk.TclError:
            self._job = None

    def _stop(self, _event=None):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def pause(self, _event=None):
        self._stop()

    def resume(self, _event=None):
        if self.app.animations and self._job is None and self.winfo_exists():
            self._job = self.after(50, self._loop)

    def _build_stage(self):
        """Create the scene once; the loop only changes coords and colours."""
        w = max(HOME_STAGE_W, self.winfo_width() or HOME_STAGE_W)
        if w == self._stage_w and self._halos:
            return
        self.delete("all")
        self._stage_w = w
        cx = w / 2.0
        cy = 50 + math.sin(self.phase * 1.7) * 2.0
        # Opaque washes stack: the widest, faintest one goes first, so every
        # ring is painted over and the core is the brightest layer. Painted
        # the other way round, a single flat disc hides the whole gradient.
        self._halos = []
        self._halo_base = []
        for i in range(6, -1, -1):
            radius = 38 + i * 6
            wash = T.mix(T.SURFACE, T.ACCENT, 0.035 + (6 - i) * 0.010)
            item = self.create_oval(cx - radius, cy - radius,
                                    cx + radius, cy + radius,
                                    fill=wash, outline="")
            self._halos.append(item)
            self._halo_base.append(radius)
        # A pool of light under the crest: the stage is lit from above, and
        # a floating mark with no contact reads as a sticker on the card.
        # Large and faint first for the same reason as the halos, and warm
        # enough (0.16 at the core) to sit above the halo's own 0.095.
        for width, height, warmth in ((150, 12, 0.10), (104, 8, 0.13),
                                      (60, 6, 0.16)):
            self.create_oval(cx - width / 2.0, cy + 24 - height / 2.0,
                             cx + width / 2.0, cy + 24 + height / 2.0,
                             fill=T.mix(T.SURFACE, T.ACCENT, warmth),
                             outline="", tags="pool")
        self._arc_main = self.create_arc(
            cx - 44, cy - 44, cx + 44, cy + 44,
            start=(self.phase * 52) % 360, extent=104, style="arc",
            outline=T.mix(T.SURFACE, T.ACCENT, 0.60), width=2)
        self._arc_echo = self.create_arc(
            cx - 44, cy - 44, cx + 44, cy + 44,
            start=(self.phase * 52 + 180) % 360, extent=58, style="arc",
            outline=T.mix(T.SURFACE, T.INFO, 0.42), width=1)
        self._dots = []
        for i in range(3):
            color = T.ACCENT_HI if i == 0 else T.mix(T.SURFACE, T.INFO, 0.65)
            self._dots.append(self.create_oval(0, 0, 0, 0, fill=color, outline=""))
        before = set(self.find_all())
        markart.draw(self, 52, cx - 26, cy - 26, color=T.ACCENT)
        for item in self.find_all():
            if item not in before:
                self.addtag_withtag("mark", item)
        self._mark_y = cy
        size = 30
        letters = "VANTA"
        widths = [T.measure(ch, size, "bold") for ch in letters]
        x = cx - sum(widths) / 2.0
        y = 108
        self._letters = []
        for ch, width in zip(letters, widths, strict=True):
            self.create_text(x + 1, y + 2, text=ch, anchor="nw", fill="#05070A",
                             font=(UI, size, "bold"))
            self._letters.append(self.create_text(
                x, y, text=ch, anchor="nw", fill=T.TEXT,
                font=(UI, size, "bold")))
            x += width
        self.create_text(w - 8, 10, text="v%s" % __version__, anchor="ne",
                         fill=T.DIM, font=(MONO, 7))

    def _draw(self):
        self._build_stage()
        w = self._stage_w
        cx = w / 2.0
        cy = 50 + math.sin(self.phase * 1.7) * 2.0
        pulse = 0.5 + 0.5 * math.sin(self.phase * 1.6)
        for item, base in zip(self._halos, self._halo_base, strict=True):
            radius = base + pulse * 5
            self.coords(item, cx - radius, cy - radius,
                        cx + radius, cy + radius)
        self.coords(self._arc_main, cx - 44, cy - 44, cx + 44, cy + 44)
        self.coords(self._arc_echo, cx - 44, cy - 44, cx + 44, cy + 44)
        self.itemconfigure(self._arc_main, start=(self.phase * 52) % 360)
        self.itemconfigure(self._arc_echo,
                           start=(self.phase * 52 + 180) % 360)
        for i, item in enumerate(self._dots):
            angle = self.phase * 1.1 + i * math.tau / 3.0
            px = cx + math.cos(angle) * 46
            py = cy + math.sin(angle) * 46
            self.coords(item, px - 1.6, py - 1.6, px + 1.6, py + 1.6)
        dy = cy - self._mark_y
        if abs(dy) > 0.001:
            self.move("mark", 0, dy)
            self.move("pool", 0, dy)
            self._mark_y = cy
        for i, item in enumerate(self._letters):
            t = 0.5 + 0.5 * math.sin(self.phase * 1.15 - i * 0.58)
            self.itemconfigure(item,
                               fill=T.mix(T.TEXT, T.ACCENT, 0.16 + 0.44 * t))


class TitleRule(tk.Canvas):
    """The short copper underline that redraws itself on every page change."""

    def __init__(self, master, app):
        super().__init__(master, width=1, height=2, bg=T.BG,
                         highlightthickness=0, bd=0)
        self.app = app
        self._shown = 0.0
        self._target = 0.0
        self._job = None
        self._draw()

    def set_target(self, width, animate=True):
        self._target = max(1.0, float(width))
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        # Fix the widget width once: changing it every frame relayouts the
        # whole top bar for a 2 px line.
        self.configure(width=int(self._target))
        if not animate:
            self._shown = self._target
            self._draw()
            return
        self._shown = 1.0
        self._step()

    def _step(self):
        try:
            if not self.winfo_exists():
                return
            self._shown += (self._target - self._shown) * 0.28
            if abs(self._target - self._shown) < 1.0:
                self._shown = self._target
            self._draw()
            if self._shown < self._target - 0.5:
                self._job = self.after(16, self._step)
            else:
                self._job = None
        except tk.TclError:
            self._job = None

    def _draw(self):
        self.delete("all")
        width = int(max(1, self._shown))
        steps = 14
        for i in range(steps):
            t = i / float(steps - 1)
            x0 = width * i / steps
            x1 = width * (i + 1) / steps + 0.6
            self.create_line(x0, 1.5, x1, 1.5,
                             fill=T.mix(T.ACCENT, T.mix(T.BG, T.ACCENT, 0.55), t),
                             width=2)


class SheenBar(tk.Canvas):
    """A two-pixel catch of light that travels across the top of the window."""

    def __init__(self, master, app):
        super().__init__(master, height=2, bg=T.BG, highlightthickness=0, bd=0)
        self.app = app
        self._phase = 0.0
        self._job = None
        self._light = None
        self._span = 1
        self.bind("<Configure>", self._build)
        self.bind("<Destroy>", self._stop, add="+")
        self.bind("<Unmap>", self._stop, add="+")
        self.bind("<Map>", self._resume, add="+")
        self._build()
        if self.app.animations:
            self._job = self.after(80, self._loop)

    def _build(self, _event=None):
        try:
            w = max(2, self.winfo_width())
        except tk.TclError:
            return
        self._span = w
        self.delete("all")
        steps = 64
        for i in range(steps):
            t = i / float(steps - 1)
            color = T.mix(T.mix(T.BG, T.ACCENT, 0.28),
                          T.mix(T.BG, T.INFO, 0.18), t)
            x0 = w * i / steps
            x1 = w * (i + 1) / steps + 0.8
            self.create_line(x0, 1, x1, 1, fill=color)
        self._light = self.create_line(0, 1, 0, 1, fill=T.ACCENT_HI, width=2)

    def _loop(self):
        try:
            if not self.winfo_exists() or self._light is None:
                return
            if self.winfo_toplevel().state() == "iconic":
                self._job = self.after(500, self._loop)
                return
            self._phase = (self._phase + 0.014) % 1.0
            x = self._phase * (self._span + 180) - 90
            self.coords(self._light, x - 72, 1, x + 72, 1)
            self._job = self.after(80, self._loop)
        except tk.TclError:
            self._job = None

    def _resume(self, _event=None):
        if (self.app.animations and self._job is None
                and self.winfo_exists() and self.winfo_ismapped()):
            self._job = self.after(80, self._loop)

    def _stop(self, _event=None):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None


# ---------------------------------------------------------------- pages
class HomePage(tk.Frame):
    """The whole app in one screen: a lit stage, a mode and one button.

    The dashboard answers every question at once, which is what an operator
    wants and what a new user cannot read. This page answers the only question
    that matters first: what does pressing this do, and what is it doing now.
    """

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app

        self.backdrop = HomeBackdrop(self)
        self.backdrop.place(x=0, y=0, relwidth=1, relheight=1)

        # A wide control deck instead of a tall card: the stage owns the
        # left half (who plays) and the controls the right (which mode and
        # the one button), so the first screen reads in one glance. The
        # backdrop puts its copper light behind the stage and its cool one
        # behind the controls.
        hero = T.Panel(self, fill=T.SURFACE,
                       border=T.mix(T.LINE, T.ACCENT, 0.26),
                       radius=T.RADIUS_HERO, pad=HOME_PAD, bg=T.BG)
        hero.place(relx=0.5, rely=0.5, anchor="center", width=HOME_HERO_W)
        self.hero = hero
        body = hero.body
        columns = tk.Frame(body, bg=T.SURFACE)
        columns.pack(fill="both", expand=True)
        left = tk.Frame(columns, bg=T.SURFACE)
        left.pack(side="left", fill="y", anchor="n")
        right = tk.Frame(columns, bg=T.SURFACE)
        right.pack(side="left", fill="y", anchor="n", padx=(HOME_GAP, 0))

        self.stage = HeroStage(left, app)
        self.stage.pack(fill="x")
        T.label(left, self.app.t("home.tagline"), size=9, fg=T.MUTED,
                wraplength=HOME_STAGE_W, justify="center",
                anchor="center").pack(pady=(8, 0))

        # The pick sits on the column's foot, so both columns end together
        # at every scale.
        pick = tk.Frame(left, bg=T.SURFACE)
        pick.pack(side="bottom", pady=(12, 0))
        self.pick_avatar = tk.Canvas(pick, width=32, height=32, bg=T.SURFACE,
                                     highlightthickness=0, bd=0)
        self.pick_avatar.pack(side="left")
        names = tk.Frame(pick, bg=T.SURFACE)
        names.pack(side="left", padx=(8, 0))
        self.pick_name = T.label(names, "", size=9, weight="bold", fg=T.TEXT,
                                 bg=T.SURFACE)
        self.pick_name.pack(anchor="w")
        self.pick_file = T.label(names, "", size=7, fg=T.DIM, bg=T.SURFACE)
        self.pick_file.pack(anchor="w")
        self._pick_photo = None

        # A raised switch on a card does not need its own outline: RAISED
        # lifts it one clear step (1.19:1) instead of the 1.07:1 that read as
        # flat, and a line would make the hero read as two boxes.
        mode_fill = T.RAISED
        mode_card = T.Panel(right, fill=mode_fill, border=None,
                            pad=4, bg=T.SURFACE)
        mode_card.pack(fill="x")
        row = tk.Frame(mode_card.body, bg=mode_fill)
        row.pack()
        T.Button(row, "<", lambda: self.step_mode(-1), variant="quiet",
                 width=30, height=30, bg=mode_fill,
                 font_size=11).pack(side="left")
        self.mode_icon = tk.Canvas(row, width=30, height=30, bg=mode_fill,
                                   highlightthickness=0, bd=0)
        self.mode_icon.pack(side="left", padx=(6, 2))
        self.mode_lbl = T.label(row, "", size=13, weight="bold", fg=T.TEXT,
                                bg=mode_fill)
        self.mode_lbl.pack(side="left", padx=4)
        T.Button(row, ">", lambda: self.step_mode(1), variant="quiet",
                 width=30, height=30, bg=mode_fill,
                 font_size=11).pack(side="left")
        mode_card.fit()

        self.status = T.Pill(right, self.app.t("home.ready"), tone=T.MUTED,
                             bg=T.SURFACE)
        self.status.pack(pady=(10, 10))

        self.button = T.Button(right, self.app.t("home.start"), self.app.toggle,
                               variant="primary", width=HOME_STAGE_W, height=56,
                               icon_name="play", font_size=14, bg=T.SURFACE,
                               ambient=app.animations)
        self.button.pack()

        # The sandbox line stays under the button: the one promise a new
        # user must read before pressing it.
        T.label(right, self.app.t("home.sandbox"), size=7, weight="bold",
                fg=T.ACCENT, wraplength=HOME_STAGE_W, justify="center",
                anchor="center").pack(pady=(9, 0))

        # The secondary row sits on the deck's foot, so both columns end
        # together at every scale.
        advanced = tk.Frame(right, bg=T.SURFACE, cursor="hand2")
        advanced.pack(side="bottom", pady=(12, 0))
        link = T.label(advanced, self.app.t("home.advanced") + "  \u203a",
                       size=T.BODY, fg=T.DIM, bg=T.SURFACE)
        link.pack()

        hints = tk.Frame(right, bg=T.SURFACE)
        hints.pack(side="bottom", pady=(9, 0))
        tk.Label(hints, text="SPACE", bg=T.SURFACE2, fg=T.MUTED,
                 font=(MONO, 7), padx=5, pady=1).pack(side="left")
        T.label(hints, self.app.t("home.space"), size=7,
                fg=T.DIM).pack(side="left", padx=(6, 0))

        def open_advanced(_event=None):
            self.app.show_page("dashboard")
            return "break"

        def mark(on):
            link.configure(fg=T.ACCENT if on else T.DIM)

        advanced.configure(takefocus=True)
        for widget in (advanced, link):
            widget.bind("<Button-1>", open_advanced)
            widget.bind("<Enter>", lambda e: mark(True))
            widget.bind("<Leave>", lambda e: mark(False))
        # It is a link, not a canvas, so its focus cue is the copper the
        # mouse already gets, and Space follows it like a click.
        advanced.bind("<FocusIn>", lambda e: mark(True))
        advanced.bind("<FocusOut>", lambda e: mark(False))
        advanced.bind("<space>", open_advanced)
        advanced.bind("<Return>", open_advanced)

        hero.fit()
        self.sync()

    def step_mode(self, delta: int):
        ids = [mode.id for mode in MODES.values()]
        try:
            index = ids.index(self.app.mode_id)
        except ValueError:
            index = 0
        self.app.set_mode(ids[(index + delta) % len(ids)])
        self.sync()

    def on_show(self):
        self.stage.resume()
        self.button.resume_ambient()
        self.sync()

    def on_hide(self):
        self.stage.pause()
        self.button.pause_ambient()

    def _draw_mode_icon(self, mode):
        self.mode_icon.delete("all")
        T.rounded(self.mode_icon, 0, 0, 29, 29, 9,
                  fill=T.mix(T.SURFACE2, T.ACCENT, 0.10),
                  outline=T.mix(T.LINE, T.ACCENT, 0.18))
        T.icon(self.mode_icon, T.OBJECTIVE_ICONS.get(mode.objective, "target"),
               15, 15, size=16, color=T.ACCENT, width=1.5)

    def _draw_pick(self, brawler):
        self.pick_avatar.delete("all")
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        T.rounded(self.pick_avatar, 0, 0, 31, 31, 9,
                  fill=T.mix(T.SURFACE2, color, 0.20),
                  outline=T.mix(T.LINE, color, 0.35))
        photo = self.app.portrait(brawler.id, 26)
        if photo is not None:
            self.pick_avatar.create_image(16, 16, image=photo)
            self._pick_photo = photo
        else:
            self.pick_avatar.create_text(16, 16, text=brawler.initials,
                                         fill=color, font=(UI, 9, "bold"))

    def sync(self):
        """One repaint from the app's own state, never a second copy of it."""
        running = self.app.runner is not None
        # A paused session is still a session (Stop, not Start), and it is
        # not a live one: the chip must not breathe green over a held clock.
        paused = running and bool(getattr(self.app, "paused", False))
        self.stage.set_live(running and not paused)
        self.button.set_label(self.app.t("home.stop") if running
                              else self.app.t("home.start"),
                              "stop" if running else "play")
        if paused:
            self.status.set(self.app.t("home.paused"), tone=T.ACCENT,
                            fill=T.ACCENT_TINT,
                            border=T.mix(T.LINE, T.ACCENT, 0.4))
        elif running:
            self.status.set(self.app.t("home.running"), tone=T.OK,
                            fill=T.mix(T.SURFACE, T.OK, 0.10),
                            border=T.mix(T.LINE, T.OK, 0.35))
        else:
            self.status.set(self.app.t("home.ready"), tone=T.MUTED,
                            fill=T.SURFACE, border=T.LINE_SOFT)
        mode = get(self.app.mode_id)
        self.mode_lbl.configure(text=mode.name)
        self._draw_mode_icon(mode)
        pick = getattr(self.app, "pick", None)
        if pick is not None:
            self.pick_name.configure(text=pick.name)
            self.pick_file.configure(
                text=os.path.basename(self.app.playstyle_file))
            self._draw_pick(getattr(pick, "brawler", pick))
        else:
            self.pick_name.configure(text="")
            self.pick_file.configure(text="")
            self._pick_photo = None


class DashboardPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=5, uniform="dash")
        self.grid_columnconfigure(1, weight=3, uniform="dash")
        pad = GUTTER
        gx = GUTTER_X
        self.grid_rowconfigure(0, minsize=256, weight=1)
        self.grid_rowconfigure(1, minsize=76)
        # The field is the centrepiece: it gets the lion's share of any extra
        # height, so the arena grows when the window does instead of standing
        # still while the cards above and beside it stretch.
        self.grid_rowconfigure(2, weight=4, minsize=256)

        self.session = SessionCard(self, app)
        self.session.grid(row=0, column=0, sticky="nsew", padx=(gx, T.GAP_CARD // 2), pady=(pad, 0))
        app.session_card = self.session

        self.situation = SituationCard(self, app)
        self.situation.grid(row=0, column=1, sticky="nsew", padx=(T.GAP_CARD // 2, gx), pady=(pad, 0))
        app.situation_card = self.situation

        stats = tk.Frame(self, bg=T.BG)
        stats.grid(row=1, column=0, columnspan=2, sticky="nsew",
                   padx=(gx, gx), pady=(8, 0))
        for i in range(4):
            stats.grid_columnconfigure(i * 2, weight=1, uniform="stat")
        for i in range(3):
            stats.grid_columnconfigure(i * 2 + 1, minsize=T.GAP_CARD)
        self.fps = T.StatCard(stats, "Frame rate", "0", spark=True)
        self.frames = T.StatCard(stats, "Frames", "0")
        self.actions = T.StatCard(stats, "Actions", "0")
        self.errors = T.StatCard(stats, "Errors", "0")
        stats.grid_rowconfigure(0, weight=1)
        for i, card in enumerate((self.fps, self.frames, self.actions, self.errors)):
            card.grid(row=0, column=i * 2, sticky="nsew")
        app.stat_cards = (self.fps, self.frames, self.actions, self.errors)
        # Spacer columns keep every card the same width (the first used to be
        # a whole gutter wider) and the row flush with the page margin.
        stats.bind("<Configure>",
                   lambda e: T.fit_stat_row(app.stat_cards))

        self.live = LiveCard(self, app)
        self.live.grid(row=2, column=0, sticky="nsew", padx=(gx, T.GAP_CARD // 2), pady=(8, pad))
        app.pitch = self.live.pitch
        app.live_card = self.live

        self.queue = QueueCard(self, app)
        self.queue.grid(row=2, column=1, sticky="nsew", padx=(T.GAP_CARD // 2, gx), pady=(8, pad))
        app.queue_card = self.queue
        self.queue.refresh()


class QueuePage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, "MODES",
                                  "Pick the win condition. The brain is the same file.")
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.count = T.Pill(self.header.right, "%d modes" % len(MODES),
                             tone=T.MUTED)
        self.count.pack(side="right", pady=(2, 0))

        grid = tk.Frame(self, bg=T.BG)
        grid.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=gx, pady=(6, pad))
        for i in range(2):
            grid.grid_columnconfigure(i, weight=1, uniform="modes")
        for i in range(10):
            grid.grid_rowconfigure(i, weight=1, uniform="modes")
        self.rows = []
        items = list(MODES.values())
        for index, mode in enumerate(items):
            row = ModeRow(grid, app)
            row.grid(row=index % 10, column=index // 10, sticky="nsew",
                     padx=(0, 8) if index // 10 == 0 else (8, 0), pady=3)
            row.set_mode(mode, mode.id == app.mode_id)
            self.rows.append(row)

    def refresh(self):
        for row in self.rows:
            if row.mode is not None:
                row.set_mode(row.mode, row.mode.id == self.app.mode_id)


class PlaystylesPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(
            self, "FILES",
            "The active file is loaded once, at the start of a session.")
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, "Reload", app.reload_playstyles,
                 variant="ghost", width=96, height=30, icon_name="refresh",
                 font_size=T.SMALL).pack(side="right", pady=(2, 0))
        T.Button(self.header.right, "Open folder", app.open_playstyles,
                 variant="quiet", width=102, height=30, icon_name="folder",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_ROW),
                                         pady=(2, 0))

        self.list = tk.Frame(self, bg=T.BG)
        self.list.grid(row=1, column=0, sticky="nsew", padx=gx, pady=(4, 0))
        self.empty = EmptyState(
            self.list, "playstyle", app.t("empty.playstyles.title"),
            app.t("empty.playstyles.hint"), action=app.t("empty.folder"),
            command=app.open_playstyles)
        self.note = tk.Label(self, text="", bg=T.BG, fg=T.DIM, font=(UI, 7),
                             anchor="w", justify="left")
        self.note.grid(row=2, column=0, sticky="ew", padx=gx, pady=(8, pad))
        self.note.bind("<Configure>", self._wrap_note)
        self.rows = []

    def _wrap_note(self, event):
        width = max(200, event.width - 4)
        # Tk 8.6 hands back a Tcl_Obj here on some Python builds, which int()
        # rejects even though it prints like a number.
        try:
            current = int(str(self.note.cget("wraplength")))
        except (TypeError, ValueError):
            current = -1
        if current != width:
            self.note.configure(wraplength=width)

    def on_show(self):
        self.reload()

    def reload(self):
        for row in self.rows:
            row.destroy()
        self.rows = []
        entries = list_playstyles()
        active = os.path.abspath(self.app.playstyle_file)
        for entry in entries:
            row = PlaystyleRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry, os.path.abspath(entry["path"]) == active)
            self.rows.append(row)
        if self.rows:
            self.empty.pack_forget()
        else:
            self.empty.pack(fill="x", pady=(6, 0))
        bundled = playstyles_dirs()[0]
        self.note.configure(
            text="Sandboxed: no imports, no files, no network. Drop a .pyla in "
                 "%s and hit reload. Bundled files live in %s."
                 % (playstyles_dirs()[1], bundled))


class HistoryPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self.header = PageHeader(
            self, "RECORDINGS",
            "One JSONL file per session, every third frame.")
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, "Open folder", app.open_logs, variant="ghost",
                 width=108, height=30, icon_name="folder",
                 font_size=T.SMALL).pack(side="right", pady=(2, 0))

        # The same four cards the Profile shows, at the same size and in the
        # same order: a total is a total whichever page states it.
        self.summary = tk.Frame(self, bg=T.BG)
        self.summary.grid(row=1, column=0, sticky="ew", padx=gx,
                          pady=(T.GAP_CARD, 6))
        self.summary_cards = {}
        for index, (key, label_text) in enumerate(
                (("sessions", "Sessions"), ("time", "Recorded"),
                 ("frames", "Frames"), ("disk", "On disk"))):
            self.summary.grid_columnconfigure(index * 2, weight=1, uniform="hist")
            if index:
                self.summary.grid_columnconfigure(index * 2 - 1,
                                                  minsize=T.GAP_CARD)
            card = T.StatCard(self.summary, label_text, "\u2014")
            card.grid(row=0, column=index * 2, sticky="nsew")
            self.summary_cards[key] = card
        self.summary.bind(
            "<Configure>",
            lambda e: T.fit_stat_row(self.summary_cards.values()))
        # Kept for a reader that wants the label, not the card.
        self.summary_labels = {key: card.value
                               for key, card in self.summary_cards.items()}

        self.list = tk.Frame(self, bg=T.BG)
        self.list.grid(row=2, column=0, sticky="nsew", padx=gx, pady=(0, 6))
        self.empty = EmptyState(
            self.list, "history", app.t("empty.history.title"),
            app.t("empty.history.hint"), action=app.t("empty.start"),
            command=self._start)
        self.rows = []

    def _start(self, _event=None):
        """The empty page's own button: the thing it is waiting for."""
        self.app.start()

    def on_show(self):
        self.reload()

    def reload(self):
        for row in self.rows:
            row.destroy()
        self.rows = []
        entries, totals = scan_history(limit=7)
        self.summary_cards["sessions"].set(fmt_count(totals["sessions"]))
        self.summary_cards["time"].set(fmt_duration(totals["seconds"]))
        self.summary_cards["frames"].set(fmt_count(totals["frames"]))
        self.summary_cards["disk"].set(fmt_size(totals["size"]))
        T.fit_stat_row(self.summary_cards.values())
        if not entries:
            self.empty.pack(fill="x")
        else:
            self.empty.pack_forget()
        for entry in entries:
            row = HistoryRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry)
            self.rows.append(row)


class LogsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(
            self, "SESSION LOG",
            "Written while the engine runs, newest at the bottom.")
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, "Clear", app.clear_log, variant="quiet",
                 width=72, height=30, font_size=T.SMALL).pack(side="right",
                                                              pady=(2, 0))
        T.Button(self.header.right, "Open folder", app.open_logs, variant="ghost",
                 width=108, height=30, icon_name="folder",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_ROW),
                                         pady=(2, 0))

        wrap = tk.Frame(self, bg=T.BG)
        wrap.grid(row=1, column=0, sticky="nsew", padx=gx, pady=(0, pad))
        panel = T.Panel(wrap, pad=2)
        panel.pack(fill="both", expand=True)
        self.text = tk.Text(panel.body, bg=T.SURFACE, fg=T.MUTED, bd=0, relief="flat",
                            highlightthickness=0, font=(MONO, 9), padx=14, pady=12,
                            wrap="word", insertbackground=T.BG, state="disabled",
                            selectbackground=T.SURFACE3,
                            selectforeground=T.TEXT)
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("ok", foreground=T.OK)
        self.text.tag_configure("err", foreground=T.BAD)
        self.text.tag_configure("dim", foreground=T.DIM)
        self.text.tag_configure("txt", foreground=T.MUTED)
        self.text.tag_configure("hint", foreground=T.DIM)
        self.placeholder()

    def placeholder(self):
        """What the page says before the engine writes its first line.

        An empty text box reads as a page that failed to open, so the page
        says in one line what it will contain and the line is removed by the
        first real one. It is never counted as a log line, and `Clear` puts
        it back.
        """
        widget = self.text
        if widget.tag_ranges("hint"):
            return
        widget.configure(state="normal")
        widget.insert("end", self.app.t("empty.logs.hint") + "\n", "hint")
        widget.configure(state="disabled")


class BrawlerCard(tk.Canvas):
    """One roster cell: role tint, name, match and the pin mark."""

    def __init__(self, master, brawler, app):
        super().__init__(master, width=118, height=58, bg=T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.brawler = brawler
        self.app = app
        self.match = 0
        self.learned = 0
        self.reasons = ()
        self.best = False
        self.form = False
        self._hover = False
        self._hover_amt = 0.0
        self._hover_job = None
        self._photo = None
        self._photo_loaded = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Destroy>", self._stop_hover, add="+")
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=9)

    def _click(self, _event=None):
        self.app.set_pinned(self.brawler.id)

    def _enter(self, _event):
        self._hover = True
        self._glide_hover()

    def _leave(self, _event):
        self._hover = False
        self._glide_hover()

    def load_photo(self):
        """Decode the roster face on first show, not while Home starts."""
        if self._photo_loaded:
            return
        self._photo_loaded = True
        self._photo = self.app.portrait(self.brawler.id, 34)
        self._draw()

    def _glide_hover(self):
        # A fast pass over the grid used to leave several 16 ms loops alive.
        self._stop_hover()
        target = 1.0 if self._hover else 0.0
        if not self.app.animations:
            self._hover_amt = target
            self._draw()
            return
        self._hover_amt += (target - self._hover_amt) * 0.38
        if abs(target - self._hover_amt) < 0.02:
            self._hover_amt = target
        self._draw()
        if self.winfo_exists() and self._hover_amt != target:
            self._hover_job = self.after(16, self._glide_hover)

    def _stop_hover(self, _event=None):
        if self._hover_job is not None:
            try:
                self.after_cancel(self._hover_job)
            except tk.TclError:
                pass
            self._hover_job = None

    def set_match(self, match, best=False, form=False, learned=0, reasons=()):
        self.match = int(match)
        self.best = bool(best)
        self.form = bool(form)
        self.learned = int(learned or 0)
        self.reasons = tuple(reasons or ())
        self._draw()

    def _draw(self):
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        pick = self.app.pick
        current = pick.id == self.brawler.id
        pinned = current and pick.pinned
        role = self.brawler.role
        color = ROLE_COLOR[role]
        hover = self._hover_amt
        fill = T.mix(T.SURFACE, T.SURFACE2, hover)
        if current:
            fill = T.mix(T.SURFACE, color, 0.13)
        # The grid has to read as a grid: a cell carries a quiet contour at
        # rest and only switches colour when it holds a state (the pick, the
        # hover).
        if current:
            border = color
        elif hover > 0.02:
            border = T.mix(T.EDGE, color, 0.42 * hover)
        else:
            border = T.EDGE
        # Three states, three marks, and none of them is colour alone: the
        # pinned pick gets the star, a manual pick a dashed frame inside the
        # solid one, and an auto pick the plain solid frame.
        shape = {"fill": fill, "outline": border}
        if current and not pick.pinned and pick.manual:
            shape["dash"] = (3, 2)
        T.rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 10, **shape)
        tile_border = T.ACCENT if pinned else T.mix(T.LINE, color, 0.35)
        # The tile shrinks with a short row: at 200% DPI six rows are 37 px,
        # and a fixed 38 px tile would be cut by the card's edge.
        tile = min(19.0, (h - 4.0) / 2.0)
        T.rounded(self, 5, h / 2 - tile, 41, h / 2 + tile, 10,
                  fill=T.mix(T.SURFACE2, color, 0.18 + 0.06 * hover),
                  outline=tile_border)
        if self._photo is not None:
            self.create_image(23, h / 2, image=self._photo, tags="portrait")
        else:
            # The asset is missing: the initials are drawn, never a hole.
            self.create_text(23, h / 2, text=self.brawler.initials, fill=color,
                             font=(UI, 11, "bold"), tags="initials")
        name_w = w - 82
        name_size = 9 if T.measure(self.brawler.name, 9, "bold") <= name_w else 8
        self.create_text(46, h / 2 - 12,
                         text=fit(self.brawler.name, name_w, name_size, "bold"),
                         anchor="w", fill=T.TEXT,
                         font=(UI, name_size, "bold"))
        self.create_text(w - 11, h / 2 - 12,
                         text=("%d%%" % self.match) if self.match else "\u2014",
                         anchor="e",
                         fill=T.ACCENT if self.best else (T.OK if self.form else T.MUTED),
                         font=(MONO, 7, "bold"))
        # Why this brawler fits the mode: the same line, in the same place,
        # on every card, so the grid can be read down a column as well as
        # across a row. The role is on the hero above; this is the reason.
        if self.reasons:
            why = local_reasons(self.app, self.reasons).replace("  \u00b7  ",
                                                                " \u00b7 ")
        else:
            why = local_role(self.app, role)
        self.create_text(46, h / 2 + 3, text=fit(why, w - 112, T.EYEBROW),
                         anchor="w", fill=T.MUTED, font=(UI, T.EYEBROW))
        if self.learned:
            # The coach's edge, under the match: a percentage it won or lost
            # by, not a second bar beside the one the bar already draws.
            self.create_text(w - 11, h / 2 - 2, text="%+d%%" % self.learned,
                             anchor="e", fill=T.OK,
                             font=(MONO, T.EYEBROW, "bold"))
        bar_w = 42
        x0 = w - 11 - bar_w
        T.rounded(self, x0, h / 2 + 12, w - 11, h / 2 + 16, 2,
                  fill=T.SURFACE3, outline="")
        if self.match:
            T.rounded(self, x0, h / 2 + 12, x0 + bar_w * self.match / 100.0,
                      h / 2 + 16, 2, fill=color, outline="")
        if pinned:
            # A single star on the corner of the portrait: with the faces in
            # place, a word would cover the brawler it is describing.
            self.create_oval(30, 3, 44, 17, fill=T.ACCENT,
                             outline=T.SURFACE, width=1.5, tags="pin")
            before = set(self.find_all())
            T.icon(self, "star", 37, 10, size=7, color=T.ACCENT_INK,
                   width=1.2)
            for item in self.find_all():
                if item not in before:
                    self.addtag_withtag("pin", item)
        T.draw_ring(self, w, h, 9)


class BrawlersPage(tk.Frame):
    """The pick, why it won, and the whole roster as one tap-away grid."""

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.hero = T.Panel(self, pad=16)
        self.hero.pack(fill="x", padx=gx, pady=(pad, 6))
        b = self.hero.body

        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, app.t("brawlers.auto"), size=7, weight="bold",
                fg=T.DIM).pack(side="left")
        self.toggle = T.Toggle(head, app.autopick, app.set_autopick)
        self.toggle.pack(side="right")
        self.badge = T.Pill(head, "AUTO", tone=T.OK)
        self.badge.pack(side="right", padx=(0, 10))
        self.unpin = T.Button(head, app.t("brawlers.unpin"),
                              lambda: app.set_pinned(""),
                              variant="ghost", width=64, height=24,
                              font_size=7, bg=T.SURFACE)

        row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(7, 0))
        self.tile = tk.Canvas(row, width=58, height=58, bg=T.SURFACE,
                              highlightthickness=0, bd=0)
        self.tile.pack(side="left")
        names = tk.Frame(row, bg=T.SURFACE)
        names.pack(side="left", padx=(12, 0), fill="y")
        self.name = tk.Label(names, text="", bg=T.SURFACE, fg=T.TEXT,
                             font=(UI, 19, "bold"), anchor="w")
        self.name.pack(anchor="w")
        self.role = tk.Label(names, text="", bg=T.SURFACE, fg=T.MUTED,
                             font=(UI, 8), anchor="w")
        self.role.pack(anchor="w")
        self.why = tk.Label(names, text="", bg=T.SURFACE, fg=T.DIM,
                            font=(UI, 8), anchor="w")
        self.why.pack(anchor="w", pady=(2, 0))
        right = tk.Frame(row, bg=T.SURFACE)
        right.pack(side="right")
        self.match = tk.Label(right, text="", bg=T.SURFACE, fg=T.ACCENT,
                              font=(UI, 26, "bold"), anchor="e")
        self.match.pack(anchor="e")
        self.fit_note = tk.Label(right, text="", bg=T.SURFACE, fg=T.MUTED,
                                 font=(UI, 8), anchor="e")
        self.fit_note.pack(anchor="e")
        self.next = tk.Label(right, text="", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7), anchor="e")
        self.next.pack(anchor="e", pady=(2, 0))

        self.hint = tk.Label(b, text="", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7), anchor="w")
        self.hint.pack(fill="x", pady=(7, 0))
        self.reco = tk.Label(b, text="", bg=T.SURFACE, fg=T.MUTED,
                             font=(UI, 7), anchor="w")
        self.reco.pack(fill="x", pady=(6, 0))
        self.note = tk.Label(b, text="", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7), anchor="w")
        self.note.pack(fill="x", pady=(2, 0))
        # A scaled font makes the hint wider than the card: wrap it instead
        # of letting Tk cut the last words off.
        self.note.bind("<Configure>", lambda e: self.note.configure(
            wraplength=max(200, e.width - 2)))
        # A packed Panel sizes from its canvas: without this the hero is 1 px.
        self.hero.fit()

        self.roster = tk.Frame(self, bg=T.BG)
        self.roster.pack(fill="x", padx=gx, pady=(6, pad))
        for index in range(6):
            self.roster.grid_columnconfigure(index, weight=1, uniform="col")
            self.roster.grid_rowconfigure(index, weight=0, minsize=58)
        self.cards = []
        self.by_id = {}
        for brawler in app.picker.roster:
            card = BrawlerCard(self.roster, brawler, app)
            self.cards.append(card)
            self.by_id[brawler.id] = card
        self._pad = pad
        self._row_h = 0
        self.bind("<Configure>", self._resize)
        self.refresh()

    def on_show(self):
        # The Home screen does not need 36 roster faces decoded before its
        # first paint. The cache still means each one is decoded only once.
        for card in self.cards:
            card.load_photo()

    def _resize(self, event):
        """Keep the grid a readable width and height on a large monitor."""
        pad = max(GUTTER_X, (event.width - 1200) // 2)
        if pad != self._pad:
            self._pad = pad
            self.hero.pack_configure(padx=pad)
            self.roster.pack_configure(padx=pad)
        hero_h = self.hero.winfo_height()
        if hero_h <= 1:
            hero_h = self.hero.winfo_reqheight()
        # 52 px, not 44: the page's bottom padding and the grid's own border
        # are part of the same space. At 700 px this is the difference between
        # a 57 px row (372 px requested) and a 56 px row (366 px, fits).
        available = max(0, event.height - hero_h - 52)
        # Each row carries 2 px above and below the card: 24 px for six rows.
        # The floor is 36, not 56: a scaled font (125-200%) makes the hero
        # taller, and six fixed 56 px rows no longer fit at the minimum
        # window. The cards draw every mark inside 36 px (see BrawlerCard).
        row_h = max(36, min(92, (available - 24) // 6))
        if row_h != self._row_h:
            self._row_h = row_h
            for index in range(6):
                self.roster.grid_rowconfigure(index, weight=0, minsize=row_h)
            # The cards request 58 px. Without this the grid keeps the request
            # and the last row is clipped at the 1120x700 minimum.
            for card in self.cards:
                card.configure(height=row_h)

    def refresh(self):
        pick = self.app.pick
        mode = get(self.app.mode_id)
        color = ROLE_COLOR[pick.brawler.role]
        self.name.configure(text=pick.name)
        self.role.configure(text="%s  \u00b7  %s"
                            % (local_role(self.app, pick.brawler.role),
                               local_reach(self.app, pick.brawler.reach)))
        why = local_reasons(self.app, pick.reasons)
        if pick.evidence:
            # The coach's line already carries the edge and the sample it is
            # built on ("3 of 4 recent \u00b7 coach +4% on 4 finished"): printing
            # the bare +4% beside it would say the same thing twice.
            why = (why + "  \u00b7  " if why else "") + pick.evidence
        elif pick.learned:
            learned = self.app.t(
                "brawlers.in_form" if pick.learned > 0 else "brawlers.coach",
                n=abs(pick.learned))
            why = (why + "  \u00b7  " if why else "") + learned
        self.why.configure(text=self.app.t("brawlers.why", why=why) if why else "")
        self.match.configure(text="%d%%" % pick.match)
        self.fit_note.configure(
            text=self.app.t("brawlers.match" if pick.confident else "brawlers.closest",
                            mode=mode.name))
        alternatives = self.app.picker.alternatives(
            mode.id, 2, skip=pick.id, learning=self.app.learning)
        self.next.configure(text=self.app.t("brawlers.next") + "   " + "   ".join(
            "%s %d%%" % (brawler.name, match)
            for match, _score, brawler in alternatives))
        if pick.pinned:
            self.badge.set(self.app.t("brawlers.pinned"), tone=T.ACCENT,
                           fill=T.ACCENT_TINT, border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.unpin.pack(side="right", padx=(0, 8), before=self.badge)
        elif pick.manual:
            self.badge.set(self.app.t("brawlers.manual"), tone=T.MUTED,
                           fill=T.SURFACE2, border=T.LINE)
            self.unpin.pack_forget()
        else:
            self.badge.set(self.app.t("brawlers.best_fit") if pick.confident
                           else self.app.t("brawlers.best_available"),
                           tone=T.OK if pick.confident else T.MUTED,
                           fill=T.mix(T.SURFACE, T.OK, 0.10)
                           if pick.confident else T.SURFACE2,
                           border=T.mix(T.LINE, T.OK, 0.35)
                           if pick.confident else T.LINE)
            self.unpin.pack_forget()
        if not self.app.autopick:
            hint = self.app.t("brawlers.hint_auto_off")
        elif pick.pinned:
            hint = self.app.t("brawlers.hint_pinned")
        else:
            hint = self.app.t("brawlers.hint_auto")
        self.hint.configure(text=hint)
        reco = os.path.basename(playstyle_path_for(mode.id))
        self.reco.configure(text=self.app.t("brawlers.reco", mode=mode.name,
                                            playstyle=reco))
        self.note.configure(text=self.app.t("brawlers.note"))
        self.toggle.set(self.app.autopick)
        self._draw_tile(color)
        for index, (match, _score, brawler) in enumerate(
                self.app.picker.ranked(self.app.mode_id, self.app.learning)):
            card = self.by_id[brawler.id]
            card.grid(row=index // 6, column=index % 6, sticky="nsew",
                      padx=3, pady=2)
            edge = self.app.learning.bonus(self.app.mode_id, brawler.id)
            card.set_match(match, best=index == 0, form=edge > 0.005,
                           learned=round(100.0 * edge),
                           reasons=reasons_for(brawler, self.app.mode_id))

    def _draw_tile(self, color):
        self.tile.delete("all")
        T.rounded(self.tile, 0.5, 0.5, 57.5, 57.5, 12,
                  fill=T.mix(T.SURFACE2, color, 0.22),
                  outline=T.mix(T.LINE, color, 0.35))
        brawler = self.app.pick.brawler
        photo = self.app.portrait(brawler.id, 50)
        if photo is not None:
            self.tile.create_image(29, 29, image=photo)
            self._tile_photo = photo
        else:
            self.tile.create_text(29, 29, text=brawler.initials,
                                  fill=color, font=(UI, 16, "bold"))


class FormStrip(tk.Canvas):
    """The last 25 sessions as a little heartbeat, newest first."""

    SLOTS = 25

    def __init__(self, master, *, bg=T.SURFACE, height=30):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self._items: list = []
        self._reveal = 1.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())

    def set_items(self, items):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._items = list(items or [])[:self.SLOTS]
        self._reveal = 0.0
        self._animate()

    def _animate(self):
        if not self.winfo_exists():
            return
        self._reveal = min(1.0, self._reveal + 0.13)
        self._draw()
        if self._reveal < 1.0:
            self._job = self.after(16, self._animate)

    def destroy(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        super().destroy()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2 or h <= 2:
            return
        gap = 4.0
        tile = max(3.0, (w - gap * (self.SLOTS - 1)) / self.SLOTS)
        for index in range(self.SLOTS):
            item = self._items[index] if index < len(self._items) else None
            goals = int(item.get("goals", 0)) if item else None
            result = item.get("result") if item else None
            if item is None:
                fill = T.mix(T.SURFACE, T.SURFACE3, 0.55)
            elif result == "win":
                fill = T.OK
            elif result == "loss":
                fill = T.BAD
            elif result == "open":
                fill = T.SURFACE3
            elif goals >= 3:
                fill = T.OK
            elif goals >= 1:
                fill = T.ACCENT
            else:
                fill = T.SURFACE3
            reveal = T.clamp(self._reveal * 1.35 - index * 0.012)
            y0 = 2.0 + (1.0 - reveal) * (h - 6.0)
            x0 = index * (tile + gap)
            T.rounded(self, x0, y0, x0 + tile, h - 2.0, 3,
                      fill=T.mix(T.SURFACE, fill, reveal), outline="")


class CoachRow(tk.Canvas):
    """One brawler's learned line: sessions, goals and a growing bar."""

    def __init__(self, master, *, bg=T.SURFACE, height=38):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self._data = None
        self._value = 0.0
        self._target = 0.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, rank, brawler, sessions, goals, wins, finished, rate,
            win_rate, fraction, use_wins):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._data = (rank, brawler, sessions, goals, wins, finished, rate,
                      win_rate, use_wins)
        self._target = max(0.0, min(1.0, fraction))
        self._animate()

    def clear(self):
        self._data = None
        self._target = 0.0
        self._value = 0.0
        self._draw()

    def _animate(self):
        if not self.winfo_exists():
            return
        self._value = T.ease(self._value, self._target, 0.32)
        self._draw()
        if abs(self._value - self._target) > 0.01:
            self._job = self.after(16, self._animate)

    def destroy(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        super().destroy()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2 or h <= 2:
            return
        if self._data is None:
            return
        rank, brawler, sessions, goals, wins, finished, rate, win_rate, use_wins = self._data
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        self.create_text(4, h / 2 - 3, text="%02d" % rank, anchor="w",
                         fill=T.DIM, font=(MONO, 7))
        T.rounded(self, 26, h / 2 - 12, 50, h / 2 + 12, 7,
                  fill=T.mix(T.SURFACE2, color, 0.20), outline="")
        self.create_text(38, h / 2, text=brawler.initials, fill=color,
                         font=(UI, 8, "bold"))
        self.create_text(58, h / 2 - 7, text=fit(brawler.name, w - 150, 8, "bold"),
                         anchor="w", fill=T.TEXT, font=(UI, 8, "bold"))
        if finished:
            sub = "%d sessions  \u00b7  %d-%d" % (sessions, wins, finished - wins)
            value = "%d%%" % round(win_rate * 100)
        elif use_wins:
            sub = "%d sessions  \u00b7  open" % sessions
            value = "\u2014"
        else:
            sub = "%d sessions  \u00b7  %d goals" % (sessions, goals)
            value = "%.1f /s" % rate
        self.create_text(58, h / 2 + 5, text=sub,
                         anchor="w", fill=T.DIM, font=(UI, 7))
        self.create_text(w - 4, h / 2 - 6, text=value, anchor="e",
                         fill=T.ACCENT if (finished or rate) else T.MUTED,
                         font=(MONO, 8, "bold"))
        T.rounded(self, 58, h - 11, w - 4, h - 7, 2,
                  fill=T.SURFACE3, outline="")
        bar = (w - 4 - 58) * self._value
        if bar > 2:
            T.rounded(self, 58, h - 11, 58 + bar, h - 7, 2,
                      fill=color, outline="")


class ProfilePage(tk.Frame):
    """The coach: what the bot actually learned from its sessions."""

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self.header = PageHeader(
            self, "COACH",
            "Every finished session leaves a result the auto pick can use.")
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.badge = T.Pill(self.header.right, app.t("profile.badge"), tone=T.OK)
        self.badge.pack(side="right", pady=(2, 0))

        stats = tk.Frame(self, bg=T.BG)
        stats.grid(row=1, column=0, sticky="ew", padx=gx)
        for index in range(5):
            stats.grid_columnconfigure(index * 2, weight=1, uniform="pstat")
            if index:
                stats.grid_columnconfigure(index * 2 - 1, minsize=T.GAP_CARD)
        self.cards = {}
        for index, (key, label_text) in enumerate((
                ("sessions", "Sessions"), ("won", "Won"), ("goals", "Goals"),
                ("win", "Win rate"), ("time", "Time played"))):
            card = T.StatCard(stats, label_text, "0")
            card.grid(row=0, column=index * 2, sticky="nsew")
            self.cards[key] = card
        stats.bind("<Configure>", lambda e: T.fit_stat_row(self.cards.values()))
        stats.grid_rowconfigure(0, minsize=78, weight=0)

        self.record_note = tk.Label(
            self, text="No finished matches yet \u00b7 early stops are open, not losses",
            bg=T.BG, fg=T.DIM, font=(UI, 7), anchor="w")
        self.record_note.grid(row=2, column=0, sticky="ew", padx=gx, pady=(6, 0))

        body = tk.Frame(self, bg=T.BG)
        self.body = body
        body.grid(row=3, column=0, sticky="nsew", padx=gx, pady=(8, 0))
        body.grid_columnconfigure(0, weight=4, uniform="coach")
        body.grid_columnconfigure(1, weight=6, uniform="coach")
        body.grid_rowconfigure(0, weight=1)

        left_col = tk.Frame(body, bg=T.BG)
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        form = T.Panel(left_col, pad=T.PAD_TIGHT)
        form.pack(fill="x")
        self._title(form.body, "RECENT FORM")
        self.form_note = tk.Label(form.body, text="", bg=T.SURFACE, fg=T.DIM,
                                  font=(UI, 7), anchor="w")
        self.form_note.pack(fill="x", pady=(0, 5))
        self.form = FormStrip(form.body, height=30)
        self.form.pack(fill="x")
        legend = tk.Frame(form.body, bg=T.SURFACE)
        legend.pack(fill="x", pady=(7, 0))
        for text, color in (("win", T.OK), ("loss", T.BAD),
                            ("open", T.SURFACE3)):
            dot = tk.Canvas(legend, width=8, height=8, bg=T.SURFACE,
                            highlightthickness=0)
            dot.pack(side="left")
            T.rounded(dot, 1, 1, 7, 7, 2, fill=color, outline="")
            tk.Label(legend, text=text, bg=T.SURFACE, fg=T.DIM,
                     font=(UI, 7)).pack(side="left", padx=(4, 10))
        tk.Label(legend, text="last 25", bg=T.SURFACE, fg=T.DIM,
                 font=(UI, 7)).pack(side="right")

        best = T.Panel(left_col, pad=T.PAD_TIGHT)
        best.pack(fill="x", pady=(8, 0))
        self._title(best.body, "BEST BRAWLER")
        row = tk.Frame(best.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(3, 0))
        self.best_tile = tk.Canvas(row, width=46, height=46, bg=T.SURFACE,
                                   highlightthickness=0)
        self.best_tile.pack(side="left")
        names = tk.Frame(row, bg=T.SURFACE)
        names.pack(side="left", padx=(10, 0), fill="x", expand=True)
        self.best_name = tk.Label(names, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                                  font=(UI, 13, "bold"), anchor="w")
        self.best_name.pack(anchor="w")
        self.best_role = tk.Label(names, text="waiting for two sessions",
                                  bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
        self.best_role.pack(anchor="w")
        self.best_rate = tk.Label(row, text="\u2014", bg=T.SURFACE, fg=T.ACCENT,
                                  font=(MONO, 18, "bold"), anchor="e")
        self.best_rate.pack(side="right")

        edge = self.edge_panel = T.Panel(left_col, pad=T.PAD_TIGHT)
        edge.pack(fill="both", expand=True, pady=(8, 0))
        self._title(edge.body, "THE EDGE")
        self.form_panel = form
        self.best_panel = best
        self._edge_state = "full"
        self._edge_copy_shown = True
        self.edge_copy = T.label(
            edge.body,
            "A brawler above its mode's win rate breaks close auto-pick calls "
            "and tunes risk. Open sessions use goals instead.",
            size=8, fg=T.MUTED, wraplength=280)
        self.edge_copy.pack(anchor="w", pady=(1, 6))
        self.edge_rows = []
        for label_text, value_text in (("Sample", "2 sessions"),
                                       ("Ranking", "+6% cap"),
                                       ("Risk", "\u00b18%"),
                                       ("Pinned", "always wins")):
            line = tk.Frame(edge.body, bg=T.SURFACE)
            line.pack(fill="x", pady=2)
            self.edge_rows.append(line)
            T.label(line, label_text, size=7, fg=T.DIM).pack(side="left")
            T.label(line, value_text, size=8, fg=T.TEXT).pack(side="right")

        coach = T.Panel(body, pad=T.PAD_TIGHT)
        coach.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self._title(coach.body, "WHAT EACH BRAWLER HAS LEARNED")
        self.coach_note = tk.Label(
            coach.body,
            text="Win rate once a match finishes; goals until then. The edge "
                 "breaks close calls and nudges risk.",
            bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
        self.coach_note.pack(fill="x", pady=(0, 6))
        # Wrapped to the panel: at 150% the sentence was 13 px too wide for
        # the coach column and Tk cut it mid-word.
        self.coach_note.bind("<Configure>", lambda e: self.coach_note.configure(
            wraplength=max(200, e.width - 2)))
        self.rows = []
        for _ in range(6):
            self.rows.append(CoachRow(coach.body, height=38))
        # Six empty rows are not a page: the grid stays hidden until it has
        # something to say, and the empty block takes its place.
        self.empty = EmptyState(
            coach.body, "profile", app.t("empty.coach.title"),
            app.t("empty.coach.hint"), bg=T.SURFACE,
            action=app.t("empty.start"), command=self.app.start)
        self._rows_shown = False
        self.coach_foot = tk.Label(coach.body, text="", bg=T.SURFACE, fg=T.DIM,
                                   font=(UI, T.EYEBROW), anchor="w")
        self.coach_foot.pack(side="bottom", fill="x", pady=(4, 0))
        edge.fit()
        self._edge_full_req = edge.body.winfo_reqheight() + 2 * edge.pad
        # Bound only once everything it measures exists: edge.fit() runs an
        # idle pass, and a Configure delivered there must not find half a page.
        left_col.bind("<Configure>", self._fit_edge)
        for panel in (form, best, coach):
            panel.fit()

        note = tk.Label(self, text="Sandbox only \u00b7 W/L from simulated matches \u00b7 "
                                    "the coach never touches the game lobby",
                        bg=T.BG, fg=T.DIM, font=(UI, 7), anchor="w")
        note.grid(row=4, column=0, sticky="ew", padx=gx, pady=(6, pad))

    def _fit_edge(self, event):
        """The edge keeps its numbers: the paragraph goes first, then the panel."""
        fixed = (self.form_panel.winfo_reqheight() + 8
                 + self.best_panel.winfo_reqheight() + 8)
        copy_h = self.edge_copy.winfo_reqheight() + 7
        if event.height >= fixed + self._edge_full_req:
            state = "full"
        elif event.height >= fixed + self._edge_full_req - copy_h:
            state = "light"
        else:
            state = "hidden"
        if state == self._edge_state:
            return
        self._edge_state = state
        if state == "hidden":
            self.edge_panel.pack_forget()
            # The flag tracks the packed copy, not the last visible state:
            # a hidden panel must not claim its prose is on screen.
            if self._edge_copy_shown:
                self._edge_copy_shown = False
                self.edge_copy.pack_forget()
            return
        if not self.edge_panel.winfo_ismapped():
            self.edge_panel.pack(fill="both", expand=True, pady=(8, 0))
        want_copy = state == "full"
        if want_copy != self._edge_copy_shown:
            self._edge_copy_shown = want_copy
            if want_copy:
                self.edge_copy.pack(anchor="w", pady=(1, 6),
                                    before=self.edge_rows[0])
            else:
                self.edge_copy.pack_forget()
            self.edge_panel.fit()

    @staticmethod
    def _title(parent, text):
        T.label(parent, text, size=T.EYEBROW, weight="bold", fg=T.DIM).pack(
            anchor="w", pady=(0, 3))

    def _show_rows(self, show: bool):
        if show == self._rows_shown:
            return
        self._rows_shown = show
        for row_widget in self.rows:
            if show:
                row_widget.pack(fill="x", pady=(0, 4))
            else:
                row_widget.pack_forget()

    def on_show(self):
        self.refresh()

    def refresh(self):
        summary = self.app.learning.summary()
        sessions = summary["sessions"]
        goals = summary["goals"]
        finished = summary["finished"]
        wins = summary["wins"]
        losses = summary["losses"]
        win_rate = summary["win_rate"]
        seconds = summary["seconds"]
        self.cards["sessions"].set(fmt_count(sessions))
        self.cards["won"].set(fmt_count(wins))
        self.cards["goals"].set(fmt_count(goals))
        self.cards["win"].set("%d%%" % round(win_rate * 100) if finished else "\u2014")
        self.cards["time"].set(fmt_duration(seconds))
        T.fit_stat_row(self.cards.values())
        if finished:
            parts = [self.app.t("profile.record", finished=finished,
                                 wins=wins, losses=losses)]
            streak = summary["streak"]
            if streak:
                parts.append(self.app.t("profile.streak", n=streak))
            self.record_note.configure(text="  \u00b7  ".join(parts))
        else:
            self.record_note.configure(text=self.app.t("profile.open"))
        self.form_note.configure(
            text="No sessions yet" if not sessions
            else "%d session%s%s \u00b7 newest first" % (
                sessions, "" if sessions == 1 else "s",
                " \u00b7 %d-%d" % (wins, losses) if finished else ""))
        self.form.set_items(summary["recent"])

        best = summary["best"]
        brawler = BY_ID.get(best["id"]) if best else None
        if best is None or brawler is None:
            self.best_name.configure(text="\u2014")
            self.best_role.configure(text="waiting for two sessions")
            self.best_rate.configure(text="\u2014", fg=T.MUTED)
            self._draw_best_tile(None)
        else:
            color = ROLE_COLOR.get(brawler.role, T.ACCENT)
            self.best_name.configure(text=brawler.name)
            role_text = local_role(self.app, brawler.role)
            if best["finished"] >= 2:
                self.best_role.configure(
                    text=self.app.t("profile.best_record", role=role_text,
                                     wins=best["wins"], losses=best["losses"],
                                     n=best["finished"]))
                self.best_rate.configure(text="%d%%" % round(best["win_rate"] * 100),
                                         fg=color)
            else:
                self.best_role.configure(
                    text=self.app.t("profile.best_goals", role=role_text,
                                     goals=best["goals"],
                                     n=best["sessions"]))
                self.best_rate.configure(text="%.1f /s" % best["rate"], fg=color)
            self._draw_best_tile(brawler)

        rows = summary["brawlers"][:6]
        use_wins = finished > 0
        if use_wins:
            top_metric = max((row["win_rate"] for row in rows
                              if row["finished"]), default=0.0) or 1.0
        else:
            top_metric = max((row["rate"] for row in rows), default=0.0) or 1.0
        for index, widget in enumerate(self.rows):
            if index >= len(rows):
                widget.clear()
                continue
            row = rows[index]
            brawler = BY_ID.get(row["id"])
            if brawler is None:
                widget.clear()
                continue
            if use_wins:
                fraction = (row["win_rate"] / top_metric
                            if row["finished"] else 0.0)
            else:
                fraction = row["rate"] / top_metric
            widget.set(index + 1, brawler, row["sessions"], row["goals"],
                       row["wins"], row["finished"], row["rate"],
                       row["win_rate"], fraction, use_wins)
        if rows:
            self.empty.pack_forget()
            self._show_rows(True)
            self.coach_foot.configure(
                text="%d brawler%s with data \u00b7 top 6 by %s"
                     % (len(summary["brawlers"]),
                        "" if len(summary["brawlers"]) == 1 else "s",
                        "win rate" if use_wins else "goals per session"))
        else:
            self._show_rows(False)
            self.empty.pack(fill="x", pady=(6, 0))
            self.coach_foot.configure(text="")

    def _draw_best_tile(self, brawler):
        self.best_tile.delete("all")
        if brawler is None:
            T.rounded(self.best_tile, 0.5, 0.5, 45.5, 45.5, 10,
                      fill=T.SURFACE2, outline=T.LINE_SOFT)
            return
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        T.rounded(self.best_tile, 0.5, 0.5, 45.5, 45.5, 10,
                  fill=T.mix(T.SURFACE2, color, 0.22),
                  outline=T.mix(T.LINE, color, 0.35))
        photo = self.app.portrait(brawler.id, 38)
        if photo is not None:
            self.best_tile.create_image(23, 23, image=photo)
            self._best_photo = photo
        else:
            self.best_tile.create_text(23, 23, text=brawler.initials, fill=color,
                                       font=(UI, 14, "bold"))


def save_error_text(app) -> str:
    """The failed writes currently being reported, ready for one line."""
    learning = getattr(app, "learning", None)
    errors = [error for error in (resources.LAST_SAVE_ERROR,
                                  getattr(learning, "last_save_error", None))
              if error]
    return " | ".join(errors)


class SettingsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1, uniform="set")
        self.grid_columnconfigure(1, weight=1, uniform="set")
        self.grid_rowconfigure(0, weight=1)

        left = self.left = tk.Frame(self, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(gx, 6), pady=(pad, pad))
        right = self.right = tk.Frame(self, bg=T.BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, gx), pady=(pad, pad))

        session = T.Panel(left, pad=12)
        session.pack(fill="x")
        self._title(session.body, "SESSION")
        self.record = SettingRow(session.body, "Record every session",
                                 "JSONL in the data folder")
        self.record.attach(T.Toggle(self.record, app.recording, app.set_recording))
        self.next_row = SettingRow(session.body, "Auto next match",
                                   "A new sandbox match starts after a result")
        self.next_row.attach(T.Toggle(self.next_row, app.auto_next, app.set_auto_next))
        self.brawler_row = SettingRow(session.body, "Brawler", "Auto pick")
        self.brawler_row.attach(T.Button(self.brawler_row, "Change",
                                         lambda: app.show_page("brawlers"),
                                         variant="ghost", width=78, height=28,
                                         font_size=8, bg=T.SURFACE))
        self.mode_row = SettingRow(session.body, "Default mode", "")
        self.mode_row.attach(T.Button(self.mode_row, "Change",
                                      lambda: app.show_page("queue"),
                                      variant="ghost", width=78, height=28,
                                      font_size=8, bg=T.SURFACE))
        self.playstyle_row = SettingRow(session.body, "Active playstyle", "")
        self.playstyle_row.attach(T.Button(self.playstyle_row, "Change",
                                           lambda: app.show_page("playstyles"),
                                           variant="ghost", width=78, height=28,
                                           font_size=8, bg=T.SURFACE))

        playstyle = T.Panel(left, pad=12)
        playstyle.pack(fill="x", pady=(8, 0))
        self._title(playstyle.body, "PLAY FILE")
        self.play_name = tk.Label(playstyle.body, text="", bg=T.SURFACE, fg=T.TEXT,
                                  font=(UI, 11, "bold"), anchor="w")
        self.play_name.pack(anchor="w")
        self.play_desc = T.label(playstyle.body, "", size=8, fg=T.MUTED,
                                 wraplength=410)
        self.play_desc.pack(anchor="w", pady=(2, 0))
        self._play_desc_text = ""
        playstyle.body.bind("<Configure>", lambda e: self._fit_play_desc(e.width))
        T.label(playstyle.body, "Sandboxed: no imports, no files, no network. Loaded "
                               "once at session start.", size=7, fg=T.DIM).pack(
            anchor="w", pady=(6, 0))
        play_row = tk.Frame(playstyle.body, bg=T.SURFACE)
        play_row.pack(fill="x", pady=(10, 0))
        T.Button(play_row, "Open folder", app.open_playstyles, variant="ghost",
                 width=106, height=28, font_size=8, icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(play_row, "Change", lambda: app.show_page("playstyles"),
                 variant="quiet", width=80, height=28, font_size=8,
                 bg=T.SURFACE).pack(side="left", padx=(6, 0))

        shortcuts = T.Panel(left, pad=12)
        shortcuts.pack(fill="x", pady=(8, 0))
        self._title(shortcuts.body, "SHORTCUTS")
        for keys, action in (("Space / P", "start-stop / pause-resume"),
                             ("Ctrl K", "commands, pages and every mode"),
                             ("Esc", "close the command palette")):
            row = tk.Frame(shortcuts.body, bg=T.SURFACE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=keys, bg=T.SURFACE2, fg=T.MUTED,
                     font=(MONO, 7), padx=7, pady=2).pack(side="left")
            T.label(row, action, size=8, fg=T.MUTED).pack(side="left", padx=(10, 0))

        # Language is a strip, not a card: three buttons and the restart they
        # need. At the 700 px minimum the right column has no room for another
        # panel, and a page that has to scroll is not a settings page.
        lang = tk.Frame(right, bg=T.BG)
        lang.pack(fill="x", pady=(0, 8))
        lang_top = tk.Frame(lang, bg=T.BG)
        lang_top.pack(fill="x")
        T.label(lang_top, self.app.t("settings.language"), size=7,
                weight="bold", fg=T.DIM).pack(side="left")
        self.lang_row = tk.Frame(lang_top, bg=T.BG)
        self.lang_row.pack(side="left", padx=(10, 0))
        T.Button(lang_top, self.app.t("settings.restart"), app.restart_app,
                 variant="ghost", width=96, height=26, font_size=7,
                 bg=T.BG).pack(side="right")
        self.lang_note = T.label(lang, "", size=7, fg=T.DIM)
        self.lang_note.pack(anchor="w", pady=(4, 0))
        self._build_language_buttons()

        engine = T.Panel(right, pad=18)
        engine.pack(fill="x", pady=(4, 0))
        self._title(engine.body, "ENGINE")
        self.engine_rows = {}
        for key, label_text in (("simulator", "Simulator"),
                                ("capture", "Screen capture"),
                                ("detector", "Detector model"),
                                ("device", "Device")):
            row = tk.Frame(engine.body, bg=T.SURFACE)
            row.pack(fill="x", pady=4)
            self.engine_rows[key] = T.label(row, label_text, size=9, fg=T.MUTED)
            self.engine_rows[key].pack(side="left")
            self.engine_rows[key + "_state"] = T.label(row, "\u2014", size=8,
                                                       fg=T.DIM)
            self.engine_rows[key + "_state"].pack(side="right")

        data = T.Panel(right, pad=18)
        data.pack(fill="x", pady=(12, 0))
        self._title(data.body, "DATA")
        self.logs_path = T.label(data.body, logs_dir(), size=8, fg=T.MUTED,
                                 wraplength=400)
        self.logs_path.pack(anchor="w", pady=(2, 0))
        self.persistence = T.label(data.body, "Settings and learning data saved",
                                   size=7, fg=T.DIM, wraplength=380,
                                   justify="left")
        self.persistence.pack(anchor="w", pady=(6, 0))
        row = tk.Frame(data.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(10, 0))
        T.Button(row, "Open logs", app.open_logs, variant="ghost", width=96,
                 height=28, font_size=8, icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(row, "Open data", app.open_data, variant="quiet", width=92,
                 height=28, font_size=8, bg=T.SURFACE).pack(side="left", padx=(6, 0))

        about = T.Panel(right, pad=18)
        about.pack(fill="x", pady=(12, 0))
        self._title(about.body, "ABOUT")
        tk.Label(about.body, text="%s v%s" % (APP_NAME, __version__), bg=T.SURFACE,
                 fg=T.TEXT, font=(UI, 11, "bold"), anchor="w").pack(anchor="w")
        T.label(about.body, "MIT licensed \u00b7 screen only \u00b7 no game files modified",
                size=8, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        self.about_note = T.label(
            about.body,
            "Automating Brawl Stars breaks Supercell's terms and can get the "
            "account banned. Use an account you can lose.",
            size=7, fg=T.DIM, wraplength=400)
        self.about_note.pack(anchor="w", pady=(6, 0))
        # Wrapped to the panel body, not to the label: the label's own width
        # is its text's width, so it would only ever narrow and never expand
        # again after the window grows back.
        self._about_panel = about
        self._about_fit_pending = False
        about.body.bind("<Configure>", lambda e: self._wrap_about(e))

        T.Button(about.body, "GitHub", app.open_repo, variant="quiet", width=84,
                 height=28, font_size=8, icon_name="code",
                 bg=T.SURFACE).pack(anchor="w", pady=(8, 0))

        for panel in (session, playstyle, shortcuts, engine, data, about):
            panel.fit()

        # The right column loses its About panel before that panel is cut:
        # the version and the licence do not need the last 25 pixels.
        self._right_panels = (lang, engine, data, about)
        self._about_shown = True
        right.bind("<Configure>", self._fit_right)

        # Shortcuts are the last panel in the column: on a scaled display
        # they are the part that no longer fits, and a clipped panel is
        # worse than a hidden one.
        self._left_panels = (session, playstyle, shortcuts)
        self._shortcuts_shown = True
        left.bind("<Configure>", self._fit_left)

    def _fit_play_desc(self, width):
        """One line, cut to the panel: the description never wraps."""
        if not self._play_desc_text:
            return
        # The wrap follows the room, so a long line uses the panel's full
        # width instead of stopping at a fixed ceiling.
        room = max(120, width - 4)
        wrap = room + 2
        try:
            current = int(str(self.play_desc.cget("wraplength")))
        except (TypeError, ValueError):
            current = -1
        if current != wrap:
            self.play_desc.configure(wraplength=wrap)
        text = fit(self._play_desc_text, room, 8)
        if text != self.play_desc.cget("text"):
            self.play_desc.configure(text=text)

    def _wrap_about(self, event):
        width = max(200, event.width - 2)
        try:
            current = int(str(self.about_note.cget("wraplength")))
        except (TypeError, ValueError):
            current = -1
        if current == width:
            return
        self.about_note.configure(wraplength=width)
        # A panel fit inside a Configure would re-enter the idle loop that is
        # already delivering this event; defer it to the next idle pass.
        if not self._about_fit_pending:
            self._about_fit_pending = True
            self.after_idle(self._fit_about_panel)

    def _fit_about_panel(self):
        self._about_fit_pending = False
        self._about_panel.fit()

    def _fit_right(self, event):
        need = (sum(panel.winfo_reqheight()
                    for panel in self._right_panels)
                + 8 + 4 + 12 + 12)
        want = event.height >= need
        if want == self._about_shown:
            return
        self._about_shown = want
        if want:
            self._right_panels[3].pack(fill="x", pady=(12, 0))
        else:
            self._right_panels[3].pack_forget()

    def _fit_left(self, event):
        need = sum(panel.winfo_reqheight()
                   for panel in self._left_panels) + 16
        want = event.height >= need
        if want == self._shortcuts_shown:
            return
        self._shortcuts_shown = want
        if want:
            self._left_panels[2].pack(fill="x", pady=(8, 0))
        else:
            self._left_panels[2].pack_forget()

    def _build_language_buttons(self):
        """A segmented control with the saved language lit, not the live one.

        The window keeps its current words until it restarts; showing the
        saved choice is what tells the next launch which one it will speak.
        """
        for child in self.lang_row.winfo_children():
            child.destroy()
        saved = normalise_language(self.app.settings.get("language")
                                   or self.app.language)
        for code in LANGUAGES:
            T.Button(self.lang_row, code.upper(),
                     lambda c=code: self.app.set_language(c),
                     variant="primary" if code == saved else "quiet",
                     width=44, height=26, font_size=7, bg=T.BG).pack(
                side="left", padx=(0, 5))
        self.lang_note.configure(
            text="%s  \u00b7  %s" % (LANGUAGES[saved],
                                     self.app.t("settings.language_hint")))

    def refresh_language(self):
        self._build_language_buttons()

    @staticmethod
    def _title(parent, text):
        T.label(parent, text, size=7, weight="bold", fg=T.DIM).pack(anchor="w",
                                                                    pady=(0, 4))

    def on_show(self):
        mode = get(self.app.mode_id)
        self.mode_row.set("%s \u00b7 %s" % (mode.name, mode.team))
        self.playstyle_row.set(os.path.basename(self.app.playstyle_file))
        try:
            meta, _code = read_meta(self.app.playstyle_file)
        except OSError:
            meta = {}
        self.play_name.configure(text=str(meta.get("name") or
                                          os.path.basename(self.app.playstyle_file)))
        description = str(meta.get("description") or "No description in the header.")
        self._play_desc_text = description
        self._fit_play_desc(self.play_desc.master.winfo_width())
        self.record.control.set(self.app.recording)
        self.next_row.control.set(self.app.auto_next)
        pick = self.app.pick
        state = ("Pinned" if pick.pinned
                 else ("Auto" if self.app.autopick else "Manual"))
        self.brawler_row.set("%s \u00b7 %s \u00b7 %d%% match"
                             % (state, pick.name, pick.match))
        self.logs_path.configure(text=logs_dir())
        self.refresh_persistence()
        self._build_language_buttons()
        states = engine_status()
        for key, (ok, value) in states.items():
            self.engine_rows[key + "_state"].configure(
                text=value, fg=T.OK if ok else T.DIM)

    def refresh_persistence(self):
        message = save_error_text(self.app)
        if message:
            self.persistence.configure(
                text="Not saved: %s" % message, fg=T.BAD)
        else:
            self.persistence.configure(
                text="Settings and learning data saved", fg=T.DIM)


# ---------------------------------------------------------------- app
class App(tk.Tk):
    def __init__(self, mode_id: str | None = None, *, persist: bool = True,
                 hidden: bool = False, language: str | None = None):
        super().__init__()
        if hidden:
            # Withdraw before the first update: building the shell calls
            # update_idletasks, which would map a visible window for a moment.
            self.withdraw()
        dpi_aware()
        self.title(banner())
        self.geometry("1320x860")
        self.minsize(1120, 700)
        self.configure(bg=T.BG)
        dark_title_bar(self)

        self._persist = persist
        self._noted_save_error = None
        # Widgets ask this before starting an animation loop. Hidden windows
        # (tests, the selftest) stay completely still and deterministic.
        self.animations = not hidden
        self._portraits = {}
        self.settings = load_settings()
        # A forced language is for tests and the selftest; the app reads the
        # saved one. It is fixed for the life of the window: changing it saves
        # the choice and restarts, instead of rebuilding every label in place.
        self.language = normalise_language(
            language if language is not None else self.settings.get("language"))
        override = mode_id is not None
        chosen = mode_id or self.settings.get("mode") or DEFAULT_MODE
        self.mode_id = chosen if chosen in MODES else DEFAULT_MODE
        self.playstyle_file = resolve_playstyle(self.settings.get("playstyle", ""))
        if override and self.mode_id in MODES:
            # A launch override must not play the previous mode's file: the
            # packaged shortcut opens Solo Showdown, so its file has to follow.
            bundled = os.path.abspath(playstyles_dirs()[0])
            if os.path.dirname(os.path.abspath(self.playstyle_file)) == bundled:
                wanted = playstyle_path_for(self.mode_id)
                if wanted:
                    self.playstyle_file = wanted
        self.recording = bool(self.settings.get("record", True))
        self.picker = Picker()
        # With persist off (tests and the selftest) the coach stays empty and
        # writes nothing; the real app loads the saved learning file.
        self.learning = Learning(enabled=self._persist)
        self.auto_next = bool(self.settings.get("auto_next", True))
        self._auto_job = None
        self._failures = 0
        self._watchdogged = False
        # Set when this session was stopped on purpose or by the watchdog.
        # A terminal message that arrives afterwards must not start another.
        self._stop_requested = False
        # A failed session waiting for its retry. Explicit so cancelling the
        # wait never has to read the pill's copy to know what it is cancelling.
        self._retry_pending = False
        self.autopick = bool(self.settings.get("autopick", True))
        self.pinned = str(self.settings.get("pinned") or "") if self.autopick else ""
        if self.pinned not in BY_ID:
            self.pinned = ""
        # Do not keep a pin in the file that the running app is ignoring.
        self.settings["pinned"] = self.pinned
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick,
                                       learning=self.learning)

        self.events: queue.Queue = queue.Queue()
        self.runner: Runner | None = None
        self.session = 0
        self.snaps: list = []
        self.view: dict = {}
        self.trail: list = []
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.goal_at = -10.0
        self.goals = 0
        self.draws = 0
        self.palette_open = False
        self._summarized = False
        self._ui_at = 0.0
        self._pulse_at = 0.0
        self._ticks = 0
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self.paused = False
        self.current_page = None
        self._slide_job = None

        self._build_shell()
        self._build_pages()
        self.show_page("home")
        self._apply_mode(self.mode_id, restart=False, save=not override)
        self.palette = CommandPalette(self)

        icon = asset_path("assets", "icon.png")
        if os.path.exists(icon):
            try:
                self._icon = tk.PhotoImage(file=icon)
                self.iconphoto(True, self._icon)
            except Exception:
                pass

        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<space>", self._space)
        self.bind("<Key-p>", self._pause_key)
        self.bind_all("<Control-k>", lambda e: self.toggle_palette())
        self.bind("<Escape>", lambda e: self.palette_open and self.close_palette())
        self._poll_job = self.after(60, self._poll)
        # No session: 20 Hz is plenty for the idle shell. Starting a match
        # accelerates the next tick to the 60 Hz frame loop on its own.
        self._tick_job = self.after(50, self._tick)

    # ---------- shell ----------
    def _build_shell(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        rail = tk.Frame(self, bg=T.RAIL, width=238)
        rail.grid(row=0, column=0, sticky="ns")
        rail.grid_propagate(False)
        rail.pack_propagate(False)   # its children are packed: keep 238 px
        # The rail, the header and the cards share one edge strength.
        tk.Frame(self, bg=T.EDGE, width=1).grid(row=0, column=0, sticky="nse")

        brand = tk.Frame(rail, bg=T.RAIL)
        brand.pack(fill="x", padx=18, pady=(22, 18))
        mark = tk.Canvas(brand, width=40, height=40, bg=T.RAIL, highlightthickness=0)
        mark.pack(side="left")
        T.rounded(mark, 1, 1, 39, 39, 10, fill=T.ACCENT_TINT, outline=T.LINE)
        markart.draw(mark, 26, 7, 7, color=T.ACCENT)
        names = tk.Frame(brand, bg=T.RAIL)
        names.pack(side="left", padx=(10, 0))
        tk.Label(names, text=APP_NAME, bg=T.RAIL, fg=T.TEXT,
                 font=(UI, 14, "bold"), anchor="w").pack(anchor="w")
        tk.Label(names, text="Brawl Stars \u00b7 sandbox", bg=T.RAIL, fg=T.DIM,
                 font=(UI, 8), anchor="w").pack(anchor="w")

        self.nav = {}
        self._page_icons = dict(NAV)
        for index, (key, icon_name) in enumerate(NAV):
            label_text = self.t("nav." + key)
            if index == NAV_SPLIT:
                T.divider(rail).pack(fill="x", padx=20, pady=(14, 12))
            badge = str(len(MODES)) if key == "queue" else ""
            item = T.NavItem(rail, icon_name, label_text,
                             lambda k=key: self.show_page(k), badge=badge,
                             quiet=index >= NAV_SPLIT,
                             animate=self.animations)
            item.pack(fill="x", padx=10, pady=2)
            self.nav[key] = item

        bottom = tk.Frame(rail, bg=T.RAIL)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 16))
        # A quiet version card, clearly lifted off the rail so it is a card
        # and not a patch of the same colour.
        rail_fill = T.RAISED
        card = T.Panel(bottom, fill=rail_fill, border=None,
                       radius=T.RADIUS_INSET, pad=T.PAD_TIGHT, bg=T.RAIL,
                       height=58)
        card.pack(fill="x")
        inner = card.body
        tiny = tk.Canvas(inner, width=26, height=26, bg=rail_fill,
                         highlightthickness=0)
        tiny.pack(side="left")
        markart.draw(tiny, 26, 0, 0, color=T.ACCENT)
        copy = tk.Frame(inner, bg=rail_fill)
        copy.pack(side="left", padx=(8, 0))
        tk.Label(copy, text="%s v%s" % (APP_NAME, __version__), bg=rail_fill,
                 fg=T.TEXT, font=(UI, 8, "bold"), anchor="w").pack(anchor="w")
        self.rail_state = tk.Label(copy, text="Idle", bg=rail_fill, fg=T.MUTED,
                                   font=(UI, 7), anchor="w")
        self.rail_state.pack(anchor="w")
        self.rail_dot = tk.Canvas(inner, width=12, height=12, bg=rail_fill,
                                  highlightthickness=0)
        self.rail_dot.pack(side="right")
        self.rail_dot.create_oval(3, 3, 9, 9, fill=T.MUTED, outline="",
                                  tags="dot")

        LinkRow(bottom, "code", "Source code", self.open_repo).pack(
            fill="x", pady=(12, 2))
        LinkRow(bottom, "external", "MIT license",
                lambda: self._open("https://opensource.org/license/mit")).pack(
            fill="x")

        main = tk.Frame(self, bg=T.BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        top = tk.Frame(main, bg=T.BG)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        titles = tk.Frame(top, bg=T.BG)
        titles.grid(row=0, column=0, sticky="w", padx=GUTTER_X, pady=(11, 0))
        texts = tk.Frame(titles, bg=T.BG)
        texts.grid(row=0, column=1, sticky="nw")
        self.title_lbl = tk.Label(texts, text="Dashboard", bg=T.BG, fg=T.TEXT,
                                  font=(UI, 17, "bold"), anchor="w")
        self.title_lbl.pack(anchor="w")
        self.sub_lbl = tk.Label(texts, text="", bg=T.BG, fg=T.MUTED,
                                font=(UI, 8), anchor="w")
        self.sub_lbl.pack(anchor="w")
        self.title_rule = TitleRule(texts, self)
        self.title_rule.pack(anchor="w", pady=(3, 0))
        # The page's own mark, in the header: the active nav item and the
        # title now say the same thing with the same tile. The badge is as
        # tall as the title's line and the tile is centred in it, so it
        # tracks the type at any DPI instead of sitting six pixels high.
        badge = tk.Frame(titles, bg=T.BG, width=24,
                         height=self.title_lbl.winfo_reqheight())
        badge.grid(row=0, column=0, sticky="n", padx=(0, 9))
        badge.pack_propagate(False)
        self.page_icon = tk.Canvas(badge, width=24, height=24, bg=T.BG,
                                   highlightthickness=0, bd=0)
        self.page_icon.place(x=0, rely=0.5, anchor="w")
        T.rounded(self.page_icon, 0.5, 0.5, 23.5, 23.5, T.RADIUS_BADGE,
                  fill=T.ACCENT_TINT,
                  outline=T.mix(T.LINE, T.ACCENT, 0.22))
        # A 1 px catch of copper on the straight top: the badge is a small
        # card and gets the same lit edge as every other card.
        self.page_icon.create_line(
            7.5, 1.5, 16.5, 1.5, width=1,
            fill=T.mix(T.ACCENT_TINT, T.ACCENT, 0.32))

        actions = tk.Frame(top, bg=T.BG)
        actions.grid(row=0, column=1, sticky="e", padx=GUTTER_X, pady=(16, 0))
        CommandPill(actions, self.toggle_palette).pack(side="left", padx=(0, 10))
        # The status chip owns its own dot; a second free-floating dot beside it
        # was saying the same thing twice, one accent apart.
        self.status_pill = T.Pill(actions, "Idle", tone=T.MUTED)
        self.status_pill.pack(side="left", padx=(0, 12))
        T.IconButton(actions, "power", self.toggle, size=32).pack(side="left")
        # The header band is closed by a hairline drawn inside the bar's own
        # height, so every page keeps the height the adaptive thresholds
        # count on. It uses the cards' EDGE: the rail, the header and the
        # page are bounded at one strength.
        tk.Frame(top, bg=T.EDGE, height=1).place(
            x=0, rely=1.0, anchor="sw", relwidth=1, height=1)
        self.content = tk.Frame(main, bg=T.BG)
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        if self.animations:
            self.sheen = SheenBar(main, self)
            self.sheen.place(x=0, y=0, relwidth=1, height=2)

    def _build_pages(self):
        self.pages = {
            "home": HomePage(self.content, self),
            "dashboard": DashboardPage(self.content, self),
            "queue": QueuePage(self.content, self),
            "brawlers": BrawlersPage(self.content, self),
            "playstyles": PlaystylesPage(self.content, self),
            "history": HistoryPage(self.content, self),
            "profile": ProfilePage(self.content, self),
            "logs": LogsPage(self.content, self),
            "settings": SettingsPage(self.content, self),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def portrait(self, brawler_id: str, size: int):
        """Cached face for a brawler at one of the shipped sizes."""
        key = (brawler_id, int(size))
        if key not in self._portraits:
            self._portraits[key] = portraits.load(self, brawler_id, int(size))
        return self._portraits[key]

    def t(self, key: str, **fmt):
        """The shell's words in the language this window was opened with."""
        return tr(self.language, key, **fmt)

    def show_page(self, key: str):
        if key not in self.pages:
            return
        page = self.pages[key]
        previous = self.pages.get(self.current_page) if self.current_page else None
        if previous is not None and previous is not page:
            # A transition can be interrupted by another tab press. The old
            # page must go back to a zero margin before it is hidden.
            previous.grid_configure(pady=(0, 0))
            if hasattr(previous, "on_hide"):
                previous.on_hide()
        page.tkraise()
        self.current_page = key
        title = self.t("page.%s.title" % key)
        self.title_lbl.configure(text=title)
        self.sub_lbl.configure(text=self.t("page.%s.sub" % key))
        self.page_icon.delete("glyph")
        before = set(self.page_icon.find_all())
        T.icon(self.page_icon, self._page_icons.get(key, "play"), 12, 12,
               size=14, color=T.ACCENT, width=1.5)
        for item in self.page_icon.find_all():
            if item not in before:
                self.page_icon.addtag_withtag("glyph", item)
        self.title_rule.set_target(T.measure(title, 17, "bold"),
                                   self.animations)
        for name, item in self.nav.items():
            item.set_active(name == key)
        if self.animations:
            self._slide_page(page)
        if hasattr(page, "on_show"):
            page.on_show()

    def _slide_page(self, page):
        if self._slide_job is not None:
            try:
                self.after_cancel(self._slide_job)
            except tk.TclError:
                pass
            self._slide_job = None
        steps = 7

        def step(index):
            self._slide_job = None
            if (not page.winfo_exists()
                    or self.pages.get(self.current_page) is not page):
                return
            page.grid_configure(pady=(max(0, int(10 * (index / float(steps)))), 0))
            if index > 0:
                self._slide_job = self.after(18, step, index - 1)

        page.grid_configure(pady=(10, 0))
        self._slide_job = self.after(18, step, steps)

    # ---------- actions ----------
    def _space(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle()

    def _pause_key(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle_pause()

    def toggle(self):
        if self.runner:
            self.stop()
        else:
            self.start()

    def start(self, *, _auto: bool = False):
        if not _auto:
            self._failures = 0
        if self.runner:
            return
        if self._auto_job:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        if hasattr(self, "session_card"):
            self.session_card.set_pending_next(False)
        mode = get(self.mode_id)
        self.session += 1
        self._summarized = False
        self._watchdogged = False
        self._stop_requested = False
        self._retry_pending = False
        self.paused = False
        self._pause_event = threading.Event()
        self.goals = 0
        self.trail = []
        self.snaps = []
        self.view = {}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.stat_cards[0].set("0")
        self.stat_cards[0].set_label("Frame rate")
        self.stat_cards[1].set("0")
        self.stat_cards[2].set("0")
        self.stat_cards[3].set("0", tone=T.TEXT)
        T.fit_stat_row(self.stat_cards)
        self.stat_cards[0].spark.clear()
        self._sync_home()
        self.session_card.set_goals(0)
        self.session_card.set_clock("0:00", 0.0)
        self.situation_card.set_idle()
        self._refresh_pick()
        self._log("sandbox \u00b7 no device attached, nothing reaches the game", "dim")
        self._log("starting simulator \u00b7 %s" % mode.name, "dim")
        self._log("%s \u00b7 %s \u00b7 %d%% match"
                  % ("pinned pick" if self.pick.pinned
                     else ("manual pick" if self.pick.manual else "auto pick"),
                     self.pick.name, self.pick.match), "ok")
        stop = threading.Event()
        self._stop_event = stop
        risk = self.learning.aggression(self.mode_id, self.pick.id)
        volley = self.learning.cadence_prior(self.mode_id)
        self.runner = Runner(self.mode_id, self.playstyle_file, self.events, stop,
                             record=self.recording, session=self.session,
                             brawler=self.pick.id, pause=self._pause_event,
                             aggression=risk, volley=volley)
        if abs(risk - 1.0) > 1e-6:
            self._log("coach risk \u00d7%.2f for %s" % (risk, self.pick.name), "dim")
        if volley:
            self._log("enemy tempo from earlier matches \u00b7 %.2f s" % volley, "dim")
        self.runner.start()
        self._live_ui(True)

    def _cancel_next(self, message: str | None = None):
        """Cancel the pending timer and leave no stale Retrying state behind."""
        if self._auto_job:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        self.session_card.set_pending_next(False)
        if self._retry_pending:
            self._retry_pending = False
            self._status("Idle", T.MUTED)
            self.session_card.state.configure(text="Ready", fg=T.TEXT)
            self.session_card.badge.set("IDLE", tone=T.MUTED,
                                        fill=T.SURFACE2, border=T.LINE)
        self._failures = 0
        if message:
            self._log(message, "dim")

    def stop(self):
        if not self.runner:
            if self._auto_job:
                self._cancel_next("auto next cancelled")
            return
        self._stop_requested = True
        self._stop_event.set()
        runner = self.runner
        runner.join(timeout=2.0)
        if runner.is_alive():
            # A blocked capture cannot be killed safely from Python. Do not
            # let a second session compete with the old thread for the source.
            self._watchdogged = True
            self._log("engine did not stop; close the app to release it", "err")
            self._status("Stalled", T.BAD, fill=T.mix(T.SURFACE, T.BAD, 0.10),
                         border=T.mix(T.LINE, T.BAD, 0.35))
            self.session_card.state.configure(text="Stalled", fg=T.BAD)
            self.session_card.badge.set("STALL", tone=T.BAD,
                                        fill=T.mix(T.SURFACE, T.BAD, 0.10),
                                        border=T.mix(T.LINE, T.BAD, 0.35))
            self.session_card.start_btn.set_enabled(False)
            self.session_card.stop_btn.set_enabled(False)
            self.session_card.pause_btn.set_enabled(False)
            return
        self.runner = None
        self._failures = 0
        self._watchdogged = False
        self.paused = False
        self._pause_event.clear()
        self._live_ui(False)
        self.live_card.set_live(False)

    def toggle_pause(self):
        """Pause the world, not the app: the clock and the taps stop."""
        if not self.runner:
            return
        self.paused = not self.paused
        if self.paused:
            self._pause_event.set()
            self.session_card.set_paused(True)
            self._status("Paused", T.ACCENT, fill=T.ACCENT_TINT,
                         border=T.mix(T.LINE, T.ACCENT, 0.4))
            self._log("session paused \u00b7 clock holds", "dim")
            # Home mirrors the app, so it has to hear about a pause as well:
            # otherwise its own chip keeps saying the match is running, and a
            # held clock is not a field that is drawing frames.
            self._sync_home()
            self.live_card.set_live(False)
        else:
            self._pause_event.clear()
            if self.runner is not None:
                self.runner.last_progress = time.monotonic()
            self.session_card.set_paused(False)
            self._live_ui(True)
            self._log("session resumed", "dim")

    def _status(self, text, tone, fill=None, border=None, rail=None):
        """One owner for the top status: pill, rail label and rail dot.

        Painting the three from one call means a state cannot show one colour
        in the pill and another in the rail, which is the drift that once left
        a failed session looking retried in one place and failed in the other.
        """
        self.status_pill.set(text, tone=tone,
                             fill=T.SURFACE2 if fill is None else fill,
                             border=T.LINE if border is None else border)
        self.rail_state.configure(text=text, fg=tone if rail is None else rail)
        self.rail_dot.itemconfigure("dot", fill=tone)

    def _live_ui(self, live: bool):
        if not live:
            self.paused = False
            self._pause_event.clear()
        self.session_card.set_live(live)
        if live:
            self._status("Running", T.OK,
                         fill=T.mix(T.SURFACE, T.OK, 0.10),
                         border=T.mix(T.LINE, T.OK, 0.35), rail=T.TEXT)
        else:
            self._status("Idle", T.MUTED)
        self.live_card.set_live(live)
        if not live:
            self.session_card.state.configure(text="Ready")
        self._sync_home()

    def _sync_home(self):
        """The start page mirrors the app; it never decides anything itself."""
        page = getattr(self, "pages", {}).get("home")
        if page is not None:
            page.sync()

    def _apply_mode(self, mode_id, restart=True, save=True):
        self.mode_id = mode_id
        mode = get(mode_id)
        self.session_card.set_mode(mode)
        self._refresh_pick()
        self.session_card.set_playstyle(os.path.basename(self.playstyle_file))
        self.queue_card.refresh()
        if hasattr(self, "pages"):
            self.pages["queue"].refresh()
        if save:
            self.settings["mode"] = mode_id
            self._save()
        if restart and self.runner:
            self.stop()
            self.start()

    def set_mode(self, mode_id):
        """Switch mode and let the mode choose both halves of the auto pick.

        A pin is a choice for the mode it was made in. Carrying it into every
        other mode is how the grid ended up looking pinned everywhere, so a
        mode change clears it and the recommendation takes over. The play file
        follows the mode too, unless the loaded file is a custom one.
        """
        if mode_id not in MODES:
            return
        changed = mode_id != self.mode_id
        followed = False
        if changed and self.pinned:
            self.pinned = ""
            self.settings["pinned"] = ""
            self._log("pin cleared \u00b7 the mode picks now", "dim")
        # Outside `changed`: selecting the mode already active is how a user
        # repairs a stale file. A custom file outside the bundled folder is
        # still theirs and is never replaced.
        bundled = os.path.abspath(playstyles_dirs()[0])
        current_dir = os.path.dirname(os.path.abspath(self.playstyle_file))
        if current_dir == bundled:
            wanted = playstyle_path_for(mode_id)
            if wanted and os.path.abspath(wanted) != os.path.abspath(
                    self.playstyle_file):
                self.playstyle_file = wanted
                self.settings["playstyle"] = os.path.basename(wanted)
                followed = True
        # Re-selecting the active mode is a no-op unless it repaired the file;
        # otherwise it would stop and restart a healthy session for nothing.
        self._apply_mode(mode_id, restart=changed or followed)
        if changed or followed:
            self._log("mode %s \u00b7 %s \u00b7 %s" % (
                get(mode_id).name, self.pick.name,
                os.path.basename(self.playstyle_file)), "ok")
        if self.current_page == "settings":
            self.pages["settings"].on_show()

    def set_playstyle(self, path):
        if not os.path.isfile(path):
            return
        self.playstyle_file = path
        bundled = os.path.dirname(os.path.abspath(path)) == os.path.abspath(
            playstyles_dirs()[0])
        self.settings["playstyle"] = os.path.basename(path) if bundled else path
        self.session_card.set_playstyle(os.path.basename(path))
        self._save()
        self._log("playstyle set to %s" % os.path.basename(path), "ok")
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload()
        if self.current_page == "settings":
            self.pages["settings"].on_show()
        if self.runner:
            self.stop()
            self.start()

    def reload_playstyles(self):
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload()
        self._log("playstyles reloaded", "dim")

    def set_recording(self, value):
        self.recording = bool(value)
        self.settings["record"] = self.recording
        self._save()
        self._log("recording %s" % ("on" if value else "off"), "dim")

    def set_auto_next(self, value):
        """Run the next sandbox match after a result, until the user stops it."""
        self.auto_next = bool(value)
        self.settings["auto_next"] = self.auto_next
        self._save()
        if not self.auto_next and self._auto_job:
            self._cancel_next()
        self._log("auto next %s" % ("on" if value else "off"), "dim")

    def _schedule_next(self, delay_ms: int = AUTO_NEXT_MS, message: str | None = None):
        if self._auto_job:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
        self._auto_job = self.after(delay_ms, self._auto_start)
        if message is None:
            message = "next match in %.1f s \u00b7 auto next" % (delay_ms / 1000.0)
        self._log(message, "dim")

    def _auto_start(self):
        self._auto_job = None
        if not self.auto_next or self.runner:
            return
        self._refresh_pick()
        self.start(_auto=True)

    # ---------- auto pick ----------
    def _refresh_pick(self):
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick,
                                       learning=self.learning)
        if hasattr(self, "session_card"):
            self.session_card.set_brawler(self.pick.name)
        page = getattr(self, "pages", {}).get("brawlers")
        if page is not None:
            page.refresh()
        self._sync_home()

    def _pick_changed(self):
        """One owner for the side effects of changing the pin or the mode."""
        self.settings["autopick"] = self.autopick
        self.settings["pinned"] = self.pinned
        self._save()
        self._refresh_pick()
        if self.current_page == "settings":
            self.pages["settings"].on_show()
        if self.runner:
            self.stop()
            self.start()

    def set_pinned(self, brawler_id):
        """Pin a brawler for every mode; the same one again clears the pin."""
        brawler_id = str(brawler_id or "")
        if brawler_id and brawler_id not in BY_ID:
            return
        if brawler_id and not self.autopick:
            self.autopick = True          # a tap is a deliberate choice
        self.pinned = "" if self.pinned == brawler_id else brawler_id
        self._pick_changed()
        self._log("pin cleared \u00b7 auto picks again" if not self.pinned
                  else "pinned %s \u00b7 %d%% match" % (self.pick.name,
                                                       self.pick.match), "dim")

    def set_autopick(self, value):
        self.autopick = bool(value)
        if not self.autopick:
            self.pinned = ""
        self._log("auto pick %s" % ("on" if value else "off \u00b7 Bull plays"),
                  "dim")
        self._pick_changed()

    def set_language(self, code):
        """Save the next language; the window keeps its current words."""
        code = normalise_language(code)
        self.settings["language"] = code
        self._save()
        self._log("language %s \u00b7 restart to apply" % LANGUAGES[code], "dim")
        page = getattr(self, "pages", {}).get("settings")
        if page is not None and hasattr(page, "refresh_language"):
            page.refresh_language()

    def restart_app(self):
        """Relaunch the frozen app so the saved language is read again."""
        if self.runner:
            self.stop()
        self._save()
        if not getattr(sys, "frozen", False):
            self._log(self.t("settings.restart_dev"), "dim")
            return
        try:
            subprocess.Popen([sys.executable])
        except OSError as exc:
            self._log("could not restart: %s" % exc, "err")
            return
        self.destroy()

    def _save(self):
        if not self._persist:
            return
        save_settings(self.settings)
        self._note_save_errors()

    def _note_save_errors(self):
        """Make a failed save visible outside Settings the moment it happens."""
        page = getattr(self, "pages", {}).get("settings")
        if page is not None:
            page.refresh_persistence()
        message = save_error_text(self)
        if not message:
            self._noted_save_error = None
        elif (message != getattr(self, "_noted_save_error", None)
              and "logs" in getattr(self, "pages", {})):
            self._noted_save_error = message
            self._log("not saved: %s" % message, "err")

    # ---------- data ----------
    def _poll(self):
        try:
            while True:
                msg = self.events.get_nowait()
                if msg.get("session") not in (None, self.session):
                    continue            # the tail of a session we already replaced
                try:
                    self._handle(msg)
                except Exception as exc:  # one bad frame must not stop the app
                    self._log("ui error: %r" % (exc,), "err")
        except queue.Empty:
            pass
        self._poll_job = self.after(50, self._poll)

    def _handle(self, msg):
        kind = msg.get("type")
        if kind == "frame":
            self._frame(msg)
        elif kind == "log":
            self._log(msg.get("text", ""), msg.get("level", "txt"))
        elif kind == "stopped":
            self._finish(msg.get("summary"), msg.get("session"))

    def _frame(self, msg):
        msg["_at"] = time.perf_counter()
        self.snaps.append(msg)
        if len(self.snaps) > 2:
            self.snaps.pop(0)

        self.targets["fps"] = msg["fps"]
        self.targets["frames"] = msg["frames"]
        self.targets["actions"] = msg["actions"]
        self.stat_cards[3].set(msg["errors"],
                               tone=T.BAD if msg["errors"] else T.TEXT)
        T.fit_stat_row(self.stat_cards)
        self.stat_cards[0].push(msg["fps"])
        self.live_card.set_live(not self.paused)
        self.session_card.set_goals(msg.get("goals", 0))
        clock = msg.get("clock")
        span = msg.get("match_len") or 150.0
        if clock is not None:
            self.session_card.set_clock(fmt_time(clock), 1.0 - clock / span)
        else:
            self.session_card.set_clock(fmt_time(msg.get("uptime")), 0.0)
        clock_note = "of %s" % fmt_time(span) if clock is not None else "session"
        self.session_card.clock_note.configure(text=clock_note)

        now = time.perf_counter()
        if now - self._ui_at >= 0.05:
            self._ui_at = now
            self.situation_card.update_from(msg)

        goals = msg.get("goals", 0)
        if goals != self.goals:
            if goals > self.goals:
                self.goal_at = now
                self._log("goal \u00b7 %d" % goals, "ok")
            self.goals = goals

        ball = msg.get("ball")
        if not ball:
            self.trail = []
        else:
            jump = 0.0
            if self.trail:
                jump = abs(ball[0] - self.trail[-1][0]) + abs(ball[1] - self.trail[-1][1])
            if jump > 120:
                self.trail = [ball]
            elif not self.trail or jump > 10:
                self.trail.append(ball)
                if len(self.trail) > 6:
                    self.trail.pop(0)

    def _finish(self, summary, session=None):
        if session is not None and session != self.session:
            return
        if self._summarized:
            # Never touch the card twice for one terminal message: the second
            # pass would wipe a result that is already on screen.
            return
        if self._watchdogged:
            # The watchdog already declared this session stalled. A late
            # summary from a blocked source is not a result we trust.
            return
        self.runner = None
        self._watchdogged = False
        self._live_ui(False)
        self.session_card.state.configure(text="Ready")
        if not summary:
            self._log("session ended", "dim")
            return
        self._summarized = True
        failed = bool(summary.get("failed"))
        frames = summary.get("frames", 0)
        actions = summary.get("actions", 0)
        goals = summary.get("goals", 0)
        avg = summary.get("avg_fps", 0.0)
        # `0.0` active is a real value: a session paused before its first
        # step must not fall back to wall time and teach the coach.
        active = summary.get("active")
        if active is None:
            active = summary.get("uptime") or 0.0
        ended = bool(summary.get("ended", summary.get("finished")))
        result = summary.get("result")
        if result not in ("win", "loss", "open"):
            result = ("win" if summary.get("won")
                      else ("loss" if summary.get("finished") else "open"))
        if failed:
            # A crash after the detector decided a result is not a victory.
            # It is an open, failed session, and the coach must not learn it.
            result = "open"
            ended = False
        if self._stop_requested and not ended:
            # A manual Stop forbids a retry. An open/failed late message is
            # stale UI noise; a decided win or loss below is still recorded.
            return
        finished = result in ("win", "loss")
        won = result == "win"
        self.stat_cards[0].set("%d" % round(avg))
        self.stat_cards[0].set_label("Avg fps")
        self.stat_cards[1].set(fmt_count(frames))
        self.stat_cards[2].set(fmt_count(actions))
        T.fit_stat_row(self.stat_cards)
        label = {"win": "match won", "loss": "match lost",
                 "open": "match open" if ended else "session open"}[result]
        self._log("summary \u00b7 %s \u00b7 %d goal%s \u00b7 %s frames \u00b7 "
                  "%s actions \u00b7 %d avg fps"
                  % (label, goals, "" if goals == 1 else "s",
                     fmt_count(frames), fmt_count(actions), round(avg)), "ok")
        if failed:
            self._failures += 1
        else:
            self._failures = 0
        retry = bool(failed and self._persist and self.auto_next
                     and self._failures < MAX_SESSION_FAILURES)
        if failed and not retry and self._persist and self.auto_next:
            self._log("auto next stopped after %d engine failure%s"
                      % (self._failures, "" if self._failures == 1 else "s"),
                      "err")
        pending = bool(retry or (not failed and ended and self._persist
                                 and self.auto_next))
        if self._stop_requested:
            pending = False
        self.session_card.set_result(result, ended=ended, pending=pending,
                                     failed=failed)
        if failed:
            if pending:
                self._status("Retry", T.ACCENT, fill=T.ACCENT_TINT,
                             border=T.mix(T.LINE, T.ACCENT, 0.4))
            else:
                self._status("Failed", T.BAD,
                             fill=T.mix(T.SURFACE, T.BAD, 0.10),
                             border=T.mix(T.LINE, T.BAD, 0.35))
        elif ended and result == "open":
            self._status("Open", T.MUTED)
        elif finished:
            color = T.OK if won else T.BAD
            self._status("Won" if won else "Lost", color,
                         fill=T.mix(T.SURFACE, color, 0.10),
                         border=T.mix(T.LINE, color, 0.35))
        # Only a failed session is waiting to be retried; the wait is a fact
        # of this session, not something a button reads off the pill.
        self._retry_pending = bool(failed and pending)
        if self.current_page == "history":
            self.pages["history"].on_show()
        if self._persist and not failed:
            # Keep the enemy rhythm this mode showed: the next session starts
            # knowing it instead of learning it again from zero.
            self.learning.note_cadence(summary.get("mode") or self.mode_id,
                                       summary.get("volley"))
        if self._persist and not failed and self.learning.record(
                summary.get("mode") or self.mode_id,
                summary.get("brawler") or self.pick.id,
                goals, active, frames, actions,
                finished=finished, won=won):
            self._log("coach \u00b7 learned from %d goal%s \u00b7 %s"
                      % (goals, "" if goals == 1 else "s",
                         summary.get("brawler") or self.pick.name), "dim")
            self._refresh_pick()
            if self.current_page == "profile":
                self.pages["profile"].refresh()
        if self._persist:
            self._note_save_errors()
        if pending and not self.runner:
            if failed:
                self._schedule_next(
                    RETRY_NEXT_MS,
                    "engine retry %d/%d in %.1f s"
                    % (self._failures, MAX_SESSION_FAILURES,
                       RETRY_NEXT_MS / 1000.0))
            else:
                self._schedule_next()

    # ---------- animation ----------
    def _visible(self) -> bool:
        """The window can actually show a frame (not iconic or withdrawn)."""
        try:
            return self.state() != "iconic" and bool(self.winfo_viewable())
        except tk.TclError:
            return False

    def _tick(self):
        # Frozen when no session runs: the last drawn frame stays on screen.
        # One bad frame must not stop the animation for the rest of the run.
        try:
            self._ticks += 1
            if self._stalled():
                self._watchdog()
            visible = self._visible()
            if self.runner and self.snaps:
                self._ease_view(self.snaps[-1])
                if self.current_page == "dashboard" and visible:
                    alpha = max(0.0, 1.0 - (time.perf_counter() - self.goal_at) / 1.4)
                    self.pitch.set_view(self.view or None, list(self.trail), alpha)
                    self.draws += 1
                    self._ease_stats()
                    if self._ticks % 2 == 0:
                        self.situation_card.radar.rotate(0.09)
                if time.perf_counter() - self._pulse_at > 0.08:
                    self._pulse_at = time.perf_counter()
                    self._pulse()
        finally:
            # A live match only needs 60 Hz when its field is on screen. On
            # Home the engine keeps running, but repainting a hidden pitch is
            # wasted work and made the whole app feel heavy.
            fast = (self.runner is not None and self.current_page == "dashboard"
                    and visible)
            self._tick_job = self.after(16 if fast else 50, self._tick)

    def _stalled(self) -> bool:
        """A stall is a live thread that stopped producing frames.

        A finished thread is not stalled: its summary is already queued and
        the poll will paint the real result. Asking `is_alive()` keeps a slow
        moment of Tk from turning a match that was already decided into a
        fake stall that throws the result away.
        """
        runner = self.runner
        if not runner or self._watchdogged or self.paused:
            return False
        gap = time.monotonic() - getattr(runner, "last_progress", 0.0)
        if gap < STALL_SECONDS:
            return False
        return bool(getattr(runner, "is_alive", lambda: True)())

    def _watchdog(self):
        """A source that stops answering must not look like a running match.

        Python cannot safely kill a thread blocked inside a capture call, so
        this stops the retry loop, keeps the Stop button available and tells
        the truth. A real device may need the app restarted.
        """
        if not self.runner or self._watchdogged:
            return
        self._watchdogged = True
        self._stop_event.set()
        self._log("watchdog \u00b7 no frame for %.0f s; session stalled"
                  % STALL_SECONDS, "err")
        self._status("Stalled", T.BAD, fill=T.mix(T.SURFACE, T.BAD, 0.10),
                     border=T.mix(T.LINE, T.BAD, 0.35))
        self.session_card.state.configure(text="Stalled", fg=T.BAD)
        self.session_card.badge.set("STALL", tone=T.BAD,
                                    fill=T.mix(T.SURFACE, T.BAD, 0.10),
                                    border=T.mix(T.LINE, T.BAD, 0.35))
        self.session_card.start_btn.set_enabled(False)
        self.session_card.stop_btn.set_enabled(True)
        self.session_card.pause_btn.set_enabled(False)

    def _ease_view(self, snap):
        """The field's view: positions glide, readings ease, keys are declared.

        A hand-kept list of eased keys silently dropped `stale` once, so the
        keys come from `FIELD_KEYS` and a test walks that tuple: a drop fails
        the suite instead of vanishing from the screen.
        """
        if not self.view:
            self.view = field_view(snap)
            return
        v = self.view
        k = 0.34

        def glide(a, b):
            return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)

        eased = {}
        if snap.get("player"):
            eased["player"] = (glide(v["player"], snap["player"])
                              if v.get("player") else snap["player"])
        else:
            eased["player"] = None
        eased["enemies"] = ease_enemies(v.get("enemies") or [],
                                        snap.get("enemies") or [], k=k)

        ball = snap.get("ball")
        eased["ball"] = glide(v["ball"], ball) if ball and v.get("ball") else ball
        # The ring and the pips glide like the bodies do: a reading that jumps
        # by a tenth of a bar every frame reads as flicker, not as damage.
        for key in ("hp", "ammo", "super"):
            value = snap.get(key)
            old = v.get(key)
            eased[key] = (value if value is None or old is None
                          else old + (value - old) * k)
        v.clear()
        v.update(field_view(snap))
        v.update(eased)
        v["move"] = snap.get("move") or (0.0, 0.0)

    def _ease_stats(self):
        for key, card in (("fps", self.stat_cards[0]), ("frames", self.stat_cards[1]),
                          ("actions", self.stat_cards[2])):
            self.shown[key] += (self.targets[key] - self.shown[key]) * 0.28
            value = int(round(self.shown[key]))
            card.set(fmt_count(value) if key != "fps" else str(value))
        T.fit_stat_row(self.stat_cards)

    def _pulse(self):
        if not self.runner:
            return
        # Breathe the chip's own dot, in its own colour: a paused session must
        # not pulse green just because a thread exists.
        wave = 0.5 + 0.5 * math.sin(time.perf_counter() * 4.0)
        self.status_pill.set_dot_tone(T.mix(self.status_pill.tone, T.TEXT,
                                            0.32 * wave))
        self.status_pill.beat(time.perf_counter())

    # ---------- logging ----------
    def _log(self, text, level="txt"):
        stamp = time.strftime("%H:%M:%S")
        widget = self.pages["logs"].text
        widget.configure(state="normal")
        # The one line of placeholders goes away with the first real line: it
        # is not a record and it must not stay at the top of the session.
        if widget.tag_ranges("hint"):
            widget.delete("hint.first", "hint.last + 1 line")
        widget.insert("end", "%s  %s\n" % (stamp, text), level)
        # An overnight playstyle error can produce thousands of lines. Keep the
        # visible panel bounded; MatchLogger still has the full session on disk.
        lines = int(widget.index("end-1c").split(".", 1)[0])
        if lines > LOG_LINES + LOG_TRIM:
            widget.delete("1.0", "%d.0" % (lines - LOG_LINES + 1))
        widget.see("end")
        widget.configure(state="disabled")

    def clear_log(self):
        widget = self.pages["logs"].text
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")
        self.pages["logs"].placeholder()
        self._noted_save_error = None

    # ---------- folders and links ----------
    def _open(self, path):
        try:
            os.startfile(path)  # noqa: S606 - Explorer for the user's own folder
        except (AttributeError, OSError):
            webbrowser.open(path)

    def open_logs(self):
        self._open(logs_dir())

    def open_session(self, path):
        """Open one recorded session: the file a History row stands for."""
        if not path or not os.path.isfile(path):
            self._log("that session file is gone", "err")
            return
        self._open(path)

    def open_data(self):
        self._open(os.path.dirname(settings_path()))

    def open_playstyles(self):
        self._open(playstyles_dirs()[1])

    def open_repo(self):
        webbrowser.open(REPO_URL)

    # ---------- command palette ----------
    def toggle_palette(self):
        if self.palette_open:
            self.close_palette()
        else:
            self.palette.open()

    def close_palette(self):
        self.palette.close()

    def destroy(self):
        for job in (getattr(self, "_poll_job", None),
                    getattr(self, "_tick_job", None),
                    getattr(self, "_auto_job", None)):
            if job:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        self._auto_job = None
        # Cached Font objects belong to this interpreter; let them finalize
        # before the root goes away (Tcl_AsyncDelete at process exit).
        T.clear_fonts()
        # A Tk image whose __del__ runs after the root is gone calls Tcl from
        # the GC and can abort the interpreter with Tcl_AsyncDelete. Delete it
        # while the interpreter is alive, then detach it from Tk.
        icon = getattr(self, "_icon", None)
        if icon is not None:
            try:
                icon.tk.call("image", "delete", icon.name)
            except Exception:
                pass
            icon.tk = _ORPHAN_IMAGE_TK
            self._icon = None
        super().destroy()

    def _close(self):
        if self.runner:
            self._stop_event.set()
            self.runner.join(timeout=1.5)
        self._save()
        self.destroy()


# ---------------------------------------------------------------- support
def engine_status() -> dict:
    """What the app can actually reach, checked instead of promised."""
    status = {}
    status["simulator"] = (True, "active")
    try:
        import mss  # noqa: F401
        capture = True
    except Exception:
        capture = False
    try:
        from .live import find_tools
        adb = bool(find_tools().adb)
    except Exception:
        adb = False
    if capture:
        status["capture"] = (True, "window" + (" + adb" if adb else "") + " ready")
    else:
        status["capture"] = (False, "mss not installed")
    try:
        import numpy  # noqa: F401
        bars = True
    except Exception:
        bars = False
    models = glob.glob(asset_path("models", "*.onnx"))
    try:
        import onnxruntime  # noqa: F401
        runtime = True
    except Exception:
        runtime = False
    if bars:
        # The live route reads health bars from real frames; no model is
        # needed for that. A model would only add walls and objectives, and
        # the live runner does not build one yet.
        status["detector"] = (True, "live health bars"
                              + (" \u00b7 %d model(s) on disk" % len(models)
                                 if models and runtime else ""))
    else:
        status["detector"] = (True, "built-in sim")
    # The probe runs in the background: a Settings page must not block on adb.
    try:
        from .live import device_status
        status["device"] = device_status()
    except Exception:
        status["device"] = (False, "none \u00b7 sandbox only")
    return status


def list_playstyles() -> list:
    entries = []
    seen = set()
    for folder in playstyles_dirs():
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if not name.endswith(".pyla") or name in seen:
                continue
            path = os.path.join(folder, name)
            try:
                meta, _code = read_meta(path)
                size = os.path.getsize(path)
            except OSError:
                continue
            seen.add(name)
            entries.append({
                "path": path,
                "name": str(meta.get("name") or name[:-5]),
                "description": str(meta.get("description") or ""),
                "author": str(meta.get("author") or "unknown"),
                "date": str(meta.get("date") or ""),
                "size": size,
            })
    return entries


def run_ui(mode_id: str | None = None, background: bool = False) -> int:
    previous = 0
    if background:
        try:
            previous = ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            previous = 0

    app = App(mode_id, hidden=background)
    if background:
        # The window was built withdrawn, so nothing has been on screen yet.
        # Show it minimised without activating, then hand the focus back.
        app.attributes("-alpha", 0.0)
        app.update()
        try:
            hwnd = ctypes.windll.user32.GetParent(app.winfo_id())
            if not hwnd:
                raise OSError("no window frame")
            ctypes.windll.user32.ShowWindow(hwnd, 7)   # SW_SHOWMINNOACTIVE
        except Exception:
            app.deiconify()
            app.iconify()
        app.attributes("-alpha", 1.0)
        if previous:
            try:
                ctypes.windll.user32.SetForegroundWindow(previous)
            except Exception:
                pass
    app.mainloop()
    return 0


# ---------------------------------------------------------------- selftest
def selftest_ui(out_path: str = "ui-selftest.txt") -> int:
    """Build every page headlessly, run a session, write the result."""
    lines = []
    ok = True
    try:
        # The selftest checks the English shell by name, whatever the saved
        # preference is on the machine running it.
        app = App(DEFAULT_MODE, persist=False, hidden=True, language="en")
        # No mapped window here, but the selftest must still exercise the live
        # dashboard cards. This override is local to the smoke test.
        app._visible = lambda: True
        # The selftest is a smoke test of the shell, not of this machine's
        # saved pin: a user who pinned a brawler must not fail the build.
        app.autopick = True
        app.pinned = ""
        app.settings["pinned"] = ""
        app._refresh_pick()
        app.update_idletasks()
        app.update()
        lines.append("requested: %s" % app.geometry().split("+")[0])
        lines.append("pages: %d  (%s)" % (len(app.pages), ", ".join(app.pages)))
        lines.append("nav items: %d" % len(app.nav))
        # Every nav entry must have a page and nothing else: a page the menu
        # cannot reach is not part of the app.
        if len(app.pages) != len(NAV) or len(app.nav) != len(NAV):
            ok = False
            lines.append("FAIL: a page or a nav item is missing")

        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        match, _score, best = app.picker.best("brawl_ball")
        lines.append("brawler cards: %d  pick: %s %d%% match  why: %s"
                     % (len(page.cards), app.pick.name, app.pick.match,
                        app.pick.why))
        if len(page.cards) != len(ROSTER) or app.pick.id != best.id:
            ok = False
            lines.append("FAIL: the brawler grid or the auto pick is not ready")
        app.set_pinned("bull")
        app.update()
        lines.append("pinned: %s  session card: %s"
                     % (app.pick.name, app.session_card.brawler.cget("text")))
        if (not app.pick.pinned or app.pick.id != "bull"
                or app.session_card.brawler.cget("text") != "Bull"):
            ok = False
            lines.append("FAIL: pinning did not reach the pick or the session card")
        app.set_pinned("bull")
        app.update()
        if app.pick.pinned or app.pick.id != best.id:
            ok = False
            lines.append("FAIL: unpinning did not return to the mode's best fit")
        app.show_page("dashboard")
        app.update()

        app.show_page("queue")
        app.update()
        lines.append("queue title: %s  rows: %d"
                     % (app.title_lbl.cget("text"), len(app.pages["queue"].rows)))
        if app.title_lbl.cget("text") != "Queue" or len(app.pages["queue"].rows) != len(MODES):
            ok = False
            lines.append("FAIL: the queue page did not open with one row per mode")
        app.show_page("dashboard")
        app.update()

        # The command palette must filter and run a command.
        app.palette.open()
        app.update()
        app.palette.entry.insert(0, "gem grab")
        app.palette._refresh()
        app.palette._run_selected()
        app.update()
        lines.append("palette mode: %s" % app.mode_id)
        if app.mode_id != "gem_grab" or app.palette_open:
            ok = False
            lines.append("FAIL: the command palette did not select Gem Grab and close")
        app.set_mode("brawl_ball")
        app.update()

        app.start()
        for _ in range(150):
            app.update()
            time.sleep(0.02)
            if app.stat_cards[1].value.cget("text") != "0":
                break
        frames = app.stat_cards[1].value.cget("text")
        lines.append("frames after start: %s" % frames)
        lines.append("session state: %s" % app.session_card.state.cget("text"))
        lines.append("top status: %s" % app.status_pill.text)
        lines.append("situation: objective %s  health %s"
                     % (app.situation_card.big.cget("text"),
                        app.situation_card.meters["health"]._text))
        if frames == "0" or app.session_card.state.cget("text") != "Running":
            ok = False
            lines.append("FAIL: the session did not start")
        lines.append("session brawler: %s" % app.runner.brawler)
        if app.runner.brawler != app.pick.id:
            ok = False
            lines.append("FAIL: the session did not start with the picked brawler")
        if not app.snaps or app.snaps[-1].get("brawler") != app.pick.id:
            ok = False
            lines.append("FAIL: the frame does not carry the picked brawler")
        if app.status_pill.text != "Running":
            ok = False
            lines.append("FAIL: the status pill still says idle")
        if app.situation_card.radar.state.get("player") is None:
            ok = False
            lines.append("FAIL: the radar has no player")

        app.toggle_pause()
        app.update()
        lines.append("pause state: %s  top status: %s"
                     % (app.session_card.state.cget("text"), app.status_pill.text))
        if (not app.paused or not app._pause_event.is_set()
                or app.session_card.state.cget("text") != "Paused"
                or app.status_pill.text != "Paused"):
            ok = False
            lines.append("FAIL: pause did not hold the session")
        app.toggle_pause()
        app.update()
        lines.append("resume state: %s  top status: %s"
                     % (app.session_card.state.cget("text"), app.status_pill.text))
        if (app.paused or app._pause_event.is_set()
                or app.session_card.state.cget("text") != "Running"):
            ok = False
            lines.append("FAIL: resume did not restart the session")

        # The canvas must show one bar per enemy whose health is known, each
        # bar on its own enemy, with a track and a gap above the sprite halo.
        pitch = app.pitch
        live = app.view.get("enemies") or []
        want = [m for m in live if m[2] is not None]
        live_bars = pitch.find_withtag("enemy_hp")
        lines.append("live health bars: %d of %d" % (len(live_bars), len(want)))
        if len(live_bars) != len(want):
            ok = False
            lines.append("FAIL: live health bars do not match the enemies")
        else:
            s, ox, oy = pitch._scale()
            for item, (ex, ey, hp) in zip(live_bars, want, strict=True):
                x1, y1, x2, y2 = pitch.coords(item)
                _track, fill = bar_boxes(ox + ex * s, oy + ey * s, s, hp)
                if (abs(x1 - fill[0]) > 0.01 or abs(y1 - fill[1]) > 0.01
                        or abs(x2 - fill[2]) > 0.01 or abs(y2 - fill[3]) > 0.01):
                    ok = False
                    lines.append("FAIL: a live health bar is not on its enemy")
                if y2 > oy + ey * s - HALO_R:
                    ok = False
                    lines.append("FAIL: a live health bar sits inside the halo")

        s, ox, oy = pitch._scale()
        known = [(400.0, 300.0, 1.0), (700.0, 350.0, 0.5)]
        pitch.set_view({"enemies": known + [(900.0, 500.0, None)]}, [], 0.0)
        pitch.update_idletasks()
        bars = pitch.find_withtag("enemy_hp")
        tracks = pitch.find_withtag("enemy_hp_track")
        lines.append("drawn health bars: %d of 2" % len(bars))
        lines.append("health tracks: %d of 2" % len(tracks))
        if len(bars) != 2 or len(tracks) != 2:
            ok = False
            lines.append("FAIL: an unknown health must not draw a bar")
        else:
            for item, (ex, ey, hp) in zip(bars, known, strict=True):
                x1, y1, x2, y2 = pitch.coords(item)  # exact, bbox rounds out
                cx, cy = ox + ex * s, oy + ey * s
                track, fill = bar_boxes(cx, cy, s, hp)
                if (abs(x1 - fill[0]) > 0.01 or abs(x2 - fill[2]) > 0.01
                        or abs(y1 - fill[1]) > 0.01 or abs(y2 - fill[3]) > 0.01):
                    ok = False
                    lines.append("FAIL: a health bar is not on its enemy")
                if abs((x2 - x1) - (track[2] - track[0]) * hp) > 0.01:
                    ok = False
                    lines.append("FAIL: the fill is not the health fraction")
                if (x2 - x1) < 8.0 or (y2 - y1) < 3.0:
                    ok = False
                    lines.append("FAIL: a health bar is too small to read")
                if y2 > cy - HALO_R:
                    ok = False
                    lines.append("FAIL: a health bar sits inside the halo")

        pitch.set_view({"player": (450.0, 400.0), "teammates": [(520.0, 380.0)],
                        "aim": (600.0, 400.0)}, [], 0.0)
        pitch.update_idletasks()
        mates = len(pitch.find_withtag("mate"))
        aims = len(pitch.find_withtag("aim"))
        lines.append("teammate marks: %d  aim marks: %d" % (mates, aims))
        if mates != 2 or aims < 2:
            ok = False
            lines.append("FAIL: the ally or the aim point is not drawn")

        try:
            pitch.set_view({"enemies": [(500.0, 400.0)]}, [], 0.0)
            pitch.update_idletasks()
            two = len(pitch.find_withtag("enemy_hp"))
            lines.append("two-field mark: %d bars" % two)
            if two:
                ok = False
                lines.append("FAIL: a position-only mark drew a bar")
        except Exception as exc:  # noqa: BLE001 - the selftest reports it
            ok = False
            lines.append("FAIL: a position-only mark crashed: %r" % (exc,))

        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(700.0, 350.0, 0.75), (400.0, 300.0, 0.25)]})
        held = [m[2] for m in app.view["enemies"]]
        lines.append("health after reorder: %s" % held)
        if held != [0.25, 0.75]:
            ok = False
            lines.append("FAIL: health followed the index, not the enemy")

        app.view = {}
        app._ease_view({"player": (450.0, 400.0), "hp": 0.5,
                        "stale": ["hp"]})
        lines.append("held reading reaches the view: %s"
                     % (app.view.get("stale"),))
        if app.view.get("stale") != ["hp"]:
            ok = False
            lines.append("FAIL: the view dropped the held readings")
        app._ease_view({"player": (460.0, 400.0), "hp": 0.4, "stale": []})
        if app.view.get("stale") != []:
            ok = False
            lines.append("FAIL: a fresh frame did not clear the held readings")

        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(404.0, 300.0, 0.25)]})
        rest = app.view["enemies"]
        lines.append("one enemy leaves: %d at x=%.1f"
                     % (len(rest), rest[0][0] if rest else -1.0))
        if len(rest) != 1 or rest[0][2] != 0.25 or rest[0][0] > 402.0:
            ok = False
            lines.append("FAIL: a count change teleported the survivors")

        app.stop()
        app.update()
        lines.append("stop state: %s  top status: %s"
                     % (app.session_card.state.cget("text"), app.status_pill.text))
        if app.session_card.state.cget("text") != "Ready" or app.status_pill.text != "Idle":
            ok = False
            lines.append("FAIL: stopping did not return the app to idle")

        # Pages that read the disk must build with the real folders.
        for page in ("playstyles", "history", "profile", "settings", "logs"):
            app.show_page(page)
            app.update()
        lines.append("playstyle rows: %d" % len(app.pages["playstyles"].rows))
        lines.append("history rows: %d" % len(app.pages["history"].rows))
        lines.append("profile sessions: %s"
                     % app.pages["profile"].cards["sessions"].value.cget("text"))
        lines.append("engine: %s" % {k: v[1] for k, v in engine_status().items()})
        if not app.pages["playstyles"].rows:
            ok = False
            lines.append("FAIL: no playstyle was listed")
        if not app.pages["logs"].text.get("1.0", "end").strip():
            ok = False
            lines.append("FAIL: the session wrote nothing to the log page")

        before = app.draws
        end = time.time() + 0.4
        while time.time() < end:
            app.update()
            time.sleep(0.01)
        lines.append("draws idle: %d (before: %d)" % (app.draws, before))
        if app.draws != before:
            ok = False
            lines.append("FAIL: still redrawing with no session")

        app.destroy()
    except Exception as exc:  # noqa: BLE001 - selftest reports everything
        ok = False
        lines.append("EXCEPTION: %r" % (exc,))
    lines.append("OK" if ok else "FAILED")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0 if ok else 1
