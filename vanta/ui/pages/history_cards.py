"""The recorded sessions: totals and the last seven."""
from __future__ import annotations

import time
import tkinter as tk

from ...core.history_week import (
    best_brawler,
    best_trophy_weekday,
    summarize_trophy_underwater,
    worst_trophy_weekday,
)
from ...core.trophygoal import goal_streak, goal_week, normalise_goal
from .. import theme as T
from ..ui_section import card_title
from ..ui_session_history import lobby_alert_seconds, record_text
from ..ui_tokens import (
    fmt_count,
    fmt_duration,
)
from .history_charts import (
    BrawlerWeekChart,
    HourWeekChart,
    ModeWeekChart,
    RecentFormChart,
    TrophyBrawlerChart,
    TrophyDrawdownChart,
    TrophyGoalChart,
    TrophyHourHeatmap,
    TrophyUnderwaterChart,
    TrophyWeekChart,
    WinTrendChart,
    WinWeekdayChart,
)


def mode_summary(app, rows) -> str:
    """The one sentence above the mode chart: the takeaway, not the title.

    A mode needs three decided matches before it can be called best; a
    single lucky match would otherwise wear the label. With no such mode,
    the line states how many modes and matches the bars cover. The chart is
    the only visual carrier, so this line is also its text alternative.
    """
    rows = [row for row in rows or [] if int(row.get("matches") or 0) > 0]
    if not rows:
        return app.t("history.modes.none")
    total = sum(int(row.get("matches") or 0) for row in rows)
    best = None
    for row in rows:
        if int(row["matches"]) < 3:
            continue
        if best is None or (float(row.get("rate") or 0),
                            int(row["matches"])) > (
                                float(best.get("rate") or 0),
                                int(best["matches"])):
            best = row
    if best is None:
        return app.t("history.modes.count", modes=len(rows), matches=total)
    return app.t("history.modes.best", mode=best["mode"],
                 rate=round(float(best["rate"]) * 100), matches=total)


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


class TrophyDrawdownCard(T.Panel):
    """The cumulative trophy line and its fall from the running peak."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.drawdown.title"))
        self.sub = tk.Label(head, text=app.t("history.drawdown.sub"),
                            bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        self.chart = TrophyDrawdownChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, data):
        data = data if isinstance(data, dict) else {}
        self.chart.set_data(data)
        if not data.get("known_days"):
            self.sub.config(text=self.app.t("history.drawdown.none"))
            return
        self.sub.config(
            text=self.app.t("history.drawdown.sub")
            + " \u00b7 max " + "%+d" % int(data.get("max_drawdown") or 0)
            + " \u00b7 now " + "%+d" % int(data.get("current_drawdown") or 0))


class TrophyUnderwaterCard(T.Panel):
    """The time and depth the farm ledger spent below its running peak."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.underwater.title"))
        tk.Label(head, text=app.t("history.underwater.sub"), bg=T.SURFACE,
                 fg=T.DIM, font=T.font(T.EYEBROW)).pack(side="right")
        self.sub = tk.Label(self.body, text="", bg=T.SURFACE, fg=T.MUTED,
                            anchor="w", font=T.font(T.SMALL))
        self.sub.pack(fill="x", pady=(4, 0))
        self.chart = TrophyUnderwaterChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, data):
        summary = summarize_trophy_underwater(data)
        self.chart.set_data(summary)
        if not summary["known_days"]:
            self.sub.config(text=self.app.t("history.underwater.none"))
            return
        self.sub.config(text=self.app.t(
            "history.underwater.summary",
            days=summary["underwater_days"], known=summary["known_days"],
            longest=summary["longest_days"], current=summary["current_days"]))


