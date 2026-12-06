"""The home's lit stage: the backdrop, the mark, the wordmark and its fit."""
from __future__ import annotations

import math
import tkinter as tk

from . import mark as markart
from . import theme as T
from .ui_tokens import (
    HOME_GAP,
    HOME_STAGE_H,
    HOME_STAGE_TOP,
    HOME_STAGE_W,
)

GLINT_SIZES = (5.0, 2.0)    # the halo's and its core's diameter, in px
GLINT_TONES = (T.ACCENT_HI, T.mix(T.ACCENT_HI, T.TEXT, 0.55))
GLINT_INSET = 3.2           # how far into the hood, along its normal,
                            # the glint rides
GLINT_PERIOD = 16.0         # phase units between passes: about 18 s live
GLINT_SWEEP = 1.2           # phase units a pass takes: about 1.3 s


class Stage(tk.Canvas):
    """A room: one floor, a faint grid and, on Home, two lights.

    Every page sits on one of these. A data page gets the floor and its
    grid; Home also gets a wash and the two lights that put the eye on the
    hero. The rebuild waits for the window to settle (a drag fires a
    Configure every frame), and both rooms are built here, so the two
    stages cannot drift apart.
    """

    GLOW_RINGS = 56      # the steps a light is walked in
    GLOW_RIM = 0.16      # the innermost ring's radius, share of the light's

    def __init__(self, master, *, lights=False):
        super().__init__(master, bg=T.STAGE, highlightthickness=0, bd=0)
        self.lights = bool(lights)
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
        if not self.lights:
            # A data page is not a flat sheet: a quiet horizon under its
            # header gives the page a top edge without putting a light under
            # the numbers. It is painted before the grid, never over it.
            self._horizon(w, h)
        if self.lights:
            # Four-pixel rows: a step of one level looks the same at two as
            # at four, and the room costs half the items.
            for y in range(0, h, 4):
                self.create_rectangle(0, y, w, y + 4, fill=self._wash(y, h),
                                      outline="")
            for cx, cy, radius, color in self._lights(w, h):
                # The light is added to the room, not painted over it: the
                # outer ring is the room's own colour, so the light has no
                # rim, and the strength grows as a square, so the falloff
                # reads as light rather than as a set of discs.
                base = self._wash(cy, h)
                for i in range(self.GLOW_RINGS):
                    t = (i + 1) / float(self.GLOW_RINGS)
                    r = radius * (1.0 - (1.0 - self.GLOW_RIM) * t)
                    self.create_oval(cx - r, cy - r, cx + r, cy + r,
                                     outline="",
                                     fill=T.mix(base, color, 0.13 * t * t))
        self._grid(w, h)

    def _horizon(self, w, h):
        """The page's quiet top light: copper falling into the floor.

        One-pixel rows keep the transition seamless at every width, and the
        light ends at the floor's own colour instead of a hard band. The
        Home's two lights stay the bright version; this is the page's.
        """
        span = max(1, min(132, h // 4))
        top = T.mix(T.STAGE, T.ACCENT, 0.060)
        # 32 bands of four rows at most: one band per level is the same
        # gradient with a quarter of the items, and four rows are still
        # shorter than the eye resolves at a six per cent light.
        band = max(1, span // 32)
        for y in range(0, span, band):
            t = y / float(span)
            self.create_rectangle(0, y, w, min(span, y + band),
                                  fill=T.mix(top, T.STAGE, t ** 0.86),
                                  outline="")

    def _grid(self, w, h):
        """The floor's rule: plain on a page, tinted by the lights on Home."""
        # From 64, not 0: a line on the frame's own edge doubled the page's
        # 1 px contour into a 2 px border nobody asked for.
        if not self.lights:
            # Two weights, not one: the fine rule keeps the page's texture
            # and every fourth line says where the grid is. One uniform
            # lattice read as noise rather than as a measured surface.
            minor = T.mix(T.STAGE, T.LINE, 0.16)
            major = T.mix(T.STAGE, T.LINE, 0.34)
            for x in range(64, w, 64):
                self.create_line(x, 0, x, h,
                                 fill=major if x % 256 == 0 else minor)
            for y in range(64, h, 64):
                self.create_line(0, y, w, y,
                                 fill=major if y % 256 == 0 else minor)
            return
        # A line over a light is a step lighter than the lit floor under it:
        # drawn flat it was 26 levels darker and cut the glow into stripes,
        # and drawn under the light it vanished wherever the light was.
        for x in range(64, w, 64):
            self._lit_rule(True, x, h, w, h)
        for y in range(64, h, 64):
            self._lit_rule(False, y, w, w, h)

    def _lit_rule(self, vertical, at, span, w, h):
        """One grid line, split only where the room's colour really changes."""
        start, colour = 0, None
        for cell in range(0, span, 64):
            end = min(span, cell + 64)
            mid = (cell + end) / 2.0
            here = T.mix(self._room(at, mid, w, h) if vertical
                         else self._room(mid, at, w, h), T.LINE, 0.30)
            if colour is None:
                colour, start = here, cell
            elif here != colour:
                self._rule(vertical, at, start, cell, colour)
                colour, start = here, cell
        if colour is not None:
            self._rule(vertical, at, start, span, colour)

    def _rule(self, vertical, at, a, b, colour):
        if vertical:
            self.create_line(at, a, at, b, fill=colour)
        else:
            self.create_line(a, at, b, at, fill=colour)

    def _lights(self, w, h):
        """The two lights: centre, radius and the colour each one adds."""
        if not self.lights:
            return ()
        spread = (HOME_STAGE_W + HOME_GAP) / 2.0
        return ((w / 2.0 - spread, h * 0.30, min(w, h) * 0.52, T.ACCENT),
                (w / 2.0 + spread, h * 0.76, min(w, h) * 0.44, T.INFO))

    def _room(self, x, y, w, h):
        """The room's colour at a point, as its rings actually paint it."""
        shade = self._wash(y, h)
        for cx, cy, radius, color in self._lights(w, h):
            d = math.hypot(x - cx, y - cy)
            if d >= radius:
                continue
            reach = (1.0 - d / radius) / (1.0 - self.GLOW_RIM)
            step = min(1.0, math.floor(reach * self.GLOW_RINGS) / self.GLOW_RINGS)
            if step > 0:
                shade = T.mix(self._wash(cy, h), color, 0.13 * step * step)
        return shade

    def _wash(self, y, h):
        """The room's colour at a row: near-black at the edges, blue inside."""
        t = y / float(max(1, h))
        return T.mix(T.BG, "#0D1420", 0.55 * (1.0 - abs(t - 0.42)))


class PageBackdrop(Stage):
    """The quiet stage behind a data page: one floor, a faint grid and a horizon.

    The Home's two lights put the eye on the stage and the button; on a page
    of readings they would compete with the numbers, so this one keeps the
    room and leaves the two lights out. It keeps one warm horizon under the
    header, which gives the page a top edge without lighting the readings.
    """

    def __init__(self, master):
        super().__init__(master, lights=False)


class HomeBackdrop(Stage):
    """The stage behind Home: a deep wash, two soft lights and the floor grid.

    The whole scene is static on purpose. Moving two 500 px ovals invalidated
    a huge part of the canvas every frame; the hero and the button carry the
    motion instead, and the page stays smooth on a laptop.

    Each light is mixed into the room's own colour at its centre, not into
    BG: a BG-based ring painted the glow as a darker disc, and its rim read
    as a hard ellipse across the page. The frame is left to the page's
    hairline: four hard bands read as a black border with three stripes, not
    as a room settling into its edges.
    """

    def __init__(self, master):
        super().__init__(master, lights=True)


def inward(a, b):
    """The unit normal from the crest's edge a->b into the hood, its inside."""
    nx, ny = -(b[1] - a[1]), b[0] - a[0]
    length = math.hypot(nx, ny) or 1.0
    return nx / length, ny / length


def crest_point(points, u, inset=0.0):
    """The point `u` along the crest, pushed `inset` into the hood.

    A highlight has to ride *on* the hood's edge, so it is placed along the
    walk's own length rather than by its x: by x alone the light slides off
    the peak. The push is along the crest's normal, not straight down: at
    the shoulders the crest is at 45°, and a vertical push left the halo's
    side on the edge, spilling its gold outside the mark. At a corner the
    normal is the bisector of the two sides, or the light slides down one
    of them and off the peak.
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
            # On a corner, with the float's dust allowed for: a walk that
            # lands a hair onto the next span is still on the vertex, and one
            # side's normal there slid the halo off the peak.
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
    """The largest size at or below `base` whose line fits `room`.

    A font rounds its ascent and descent, so the line does not shrink in
    step with the points: `linespace` measures a size, and the fit is
    checked at the size itself rather than estimated from the base. The
    floor is the smallest legible size: a display scale the stage cannot
    hold stops there instead of shrinking the wordmark to nothing.
    """
    floor = min(floor, base)
    if room <= 0:
        return floor
    size = base
    while size > floor and linespace(size) > room:
        size -= 1
    return size


class HeroStage(tk.Canvas):
    """Animated mark and wordmark: the one piece of theatre in the app."""

    def __init__(self, master, app, bg=None):
        # The stage was a card's picture on SURFACE. Home floats it on the
        # page instead, so a caller names the page's own floor and the
        # square canvas stops reading as a card with unrounded corners.
        bg = T.SURFACE if bg is None else bg
        super().__init__(master, width=HOME_STAGE_W, height=HOME_STAGE_H,
                         bg=bg, highlightthickness=0, bd=0)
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
        markart.draw(self, 52, cx - 26, cy - 26, color=markart.GOLD)
        for item in self.find_all():
            if item not in before:
                self.addtag_withtag("mark", item)
        # The mark is the one thing on the stage that never moves: a badge
        # that never catches the light reads as a sticker. A halo and its
        # core ride the hood's crown from one shoulder to the other, tagged
        # with the mark so they breathe with it, and hidden between passes.
        self._crest = markart.crest(52)
        self._glint = []
        for size in GLINT_SIZES:
            half = size / 2.0
            item = self.create_oval(-half, -half, half, half,
                                    fill=markart.GOLD, outline="",
                                    state="hidden")
            self.addtag_withtag("mark", item)
            self._glint.append(item)
        self._mark_y = cy
        size = 30
        tracking = 1.4
        letters = "VANTA"
        # Display type is set with a hair of tracking, and it has to fit the
        # stage's room: both are settled before the letters are placed.
        room = HOME_STAGE_H - HOME_STAGE_TOP - 2
        size = wordmark_size(
            room, lambda pt: T.font(pt, "bold").metrics("linespace") or 1,
            size)
        widths = [T.measure(ch, size, "bold") for ch in letters]
        x = wordmark_span(cx, widths, tracking)
        y = HOME_STAGE_TOP
        self._letters = []
        for ch, width in zip(letters, widths, strict=True):
            self.create_text(x + 1, y + 1, text=ch, anchor="nw", fill="#05070A",
                             font=T.font(size, "bold"))
            self._letters.append(self.create_text(
                x, y, text=ch, anchor="nw", fill=T.TEXT,
                font=T.font(size, "bold")))
            x += width + tracking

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
        # The mark catches the light once a period and is still again: at
        # the ends of a pass its own gold, so it starts and ends in the
        # hood, and between passes it has no pixel at all.
        cycle = self.phase % GLINT_PERIOD
        on = cycle < GLINT_SWEEP
        for item in self._glint:
            self.itemconfigure(item, state="normal" if on else "hidden")
        if on:
            u = cycle / GLINT_SWEEP
            alpha = math.sin(math.pi * u)
            gx, gy = crest_point(self._crest, u, GLINT_INSET)
            gx += cx - 26.0
            gy += cy - 26.0
            for item, size, tone in zip(self._glint, GLINT_SIZES,
                                        GLINT_TONES, strict=True):
                r = size / 2.0
                self.coords(item, gx - r, gy - r, gx + r, gy + r)
                self.itemconfigure(item, fill=T.mix(markart.GOLD, tone,
                                                    alpha))
