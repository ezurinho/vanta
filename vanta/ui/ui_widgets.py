"""The cards, the rows and the pitch: every reading the app draws."""
from __future__ import annotations

import time
import tkinter as tk

from ..core import mapdata
from ..core.brawlers import BY_ID
from . import theme as T
from .map_sizes import MINI_SIZE, ROW_SIZE
from .ui_brawler_cards import BrawlerCard, CoachRow, FormStrip  # noqa: F401
from .ui_card_data import record_numbers  # noqa: F401
from .ui_live_cards import LiveCard, LiveStatsCard, SituationCard  # noqa: F401
from .ui_map import MapThumb  # noqa: F401
from .ui_pitch import _ORPHAN_IMAGE_TK, Pitch, _OrphanImageTk  # noqa: F401
from .ui_queue_cards import ModeMini, QueueCard, WeightsStrip  # noqa: F401
from .ui_session_card import SessionCard  # noqa: F401
from .ui_tokens import (  # noqa: F401
    ARENA,
    BAR_TRACK,
    BAR_TRACK_EDGE,
    BODY_HALO,
    CORE_R,
    ENEMY_NUMBER,
    HALO_R,
    PIP_EMPTY,
    STAGE_TONE,
    bar_boxes,
    enemy_tone,
    fit,
    fmt_ammo,
    fmt_count,
    fmt_duration,
    fmt_pct,
    fmt_size,
    fmt_time,
    held_style,
    held_tone,
    hp_tone,
    local_description,
    local_reasons,
    local_role,
    normalise_snap,
)


class ModeRow(tk.Canvas, T.HoverMotion):
    # Ten rows and their gaps have to fit the 1120x700 minimum under the
    # header, and 48 px still holds the name, the map and the win line.
    H = 48
    # The Home's rail draws five cards in one row: a compact card keeps
    # the map and trades the list's second line (the win text, the team
    # and the weight number) for the objective's own bar, so it is the
    # same reading at a fifth of the width, not a second design.
    COMPACT_H = 50
    # A raw canvas asks Tk for 378 px times the scaling; one pixel lets the
    # grid decide, like Panel, and the drawing reads the real width.

    def __init__(self, master, app, *, compact=False):
        self.compact = bool(compact)
        self._scaled = T.is_scaled(master)
        # At 150% the queue's two lines do not fit ten times under the
        # header. The name stays; the win line and the team are the fold.
        self.H = (self.COMPACT_H if self.compact
                  else (44 if self._scaled else 50))
        super().__init__(master, bg=T.STAGE, height=self.H, width=1,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover_setup()
        self._press_setup(self._click)
        # The queue row holds a 44x44 map, not the old 44x30 tile that
        # squeezed the portrait art into a strip. The rail takes the 30 px
        # face: its card is the queue's preview, and the list is the full
        # reading of the same mode.
        size = MINI_SIZE if self.compact else ROW_SIZE
        inset = 8 if self.compact else 10
        self.map_thumb = MapThumb(
            self, app, size=size, bg=T.STAGE,
            fill=T.SURFACE2, outline=T.LINE_SOFT, command=self._click)
        self.map_thumb.place(x=inset, y=max(0, (self.H - size) // 2))
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._click, self._draw, radius=9)

    def _click(self, _event=None):
        if self.mode is not None and not self.active:
            # The app mirrors the Home from `set_mode`: a rail press paints
            # its strip, band and rail on the one path, not a page callback.
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active):
        # A repaint-ready row that already shows this reading is left alone:
        # the Home syncs its rail on every state change, and five canvases
        # redrawn on a state that did not change is work nobody sees.
        # The rail is a preview of what comes after the mode, and the strip
        # right above already names that mode: a compact card never marks
        # itself as the one in play.
        active = bool(active) and not self.compact
        same = mode is self.mode or (
            mode is not None and self.mode is not None
            and mode.id == self.mode.id)
        if same and active == self.active:
            return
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
        h = min(self.H, max(1, self.winfo_height()))
        radius = 9 if self.compact else 10
        self._draw_card(w, h, radius)
        if self.compact:
            self._draw_compact(w, h, radius)
        else:
            self._draw_row(w, h)

    def _draw_card(self, w, h, radius):
        """The body under the reading: its state's fill, or none at rest."""
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        if self.active:
            T.rounded(self, 1, 1, w - 1, h - 1, radius, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.35))
            T.rounded(self, 0, 14, 2.5, h - 14, 1.2, fill=T.ACCENT, outline="")
        elif lift > 0.01:
            fill = T.mix(T.STAGE, T.SURFACE, lift)
            outline = T.mix(T.LINE_SOFT,
                            T.mix(T.LINE, T.ACCENT, 0.24), lift)
            if self._pressed:
                fill = T.mix(fill, T.BG, 0.18)
                outline = T.mix(outline, T.BG, 0.16)
            T.rounded(self, 1, 1, w - 1, h - 1, radius,
                      fill=fill, outline=outline)

    def _draw_compact(self, w, h, radius):
        """The rail's card: the name over the format, never a weight meter."""
        room = max(40, w - 46 - 10)
        self.create_text(46, 17,
                         text=fit(self.mode.name, room, T.SMALL, "bold"),
                         anchor="w", fill=T.TEXT,
                         font=T.font(T.SMALL, "bold"))
        self.create_text(46, 35, text=self.mode.team, anchor="w",
                         fill=T.DIM, font=T.font(T.EYEBROW))
        T.draw_ring(self, w, h, radius)

    def _draw_row(self, w, h):
        """The queue's row: the name, the win sentence and the team.

        The internal objective weight stayed out of the player-facing list.
        A player reads what the mode asks for, not the brain's 0.7.
        """
        self.create_text(62, 2, text=fit(self.mode.name, max(80, w - 150),
                                          T.LABEL, "bold"),
                         anchor="nw", fill=T.TEXT,
                         font=T.font(T.LABEL, "bold"))
        if not self._scaled:
            # Two lines are the 100% reading. At 150% the second line would
            # overlap the first in a row ten times taller than the page.
            self.create_text(62, 27, text=fit(self.app.t(self.mode.win),
                                              max(80, w - 150), T.EYEBROW),
                             anchor="nw", fill=T.MUTED,
                             font=T.font(T.EYEBROW))
            self.create_text(w - 14, 2, text=self.mode.team, anchor="ne",
                             fill=T.MUTED, font=T.font(T.SMALL, face=T.MONO))
        T.draw_ring(self, w, h, 9)


