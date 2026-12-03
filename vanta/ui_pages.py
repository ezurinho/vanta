"""The nine app pages: home, dashboard, queue, playstyles, history, logs, brawlers, profile, settings."""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk

from . import APP_NAME, __version__, resources
from . import theme as T
from .brawlers import BY_ID, ROLE_COLOR
from .history import scan_history
from .i18n import LANGUAGES
from .i18n import normalise as normalise_language
from .modes import MODES, get
from .picker import reasons_for
from .recommend import playstyle_path_for
from .resources import (
    engine_status,
    list_playstyles,
    logs_dir,
    playstyles_dirs,
)
from .sandbox import read_meta
from .ui_hero import HeroStage, HomeBackdrop
from .ui_shell import EmptyState, PageHeader
from .ui_tokens import (
    GUTTER,
    GUTTER_X,
    HOME_GAP,
    HOME_HERO_W,
    HOME_PAD,
    HOME_STAGE_W,
    fit,
    fmt_count,
    fmt_duration,
    fmt_size,
    local_description,
    local_reach,
    local_reasons,
    local_role,
)
from .ui_widgets import (
    BrawlerCard,
    CoachRow,
    FormStrip,
    HistoryRow,
    LiveCard,
    ModeRow,
    PlaystyleRow,
    QueueCard,
    SessionCard,
    SettingRow,
    SituationCard,
)


