# ruff: noqa: F405
"""The flat charts: meters, sparklines, stat cards, toggle and radar."""
from __future__ import annotations

import math
import tkinter as tk

from . import theme as _theme
from .theme import *  # noqa: F401,F403,F405
from .ui_controls import IconSlot, Panel

_UNSET = object()


class Meter(tk.Frame):
    """Label, value and a thin rounded bar: the VvokAI-style read-out."""

    def __init__(self, master, label_text, *, bg=_UNSET, color=_UNSET, value=0.0,
                 text="", height=5, width=150, show_value=True):
        bg = _theme.SURFACE if bg is _UNSET else bg
        color = _theme.ACCENT if color is _UNSET else color
        super().__init__(master, bg=bg)
        self.color = color
        self.show_value = show_value
        self._value = clamp(value)
        self._text = text
        self.top = tk.Frame(self, bg=bg)
        self.top.pack(fill="x")
        self.name = tk.Label(self.top, text=label_text, bg=bg, fg=_theme.MUTED,
                             font=font(SMALL), anchor="w")
        self.name.pack(side="left")
        self.val = tk.Label(self.top, text=text, bg=bg, fg=_theme.TEXT,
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
        rounded(cv, 0, 1, w, h - 1, (h - 2) / 2, fill=_theme.SURFACE3, outline="")
        fill_w = max(0.0, min(1.0, self._value)) * (w - 2)
        if fill_w >= 2:
            rounded(cv, 1, 1, 1 + fill_w, h - 1, (h - 2) / 2,
                    fill=mix(self.color, _theme.ACCENT_HI, 0.15), outline="")


class Sparkline(tk.Canvas):
    def __init__(self, master, width=214, height=34, *, bg=_UNSET, color=_UNSET):
        bg = _theme.SURFACE if bg is _UNSET else bg
        color = _theme.ACCENT if color is _UNSET else color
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
        self.create_polygon(area, fill=mix(_theme.SURFACE, self.color, 0.14), outline="")
        self.create_line(*pts, fill=self.color, width=1.6, smooth=True)
        self.create_oval(pts[-2] - 2, pts[-1] - 2, pts[-2] + 2, pts[-1] + 2,
                         fill=self.color, outline="")


class StatCard(Panel):
    def __init__(self, master, label_text, value="0", *, spark=False, tone=_UNSET,
                 icon_name=None):
        tone = _theme.TEXT if tone is _UNSET else tone
        # One inset for every summary card: 12 px, the shared tight step.
        super().__init__(master, pad=PAD_TIGHT)
        row = tk.Frame(self.body, bg=_theme.SURFACE)
        row.pack(fill="both", expand=True)
        self.labels = tk.Frame(row, bg=_theme.SURFACE)
        self.labels.pack(side="left")
        labels = self.labels
        head = tk.Frame(labels, bg=_theme.SURFACE)
        head.pack(anchor="w")
        # A metric carries the same tiny mark as the page it belongs to: the
        # four numbers read as four readings, not as four unlabelled columns.
        self.mark = None
        if icon_name:
            self.mark = IconSlot(head, icon_name, size=10, bg=_theme.SURFACE,
                                 color=_theme.MUTED, stroke=1.2)
            self.mark.pack(side="left", padx=(0, 4))
        self._label_text = label_text
        self.caption = tk.Label(head, text=self._label_text, bg=_theme.SURFACE,
                                fg=_theme.MUTED, font=font(SMALL, "bold"), anchor="w",
                                justify="left", wraplength=0)
        self.caption.pack(side="left", anchor="w")
        self._mark_on = self.mark is not None
        # Monospaced on purpose: a counting figure is redrawn every frame,
        # and proportional digits make the number jump sideways as it counts.
        self.value = tk.Label(labels, text=value, bg=_theme.SURFACE, fg=tone,
                              font=font(HERO, "bold", face=MONO), anchor="w")
        self.value.pack(anchor="w", pady=(1, 0))
        self.spark = None
        self._spark_on = False
        if spark:
            self.spark = Sparkline(row, width=60, height=28, bg=_theme.SURFACE)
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
        self._label_text = text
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
    sizes = (HERO, METRIC, LABEL, BODY, SMALL, EYEBROW)
    size = sizes[-1]
    for candidate in sizes:
        if all(measure(text, candidate, "bold", MONO) + 2 <= room
               for text, room in zip(texts, rooms, strict=True)):
            size = candidate
            break
    for card in cards:
        card.set_value_font(size)


class Toggle(tk.Canvas, DipMotion):
    def __init__(self, master, value=False, command=None, *, bg=_UNSET):
        bg = _theme.SURFACE if bg is _UNSET else bg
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
        return _theme.ACCENT_INK if on else _theme.TEXT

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
        track = mix(_theme.SURFACE3, _theme.ACCENT, self._pos * 0.9)
        if self._hover:
            track = mix(track, _theme.TEXT, 0.10)
        if self._down:
            track = mix(track, _theme.BG, 0.20)
        outline = mix(_theme.CONTROL, _theme.ACCENT, 0.40 if self._hover else 0.0)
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

    def __init__(self, master, size=150, *, bg=_UNSET):
        bg = _theme.SURFACE if bg is _UNSET else bg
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
                         fill=mix(_theme.SURFACE, _theme.BG, 0.35), outline="")
        self.create_oval(cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2,
                         outline=mix(_theme.LINE, _theme.TEXT, 0.10))
        for rr in (r, r * 0.66, r * 0.33):
            self.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                             outline=_theme.RADAR_RING, width=1)
        self.create_line(cx - r, cy, cx + r, cy, fill=_theme.LINE_SOFT)
        self.create_line(cx, cy - r, cx, cy + r, fill=_theme.LINE_SOFT)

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
                    fill=mix(_theme.SURFACE, _theme.ACCENT, fade * 0.14), outline="")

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
            self.create_oval(x - 3.4, y - 3.4, x + 3.4, y + 3.4, fill=_theme.BAD,
                             outline="")
        for mate in self.state.get("teammates") or []:
            x, y = place(mate)
            self.create_oval(x - 2.8, y - 2.8, x + 2.8, y + 2.8, fill=_theme.OK,
                             outline="")
        if self.state.get("ball"):
            x, y = place(self.state["ball"])
            self.create_oval(x - 3.0, y - 3.0, x + 3.0, y + 3.0, fill=_theme.TEXT,
                             outline="")
        if self.state.get("objective"):
            x, y = place(self.state["objective"])
            self.create_polygon(x, y - 6, x + 6, y, x, y + 6, x - 6, y,
                                outline=_theme.ACCENT, fill=_theme.ACCENT_TINT, width=1)
            self.create_line(cx, cy, x, y,
                             fill=mix(_theme.SURFACE, _theme.ACCENT, 0.35), dash=(2, 3))

        self.create_oval(cx - 4.5, cy - 4.5, cx + 4.5, cy + 4.5, fill=_theme.ACCENT,
                         outline="")
        self.create_oval(cx - 8.5, cy - 8.5, cx + 8.5, cy + 8.5,
                         outline=mix(_theme.SURFACE, _theme.ACCENT, 0.35))
