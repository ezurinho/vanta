"""The recorded sessions: totals and the last seven."""
from __future__ import annotations

import time
import tkinter as tk

from ...core.history import (
    scan_history,
    week_brawler_rows,
    week_hour_rows,
    week_trophy_hour_rows,
    week_trophy_rows,
)
from .. import theme as T
from ..ui_jobs import PageJobs
from ..ui_section import card_title
from ..ui_session_history import lobby_alert_seconds, record_text
from ..ui_shell import EmptyState, PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
    fmt_count,
    fmt_duration,
    fmt_size,
)
from ..ui_widgets import (
    HistoryRow,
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
        self.bind("<Configure>", lambda _e: self._draw())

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
        self.create_text(right, 0, text=peak_text, anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW))


class BrawlerWeekChart(tk.Canvas):
    """Flat bars: decided matches and win rate by brawler."""

    H = 104

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self.bind("<Configure>", lambda _e: self._draw())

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


class HourWeekChart(tk.Canvas):
    """Flat bars: the win rate of each six-hour band."""

    H = 96

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self.bind("<Configure>", lambda _e: self._draw())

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
        self.bind("<Configure>", lambda _e: self._draw())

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


class TrophyWeekChart(tk.Canvas):
    """Seven flat columns: net trophies for each of the last days."""

    H = 120

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0)
        self.app = app
        self.rows = []
        self.bind("<Configure>", lambda _e: self._draw())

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


class TrophyWeekCard(T.Panel):
    """Net trophies per day from the farm ledger."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.trophies.title"))
        tk.Label(head, text=app.t("history.trophies.sub"), bg=T.SURFACE,
                 fg=T.DIM, font=T.font(T.EYEBROW)).pack(side="right")
        self.chart = TrophyWeekChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)


class TrophyHourCard(T.Panel):
    """Net trophies by hour and day from the farm ledger."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.trophyhours.title"))
        tk.Label(head, text=app.t("history.trophyhours.sub"), bg=T.SURFACE,
                 fg=T.DIM, font=T.font(T.EYEBROW)).pack(side="right")
        self.chart = TrophyHourHeatmap(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)


class HourWeekCard(T.Panel):
    """The last seven days by time of day, from the recorded match logs."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.hours.title"))
        tk.Label(head, text=app.t("history.hours.sub"), bg=T.SURFACE,
                 fg=T.DIM, font=T.font(T.EYEBROW)).pack(side="right")
        self.chart = HourWeekChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)


class BrawlerWeekCard(T.Panel):
    """The last seven days by brawler, from the recorded match logs."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.brawlers.title"))
        tk.Label(head, text=app.t("history.brawlers.sub"), bg=T.SURFACE,
                 fg=T.DIM, font=T.font(T.EYEBROW)).pack(side="right")
        self.chart = BrawlerWeekChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)


