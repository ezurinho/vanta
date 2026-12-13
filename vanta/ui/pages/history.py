"""The History page and its flat cards."""
from __future__ import annotations

import tkinter as tk

from ...core.history import (
    scan_history,
    week_brawler_rows,
    week_hour_rows,
    week_trophy_hour_rows,
    week_trophy_rows,
    week_trophy_weekday_rows,
)
from ...core.history_rows import write_history_csv
from ...core.resources import logs_dir
from .. import theme as T
from ..ui_jobs import PageJobs
from ..ui_section import card_title
from ..ui_shell import EmptyState, PageHeader
from ..ui_tokens import GUTTER, GUTTER_X, fmt_count, fmt_duration, fmt_size
from ..ui_widgets import HistoryRow
from .history_cards import (
    BrawlerWeekCard,
    HourWeekCard,
    LiveHistoryCard,
    TrophyHourCard,
    TrophyWeekCard,
    TrophyWeekdayCard,
)
from .history_charts import (
    SessionChart,
)
from .history_state import history_placeholder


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
        # The rows the page shows are also the rows a reader can take away.
        # Packed after the folder button, so it sits to its left.
        T.Button(self.header.right, app.t("history.export"), self._export,
                 variant="ghost", width=108, height=T.BUTTON_H,
                 icon_name="disk", font_size=T.SMALL).pack(
                     side="right", padx=(0, T.GAP_ROW))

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
        # A log with unreadable fields still counts as a session; say how many
        # so the totals do not look complete on damaged data.
        self.damaged = T.label(self.summary, "", T.SMALL, fg=T.MUTED, bg=T.STAGE)
        self.damaged.grid(row=1, column=0, columnspan=7, sticky="w")
        self.damaged.grid_remove()

        self.list = tk.Frame(self, bg=T.STAGE)
        self.list.grid(row=2, column=0, sticky="nsew", padx=gx,
                        pady=(0, pad))
        self.live_card = LiveHistoryCard(self.list, app)
        self.live_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_card = TrophyWeekCard(self.list, app)
        self.trophy_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_hour_card = TrophyHourCard(self.list, app)
        self.trophy_hour_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_weekday_card = TrophyWeekdayCard(self.list, app)
        self.trophy_weekday_card.pack(fill="x", pady=(0, T.GAP_ROW))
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
        # A scan that fails is not an empty folder: the page says so and
        # offers the scan again, instead of pointing at Start.
        self.error = EmptyState(
            self.list, "history", app.t("empty.history.error.title"),
            app.t("empty.history.error.hint"),
            action=app.t("empty.history.retry"), command=self._retry)
        self.rows = []
        self.entries = []
        self._reading = False
        self.jobs = PageJobs(self)

    def _start(self, _event=None):
        """The empty page's own button: the thing it is waiting for."""
        self.app.start()

    def _export(self):
        """Write the sessions this page lists to a csv the user can open."""
        if not self.entries:
            self.app._log(self.app.t("log.export_empty"), "dim")
            return
        try:
            path = write_history_csv(self.entries, logs_dir())
        except OSError as exc:
            self.app._log(self.app.t("log.export_failed", error=exc), "err")
            return
        self.app._log(self.app.t("log.exported", path=path), "dim")

    def _retry(self):
        self.error.pack_forget()
        self.loading.pack(fill="x")
        self.reload_async()

    def on_show(self):
        self._reading = True
        self.error.pack_forget()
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
        self.error.pack_forget()
        if error is not None or result is None:
            self._reading = False
            block = history_placeholder(True, bool(self.rows))
            if block == "error":
                self.empty.pack_forget()
                self.error.pack(fill="x")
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
        self.error.pack_forget()
        for row in self.rows:
            row.destroy()
        self.rows = []
        self.entries = list(entries)
        self.summary_cards["sessions"].set(fmt_count(totals["sessions"]))
        self.summary_cards["time"].set(fmt_duration(totals["seconds"]))
        self.summary_cards["frames"].set(fmt_count(totals["frames"]))
        self.summary_cards["disk"].set(fmt_size(totals["size"]))
        damaged = int(totals.get("damaged") or 0)
        if damaged:
            self.damaged.configure(text=self.app.t("history.damaged", n=damaged))
            self.damaged.grid()
        else:
            self.damaged.grid_remove()
        self.live_card.set_entries(entries)
        self.live_card.refresh()
        self.live_card.fit()
        self.trophy_card.set_rows(week_trophy_rows())
        self.trophy_card.fit()
        self.trophy_hour_card.set_rows(week_trophy_hour_rows())
        self.trophy_hour_card.fit()
        self.trophy_weekday_card.set_rows(week_trophy_weekday_rows())
        self.trophy_weekday_card.fit()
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