class HomePage(tk.Frame):
    """The whole app in one screen: a lit stage, a mode and one button.

    The dashboard answers every question at once, which is what an operator
    wants and what a new user cannot read. This page answers the only question
    that matters first: what does pressing this do, and what is it doing now.
    """

    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app

        self.backdrop = HomeBackdrop(self)
        self.backdrop.place(x=0, y=0, relwidth=1, relheight=1)

        # A wide control deck instead of a tall card: the stage owns the
        # left half (who plays) and the controls the right (which mode and
        # the one button), so the first screen reads in one glance. The
        # backdrop puts its copper light behind the stage and its cool one
        # behind the controls.
        hero = T.Panel(self, fill=T.SURFACE,
                       border=T.mix(T.LINE, T.ACCENT, 0.26),
                       radius=T.RADIUS_HERO, pad=HOME_PAD, bg=T.STAGE)
        hero.place(relx=0.5, rely=0.5, anchor="center", width=HOME_HERO_W)
        self.hero = hero
        body = hero.body
        columns = tk.Frame(body, bg=T.SURFACE)
        columns.pack(fill="both", expand=True)
        left = tk.Frame(columns, bg=T.SURFACE)
        left.pack(side="left", fill="y", anchor="n")
        right = tk.Frame(columns, bg=T.SURFACE)
        right.pack(side="left", fill="y", anchor="n", padx=(HOME_GAP, 0))

        self.stage = HeroStage(left, app)
        self.stage.pack(fill="x")
        T.label(left, self.app.t("home.tagline"), size=T.BODY, fg=T.MUTED,
                wraplength=HOME_STAGE_W, justify="center",
                anchor="center").pack(pady=(8, 0))

        # The pick sits on the column's foot, so both columns end together
        # at every scale.
        pick = tk.Frame(left, bg=T.SURFACE)
        pick.pack(side="bottom", pady=(12, 0))
        self.pick_avatar = tk.Canvas(pick, width=32, height=32, bg=T.SURFACE,
                                     highlightthickness=0, bd=0)
        self.pick_avatar.pack(side="left")
        names = tk.Frame(pick, bg=T.SURFACE)
        names.pack(side="left", padx=(8, 0))
        self.pick_name = T.label(names, "", size=T.BODY, weight="bold", fg=T.TEXT,
                                 bg=T.SURFACE)
        self.pick_name.pack(anchor="w")
        self.pick_file = T.label(names, "", size=T.EYEBROW, fg=T.DIM, bg=T.SURFACE)
        self.pick_file.pack(anchor="w")
        self._pick_photo = None

        # A raised switch on a card does not need its own outline: RAISED
        # lifts it one clear step (1.19:1) instead of the 1.07:1 that read as
        # flat, and a line would make the hero read as two boxes.
        mode_fill = T.RAISED
        mode_card = T.Panel(right, fill=mode_fill, border=None,
                            pad=4, bg=T.SURFACE)
        mode_card.pack(fill="x")
        row = tk.Frame(mode_card.body, bg=mode_fill)
        row.pack()
        T.IconButton(row, "chevron_left", lambda: self.step_mode(-1),
                     size=30, bg=mode_fill).pack(side="left")
        self.mode_icon = tk.Canvas(row, width=30, height=30, bg=mode_fill,
                                   highlightthickness=0, bd=0)
        self.mode_icon.pack(side="left", padx=(6, 2))
        self.mode_lbl = T.label(row, "", size=T.TITLE, weight="bold", fg=T.TEXT,
                                bg=mode_fill)
        self.mode_lbl.pack(side="left", padx=4)
        T.IconButton(row, "chevron", lambda: self.step_mode(1),
                     size=30, bg=mode_fill).pack(side="left")
        mode_card.fit()

        self.status = T.Pill(right, self.app.t("home.ready"), tone=T.MUTED,
                             bg=T.SURFACE)
        self.status.pack(pady=(10, 10))

        self.button = T.Button(right, self.app.t("home.start"), self.app.toggle,
                               variant="primary", width=HOME_STAGE_W, height=56,
                               icon_name="play", font_size=T.TITLE,
                               bg=T.SURFACE)
        self.button.pack()

        # The sandbox line stays under the button: the one promise a new
        # user must read before pressing it. It is a limit, not an action,
        # so the shield and the quiet ink keep the copper for Start.
        sandbox = tk.Frame(right, bg=T.SURFACE)
        sandbox.pack(pady=(9, 0))
        shield = tk.Canvas(sandbox, width=14, height=14, bg=T.SURFACE,
                            highlightthickness=0, bd=0)
        shield.pack(side="left", anchor="n")
        T.icon(shield, "safe", 0, 0, size=13, color=T.DIM, width=1.4)
        T.label(sandbox, self.app.t("home.sandbox"), size=T.EYEBROW,
                fg=T.MUTED, wraplength=HOME_STAGE_W - 24,
                justify="left").pack(side="left", padx=(6, 0))

        # The secondary row sits on the deck's foot, so both columns end
        # together at every scale.
        advanced = tk.Frame(right, bg=T.SURFACE, cursor="hand2")
        advanced.pack(side="bottom", pady=(12, 0))
        link = T.label(advanced, self.app.t("home.advanced"),
                       size=T.BODY, fg=T.DIM, bg=T.SURFACE)
        link.pack()

        hints = tk.Frame(right, bg=T.SURFACE)
        hints.pack(side="bottom", pady=(9, 0))
        tk.Label(hints, text=self.app.t("key.space"), bg=T.SURFACE2, fg=T.MUTED,
                 font=T.font(T.EYEBROW, face=T.MONO), padx=5, pady=1).pack(
                     side="left", anchor="n", pady=(2, 0))
        # The deck is a fixed 300 px: at 150% the key line wraps under
        # itself instead of running out of the card.
        T.label(hints, self.app.t("home.space"), size=T.EYEBROW,
                fg=T.DIM, wraplength=HOME_STAGE_W - 86,
                justify="left").pack(side="left", anchor="n", padx=(6, 0),
                                     pady=(2, 0))

        def open_advanced(_event=None):
            self.app.show_page("dashboard")
            return "break"

        def mark(on):
            link.configure(fg=T.ACCENT if on else T.DIM)

        advanced.configure(takefocus=True)
        for widget in (advanced, link):
            widget.bind("<Button-1>", open_advanced)
            widget.bind("<Enter>", lambda e: mark(True))
            widget.bind("<Leave>", lambda e: mark(False))
        # It is a link, not a canvas, so its focus cue is the copper the
        # mouse already gets, and Space follows it like a click.
        advanced.bind("<FocusIn>", lambda e: mark(True))
        advanced.bind("<FocusOut>", lambda e: mark(False))
        advanced.bind("<space>", open_advanced)
        advanced.bind("<Return>", open_advanced)

        hero.fit()
        self.sync()

    def step_mode(self, delta: int):
        ids = [mode.id for mode in MODES.values()]
        try:
            index = ids.index(self.app.mode_id)
        except ValueError:
            index = 0
        self.app.set_mode(ids[(index + delta) % len(ids)])
        self.sync()

    def on_show(self):
        self.stage.resume()
        self.sync()

    def on_hide(self):
        self.stage.pause()

    def _draw_mode_icon(self, mode):
        self.mode_icon.delete("all")
        T.rounded(self.mode_icon, 0, 0, 29, 29, 9,
                  fill=T.mix(T.SURFACE2, T.ACCENT, 0.10),
                  outline=T.mix(T.LINE, T.ACCENT, 0.18))
        T.icon(self.mode_icon, T.OBJECTIVE_ICONS.get(mode.objective, "target"),
               15, 15, size=16, color=T.ACCENT, width=1.5)

    def _draw_pick(self, brawler):
        self.pick_avatar.delete("all")
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        T.rounded(self.pick_avatar, 0, 0, 31, 31, 9,
                  fill=T.mix(T.SURFACE2, color, 0.20),
                  outline=T.mix(T.LINE, color, 0.35))
        photo = self.app.portrait(brawler.id, 26)
        if photo is not None:
            self.pick_avatar.create_image(16, 16, image=photo)
            self._pick_photo = photo
        else:
            self.pick_avatar.create_text(16, 16, text=brawler.initials,
                                         fill=color, font=T.font(T.BODY, "bold"))

    def sync(self):
        """One repaint from the app's own state, never a second copy of it."""
        running = self.app.runner is not None
        # A paused session is still a session (Stop, not Start), and it is
        # not a live one: the chip must not breathe green over a held clock.
        paused = running and bool(getattr(self.app, "paused", False))
        self.stage.set_live(running and not paused)
        self.button.set_label(self.app.t("home.stop") if running
                              else self.app.t("home.start"),
                              "stop" if running else "play")
        if paused:
            self.status.set(self.app.t("home.paused"), tone=T.ACCENT,
                            fill=T.ACCENT_TINT,
                            border=T.mix(T.LINE, T.ACCENT, 0.4))
        elif running:
            self.status.set(self.app.t("home.running"), tone=T.OK,
                            fill=T.mix(T.SURFACE, T.OK, 0.10),
                            border=T.mix(T.LINE, T.OK, 0.35))
        else:
            # At rest the Home says what the pill says: after a failure the
            # hero said «Listo» while the top of the app said «Fallida».
            pill = self.app.status_pill
            self.status.set(pill.text, tone=pill.tone,
                            fill=pill.fill or T.SURFACE,
                            border=pill.border or T.LINE_SOFT)
        mode = get(self.app.mode_id)
        self.mode_lbl.configure(text=mode.name)
        self._draw_mode_icon(mode)
        pick = getattr(self.app, "pick", None)
        if pick is not None:
            self.pick_name.configure(text=pick.name)
            self.pick_file.configure(
                text=os.path.basename(self.app.playstyle_file))
            self._draw_pick(getattr(pick, "brawler", pick))
        else:
            self.pick_name.configure(text="")
            self.pick_file.configure(text="")
            self._pick_photo = None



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
        self.grid_rowconfigure(1, minsize=224, weight=1)
        self.grid_rowconfigure(3, weight=4, minsize=84)

        self.session = SessionCard(self, app)
        self.header = PageHeader(self, app.t("page.dashboard.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=(gx, gx),
                         pady=(pad, T.GAP_ROW))
        self.session.grid(row=1, column=0, sticky="nsew", padx=(gx, T.GAP_CARD // 2), pady=(0, 0))
        app.session_card = self.session

        self.situation = SituationCard(self, app)
        self.situation.grid(row=1, column=1, sticky="nsew", padx=(T.GAP_CARD // 2, gx), pady=(0, 0))
        app.situation_card = self.situation

        stats = tk.Frame(self, bg=T.STAGE)
        stats.grid(row=2, column=0, columnspan=2, sticky="nsew",
                   padx=(gx, gx), pady=(8, 0))
        for i in range(4):
            stats.grid_columnconfigure(i * 2, weight=1, uniform="stat")
        for i in range(3):
            stats.grid_columnconfigure(i * 2 + 1, minsize=T.GAP_CARD)
        self.fps = T.StatCard(stats, self.app.t("stat.fps"), "0", spark=True)
        self.frames = T.StatCard(stats, self.app.t("stat.frames"), "0")
        self.actions = T.StatCard(stats, self.app.t("stat.actions"), "0")
        self.errors = T.StatCard(stats, self.app.t("stat.errors"), "0")
        stats.grid_rowconfigure(0, weight=1)
        for i, card in enumerate((self.fps, self.frames, self.actions, self.errors)):
            card.grid(row=0, column=i * 2, sticky="nsew")
        app.stat_cards = (self.fps, self.frames, self.actions, self.errors)
        # Spacer columns keep every card the same width (the first used to be
        # a whole gutter wider) and the row flush with the page margin.
        stats.bind("<Configure>",
                   lambda e: T.fit_stat_row(app.stat_cards))

        self.live = LiveCard(self, app)
        self.live.grid(row=3, column=0, sticky="nsew", padx=(gx, T.GAP_CARD // 2), pady=(8, pad))
        app.pitch = self.live.pitch
        app.live_card = self.live

        self.queue = QueueCard(self, app)
        self.queue.grid(row=3, column=1, sticky="nsew", padx=(T.GAP_CARD // 2, gx), pady=(8, pad))
        app.queue_card = self.queue
        self.queue.refresh()



class QueuePage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.queue.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.count = T.Pill(self.header.right,
                             app.t("page.queue.count") % len(MODES),
                             tone=T.MUTED)
        self.count.pack(side="right", pady=(2, 0))

        grid = tk.Frame(self, bg=T.STAGE)
        grid.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=gx, pady=(6, pad))
        for i in range(2):
            grid.grid_columnconfigure(i, weight=1, uniform="modes")
        for i in range(10):
            grid.grid_rowconfigure(i, weight=1, uniform="modes")
        self.rows = []
        items = list(MODES.values())
        for index, mode in enumerate(items):
            row = ModeRow(grid, app)
            row.grid(row=index % 10, column=index // 10, sticky="nsew",
                     padx=(0, 8) if index // 10 == 0 else (8, 0), pady=2)
            row.set_mode(mode, mode.id == app.mode_id)
            self.rows.append(row)

    def refresh(self):
        for row in self.rows:
            if row.mode is not None:
                row.set_mode(row.mode, row.mode.id == self.app.mode_id)



class PlaystylesPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.playstyles.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, app.t("playstyles.reload"), app.reload_playstyles,
                 variant="ghost", width=96, height=30, icon_name="refresh",
                 font_size=T.SMALL).pack(side="right", pady=(2, 0))
        T.Button(self.header.right, app.t("playstyles.open_folder"),
                 app.open_playstyles,
                 variant="quiet", width=102, height=30, icon_name="folder",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_ROW),
                                         pady=(2, 0))

        self.list = tk.Frame(self, bg=T.STAGE)
        self.list.grid(row=1, column=0, sticky="nsew", padx=gx, pady=(4, 0))
        self.empty = EmptyState(
            self.list, "playstyle", app.t("empty.playstyles.title"),
            app.t("empty.playstyles.hint"), action=app.t("empty.folder"),
            command=app.open_playstyles)
        self.note = tk.Label(self, text="", bg=T.STAGE, fg=T.DIM, font=T.font(T.EYEBROW),
                             anchor="w", justify="left")
        self.note.grid(row=2, column=0, sticky="ew", padx=gx, pady=(8, pad))
        self.note.bind("<Configure>", self._wrap_note)
        self.rows = []

    def _wrap_note(self, event):
        width = max(200, event.width - 4)
        # Tk 8.6 hands back a Tcl_Obj here on some Python builds, which int()
        # rejects even though it prints like a number.
        try:
            current = int(str(self.note.cget("wraplength")))
        except (TypeError, ValueError):
            current = -1
        if current != width:
            self.note.configure(wraplength=width)

    def on_show(self):
        self.reload()

    def reload(self):
        for row in self.rows:
            row.destroy()
        self.rows = []
        entries = list_playstyles()
        active = os.path.abspath(self.app.playstyle_file)
        for entry in entries:
            row = PlaystyleRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry, os.path.abspath(entry["path"]) == active)
            self.rows.append(row)
        if self.rows:
            self.empty.pack_forget()
        else:
            self.empty.pack(fill="x", pady=(6, 0))
        bundled = playstyles_dirs()[0]
        self.note.configure(
            text=self.app.t("playstyles.note") % (playstyles_dirs()[1], bundled))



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
                 width=108, height=30, icon_name="folder",
                 font_size=T.SMALL).pack(side="right", pady=(2, 0))

        # The same four cards the Profile shows, at the same size and in the
        # same order: a total is a total whichever page states it.
        self.summary = tk.Frame(self, bg=T.STAGE)
        self.summary.grid(row=1, column=0, sticky="ew", padx=gx,
                          pady=(T.GAP_CARD, 6))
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
            card = T.StatCard(self.summary, label_text, "\u2014")
            card.grid(row=0, column=index * 2, sticky="nsew")
            self.summary_cards[key] = card
        self.summary.bind(
            "<Configure>",
            lambda e: T.fit_stat_row(self.summary_cards.values()))
        # Kept for a reader that wants the label, not the card.
        self.summary_labels = {key: card.value
                               for key, card in self.summary_cards.items()}

        self.list = tk.Frame(self, bg=T.STAGE)
        self.list.grid(row=2, column=0, sticky="nsew", padx=gx, pady=(0, 6))
        self.empty = EmptyState(
            self.list, "history", app.t("empty.history.title"),
            app.t("empty.history.hint"), action=app.t("empty.start"),
            command=self._start)
        self.rows = []

    def _start(self, _event=None):
        """The empty page's own button: the thing it is waiting for."""
        self.app.start()

    def on_show(self):
        self.reload()

    def reload(self):
        for row in self.rows:
            row.destroy()
        self.rows = []
        entries, totals = scan_history(limit=7)
        self.summary_cards["sessions"].set(fmt_count(totals["sessions"]))
        self.summary_cards["time"].set(fmt_duration(totals["seconds"]))
        self.summary_cards["frames"].set(fmt_count(totals["frames"]))
        self.summary_cards["disk"].set(fmt_size(totals["size"]))
        T.fit_stat_row(self.summary_cards.values())
        if not entries:
            self.empty.pack(fill="x")
        else:
            self.empty.pack_forget()
        for entry in entries:
            row = HistoryRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry)
            self.rows.append(row)



class LogsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.logs.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, app.t("logs.clear"), app.clear_log,
                 variant="quiet",
                 width=72, height=30, font_size=T.SMALL).pack(side="right",
                                                              pady=(2, 0))
        T.Button(self.header.right, app.t("logs.open_folder"), app.open_logs,
                 variant="ghost", width=108, height=30, icon_name="folder",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_ROW),
                                         pady=(2, 0))

        wrap = tk.Frame(self, bg=T.STAGE)
        wrap.grid(row=1, column=0, sticky="nsew", padx=gx, pady=(0, pad))
        panel = T.Panel(wrap, pad=2)
        panel.pack(fill="both", expand=True)
        self.text = tk.Text(panel.body, bg=T.SURFACE, fg=T.MUTED, bd=0, relief="flat",
                            highlightthickness=0, font=T.font(T.BODY, face=T.MONO), padx=14, pady=12,
                            wrap="word", insertbackground=T.BG, state="disabled",
                            selectbackground=T.SURFACE3,
                            selectforeground=T.TEXT)
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("ok", foreground=T.OK)
        self.text.tag_configure("err", foreground=T.BAD)
        self.text.tag_configure("dim", foreground=T.DIM)
        self.text.tag_configure("txt", foreground=T.MUTED)
        self.text.tag_configure("hint", foreground=T.DIM)
        self.placeholder()

    def placeholder(self):
        """What the page says before the engine writes its first line.

        An empty text box reads as a page that failed to open, so the page
        says in one line what it will contain and the line is removed by the
        first real one. It is never counted as a log line, and `Clear` puts
        it back.
        """
        widget = self.text
        if widget.tag_ranges("hint"):
            return
        widget.configure(state="normal")
        widget.insert("end", self.app.t("empty.logs.hint") + "\n", "hint")
        widget.configure(state="disabled")



class BrawlersPage(tk.Frame):
    """The pick, why it won, and the whole roster as one tap-away grid."""

    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.header = PageHeader(self, app.t("page.brawlers.sub"))
        self.header.pack(fill="x", padx=gx, pady=(pad, T.GAP_ROW))
        self.hero = T.Panel(self, pad=16)
        self.hero.pack(fill="x", padx=gx, pady=(0, 6))
        b = self.hero.body

        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, app.t("brawlers.auto"), T.EYEBROW, weight="bold",
                fg=T.DIM).pack(side="left")
        self.toggle = T.Toggle(head, app.autopick, app.set_autopick)
        self.toggle.pack(side="right")
        self.badge = T.Pill(head, "AUTO", tone=T.OK)
        self.badge.pack(side="right", padx=(0, 10))
        self.unpin = T.Button(head, app.t("brawlers.unpin"),
                              lambda: app.set_pinned(""),
                              variant="ghost", width=64, height=24,
                              font_size=T.EYEBROW, bg=T.SURFACE)

        row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(7, 0))
        self.tile = tk.Canvas(row, width=58, height=58, bg=T.SURFACE,
                              highlightthickness=0, bd=0)
        self.tile.pack(side="left")
        names = tk.Frame(row, bg=T.SURFACE)
        names.pack(side="left", padx=(12, 0), fill="y")
        self.name = tk.Label(names, text="", bg=T.SURFACE, fg=T.TEXT,
                             font=T.font(T.METRIC, "bold"), anchor="w")
        self.name.pack(anchor="w")
        self.role = tk.Label(names, text="", bg=T.SURFACE, fg=T.MUTED,
                             font=T.font(T.SMALL), anchor="w")
        self.role.pack(anchor="w")
        self.why = tk.Label(names, text="", bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.SMALL), anchor="w")
        self.why.pack(anchor="w", pady=(2, 0))
        right = tk.Frame(row, bg=T.SURFACE)
        right.pack(side="right")
        self.match = tk.Label(right, text="", bg=T.SURFACE, fg=T.ACCENT,
                              font=T.font(T.HERO, "bold"), anchor="e")
        self.match.pack(anchor="e")
        self.fit_note = tk.Label(right, text="", bg=T.SURFACE, fg=T.MUTED,
                                 font=T.font(T.SMALL), anchor="e")
        self.fit_note.pack(anchor="e")
        self.next = tk.Label(right, text="", bg=T.SURFACE, fg=T.DIM,
                             font=T.font(T.EYEBROW), anchor="e")
        self.next.pack(anchor="e", pady=(2, 0))

        self.hint = tk.Label(b, text="", bg=T.SURFACE, fg=T.DIM,
                             font=T.font(T.EYEBROW), anchor="w")
        self.hint.pack(fill="x", pady=(7, 0))
        self.reco = tk.Label(b, text="", bg=T.SURFACE, fg=T.MUTED,
                             font=T.font(T.EYEBROW), anchor="w")
        self.reco.pack(fill="x", pady=(6, 0))
        self.note = tk.Label(b, text="", bg=T.SURFACE, fg=T.DIM,
                             font=T.font(T.EYEBROW), anchor="w")
        self.note.pack(fill="x", pady=(2, 0))
        # A scaled font makes the hint wider than the card: wrap it instead
        # of letting Tk cut the last words off, and let the hero re-fit the
        # canvas it sizes from the note's new height.
        self.note.bind("<Configure>", lambda e: self._wrap_note(e))
        # A packed Panel sizes from its canvas: without this the hero is 1 px.
        self.hero.fit()

        self.roster = tk.Frame(self, bg=T.STAGE)
        self.roster.pack(fill="x", padx=gx, pady=(6, pad))
        for index in range(6):
            self.roster.grid_columnconfigure(index, weight=1, uniform="col")
            self.roster.grid_rowconfigure(index, weight=0, minsize=58)
        self.cards = []
        self._faces_job = None
        self._fit_job = None
        self.bind("<Destroy>", self._stop_fit, add="+")
        self.by_id = {}
        for brawler in app.picker.roster:
            card = BrawlerCard(self.roster, brawler, app)
            self.cards.append(card)
            self.by_id[brawler.id] = card
        self._pad = pad
        self._row_h = 0
        self.bind("<Configure>", self._resize)
        self.refresh()

    def _wrap_note(self, event):
        """The note re-wraps; the hero sizes from it again, next idle."""
        width = max(200, event.width - 2)
        try:
            current = int(str(self.note.cget("wraplength")))
        except (TypeError, ValueError):
            current = -1
        if current == width:
            return
        self.note.configure(wraplength=width)
        # The hero's canvas was fitted to the note's old wrap: a new wrap
        # is new content, and the six rows re-split the new height.
        # Deferred, because a fit inside Configure would re-enter the idle
        # loop that is already delivering this event. The job is kept so a
        # page that leaves before the idle runs cancels it instead of Tk
        # calling a command whose widget is already gone.
        self._fit_hero_soon()

    def on_show(self):
        # The Home screen does not need 36 roster faces decoded before its
        # first paint. The idle callback runs after that paint; the cache still
        # means each one is decoded only once, and leaving the page cancels it.
        if self._faces_job is None:
            self._faces_job = self.after_idle(self._load_faces)

    def _load_faces(self):
        self._faces_job = None
        for card in self.cards:
            card.load_photo()

    def on_hide(self):
        if self._faces_job is not None:
            self.after_cancel(self._faces_job)
            self._faces_job = None

    def _resize(self, event):
        """Keep the grid a readable width and height on a large monitor."""
        pad = max(GUTTER_X, (event.width - 1200) // 2)
        if pad != self._pad:
            self._pad = pad
            self.hero.pack_configure(padx=pad)
            self.roster.pack_configure(padx=pad)
        self._fit_rows()

    def _fit_hero_soon(self):
        if self._fit_job is not None:
            try:
                self.after_cancel(self._fit_job)
            except tk.TclError:
                pass
        self._fit_job = self.after_idle(self._fit_hero)

    def _fit_hero(self):
        """The hero sizes from its own note, then the rows re-split."""
        self._fit_job = None
        if not self.winfo_exists():
            return
        self.hero.fit()
        self._fit_rows()

    def _stop_fit(self, _event=None):
        if self._fit_job is not None:
            try:
                self.after_cancel(self._fit_job)
            except tk.TclError:
                pass
            self._fit_job = None

    def _fit_rows(self):
        """Split the page between the header, the hero and its six rows."""
        height = self.winfo_height()
        if height <= 1:
            height = self.winfo_reqheight()
        # The requests, not the actual sizes: the hero's actual can be
        # shorter than its content when the page clips, and a budget built
        # from it over-sizes the rows and keeps the page over its slot.
        hero_h = self.hero.winfo_reqheight()
        if hero_h <= 1:
            hero_h = self.hero.winfo_height()
        # The page header is new (the other eight pages had one, this did not)
        # and its row shares the same 700 px: without it the six min rows came
        # out 348 px tall and were clipped at the supported minimum.
        header_h = self.header.winfo_reqheight()
        if header_h <= 1:
            header_h = self.header.winfo_height()
        # 52 px, not 44: the page's bottom padding and the grid's own border
        # are part of the same space. At 700 px this is the difference between
        # a 57 px row (372 px requested) and a 56 px row (366 px, fits).
        available = max(0, height - header_h - hero_h - 52)
        # Each row carries 2 px above and below the card: 24 px for six rows.
        # The floor is 36, not 56: a scaled font (125-200%) makes the hero
        # taller, and six fixed 56 px rows no longer fit at the minimum
        # window. The cards draw every mark inside 36 px (see BrawlerCard).
        row_h = max(36, min(92, (available - 24) // 6))
        if row_h != self._row_h:
            self._row_h = row_h
            for index in range(6):
                self.roster.grid_rowconfigure(index, weight=0, minsize=row_h)
            # The cards request 58 px. Without this the grid keeps the request
            # and the last row is clipped at the 1120x700 minimum.
            for card in self.cards:
                card.configure(height=row_h)

    def refresh(self):
        pick = self.app.pick
        mode = get(self.app.mode_id)
        color = ROLE_COLOR[pick.brawler.role]
        self.name.configure(text=pick.name)
        self.role.configure(text="%s  \u00b7  %s"
                            % (local_role(self.app, pick.brawler.role),
                               local_reach(self.app, pick.brawler.reach)))
        why = local_reasons(self.app, pick.reasons)
        if pick.evidence:
            # The coach's line already carries the edge and the sample it is
            # built on ("3 of 4 recent \u00b7 coach +4% on 4 finished"): printing
            # the bare +4% beside it would say the same thing twice.
            why = (why + "  \u00b7  " if why else "") + pick.evidence
        elif pick.learned:
            learned = self.app.t(
                "brawlers.in_form" if pick.learned > 0 else "brawlers.coach",
                n=abs(pick.learned))
            why = (why + "  \u00b7  " if why else "") + learned
        self.why.configure(text=self.app.t("brawlers.why", why=why) if why else "")
        self.match.configure(text="%d%%" % pick.match)
        self.fit_note.configure(
            text=self.app.t("brawlers.match" if pick.confident else "brawlers.closest",
                            mode=mode.name))
        alternatives = self.app.picker.alternatives(
            mode.id, 2, skip=pick.id, learning=self.app.learning)
        self.next.configure(text=self.app.t("brawlers.next") + "   " + "   ".join(
            "%s %d%%" % (brawler.name, match)
            for match, _score, brawler in alternatives))
        if pick.pinned:
            self.badge.set(self.app.t("brawlers.pinned"), tone=T.ACCENT,
                           fill=T.ACCENT_TINT, border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.unpin.pack(side="right", padx=(0, 8), before=self.badge)
        elif pick.manual:
            self.badge.set(self.app.t("brawlers.manual"), tone=T.MUTED,
                           fill=T.SURFACE2, border=T.LINE)
            self.unpin.pack_forget()
        else:
            self.badge.set(self.app.t("brawlers.best_fit") if pick.confident
                           else self.app.t("brawlers.best_available"),
                           tone=T.OK if pick.confident else T.MUTED,
                           fill=T.mix(T.SURFACE, T.OK, 0.10)
                           if pick.confident else T.SURFACE2,
                           border=T.mix(T.LINE, T.OK, 0.35)
                           if pick.confident else T.LINE)
            self.unpin.pack_forget()
        if not self.app.autopick:
            hint = self.app.t("brawlers.hint_auto_off")
        elif pick.pinned:
            hint = self.app.t("brawlers.hint_pinned")
        else:
            hint = self.app.t("brawlers.hint_auto")
        self.hint.configure(text=hint)
        reco = os.path.basename(playstyle_path_for(mode.id))
        self.reco.configure(text=self.app.t("brawlers.reco", mode=mode.name,
                                            playstyle=reco))
        self.note.configure(text=self.app.t("brawlers.note"))
        # The note's height is what the hero sizes from: refresh once more
        # on the next idle pass, after the label has laid its text out.
        self._fit_hero_soon()
        self.toggle.set(self.app.autopick)
        self._draw_tile(color)
        for index, (match, _score, brawler) in enumerate(
                self.app.picker.ranked(self.app.mode_id, self.app.learning)):
            card = self.by_id[brawler.id]
            card.grid(row=index // 6, column=index % 6, sticky="nsew",
                      padx=3, pady=2)
            edge = self.app.learning.bonus(self.app.mode_id, brawler.id)
            card.set_match(match, best=index == 0, form=edge > 0.005,
                           learned=round(100.0 * edge),
                           reasons=reasons_for(brawler, self.app.mode_id))

    def _draw_tile(self, color):
        self.tile.delete("all")
        T.rounded(self.tile, 0.5, 0.5, 57.5, 57.5, 12,
                  fill=T.mix(T.SURFACE2, color, 0.22),
                  outline=T.mix(T.LINE, color, 0.35))
        brawler = self.app.pick.brawler
        photo = self.app.portrait(brawler.id, 50)
        if photo is not None:
            self.tile.create_image(29, 29, image=photo)
            self._tile_photo = photo
        else:
            self.tile.create_text(29, 29, text=brawler.initials,
                                  fill=color, font=T.font(T.DISPLAY, "bold"))



class ProfilePage(tk.Frame):
    """The coach: what the bot actually learned from its sessions."""

    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self.header = PageHeader(self, app.t("page.profile.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.badge = T.Pill(self.header.right, app.t("profile.badge"), tone=T.OK)
        self.badge.pack(side="right", pady=(2, 0))

        stats = tk.Frame(self, bg=T.STAGE)
        stats.grid(row=1, column=0, sticky="ew", padx=gx)
        for index in range(5):
            stats.grid_columnconfigure(index * 2, weight=1, uniform="pstat")
            if index:
                stats.grid_columnconfigure(index * 2 - 1, minsize=T.GAP_CARD)
        self.cards = {}
        for index, (key, label_text) in enumerate((
                ("sessions", app.t("profile.sessions")),
                ("won", app.t("profile.won")),
                ("goals", app.t("profile.goals")),
                ("win", app.t("profile.win")),
                ("time", app.t("profile.time")))):
            card = T.StatCard(stats, label_text, "0")
            card.grid(row=0, column=index * 2, sticky="nsew")
            self.cards[key] = card
        stats.bind("<Configure>", lambda e: T.fit_stat_row(self.cards.values()))
        stats.grid_rowconfigure(0, minsize=78, weight=0)

        self.record_note = tk.Label(
            self, text=app.t("profile.no_matches"),
            bg=T.STAGE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.record_note.grid(row=2, column=0, sticky="ew", padx=gx, pady=(6, 0))

        body = tk.Frame(self, bg=T.STAGE)
        self.body = body
        body.grid(row=3, column=0, sticky="nsew", padx=gx, pady=(8, 0))
        body.grid_columnconfigure(0, weight=4, uniform="coach")
        body.grid_columnconfigure(1, weight=6, uniform="coach")
        body.grid_rowconfigure(0, weight=1)

        left_col = tk.Frame(body, bg=T.STAGE)
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        form = T.Panel(left_col, pad=T.PAD_TIGHT)
        form.pack(fill="x")
        self._title(form.body, app.t("profile.form"))
        self.form_note = tk.Label(form.body, text="", bg=T.SURFACE, fg=T.DIM,
                                  font=T.font(T.EYEBROW), anchor="w")
        self.form_note.pack(fill="x", pady=(0, 5))
        self.form = FormStrip(form.body, height=30)
        self.form.pack(fill="x")
        legend = tk.Frame(form.body, bg=T.SURFACE)
        legend.pack(fill="x", pady=(7, 0))
        for text, color in ((app.t("profile.win_legend"), T.OK),
                            (app.t("profile.loss_legend"), T.BAD),
                            (app.t("profile.open_legend"), T.SURFACE3)):
            dot = tk.Canvas(legend, width=8, height=8, bg=T.SURFACE,
                            highlightthickness=0)
            dot.pack(side="left")
            T.rounded(dot, 1, 1, 7, 7, 2, fill=color, outline="")
            tk.Label(legend, text=text, bg=T.SURFACE, fg=T.DIM,
                     font=T.font(T.EYEBROW)).pack(side="left", padx=(4, 10))
        tk.Label(legend, text=app.t("profile.last") % 25, bg=T.SURFACE,
                 fg=T.DIM, font=T.font(T.EYEBROW)).pack(side="right")

        best = T.Panel(left_col, pad=T.PAD_TIGHT)
        best.pack(fill="x", pady=(8, 0))
        self._title(best.body, app.t("profile.best"))
        row = tk.Frame(best.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(3, 0))
        self.best_tile = tk.Canvas(row, width=46, height=46, bg=T.SURFACE,
                                   highlightthickness=0)
        self.best_tile.pack(side="left")
        names = tk.Frame(row, bg=T.SURFACE)
        names.pack(side="left", padx=(10, 0), fill="x", expand=True)
        self.best_name = tk.Label(names, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                                  font=T.font(T.TITLE, "bold"), anchor="w")
        self.best_name.pack(anchor="w")
        self.best_role = tk.Label(names, text=app.t("profile.waiting"),
                                  bg=T.SURFACE, fg=T.DIM,
                                  font=T.font(T.EYEBROW), anchor="w")
        self.best_role.pack(anchor="w")
        self.best_rate = tk.Label(row, text="\u2014", bg=T.SURFACE, fg=T.ACCENT,
                                  font=T.font(T.METRIC, "bold", face=T.MONO), anchor="e")
        self.best_rate.pack(side="right")

        edge = self.edge_panel = T.Panel(left_col, pad=T.PAD_TIGHT)
        edge.pack(fill="both", expand=True, pady=(8, 0))
        self._title(edge.body, app.t("profile.edge"))
        self.form_panel = form
        self.best_panel = best
        self._edge_state = "full"
        self._edge_copy_shown = True
        self.edge_copy = T.label(
            edge.body, app.t("profile.edge_copy"),
            T.SMALL, fg=T.MUTED, wraplength=280)
        self.edge_copy.pack(anchor="w", pady=(1, 6))
        self.edge_rows = []
        for label_text, value_text in (
                (app.t("profile.sample"), app.t("profile.sample_value")),
                (app.t("profile.ranking"), app.t("profile.ranking_value")),
                (app.t("profile.risk"), app.t("profile.risk_value")),
                (app.t("profile.pinned"), app.t("profile.pinned_value"))):
            line = tk.Frame(edge.body, bg=T.SURFACE)
            line.pack(fill="x", pady=2)
            self.edge_rows.append(line)
            T.label(line, label_text, T.EYEBROW, fg=T.DIM).pack(side="left")
            T.label(line, value_text, T.SMALL, fg=T.TEXT).pack(side="right")

        coach = T.Panel(body, pad=T.PAD_TIGHT)
        coach.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self._title(coach.body, app.t("profile.learned"))
        self.coach_note = tk.Label(
            coach.body, text=app.t("profile.coach_note"),
            bg=T.SURFACE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.coach_note.pack(fill="x", pady=(0, 6))
        # Wrapped to the panel: at 150% the sentence was 13 px too wide for
        # the coach column and Tk cut it mid-word.
        self.coach_note.bind("<Configure>", lambda e: self.coach_note.configure(
            wraplength=max(200, e.width - 2)))
        self.rows = []
        for _ in range(6):
            self.rows.append(CoachRow(coach.body, app, height=38))
        # Six empty rows are not a page: the grid stays hidden until it has
        # something to say, and the empty block takes its place.
        self.empty = EmptyState(
            coach.body, "profile", app.t("empty.coach.title"),
            app.t("empty.coach.hint"), bg=T.SURFACE,
            action=app.t("empty.start"), command=self.app.start)
        self._rows_shown = False
        self.coach_foot = tk.Label(coach.body, text="", bg=T.SURFACE, fg=T.DIM,
                                   font=T.font(T.EYEBROW), anchor="w")
        self.coach_foot.pack(side="bottom", fill="x", pady=(4, 0))
        edge.fit()
        self._edge_full_req = edge.body.winfo_reqheight() + 2 * edge.pad
        # Bound only once everything it measures exists: edge.fit() runs an
        # idle pass, and a Configure delivered there must not find half a page.
        left_col.bind("<Configure>", self._fit_edge)
        for panel in (form, best, coach):
            panel.fit()

        note = tk.Label(self, text=self.app.t("profile.sandbox_note"),
                        bg=T.STAGE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        note.grid(row=4, column=0, sticky="ew", padx=gx, pady=(6, pad))

    def _fit_edge(self, event):
        """The edge keeps its numbers: the paragraph goes first, then the panel."""
        fixed = (self.form_panel.winfo_reqheight() + 8
                 + self.best_panel.winfo_reqheight() + 8)
        copy_h = self.edge_copy.winfo_reqheight() + 7
        if event.height >= fixed + self._edge_full_req:
            state = "full"
        elif event.height >= fixed + self._edge_full_req - copy_h:
            state = "light"
        else:
            state = "hidden"
        if state == self._edge_state:
            return
        self._edge_state = state
        if state == "hidden":
            self.edge_panel.pack_forget()
            # The flag tracks the packed copy, not the last visible state:
            # a hidden panel must not claim its prose is on screen.
            if self._edge_copy_shown:
                self._edge_copy_shown = False
                self.edge_copy.pack_forget()
            return
        if not self.edge_panel.winfo_ismapped():
            self.edge_panel.pack(fill="both", expand=True, pady=(8, 0))
        want_copy = state == "full"
        if want_copy != self._edge_copy_shown:
            self._edge_copy_shown = want_copy
            if want_copy:
                self.edge_copy.pack(anchor="w", pady=(1, 6),
                                    before=self.edge_rows[0])
            else:
                self.edge_copy.pack_forget()
            self.edge_panel.fit()

    @staticmethod
    def _title(parent, text):
        T.label(parent, text, size=T.EYEBROW, weight="bold", fg=T.DIM).pack(
            anchor="w", pady=(0, 3))

    def _show_rows(self, show: bool):
        if show == self._rows_shown:
            return
        self._rows_shown = show
        for row_widget in self.rows:
            if show:
                row_widget.pack(fill="x", pady=(0, 4))
            else:
                row_widget.pack_forget()

    def on_show(self):
        self.refresh()

    def refresh(self):
        summary = self.app.learning.summary()
        sessions = summary["sessions"]
        goals = summary["goals"]
        finished = summary["finished"]
        wins = summary["wins"]
        losses = summary["losses"]
        win_rate = summary["win_rate"]
        seconds = summary["seconds"]
        self.cards["sessions"].set(fmt_count(sessions))
        self.cards["won"].set(fmt_count(wins))
        self.cards["goals"].set(fmt_count(goals))
        self.cards["win"].set("%d%%" % round(win_rate * 100) if finished else "\u2014")
        self.cards["time"].set(fmt_duration(seconds))
        T.fit_stat_row(self.cards.values())
        if finished:
            parts = [self.app.t("profile.record", finished=finished,
                                 wins=wins, losses=losses,
                                 es="" if finished == 1 else "es")]
            streak = summary["streak"]
            if streak:
                parts.append(self.app.t("profile.streak", n=streak))
            self.record_note.configure(text="  \u00b7  ".join(parts))
        else:
            self.record_note.configure(text=self.app.t("profile.open"))
        self.form_note.configure(
            text=self.app.t("profile.no_sessions") if not sessions
            else self.app.t("profile.form_note") % (
                sessions, "" if sessions == 1 else "s",
                " \u00b7 %d-%d" % (wins, losses) if finished else ""))
        self.form.set_items(summary["recent"])

        best = summary["best"]
        brawler = BY_ID.get(best["id"]) if best else None
        if best is None or brawler is None:
            self.best_name.configure(text="\u2014")
            self.best_role.configure(text=self.app.t("profile.waiting"))
            self.best_rate.configure(text="\u2014", fg=T.MUTED)
            self._draw_best_tile(None)
        else:
            color = ROLE_COLOR.get(brawler.role, T.ACCENT)
            self.best_name.configure(text=brawler.name)
            role_text = local_role(self.app, brawler.role)
            if best["finished"] >= 2:
                self.best_role.configure(
                    text=self.app.t("profile.best_record", role=role_text,
                                     wins=best["wins"], losses=best["losses"],
                                     n=best["finished"],
                                     es="" if best["finished"] == 1 else "es"))
                self.best_rate.configure(text="%d%%" % round(best["win_rate"] * 100),
                                         fg=color)
            else:
                self.best_role.configure(
                    text=self.app.t("profile.best_goals", role=role_text,
                                     goals=best["goals"],
                                     n=best["sessions"],
                                     es="" if best["sessions"] == 1 else "es",
                                     s="" if best["sessions"] == 1 else "s",
                                     es_g="" if best["goals"] == 1 else "es",
                                     s_g="" if best["goals"] == 1 else "s"))
                self.best_rate.configure(text="%.1f" % best["rate"], fg=color)
            self._draw_best_tile(brawler)

        rows = summary["brawlers"][:6]
        use_wins = finished > 0
        if use_wins:
            top_metric = max((row["win_rate"] for row in rows
                              if row["finished"]), default=0.0) or 1.0
        else:
            top_metric = max((row["rate"] for row in rows), default=0.0) or 1.0
        for index, widget in enumerate(self.rows):
            if index >= len(rows):
                widget.clear()
                continue
            row = rows[index]
            brawler = BY_ID.get(row["id"])
            if brawler is None:
                widget.clear()
                continue
            if use_wins:
                fraction = (row["win_rate"] / top_metric
                            if row["finished"] else 0.0)
            else:
                fraction = row["rate"] / top_metric
            widget.set(index + 1, brawler, row["sessions"], row["goals"],
                       row["wins"], row["finished"], row["rate"],
                       row["win_rate"], fraction, use_wins)
        if rows:
            self.empty.pack_forget()
            self._show_rows(True)
            self.coach_foot.configure(
                text=self.app.t("profile.foot")
                     % (len(summary["brawlers"]),
                        "" if len(summary["brawlers"]) == 1 else "s",
                        self.app.t("profile.win_label") if use_wins
                        else self.app.t("profile.goals_label")))
        else:
            self._show_rows(False)
            self.empty.pack(fill="x", pady=(6, 0))
            self.coach_foot.configure(text="")

    def _draw_best_tile(self, brawler):
        self.best_tile.delete("all")
        if brawler is None:
            T.rounded(self.best_tile, 0.5, 0.5, 45.5, 45.5, 10,
                      fill=T.SURFACE2, outline=T.LINE_SOFT)
            return
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        T.rounded(self.best_tile, 0.5, 0.5, 45.5, 45.5, 10,
                  fill=T.mix(T.SURFACE2, color, 0.22),
                  outline=T.mix(T.LINE, color, 0.35))
        photo = self.app.portrait(brawler.id, 38)
        if photo is not None:
            self.best_tile.create_image(23, 23, image=photo)
            self._best_photo = photo
        else:
            self.best_tile.create_text(23, 23, text=brawler.initials, fill=color,
                                       font=T.font(T.TITLE, "bold"))



def save_error_text(app) -> str:
    """The failed writes currently being reported, ready for one line."""
    learning = getattr(app, "learning", None)
    errors = [error for error in (resources.LAST_SAVE_ERROR,
                                  getattr(learning, "last_save_error", None))
              if error]
    return " | ".join(errors)



class SettingsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        # The engine rows ask the MuMu manager, which is a subprocess. The
        # page paints with the last answer it got and fills the rows when
        # the worker lands: the first click on Settings waits for neither.
        self._engine_states = None
        self._engine_thread = None
        self._engine_results = queue.Queue()
        self._engine_poll_job = None
        self.bind("<Destroy>", self._stop_engine, add="+")
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1, uniform="set")
        self.grid_columnconfigure(1, weight=1, uniform="set")
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.settings.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))

        left = self.left = tk.Frame(self, bg=T.STAGE)
        left.grid(row=1, column=0, sticky="nsew", padx=(gx, 6), pady=(0, pad))
        right = self.right = tk.Frame(self, bg=T.STAGE)
        right.grid(row=1, column=1, sticky="nsew", padx=(6, gx), pady=(0, pad))

        session = T.Panel(left, pad=12)
        session.pack(fill="x")
        self._title(session.body, app.t("settings.session"))
        self.record = SettingRow(session.body, app.t("settings.record"),
                                 app.t("settings.record_hint"))
        self.record.attach(T.Toggle(self.record, app.recording, app.set_recording))
        self.next_row = SettingRow(session.body, app.t("settings.auto_next"),
                                   app.t("settings.auto_next_hint"))
        self.next_row.attach(T.Toggle(self.next_row, app.auto_next, app.set_auto_next))
        self.brawler_row = SettingRow(session.body, app.t("settings.brawler"),
                                       app.t("settings.auto_pick"))
        self.brawler_row.attach(T.Button(self.brawler_row, app.t("settings.change"),
                                         lambda: app.show_page("brawlers"),
                                         variant="ghost", width=78, height=28,
                                         font_size=T.SMALL, bg=T.SURFACE))
        self.mode_row = SettingRow(session.body, app.t("settings.mode"), "")
        self.mode_row.attach(T.Button(self.mode_row, app.t("settings.change"),
                                      lambda: app.show_page("queue"),
                                      variant="ghost", width=78, height=28,
                                      font_size=T.SMALL, bg=T.SURFACE))
        self.playstyle_row = SettingRow(session.body, app.t("settings.playstyle"),
                                         "")
        self.playstyle_row.attach(T.Button(self.playstyle_row,
                                           app.t("settings.change"),
                                           lambda: app.show_page("playstyles"),
                                           variant="ghost", width=78, height=28,
                                           font_size=T.SMALL, bg=T.SURFACE))

        self.play_panel = playstyle = T.Panel(left, pad=12)
        playstyle.pack(fill="x", pady=(8, 0))
        self._title(playstyle.body, app.t("settings.play_file"))
        self.play_name = tk.Label(playstyle.body, text="", bg=T.SURFACE, fg=T.TEXT,
                                  font=T.font(T.LABEL, "bold"), anchor="w")
        self.play_name.pack(anchor="w")
        self._play_name_text = ""
        self.play_desc = T.label(playstyle.body, "", T.SMALL, fg=T.MUTED,
                                 wraplength=410)
        self.play_desc.pack(anchor="w", pady=(2, 0))
        self._play_desc_text = ""
        playstyle.body.bind("<Configure>", lambda e: self._fit_play_desc(e.width))
        # A sentence, not a path: it wraps to the panel instead of running
        # past its edge, and the wrap follows the same width as the name.
        self.play_sandbox = T.label(
            playstyle.body, app.t("settings.sandbox"), T.EYEBROW, fg=T.DIM,
            wraplength=410,
            justify="left")
        self.play_sandbox.pack(anchor="w", pady=(6, 0))
        play_row = tk.Frame(playstyle.body, bg=T.SURFACE)
        play_row.pack(fill="x", pady=(10, 0))
        T.Button(play_row, app.t("settings.open_folder"), app.open_playstyles,
                 variant="ghost",
                 width=106, height=28, font_size=T.SMALL, icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(play_row, app.t("settings.change"),
                 lambda: app.show_page("playstyles"),
                 variant="quiet", width=80, height=28, font_size=T.SMALL,
                 bg=T.SURFACE).pack(side="left", padx=(6, 0))

        shortcuts = T.Panel(left, pad=12)
        shortcuts.pack(fill="x", pady=(8, 0))
        self._title(shortcuts.body, app.t("settings.shortcuts"))
        for keys, action in (
                (app.t("settings.shortcut_start"),
                 app.t("settings.shortcut_start_action")),
                (app.t("settings.shortcut_palette"),
                 app.t("settings.shortcut_palette_action")),
                (app.t("settings.shortcut_close"),
                 app.t("settings.shortcut_close_action"))):
            row = tk.Frame(shortcuts.body, bg=T.SURFACE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=keys, bg=T.SURFACE2, fg=T.MUTED,
                     font=T.font(T.EYEBROW, face=T.MONO), padx=7, pady=2).pack(side="left")
            T.label(row, action, T.SMALL, fg=T.MUTED).pack(side="left", padx=(10, 0))

        # Language is a strip, not a card: three buttons and the restart they
        # need. At the 700 px minimum the right column has no room for another
        # panel, and a page that has to scroll is not a settings page.
        lang = tk.Frame(right, bg=T.STAGE)
        lang.pack(fill="x", pady=(0, 6))
        lang_top = tk.Frame(lang, bg=T.STAGE)
        lang_top.pack(fill="x")
        T.label(lang_top, self.app.t("settings.language"), T.EYEBROW,
                weight="bold", fg=T.DIM).pack(side="left")
        self.lang_row = tk.Frame(lang_top, bg=T.STAGE)
        self.lang_row.pack(side="left", padx=(10, 0))
        T.Button(lang_top, self.app.t("settings.restart"), app.restart_app,
                 variant="ghost", width=96, height=26, font_size=T.EYEBROW,
                 bg=T.STAGE).pack(side="right")
        self.lang_note = T.label(lang, "", T.EYEBROW, fg=T.DIM)
        self.lang_note.pack(anchor="w", pady=(3, 0))
        self._build_language_buttons()

        engine = T.Panel(right, pad=14)
        engine.pack(fill="x", pady=(4, 0))
        self._title(engine.body, app.t("settings.engine"))
        self.engine_rows = {}
        for key, label_text in (("simulator", app.t("settings.simulator")),
                                ("capture", app.t("settings.capture")),
                                ("detector", app.t("settings.detector")),
                                ("device", app.t("settings.device"))):
            row = tk.Frame(engine.body, bg=T.SURFACE)
            row.pack(fill="x", pady=3)
            self.engine_rows[key] = T.label(row, label_text, T.BODY, fg=T.MUTED)
            self.engine_rows[key].pack(side="left")
            self.engine_rows[key + "_state"] = T.label(row, "\u2014", T.SMALL,
                                                       fg=T.DIM)
            self.engine_rows[key + "_state"].pack(side="right")

        data = T.Panel(right, pad=14)
        data.pack(fill="x", pady=(8, 0))
        self._title(data.body, app.t("settings.data"))
        # A path has no spaces: wrapping does nothing and its line sticks
        # out of the column, so the label is cut to the panel instead.
        self._logs_dir = logs_dir()
        self.logs_path = T.label(data.body, self._logs_dir, T.SMALL, fg=T.MUTED)
        # Fill the column: the label's box is the panel's width, so the cut
        # line always has room for itself even on the pass before the
        # panel's own Configure arrives with the real width.
        self.logs_path.pack(anchor="w", fill="x", pady=(1, 0))
        data.body.bind("<Configure>", lambda e: self._fit_logs(e.width))
        # The label fills the column, so its own width is the room it has:
        # a pass that arrives before the panel's Configure still cuts the
        # line to the box instead of leaving it wider than the panel.
        self.logs_path.bind("<Configure>", lambda e: self._fit_logs(e.width))
        self.persistence = T.label(data.body, app.t("settings.saved"),
                                   T.EYEBROW, fg=T.DIM, wraplength=380,
                                   justify="left")
        self.persistence.pack(anchor="w", pady=(4, 0))
        row = tk.Frame(data.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(8, 0))
        T.Button(row, app.t("settings.open_logs"), app.open_logs,
                 variant="ghost", width=96,
                 height=28, font_size=T.SMALL, icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(row, app.t("settings.open_data"), app.open_data,
                 variant="quiet", width=92,
                 height=28, font_size=T.SMALL, bg=T.SURFACE).pack(side="left", padx=(6, 0))

        about = T.Panel(right, pad=14)
        about.pack(fill="x", pady=(8, 0))
        self._title(about.body, app.t("settings.about"))
        tk.Label(about.body, text="%s v%s" % (APP_NAME, __version__), bg=T.SURFACE,
                 fg=T.TEXT, font=T.font(T.LABEL, "bold"), anchor="w").pack(anchor="w")
        T.label(about.body, app.t("settings.about_note"),
                T.SMALL, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        self.about_note = T.label(
            about.body, app.t("settings.safety"),
            T.EYEBROW, fg=T.DIM, wraplength=400)
        self.about_note.pack(anchor="w", pady=(4, 0))
        # Wrapped to the panel body, not to the label: the label's own width
        # is its text's width, so it would only ever narrow and never expand
        # again after the window grows back.
        self._about_panel = about
        self._about_fit_pending = False
        about.body.bind("<Configure>", lambda e: self._wrap_about(e))

        T.Button(about.body, "GitHub", app.open_repo, variant="quiet", width=84,
                 height=28, font_size=T.SMALL, icon_name="code",
                 bg=T.SURFACE).pack(anchor="w", pady=(6, 0))

        for panel in (session, playstyle, shortcuts, engine, data, about):
            panel.fit()

        # The right column loses its About panel before that panel is cut:
        # the version and the licence do not need the last 25 pixels.
        self._right_panels = (lang, engine, data, about)
        self._about_shown = True
        right.bind("<Configure>", self._fit_right)

        # Shortcuts are the last panel in the column: on a scaled display
        # they are the part that no longer fits, and a clipped panel is
        # worse than a hidden one.
        self._left_panels = (session, playstyle, shortcuts)
        self._shortcuts_shown = True
        left.bind("<Configure>", self._fit_left)

    def _fit_logs(self, width):
        """The data folder is one line: cut to the column, never wrapped.

        The margin is the label's own border and padding: a cut measured to
        the box itself still asks for those pixels and pokes out of it.
        """
        text = fit(self._logs_dir, max(120, width - 16), T.SMALL)
        if text != self.logs_path.cget("text"):
            self.logs_path.configure(text=text)

    def _fit_play_desc(self, width):
        """One line, cut to the panel: the description never wraps."""
        if not self._play_desc_text:
            return
        # The wrap follows the room, so a long line uses the panel's full
        # width instead of stopping at a fixed ceiling.
        room = max(120, width - 4)
        # Both lines live in the same room: a description fitted to `room`
        # but wrapped at 410 stopped at half the panel at 150%, and the
        # sandbox note is a sentence that runs past the edge if it is not
        # given the same width.
        for line in (self.play_desc, self.play_sandbox):
            if int(str(line.cget("wraplength"))) != room:
                line.configure(wraplength=room)
        text = fit(self._play_desc_text, room, T.SMALL)
        if text != self.play_desc.cget("text"):
            self.play_desc.configure(text=text)
        name = fit(self._play_name_text, room, T.LABEL, "bold")
        if name != self.play_name.cget("text"):
            self.play_name.configure(text=name)

    def _wrap_about(self, event):
        width = max(200, event.width - 2)
        try:
            current = int(str(self.about_note.cget("wraplength")))
        except (TypeError, ValueError):
            current = -1
        if current == width:
            return
        self.about_note.configure(wraplength=width)
        # A panel fit inside a Configure would re-enter the idle loop that is
        # already delivering this event; defer it to the next idle pass.
        if not self._about_fit_pending:
            self._about_fit_pending = True
            self.after_idle(self._fit_about_panel)

    def _fit_about_panel(self):
        self._about_fit_pending = False
        self._about_panel.fit()

    def _fit_right(self, event):
        need = (sum(panel.winfo_reqheight()
                    for panel in self._right_panels)
                + 6 + 4 + 8 + 8)
        want = event.height >= need
        if want == self._about_shown:
            return
        self._about_shown = want
        if want:
            self._right_panels[3].pack(fill="x", pady=(12, 0))
        else:
            self._right_panels[3].pack_forget()

    def _fit_left(self, event):
        need = sum(panel.winfo_reqheight()
                   for panel in self._left_panels) + 16
        want = event.height >= need
        if want == self._shortcuts_shown:
            return
        self._shortcuts_shown = want
        if want:
            self._left_panels[2].pack(fill="x", pady=(8, 0))
        else:
            self._left_panels[2].pack_forget()

    def _build_language_buttons(self):
        """A segmented control with the saved language lit, not the live one.

        The window keeps its current words until it restarts; showing the
        saved choice is what tells the next launch which one it will speak.
        """
        for child in self.lang_row.winfo_children():
            child.destroy()
        # A window that never loaded a file (tests, an embedder) has no saved
        # choice to light: it speaks the live language.
        saved = normalise_language(
            (self.app.settings.get("language") if self.app._persist else None)
            or self.app.language)
        for code in LANGUAGES:
            T.Button(self.lang_row, code.upper(),
                     lambda c=code: self.app.set_language(c),
                     variant="primary" if code == saved else "quiet",
                     width=44, height=26, font_size=T.EYEBROW, bg=T.STAGE).pack(
                side="left", padx=(0, 5))
        self.lang_note.configure(
            text="%s  \u00b7  %s" % (LANGUAGES[saved],
                                     self.app.t("settings.language_hint")))

    def refresh_language(self):
        self._build_language_buttons()

    @staticmethod
    def _title(parent, text):
        T.label(parent, text, T.EYEBROW, weight="bold", fg=T.DIM).pack(anchor="w",
                                                                    pady=(0, 4))

    def on_show(self):
        mode = get(self.app.mode_id)
        self.mode_row.set("%s \u00b7 %s" % (mode.name, mode.team))
        self.playstyle_row.set(os.path.basename(self.app.playstyle_file))
        try:
            meta, _code = read_meta(self.app.playstyle_file)
        except OSError:
            meta = {}
        self._play_name_text = str(meta.get("name") or
                                   os.path.basename(self.app.playstyle_file))
        description = local_description(
            self.app, self.app.playstyle_file,
            str(meta.get("description") or ""),
            os.path.dirname(os.path.abspath(self.app.playstyle_file)) ==
            os.path.abspath(playstyles_dirs()[0]))
        self._play_desc_text = description
        self._fit_play_desc(self.play_desc.master.winfo_width())
        self.record.control.set(self.app.recording)
        self.next_row.control.set(self.app.auto_next)
        pick = self.app.pick
        state = (self.app.t("brawlers.pinned") if pick.pinned
                 else (self.app.t("brawlers.auto") if self.app.autopick
                       else self.app.t("brawlers.manual")))
        self.brawler_row.set("%s \u00b7 %s \u00b7 %s"
                             % (state, pick.name,
                                self.app.t("pick.match") % pick.match))
        self._logs_dir = logs_dir()
        # The body's Configure cuts the line to the real width; this is the
        # first cut for a page shown before that event arrives. The label's
        # own box is the room, so use it when it is already sized: a cut to
        # the body's width is a border too wide and sticks out of the line.
        room = self.logs_path.winfo_width()
        if room <= 1:
            room = self.logs_path.master.winfo_width()
        self._fit_logs(room)
        self.refresh_persistence()
        self._build_language_buttons()
        if self._engine_states is not None:
            self._paint_engine(self._engine_states)
        self._read_engine()
        # The card was fitted before it had a name or a description. The
        # wrapped lines it grew here made its box a line short, so its
        # rounded foot was cut at the default size. Fit it again now that
        # the words it has to hold are in it.
        self.play_panel.fit()

    def _paint_engine(self, states):
        for key, (ok, state_key, args) in states.items():
            text = self.app.t(state_key)
            if args:
                text = text % args
            self.engine_rows[key + "_state"].configure(
                text=text, fg=T.OK if ok else T.DIM)

    def _read_engine(self):
        """Ask the worker for the engine rows; the page keeps painting."""
        thread = self._engine_thread
        if thread is None or not thread.is_alive():
            self._engine_thread = threading.Thread(
                target=self._probe_engine, name="vanta-engine", daemon=True)
            self._engine_thread.start()
        if self._engine_poll_job is None:
            self._engine_poll_job = self.after(40, self._poll_engine)

    def _probe_engine(self):
        try:
            self._engine_results.put(engine_status())
        except Exception:                      # a probe must never raise
            self._engine_results.put(None)

    def _poll_engine(self):
        self._engine_poll_job = None
        if not self.winfo_exists():
            return
        try:
            states = self._engine_results.get_nowait()
        except queue.Empty:
            self._engine_poll_job = self.after(40, self._poll_engine)
            return
        if states:
            self._engine_states = states
            self._paint_engine(states)

    def _stop_engine(self, event=None):
        if event is not None and event.widget is not self:
            return
        job, self._engine_poll_job = self._engine_poll_job, None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass

    def refresh_persistence(self):
        message = save_error_text(self.app)
        if message:
            self.persistence.configure(
                text=self.app.t("settings.not_saved") % message, fg=T.BAD)
        else:
            self.persistence.configure(
                text=self.app.t("settings.saved"), fg=T.DIM)