class TrophyWeekdayCard(T.Panel):
    """Average trophies per match for each weekday."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.weekday.title"))
        self.sub = tk.Label(head, text=app.t("history.weekday.sub"), bg=T.SURFACE,
                            fg=T.DIM, font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        self.chart = TrophyWeekChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)
        best = best_trophy_weekday(rows)
        text = self.app.t("history.weekday.sub")
        if best:
            text += " · " + self.app.t("history.weekday.best", day=best["label"],
                                       net="%+d" % int(best["trophies"]))
            worst = worst_trophy_weekday(rows)
            if worst and worst["label"] != best["label"]:
                text += " · " + self.app.t(
                    "history.weekday.worst", day=worst["label"],
                    net="%+d" % int(worst["trophies"]))
        self.sub.config(text=text)


class TrophyBrawlerCard(T.Panel):
    """Net trophies by brawler from the farm ledger."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.trophy_brawlers.title"))
        self.sub = tk.Label(head, text=app.t("history.trophy_brawlers.sub"),
                            bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        self.chart = TrophyBrawlerChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)
        text = self.app.t("history.trophy_brawlers.sub")
        best = None
        for row in rows or []:
            if int(row.get("trophies") or 0) > 0 and (
                    best is None or row["trophies"] > best["trophies"]):
                best = row
        if best is not None:
            text += " · " + self.app.t(
                "history.trophy_brawlers.top",
                brawler=best.get("name") or best.get("brawler") or "",
                value="%+d" % int(best["trophies"]))
        self.sub.config(text=text)


class TrophyGoalCard(T.Panel):
    """The last seven days against the daily trophy goal."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.trophy_goal.title"))
        self.sub = tk.Label(head, text=app.t("history.trophy_goal.sub"),
                            bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        self.chart = TrophyGoalChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows, goal=0):
        self.chart.set_rows(rows, goal)
        goal = normalise_goal(goal)
        if not goal:
            self.sub.config(text=self.app.t("history.trophy_goal.off"))
            return
        week = goal_week(rows, goal)
        if not week["known_days"]:
            self.sub.config(text=self.app.t("history.trophy_goal.none"))
            return
        text = self.app.t("history.trophy_goal.sub")
        text += " \u00b7 " + self.app.t("history.trophy_goal.met",
                                        met=week["met"],
                                        total=len(week["cells"]))
        streak = goal_streak(rows, goal)
        if streak["days"]:
            text += " \u00b7 " + self.app.t("history.trophy_goal.streak",
                                            days=streak["days"])
        self.sub.config(text=text)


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
        self.sub = tk.Label(head, text=app.t("history.brawlers.sub"), bg=T.SURFACE,
                            fg=T.DIM, font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        self.chart = BrawlerWeekChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)
        best = best_brawler(rows)
        text = self.app.t("history.brawlers.sub")
        if best:
            text += " · " + self.app.t("history.brawlers.best", brawler=best["brawler"],
                                       rate=int(round((best["rate"] or 0) * 100)))
        self.sub.config(text=text)


class WinWeekdayCard(T.Panel):
    """Win rate by weekday, with the best day in the header."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, "win rate by weekday")
        self.sub = tk.Label(head, text="last 7 days \u00b7 local", bg=T.SURFACE,
                            fg=T.DIM, font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        self.chart = WinWeekdayChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, rows):
        self.chart.set_rows(rows)
        best = None
        for row in rows or []:
            if row.get("matches") and row.get("rate") is not None:
                if best is None or float(row["rate"]) > float(best["rate"]):
                    best = row
        text = "last 7 days \u00b7 local"
        if best is not None:
            text += " \u00b7 best %s %d%%" % (best["label"], round(float(best["rate"]) * 100))
        self.sub.config(text=text)


