"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute."""

from __future__ import annotations

import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk

from .. import APP_NAME, __version__
from ..core import mapdata
from ..core.brawlers import BY_ID, ROSTER
from ..core.dpi import aware as dpi_aware
from ..core.format import FIELD_KEYS, ammo_pips
from ..core.history import scan_history
from ..core.learning import Learning
from ..core.modes import DEFAULT_MODE, MODES
from ..core.picker import Picker
from ..core.recommend import playstyle_path_for
from ..core.resources import (
    asset_path,
    engine_status,
    list_playstyles,
    load_settings,
    playstyles_dirs,
    resolve_playstyle,
)
from ..core.runner import Runner
from ..core.update_worker import UpdateController
from . import portraits
from . import theme as T
from .i18n import normalise as normalise_language
from .pages import PAGE_CLASSES, save_error_text
from .ui_app_actions import ActionsMixin
from .ui_app_lifecycle import LifecycleMixin
from .ui_app_navigation import NavigationMixin
from .ui_app_updates import UpdateFlowMixin
from .ui_hero import HeroStage, HomeBackdrop, PageBackdrop
from .ui_selftest import run as run_selftest
from .ui_session import SessionController
from .ui_shell import (
    CommandPalette,
    CommandPill,
    EmptyState,
    LinkRow,
    PageHeader,
    TitleRule,
)
from .ui_tokens import (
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
    HOME_STAGE_H,
    HOME_STAGE_TOP,
    HOME_STAGE_W,
    LOG_LINES,
    LOG_TRIM,
    MAX_SESSION_FAILURES,
    NAV,
    NAV_SPLIT,
    PIP_EMPTY,
    PLAYER_LOW,
    REPO_URL,
    RETRY_NEXT_MS,
    STAGE_TONE,
    STALL_SECONDS,
    TRAIT_KEYS,
    _clamp01,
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
from .ui_widgets import (
    _ORPHAN_IMAGE_TK,
    BrawlerCard,
    CoachRow,
    FormStrip,
    HistoryRow,
    LiveCard,
    ModeMini,
    ModeRow,
    Pitch,
    PlaystyleRow,
    QueueCard,
    SessionCard,
    SettingRow,
    SituationCard,
    WeightsStrip,
    _OrphanImageTk,
)

# The page classes are exported here for the old `vanta.ui` API, but their
# one owner is `pages.PAGE_CLASSES`; this keeps `__all__` and the bindings
# from drifting when a page is added.
for _key, _page in PAGE_CLASSES:
    globals()[_page.__name__] = _page
del _key, _page

# The layout's floor, in px at 100 %, and the desk margin the restore keeps
# around a window. The default size and the saved size use the same pair.
WINDOW_MIN = (1120, 700)
DESK_MARGIN = (80, 120)


def dark_title_bar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.byref(ctypes.c_int(1))
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, on, 4)
    except Exception:
        pass


