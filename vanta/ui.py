"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute."""
from __future__ import annotations

import ctypes
import gc
import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser

from . import mapdata, portraits
from . import theme as T
from .brawlers import BY_ID, ROSTER
from .dpi import aware as dpi_aware
from .format import FIELD_KEYS, ammo_pips, banner
from .history import scan_history
from .i18n import LANGUAGES, tr
from .i18n import normalise as normalise_language
from .learning import Learning
from .modes import DEFAULT_MODE, MODES, get
from .pages import PAGE_CLASSES, save_error_text
from .picker import Picker
from .recommend import playstyle_path_for
from .resources import (
    asset_path,
    engine_status,
    list_playstyles,
    load_settings,
    logs_dir,
    playstyles_dirs,
    resolve_playstyle,
    save_settings,
    settings_path,
    window_geometry,
)
from .runner import Runner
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
    build_shell,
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
    HOME_HERO_W,
    HOME_PAD,
    HOME_STAGE_H,
    HOME_STAGE_TOP,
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



class App(tk.Tk):
    def __init__(self, mode_id: str | None = None, *, persist: bool = True,
                 hidden: bool = False, language: str | None = None):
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
        self.title(banner())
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
        self.minsize(min(round(WINDOW_MIN[0] * scale), width),
                     min(round(WINDOW_MIN[1] * scale), height))
        self.configure(bg=T.BG)
        dark_title_bar(self)

        self._persist = persist
        self._noted_save_error = None
        # Widgets ask this before starting an animation loop. Hidden windows
        # (tests, the selftest) stay completely still and deterministic.
        self.animations = not hidden
        self._portraits = {}
        self.settings = load_settings()
        self._restore_geometry()
        # A forced language is for tests and the selftest; the app reads the
        # saved one. It is fixed for the life of the window: changing it saves
        # the choice and restarts, instead of rebuilding every label in place.
        self.language = normalise_language(
            language if language is not None else self.settings.get("language"))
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
        self.auto_next = bool(self.settings.get("auto_next", True))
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
        self._ui_at = 0.0
        self._pulse_at = 0.0
        self._ticks = 0
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self.paused = False
        self.current_page = None
        self._slide_id = 0
        # The pending step of a live transition, so a window that closes
        # mid-slide cancels it instead of leaving Tk an alarm whose command
        # was already deleted ("invalid command name ...step").
        self._slide_job = None
        # Bound before the first page is built: the startup slide is a
        # transition too, and a close during it must cancel it as well.
        self.bind("<Destroy>", self._stop_slide, add="+")

        self._build_shell()
        self._build_pages()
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
        self.bind_all("<Control-k>", lambda e: self.toggle_palette())
        self.bind("<Escape>", lambda e: self.palette_open and self.close_palette())
        self.controller = SessionController(self)
        self._poll_job = self.after(60, self.controller._poll)
        # No session: 20 Hz is plenty for the idle shell. Starting a match
        # accelerates the next tick to the 60 Hz frame loop on its own.
        self._tick_job = self.after(50, self._tick)
        # The first click on Settings pays for the MuMu manager query. It
        # runs here, in a worker, while the window is still drawing its
        # first frame. History's scan has one owner, its page worker, so
        # the warm-up does not read the same logs before it.
        # A hidden window (tests, the selftest) never gets a first click, and
        # its background reads would race the next test's mocks; leave it
        # completely still, like its animations.
        self._warm = None
        if not hidden:
            self._warm = threading.Thread(target=self._warm_caches,
                                          name="vanta-warm", daemon=True)
            self._warm.start()

    def _warm_caches(self):
        """Read what the first Settings click would read, off the paint path."""
        try:
            from .live import find_tools
            find_tools(fresh=True)
        except Exception:
            pass

    # ---------- shell ----------
    def _build_shell(self):
        """Take the handles: the widgets build, the app owns them."""
        shell = build_shell(self)
        self.nav = shell.nav
        self._page_icons = shell.page_icons
        self.rail_state = shell.rail_state
        self.rail_dot = shell.rail_dot
        self.title_lbl = shell.title_lbl
        self.title_rule = shell.title_rule
        self.page_icon = shell.page_icon
        self.status_pill = shell.status_pill
        self.content = shell.content

    def _build_pages(self):
        self.pages = {key: page_class(self.content, self)
                      for key, page_class in PAGE_CLASSES}
        for key, page in self.pages.items():
            # Placed, not gridded: `place` moves a page without laying it
            # out again, so the glide is a position change and not six
            # full reflows of every widget on the page.
            page.place(x=0, y=0, relwidth=1, relheight=1)
            if key != "home":
                # The Home has its own stage; every other page gets the
                # same room in a quieter mix, so a data page sits on the
                # same floor instead of a flat sheet.
                backdrop = PageBackdrop(page)
                backdrop.place(x=0, y=0, relwidth=1, relheight=1)
                # Canvas.lower() lowers an item, not the widget: the page
                # stack is put right with the Tcl call the widget means.
                backdrop.tk.call("lower", backdrop._w)

    def portrait(self, brawler_id: str, size: int):
        """Cached face for a brawler at one of the shipped sizes."""
        key = (brawler_id, int(size))
        if key not in self._portraits:
            self._portraits[key] = portraits.load(self, brawler_id, int(size))
        return self._portraits[key]

    def cached_portrait(self, brawler_id: str, size: int):
        """A face already decoded, or None: never blocks a click on art."""
        return self._portraits.get((brawler_id, int(size)))

    def map_portrait(self, map_id: str, height: int = 40):
        """Cached render for a real map, at one of the shipped heights."""
        key = ("map", map_id, int(height))
        if key not in self._portraits:
            self._portraits[key] = portraits.load_map(self, map_id, int(height))
        return self._portraits[key]

    def next_map(self):
        """Cycle the mode's own pool: every real map is one click away."""
        if self.runner is not None:
            # A running sandbox already loaded its map: changing the card
            # would show a map the match below is not playing. The next
            # session takes it instead.
            self._log(self.t("log.map_after"), "dim")
            return
        pool = mapdata.for_mode(self.mode_id)
        if not pool:
            return
        ids = [item.id for item in pool]
        try:
            at = ids.index(self.map_id)
        except ValueError:
            at = -1
        self.map_id = ids[(at + 1) % len(ids)]
        self.session_card.set_map(self.map_id)
        found = mapdata.by_id(self.map_id)
        self._log(self.t("log.map", map=found.name if found else self.map_id),
                  "dim")

    def t(self, key: str, **fmt):
        """The shell's words in the language this window was opened with."""
        return tr(self.language, key, **fmt)

    def show_page(self, key: str):
        if key not in self.pages:
            return
        page = self.pages[key]
        if key == self.current_page:
            # Re-clicking the tab you are on refreshes the page; it must not
            # slide the page you are already looking at.
            if hasattr(page, "on_show"):
                page.on_show()
            return
        previous = self.pages.get(self.current_page) if self.current_page else None
        if previous is not None and previous is not page:
            # A transition can be interrupted by another tab press. The old
            # page must go back to its place before it is hidden.
            previous.place_configure(x=0)
            if hasattr(previous, "on_hide"):
                previous.on_hide()
        direction = 1
        if self.current_page is not None:
            order = [name for name, _ in NAV]
            try:
                direction = (1 if order.index(key) > order.index(self.current_page)
                             else -1)
            except ValueError:
                direction = 1
        if self.palette_open:
            # A page change leaves the palette where it landed: closed, so
            # the next Ctrl K opens it with the new page's commands.
            self.close_palette()
        page.tkraise()
        self.current_page = key
        title = self.t("page.%s.title" % key)
        self.title_lbl.configure(text=title)
        self.page_icon.delete("glyph")
        before = set(self.page_icon.find_all())
        T.icon(self.page_icon, self._page_icons.get(key, "play"), 12, 12,
               size=14, color=T.ACCENT, width=1.5)
        for item in self.page_icon.find_all():
            if item not in before:
                self.page_icon.addtag_withtag("glyph", item)
        self.title_rule.set_target(T.measure(title, T.DISPLAY, "bold"))
        for name, item in self.nav.items():
            item.set_active(name == key)
        if self.animations:
            self._slide_page(page, direction)
        if hasattr(page, "on_show"):
            page.on_show()

    def _slide_page(self, page, direction=1):
        """The new page settles from the side the tab came from.

        A 14 px glide from the side the tab moved towards reads as the tab
        itself moving, and it matches the rail's order instead of ignoring
        it. Ten 14 ms frames, not six 16 ms ones: the settle lands on 1-3
        px steps instead of 4-6 px jumps, and 140 ms is still a flick.
        """
        # Each transition takes a token; a step from an older one sees the
        # token move and stops. The window also keeps the id of its one
        # pending step (`_stop_slide`): a new transition cancels the old
        # alarm, and so does a close, instead of leaving Tk a command that
        # `destroy` already deleted ("invalid command name ...step").
        self._slide_id += 1
        token = self._slide_id
        total = 10
        span = 14 * (1 if direction >= 0 else -1)
        self._stop_slide()
        page.place_configure(x=span)
        self._slide_job = self.after(14, self._slide_step, page, token,
                                     total, span, total)

    def _slide_step(self, page, token, total, span, index):
        """One 14 ms frame of the tab transition."""
        if token != self._slide_id:
            return
        if not page.winfo_exists() or self.pages.get(self.current_page) is not page:
            self._slide_job = None
            return
        # A quadratic settle, not a linear one: the page covers most of
        # the 14 px in the first frames and eases the last few, which
        # reads as the page coming to rest instead of being parked.
        progress = index / float(total)
        shift = int(round(span * (progress ** 2)))
        # `place` moves the settled window: the page's own widgets keep
        # their geometry, so each frame costs a move and not a relayout.
        page.place_configure(x=shift)
        if index > 1:
            self._slide_job = self.after(14, self._slide_step, page, token,
                                         total, span, index - 1)
        else:
            self._slide_job = None

    def _stop_slide(self, event=None):
        """Drop the pending step: the window, or the page, is going."""
        if event is not None and event.widget is not self:
            return
        job, self._slide_job = self._slide_job, None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass

    # ---------- actions ----------
    def _space(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle()

    def _pause_key(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle_pause()

    def start(self, *, _auto: bool = False):
        """Start a session; the controller owns the loop."""
        self.controller.start(_auto=_auto)

    def stop(self):
        """Stop the session and wait for its thread."""
        self.controller.stop()

    def toggle_pause(self):
        """Pause the world, not the app: the clock and the taps stop."""
        self.controller.toggle_pause()

    def toggle(self):
        if self.runner:
            self.stop()
        else:
            self.start()





    def _status(self, text, tone, fill=None, border=None, rail=None):
        """One owner for the top status: pill, rail label and rail dot.

        Painting the three from one call means a state cannot show one colour
        in the pill and another in the rail, which is the drift that once left
        a failed session looking retried in one place and failed in the other.
        """
        self.status_pill.set(text, tone=tone,
                             fill=T.SURFACE2 if fill is None else fill,
                             border=T.LINE if border is None else border)
        self._sync_home()
        self.rail_state.configure(text=text, fg=tone if rail is None else rail)
        self.rail_dot.itemconfigure("dot", fill=tone)

    def _live_ui(self, live: bool):
        if not live:
            self.paused = False
            self._pause_event.clear()
        self.session_card.set_live(live)
        if live:
            self._status(self.t("home.running"), T.OK,
                         fill=T.mix(T.SURFACE, T.OK, 0.10),
                         border=T.mix(T.LINE, T.OK, 0.35), rail=T.TEXT)
        else:
            self._status(self.t("stage.idle"), T.MUTED)
        self.live_card.set_live(live)
        if not live:
            self.session_card.set_state("home.ready")
            # A stopped clock is 0:00, so its note cannot keep «de 02:30».
            self.session_card.clock_note.configure(text=self.t("session.open"))
        self._sync_home()

    def _sync_home(self):
        """The start page mirrors the app; it never decides anything itself."""
        page = getattr(self, "pages", {}).get("home")
        if page is not None:
            page.sync()

    def _apply_mode(self, mode_id, restart=True, save=True):
        self.mode_id = mode_id
        mode = get(mode_id)
        found = mapdata.default(mode_id)
        self.map_id = found.id if found is not None else ""
        self.session_card.set_mode(mode)
        self.session_card.set_map(self.map_id)
        self._refresh_pick()
        self.session_card.set_playstyle(os.path.basename(self.playstyle_file))
        self.queue_card.refresh()
        if hasattr(self, "pages"):
            queue = self.pages["queue"]
            if self.current_page == "queue":
                queue.refresh()
            else:
                queue.invalidate()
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
            self._log(self.t("log.pin_clear"), "dim")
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
            self._log(self.t("log.mode", mode=get(mode_id).name,
                             brawler=self.pick.name,
                             file=os.path.basename(self.playstyle_file)), "ok")
        if self.current_page == "settings":
            self.pages["settings"].refresh_mode()

    def set_playstyle(self, path):
        if not os.path.isfile(path):
            return
        self.playstyle_file = path
        bundled = os.path.dirname(os.path.abspath(path)) == os.path.abspath(
            playstyles_dirs()[0])
        self.settings["playstyle"] = os.path.basename(path) if bundled else path
        self.session_card.set_playstyle(os.path.basename(path))
        self._save()
        self._log(self.t("log.playstyle", file=os.path.basename(path)), "ok")
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload_async()
        if self.current_page == "settings":
            self.pages["settings"].refresh_mode()
        if self.runner:
            self.stop()
            self.start()

    def reload_playstyles(self):
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload_async()
        self._log(self.t("log.playstyles"), "dim")

    def set_recording(self, value):
        self.recording = bool(value)
        self.settings["record"] = self.recording
        self._save()
        self._log(self.t("log.recording_on" if value else "log.recording_off"),
                  "dim")

    def set_auto_next(self, value):
        """Run the next sandbox match after a result, until the user stops it."""
        self.auto_next = bool(value)
        self.settings["auto_next"] = self.auto_next
        self._save()
        if not self.auto_next and self.controller._auto_job:
            self.controller._cancel_next()
        self._log(self.t("log.next_on" if value else "log.next_off"), "dim")



    # ---------- auto pick ----------
    def _refresh_pick(self, pick_only=False):
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick,
                                       learning=self.learning)
        if hasattr(self, "session_card"):
            self.session_card.set_brawler(self.pick)
        page = getattr(self, "pages", {}).get("brawlers")
        if page is not None and self.current_page == "brawlers":
            if pick_only:
                page.refresh_pick()
            else:
                page.refresh()
        elif page is not None:
            page.refresh_hero()
            page.dirty = True
        self._sync_home()

    def _pick_changed(self, pick_only=False):
        """One owner for the side effects of changing the pin or the mode."""
        self.settings["autopick"] = self.autopick
        self.settings["pinned"] = self.pinned
        self._save()
        self._refresh_pick(pick_only=pick_only)
        if self.current_page == "settings":
            self.pages["settings"].refresh_brawler()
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
        self._pick_changed(pick_only=True)
        self._log(self.t("log.pin_clear") if not self.pinned
                  else self.t("log.pinned_match", match=self.pick.match), "dim")

    def set_autopick(self, value):
        self.autopick = bool(value)
        if not self.autopick:
            self.pinned = ""
        self._log(self.t("log.autopick_on" if value else "log.autopick_off"),
                  "dim")
        self._pick_changed(pick_only=True)

    def set_language(self, code):
        """Save the next language; the window keeps its current words."""
        code = normalise_language(code)
        self.settings["language"] = code
        self._save()
        self._log(self.t("log.language", code=LANGUAGES[code]), "dim")
        page = getattr(self, "pages", {}).get("settings")
        if page is not None and hasattr(page, "refresh_language"):
            page.refresh_language()

    def restart_app(self):
        """Relaunch the frozen app so the saved language is read again."""
        if self.runner:
            self.stop()
        self._remember_geometry()
        self._save()
        if not getattr(sys, "frozen", False):
            self._log(self.t("settings.restart_dev"), "dim")
            return
        try:
            subprocess.Popen([sys.executable])
        except OSError as exc:
            self._log(self.t("log.restart_failed", error=exc), "err")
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
            self._log(self.t("log.save_failed", error=message), "err")

    # ---------- data ----------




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
                self.controller._watchdog()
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
        if not runner or self.controller._watchdogged or self.paused:
            return False
        gap = time.monotonic() - getattr(runner, "last_progress", 0.0)
        if gap < STALL_SECONDS:
            return False
        return bool(getattr(runner, "is_alive", lambda: True)())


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
    def _log(self, key, level="txt", **fmt):
        """A `log.*` key translates here: no caller writes a sentence."""
        self._log_text(self.t(key, **fmt) if key.startswith("log.") else key,
                       level)

    def _log_text(self, text, level="txt"):
        """The engine's own line, relayed as written."""
        stamp = time.strftime("%H:%M:%S")
        page = self.pages["logs"]
        widget = page.text
        # The empty block goes away with the first real line: it is not a
        # record and it must not stay over the session.
        page.hide_empty()
        widget.configure(state="normal")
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
            self._log(self.t("log.session_gone"), "err")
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

    def _release_pages(self):
        """Drop the pages and the faces they keep, while Tk is alive."""
        for page in list(getattr(self, "pages", {}).values()):
            try:
                T.drop_images(page)
                page.destroy()
            except tk.TclError:
                pass
        self.pages = {}
        self._portraits = {}
        gc.collect()

    def destroy(self):
        self._slide_id += 1
        for job in (getattr(self, "_poll_job", None),
                    getattr(self, "_tick_job", None)):
            if job:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        controller = getattr(self, "controller", None)
        if controller is not None:
            controller.cancel_timer()
        # The pages and the portrait cache hold the PhotoImages; drop both
        # while the interpreter still runs so each image deletes its Tk
        # image here and not from the GC after the root is gone.
        self._release_pages()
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

    def _restore_geometry(self):
        """Open where the last close left the window, if that place still fits.

        The default above is the layout's size; this only applies after the
        user has closed the window once and the saved place still fits the
        desktop. The floor is the same one the default minimum uses, so a
        saved size below it opens at the floor instead of lying about it.
        """
        saved = window_geometry(self.settings.get("window"))
        if not self._persist or saved is None:
            return
        saved_w, saved_h, saved_x, saved_y = saved
        vx = self.winfo_vrootx()
        vy = self.winfo_vrooty()
        vw = self.winfo_vrootwidth() or self.winfo_screenwidth()
        vh = self.winfo_vrootheight() or self.winfo_screenheight()
        saved_w = min(max(saved_w, min(WINDOW_MIN[0], vw - DESK_MARGIN[0])),
                      vw - DESK_MARGIN[0])
        saved_h = min(max(saved_h, min(WINDOW_MIN[1], vh - DESK_MARGIN[1])),
                      vh - DESK_MARGIN[1])
        saved_x = min(max(saved_x, vx - saved_w + DESK_MARGIN[0]),
                      vx + vw - DESK_MARGIN[0])
        # A monitor above the primary has a negative y; `vy` is the top of the
        # virtual desktop, not the primary's 0, so a window there stays there.
        saved_y = min(max(saved_y, vy - saved_h + DESK_MARGIN[1]),
                      vy + vh - DESK_MARGIN[1])
        # `%+d` writes -1050, not +-1050: a window on a left or top monitor
        # has a negative position, and the saved string has to parse next run.
        self.geometry("%dx%d%+d%+d" % (saved_w, saved_h, saved_x, saved_y))

    def _remember_geometry(self):
        """Save the size and the place; a minimised window has neither."""
        if not self._persist or self.state() != "normal":
            return
        try:
            width, height = self.winfo_width(), self.winfo_height()
            x, y = self.winfo_x(), self.winfo_y()
        except tk.TclError:
            return
        if width < 640 or height < 480:
            return
        self.settings["window"] = "%dx%d%+d%+d" % (width, height, x, y)

    def _close(self):
        self._remember_geometry()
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
    "HOME_HERO_W",
    "HOME_PAD",
    "HOME_STAGE_H",
    "HOME_STAGE_TOP",
    "HOME_STAGE_W",
    "HeroStage",
    "HistoryRow",
    "HomeBackdrop",
    "LOG_LINES",
    "LOG_TRIM",
    "Learning",
    "LinkRow",
    "LiveCard",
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
] + [page.__name__ for _key, page in PAGE_CLASSES]