class ModeWeekCard(T.Panel):
    """Win rate by mode, with the saved rows as a keyboard table.

    The chart is the fast read; the table is the same data in text, opened
    by its own button and closed with the same button or Escape. The table
    is not a decoration: it is the accessible alternative to the bars.
    """

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        self._rows = []
        self._table_on = False
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.modes.title"))
        self.table_button = T.Button(
            head, app.t("history.modes.table"), self._toggle_table,
            variant="ghost", width=58, height=T.BUTTON_H_TINY,
            icon_name="logs", font_size=T.EYEBROW)
        self.table_button.pack(side="right")
        self.table_button.bind("<Escape>", self._hide_table, add="+")
        self.sub = tk.Label(self.body, text=app.t("history.modes.sub"),
                            bg=T.SURFACE, fg=T.MUTED, anchor="w",
                            justify="left", font=T.font(T.EYEBROW))
        self.sub.pack(fill="x", pady=(4, 0))
        self.chart = ModeWeekChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))
        self.table = tk.Frame(self.body, bg=T.SURFACE)
        self.table.grid_columnconfigure(0, weight=1)
        for column in (1, 2, 3):
            self.table.grid_columnconfigure(column, minsize=54)

    def set_rows(self, rows):
        self._rows = list(rows or [])
        self.chart.set_rows(self._rows)
        self.sub.config(text=mode_summary(self.app, self._rows))
        if self._table_on:
            self._fill_table()

    def _toggle_table(self):
        if self._table_on:
            self._hide_table()
        else:
            self._show_table()

    def _show_table(self):
        self._table_on = True
        self._fill_table()
        self.table_button.set_label(self.app.t("history.modes.hide"))
        self.table.pack(fill="x", pady=(4, 0))
        self.fit()

    def _hide_table(self, _event=None):
        self._table_on = False
        self.table.pack_forget()
        self.table_button.set_label(self.app.t("history.modes.table"))
        self.fit()

    def _fill_table(self):
        for child in self.table.winfo_children():
            child.destroy()
        headers = (self.app.t("history.modes.mode"),
                   self.app.t("history.modes.matches"),
                   self.app.t("history.modes.wins"),
                   self.app.t("history.modes.rate"))
        for column, text in enumerate(headers):
            tk.Label(self.table, text=text, bg=T.SURFACE, fg=T.DIM,
                     anchor="w" if column == 0 else "e",
                     font=T.font(T.EYEBROW, "bold")).grid(
                         row=0, column=column, sticky="ew", padx=(0, 6))
        rule = tk.Frame(self.table, bg=T.LINE_SOFT, height=1)
        rule.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(2, 2))
        if not self._rows:
            tk.Label(self.table, text=self.app.t("history.modes.none"),
                     bg=T.SURFACE, fg=T.DIM, anchor="w",
                     font=T.font(T.EYEBROW)).grid(
                         row=2, column=0, columnspan=4, sticky="ew")
            return
        for index, row in enumerate(self._rows, start=2):
            rate = round(float(row.get("rate") or 0) * 100)
            values = (row.get("mode", ""), int(row.get("matches") or 0),
                      int(row.get("wins") or 0), "%d%%" % rate)
            for column, value in enumerate(values):
                tk.Label(self.table, text=str(value), bg=T.SURFACE,
                         fg=T.TEXT if column == 0 else T.MUTED,
                         anchor="w" if column == 0 else "e",
                         font=T.font(T.EYEBROW)).grid(
                             row=index, column=column, sticky="ew",
                             padx=(0, 6))


