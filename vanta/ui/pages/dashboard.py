"""The live screen: the session, the situation and the field."""
from __future__ import annotations

import tkinter as tk

from .. import theme as T
from ..ui_shell import PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
)
from ..ui_widgets import (
    LiveCard,
    LiveStatsCard,
    QueueCard,
    SessionCard,
    SituationCard,
)


class DashboardPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        self.grid_columnconfigure(0, weight=5, uniform="dash")
        self.grid_columnconfigure(1, weight=3, uniform="dash")
        pad = GUTTER
        gx = GUTTER_X
        self.grid_rowconfigure(0, minsize=0)
        # The floors are where the extra height is split from: grid hands the
        # weights what is left after every floor is met. 224 is the smallest
        # the session and the situation can fold to (their own `_fit_*`
        # decide what they drop); 84 is the field's floor, so the dashboard
        # fits 1120x700 at 100% and at 150% and the weights then grow the
        # arena above it. The stat row needs no floor: its four cards
        # request 96 px and that request is the row.
        # Content-sized bands: at the minimum both rows fit their cards,
        # and on a taller window the extra room goes to the live field, not
        # into the session cards. The field is the page's growing surface.
        self.grid_rowconfigure(1, minsize=224, weight=1)
        self.grid_rowconfigure(3, weight=4, minsize=84)

        self.session = SessionCard(self, app)
        self.header = PageHeader(self, app.t("page.dashboard.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=(gx, gx),
                         pady=(pad, T.GAP_ROW))
        self.header.body_grid(self.session, column=0,
                              padx=(gx, T.GAP_CARD // 2), bottom=0)
        app.session_card = self.session

        self.situation = SituationCard(self, app)
        self.header.body_grid(self.situation, column=1,
                              padx=(T.GAP_CARD // 2, gx), bottom=0)
        app.situation_card = self.situation

        stats = tk.Frame(self, bg=T.STAGE)
        # The telemetry row is hidden for players (the farm strip takes its
        # place); the layout tests map it again to measure the real cards.
        self.stats_row = stats
        stats.grid(row=2, column=0, columnspan=2, sticky="nsew",
                   padx=(gx, gx), pady=(T.GAP_CONTROL, 0))
        for i in range(4):
            stats.grid_columnconfigure(i * 2, weight=1, uniform="stat")
        for i in range(3):
            stats.grid_columnconfigure(i * 2 + 1, minsize=T.GAP_CARD)
        self.fps = T.StatCard(stats, self.app.t("stat.fps"), "0", spark=True,
                              icon_name=T.METRIC_ICONS["fps"])
        self.frames = T.StatCard(stats, self.app.t("stat.frames"), "0",
                                 icon_name=T.METRIC_ICONS["rendered"])
        self.actions = T.StatCard(stats, self.app.t("stat.actions"), "0",
                                  icon_name=T.METRIC_ICONS["actions"])
        self.errors = T.StatCard(stats, self.app.t("stat.errors"), "0",
                                 icon_name=T.METRIC_ICONS["errors"])
        stats.grid_rowconfigure(0, weight=1)
        for i, card in enumerate((self.fps, self.frames, self.actions, self.errors)):
            card.grid(row=0, column=i * 2, sticky="nsew")
        app.stat_cards = (self.fps, self.frames, self.actions, self.errors)
        # The frame-rate row is debug telemetry, not the farm. Keep the
        # widgets for the Debug page and the selftest, but do not show them
        # on the player's dashboard.
        stats.grid_remove()
        stats.bind("<Configure>",
                   lambda e: T.fit_stat_row(app.stat_cards))

        # The farm strip replaces the telemetry on the main face. Cups stay
        # a dash until a result panel is read; the other numbers come from
        # the real learning file and the current pick.
        self.farm = tk.Frame(self, bg=T.STAGE)
        self.farm.grid(row=2, column=0, columnspan=2, sticky="nsew",
                       padx=(gx, gx), pady=(T.GAP_CONTROL, 0))
        for i in range(5):
            self.farm.grid_columnconfigure(i * 2, weight=1, uniform="farm")
        for i in range(4):
            self.farm.grid_columnconfigure(i * 2 + 1, minsize=T.GAP_CARD)
        self.farm_cards = (
            T.StatCard(self.farm, app.t("farm.cups"), app.t("farm.waiting"),
                       icon_name="cup"),
            T.StatCard(self.farm, app.t("farm.per_hour"), app.t("farm.waiting"),
                       icon_name="cup"),
            T.StatCard(self.farm, app.t("farm.winrate"), app.t("farm.waiting"),
                       icon_name="star"),
            T.StatCard(self.farm, app.t("farm.streak"), app.t("farm.waiting"),
                       icon_name="crown"),
            T.StatCard(self.farm, app.t("farm.brawler"), app.pick.name,
                       icon_name="target"),
        )
        for i, card in enumerate(self.farm_cards):
            card.grid(row=0, column=i * 2, sticky="nsew")
        app.farm_cards = self.farm_cards
        T.fit_stat_row(self.farm_cards)

        # One strip, two readings: cups when idle, the live run while it
        # plays. They share the row, so no card below loses height.
        self.live_stats = LiveStatsCard(self, app)
        self.live_stats.grid(row=2, column=0, columnspan=2, sticky="nsew",
                             padx=(gx, gx), pady=(T.GAP_CONTROL, 0))
        self.live_stats.grid_remove()
        app.live_stats = self.live_stats

        self.live = LiveCard(self, app)
        self.live.grid(row=3, column=0, sticky="nsew", padx=(gx, T.GAP_CARD // 2), pady=(T.GAP_CONTROL, pad))
        app.pitch = self.live.pitch
        app.live_card = self.live

        self.queue = QueueCard(self, app)
        self.queue.grid(row=3, column=1, sticky="nsew", padx=(T.GAP_CARD // 2, gx), pady=(T.GAP_CONTROL, pad))
        app.queue_card = self.queue
        # The dashboard starts hidden: this strip and the session card take
        # their map renders on the first show, not while Home is opening.

    def set_live_strip(self, live):
        """Swap the farm readings for the live ones, in the same row."""
        if live:
            if self.farm.winfo_manager():
                self.farm.grid_remove()
            if not self.live_stats.winfo_manager():
                self.live_stats.grid()
        else:
            if self.live_stats.winfo_manager():
                self.live_stats.grid_remove()
            if not self.farm.winfo_manager():
                self.farm.grid()

    def on_show(self):
        """The session header, the farm strip and the queue refresh."""
        # The result stays on the strip while the match is fresh. Coming back
        # to the page with no live session returns the farm readings.
        if self.app.runner is None and self.live_stats.winfo_manager():
            self.set_live_strip(False)
        self.session.set_map(self.app.map_id)
        summary = self.app.learning.summary()
        finished = summary.get("finished", 0)
        if finished:
            self.farm_cards[2].set("%d%%" % round(100 * summary["win_rate"]))
        else:
            self.farm_cards[2].set(self.app.t("farm.waiting"))
        if summary.get("streak"):
            self.farm_cards[3].set(str(summary["streak"]))
        else:
            self.farm_cards[3].set(self.app.t("farm.waiting"))
        self.farm_cards[4].set(self.app.pick.name)
        T.fit_stat_row(self.farm_cards)
        self.queue.refresh()
