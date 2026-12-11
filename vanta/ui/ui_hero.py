"""The home's flat stage: the floor, the mark and the wordmark.

The room is one surface and one quiet rule. The mark and the product name
are drawn once; nothing glows, sweeps or breathes.
"""
from __future__ import annotations

import math
import tkinter as tk

from . import mark as markart
from . import theme as T
from .ui_tokens import (
    HOME_STAGE_H,
    HOME_STAGE_TOP,
    HOME_STAGE_W,
)

GLINT_SIZES = (5.0, 2.0)    # kept for the crest tests; nothing draws them
GLINT_TONES = (T.ACCENT_HI, T.mix(T.ACCENT_HI, T.TEXT, 0.55))
GLINT_INSET = 3.2
GLINT_PERIOD = 16.0
GLINT_SWEEP = 1.2


class Stage(tk.Canvas):
    """A flat room: one floor and a quiet grid.

    Every page sits on one of these. The rebuild waits for the window to
    settle: a drag fires a Configure every frame.
    """

    GRID = 64

    def __init__(self, master, *, lights=False):
        super().__init__(master, bg=T.STAGE, highlightthickness=0, bd=0)
        # Kept for the page classes and their callers: the flat room has no
        # second light, so both kinds of page draw the same grid.
        self.lights = bool(lights)
        self._resize_job = None
        self.bind("<Configure>", self._resize)
        self.bind("<Destroy>", self._stop_resize, add="+")

    def _stop_resize(self, _event=None):
        job, self._resize_job = self._resize_job, None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass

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
        self._grid(w, h)

    def _grid(self, w, h):
        """One 1 px rule every 64 px, a half step above the floor."""
        tone = T.mix(T.STAGE, T.LINE, 0.35)
        for x in range(self.GRID, w, self.GRID):
            self.create_line(x, 0, x, h, fill=tone)
        for y in range(self.GRID, h, self.GRID):
            self.create_line(0, y, w, y, fill=tone)


class PageBackdrop(Stage):
    """The floor behind a data page."""

    def __init__(self, master):
        super().__init__(master, lights=False)


class HomeBackdrop(Stage):
    """The floor behind Home; it is the same room as a data page."""

    def __init__(self, master):
        super().__init__(master, lights=True)


def inward(a, b):
    """The unit normal from the crest's edge a->b into the hood, its inside."""
    nx, ny = -(b[1] - a[1]), b[0] - a[0]
    length = math.hypot(nx, ny) or 1.0
    return nx / length, ny / length


def crest_point(points, u, inset=0.0):
    """The point `u` along the crest, pushed `inset` into the hood.

    Kept with its geometry for the crest tests and the .ico art; the window
    draws no glint along it.
    """
    u = min(1.0, max(0.0, u))
    spans = [(a, b, math.dist(a, b))
             for a, b in zip(points, points[1:], strict=False)]
    want = sum(span for _, _, span in spans) * u
    for index, (a, b, span) in enumerate(spans):
        if want > span and index < len(spans) - 1:
            want -= span
            continue
        t = min(1.0, want / span) if span else 0.0
        px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        if inset:
            normals = [inward(a, b)]
            if index and t <= 1e-9:
                normals.append(inward(*spans[index - 1][:2]))
            if index + 1 < len(spans) and t >= 1.0 - 1e-9:
                normals.append(inward(*spans[index + 1][:2]))
            nx = sum(n[0] for n in normals)
            ny = sum(n[1] for n in normals)
            length = math.hypot(nx, ny) or 1.0
            px += nx / length * inset
            py += ny / length * inset
        return px, py
    return points[-1]


def wordmark_span(cx, widths, tracking):
    """The left edge that centres a tracked wordmark on cx."""
    total = sum(widths) + tracking * max(0, len(widths) - 1)
    return cx - total / 2.0


def wordmark_size(room, linespace, base=30, floor=6):
    """The largest size at or below `base` whose line fits `room`."""
    floor = min(floor, base)
    if room <= 0:
        return floor
    size = base
    while size > floor and linespace(size) > room:
        size -= 1
    return size


class HeroStage(tk.Canvas):
    """The mark and the wordmark, drawn flat on the page."""

    def __init__(self, master, app, bg=None):
        bg = T.STAGE if bg is None else bg
        super().__init__(master, width=HOME_STAGE_W, height=HOME_STAGE_H,
                         bg=bg, highlightthickness=0, bd=0)
        self.app = app
        self.phase = 0.0
        self.live = False
        self._job = None
        self._letters = []
        self._width = 0
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def set_live(self, live):
        """Kept for the shim; the flat stage has no animation."""
        self.live = bool(live)

    def pause(self, _event=None):
        self._stop()

    def resume(self, _event=None):
        """Kept for the shim; nothing is queued."""

    def _stop(self, _event=None):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _draw(self):
        w = max(HOME_STAGE_W, self.winfo_width() or HOME_STAGE_W)
        if self._width == w and self.find_all():
            # A Configure that does not change the width must not repaint:
            # the stage is flat and its items are stable once drawn.
            return
        self._width = w
        self.delete("all")
        cx = w / 2.0
        markart.draw(self, 52, cx - 26, 24, color=markart.GOLD)
        letters = "VANTA"
        tracking = 1.4
        room = HOME_STAGE_H - HOME_STAGE_TOP - 2
        size = wordmark_size(
            room, lambda pt: T.font(pt, "bold").metrics("linespace") or 1,
            30)
        widths = [T.measure(ch, size, "bold") for ch in letters]
        x = wordmark_span(cx, widths, tracking)
        y = HOME_STAGE_TOP
        self._letters = []
        for ch, width in zip(letters, widths, strict=True):
            self._letters.append(self.create_text(
                x, y, text=ch, anchor="nw", fill=T.TEXT,
                font=T.font(size, "bold")))
            x += width + tracking