class WinTrendCard(T.Panel):
    """The last 14 days as a line, with a text table for the same rows.

    The header says the two-week comparison in words. The table lists every
    day, including a quiet one, so the chart is never the only carrier of
    the data.
    """

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        self._data = {}
        self._table_on = False
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.trend.title"))
        self.table_button = T.Button(
            head, app.t("history.modes.table"), self._toggle_table,
            variant="ghost", width=58, height=T.BUTTON_H_TINY,
            icon_name="logs", font_size=T.EYEBROW)
        self.table_button.pack(side="right")
        self.table_button.bind("<Escape>", self._hide_table, add="+")
        self.sub = tk.Label(self.body, text=app.t("history.trend.none"),
                            bg=T.SURFACE, fg=T.MUTED, anchor="w",
                            justify="left", font=T.font(T.EYEBROW))
        self.sub.pack(fill="x", pady=(4, 0))
        self.chart = WinTrendChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))
        self.table = tk.Frame(self.body, bg=T.SURFACE)
        self.table.grid_columnconfigure(0, weight=1)
        for column in (1, 2, 3):
            self.table.grid_columnconfigure(column, minsize=54)

    def set_data(self, data):
        self._data = data if isinstance(data, dict) else {}
        self.chart.set_rows(self._data.get("rows") or [])
        self.sub.config(text=self._summary())
        if self._table_on:
            self._fill_table()

    def _summary(self):
        this = self._data.get("this_week") or {}
        last = self._data.get("last_week") or {}
        this_rate = this.get("rate")
        last_rate = last.get("rate")
        if this_rate is None and last_rate is None:
            return self.app.t("history.trend.none")
        if this_rate is None:
            return self.app.t("history.trend.none_this",
                              last=round(float(last_rate) * 100))
        if last_rate is None:
            return self.app.t("history.trend.single",
                              this=round(float(this_rate) * 100),
                              matches=int(this.get("matches") or 0))
        delta = float(this_rate) - float(last_rate)
        points = int(round(delta * 100))
        if points == 0:
            change = self.app.t("history.trend.same")
        else:
            change = self.app.t("history.trend.points",
                                value="%+d" % points)
        return self.app.t("history.trend.compare",
                          this=round(float(this_rate) * 100),
                          last=round(float(last_rate) * 100),
                          change=change)

    def _toggle_table(self):
        if self._table_on:
            self._hide_table()
        else:
            self._show_table()

    def _show_table(self):
        self._table_on = True
        self._fill_table()
        self.table_button.set_label(self.app.t("history.modes.hide"))
        self.table.pack(fill="x", pady=(4, 0))
        self.fit()

    def _hide_table(self, _event=None):
        self._table_on = False
        self.table.pack_forget()
        self.table_button.set_label(self.app.t("history.modes.table"))
        self.fit()

    def _fill_table(self):
        for child in self.table.winfo_children():
            child.destroy()
        headers = (self.app.t("history.trend.day"),
                   self.app.t("history.modes.matches"),
                   self.app.t("history.modes.wins"),
                   self.app.t("history.modes.rate"))
        for column, text in enumerate(headers):
            tk.Label(self.table, text=text, bg=T.SURFACE, fg=T.DIM,
                     anchor="w" if column == 0 else "e",
                     font=T.font(T.EYEBROW, "bold")).grid(
                         row=0, column=column, sticky="ew", padx=(0, 6))
        tk.Frame(self.table, bg=T.LINE_SOFT, height=1).grid(
            row=1, column=0, columnspan=4, sticky="ew", pady=(2, 2))
        rows = self._data.get("rows") or []
        if not rows:
            tk.Label(self.table, text=self.app.t("history.trend.none"),
                     bg=T.SURFACE, fg=T.DIM, anchor="w",
                     font=T.font(T.EYEBROW)).grid(
                         row=2, column=0, columnspan=4, sticky="ew")
            return
        for index, row in enumerate(rows, start=2):
            rate = row.get("rate")
            values = ("%s %s" % (row.get("weekday", ""), row.get("label", "")),
                      int(row.get("matches") or 0),
                      int(row.get("wins") or 0),
                      "\u2014" if rate is None else "%d%%" % round(float(rate) * 100))
            for column, value in enumerate(values):
                tk.Label(self.table, text=str(value), bg=T.SURFACE,
                         fg=T.TEXT if row.get("matches") else T.DIM,
                         anchor="w" if column == 0 else "e",
                         font=T.font(T.EYEBROW)).grid(
                             row=index, column=column, sticky="ew", padx=(0, 6))


