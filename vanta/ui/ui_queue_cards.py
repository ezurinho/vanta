"""The queue card, the mode strip and the weights."""
from __future__ import annotations

import tkinter as tk

from ..core import mapdata
from ..core.modes import MODES, get
from . import theme as T
from .map_sizes import MINI_SIZE
from .ui_map import MapThumb
from .ui_tokens import (
    fit,
)


class ModeMini(tk.Canvas, T.HoverMotion):
    H = 36

    def __init__(self, master, app):
        # The row is two lines of type: at 150% a literal 36 clipped them
        # into each other, so the height and the lines come from the fonts.
        self.name_line = T.font(T.BODY).metrics("linespace")
        self.sub_line = T.font(T.EYEBROW).metrics("linespace")
        self.H = max(self.H, self.name_line + self.sub_line + 2)
        self._top = max(0, (self.H - (self.name_line + self.sub_line)) // 2)
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover_setup()
        self._press_setup(self._click)
        # One 30x30 map, not the old 40x20 landscape tile that could only
        # show a vertical strip of a portrait render.
        self.map_thumb = MapThumb(
            self, app, size=MINI_SIZE, bg=T.SURFACE,
            fill=T.SURFACE2, outline=T.LINE_SOFT, command=self._click)
        self.map_thumb.place(x=8, y=max(0, (self.H - MINI_SIZE) // 2))
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._click, self._draw, radius=7)
        self._draw()

    def _click(self, _event=None):
        if self.mode is not None:
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active: bool):
        self.mode = mode
        self.active = active
        entry = mapdata.default(mode.id) if mode is not None else None
        self.map_thumb.set_map(entry.id if entry is not None else "")
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.mode is None:
            return
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        if self.active:
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.30))
        elif lift > 0.01:
            fill = T.mix(T.SURFACE, T.SURFACE2, lift)
            outline = T.mix(T.LINE_SOFT,
                            T.mix(T.LINE, T.ACCENT, 0.24), lift)
            if self._pressed:
                fill = T.mix(fill, T.BG, 0.18)
                outline = T.mix(outline, T.BG, 0.16)
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8,
                      fill=fill, outline=outline)
        name = fit(self.mode.name, w - 112, T.BODY,
                   "bold" if self.active else "normal")
        name_y = self._top + self.name_line / 2
        self.create_text(44, name_y, text=name, anchor="w",
                         fill=T.TEXT if self.active
                         else T.mix(T.MUTED, T.TEXT, 0.20 * lift),
                         font=T.font(T.BODY, "bold" if self.active else "normal"))
        # The mode card used to end in a technical "Objective 0.7" bar. A
        # player needs the team shape and the win line, not the brain's
        # internal weight. Keep one short sentence and no meter.
        win = self.app.t("mode.%s.win" % self.mode.id)
        self.create_text(44, self._top + self.name_line + self.sub_line / 2,
                         text=fit(win, max(80, w - 64), T.EYEBROW),
                         anchor="w", fill=T.DIM, font=T.font(T.EYEBROW))
        T.draw_ring(self, w, self.H, 7)