class LiveHistoryCard(T.Panel):
    """The live sessions of this run, flat and newest first."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.live.title"))
        self.average = tk.Label(head, text=app.t("history.live.none"),
                                bg=T.SURFACE, fg=T.DIM,
                                font=T.font(T.EYEBROW))
        self.average.pack(side="right")
        self.week = tk.Label(self.body, text=app.t("history.live.week.none"),
                             bg=T.SURFACE, fg=T.DIM, anchor="w",
                             font=T.font(T.EYEBROW))
        self.week.pack(fill="x", pady=(2, 0))
        self.record = tk.Label(self.body, text=app.t("history.live.score.none"),
                               bg=T.SURFACE, fg=T.MUTED, anchor="w",
                               font=T.font(T.EYEBROW))
        self.record.pack(fill="x", pady=(1, 0))
        self.warning = tk.Label(self.body, text="", bg=T.SURFACE, fg=T.ACCENT,
                                anchor="w", font=T.font(T.SMALL, "bold"))
        self.rows = tk.Frame(self.body, bg=T.SURFACE)
        self.rows.pack(fill="x", pady=(4, 0))
        self.empty = tk.Label(self.body, text=app.t("history.live.empty"),
                              bg=T.SURFACE, fg=T.DIM, anchor="w",
                              font=T.font(T.SMALL))
        self._widgets = []
        self._clock_job = None
        self.bind("<Destroy>", self._cancel_clock, add="+")

    def _result(self, value):
        key = {"win": "history.live.win", "loss": "history.live.loss",
               "failed": "history.live.failed",
               "stopped": "history.live.stopped"}.get(value, "history.live.ended")
        return self.app.t(key)

    def set_entries(self, entries):
        """The recorded sessions the page already scanned, for the week line."""
        live = getattr(self.app, "live_history", None)
        average = live.average_lobby() if live is not None else None
        self.week.configure(
            text=(self.app.t("history.live.week") % fmt_duration(round(average)))
            if average is not None else self.app.t("history.live.week.none"))
        wins, losses, rate = live.record() if live is not None else (0, 0, None)
        self.record.configure(text=record_text(self.app.t, wins, losses, rate))

    def _cancel_clock(self, _event=None):
        if self._clock_job is not None:
            try:
                self.after_cancel(self._clock_job)
            except tk.TclError:
                pass
            self._clock_job = None

    def _update_waiting(self):
        history = getattr(self.app, "live_history", None)
        seconds = lobby_alert_seconds(history, time.monotonic())
        if seconds is None:
            self.warning.pack_forget()
            return
        self.warning.configure(text=self.app.t("history.live.stuck") % seconds)
        self.warning.pack(fill="x", pady=(2, 0))

    def _tick(self):
        self._clock_job = None
        if not self.winfo_exists():
            return
        self._update_waiting()
        if getattr(self.app, "live_history", None) is not None \
                and self.app.live_history.waiting:
            self._clock_job = self.after(1000, self._tick)

    def refresh(self):
        for widget in self._widgets:
            widget.destroy()
        self._widgets = []
        history = getattr(self.app, "live_history", None)
        entries = history.rows if history is not None else []
        average = history.average_lobby() if history is not None else None
        self._update_waiting()
        if history is not None and history.waiting and self._clock_job is None:
            self._clock_job = self.after(1000, self._tick)
        self.average.configure(
            text=(self.app.t("history.live.avg") % round(average))
            if average is not None else self.app.t("history.live.none"))
        if not entries:
            self.empty.pack(anchor="w", pady=(4, 0))
            return
        self.empty.pack_forget()
        for entry in entries:
            row = tk.Frame(self.rows, bg=T.SURFACE)
            row.pack(fill="x", pady=1)
            lobby = ("%ds" % round(entry.lobby_seconds)
                     if entry.lobby_seconds is not None else "\u2014")
            text = self.app.t("history.live.row") % (
                time.strftime("%H:%M", time.localtime(entry.at)),
                self._result(entry.result), round(entry.fps), lobby)
            tk.Label(row, text=text, bg=T.SURFACE, fg=T.MUTED, anchor="w",
                     font=T.font(T.SMALL)).pack(side="left")
            self._widgets.append(row)


class HistoryPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self.header = PageHeader(self, app.t("page.history.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, app.t("history.open_folder"), app.open_logs,
                 variant="ghost",
                 width=108, height=T.BUTTON_H, icon_name="folder",
                 font_size=T.SMALL).pack(side="right")

        # The same four cards the Profile shows, at the same size and in the
        # same order: a total is a total whichever page states it.
        self.summary = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(self.summary, sticky="ew", padx=gx,
                              bottom=T.GAP_SECTION)
        self.summary_cards = {}
        for index, (key, label_text) in enumerate((
                ("sessions", app.t("history.sessions")),
                ("time", app.t("history.recorded")),
                ("frames", app.t("history.frames")),
                ("disk", app.t("history.disk")))):
            self.summary.grid_columnconfigure(index * 2, weight=1, uniform="hist")
            if index:
                self.summary.grid_columnconfigure(index * 2 - 1,
                                                  minsize=T.GAP_CARD)
            card = T.StatCard(self.summary, label_text, "\u2014",
                              icon_name=T.METRIC_ICONS[key])
            card.grid(row=0, column=index * 2, sticky="nsew")
            self.summary_cards[key] = card
        self.summary.bind(
            "<Configure>",
            lambda e: T.fit_stat_row(self.summary_cards.values()))

        self.list = tk.Frame(self, bg=T.STAGE)
        self.list.grid(row=2, column=0, sticky="nsew", padx=gx,
                        pady=(0, pad))
        self.live_card = LiveHistoryCard(self.list, app)
        self.live_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_card = TrophyWeekCard(self.list, app)
        self.trophy_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_hour_card = TrophyHourCard(self.list, app)
        self.trophy_hour_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.brawler_card = BrawlerWeekCard(self.list, app)
        self.brawler_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.hour_card = HourWeekCard(self.list, app)
        self.hour_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.chart_card = T.Panel(self.list, pad=T.PAD_TIGHT)
        chart_head = tk.Frame(self.chart_card.body, bg=T.SURFACE)
        chart_head.pack(fill="x")
        card_title(chart_head, app.t("history.recorded"))
        self.chart = SessionChart(self.chart_card.body, app)
        self.chart.pack(fill="x", pady=(4, 0))
        self.empty = EmptyState(
            self.list, "history", app.t("empty.history.title"),
            app.t("empty.history.hint"), action=app.t("empty.start"),
            command=self._start)
        self.loading = EmptyState(
            self.list, "history", app.t("empty.history.reading.title"),
            app.t("empty.history.reading.hint"))
        self.rows = []
        self._reading = False
        self.jobs = PageJobs(self)

    def _start(self, _event=None):
        """The empty page's own button: the thing it is waiting for."""
        self.app.start()

    def on_show(self):
        self._reading = True
        # The first paint must not say there are no sessions while the
        # scan is still reading them; the state only appears when the
        # worker has actually found an empty folder.
        if not self.rows:
            self.empty.pack_forget()
            self.loading.pack(fill="x")
        self.reload_async()

    def on_hide(self):
        self.jobs.stop()

    def reload_async(self):
        """Scan the logs in a worker; the page paints before the scan."""
        self.jobs.submit(lambda: scan_history(limit=7,
                                               cancel=self.jobs.cancelled.is_set),
                         apply=self._loaded)

    def _loaded(self, result, error):
        self.loading.pack_forget()
        if error is not None or result is None:
            self._reading = False
            if not self.rows:
                self.empty.pack(fill="x")
            return
        entries, totals = result
        self._reading = False
        self._show(entries, totals)

    def reload(self):
        """The synchronous read, for a caller that has no event loop."""
        entries, totals = scan_history(limit=7)
        self._reading = False
        self._show(entries, totals)

    def _show(self, entries, totals):
        self.loading.pack_forget()
        for row in self.rows:
            row.destroy()
        self.rows = []
        self.summary_cards["sessions"].set(fmt_count(totals["sessions"]))
        self.summary_cards["time"].set(fmt_duration(totals["seconds"]))
        self.summary_cards["frames"].set(fmt_count(totals["frames"]))
        self.summary_cards["disk"].set(fmt_size(totals["size"]))
        self.live_card.set_entries(entries)
        self.live_card.refresh()
        self.live_card.fit()
        self.trophy_card.set_rows(week_trophy_rows())
        self.trophy_card.fit()
        self.trophy_hour_card.set_rows(week_trophy_hour_rows())
        self.trophy_hour_card.fit()
        self.brawler_card.set_rows(week_brawler_rows())
        self.brawler_card.fit()
        self.hour_card.set_rows(week_hour_rows())
        self.hour_card.fit()
        T.fit_stat_row(self.summary_cards.values())
        self.empty.pack_forget()
        if entries:
            self.chart.set_entries(entries)
            self.chart_card.pack(fill="x", pady=(0, T.GAP_ROW))
            self.chart_card.fit()
        else:
            self.chart_card.pack_forget()
        if not entries and not self._reading:
            self.empty.pack(fill="x")
        for entry in entries:
            row = HistoryRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry)
            self.rows.append(row)
