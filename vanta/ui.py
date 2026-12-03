"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute."""
from __future__ import annotations

import ctypes
import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser

from . import APP_NAME, __version__, portraits
from . import mark as markart
from . import theme as T
from .brawlers import BY_ID, ROSTER
from .format import FIELD_KEYS, ammo_pips, banner
from .history import scan_history
from .i18n import LANGUAGES, tr
from .i18n import normalise as normalise_language
from .learning import Learning
from .modes import DEFAULT_MODE, MODES, get
from .picker import Picker
from .recommend import playstyle_path_for
from .resources import (
    asset_path,
    load_settings,
    logs_dir,
    playstyles_dirs,
    resolve_playstyle,
    save_settings,
    settings_path,
)
from .runner import Runner
from .ui_pages import (
    BrawlersPage,
    DashboardPage,
    HistoryPage,
    HomePage,
    LogsPage,
    PlaystylesPage,
    ProfilePage,
    QueuePage,
    SettingsPage,
    engine_status,
    list_playstyles,
    save_error_text,
)
from .ui_widgets import (
    _ORPHAN_IMAGE_TK,
    ARENA,
    AUTO_NEXT_MS,
    BAR_H,
    BAR_LIFT,
    BAR_MIN_H,
    BAR_MIN_W,
    BAR_TRACK,
    BAR_TRACK_EDGE,
    BAR_W,
    BODY_HALO,
    CORE_R,
    ENEMY_LOW,
    ENEMY_NUMBER,
    GUTTER,
    GUTTER_X,
    HALO_R,
    HOME_GAP,
    HOME_HERO_W,
    HOME_PAD,
    HOME_STAGE_W,
    LOG_LINES,
    LOG_TRIM,
    MAX_SESSION_FAILURES,
    MONO,
    NAV,
    NAV_SPLIT,
    PIP_EMPTY,
    PLAYER_LOW,
    REPO_URL,
    RETRY_NEXT_MS,
    STAGE_TONE,
    STALL_SECONDS,
    TRAIT_KEYS,
    UI,
    BrawlerCard,
    CoachRow,
    CommandPalette,
    CommandPill,
    EmptyState,
    FormStrip,
    HeroStage,
    HistoryRow,
    HomeBackdrop,
    LinkRow,
    LiveCard,
    ModeMini,
    ModeRow,
    PageHeader,
    Pitch,
    PlaystyleRow,
    QueueCard,
    SessionCard,
    SettingRow,
    SheenBar,
    SituationCard,
    TitleRule,
    WeightsStrip,
    _clamp01,
    _OrphanImageTk,
    bar_boxes,
    ease_enemies,
    enemy_tone,
    field_view,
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
    local_reach,
    local_reasons,
    local_role,
    mark,
    normalise_snap,
)


def dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass



def dark_title_bar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.byref(ctypes.c_int(1))
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, on, 4)
    except Exception:
        pass