class WeightsStrip(tk.Canvas):
    """The mode's four drives as tiny bars: data the brain really reads."""

    def __init__(self, master, app):
        self.app = app
        # One line over its bar, twice: the strip grows with the type
        # instead of pinning the four cells to 48 px.
        self.line = T.font(T.EYEBROW, "bold").metrics("linespace")
        self.cell_h = max(24, self.line + 9)
        self.bar_y = max(15, self.line + 2)
        # width=1: the card's width decides, not the canvas default.
        super().__init__(master, height=2 * self.cell_h, width=1, bg=T.SURFACE,
                         highlightthickness=0, bd=0)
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
        items = tuple((key, self.app.t("weights." + key), color) for key, color
                       in (("objective", T.ACCENT), ("fight", T.BAD),
                           ("defend", T.OK), ("survive", T.INFO)))
        cell_w = w / 2.0
        for index, (key, text, color) in enumerate(items):
            x = (index % 2) * cell_w
            y = (index // 2) * self.cell_h
            value = max(0.0, min(1.0, float(self.weights.get(key, 0.0))))
            self.create_text(x, y, text=text, anchor="nw", fill=T.DIM,
                             font=T.font(T.EYEBROW, "bold"))
            self.create_text(x + cell_w - 14, y, text="%d%%" % round(value * 100),
                             anchor="ne", fill=T.MUTED,
                             font=T.font(T.EYEBROW, face=T.MONO))
            bar = cell_w - 14
            bar_y = y + self.bar_y
            T.rounded(self, x, bar_y, x + bar, bar_y + 4, 2, fill=T.SURFACE3,
                      outline="")
            if value > 0.01:
                T.rounded(self, x, bar_y, x + max(2, bar * value), bar_y + 4, 2,
                          fill=color, outline="")


class QueueCard(T.Panel):
    ROWS = 5

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 8))
        T.card_heading(self.head, app.t("card.queue"), side="left")
        T.Button(self.head, app.t("queue.edit"), lambda: app.show_page("queue"),
                 variant="quiet", width=54, height=T.BUTTON_H_TINY,
                 font_size=T.SMALL, bg=T.SURFACE).pack(side="right")

        self.minis = []
        for _ in range(self.ROWS):
            mini = ModeMini(b, app)
            mini.pack(fill="x")
            self.minis.append(mini)

        self.more = tk.Label(b, text="", bg=T.SURFACE, fg=T.ACCENT,
                             font=T.font(T.EYEBROW, "bold"), anchor="w", cursor="hand2",
                             takefocus=True)
        self.more.pack(side="bottom", fill="x", pady=(6, 0))
        self.more.bind("<Button-1>", lambda e: app.show_page("queue"))
        self.more.bind("<space>", lambda e: app.show_page("queue"))
        self.more.bind("<Return>", lambda e: app.show_page("queue"))
        self.more.bind("<FocusIn>", lambda e: self.more.configure(fg=T.TEXT))
        self.more.bind("<FocusOut>", lambda e: self.more.configure(fg=T.ACCENT))
        self._more_shown = True
        self._slots = self.ROWS

        self.detail = tk.Frame(b, bg=T.SURFACE)
        self.detail_name = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.TEXT,
                                    font=T.font(T.BODY, "bold"), anchor="w")
        self.detail_name.pack(fill="x")
        self.detail_win = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.DIM,
                                   font=T.font(T.EYEBROW), anchor="w", justify="left",
                                   wraplength=290)
        self.detail_win.pack(fill="x", pady=(2, 0))
        self.weights = WeightsStrip(self.detail, app)
        self.weights.pack(fill="x", pady=(8, 0))
        self._detail_shown = False
        self.bind("<Configure>", self._fit_detail)

    def _fit_detail(self, event=None):
        """The note and the last modes only appear when they truly fit."""
        # event.height is the card's; the pack cavity is inside the padding.
        # The note is a name, its line and the four bars: showing it costs
        # two modes, and a strip cut in half explains nothing. So the card
        # gives up the last modes to keep the note whole, and only falls
        # back to the modes when even the shortest list cannot hold it.
        height = self.winfo_height() if event is None else event.height
        body_h = height - 2 * self.pad
        # The note is a sentence on the card's own width: a fixed 290
        # wrap left half of the card empty as soon as the type grew.
        T.rewrap(self.detail_win, self.body.winfo_width() - 2 * self.pad, 120)
        room_for = body_h - self.head.winfo_reqheight() - 8
        row_h = self.minis[0].H
        capacity = max(1, min(self.ROWS, int(room_for // row_h)))
        more = self.more.winfo_reqheight()
        # The footer (its gap and the 10 px that keep it off the bars) and
        # the note under it: what the two pack rows take from the modes.
        # An unmapped detail frame reports a placeholder height, so the cost
        # is the sum of the parts it will show, not its request while hidden.
        note_h = (self.detail_name.winfo_reqheight() + 2
                  + self.detail_win.winfo_reqheight() + 8
                  + self.weights.winfo_reqheight())
        note_cost = more + 6 + note_h + 8
        slots, want_detail = capacity, False
        for candidate in range(capacity, 2, -1):
            room = room_for - candidate * row_h
            if room >= more + 10 and room >= note_cost:
                slots, want_detail = candidate, True
                break
        want_more = room_for - slots * row_h >= more + 10
        if slots != self._slots:
            self._slots = slots
            for mini in self.minis:
                mini.pack_forget()
            for mini in self.minis[:slots]:
                mini.pack(fill="x")
        if want_more != self._more_shown:
            self._more_shown = want_more
            if want_more:
                self.more.pack(side="bottom", fill="x", pady=(6, 0))
            else:
                self.more.pack_forget()
        if want_detail and not self._detail_shown:
            self.detail.pack(side="bottom", fill="x", pady=(8, 0))
            self._detail_shown = True
        elif not want_detail and self._detail_shown:
            self.detail.pack_forget()
            self._detail_shown = False

    def refresh(self):
        active = get(self.app.mode_id)
        order = [active] + [m for m in MODES.values() if m.id != active.id]
        for mini, mode in zip(self.minis, order[:self.ROWS], strict=False):
            mini.set_mode(mode, mode.id == active.id)
        self.detail_name.configure(text=active.name)
        self.detail_win.configure(text=self.app.t(active.win))
        self.weights.set_weights(active.weights)
        rest = len(MODES) - self.ROWS
        self.more.configure(text=self.app.t("queue.more") % max(0, rest))
        # The labels were empty when the first Configure ran; their real
        # height decides how many modes the note can take. Re-run once they
        # have text, or the strip is packed into a box that is too short.
        self.after_idle(self._fit_detail)