class App(UpdateFlowMixin, NavigationMixin, ActionsMixin, LifecycleMixin, tk.Tk):
    def __init__(
        self,
        mode_id: str | None = None,
        *,
        persist: bool = True,
        hidden: bool = False,
        language: str | None = None,
        auto_update: bool | None = None,
    ):
        # Before Tk exists: when Windows thinks the process cannot see its
        # real DPI, it draws the window at 96 dpi and stretches the bitmap,
        # and every hairline, card edge and letter comes out soft. Tk reads
        # the display's DPI when its interpreter starts, so the call has to
        # land before the root is made, not after.
        dpi_aware()
        super().__init__()
        # The theme fonts belong to whichever Tk root Tkinter saw first. When
        # a host creates its own root before the app (a test harness, the
        # selftest, an embedder), every Font this window asks for would be
        # built in that other interpreter; Tk then substitutes its default
        # face, and the window loses its typeface and its size ladder. Claim
        # the default root and drop the fonts built for the other one.
        tk._default_root = self
        T.clear_fonts()
        if hidden:
            # Withdraw before the first update: building the shell calls
            # update_idletasks, which would map a visible window for a moment.
            self.withdraw()
        # The window title is the product, not the build: the version and
        # the local state live in the rail and in Settings, where they can
        # say more than a caption can.
        self.title(APP_NAME)
        # The type scales with the display's DPI, so the window has to as
        # well: at 96 dpi this is the 1320x860 it always was, and on a 150%
        # laptop it opens at 1980x1290 (capped to the screen) instead of at
        # two thirds of the size the layout is drawn for.
        scale = self.winfo_fpixels("1i") / 96.0
        width = min(round(1320 * scale), self.winfo_screenwidth() - 80)
        height = min(round(860 * scale), self.winfo_screenheight() - 120)
        self.geometry("%dx%d" % (width, height))
        # The minimum follows too, so a 150% laptop cannot drag the floor
        # down to a size its type no longer fits; it never exceeds the
        # size the window can actually open with.
        self.minsize(
            min(round(WINDOW_MIN[0] * scale), width), min(round(WINDOW_MIN[1] * scale), height)
        )
        self.configure(bg=T.BG)
        dark_title_bar(self)

        self._persist = persist
        # A hidden window is a test, the selftest or a background start. Only
        # the normal app and the explicit background launch ask GitHub; a
        # test that builds the shell never reaches the network.
        self._auto_update = (
            bool(persist and not hidden) if auto_update is None else bool(auto_update)
        )
        # Set once per window: a staged update is applied on launch at most once.
        self._auto_applied = False
        self._last_handoff = None
        self._noted_save_error = None
        # Widgets ask this before starting an animation loop. Hidden windows
        # (tests, the selftest) stay completely still and deterministic.
        self.animations = not hidden
        self._portraits = {}
        self.settings = load_settings()
        # Simple is the default workspace; the header toggle saves the choice.
        self.ui_mode = ("advanced" if str(self.settings.get("ui_mode") or "simple")
                        == "advanced" else "simple")
        # Before the first widget: Tk paints a frame as soon as it is built,
        # so the palette has to be the saved one or the window flashes dark
        # and repaints. A missing or odd value starts dark.
        self.theme = T.use_palette(self.settings.get("theme", "dark"))
        self.dark_mode = self.theme in ("dark", "rgb")
        self.rgb_mode = self.theme == "rgb"
        # The RGB hue walks from this reading; hidden windows never tick it.
        self._rgb_since = time.monotonic()
        # A staged zip is not copied over the running process: it is applied
        # on the way out (or before a restart), so the next process imports
        # the new files from its first line. The page shows it as ready until
        # then, never as already installed.
        self.updates = UpdateController(
            current=__version__,
            repo=str(self.settings.get("update_repo") or ""),
            mode=str(self.settings.get("update_mode") or "notify"),
        )
        self._restore_geometry()
        # A forced language is for tests and the selftest; the app reads the
        # saved one. It is fixed for the life of the window: changing it saves
        # the choice and restarts, instead of rebuilding every label in place.
        self.language = normalise_language(
            language if language is not None else self.settings.get("language")
        )
        override = mode_id is not None
        chosen = mode_id or self.settings.get("mode") or DEFAULT_MODE
        self.mode_id = chosen if chosen in MODES else DEFAULT_MODE
        # The map is a real one from the mode's own pool, so the dashboard
        # shows where this match is played before one even starts.
        found = mapdata.default(self.mode_id)
        self.map_id = found.id if found is not None else ""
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
        self.coach_notice = None
        saved_summary = self.settings.get("last_session_summary")
        self.last_session_summary = (saved_summary
                                     if isinstance(saved_summary, dict) else None)
        mode = self.settings.get("auto_next_mode")
        if mode not in ("off", "next", "rematch"):
            mode = "next" if self.settings.get("auto_next", True) else "off"
        self.auto_next_mode = mode
        self.auto_next = mode != "off"
        self.autopick = bool(self.settings.get("autopick", True))
        self.pinned = str(self.settings.get("pinned") or "") if self.autopick else ""
        if self.pinned not in BY_ID:
            self.pinned = ""
        # Do not keep a pin in the file that the running app is ignoring.
        self.settings["pinned"] = self.pinned
        self.pick = self.picker.choose(
            self.mode_id, pinned=self.pinned, auto=self.autopick, learning=self.learning
        )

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
        self._ui_at = 0.0
        self._pulse_at = 0.0
        self._ticks = 0
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._panic_pending = False
        self.panic_listener = None
        self.paused = False
        self.current_page = None
        self._slide_id = 0
        # The pending step of a live transition, so a window that closes
        # mid-slide cancels it instead of leaving Tk an alarm whose command
        # was already deleted ("invalid command name ...step").
        self._slide_job = None
        self._restart_job = None
        self._mode_restart = False
        self._mode_job = None
        # Bound before the first page is built: the startup slide is a
        # transition too, and a close during it must cancel it as well.
        self.bind("<Destroy>", self._stop_slide, add="+")

        self._build_shell()
        self._build_pages()
        self._apply_ui_mode()
        # Before the first page: a page change closes the palette, so it has
        # to exist by the time `show_page` runs.
        self.palette = CommandPalette(self)
        self.show_page("home")
        self._apply_mode(self.mode_id, restart=False, save=not override)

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
        # A page is one keystroke away, not only one palette search away.
        # The rail's order is the number: Ctrl 1 is Home, Ctrl 9 Settings
        # and Ctrl 0 the tenth page, Debug.
        for _number, (_key, _icon) in enumerate(NAV[:9], start=1):
            self.bind("<Control-Key-%d>" % _number, lambda event, key=_key: self._jump_page(key))
        if len(NAV) > 9:
            self.bind("<Control-Key-0>", lambda event, key=NAV[9][0]: self._jump_page(key))
        self.bind_all("<Control-k>", lambda e: self.toggle_palette())
        self.bind("<Escape>", lambda e: self.palette_open and self.close_palette())
        self.bind("<FocusIn>", self._on_update_focus, add="+")
        self.controller = SessionController(self)
        self._poll_job = self.after(60, self.controller._poll)
        # No session: 20 Hz is plenty for the idle shell. Starting a match
        # accelerates the next tick to the 60 Hz frame loop on its own.
        self._tick_job = self.after(50, self._tick)
        self._paint_update_state()
        if self._auto_update and self.updates.state.phase != "ready":
            self.updates.start_check(background=True)


