"""The recorded sessions: totals and the last seven."""
from __future__ import annotations

import tkinter as tk

from ...core.history import scan_history
from .. import theme as T
from ..ui_jobs import PageJobs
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
        T.fit_stat_row(self.summary_cards.values())
        if not entries and not self._reading:
            self.empty.pack(fill="x")
        else:
            self.empty.pack_forget()
        for entry in entries:
            row = HistoryRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry)
            self.rows.append(row)
