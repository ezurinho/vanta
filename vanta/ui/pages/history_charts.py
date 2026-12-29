"""The recorded sessions: totals and the last seven."""
from __future__ import annotations

import tkinter as tk

from ...core.history import (
    today_week_seconds,
)
from ...core.trophygoal import goal_week, normalise_goal
from .. import theme as T
from ..ui_redraw import RedrawQueue
from ..ui_tokens import (
    fit,
    fmt_count,
    fmt_duration,
)


class SessionChart(tk.Canvas):
    """Seven flat bars: the recorded size of the latest sessions.

    The History page already lists the files. The chart answers the one
    question a list cannot: is the last week getting longer or shorter?
    It reads the same entries the rows use, so it cannot show a number the
    scan did not return. No grid, no glow: one baseline, seven bars and the
    real values above them.
    """

    H = 86

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.entries = []
        self.metric = "seconds"
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_entries(self, entries):
        self.entries = list(entries or [])[:7]
        timed = sum(1 for entry in self.entries
                    if int(entry.get("seconds") or 0) > 0)
        self.metric = "seconds" if timed * 2 >= len(self.entries) else "frames"
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or not self.entries:
            return
        ordered = list(reversed(self.entries))
        values = [max(0, int(entry.get(self.metric) or 0)) for entry in ordered]
        top = 18
        baseline = self.H - 18
        left, right = 2, w - 2
        slot = (right - left) / float(len(ordered))
        bar_w = max(4, min(22, slot * 0.52))
        peak = max(values) or 1
        self.create_line(left, baseline, right, baseline, fill=T.LINE_SOFT)
        for index, (_entry, value) in enumerate(zip(ordered, values, strict=True)):
            cx = left + slot * (index + 0.5)
            height = (baseline - top) * value / peak
            colour = T.ACCENT if index == len(ordered) - 1 else T.mix(
                T.ACCENT, T.SURFACE, 0.55)
            self.create_rectangle(cx - bar_w / 2, baseline - height,
                                  cx + bar_w / 2, baseline,
                                  fill=colour, outline="")
            if slot >= 38 and value > 0:
                self.create_text(cx, baseline - height - 3, text=str(value),
                                 anchor="s", fill=T.MUTED,
                                 font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(left, baseline + 3, text=ordered[0].get("time", ""),
                         anchor="nw", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, baseline + 3, text=ordered[-1].get("time", ""),
                         anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        peak_text = (fmt_duration(peak) if self.metric == "seconds"
                     else self.app.t("history.n_frames", count=fmt_count(peak)))
        self.create_text(left, 0, text=peak_text, anchor="nw", fill=T.DIM,
                         font=T.font(T.EYEBROW))
        today, average = today_week_seconds(self.entries)
        compare = (self.app.t("history.session.none")
                   if average is None else
                   self.app.t("history.session.compare") % (
                       fmt_duration(today), fmt_duration(average)))
        self.create_text(right, 0, text=compare, anchor="ne", fill=T.MUTED,
                         font=T.font(T.EYEBROW))


class BrawlerWeekChart(tk.Canvas):
    """Flat bars: decided matches and win rate by brawler."""

    H = 104

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows:
            self.create_text(2, 4, text=self.app.t("history.brawlers.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 92, w - 96
        if right <= left:
            return
        top = 4
        row_h = (self.H - 8) / float(len(self.rows))
        for index, row in enumerate(self.rows):
            y = top + index * row_h
            self.create_text(left - 8, y + row_h / 2, text=row["brawler"],
                             anchor="e", fill=T.TEXT,
                             font=T.font(T.SMALL, "bold"))
            self.create_rectangle(left, y + row_h / 2 - 4, right,
                                  y + row_h / 2 + 4, fill=T.LINE_SOFT,
                                  outline="")
            rate = max(0.0, min(1.0, float(row.get("rate") or 0.0)))
            if rate > 0:
                self.create_rectangle(left, y + row_h / 2 - 4,
                                      left + (right - left) * rate,
                                      y + row_h / 2 + 4, fill=T.ACCENT,
                                      outline="")
            self.create_text(right + 8, y + row_h / 2,
                             text="%dW \u00b7 %dL \u00b7 %d%%" % (
                                 row["wins"], row["losses"],
                                 round(rate * 100)),
                             anchor="w", fill=T.MUTED, font=T.font(T.EYEBROW))


class WinWeekdayChart(tk.Canvas):
    """Flat bars: win rate for each weekday, with the sample size."""

    H = 122

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows:
            self.create_text(2, 4, text="No decided matches this week.",
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 46, w - 92
        if right <= left:
            return
        top = 2
        row_h = (self.H - 4) / float(len(self.rows))
        for index, row in enumerate(self.rows):
            y = top + index * row_h
            self.create_text(left - 8, y + row_h / 2, text=row["label"],
                             anchor="e", fill=T.TEXT,
                             font=T.font(T.EYEBROW, face=T.MONO))
            self.create_rectangle(left, y + row_h / 2 - 3, right,
                                  y + row_h / 2 + 3, fill=T.LINE_SOFT,
                                  outline="")
            rate = row.get("rate")
            if rate is not None and row.get("matches"):
                self.create_rectangle(
                    left, y + row_h / 2 - 3,
                    left + (right - left) * max(0.0, min(1.0, float(rate))),
                    y + row_h / 2 + 3, fill=T.ACCENT, outline="")
            text = ("\u2014" if rate is None else "%d%%" % round(rate * 100))
            self.create_text(right + 8, y + row_h / 2,
                             text="%s \u00b7 %d" % (text, int(row.get("matches") or 0)),
                             anchor="w", fill=T.MUTED, font=T.font(T.EYEBROW))


class WinTrendChart(tk.Canvas):
    """One flat line: the win rate of each of the last 14 local days.

    A day without a decided match is a gap, not a zero. The line is drawn
    in segments, so a gap breaks it and the eye can see a real pause. The
    50% rule is the only reference: it is the break-even line, not a grid.
    """

    H = 132

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        left, right = 38, w - 44
        top, baseline = 6, self.H - 22
        if right <= left or baseline <= top:
            return
        if not self.rows:
            self.create_text(2, 4, text=self.app.t("history.trend.none"),
                             anchor="nw", fill=T.DIM,
                             font=T.font(T.SMALL))
            return

        def y_for(rate):
            return baseline - (baseline - top) * max(0.0, min(1.0, rate))

        # The break-even rule is dashed: it is a reference, not data.
        mid = y_for(0.5)
        self.create_line(left, mid, right, mid, fill=T.LINE_SOFT,
                         dash=(3, 4))
        for value in (0, 50, 100):
            y = y_for(value / 100.0)
            self.create_text(left - 6, y, text="%d%%" % value, anchor="e",
                             fill=T.DIM, font=T.font(T.EYEBROW, face=T.MONO))
        self.create_line(left, baseline, right, baseline, fill=T.LINE_SOFT)

        count = max(1, len(self.rows))
        step = (right - left) / float(max(1, count - 1))
        points = []
        for index, row in enumerate(self.rows):
            rate = row.get("rate")
            if rate is None:
                points.append(None)
                continue
            x = left + step * index
            points.append((x, y_for(float(rate))))
        segment = []
        for point in points + [None]:
            if point is None:
                if len(segment) >= 2:
                    flat = [value for pair in segment for value in pair]
                    self.create_line(*flat, fill=T.ACCENT, width=2)
                segment = []
            else:
                segment.append(point)
        last = None
        last_rate = None
        for index, point in enumerate(points):
            if point is None:
                continue
            last = point
            last_rate = self.rows[index].get("rate")
            self.create_oval(point[0] - 2, point[1] - 2,
                             point[0] + 2, point[1] + 2,
                             fill=T.ACCENT, outline="")
        if last is not None and last_rate is not None:
            self.create_oval(last[0] - 4, last[1] - 4,
                             last[0] + 4, last[1] + 4,
                             outline=T.ACCENT, width=1)
            self.create_text(last[0] + 7, last[1],
                             text="%d%%" % round(float(last_rate) * 100),
                             anchor="w", fill=T.TEXT,
                             font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(left, baseline + 4, text=self.rows[0].get("label", ""),
                         anchor="nw", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, baseline + 4, text=self.rows[-1].get("label", ""),
                         anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))


class RecentFormChart(tk.Canvas):
    """Ten flat cells: the last decided matches, oldest to newest."""

    H = 44
    CELLS = 10

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows:
            self.create_text(2, 4, text=self.app.t("history.recent.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 2, w - 2
        gap = 3
        cell_w = (right - left - gap * (self.CELLS - 1)) / float(self.CELLS)
        ordered = list(reversed(self.rows[-self.CELLS:]))
        offset = self.CELLS - len(ordered)
        top, bottom = 12, self.H - 8
        for index in range(self.CELLS):
            x = left + index * (cell_w + gap)
            result = None if index < offset else ordered[index - offset]["result"]
            fill = (T.ACCENT if result == "win" else T.BAD) if result else T.LINE_SOFT
            self.create_rectangle(x, top, x + cell_w, bottom,
                                  fill=fill, outline="")
            if result:
                self.create_text(x + cell_w / 2, (top + bottom) / 2,
                                 text="W" if result == "win" else "L",
                                 fill=T.SURFACE,
                                 font=T.font(T.EYEBROW, "bold"))
        self.create_text(left, 0, text=self.app.t("history.recent.old"),
                         anchor="nw", fill=T.DIM, font=T.font(T.EYEBROW))
        self.create_text(right, 0, text=self.app.t("history.recent.new"),
                         anchor="ne", fill=T.DIM, font=T.font(T.EYEBROW))


class HourWeekChart(tk.Canvas):
    """Flat bars: the win rate of each six-hour band."""

    H = 96

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows or not any(row.get("matches") for row in self.rows):
            self.create_text(2, 4, text=self.app.t("history.hours.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 54, w - 96
        if right <= left:
            return
        top = 4
        row_h = (self.H - 8) / float(len(self.rows))
        for index, row in enumerate(self.rows):
            y = top + index * row_h
            self.create_text(left - 8, y + row_h / 2, text=row["band"],
                             anchor="e", fill=T.TEXT,
                             font=T.font(T.EYEBROW, face=T.MONO))
            self.create_rectangle(left, y + row_h / 2 - 4, right,
                                  y + row_h / 2 + 4, fill=T.LINE_SOFT,
                                  outline="")
            rate = max(0.0, min(1.0, float(row.get("rate") or 0.0)))
            if rate > 0:
                self.create_rectangle(left, y + row_h / 2 - 4,
                                      left + (right - left) * rate,
                                      y + row_h / 2 + 4, fill=T.ACCENT,
                                      outline="")
            decided = row.get("matches") or 0
            self.create_text(right + 8, y + row_h / 2,
                             text=("%dW \u00b7 %dL \u00b7 %d%%" % (
                                 row["wins"], row["losses"], round(rate * 100))
                                 if decided else "no data"),
                             anchor="w", fill=T.MUTED,
                             font=T.font(T.EYEBROW))


class TrophyHourHeatmap(tk.Canvas):
    """Seven flat rows by 24 local hours: net trophies per hour and day."""

    H = 182

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows or not any(row.get("known") for row in self.rows):
            self.create_text(2, 4, text=self.app.t("history.trophyhours.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 50, w - 48
        top, bottom = 22, self.H - 20
        if right <= left or bottom <= top:
            return
        cell_w = (right - left) / 24.0
        row_h = (bottom - top) / float(len(self.rows))
        peak = max([abs(int(cell.get("trophies") or 0))
                    for row in self.rows for cell in row["hours"]] + [1])
        for index, row in enumerate(self.rows):
            y = top + index * row_h
            self.create_text(left - 7, y + row_h / 2, text=row.get("label", ""),
                             anchor="e", fill=T.TEXT,
                             font=T.font(T.EYEBROW, face=T.MONO))
            for cell in row["hours"]:
                hour = int(cell.get("hour") or 0)
                value = int(cell.get("trophies") or 0)
                x = left + hour * cell_w
                if not cell.get("known"):
                    fill = T.LINE_SOFT
                elif value >= 0:
                    fill = T.mix(T.SURFACE, T.ACCENT,
                                 0.28 + 0.72 * value / peak)
                else:
                    fill = T.mix(T.SURFACE, T.BAD,
                                 0.28 + 0.72 * abs(value) / peak)
                self.create_rectangle(x + 1, y + 1,
                                      x + cell_w - 1, y + row_h - 1,
                                      fill=fill, outline="")
            self.create_text(right + 7, y + row_h / 2,
                             text="%+d" % int(row.get("trophies") or 0),
                             anchor="w", fill=T.MUTED,
                             font=T.font(T.EYEBROW, face=T.MONO))
        for hour in (0, 6, 12, 18, 23):
            x = left + (hour + 0.5) * cell_w
            self.create_text(x, bottom + 4, text="%02d" % hour,
                             anchor="n", fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, 4,
                         text=self.app.t("history.trophies.peak",
                                        count=fmt_count(peak)),
                         anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW))


class TrophyDrawdownChart(tk.Canvas):
    """Twenty-eight flat points: cumulative trophies and the fall from peak."""

    H = 132

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.data = {}
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_data(self, data):
        self.data = data if isinstance(data, dict) else {}
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        points = list(self.data.get("points") or [])
        if not points or not self.data.get("known_days"):
            self.create_text(2, 4, text=self.app.t("history.drawdown.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 44, w - 58
        top, bottom = 20, self.H - 24
        if right <= left or bottom <= top:
            return
        known = [point for point in points if point.get("known")]
        values = [int(point.get("cumulative") or 0) for point in known] + [0]
        low, high = min(values), max(values)
        if high == low:
            high = low + 1
        span = high - low
        slot = (right - left) / float(max(1, len(points) - 1))

        def y_of(value):
            return bottom - (int(value) - low) * (bottom - top) / span

        zero_y = y_of(0)
        self.create_line(left, zero_y, right, zero_y, fill=T.LINE_SOFT)
        peak_y = y_of(int(self.data.get("peak") or 0))
        self.create_line(left, peak_y, right, peak_y, fill=T.DIM,
                         dash=(3, 3))
        previous = None
        for index, point in enumerate(points):
            if not point.get("known"):
                previous = None
                continue
            x = left + index * slot
            y = y_of(point.get("cumulative") or 0)
            if previous is not None and index == previous[0] + 1:
                self.create_line(previous[1], previous[2], x, y,
                                 fill=T.ACCENT, width=2)
            if len(points) <= 16 or index % 2 == 0:
                self.create_oval(x - 1.5, y - 1.5, x + 1.5, y + 1.5,
                                 fill=T.ACCENT, outline="")
            previous = (index, x, y)
        last = next((index for index in range(len(points) - 1, -1, -1)
                     if points[index].get("known")), None)
        if last is not None:
            x = left + last * slot
            y = y_of(points[last].get("cumulative") or 0)
            self.create_oval(x - 3, y - 3, x + 3, y + 3,
                             fill=T.ACCENT, outline=T.SURFACE)
        self.create_text(left, 0, text=str(points[0].get("label", "")),
                         anchor="nw", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, 0, text=str(points[-1].get("label", "")),
                         anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, top + 2,
                         text=self.app.t("history.drawdown.peak",
                                         value="%+d" % int(self.data.get("peak") or 0)),
                         anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, bottom - 2,
                         text=self.app.t("history.drawdown.max",
                                         value="%+d" % int(self.data.get("max_drawdown") or 0)),
                         anchor="se", fill=T.BAD,
                         font=T.font(T.EYEBROW, face=T.MONO))


class TrophyUnderwaterChart(tk.Canvas):
    """One flat bar per recorded day: how deep the ledger sat below its peak."""

    H = 96

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.data = {}
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_data(self, data):
        self.data = data if isinstance(data, dict) else {}
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        bars = list(self.data.get("bars") or [])
        known = [bar for bar in bars
                 if bar.get("known") and isinstance(bar.get("drawdown"), (int, float))]
        if not known:
            self.create_text(2, 4, text=self.app.t("history.underwater.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 34, w - 64
        top, bottom = 20, self.H - 22
        if right <= left or bottom <= top:
            return
        deepest = min([0] + [int(bar["drawdown"]) for bar in known])
        depth = max(1, abs(deepest))

        def y_of(value):
            return top + (bottom - top) * min(1.0, abs(min(0, int(value))) / depth)

        self.create_line(left, top, right, top, fill=T.LINE_SOFT)
        self.create_text(left - 5, top, text="0", anchor="e", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(left - 5, bottom, text="%+d" % deepest, anchor="e",
                         fill=T.BAD, font=T.font(T.EYEBROW, face=T.MONO))
        slot = (right - left) / float(max(1, len(bars)))
        bar_w = max(2.0, min(16.0, slot * 0.54))
        for index, bar in enumerate(bars):
            if not bar.get("known"):
                continue
            drawdown = bar.get("drawdown")
            if not isinstance(drawdown, (int, float)):
                continue
            cx = left + slot * (index + 0.5)
            if drawdown < 0:
                y = y_of(drawdown)
                fill = T.mix(T.SURFACE, T.BAD,
                             0.28 + 0.72 * abs(drawdown) / depth)
                self.create_rectangle(cx - bar_w / 2, top + 1,
                                      cx + bar_w / 2, y,
                                      fill=fill, outline="")
            else:
                # A day at the peak is a real recovered day, not a gap.
                self.create_rectangle(cx - 1, top, cx + 1, top + 3,
                                      fill=T.ACCENT, outline="")
        self.create_text(left, self.H - 3, text=str(bars[0].get("label", "")),
                         anchor="sw", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, self.H - 3, text=str(bars[-1].get("label", "")),
                         anchor="se", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right + 6, top, text=self.app.t("history.underwater.peak"),
                         anchor="w", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right + 6, bottom,
                         text=self.app.t("history.underwater.deep",
                                         value="%+d" % deepest),
                         anchor="w", fill=T.BAD,
                         font=T.font(T.EYEBROW, face=T.MONO))


class TrophyWeekChart(tk.Canvas):
    """Seven flat columns: net trophies for each of the last days."""

    H = 120

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows or not any(row.get("known") for row in self.rows):
            self.create_text(2, 4, text=self.app.t("history.trophies.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 2, w - 2
        top, bottom = 20, self.H - 22
        zero = (top + bottom) / 2.0
        values = [int(row.get("trophies") or 0) for row in self.rows]
        peak = max([abs(value) for value in values] + [1])
        slot = (right - left) / float(len(self.rows))
        bar_w = max(4, min(24, slot * 0.52))
        self.create_line(left, zero, right, zero, fill=T.LINE_SOFT)
        for index, (row, value) in enumerate(zip(self.rows, values,
                                                 strict=True)):
            cx = left + slot * (index + 0.5)
            height = (zero - top) * abs(value) / peak
            if value > 0:
                self.create_rectangle(cx - bar_w / 2, zero - height,
                                      cx + bar_w / 2, zero,
                                      fill=T.ACCENT, outline="")
            elif value < 0:
                self.create_rectangle(cx - bar_w / 2, zero,
                                      cx + bar_w / 2, zero + height,
                                      fill=T.BAD, outline="")
            if slot >= 38 and row.get("known"):
                self.create_text(cx, zero - height - 3 if value >= 0
                                 else zero + height + 3,
                                 text="%+d" % value, fill=T.MUTED,
                                 anchor="s" if value >= 0 else "n",
                                 font=T.font(T.EYEBROW, face=T.MONO))
            self.create_text(cx, bottom + 4, text=row.get("label", ""),
                             anchor="n", fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, 0,
                         text=self.app.t("history.trophies.peak",
                                        count=fmt_count(peak)),
                         anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW))




class TrophyBrawlerChart(tk.Canvas):
    """Flat bars: net trophies by brawler, gainers right and losers left."""

    H = 104

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows:
            self.create_text(2, 4,
                             text=self.app.t("history.trophy_brawlers.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        left, right = 92, w - 128
        if right <= left + 8:
            return
        zero = (left + right) / 2.0
        half = (right - left) / 2.0
        top = 4
        row_h = (self.H - 8) / float(len(self.rows))
        values = [int(row.get("trophies") or 0) for row in self.rows]
        peak = max([abs(value) for value in values] + [1])
        self.create_line(zero, top, zero, self.H - 4, fill=T.LINE_SOFT)
        for index, (row, value) in enumerate(zip(self.rows, values,
                                                 strict=True)):
            cy = top + index * row_h + row_h / 2.0
            name = row.get("name") or row.get("brawler") or ""
            self.create_text(left - 8, cy,
                             text=fit(name, left - 12, T.SMALL, "bold"),
                             anchor="e", fill=T.TEXT,
                             font=T.font(T.SMALL, "bold"))
            self.create_rectangle(left, cy - 4, right, cy + 4,
                                  fill=T.LINE_SOFT, outline="")
            width = half * abs(value) / peak
            if value > 0:
                self.create_rectangle(zero, cy - 4, zero + width, cy + 4,
                                      fill=T.ACCENT, outline="")
            elif value < 0:
                self.create_rectangle(zero - width, cy - 4, zero, cy + 4,
                                      fill=T.BAD, outline="")
            self.create_text(
                right + 8, cy,
                text="%+d · %s" % (
                    value, self.app.t("history.trophy_brawlers.matches",
                                      n=row.get("matches", 0))),
                anchor="w", fill=T.MUTED,
                font=T.font(T.EYEBROW, face=T.MONO))


class TrophyGoalChart(tk.Canvas):
    """Seven flat cells: each day's net trophies against the goal."""

    H = 86

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self.goal = 0
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows, goal=0):
        self.rows = list(rows or [])[-7:]
        self.goal = normalise_goal(goal)
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.goal:
            self.create_text(2, 4,
                             text=self.app.t("history.trophy_goal.off"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        if not self.rows or not any(row.get("known") for row in self.rows):
            self.create_text(2, 4,
                             text=self.app.t("history.trophy_goal.none"),
                             anchor="nw", fill=T.DIM, font=T.font(T.SMALL))
            return
        week = goal_week(self.rows, self.goal)
        cells = week["cells"]
        left, right = 2, w - 2
        gap = 6
        count = max(1, len(cells))
        cell_w = (right - left - gap * (count - 1)) / float(count)
        top, bottom = 18, self.H - 22
        for index, (row, cell) in enumerate(zip(self.rows, cells,
                                                strict=True)):
            x = left + index * (cell_w + gap)
            state = cell["state"]
            if state == "met":
                fill, ink = T.OK, T.SURFACE
            elif state == "under":
                fill, ink = T.SURFACE3, T.MUTED
            else:
                fill, ink = T.SURFACE, T.DIM
            self.create_rectangle(x, top, x + cell_w, bottom, fill=fill,
                                  outline=T.LINE_SOFT if state == "gap" else "")
            net = cell.get("net")
            text = "\u2014" if net is None else "%+d" % net
            self.create_text(x + cell_w / 2, (top + bottom) / 2, text=text,
                             fill=ink, font=T.font(T.EYEBROW, "bold"))
            self.create_text(x + cell_w / 2, bottom + 4,
                             text=row.get("label", ""), anchor="n",
                             fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        self.create_text(right, 0,
                         text=self.app.t("history.trophy_goal.goal",
                                         goal=self.goal),
                         anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW, face=T.MONO))


class ModeWeekChart(tk.Canvas):
    """Flat bars: win rate by mode, with the sample size.

    Bars start at zero and every band is the same width, so a longer bar is
    a higher rate. The mode played most comes first; the header names the
    best rate once that mode has three decided matches. The chart reads the
    same saved logs as the other week cards; it does not invent a mode.
    """

    H = 122

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self._redraw = RedrawQueue(self, self._draw)
        self.bind("<Configure>", lambda _e: self._redraw.request())
        self.bind("<Destroy>", lambda _e: self._redraw.cancel(), add="+")

    def set_rows(self, rows):
        self.rows = list(rows or [])[:5]
        self._redraw.cancel()
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2:
            return
        if not self.rows:
            # The card's header already states the empty week. A second copy
            # on the canvas read as two different messages.
            return
        label_w = max(64, min(132, int(w * 0.30)))
        left, right = label_w + 8, w - 92
        if right - left < 24:
            return
        top = 4
        row_h = (self.H - 8) / float(len(self.rows))
        best = None
        for row in self.rows:
            if int(row.get("matches") or 0) >= 3:
                if best is None or (float(row.get("rate") or 0),
                                    int(row["matches"])) > (
                                        float(best.get("rate") or 0),
                                        int(best["matches"])):
                    best = row
        self.create_line(left, top, left, self.H - top, fill=T.LINE_SOFT)
        for index, row in enumerate(self.rows):
            y = top + index * row_h + row_h / 2.0
            self.create_text(label_w, y, text=row.get("mode", ""), anchor="e",
                             fill=T.TEXT, font=T.font(T.EYEBROW, "bold"))
            self.create_rectangle(left + 1, y - 3, right, y + 3,
                                  fill=T.LINE_SOFT, outline="")
            rate = max(0.0, min(1.0, float(row.get("rate") or 0)))
            if rate > 0:
                colour = (T.ACCENT if best is row
                          else T.mix(T.ACCENT, T.SURFACE, 0.55))
                self.create_rectangle(left + 1, y - 3,
                                      left + 1 + (right - left - 1) * rate,
                                      y + 3, fill=colour, outline="")
            self.create_text(right + 8, y,
                             text="%d%% \u00b7 %d" % (
                                 round(rate * 100),
                                 int(row.get("matches") or 0)),
                             anchor="w", fill=T.MUTED,
                             font=T.font(T.EYEBROW, face=T.MONO))