def run_ui(mode_id: str | None = None, background: bool = False) -> int:
    previous = 0
    if background:
        try:
            previous = ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            previous = 0

    app = App(mode_id, hidden=background)
    # The global panic key is registered only by a real launch: a test or
    # the selftest builds the window directly and must not take a system key.
    starter = getattr(app, "start_panic_key", None)
    if callable(starter):
        starter()
    if background:
        # The window was built withdrawn, so nothing has been on screen yet.
        # Show it minimised without activating, then hand the focus back.
        app.attributes("-alpha", 0.0)
        app.update()
        try:
            hwnd = ctypes.windll.user32.GetParent(app.winfo_id())
            if not hwnd:
                raise OSError("no window frame")
            ctypes.windll.user32.ShowWindow(hwnd, 7)  # SW_SHOWMINNOACTIVE
        except Exception:
            app.deiconify()
            app.iconify()
        app.attributes("-alpha", 1.0)
        if previous:
            try:
                ctypes.windll.user32.SetForegroundWindow(previous)
            except Exception:
                pass
        # A background start is still a real launch, so it asks once. The
        # request stays off Tk's thread and never opens or focuses a window.
        app.start_update_check()
    app.mainloop()
    return 0


def selftest_ui(out_path: str = "ui-selftest.txt") -> int:
    """Build every page headlessly, run a session, write the result."""
    return run_selftest(App, out_path)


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
    "CORE_R",
    "CoachRow",
    "CommandPalette",
    "CommandPill",
    "ENEMY_LOW",
    "ENEMY_NUMBER",
    "EmptyState",
    "FIELD_KEYS",
    "FormStrip",
    "GUTTER",
    "GUTTER_X",
    "HALO_R",
    "HOME_GAP",
    "HOME_STAGE_H",
    "HOME_STAGE_TOP",
    "HOME_STAGE_W",
    "HeroStage",
    "HistoryRow",
    "HomeBackdrop",
    "PageBackdrop",
    "LOG_LINES",
    "LOG_TRIM",
    "Learning",
    "LinkRow",
    "LiveCard",
    "MAX_SESSION_FAILURES",
    "ModeMini",
    "ModeRow",
    "NAV",
    "NAV_SPLIT",
    "PIP_EMPTY",
    "PLAYER_LOW",
    "PageHeader",
    "Pitch",
    "PlaystyleRow",
    "QueueCard",
    "REPO_URL",
    "RETRY_NEXT_MS",
    "ROSTER",
    "STAGE_TONE",
    "STALL_SECONDS",
    "SessionCard",
    "SettingRow",
    "SituationCard",
    "TRAIT_KEYS",
    "TitleRule",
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
] + [page.__name__ for _key, page in PAGE_CLASSES]