class PlaystyleRow(tk.Canvas, T.HoverMotion):
    H = 78

    def __init__(self, master, app):
        self._scaled = T.is_scaled(master)
        super().__init__(master, bg=T.STAGE, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self.active = False
        self._hover_setup()
        self._press_setup(self._click)
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._click, self._draw, radius=11)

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
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        fill = T.SURFACE if self.active else T.mix(T.STAGE, T.SURFACE, lift)
        outline = (T.mix(T.LINE, T.ACCENT, 0.35) if self.active
                   else T.mix(T.LINE_SOFT,
                              T.mix(T.LINE, T.ACCENT, 0.24), lift))
        if self._pressed and not self.active:
            fill = T.mix(fill, T.BG, 0.16)
            outline = T.mix(outline, T.BG, 0.14)
        T.rounded(self, 1, 1, w - 1, h - 1, 12, fill=fill, outline=outline)
        T.rounded(self, 14, 16, 56, h - 16, 10,
                  fill=T.ACCENT_TINT if self.active else T.SURFACE2, outline="")
        T.icon(self, "playstyle", 35, h / 2, size=22,
               color=T.ACCENT if self.active else T.MUTED)
        entry = self.entry
        name_line = T.font(T.LABEL, "bold").metrics("linespace")
        small_line = T.font(T.SMALL).metrics("linespace")
        self.create_text(70, 2, text=entry["name"], anchor="nw", fill=T.TEXT,
                         font=T.font(T.LABEL, "bold"))
        # The description is its own line: the status sits in the top band,
        # so the sentence can use the row's width instead of stopping a
        # third of the way short with an ellipsis.
        self.create_text(70, 2 + name_line + 2, text=fit(
                             local_description(self.app, entry["path"],
                                               entry["description"],
                                               entry.get("bundled", False)),
                             w - 86, T.SMALL), anchor="nw", fill=T.MUTED,
                         font=T.font(T.SMALL))
        meta = "%s%s  \u00b7  %s" % (entry["author"], "  \u00b7  " + entry["date"]
                                      if entry["date"] else "", fmt_size(entry["size"]))
        if not self._scaled:
            self.create_text(70, 2 + name_line + small_line + 4, text=meta,
                             anchor="nw", fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        status_h = max(20, T.font(T.EYEBROW, "bold").metrics("linespace") + 6)
        status_top, status_bottom = 2, 2 + status_h
        status_mid = (status_top + status_bottom) / 2.0
        if self.active:
            T.rounded(self, w - 86, status_top, w - 14, status_bottom, 9,
                      fill=T.mix(T.SURFACE, T.OK, 0.12),
                      outline=T.mix(T.LINE, T.OK, 0.35))
            self.create_text(w - 50, status_mid,
                             text=self.app.t("playstyles.active"),
                              fill=T.OK,
                             font=T.font(T.EYEBROW, "bold"))
        else:
            # The row is clickable as a whole, but the action reads as a
            # quiet capsule: plain text at the edge looked like a caption
            # that never got a control.
            T.rounded(self, w - 58, status_top, w - 14, status_bottom, 9,
                      fill=T.SURFACE2,
                      outline=T.LINE_SOFT)
            self.create_text(w - 36, status_mid, text=self.app.t("playstyles.use"),
                              anchor="center", fill=T.MUTED,
                             font=T.font(T.EYEBROW, "bold"))
        T.draw_ring(self, w, h, 11)


class HistoryRow(tk.Canvas, T.HoverMotion):
    """One recorded session. It opens the file it stands for.

    A row is a record, so it is not a control with nothing to do: it is the
    only way to reach the JSONL that session wrote, and Space opens it the
    way a double click would.
    """

    H = 54

    def __init__(self, master, app):
        self._scaled = T.is_scaled(master)
        super().__init__(master, bg=T.STAGE, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self._hover_setup()
        self._press_setup(self._open)
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._open, self._draw, radius=10)

    def _open(self, _event=None):
        if self.entry is not None:
            self.app.open_session(self.entry.get("path"))

    def set_entry(self, entry):
        self.entry = entry
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.entry is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        fill = T.mix(T.SURFACE, T.SURFACE2, 0.5 * lift)
        outline = T.mix(T.LINE_SOFT,
                        T.mix(T.LINE, T.ACCENT, 0.24), 0.6 * lift)
        if self._pressed:
            fill = T.mix(fill, T.BG, 0.18)
            outline = T.mix(outline, T.BG, 0.16)
        T.rounded(self, 1, 1, w - 1, h - 1, 10, fill=fill, outline=outline)
        when = self.entry["when"]
        if isinstance(when, (int, float)):
            when = time.localtime(when)
        day = "%02d %s" % (when.tm_mday,
                           self.app.t("month.%d" % when.tm_mon).lower())
        eyebrow_line = T.font(T.EYEBROW).metrics("linespace")
        name_line = T.font(T.LABEL, "bold").metrics("linespace")
        self.create_text(14, 2, text=day, anchor="nw", fill=T.DIM,
                         font=T.font(T.EYEBROW, "bold"))
        if not self._scaled:
            clock = self.entry.get("time") or "%02d:%02d" % (when.tm_hour,
                                                              when.tm_min)
            self.create_text(14, 2 + eyebrow_line + 2, text=clock,
                             anchor="nw", fill=T.MUTED,
                             font=T.font(T.SMALL, face=T.MONO))
        mode = self.entry["mode"]
        if self.entry.get("brawler"):
            known = BY_ID.get(self.entry["brawler"])
            name = known.name if known else self.entry["brawler"]
            mode = "%s  ·  %s" % (mode, name)
        self.create_text(84, 2, text=mode, anchor="nw", fill=T.TEXT,
                         font=T.font(T.LABEL, "bold"))
        count = self.entry.get("frames") or 0
        frames = (self.app.t("history.one_frame")
                  if count == 1
                  else self.app.t("history.n_frames",
                                  count=fmt_count(count)))
        meta = self.app.t("history.row_meta") % (
            frames, fmt_size(self.entry.get("size") or 0))
        numbers = record_numbers(self.app, self.entry)
        if numbers:
            meta = "%s  \u00b7  %s" % (meta, numbers)
        if not self._scaled:
            self.create_text(84, 2 + name_line + 2, text=meta,
                             anchor="nw", fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        result = self.entry.get("result")
        if self.entry.get("failed"):
            # A broken session is not a silent stop: the row says so.
            result = "fail"
        if result in ("win", "loss", "fail", "open"):
            color = T.BAD if result == "loss" else (
                T.OK if result == "win" else T.MUTED)
            badge_h = max(20, eyebrow_line + 6)
            T.rounded(self, w - 268, 2, w - 204, 2 + badge_h, 9,
                      fill=T.mix(color, T.BG, 0.82), outline="")
            self.create_text(w - 236, 2 + badge_h / 2,
                             text=self.app.t("badge." + result),
                             anchor="center", fill=color,
                             font=T.font(T.EYEBROW, "bold"))
        self.create_text(w - 90, 2, text=fmt_duration(self.entry["seconds"]),
                         anchor="ne", fill=T.TEXT,
                         font=T.font(T.BODY, face=T.MONO))
        T.draw_ring(self, w, h, 9)
        self.create_text(w - 16, 2, text="rec", anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW, "bold"))
        bar_y = h - 4
        T.rounded(self, w - 90, bar_y, w - 16, bar_y + 4, 2,
                  fill=T.SURFACE3, outline="")
        share = min(1.0, self.entry["seconds"] / 210.0)
        if share > 0.01:
            T.rounded(self, w - 90, bar_y, w - 90 + 74 * share, bar_y + 4, 2,
                      fill=T.ACCENT, outline="")


class SettingRow(tk.Frame):
    def __init__(self, master, label_text, value=""):
        super().__init__(master, bg=T.SURFACE)
        self.pack(fill="x", pady=6)
        self.left = tk.Frame(self, bg=T.SURFACE)
        self.left.pack(side="left", fill="x", expand=True)
        self.name = T.label(self.left, label_text, size=T.BODY, fg=T.TEXT)
        self.name.pack(anchor="w")
        self.value = T.label(self.left, value, size=T.EYEBROW, fg=T.DIM)
        self.value.pack(anchor="w")
        # A hint is prose: at a scaled display it wraps inside the row's
        # label column instead of running under the control and clipping.
        self.left.bind("<Configure>", self._fit_value, add="+")
        self.after_idle(self._wrap_value)
        self.control = None

    def _fit_value(self, event):
        if event.width > 1:
            width = max(80, event.width - 4)
            T.rewrap(self.name, width, 80)
            T.rewrap(self.value, width, 80)

    def _wrap_value(self):
        if not self.winfo_exists():
            return
        width = self.left.winfo_width()
        if width > 1:
            width = max(80, width - 4)
            T.rewrap(self.name, width, 80)
            T.rewrap(self.value, width, 80)

    def attach(self, control):
        """Pack the control before the labels, or the expanding half eats it."""
        control.pack(side="right", before=self.left)
        self.control = control
        return control

    def set(self, value):
        self.value.configure(text=value)
        self.after_idle(self._wrap_value)


class ReadingRow(tk.Frame):
    """A name on the left and what it reads on the right.

    Settings and Debug both show what the app is doing as lines of a table:
    a name and the value it has now. The row keeps the pair, so a report is
    a join over those pairs instead of a walk over the widget tree, and a
    value wider than its row is cut to the room the row leaves.
    """

    def __init__(self, master, label_text, value="\u2014", cut=False,
                 floor=60, size=T.BODY, pady=3):
        super().__init__(master, bg=T.SURFACE)
        self.pack(fill="x", pady=pady)
        self.name = T.label(self, label_text, size, fg=T.MUTED)
        self.name.pack(side="left")
        self.reading = T.label(self, value, T.SMALL, fg=T.DIM)
        self.reading.pack(side="right")
        self.full = value
        self.floor = floor
        self.cut = cut
        if cut:
            self.bind("<Configure>", lambda event: self.fit())

    def set(self, value):
        """Keep the full text, paint it and cut it to its row again."""
        self.full = value
        T.set_if_changed(self.reading, text=value)
        if self.cut:
            self.fit()

    def fit(self):
        """The reading is one line: cut to the room its row leaves."""
        if not self.full:
            return
        room = self.winfo_width() - self.name.winfo_reqwidth() - 12
        T.set_if_changed(self.reading,
                         text=fit(self.full, max(self.floor, room), T.SMALL))