class App(tk.Tk):
    def __init__(self, mode_id: str | None = None, *, persist: bool = True,
                 hidden: bool = False, language: str | None = None):
        super().__init__()
        if hidden:
            # Withdraw before the first update: building the shell calls
            # update_idletasks, which would map a visible window for a moment.
            self.withdraw()
        dpi_aware()
        self.title(banner())
        self.geometry("1320x860")
        self.minsize(1120, 700)
        self.configure(bg=T.BG)
        dark_title_bar(self)

        self._persist = persist
        self._noted_save_error = None
        # Widgets ask this before starting an animation loop. Hidden windows
        # (tests, the selftest) stay completely still and deterministic.
        self.animations = not hidden
        self._portraits = {}
        self.settings = load_settings()
        # A forced language is for tests and the selftest; the app reads the
        # saved one. It is fixed for the life of the window: changing it saves
        # the choice and restarts, instead of rebuilding every label in place.
        self.language = normalise_language(
            language if language is not None else self.settings.get("language"))
        override = mode_id is not None
        chosen = mode_id or self.settings.get("mode") or DEFAULT_MODE
        self.mode_id = chosen if chosen in MODES else DEFAULT_MODE
        self.playstyle_file = resolve_playstyle(self.settings.get("playstyle", ""))
        if override and self.mode_id in MODES:
            # A launch override must not play the previous mode's file: the
            # packaged shortcut opens Solo Showdown, so its file has to follow.
            bundled = os.path.abspath(playstyles_dirs()[0])
            if os.path.dirname(os.path.abspath(self.playstyle_file)) == bundled:
                wanted = playstyle_path_for(self.mode_id)
                if wanted:
                    self.playstyle_file = wanted
        self.recording = bool(self.settings.get("record", True))
        self.picker = Picker()
        # With persist off (tests and the selftest) the coach stays empty and
        # writes nothing; the real app loads the saved learning file.
        self.learning = Learning(enabled=self._persist)
        self.auto_next = bool(self.settings.get("auto_next", True))
        self._auto_job = None
        self._failures = 0
        self._watchdogged = False
        # Set when this session was stopped on purpose or by the watchdog.
        # A terminal message that arrives afterwards must not start another.
        self._stop_requested = False
        # A failed session waiting for its retry. Explicit so cancelling the
        # wait never has to read the pill's copy to know what it is cancelling.
        self._retry_pending = False
        self.autopick = bool(self.settings.get("autopick", True))
        self.pinned = str(self.settings.get("pinned") or "") if self.autopick else ""
        if self.pinned not in BY_ID:
            self.pinned = ""
        # Do not keep a pin in the file that the running app is ignoring.
        self.settings["pinned"] = self.pinned
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick,
                                       learning=self.learning)

        self.events: queue.Queue = queue.Queue()
        self.runner: Runner | None = None
        self.session = 0
        self.snaps: list = []
        self.view: dict = {}
        self.trail: list = []
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.goal_at = -10.0
        self.goals = 0
        self.draws = 0
        self.palette_open = False
        self._summarized = False
        self._ui_at = 0.0
        self._pulse_at = 0.0
        self._ticks = 0
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self.paused = False
        self.current_page = None
        self._slide_job = None

        self._build_shell()
        self._build_pages()
        self.show_page("home")
        self._apply_mode(self.mode_id, restart=False, save=not override)
        self.palette = CommandPalette(self)

        icon = asset_path("assets", "icon.png")
        if os.path.exists(icon):
            try:
                self._icon = tk.PhotoImage(file=icon)
                self.iconphoto(True, self._icon)
            except Exception:
                pass

        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<space>", self._space)
        self.bind("<Key-p>", self._pause_key)
        self.bind_all("<Control-k>", lambda e: self.toggle_palette())
        self.bind("<Escape>", lambda e: self.palette_open and self.close_palette())
        self._poll_job = self.after(60, self._poll)
        # No session: 20 Hz is plenty for the idle shell. Starting a match
        # accelerates the next tick to the 60 Hz frame loop on its own.
        self._tick_job = self.after(50, self._tick)

    # ---------- shell ----------
    def _build_shell(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        rail = tk.Frame(self, bg=T.RAIL, width=238)
        rail.grid(row=0, column=0, sticky="ns")
        rail.grid_propagate(False)
        rail.pack_propagate(False)   # its children are packed: keep 238 px
        # The rail, the header and the cards share one edge strength.
        tk.Frame(self, bg=T.EDGE, width=1).grid(row=0, column=0, sticky="nse")

        brand = tk.Frame(rail, bg=T.RAIL)
        brand.pack(fill="x", padx=18, pady=(22, 18))
        mark = tk.Canvas(brand, width=40, height=40, bg=T.RAIL, highlightthickness=0)
        mark.pack(side="left")
        T.rounded(mark, 1, 1, 39, 39, 10, fill=T.ACCENT_TINT, outline=T.LINE)
        markart.draw(mark, 26, 7, 7, color=T.ACCENT)
        names = tk.Frame(brand, bg=T.RAIL)
        names.pack(side="left", padx=(10, 0))
        tk.Label(names, text=APP_NAME, bg=T.RAIL, fg=T.TEXT,
                 font=(UI, 14, "bold"), anchor="w").pack(anchor="w")
        tk.Label(names, text="Brawl Stars \u00b7 sandbox", bg=T.RAIL, fg=T.DIM,
                 font=(UI, 8), anchor="w").pack(anchor="w")

        self.nav = {}
        self._page_icons = dict(NAV)
        for index, (key, icon_name) in enumerate(NAV):
            label_text = self.t("nav." + key)
            if index == NAV_SPLIT:
                T.divider(rail).pack(fill="x", padx=20, pady=(14, 12))
            badge = str(len(MODES)) if key == "queue" else ""
            item = T.NavItem(rail, icon_name, label_text,
                             lambda k=key: self.show_page(k), badge=badge,
                             quiet=index >= NAV_SPLIT,
                             animate=self.animations)
            item.pack(fill="x", padx=10, pady=2)
            self.nav[key] = item

        bottom = tk.Frame(rail, bg=T.RAIL)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 16))
        # A quiet version card, clearly lifted off the rail so it is a card
        # and not a patch of the same colour.
        rail_fill = T.RAISED
        card = T.Panel(bottom, fill=rail_fill, border=None,
                       radius=T.RADIUS_INSET, pad=T.PAD_TIGHT, bg=T.RAIL,
                       height=58)
        card.pack(fill="x")
        inner = card.body
        tiny = tk.Canvas(inner, width=26, height=26, bg=rail_fill,
                         highlightthickness=0)
        tiny.pack(side="left")
        markart.draw(tiny, 26, 0, 0, color=T.ACCENT)
        copy = tk.Frame(inner, bg=rail_fill)
        copy.pack(side="left", padx=(8, 0))
        tk.Label(copy, text="%s v%s" % (APP_NAME, __version__), bg=rail_fill,
                 fg=T.TEXT, font=(UI, 8, "bold"), anchor="w").pack(anchor="w")
        self.rail_state = tk.Label(copy, text="Idle", bg=rail_fill, fg=T.MUTED,
                                   font=(UI, 7), anchor="w")
        self.rail_state.pack(anchor="w")
        self.rail_dot = tk.Canvas(inner, width=12, height=12, bg=rail_fill,
                                  highlightthickness=0)
        self.rail_dot.pack(side="right")
        self.rail_dot.create_oval(3, 3, 9, 9, fill=T.MUTED, outline="",
                                  tags="dot")

        LinkRow(bottom, "code", "Source code", self.open_repo).pack(
            fill="x", pady=(12, 2))
        LinkRow(bottom, "external", "MIT license",
                lambda: self._open("https://opensource.org/license/mit")).pack(
            fill="x")

        main = tk.Frame(self, bg=T.BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        top = tk.Frame(main, bg=T.BG)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        titles = tk.Frame(top, bg=T.BG)
        titles.grid(row=0, column=0, sticky="w", padx=GUTTER_X, pady=(11, 0))
        texts = tk.Frame(titles, bg=T.BG)
        texts.grid(row=0, column=1, sticky="nw")
        self.title_lbl = tk.Label(texts, text="Dashboard", bg=T.BG, fg=T.TEXT,
                                  font=(UI, 17, "bold"), anchor="w")
        self.title_lbl.pack(anchor="w")
        self.sub_lbl = tk.Label(texts, text="", bg=T.BG, fg=T.MUTED,
                                font=(UI, 8), anchor="w")
        self.sub_lbl.pack(anchor="w")
        self.title_rule = TitleRule(texts, self)
        self.title_rule.pack(anchor="w", pady=(3, 0))
        # The page's own mark, in the header: the active nav item and the
        # title now say the same thing with the same tile. The badge is as
        # tall as the title's line and the tile is centred in it, so it
        # tracks the type at any DPI instead of sitting six pixels high.
        badge = tk.Frame(titles, bg=T.BG, width=24,
                         height=self.title_lbl.winfo_reqheight())
        badge.grid(row=0, column=0, sticky="n", padx=(0, 9))
        badge.pack_propagate(False)
        self.page_icon = tk.Canvas(badge, width=24, height=24, bg=T.BG,
                                   highlightthickness=0, bd=0)
        self.page_icon.place(x=0, rely=0.5, anchor="w")
        T.rounded(self.page_icon, 0.5, 0.5, 23.5, 23.5, T.RADIUS_BADGE,
                  fill=T.ACCENT_TINT,
                  outline=T.mix(T.LINE, T.ACCENT, 0.22))
        # A 1 px catch of copper on the straight top: the badge is a small
        # card and gets the same lit edge as every other card.
        self.page_icon.create_line(
            7.5, 1.5, 16.5, 1.5, width=1,
            fill=T.mix(T.ACCENT_TINT, T.ACCENT, 0.32))

        actions = tk.Frame(top, bg=T.BG)
        actions.grid(row=0, column=1, sticky="e", padx=GUTTER_X, pady=(16, 0))
        CommandPill(actions, self.toggle_palette).pack(side="left", padx=(0, 10))
        # The status chip owns its own dot; a second free-floating dot beside it
        # was saying the same thing twice, one accent apart.
        self.status_pill = T.Pill(actions, "Idle", tone=T.MUTED)
        self.status_pill.pack(side="left", padx=(0, 12))
        T.IconButton(actions, "power", self.toggle, size=32).pack(side="left")
        # The header band is closed by a hairline drawn inside the bar's own
        # height, so every page keeps the height the adaptive thresholds
        # count on. It uses the cards' EDGE: the rail, the header and the
        # page are bounded at one strength.
        tk.Frame(top, bg=T.EDGE, height=1).place(
            x=0, rely=1.0, anchor="sw", relwidth=1, height=1)
        self.content = tk.Frame(main, bg=T.BG)
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        if self.animations:
            self.sheen = SheenBar(main, self)
            self.sheen.place(x=0, y=0, relwidth=1, height=2)

    def _build_pages(self):
        self.pages = {
            "home": HomePage(self.content, self),
            "dashboard": DashboardPage(self.content, self),
            "queue": QueuePage(self.content, self),
            "brawlers": BrawlersPage(self.content, self),
            "playstyles": PlaystylesPage(self.content, self),
            "history": HistoryPage(self.content, self),
            "profile": ProfilePage(self.content, self),
            "logs": LogsPage(self.content, self),
            "settings": SettingsPage(self.content, self),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def portrait(self, brawler_id: str, size: int):
        """Cached face for a brawler at one of the shipped sizes."""
        key = (brawler_id, int(size))
        if key not in self._portraits:
            self._portraits[key] = portraits.load(self, brawler_id, int(size))
        return self._portraits[key]

    def t(self, key: str, **fmt):
        """The shell's words in the language this window was opened with."""
        return tr(self.language, key, **fmt)

    def show_page(self, key: str):
        if key not in self.pages:
            return
        page = self.pages[key]
        previous = self.pages.get(self.current_page) if self.current_page else None
        if previous is not None and previous is not page:
            # A transition can be interrupted by another tab press. The old
            # page must go back to a zero margin before it is hidden.
            previous.grid_configure(pady=(0, 0))
            if hasattr(previous, "on_hide"):
                previous.on_hide()
        page.tkraise()
        self.current_page = key
        title = self.t("page.%s.title" % key)
        self.title_lbl.configure(text=title)
        self.sub_lbl.configure(text=self.t("page.%s.sub" % key))
        self.page_icon.delete("glyph")
        before = set(self.page_icon.find_all())
        T.icon(self.page_icon, self._page_icons.get(key, "play"), 12, 12,
               size=14, color=T.ACCENT, width=1.5)
        for item in self.page_icon.find_all():
            if item not in before:
                self.page_icon.addtag_withtag("glyph", item)
        self.title_rule.set_target(T.measure(title, 17, "bold"),
                                   self.animations)
        for name, item in self.nav.items():
            item.set_active(name == key)
        if self.animations:
            self._slide_page(page)
        if hasattr(page, "on_show"):
            page.on_show()

    def _slide_page(self, page):
        if self._slide_job is not None:
            try:
                self.after_cancel(self._slide_job)
            except tk.TclError:
                pass
            self._slide_job = None
        steps = 7

        def step(index):
            self._slide_job = None
            if (not page.winfo_exists()
                    or self.pages.get(self.current_page) is not page):
                return
            page.grid_configure(pady=(max(0, int(10 * (index / float(steps)))), 0))
            if index > 0:
                self._slide_job = self.after(18, step, index - 1)

        page.grid_configure(pady=(10, 0))
        self._slide_job = self.after(18, step, steps)

    # ---------- actions ----------
    def _space(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle()

    def _pause_key(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle_pause()

    def toggle(self):
        if self.runner:
            self.stop()
        else:
            self.start()

    def start(self, *, _auto: bool = False):
        if not _auto:
            self._failures = 0
        if self.runner:
            return
        if self._auto_job:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        if hasattr(self, "session_card"):
            self.session_card.set_pending_next(False)
        mode = get(self.mode_id)
        self.session += 1
        self._summarized = False
        self._watchdogged = False
        self._stop_requested = False
        self._retry_pending = False
        self.paused = False
        self._pause_event = threading.Event()
        self.goals = 0
        self.trail = []
        self.snaps = []
        self.view = {}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.stat_cards[0].set("0")
        self.stat_cards[0].set_label("Frame rate")
        self.stat_cards[1].set("0")
        self.stat_cards[2].set("0")
        self.stat_cards[3].set("0", tone=T.TEXT)
        T.fit_stat_row(self.stat_cards)
        self.stat_cards[0].spark.clear()
        self._sync_home()
        self.session_card.set_goals(0)
        self.session_card.set_clock("0:00", 0.0)
        self.situation_card.set_idle()
        self._refresh_pick()
        self._log("sandbox \u00b7 no device attached, nothing reaches the game", "dim")
        self._log("starting simulator \u00b7 %s" % mode.name, "dim")
        self._log("%s \u00b7 %s \u00b7 %d%% match"
                  % ("pinned pick" if self.pick.pinned
                     else ("manual pick" if self.pick.manual else "auto pick"),
                     self.pick.name, self.pick.match), "ok")
        stop = threading.Event()
        self._stop_event = stop
        risk = self.learning.aggression(self.mode_id, self.pick.id)
        volley = self.learning.cadence_prior(self.mode_id)
        self.runner = Runner(self.mode_id, self.playstyle_file, self.events, stop,
                             record=self.recording, session=self.session,
                             brawler=self.pick.id, pause=self._pause_event,
                             aggression=risk, volley=volley)
        if abs(risk - 1.0) > 1e-6:
            self._log("coach risk \u00d7%.2f for %s" % (risk, self.pick.name), "dim")
        if volley:
            self._log("enemy tempo from earlier matches \u00b7 %.2f s" % volley, "dim")
        self.runner.start()
        self._live_ui(True)

    def _cancel_next(self, message: str | None = None):
        """Cancel the pending timer and leave no stale Retrying state behind."""
        if self._auto_job:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        self.session_card.set_pending_next(False)
        if self._retry_pending:
            self._retry_pending = False
            self._status("Idle", T.MUTED)
            self.session_card.state.configure(text="Ready", fg=T.TEXT)
            self.session_card.badge.set("IDLE", tone=T.MUTED,
                                        fill=T.SURFACE2, border=T.LINE)
        self._failures = 0
        if message:
            self._log(message, "dim")

    def stop(self):
        if not self.runner:
            if self._auto_job:
                self._cancel_next("auto next cancelled")
            return
        self._stop_requested = True
        self._stop_event.set()
        runner = self.runner
        runner.join(timeout=2.0)
        if runner.is_alive():
            # A blocked capture cannot be killed safely from Python. Do not
            # let a second session compete with the old thread for the source.
            self._watchdogged = True
            self._log("engine did not stop; close the app to release it", "err")
            self._status("Stalled", T.BAD, fill=T.mix(T.SURFACE, T.BAD, 0.10),
                         border=T.mix(T.LINE, T.BAD, 0.35))
            self.session_card.state.configure(text="Stalled", fg=T.BAD)
            self.session_card.badge.set("STALL", tone=T.BAD,
                                        fill=T.mix(T.SURFACE, T.BAD, 0.10),
                                        border=T.mix(T.LINE, T.BAD, 0.35))
            self.session_card.start_btn.set_enabled(False)
            self.session_card.stop_btn.set_enabled(False)
            self.session_card.pause_btn.set_enabled(False)
            return
        self.runner = None
        self._failures = 0
        self._watchdogged = False
        self.paused = False
        self._pause_event.clear()
        self._live_ui(False)
        self.live_card.set_live(False)

    def toggle_pause(self):
        """Pause the world, not the app: the clock and the taps stop."""
        if not self.runner:
            return
        self.paused = not self.paused
        if self.paused:
            self._pause_event.set()
            self.session_card.set_paused(True)
            self._status("Paused", T.ACCENT, fill=T.ACCENT_TINT,
                         border=T.mix(T.LINE, T.ACCENT, 0.4))
            self._log("session paused \u00b7 clock holds", "dim")
            # Home mirrors the app, so it has to hear about a pause as well:
            # otherwise its own chip keeps saying the match is running, and a
            # held clock is not a field that is drawing frames.
            self._sync_home()
            self.live_card.set_live(False)
        else:
            self._pause_event.clear()
            if self.runner is not None:
                self.runner.last_progress = time.monotonic()
            self.session_card.set_paused(False)
            self._live_ui(True)
            self._log("session resumed", "dim")

    def _status(self, text, tone, fill=None, border=None, rail=None):
        """One owner for the top status: pill, rail label and rail dot.

        Painting the three from one call means a state cannot show one colour
        in the pill and another in the rail, which is the drift that once left
        a failed session looking retried in one place and failed in the other.
        """
        self.status_pill.set(text, tone=tone,
                             fill=T.SURFACE2 if fill is None else fill,
                             border=T.LINE if border is None else border)
        self.rail_state.configure(text=text, fg=tone if rail is None else rail)
        self.rail_dot.itemconfigure("dot", fill=tone)

    def _live_ui(self, live: bool):
        if not live:
            self.paused = False
            self._pause_event.clear()
        self.session_card.set_live(live)
        if live:
            self._status("Running", T.OK,
                         fill=T.mix(T.SURFACE, T.OK, 0.10),
                         border=T.mix(T.LINE, T.OK, 0.35), rail=T.TEXT)
        else:
            self._status("Idle", T.MUTED)
        self.live_card.set_live(live)
        if not live:
            self.session_card.state.configure(text="Ready")
        self._sync_home()

    def _sync_home(self):
        """The start page mirrors the app; it never decides anything itself."""
        page = getattr(self, "pages", {}).get("home")
        if page is not None:
            page.sync()

    def _apply_mode(self, mode_id, restart=True, save=True):
        self.mode_id = mode_id
        mode = get(mode_id)
        self.session_card.set_mode(mode)
        self._refresh_pick()
        self.session_card.set_playstyle(os.path.basename(self.playstyle_file))
        self.queue_card.refresh()
        if hasattr(self, "pages"):
            self.pages["queue"].refresh()
        if save:
            self.settings["mode"] = mode_id
            self._save()
        if restart and self.runner:
            self.stop()
            self.start()

    def set_mode(self, mode_id):
        """Switch mode and let the mode choose both halves of the auto pick.

        A pin is a choice for the mode it was made in. Carrying it into every
        other mode is how the grid ended up looking pinned everywhere, so a
        mode change clears it and the recommendation takes over. The play file
        follows the mode too, unless the loaded file is a custom one.
        """
        if mode_id not in MODES:
            return
        changed = mode_id != self.mode_id
        followed = False
        if changed and self.pinned:
            self.pinned = ""
            self.settings["pinned"] = ""
            self._log("pin cleared \u00b7 the mode picks now", "dim")
        # Outside `changed`: selecting the mode already active is how a user
        # repairs a stale file. A custom file outside the bundled folder is
        # still theirs and is never replaced.
        bundled = os.path.abspath(playstyles_dirs()[0])
        current_dir = os.path.dirname(os.path.abspath(self.playstyle_file))
        if current_dir == bundled:
            wanted = playstyle_path_for(mode_id)
            if wanted and os.path.abspath(wanted) != os.path.abspath(
                    self.playstyle_file):
                self.playstyle_file = wanted
                self.settings["playstyle"] = os.path.basename(wanted)
                followed = True
        # Re-selecting the active mode is a no-op unless it repaired the file;
        # otherwise it would stop and restart a healthy session for nothing.
        self._apply_mode(mode_id, restart=changed or followed)
        if changed or followed:
            self._log("mode %s \u00b7 %s \u00b7 %s" % (
                get(mode_id).name, self.pick.name,
                os.path.basename(self.playstyle_file)), "ok")
        if self.current_page == "settings":
            self.pages["settings"].on_show()

    def set_playstyle(self, path):
        if not os.path.isfile(path):
            return
        self.playstyle_file = path
        bundled = os.path.dirname(os.path.abspath(path)) == os.path.abspath(
            playstyles_dirs()[0])
        self.settings["playstyle"] = os.path.basename(path) if bundled else path
        self.session_card.set_playstyle(os.path.basename(path))
        self._save()
        self._log("playstyle set to %s" % os.path.basename(path), "ok")
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload()
        if self.current_page == "settings":
            self.pages["settings"].on_show()
        if self.runner:
            self.stop()
            self.start()

    def reload_playstyles(self):
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload()
        self._log("playstyles reloaded", "dim")

    def set_recording(self, value):
        self.recording = bool(value)
        self.settings["record"] = self.recording
        self._save()
        self._log("recording %s" % ("on" if value else "off"), "dim")

    def set_auto_next(self, value):
        """Run the next sandbox match after a result, until the user stops it."""
        self.auto_next = bool(value)
        self.settings["auto_next"] = self.auto_next
        self._save()
        if not self.auto_next and self._auto_job:
            self._cancel_next()
        self._log("auto next %s" % ("on" if value else "off"), "dim")

    def _schedule_next(self, delay_ms: int = AUTO_NEXT_MS, message: str | None = None):
        if self._auto_job:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
        self._auto_job = self.after(delay_ms, self._auto_start)
        if message is None:
            message = "next match in %.1f s \u00b7 auto next" % (delay_ms / 1000.0)
        self._log(message, "dim")

    def _auto_start(self):
        self._auto_job = None
        if not self.auto_next or self.runner:
            return
        self._refresh_pick()
        self.start(_auto=True)

    # ---------- auto pick ----------
    def _refresh_pick(self):
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick,
                                       learning=self.learning)
        if hasattr(self, "session_card"):
            self.session_card.set_brawler(self.pick.name)
        page = getattr(self, "pages", {}).get("brawlers")
        if page is not None:
            page.refresh()
        self._sync_home()

    def _pick_changed(self):
        """One owner for the side effects of changing the pin or the mode."""
        self.settings["autopick"] = self.autopick
        self.settings["pinned"] = self.pinned
        self._save()
        self._refresh_pick()
        if self.current_page == "settings":
            self.pages["settings"].on_show()
        if self.runner:
            self.stop()
            self.start()

    def set_pinned(self, brawler_id):
        """Pin a brawler for every mode; the same one again clears the pin."""
        brawler_id = str(brawler_id or "")
        if brawler_id and brawler_id not in BY_ID:
            return
        if brawler_id and not self.autopick:
            self.autopick = True          # a tap is a deliberate choice
        self.pinned = "" if self.pinned == brawler_id else brawler_id
        self._pick_changed()
        self._log("pin cleared \u00b7 auto picks again" if not self.pinned
                  else "pinned %s \u00b7 %d%% match" % (self.pick.name,
                                                       self.pick.match), "dim")

    def set_autopick(self, value):
        self.autopick = bool(value)
        if not self.autopick:
            self.pinned = ""
        self._log("auto pick %s" % ("on" if value else "off \u00b7 Bull plays"),
                  "dim")
        self._pick_changed()

    def set_language(self, code):
        """Save the next language; the window keeps its current words."""
        code = normalise_language(code)
        self.settings["language"] = code
        self._save()
        self._log("language %s \u00b7 restart to apply" % LANGUAGES[code], "dim")
        page = getattr(self, "pages", {}).get("settings")
        if page is not None and hasattr(page, "refresh_language"):
            page.refresh_language()

    def restart_app(self):
        """Relaunch the frozen app so the saved language is read again."""
        if self.runner:
            self.stop()
        self._save()
        if not getattr(sys, "frozen", False):
            self._log(self.t("settings.restart_dev"), "dim")
            return
        try:
            subprocess.Popen([sys.executable])
        except OSError as exc:
            self._log("could not restart: %s" % exc, "err")
            return
        self.destroy()

    def _save(self):
        if not self._persist:
            return
        save_settings(self.settings)
        self._note_save_errors()

    def _note_save_errors(self):
        """Make a failed save visible outside Settings the moment it happens."""
        page = getattr(self, "pages", {}).get("settings")
        if page is not None:
            page.refresh_persistence()
        message = save_error_text(self)
        if not message:
            self._noted_save_error = None
        elif (message != getattr(self, "_noted_save_error", None)
              and "logs" in getattr(self, "pages", {})):
            self._noted_save_error = message
            self._log("not saved: %s" % message, "err")

    # ---------- data ----------
    def _poll(self):
        try:
            while True:
                msg = self.events.get_nowait()
                if msg.get("session") not in (None, self.session):
                    continue            # the tail of a session we already replaced
                try:
                    self._handle(msg)
                except Exception as exc:  # one bad frame must not stop the app
                    self._log("ui error: %r" % (exc,), "err")
        except queue.Empty:
            pass
        self._poll_job = self.after(50, self._poll)

    def _handle(self, msg):
        kind = msg.get("type")
        if kind == "frame":
            self._frame(msg)
        elif kind == "log":
            self._log(msg.get("text", ""), msg.get("level", "txt"))
        elif kind == "stopped":
            self._finish(msg.get("summary"), msg.get("session"))

    def _frame(self, msg):
        msg["_at"] = time.perf_counter()
        self.snaps.append(msg)
        if len(self.snaps) > 2:
            self.snaps.pop(0)

        self.targets["fps"] = msg["fps"]
        self.targets["frames"] = msg["frames"]
        self.targets["actions"] = msg["actions"]
        self.stat_cards[3].set(msg["errors"],
                               tone=T.BAD if msg["errors"] else T.TEXT)
        T.fit_stat_row(self.stat_cards)
        self.stat_cards[0].push(msg["fps"])
        self.live_card.set_live(not self.paused)
        self.session_card.set_goals(msg.get("goals", 0))
        clock = msg.get("clock")
        span = msg.get("match_len") or 150.0
        if clock is not None:
            self.session_card.set_clock(fmt_time(clock), 1.0 - clock / span)
        else:
            self.session_card.set_clock(fmt_time(msg.get("uptime")), 0.0)
        clock_note = "of %s" % fmt_time(span) if clock is not None else "session"
        self.session_card.clock_note.configure(text=clock_note)

        now = time.perf_counter()
        if now - self._ui_at >= 0.05:
            self._ui_at = now
            self.situation_card.update_from(msg)

        goals = msg.get("goals", 0)
        if goals != self.goals:
            if goals > self.goals:
                self.goal_at = now
                self._log("goal \u00b7 %d" % goals, "ok")
            self.goals = goals

        ball = msg.get("ball")
        if not ball:
            self.trail = []
        else:
            jump = 0.0
            if self.trail:
                jump = abs(ball[0] - self.trail[-1][0]) + abs(ball[1] - self.trail[-1][1])
            if jump > 120:
                self.trail = [ball]
            elif not self.trail or jump > 10:
                self.trail.append(ball)
                if len(self.trail) > 6:
                    self.trail.pop(0)

    def _finish(self, summary, session=None):
        if session is not None and session != self.session:
            return
        if self._summarized:
            # Never touch the card twice for one terminal message: the second
            # pass would wipe a result that is already on screen.
            return
        if self._watchdogged:
            # The watchdog already declared this session stalled. A late
            # summary from a blocked source is not a result we trust.
            return
        self.runner = None
        self._watchdogged = False
        self._live_ui(False)
        self.session_card.state.configure(text="Ready")
        if not summary:
            self._log("session ended", "dim")
            return
        self._summarized = True
        failed = bool(summary.get("failed"))
        frames = summary.get("frames", 0)
        actions = summary.get("actions", 0)
        goals = summary.get("goals", 0)
        avg = summary.get("avg_fps", 0.0)
        # `0.0` active is a real value: a session paused before its first
        # step must not fall back to wall time and teach the coach.
        active = summary.get("active")
        if active is None:
            active = summary.get("uptime") or 0.0
        ended = bool(summary.get("ended", summary.get("finished")))
        result = summary.get("result")
        if result not in ("win", "loss", "open"):
            result = ("win" if summary.get("won")
                      else ("loss" if summary.get("finished") else "open"))
        if failed:
            # A crash after the detector decided a result is not a victory.
            # It is an open, failed session, and the coach must not learn it.
            result = "open"
            ended = False
        if self._stop_requested and not ended:
            # A manual Stop forbids a retry. An open/failed late message is
            # stale UI noise; a decided win or loss below is still recorded.
            return
        finished = result in ("win", "loss")
        won = result == "win"
        self.stat_cards[0].set("%d" % round(avg))
        self.stat_cards[0].set_label("Avg fps")
        self.stat_cards[1].set(fmt_count(frames))
        self.stat_cards[2].set(fmt_count(actions))
        T.fit_stat_row(self.stat_cards)
        label = {"win": "match won", "loss": "match lost",
                 "open": "match open" if ended else "session open"}[result]
        self._log("summary \u00b7 %s \u00b7 %d goal%s \u00b7 %s frames \u00b7 "
                  "%s actions \u00b7 %d avg fps"
                  % (label, goals, "" if goals == 1 else "s",
                     fmt_count(frames), fmt_count(actions), round(avg)), "ok")
        if failed:
            self._failures += 1
        else:
            self._failures = 0
        retry = bool(failed and self._persist and self.auto_next
                     and self._failures < MAX_SESSION_FAILURES)
        if failed and not retry and self._persist and self.auto_next:
            self._log("auto next stopped after %d engine failure%s"
                      % (self._failures, "" if self._failures == 1 else "s"),
                      "err")
        pending = bool(retry or (not failed and ended and self._persist
                                 and self.auto_next))
        if self._stop_requested:
            pending = False
        self.session_card.set_result(result, ended=ended, pending=pending,
                                     failed=failed)
        if failed:
            if pending:
                self._status("Retry", T.ACCENT, fill=T.ACCENT_TINT,
                             border=T.mix(T.LINE, T.ACCENT, 0.4))
            else:
                self._status("Failed", T.BAD,
                             fill=T.mix(T.SURFACE, T.BAD, 0.10),
                             border=T.mix(T.LINE, T.BAD, 0.35))
        elif ended and result == "open":
            self._status("Open", T.MUTED)
        elif finished:
            color = T.OK if won else T.BAD
            self._status("Won" if won else "Lost", color,
                         fill=T.mix(T.SURFACE, color, 0.10),
                         border=T.mix(T.LINE, color, 0.35))
        # Only a failed session is waiting to be retried; the wait is a fact
        # of this session, not something a button reads off the pill.
        self._retry_pending = bool(failed and pending)
        if self.current_page == "history":
            self.pages["history"].on_show()
        if self._persist and not failed:
            # Keep the enemy rhythm this mode showed: the next session starts
            # knowing it instead of learning it again from zero.
            self.learning.note_cadence(summary.get("mode") or self.mode_id,
                                       summary.get("volley"))
        if self._persist and not failed and self.learning.record(
                summary.get("mode") or self.mode_id,
                summary.get("brawler") or self.pick.id,
                goals, active, frames, actions,
                finished=finished, won=won):
            self._log("coach \u00b7 learned from %d goal%s \u00b7 %s"
                      % (goals, "" if goals == 1 else "s",
                         summary.get("brawler") or self.pick.name), "dim")
            self._refresh_pick()
            if self.current_page == "profile":
                self.pages["profile"].refresh()
        if self._persist:
            self._note_save_errors()
        if pending and not self.runner:
            if failed:
                self._schedule_next(
                    RETRY_NEXT_MS,
                    "engine retry %d/%d in %.1f s"
                    % (self._failures, MAX_SESSION_FAILURES,
                       RETRY_NEXT_MS / 1000.0))
            else:
                self._schedule_next()

    # ---------- animation ----------
    def _visible(self) -> bool:
        """The window can actually show a frame (not iconic or withdrawn)."""
        try:
            return self.state() != "iconic" and bool(self.winfo_viewable())
        except tk.TclError:
            return False

    def _tick(self):
        # Frozen when no session runs: the last drawn frame stays on screen.
        # One bad frame must not stop the animation for the rest of the run.
        try:
            self._ticks += 1
            if self._stalled():
                self._watchdog()
            visible = self._visible()
            if self.runner and self.snaps:
                self._ease_view(self.snaps[-1])
                if self.current_page == "dashboard" and visible:
                    alpha = max(0.0, 1.0 - (time.perf_counter() - self.goal_at) / 1.4)
                    self.pitch.set_view(self.view or None, list(self.trail), alpha)
                    self.draws += 1
                    self._ease_stats()
                    if self._ticks % 2 == 0:
                        self.situation_card.radar.rotate(0.09)
                if time.perf_counter() - self._pulse_at > 0.08:
                    self._pulse_at = time.perf_counter()
                    self._pulse()
        finally:
            # A live match only needs 60 Hz when its field is on screen. On
            # Home the engine keeps running, but repainting a hidden pitch is
            # wasted work and made the whole app feel heavy.
            fast = (self.runner is not None and self.current_page == "dashboard"
                    and visible)
            self._tick_job = self.after(16 if fast else 50, self._tick)

    def _stalled(self) -> bool:
        """A stall is a live thread that stopped producing frames.

        A finished thread is not stalled: its summary is already queued and
        the poll will paint the real result. Asking `is_alive()` keeps a slow
        moment of Tk from turning a match that was already decided into a
        fake stall that throws the result away.
        """
        runner = self.runner
        if not runner or self._watchdogged or self.paused:
            return False
        gap = time.monotonic() - getattr(runner, "last_progress", 0.0)
        if gap < STALL_SECONDS:
            return False
        return bool(getattr(runner, "is_alive", lambda: True)())

    def _watchdog(self):
        """A source that stops answering must not look like a running match.

        Python cannot safely kill a thread blocked inside a capture call, so
        this stops the retry loop, keeps the Stop button available and tells
        the truth. A real device may need the app restarted.
        """
        if not self.runner or self._watchdogged:
            return
        self._watchdogged = True
        self._stop_event.set()
        self._log("watchdog \u00b7 no frame for %.0f s; session stalled"
                  % STALL_SECONDS, "err")
        self._status("Stalled", T.BAD, fill=T.mix(T.SURFACE, T.BAD, 0.10),
                     border=T.mix(T.LINE, T.BAD, 0.35))
        self.session_card.state.configure(text="Stalled", fg=T.BAD)
        self.session_card.badge.set("STALL", tone=T.BAD,
                                    fill=T.mix(T.SURFACE, T.BAD, 0.10),
                                    border=T.mix(T.LINE, T.BAD, 0.35))
        self.session_card.start_btn.set_enabled(False)
        self.session_card.stop_btn.set_enabled(True)
        self.session_card.pause_btn.set_enabled(False)

    def _ease_view(self, snap):
        """The field's view: positions glide, readings ease, keys are declared.

        A hand-kept list of eased keys silently dropped `stale` once, so the
        keys come from `FIELD_KEYS` and a test walks that tuple: a drop fails
        the suite instead of vanishing from the screen.
        """
        if not self.view:
            self.view = field_view(snap)
            return
        v = self.view
        k = 0.34

        def glide(a, b):
            return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)

        eased = {}
        if snap.get("player"):
            eased["player"] = (glide(v["player"], snap["player"])
                              if v.get("player") else snap["player"])
        else:
            eased["player"] = None
        eased["enemies"] = ease_enemies(v.get("enemies") or [],
                                        snap.get("enemies") or [], k=k)

        ball = snap.get("ball")
        eased["ball"] = glide(v["ball"], ball) if ball and v.get("ball") else ball
        # The ring and the pips glide like the bodies do: a reading that jumps
        # by a tenth of a bar every frame reads as flicker, not as damage.
        for key in ("hp", "ammo", "super"):
            value = snap.get(key)
            old = v.get(key)
            eased[key] = (value if value is None or old is None
                          else old + (value - old) * k)
        v.clear()
        v.update(field_view(snap))
        v.update(eased)
        v["move"] = snap.get("move") or (0.0, 0.0)

    def _ease_stats(self):
        for key, card in (("fps", self.stat_cards[0]), ("frames", self.stat_cards[1]),
                          ("actions", self.stat_cards[2])):
            self.shown[key] += (self.targets[key] - self.shown[key]) * 0.28
            value = int(round(self.shown[key]))
            card.set(fmt_count(value) if key != "fps" else str(value))
        T.fit_stat_row(self.stat_cards)

    def _pulse(self):
        if not self.runner:
            return
        # Breathe the chip's own dot, in its own colour: a paused session must
        # not pulse green just because a thread exists.
        wave = 0.5 + 0.5 * math.sin(time.perf_counter() * 4.0)
        self.status_pill.set_dot_tone(T.mix(self.status_pill.tone, T.TEXT,
                                            0.32 * wave))
        self.status_pill.beat(time.perf_counter())

    # ---------- logging ----------
    def _log(self, text, level="txt"):
        stamp = time.strftime("%H:%M:%S")
        widget = self.pages["logs"].text
        widget.configure(state="normal")
        # The one line of placeholders goes away with the first real line: it
        # is not a record and it must not stay at the top of the session.
        if widget.tag_ranges("hint"):
            widget.delete("hint.first", "hint.last + 1 line")
        widget.insert("end", "%s  %s\n" % (stamp, text), level)
        # An overnight playstyle error can produce thousands of lines. Keep the
        # visible panel bounded; MatchLogger still has the full session on disk.
        lines = int(widget.index("end-1c").split(".", 1)[0])
        if lines > LOG_LINES + LOG_TRIM:
            widget.delete("1.0", "%d.0" % (lines - LOG_LINES + 1))
        widget.see("end")
        widget.configure(state="disabled")

    def clear_log(self):
        widget = self.pages["logs"].text
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")
        self.pages["logs"].placeholder()
        self._noted_save_error = None

    # ---------- folders and links ----------
    def _open(self, path):
        try:
            os.startfile(path)  # noqa: S606 - Explorer for the user's own folder
        except (AttributeError, OSError):
            webbrowser.open(path)

    def open_logs(self):
        self._open(logs_dir())

    def open_session(self, path):
        """Open one recorded session: the file a History row stands for."""
        if not path or not os.path.isfile(path):
            self._log("that session file is gone", "err")
            return
        self._open(path)

    def open_data(self):
        self._open(os.path.dirname(settings_path()))

    def open_playstyles(self):
        self._open(playstyles_dirs()[1])

    def open_repo(self):
        webbrowser.open(REPO_URL)

    # ---------- command palette ----------
    def toggle_palette(self):
        if self.palette_open:
            self.close_palette()
        else:
            self.palette.open()

    def close_palette(self):
        self.palette.close()

    def destroy(self):
        for job in (getattr(self, "_poll_job", None),
                    getattr(self, "_tick_job", None),
                    getattr(self, "_auto_job", None)):
            if job:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        self._auto_job = None
        # Cached Font objects belong to this interpreter; let them finalize
        # before the root goes away (Tcl_AsyncDelete at process exit).
        T.clear_fonts()
        # A Tk image whose __del__ runs after the root is gone calls Tcl from
        # the GC and can abort the interpreter with Tcl_AsyncDelete. Delete it
        # while the interpreter is alive, then detach it from Tk.
        icon = getattr(self, "_icon", None)
        if icon is not None:
            try:
                icon.tk.call("image", "delete", icon.name)
            except Exception:
                pass
            icon.tk = _ORPHAN_IMAGE_TK
            self._icon = None
        super().destroy()

    def _close(self):
        if self.runner:
            self._stop_event.set()
            self.runner.join(timeout=1.5)
        self._save()
        self.destroy()



def run_ui(mode_id: str | None = None, background: bool = False) -> int:
    previous = 0
    if background:
        try:
            previous = ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            previous = 0

    app = App(mode_id, hidden=background)
    if background:
        # The window was built withdrawn, so nothing has been on screen yet.
        # Show it minimised without activating, then hand the focus back.
        app.attributes("-alpha", 0.0)
        app.update()
        try:
            hwnd = ctypes.windll.user32.GetParent(app.winfo_id())
            if not hwnd:
                raise OSError("no window frame")
            ctypes.windll.user32.ShowWindow(hwnd, 7)   # SW_SHOWMINNOACTIVE
        except Exception:
            app.deiconify()
            app.iconify()
        app.attributes("-alpha", 1.0)
        if previous:
            try:
                ctypes.windll.user32.SetForegroundWindow(previous)
            except Exception:
                pass
    app.mainloop()
    return 0



def selftest_ui(out_path: str = "ui-selftest.txt") -> int:
    """Build every page headlessly, run a session, write the result."""
    lines = []
    ok = True
    try:
        # The selftest checks the English shell by name, whatever the saved
        # preference is on the machine running it.
        app = App(DEFAULT_MODE, persist=False, hidden=True, language="en")
        # No mapped window here, but the selftest must still exercise the live
        # dashboard cards. This override is local to the smoke test.
        app._visible = lambda: True
        # The selftest is a smoke test of the shell, not of this machine's
        # saved pin: a user who pinned a brawler must not fail the build.
        app.autopick = True
        app.pinned = ""
        app.settings["pinned"] = ""
        app._refresh_pick()
        app.update_idletasks()
        app.update()
        lines.append("requested: %s" % app.geometry().split("+")[0])
        lines.append("pages: %d  (%s)" % (len(app.pages), ", ".join(app.pages)))
        lines.append("nav items: %d" % len(app.nav))
        # Every nav entry must have a page and nothing else: a page the menu
        # cannot reach is not part of the app.
        if len(app.pages) != len(NAV) or len(app.nav) != len(NAV):
            ok = False
            lines.append("FAIL: a page or a nav item is missing")

        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        match, _score, best = app.picker.best("brawl_ball")
        lines.append("brawler cards: %d  pick: %s %d%% match  why: %s"
                     % (len(page.cards), app.pick.name, app.pick.match,
                        app.pick.why))
        if len(page.cards) != len(ROSTER) or app.pick.id != best.id:
            ok = False
            lines.append("FAIL: the brawler grid or the auto pick is not ready")
        app.set_pinned("bull")
        app.update()
        lines.append("pinned: %s  session card: %s"
                     % (app.pick.name, app.session_card.brawler.cget("text")))
        if (not app.pick.pinned or app.pick.id != "bull"
                or app.session_card.brawler.cget("text") != "Bull"):
            ok = False
            lines.append("FAIL: pinning did not reach the pick or the session card")
        app.set_pinned("bull")
        app.update()
        if app.pick.pinned or app.pick.id != best.id:
            ok = False
            lines.append("FAIL: unpinning did not return to the mode's best fit")
        app.show_page("dashboard")
        app.update()

        app.show_page("queue")
        app.update()
        lines.append("queue title: %s  rows: %d"
                     % (app.title_lbl.cget("text"), len(app.pages["queue"].rows)))
        if app.title_lbl.cget("text") != "Queue" or len(app.pages["queue"].rows) != len(MODES):
            ok = False
            lines.append("FAIL: the queue page did not open with one row per mode")
        app.show_page("dashboard")
        app.update()

        # The command palette must filter and run a command.
        app.palette.open()
        app.update()
        app.palette.entry.insert(0, "gem grab")
        app.palette._refresh()
        app.palette._run_selected()
        app.update()
        lines.append("palette mode: %s" % app.mode_id)
        if app.mode_id != "gem_grab" or app.palette_open:
            ok = False
            lines.append("FAIL: the command palette did not select Gem Grab and close")
        app.set_mode("brawl_ball")
        app.update()

        app.start()
        for _ in range(150):
            app.update()
            time.sleep(0.02)
            if app.stat_cards[1].value.cget("text") != "0":
                break
        frames = app.stat_cards[1].value.cget("text")
        lines.append("frames after start: %s" % frames)
        lines.append("session state: %s" % app.session_card.state.cget("text"))
        lines.append("top status: %s" % app.status_pill.text)
        lines.append("situation: objective %s  health %s"
                     % (app.situation_card.big.cget("text"),
                        app.situation_card.meters["health"]._text))
        if frames == "0" or app.session_card.state.cget("text") != "Running":
            ok = False
            lines.append("FAIL: the session did not start")
        lines.append("session brawler: %s" % app.runner.brawler)
        if app.runner.brawler != app.pick.id:
            ok = False
            lines.append("FAIL: the session did not start with the picked brawler")
        if not app.snaps or app.snaps[-1].get("brawler") != app.pick.id:
            ok = False
            lines.append("FAIL: the frame does not carry the picked brawler")
        if app.status_pill.text != "Running":
            ok = False
            lines.append("FAIL: the status pill still says idle")
        if app.situation_card.radar.state.get("player") is None:
            ok = False
            lines.append("FAIL: the radar has no player")

        app.toggle_pause()
        app.update()
        lines.append("pause state: %s  top status: %s"
                     % (app.session_card.state.cget("text"), app.status_pill.text))
        if (not app.paused or not app._pause_event.is_set()
                or app.session_card.state.cget("text") != "Paused"
                or app.status_pill.text != "Paused"):
            ok = False
            lines.append("FAIL: pause did not hold the session")
        app.toggle_pause()
        app.update()
        lines.append("resume state: %s  top status: %s"
                     % (app.session_card.state.cget("text"), app.status_pill.text))
        if (app.paused or app._pause_event.is_set()
                or app.session_card.state.cget("text") != "Running"):
            ok = False
            lines.append("FAIL: resume did not restart the session")

        # The canvas must show one bar per enemy whose health is known, each
        # bar on its own enemy, with a track and a gap above the sprite halo.
        pitch = app.pitch
        live = app.view.get("enemies") or []
        want = [m for m in live if m[2] is not None]
        live_bars = pitch.find_withtag("enemy_hp")
        lines.append("live health bars: %d of %d" % (len(live_bars), len(want)))
        if len(live_bars) != len(want):
            ok = False
            lines.append("FAIL: live health bars do not match the enemies")
        else:
            s, ox, oy = pitch._scale()
            for item, (ex, ey, hp) in zip(live_bars, want, strict=True):
                x1, y1, x2, y2 = pitch.coords(item)
                _track, fill = bar_boxes(ox + ex * s, oy + ey * s, s, hp)
                if (abs(x1 - fill[0]) > 0.01 or abs(y1 - fill[1]) > 0.01
                        or abs(x2 - fill[2]) > 0.01 or abs(y2 - fill[3]) > 0.01):
                    ok = False
                    lines.append("FAIL: a live health bar is not on its enemy")
                if y2 > oy + ey * s - HALO_R:
                    ok = False
                    lines.append("FAIL: a live health bar sits inside the halo")

        s, ox, oy = pitch._scale()
        known = [(400.0, 300.0, 1.0), (700.0, 350.0, 0.5)]
        pitch.set_view({"enemies": known + [(900.0, 500.0, None)]}, [], 0.0)
        pitch.update_idletasks()
        bars = pitch.find_withtag("enemy_hp")
        tracks = pitch.find_withtag("enemy_hp_track")
        lines.append("drawn health bars: %d of 2" % len(bars))
        lines.append("health tracks: %d of 2" % len(tracks))
        if len(bars) != 2 or len(tracks) != 2:
            ok = False
            lines.append("FAIL: an unknown health must not draw a bar")
        else:
            for item, (ex, ey, hp) in zip(bars, known, strict=True):
                x1, y1, x2, y2 = pitch.coords(item)  # exact, bbox rounds out
                cx, cy = ox + ex * s, oy + ey * s
                track, fill = bar_boxes(cx, cy, s, hp)
                if (abs(x1 - fill[0]) > 0.01 or abs(x2 - fill[2]) > 0.01
                        or abs(y1 - fill[1]) > 0.01 or abs(y2 - fill[3]) > 0.01):
                    ok = False
                    lines.append("FAIL: a health bar is not on its enemy")
                if abs((x2 - x1) - (track[2] - track[0]) * hp) > 0.01:
                    ok = False
                    lines.append("FAIL: the fill is not the health fraction")
                if (x2 - x1) < 8.0 or (y2 - y1) < 3.0:
                    ok = False
                    lines.append("FAIL: a health bar is too small to read")
                if y2 > cy - HALO_R:
                    ok = False
                    lines.append("FAIL: a health bar sits inside the halo")

        pitch.set_view({"player": (450.0, 400.0), "teammates": [(520.0, 380.0)],
                        "aim": (600.0, 400.0)}, [], 0.0)
        pitch.update_idletasks()
        mates = len(pitch.find_withtag("mate"))
        aims = len(pitch.find_withtag("aim"))
        lines.append("teammate marks: %d  aim marks: %d" % (mates, aims))
        if mates != 2 or aims < 2:
            ok = False
            lines.append("FAIL: the ally or the aim point is not drawn")

        try:
            pitch.set_view({"enemies": [(500.0, 400.0)]}, [], 0.0)
            pitch.update_idletasks()
            two = len(pitch.find_withtag("enemy_hp"))
            lines.append("two-field mark: %d bars" % two)
            if two:
                ok = False
                lines.append("FAIL: a position-only mark drew a bar")
        except Exception as exc:  # noqa: BLE001 - the selftest reports it
            ok = False
            lines.append("FAIL: a position-only mark crashed: %r" % (exc,))

        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(700.0, 350.0, 0.75), (400.0, 300.0, 0.25)]})
        held = [m[2] for m in app.view["enemies"]]
        lines.append("health after reorder: %s" % held)
        if held != [0.25, 0.75]:
            ok = False
            lines.append("FAIL: health followed the index, not the enemy")

        app.view = {}
        app._ease_view({"player": (450.0, 400.0), "hp": 0.5,
                        "stale": ["hp"]})
        lines.append("held reading reaches the view: %s"
                     % (app.view.get("stale"),))
        if app.view.get("stale") != ["hp"]:
            ok = False
            lines.append("FAIL: the view dropped the held readings")
        app._ease_view({"player": (460.0, 400.0), "hp": 0.4, "stale": []})
        if app.view.get("stale") != []:
            ok = False
            lines.append("FAIL: a fresh frame did not clear the held readings")

        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(404.0, 300.0, 0.25)]})
        rest = app.view["enemies"]
        lines.append("one enemy leaves: %d at x=%.1f"
                     % (len(rest), rest[0][0] if rest else -1.0))
        if len(rest) != 1 or rest[0][2] != 0.25 or rest[0][0] > 402.0:
            ok = False
            lines.append("FAIL: a count change teleported the survivors")

        app.stop()
        app.update()
        lines.append("stop state: %s  top status: %s"
                     % (app.session_card.state.cget("text"), app.status_pill.text))
        if app.session_card.state.cget("text") != "Ready" or app.status_pill.text != "Idle":
            ok = False
            lines.append("FAIL: stopping did not return the app to idle")

        # Pages that read the disk must build with the real folders.
        for page in ("playstyles", "history", "profile", "settings", "logs"):
            app.show_page(page)
            app.update()
        lines.append("playstyle rows: %d" % len(app.pages["playstyles"].rows))
        lines.append("history rows: %d" % len(app.pages["history"].rows))
        lines.append("profile sessions: %s"
                     % app.pages["profile"].cards["sessions"].value.cget("text"))
        lines.append("engine: %s" % {k: v[1] for k, v in engine_status().items()})
        if not app.pages["playstyles"].rows:
            ok = False
            lines.append("FAIL: no playstyle was listed")
        if not app.pages["logs"].text.get("1.0", "end").strip():
            ok = False
            lines.append("FAIL: the session wrote nothing to the log page")

        before = app.draws
        end = time.time() + 0.4
        while time.time() < end:
            app.update()
            time.sleep(0.01)
        lines.append("draws idle: %d (before: %d)" % (app.draws, before))
        if app.draws != before:
            ok = False
            lines.append("FAIL: still redrawing with no session")

        app.destroy()
    except Exception as exc:  # noqa: BLE001 - selftest reports everything
        ok = False
        lines.append("EXCEPTION: %r" % (exc,))
    lines.append("OK" if ok else "FAILED")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0 if ok else 1