class RecentFormCard(T.Panel):
    """The last ten decided matches as a flat W/L strip."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.recent.title"))
        self.sub = tk.Label(head, text=app.t("history.recent.sub"),
                            bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        self.chart = RecentFormChart(self.body, app)
        self.chart.pack(fill="x", pady=(2, 0))

    def set_rows(self, form):
        form = form if isinstance(form, dict) else {}
        rows = form.get("rows") or []
        self.chart.set_rows(rows)
        if not rows:
            self.sub.config(text=self.app.t("history.recent.none"))
            return
        rate = form.get("rate")
        text = self.app.t(
            "history.recent.score", wins=form.get("wins", 0),
            losses=form.get("losses", 0),
            rate=round(float(rate) * 100) if rate is not None else 0)
        streak = form.get("streak")
        if streak:
            text += " \u00b7 " + self.app.t("history.recent.streak",
                                           streak=streak)
        self.sub.config(text=text)


class StreaksCard(T.Panel):
    """Best win run, worst loss run and the current streak, in three cells."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.streaks.title"))
        self.sub = tk.Label(head, text=app.t("history.streaks.none"),
                            bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        row = tk.Frame(self.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(2, 0))
        self.cells = {}
        for key, label_key in (("best_win", "history.streaks.best_win"),
                               ("worst_loss", "history.streaks.worst_loss"),
                               ("current", "history.streaks.current")):
            cell = tk.Frame(row, bg=T.SURFACE)
            cell.pack(side="left", fill="x", expand=True)
            value = tk.Label(cell, text="\u2014", bg=T.SURFACE, fg=T.DIM,
                             anchor="w", font=T.font(T.TITLE, "bold"))
            value.pack(anchor="w")
            tk.Label(cell, text=app.t(label_key), bg=T.SURFACE, fg=T.DIM,
                     anchor="w", font=T.font(T.EYEBROW)).pack(anchor="w")
            self.cells[key] = value

    def set_stats(self, stats):
        stats = stats if isinstance(stats, dict) else {}
        if not stats.get("matches"):
            for cell in self.cells.values():
                cell.configure(text="\u2014", fg=T.DIM)
            self.sub.config(text=self.app.t("history.streaks.none"))
            return
        self.sub.config(text=self.app.t("history.streaks.sub",
                                        n=int(stats.get("matches") or 0)))
        self.cells["best_win"].configure(
            text=str(int(stats.get("best_win") or 0)), fg=T.TEXT)
        self.cells["worst_loss"].configure(
            text=str(int(stats.get("worst_loss") or 0)), fg=T.TEXT)
        self.cells["current"].configure(
            text=stats.get("current") or "\u2014", fg=T.TEXT)


class RecordsCard(T.Panel):
    """The all-time personal records from every indexed session."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("history.records.title"))
        self.sub = tk.Label(head, text=app.t("history.records.none"),
                            bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.EYEBROW))
        self.sub.pack(side="right")
        grid = tk.Frame(self.body, bg=T.SURFACE)
        grid.pack(fill="x", pady=(2, 0))
        for column in range(3):
            grid.columnconfigure(column, weight=1, uniform="records")
        self.cells = {}
        for index, (key, label_key) in enumerate((
                ("longest", "history.records.longest"),
                ("fastest_win", "history.records.fastest_win"),
                ("biggest_day", "history.records.biggest_day"),
                ("best_day", "history.records.best_day"),
                ("most_kills", "history.records.most_kills"),
                ("most_damage", "history.records.most_damage"))):
            cell = tk.Frame(grid, bg=T.SURFACE)
            cell.grid(row=index // 3, column=index % 3, sticky="nsew")
            value = tk.Label(cell, text="—", bg=T.SURFACE, fg=T.DIM,
                             anchor="w", font=T.font(T.TITLE, "bold"))
            value.pack(anchor="w")
            detail = tk.Label(cell, text="", bg=T.SURFACE, fg=T.DIM,
                              anchor="w", font=T.font(T.EYEBROW))
            detail.pack(anchor="w")
            tk.Label(cell, text=app.t(label_key), bg=T.SURFACE, fg=T.DIM,
                     anchor="w", font=T.font(T.EYEBROW)).pack(anchor="w")
            self.cells[key] = (value, detail)

    def _row(self, key, value, detail):
        """One cell: the number and the day (and mode) it happened."""
        value_label, detail_label = self.cells[key]
        if value is None:
            value_label.configure(text="—", fg=T.DIM)
            detail_label.configure(text="")
            return
        value_label.configure(text=value, fg=T.TEXT)
        detail_label.configure(
            text=detail or "", fg=T.DIM)

    def set_stats(self, stats):
        stats = stats if isinstance(stats, dict) else {}
        if not stats.get("matches"):
            for value, detail in self.cells.values():
                value.configure(text="—", fg=T.DIM)
                detail.configure(text="")
            self.sub.config(text=self.app.t("history.records.none"))
            return
        self.sub.config(text=self.app.t("history.records.sub",
                                        n=int(stats.get("matches") or 0)))

        def when(row):
            parts = [str(row.get("date") or ""),
                     str(row.get("mode") or "")]
            return " · ".join(part for part in parts if part)

        longest = stats.get("longest")
        self._row("longest",
                  fmt_duration(longest["seconds"]) if longest else None,
                  when(longest) if longest else "")
        fastest = stats.get("fastest_win")
        self._row("fastest_win",
                  fmt_duration(fastest["seconds"]) if fastest else None,
                  when(fastest) if fastest else "")
        biggest = stats.get("biggest_day")
        self._row("biggest_day",
                  fmt_count(int(biggest["matches"])) if biggest else None,
                  self.app.t("history.records.day", date=biggest["date"],
                             wins=int(biggest["wins"]),
                             losses=int(biggest["losses"]))
                  if biggest else "")
        best = stats.get("best_day")
        self._row("best_day",
                  "%d%%" % round(float(best["rate"]) * 100) if best else None,
                  self.app.t("history.records.day", date=best["date"],
                             wins=int(best["wins"]),
                             losses=int(best["losses"]))
                  if best else "")
        kills = stats.get("most_kills")
        self._row("most_kills",
                  fmt_count(int(kills["value"])) if kills else None,
                  when(kills) if kills else "")
        damage = stats.get("most_damage")
        self._row("most_damage",
                  fmt_count(int(damage["value"])) if damage else None,
                  when(damage) if damage else "")
        self.fit()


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


