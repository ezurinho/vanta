"""The History page and its flat cards."""
from __future__ import annotations

import tkinter as tk

from ...core.history import (
    scan_history,
    week_brawler_rows,
    week_hour_rows,
    week_mode_rows,
    week_recent_form,
    week_records,
    week_streaks,
    week_trophy_brawler_rows,
    week_trophy_drawdown,
    week_trophy_hour_rows,
    week_trophy_rows,
    week_trophy_weekday_rows,
    week_win_trend,
    week_win_weekday_rows,
)
from ...core.history_rows import write_history_csv
from ...core.recap import write_week_recap
from ...core.report import write_session_summary
from ...core.resources import logs_dir
from .. import theme as T
from ..ui_jobs import PageJobs
from ..ui_section import card_title
from ..ui_shell import EmptyState, PageHeader
from ..ui_tokens import GUTTER, GUTTER_X, fmt_count, fmt_duration, fmt_size
from ..ui_widgets import HistoryRow
from .draft_card import DraftCard
from .history_cards import (
    BrawlerWeekCard,
    HourWeekCard,
    LiveHistoryCard,
    ModeWeekCard,
    RecentFormCard,
    RecordsCard,
    StreaksCard,
    TrophyBrawlerCard,
    TrophyDrawdownCard,
    TrophyGoalCard,
    TrophyHourCard,
    TrophyUnderwaterCard,
    TrophyWeekCard,
    TrophyWeekdayCard,
    WinTrendCard,
    WinWeekdayCard,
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
        self._narrow = False
        self._header_buttons = []
        for text, command, width, icon_name in (
                (app.t("history.open_folder"), app.open_logs, 108, "folder"),
                (app.t("history.export"), self._export, 108, "disk"),
                (app.t("history.summary"), self._summary, 96, "disk"),
                (app.t("history.recap"), self._recap, 104, None)):
            button = T.Button(self.header.right, text, command,
                              variant="ghost", width=width,
                              height=T.BUTTON_H, icon_name=icon_name,
                              font_size=T.SMALL)
            button.pack(side="right", padx=(0, T.GAP_ROW) if self._header_buttons else 0)
            self._header_buttons.append(button)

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
        self.bind("<Configure>", self._fit_width, add="+")
        # A log with unreadable fields still counts as a session; say how many
        # so the totals do not look complete on damaged data.
        self.damaged = T.label(self.summary, "", T.SMALL, fg=T.MUTED, bg=T.STAGE)
        self.damaged.grid(row=1, column=0, columnspan=7, sticky="w")
        self.damaged.grid_remove()

        # The cards outgrow the 700 px window: 2,546 px of them in a 522 px
        # list. The list is a real viewport now: the canvas owns the scroll,
        # the rail shows where the reader is, and the wheel and the keyboard
        # move the same region. The header and the totals stay in place.
        self.scroll = tk.Frame(self, bg=T.STAGE)
        self.scroll.grid(row=2, column=0, sticky="nsew", padx=gx,
                         pady=(0, pad))
        self.rail = T.ScrollRail(self.scroll, self._scroll_cards, width=10,
                                 bg=T.STAGE)
        self.rail.pack(side="right", fill="y")
        self.view = tk.Canvas(self.scroll, bg=T.STAGE, highlightthickness=1,
                              highlightbackground=T.STAGE,
                              highlightcolor=T.FOCUS, bd=0, height=1,
                              takefocus=True, yscrollcommand=self.rail.set)
        self.view.pack(side="left", fill="both", expand=True)
        self.list = tk.Frame(self.view, bg=T.STAGE)
        self._list_window = self.view.create_window(0, 0, window=self.list,
                                                    anchor="nw")
        self.view.bind("<Configure>", self._resize_cards, add="+")
        self.list.bind("<Configure>",
                       lambda _e: self._scroll_region(), add="+")
        for sequence in ("<Down>", "<Up>", "<Next>", "<Prior>",
                         "<Home>", "<End>"):
            self.view.bind(sequence, self._key_cards, add="+")
        self.view.bind("<Button-1>", lambda _e: self.view.focus_set(),
                       add="+")
        # The wheel fires on the child under the pointer, not on this page.
        # One window binding checks the pointer against the viewport, so the
        # cards need no per-widget copy and no other page steals the notch.
        top = self.winfo_toplevel()
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            top.bind(sequence, self._wheel_cards, add="+")
        self.draft_card = DraftCard(self.list, app)
        self.draft_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.live_card = LiveHistoryCard(self.list, app)
        self.live_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_card = TrophyWeekCard(self.list, app)
        self.trophy_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.drawdown_card = TrophyDrawdownCard(self.list, app)
        self.drawdown_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.underwater_card = TrophyUnderwaterCard(self.list, app)
        self.underwater_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_hour_card = TrophyHourCard(self.list, app)
        self.trophy_hour_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_weekday_card = TrophyWeekdayCard(self.list, app)
        self.trophy_weekday_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_brawler_card = TrophyBrawlerCard(self.list, app)
        self.trophy_brawler_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trophy_goal_card = TrophyGoalCard(self.list, app)
        self.trophy_goal_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.brawler_card = BrawlerWeekCard(self.list, app)
        self.brawler_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.hour_card = HourWeekCard(self.list, app)
        self.hour_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.win_weekday_card = WinWeekdayCard(self.list, app)
        self.win_weekday_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.trend_card = WinTrendCard(self.list, app)
        self.trend_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.mode_card = ModeWeekCard(self.list, app)
        self.mode_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.streaks_card = StreaksCard(self.list, app)
        self.streaks_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.records_card = RecordsCard(self.list, app)
        self.records_card.pack(fill="x", pady=(0, T.GAP_ROW))
        self.recent_card = RecentFormCard(self.list, app)
        self.recent_card.pack(fill="x", pady=(0, T.GAP_ROW))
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

    def _recap(self):
        """Copy a short seven-day recap to the clipboard and save it."""
        goal = self.app.settings.get("match_goal", 0)
        try:
            result = write_week_recap(self.entries, goal=goal,
                                      directory=logs_dir())
        except OSError as exc:
            self.app._log(self.app.t("log.recap_failed", error=exc), "err")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(result["text"])
            self.update_idletasks()
        except tk.TclError:
            pass
        self.app._log(self.app.t("log.recap", path=result["path"]), "dim")

    def _summary(self):
        """Write a markdown and JSON summary of the sessions this page read."""
        if not self.entries:
            self.app._log(self.app.t("log.summary_empty"), "dim")
            return
        try:
            result = write_session_summary(self.entries, logs_dir())
        except OSError as exc:
            self.app._log(self.app.t("log.session_summary_failed", error=exc), "err")
            return
        self.app._log(self.app.t("log.session_summary", path=result["markdown"]), "dim")

    def _retry(self):
        self.error.pack_forget()
        self.loading.pack(fill="x")
        self.reload_async()
    def _scroll_cards(self, *args):
        self.view.yview(*args)

    def _scroll_region(self):
        """The canvas region is the card stack, not the viewport."""
        if not self.list.winfo_exists():
            return
        width = max(self.view.winfo_width(), self.list.winfo_reqwidth())
        self.view.configure(scrollregion=(
            0, 0, width, max(1, self.list.winfo_reqheight())))

    def _fit_width(self, event=None):
        """Fold History chrome and the totals when the page is phone-narrow.

        The desktop floor is 1120 px, but the render suite also checks 390.
        Under 560 px the four fixed header buttons and the four-up totals
        row do not fit the 326 px content column, so the buttons step aside
        (the command palette still reaches the actions) and the totals
        become a 2x2 grid instead of clipping at the right edge.
        """
        width = int(event.width) if event is not None else self.winfo_width()
        narrow = width < 560
        if narrow == self._narrow:
            return
        self._narrow = narrow
        for button in self._header_buttons:
            if narrow:
                button.pack_forget()
            else:
                button.pack_forget()
        if not narrow:
            for index, button in enumerate(self._header_buttons):
                button.pack(side="right",
                            padx=(0, T.GAP_ROW) if index else 0)
        keys = ("sessions", "time", "frames", "disk")
        for col in range(7):
            self.summary.grid_columnconfigure(col, weight=0, minsize=0,
                                              uniform="")
        if narrow:
            for col in (0, 2):
                self.summary.grid_columnconfigure(col, weight=1, uniform="hist")
            self.summary.grid_columnconfigure(1, minsize=T.GAP_CARD)
            for index, key in enumerate(keys):
                self.summary_cards[key].grid_configure(
                    row=index // 2, column=(index % 2) * 2, sticky="nsew")
            self.damaged.grid_configure(row=2, column=0, columnspan=3,
                                        pady=(T.GAP_ROW, 0))
        else:
            for index, key in enumerate(keys):
                self.summary.grid_columnconfigure(index * 2, weight=1,
                                                  uniform="hist")
                if index:
                    self.summary.grid_columnconfigure(index * 2 - 1,
                                                      minsize=T.GAP_CARD)
                self.summary_cards[key].grid_configure(
                    row=0, column=index * 2, sticky="nsew")
            self.damaged.grid_configure(row=1, column=0, columnspan=7, pady=0)
        self.summary.update_idletasks()
        T.fit_stat_row(self.summary_cards.values())

    def _resize_cards(self, event):
        self.view.itemconfigure(self._list_window, width=max(1, event.width))
        self._scroll_region()

    def _wheel_cards(self, event):
        """Scroll only while the pointer is over the visible History list."""
        if self.app.current_page != "history" or not self.winfo_ismapped():
            return None
        left, top = self.view.winfo_rootx(), self.view.winfo_rooty()
        right = left + self.view.winfo_width()
        bottom = top + self.view.winfo_height()
        if not (left <= event.x_root < right and top <= event.y_root < bottom):
            return None
        if getattr(event, "num", None) == 4:
            step = -1
        elif getattr(event, "num", None) == 5:
            step = 1
        else:
            step = -1 if getattr(event, "delta", 0) > 0 else 1
        self.view.yview_scroll(3 * step, "units")
        return "break"

    def _key_cards(self, event):
        """Arrows, Page Up/Down, Home and End move the same list."""
        key = event.keysym
        if key == "Home":
            self.view.yview_moveto(0.0)
        elif key == "End":
            self.view.yview_moveto(1.0)
        else:
            step = {"Down": 1, "Up": -1, "Next": 6, "Prior": -6}.get(key, 0)
            if step:
                self.view.yview_scroll(step, "units")
        return "break"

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
        self.draft_card.refresh()
        self.draft_card.fit()
        self.live_card.set_entries(entries)
        self.live_card.refresh()
        self.live_card.fit()
        trophy_rows = week_trophy_rows()
        self.trophy_card.set_rows(trophy_rows)
        self.trophy_card.fit()
        drawdown = week_trophy_drawdown()
        self.drawdown_card.set_rows(drawdown)
        self.drawdown_card.fit()
        self.underwater_card.set_rows(drawdown)
        self.underwater_card.fit()
        self.trophy_hour_card.set_rows(week_trophy_hour_rows())
        self.trophy_hour_card.fit()
        self.trophy_weekday_card.set_rows(week_trophy_weekday_rows())
        self.trophy_weekday_card.fit()
        self.trophy_brawler_card.set_rows(week_trophy_brawler_rows())
        self.trophy_brawler_card.fit()
        self.trophy_goal_card.set_rows(
            trophy_rows, self.app.settings.get("trophy_goal", 0))
        self.trophy_goal_card.fit()
        self.brawler_card.set_rows(week_brawler_rows())
        self.brawler_card.fit()
        self.hour_card.set_rows(week_hour_rows())
        self.hour_card.fit()
        self.win_weekday_card.set_rows(week_win_weekday_rows())
        self.win_weekday_card.fit()
        self.trend_card.set_data(week_win_trend())
        self.trend_card.fit()
        self.mode_card.set_rows(week_mode_rows())
        self.mode_card.fit()
        self.recent_card.set_rows(week_recent_form())
        self.recent_card.fit()
        self.streaks_card.set_stats(week_streaks())
        self.streaks_card.fit()
        self.records_card.set_stats(week_records())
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
        # The cards were fitted above; the stack's own request is the scroll
        # region, so a reload cannot leave the viewport at the old height.
        self.list.update_idletasks()
        self._scroll_region()