__all__ = [
    "ARENA",
    "AUTO_NEXT_MS",
    "App",
    "BAR_H",
    "BAR_LIFT",
    "BAR_MIN_H",
    "BAR_MIN_W",
    "BAR_TRACK",
    "BAR_TRACK_EDGE",
    "BAR_W",
    "BODY_HALO",
    "BrawlerCard",
    "BrawlersPage",
    "CORE_R",
    "CoachRow",
    "CommandPalette",
    "CommandPill",
    "DashboardPage",
    "ENEMY_LOW",
    "ENEMY_NUMBER",
    "EmptyState",
    "FIELD_KEYS",
    "FormStrip",
    "GUTTER",
    "GUTTER_X",
    "HALO_R",
    "HOME_GAP",
    "HOME_HERO_W",
    "HOME_PAD",
    "HOME_STAGE_W",
    "HeroStage",
    "HistoryPage",
    "HistoryRow",
    "HomeBackdrop",
    "HomePage",
    "LOG_LINES",
    "LOG_TRIM",
    "Learning",
    "LinkRow",
    "LiveCard",
    "LogsPage",
    "MAX_SESSION_FAILURES",
    "MONO",
    "ModeMini",
    "ModeRow",
    "NAV",
    "NAV_SPLIT",
    "PIP_EMPTY",
    "PLAYER_LOW",
    "PageHeader",
    "Pitch",
    "PlaystyleRow",
    "PlaystylesPage",
    "ProfilePage",
    "QueueCard",
    "QueuePage",
    "REPO_URL",
    "RETRY_NEXT_MS",
    "ROSTER",
    "STAGE_TONE",
    "STALL_SECONDS",
    "SessionCard",
    "SettingRow",
    "SettingsPage",
    "SheenBar",
    "SituationCard",
    "TRAIT_KEYS",
    "TitleRule",
    "UI",
    "WeightsStrip",
    "_ORPHAN_IMAGE_TK",
    "_OrphanImageTk",
    "_clamp01",
    "ammo_pips",
    "bar_boxes",
    "ctypes",
    "dark_title_bar",
    "dpi_aware",
    "ease_enemies",
    "enemy_tone",
    "engine_status",
    "field_view",
    "fit",
    "fmt_ammo",
    "fmt_count",
    "fmt_duration",
    "fmt_pct",
    "fmt_size",
    "fmt_time",
    "held_style",
    "held_tone",
    "hp_tone",
    "list_playstyles",
    "local_reach",
    "local_reasons",
    "local_role",
    "mark",
    "normalise_snap",
    "portraits",
    "run_ui",
    "save_error_text",
    "scan_history",
    "selftest_ui",
    "subprocess",
    "sys",
]
