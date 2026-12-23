"""The session loop: start, stop, retries and the watchdog.

The window owns the state and the page tick; this owns the loop. A
session's number, its runner and its frames stay on the app, so a page
keeps reading `app.runner` and nothing has to know this class exists.
"""
from __future__ import annotations

import os
import queue
import threading
import time

from ..core import brawler_styles
from ..core.breaks import BREAK_MINUTES, normalise_every
from ..core.goal import brief_today_matches, goal_stop_reached, normalise_goal
from ..core.history import week_brief
from ..core.limit import normalise_limit
from ..core.modes import get
from ..core.polling import poll_delay
from ..core.recovery import retry_delay
from ..core.runner import Runner
from . import theme as T
from .ui_live import LiveRoute, LiveStartError, live_command, live_log_path, simulation_only
from .ui_session_history import LiveSessionHistory
from .ui_tokens import (
    AUTO_NEXT_MS,
    MAX_SESSION_FAILURES,
    RETRY_NEXT_MS,
    STALL_SECONDS,
    fmt_count,
    fmt_time,
)

# How long Stop waits for a runner to notice the event before it calls the
# source stalled. The UI never blocks for it: `_poll_stop` checks a clock.
STOP_GRACE_SECONDS = 2.0
# A thread that has ended can still have its terminal summary in the queue.
# Give that message a moment to land before releasing the transition.
STOP_DEAD_SECONDS = 0.5
# The live child writes its first frame only after the lobby. Poll twice as
# often until that frame, so the match appears without the old 200 ms lag.
LIVE_POLL_MS = 200
LOBBY_POLL_MS = 100


def telemetry_has_frame(data) -> bool:
    """True once the child reports a real match frame or clock."""
    data = data or {}
    try:
        return float(data.get("fps") or 0.0) > 0 or float(data.get("match_s") or 0.0) > 0
    except (TypeError, ValueError):
        return False


def live_poll_delay(data) -> int:
    """The next drain delay: fast in the lobby, normal in a match."""
    return LIVE_POLL_MS if telemetry_has_frame(data) else LOBBY_POLL_MS


def lobby_wait_seconds(started_at, now=None) -> int:
    """Whole seconds spent waiting for the first frame, never negative."""
    if not started_at:
        return 0
    end = time.monotonic() if now is None else now
    return max(0, int(end - started_at))


class SessionController:
    """Run one sandbox session at a time and retry a failing engine.

    Built once by the app, right after its widgets exist. The retry
    timer, the failure count and the watchdog flag live here: the
    window must not be able to hold two different ideas of a session.
    """

    def __init__(self, app):
        self.app = app
        self._live = None
        self._live_job = None
        self._auto_job = None
        self._failures = 0
        self._watchdogged = False
        self._stop_requested = False
        self._retry_pending = False
        self._live_failures = 0
        self._summarized = False
        # Matches recorded during this run, for the closing summary.
        self.run_rows: list = []
        # One visible lifecycle: a session that is leaving is neither
        # running nor paused. Home and the cards read this instead of
        # guessing from `runner` while the thread is still alive.
        self._stopping = False
        self._stop_job = None
        self._stopped_at = 0.0
        self._dead_at = None
        # The session time limit's deadline for the current sitting, or None.
        self._limit_at = None
        # Session breaks: when the next break is due and when the current
        # one ends. Both are None when breaks are off or none is running.
        self._break_at = None
        self._break_until = None
        self.history = LiveSessionHistory()
        self.app.live_history = self.history

    def start(self, *, _auto: bool = False):
        if not _auto:
            self._failures = 0
            self._live_failures = 0
        if self.app.runner:
            return
        # The limit and the break belong to the sitting, not to one match:
        # an auto-next start keeps the deadlines the first start set.
        settings = getattr(self.app, "settings", None) or {}
        if not _auto or self._limit_at is None:
            limit = normalise_limit(settings.get("session_limit", 0))
            self._limit_at = (time.monotonic() + limit * 60.0) if limit else None
        if not _auto:
            self._break_until = None
        if not _auto or self._break_at is None:
            every = normalise_every(settings.get("break_every", 0))
            self._break_at = (time.monotonic() + every * 60.0) if every else None
        # The sandbox engine is for tests and for a launch that must not touch
        # a device. The normal window starts the real route instead.
        if not simulation_only(self.app):
            return self._start_live()
        self._cancel_stop_poll()
        if self._auto_job:
            try:
                self.app.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        self.app.session_card.set_pending_next(False)
        mode = get(self.app.mode_id)
        self.app.session += 1
        self._summarized = False
        self._watchdogged = False
        self._stop_requested = False
        self._retry_pending = False
        self._stopping = False
        self._stopped_at = 0.0
        self._dead_at = None
        self.app.paused = False
        self.app._pause_event = threading.Event()
        self.app.goals = 0
        self.app.trail = []
        self.app.snaps = []
        self.app.view = {}
        self.app.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.app.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.app.stat_cards[0].set("0")
        self.app.stat_cards[0].set_label(self.app.t("stat.fps"))
        self.app.stat_cards[1].set("0")
        self.app.stat_cards[2].set("0")
        self.app.stat_cards[3].set("0", tone=T.TEXT)
        T.fit_stat_row(self.app.stat_cards)
        self.app.stat_cards[0].spark.clear()
        self.app._sync_home()
        self.app.session_card.set_goals(0)
        self.app.session_card.set_clock("0:00", 0.0)
        self.app.situation_card.set_idle()
        self.app._refresh_pick()
        self.app._log(self.app.t("log.sandbox"), "dim")
        self.app._log(self.app.t("log.starting", mode=mode.name), "dim")
        self.app._log(self.app.t(
            "log.pick",
            kind=self.app.t("log.pinned" if self.app.pick.pinned
                            else ("log.manual" if self.app.pick.manual
                                  else "log.auto")),
            brawler=self.app.pick.name, match=self.app.pick.match), "ok")
        stop = threading.Event()
        self.app._stop_event = stop
        risk = self.app.learning.aggression(self.app.mode_id, self.app.pick.id)
        volley = self.app.learning.cadence_prior(self.app.mode_id)
        styles = (getattr(self.app, "settings", {}) or {}).get(
            "brawler_playstyles")
        style_path = brawler_styles.effective_playstyle(
            styles, self.app.pick.id, self.app.playstyle_file)
        self._run_style = os.path.basename(style_path)
        if os.path.abspath(style_path) != os.path.abspath(
                self.app.playstyle_file):
            self.app.session_card.set_playstyle(self._run_style)
            self.app._log(self.app.t("log.style_override",
                                     brawler=self.app.pick.name,
                                     file=self._run_style), "dim")
        # A playstyle that cannot load, a missing capture backend or a
        # thread that will not spawn used to raise straight into Tk's
        # callback: the window stayed green and said Running with no runner
        # behind it. The failure is a state now, named where it happened.
        try:
            self.app.runner = Runner(self.app.mode_id, style_path,
                                     self.app.events, stop,
                                     record=self.app.recording,
                                     session=self.app.session,
                                     brawler=self.app.pick.id,
                                     pause=self.app._pause_event,
                                     map_id=self.app.map_id or None,
                                     aggression=risk, volley=volley)
            if abs(risk - 1.0) > 1e-6:
                self.app._log(self.app.t("log.coach_risk",
                                      risk="%d%%" % round(risk * 100),
                                      brawler=self.app.pick.name), "dim")
            if volley:
                self.app._log(self.app.t("log.tempo",
                                      seconds="%d" % round(volley)), "dim")
            self.app.runner.start()
        except Exception as exc:
            self.app.runner = None
            self.app._log(self.app.t("log.start_failed", error=repr(exc)), "err")
            self.app._live_ui(False)
            self.app._status(self.app.t("state.failed"), T.BAD,
                             fill=T.mix(T.SURFACE, T.BAD, 0.10),
                             border=T.mix(T.LINE, T.BAD, 0.35))
            self.app.session_card.set_state("state.failed", T.BAD)
            self.app.session_card.set_badge("badge.fail", T.BAD,
                                            fill=T.mix(T.SURFACE, T.BAD, 0.10),
                                            border=T.mix(T.LINE, T.BAD, 0.35))
            self.app._sync_home()
            return
        self.app._live_ui(True)

    # ------------------------------------------------------------ real route
    def _start_live(self):
        """Start MuMu's live engine as one hidden child; Tk keeps painting."""
        if getattr(self, "_live", None) is not None:
            return
        self._cancel_stop_poll()
        self._cancel_next()
        mode = get(self.app.mode_id)
        self.app.session += 1
        self._summarized = False
        self._watchdogged = False
        self._stop_requested = False
        self._retry_pending = False
        self._stopping = False
        self._failures = 0
        self.app.paused = False
        self.app._pause_event = threading.Event()
        self.app._stop_event = threading.Event()
        self.app.goals = 0
        self.app.trail = []
        self.app.snaps = []
        self.app.view = {}
        self.app.session_card.set_goals(0)
        self.app.session_card.set_clock("0:00", 0.0)
        self.app.situation_card.set_idle()
        styles = (getattr(self.app, "settings", {}) or {}).get(
            "brawler_playstyles")
        style_path = brawler_styles.effective_playstyle(
            styles, self.app.pick.id, self.app.playstyle_file)
        self._run_style = os.path.basename(style_path)
        if os.path.abspath(style_path) != os.path.abspath(
                self.app.playstyle_file):
            self.app.session_card.set_playstyle(self._run_style)
            self.app._log(self.app.t("log.style_override",
                                     brawler=self.app.pick.name,
                                     file=self._run_style), "dim")
        self.app._log(self.app.t("log.starting", mode=mode.name), "dim")
        stats_card = getattr(self.app, "live_stats", None)
        if stats_card is not None:
            stats_card.set_idle(getattr(mode, "objective", "") or "")
        try:
            from ..core.updates import install_root
            route = LiveRoute(live_command(self.app), log_path=live_log_path(),
                              cwd=install_root())
            route.start()
        except LiveStartError as exc:
            self.app._log_text(str(exc), "err")
            self.app._status(self.app.t("state.failed"), T.BAD,
                             fill=T.mix(T.SURFACE, T.BAD, 0.10),
                             border=T.mix(T.LINE, T.BAD, 0.35))
            self.app.session_card.set_state("state.failed", T.BAD)
            self.app._sync_home()
            return
        self._live = route
        self._live_started_at = time.monotonic()
        self.history.start(self._live_started_at)
        self.app.runner = route
        page = getattr(self.app, "pages", {}).get("dashboard")
        if page is not None and hasattr(page, "set_live_strip"):
            page.set_live_strip(True)
        self.app._live_ui(True)
        self._live_job = self.app.after(LOBBY_POLL_MS, self._poll_live)

    def _poll_live(self):
        """Drain the child's log on Tk's thread and notice its exit."""
        self._live_job = None
        route = getattr(self, "_live", None)
        if route is None:
            return
        # A child that is alive is not a stalled source: this route has no
        # frame contract in the window, and its own guards watch the match.
        now = time.monotonic()
        route.last_progress = now
        for line in route.drain():
            self.app._log_text(line[:300], "txt")
        stats_card = getattr(self.app, "live_stats", None)
        snapshot = route.telemetry()
        first_frame = telemetry_has_frame(snapshot)
        if first_frame:
            self.history.first_frame(now)
        if stats_card is not None:
            if first_frame:
                stats_card.set_telemetry(snapshot)
            else:
                stats_card.set_waiting(self.history.clock(now))
        code = route.exit_code()
        if code is None:
            self._live_job = self.app.after(live_poll_delay(snapshot), self._poll_live)
            return
        route.wait_done(0.2)
        self._finish_live(code)

    def _finish_live(self, code: int):
        """One terminal state for the real route; never a fake result."""
        route, self._live = getattr(self, "_live", None), None
        if self._live_job:
            try:
                self.app.after_cancel(self._live_job)
            except Exception:
                pass
            self._live_job = None
        snapshot = {}
        if route is not None:
            for line in route.drain():
                self.app._log_text(line[:300], "txt")
            snapshot = route.telemetry()
        outcome = str((snapshot or {}).get("outcome") or "").lower()
        if code != 0:
            result = "failed"
        elif outcome in ("victory", "win"):
            result = "win"
        elif outcome in ("defeat", "loss"):
            result = "loss"
        elif self._stop_requested:
            result = "stopped"
        else:
            result = "ended"
        self.history.finish(
            time.monotonic(), result=result,
            fps=(snapshot or {}).get("fps") or 0.0,
            match_seconds=(snapshot or {}).get("match_s") or 0.0)
        self.app.runner = None
        stats_card = getattr(self.app, "live_stats", None)
        if stats_card is not None:
            stats_card.set_finished(snapshot,
                                    stopped=bool(self._stop_requested))
        self._stopping = False
        self._retry_pending = False
        self.app._live_ui(False)
        if self._break_until is not None:
            self._paint_break()
        if self._stop_requested or code == 0:
            self._live_failures = 0
            if self._break_until is None:
                self._limit_at = None
                self.app._log(self.app.t("log.ended"), "dim")
            return
        self.app._log_text(
            "live route stopped with code %d: check MuMu, Brawl Stars and "
            "the preflight lines above" % code, "err")
        # A non-zero exit is a recoverable failure, not the end of the run.
        # The window retries with the shared backoff (2, 5, 15 s, then every
        # 15 s) until the operator presses Stop or a session runs again.
        delay = retry_delay(self._live_failures)
        self._live_failures += 1
        if self.app._persist and self.app.auto_next:
            self.app._status(self.app.t("state.retry"), T.ACCENT,
                             fill=T.ACCENT_TINT,
                             border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.app.session_card.set_state("state.retry", T.ACCENT)
            self._retry_pending = True
            self._schedule_next(
                int(delay * 1000),
                self.app.t("log.live_retry", code=code,
                           seconds="%.0f" % delay,
                           attempt=self._live_failures))
        else:
            self.app._status(self.app.t("state.failed"), T.BAD,
                             fill=T.mix(T.SURFACE, T.BAD, 0.10),
                             border=T.mix(T.LINE, T.BAD, 0.35))
            self.app.session_card.set_state("state.failed", T.BAD)
            self.app.session_card.set_badge("badge.fail", T.BAD,
                                            fill=T.mix(T.SURFACE, T.BAD, 0.10),
                                            border=T.mix(T.LINE, T.BAD, 0.35))
        self.app._sync_home()

    def _cancel_next(self, message: str | None = None):
        """Cancel the pending timer and leave no stale Retrying state behind."""
        if self._auto_job:
            try:
                self.app.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        self.app.session_card.set_pending_next(False)
        if self._retry_pending:
            self._retry_pending = False
            self.app._status(self.app.t("stage.idle"), T.MUTED)
            self.app.session_card.set_state("home.ready", T.TEXT)
            self.app.session_card.set_badge("badge.idle", T.MUTED,
                                        fill=T.SURFACE2, border=T.LINE)
        self._failures = 0
        if message:
            self.app._log(message, "dim")

    def _cancel_stop_poll(self):
        job, self._stop_job = self._stop_job, None
        if job is not None:
            try:
                self.app.after_cancel(job)
            except Exception:
                pass

    def _poll_stop(self):
        """Check a leaving runner without holding Tk for its join."""
        self._stop_job = None
        runner = self.app.runner
        if not runner or not self._stopping:
            return
        now = time.monotonic()
        if runner.is_alive():
            self._dead_at = None
            if now - self._stopped_at >= STOP_GRACE_SECONDS:
                # A blocked capture cannot be killed safely from Python. Do
                # not let a second session compete with it for the source.
                self._set_stalled(self.app.t("log.stop_stuck"))
                return
        else:
            if self._dead_at is None:
                self._dead_at = now
            if now - self._dead_at >= STOP_DEAD_SECONDS:
                # The thread is gone and its terminal message never came.
                # Release the transition instead of leaving Deteniendo up.
                self.app.runner = None
                self._stopping = False
                self.app._live_ui(False)
                self.app.live_card.set_live(False)
                self.app._resume_mode()
                if self._break_until is not None:
                    self._paint_break()
                return
        try:
            self._stop_job = self.app.after(50, self._poll_stop)
        except Exception:
            self._stop_job = None

    def stop(self, *, announce: bool = True, keep_limit: bool = False):
        if not keep_limit:
            self._limit_at = None
            self._break_at = None
            self._break_until = None
        if self._live is not None and self.app.runner is self._live:
            self._stop_requested = True
            self._stopping = True
            self._cancel_stop_poll()
            if announce:
                self.app._status(self.app.t("state.stopping"), T.ACCENT,
                                 fill=T.ACCENT_TINT,
                                 border=T.mix(T.LINE, T.ACCENT, 0.4))
                self.app.session_card.set_stopping()
                self.app.live_card.set_live(False)
                self.app._sync_home()
            try:
                self.app.runner.stop(timeout=2.0)
            except Exception as exc:
                self.app._log_text("could not stop the live route: %r" % exc, "err")
            self._finish_live(0)
            return
        if not self.app.runner:
            self._stopping = False
            if self._auto_job:
                self._cancel_next(self.app.t("log.next_cancelled"))
            return
        self._stop_requested = True
        self._stopping = True
        self._stopped_at = time.monotonic()
        self._dead_at = None
        self._cancel_stop_poll()
        self.app._stop_event.set()
        # Paint one truthful state before any wait: the pill, Home and the
        # card all say Deteniendo. The runner is then checked from a timer,
        # not from a join on Tk's thread.
        if announce:
            self.app._status(self.app.t("state.stopping"), T.ACCENT,
                             fill=T.ACCENT_TINT,
                             border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.app.session_card.set_stopping()
            self.app._sync_home()
            self.app.live_card.set_live(False)
            try:
                self.app.update_idletasks()
            except Exception:
                pass
        self._stop_job = self.app.after(50, self._poll_stop)

    def toggle_pause(self):
        """Pause the world, not the app: the clock and the taps stop."""
        if self._live is not None and self.app.runner is self._live:
            # The child has no pause channel; hiding the button's meaning is
            # worse than leaving the run untouched.
            return
        if not self.app.runner or self._watchdogged:
            # A stalled source has no clock to hold: the only live action
            # is closing VANTA, not a pause that would hide the stall.
            return
        self.app.paused = not self.app.paused
        if self.app.paused:
            self.app._pause_event.set()
            self.app.session_card.set_paused(True)
            self.app._status(self.app.t("home.paused"), T.ACCENT,
                             fill=T.ACCENT_TINT,
                         border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.app._log(self.app.t("log.paused"), "dim")
            # Home mirrors the app, so it has to hear about a pause as well:
            # otherwise its own chip keeps saying the match is running, and a
            # held clock is not a field that is drawing frames.
            self.app._sync_home()
            self.app.live_card.set_live(False)
        else:
            self.app._pause_event.clear()
            if self.app.runner is not None:
                self.app.runner.last_progress = time.monotonic()
            self.app.session_card.set_paused(False)
            self.app._live_ui(True)
            self.app._log(self.app.t("log.resumed"), "dim")

    def _schedule_next(self, delay_ms: int = AUTO_NEXT_MS, message: str | None = None):
        if self._auto_job:
            try:
                self.app.after_cancel(self._auto_job)
            except Exception:
                pass
        self._auto_job = self.app.after(delay_ms, self._auto_start)
        if message is None:
            key = ("log.rematch_in"
                   if getattr(self.app, "auto_next_mode", "next") == "rematch"
                   else "log.next_in")
            message = self.app.t(key, seconds="%.1f" % (delay_ms / 1000.0))
        self.app._log(message, "dim")

    def _auto_start(self):
        self._auto_job = None
        if not self.app.auto_next or self.app.runner:
            return
        self.app._refresh_pick()
        self.start(_auto=True)

    def _poll(self):
        now = time.monotonic()
        # The limit wins over a break that is due at the same moment: the
        # sitting ends instead of resting and starting again. A break keeps
        # the sitting's limit deadline, so the limit check waits until the
        # break ends.
        if (self._limit_at is not None and not self._stopping
                and not self._watchdogged and self._break_until is None):
            self._limit_stop()
        if self._break_until is not None:
            if now >= self._break_until and not self._stopping:
                self._break_end(now)
        elif (self._break_at is not None and not self._stopping
                and not self._watchdogged and now >= self._break_at):
            self._break_start(now)
        try:
            while True:
                msg = self.app.events.get_nowait()
                if msg.get("session") not in (None, self.app.session):
                    continue            # the tail of a session we already replaced
                try:
                    self._handle(msg)
                except Exception as exc:  # one bad frame must not stop the app
                    self.app._log(self.app.t("log.ui_error", error=repr(exc)), "err")
        except queue.Empty:
            pass
        self.app._poll_job = self.app.after(poll_delay(self.app.runner), self._poll)

    def _handle(self, msg):
        kind = msg.get("type")
        if kind == "frame":
            self._frame(msg)
        elif kind == "log":
            if msg.get("key"):
                self.app._log(msg["key"], msg.get("level", "txt"),
                               **(msg.get("fmt") or {}))
            else:
                # An older engine may still send a sentence: relay it as written.
                self.app._log_text(msg.get("text", ""), msg.get("level", "txt"))
        elif kind == "stopped":
            self._finish(msg.get("summary"), msg.get("session"))

    def _frame(self, msg):
        msg["_at"] = time.perf_counter()
        self.app.snaps.append(msg)
        if len(self.app.snaps) > 2:
            self.app.snaps.pop(0)

        map_id = msg.get("map_id") or ""
        if map_id and map_id != self.app.map_id:
            # The map the engine really drew, not the page's default: the
            # session card must show the field the frames come from.
            self.app.map_id = map_id
            self.app.session_card.set_map(map_id)

        self.app.targets["fps"] = msg["fps"]
        self.app.targets["frames"] = msg["frames"]
        self.app.targets["actions"] = msg["actions"]
        self.app.stat_cards[3].set(msg["errors"],
                               tone=T.BAD if msg["errors"] else T.TEXT)
        T.fit_stat_row(self.app.stat_cards)
        self.app.stat_cards[0].push(msg["fps"])
        self.app.live_card.set_live(not self.app.paused)
        self.app.session_card.set_goals(msg.get("goals", 0))
        clock = msg.get("clock")
        span = msg.get("match_len") or 150.0
        if clock is not None:
            self.app.session_card.set_clock(fmt_time(clock), 1.0 - clock / span)
        else:
            self.app.session_card.set_clock(fmt_time(msg.get("uptime")), 0.0)
        note = (self.app.t("session.of_clock", clock=fmt_time(span))
                if clock is not None else self.app.t("session.open"))
        self.app.session_card.clock_note.configure(text=note)

        now = time.perf_counter()
        if now - self.app._ui_at >= 0.05:
            self.app._ui_at = now
            self.app.situation_card.update_from(msg)

        goals = msg.get("goals", 0)
        if goals != self.app.goals:
            if goals > self.app.goals:
                self.app.goal_at = now
                self.app._log(self.app.t("log.goal", count=goals), "ok")
            self.app.goals = goals

        ball = msg.get("ball")
        if not ball:
            self.app.trail = []
        else:
            jump = 0.0
            if self.app.trail:
                jump = abs(ball[0] - self.app.trail[-1][0]) + abs(ball[1] - self.app.trail[-1][1])
            if jump > 120:
                self.app.trail = [ball]
            elif not self.app.trail or jump > 10:
                self.app.trail.append(ball)
                if len(self.app.trail) > 6:
                    self.app.trail.pop(0)

    def _finish(self, summary, session=None):
        if session is not None and session != self.app.session:
            return
        if self._summarized:
            # Never touch the card twice for one terminal message: the second
            # pass would wipe a result that is already on screen.
            return
        if self._watchdogged:
            # The watchdog already declared this session stalled. A late
            # summary from a blocked source is not a result we trust.
            return
        self.app.runner = None
        self._watchdogged = False
        self._stopping = False
        self._dead_at = None
        self._cancel_stop_poll()
        self.app._live_ui(False)
        self.app.session_card.set_state("home.ready")
        # A mode chosen before the old session left is restarted next idle,
        # after this terminal paint, not before it.
        self.app._resume_mode()
        if self._break_until is not None:
            self._paint_break()
        if not summary:
            self.app._log(self.app.t("log.ended"), "dim")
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
        self.app.stat_cards[0].set("%d" % round(avg))
        self.app.stat_cards[0].set_label(self.app.t("stat.fps"))
        self.app.stat_cards[1].set(fmt_count(frames))
        self.app.stat_cards[2].set(fmt_count(actions))
        T.fit_stat_row(self.app.stat_cards)
        label = self.app.t({
            "win": "log.result_won", "loss": "log.result_lost",
            "open": "log.result_open" if ended else "log.result_session",
        }[result])
        count_goals = (self.app.t("log.one_goal") if goals == 1
                       else self.app.t("log.n_goals", count=goals,
                                       es="es", s="s"))
        self.app._log(self.app.t(
            "log.summary", result=label, goals=count_goals,
            frames=fmt_count(frames), actions=fmt_count(actions),
            avg=round(avg)), "ok")
        if failed:
            self._failures += 1
        else:
            self._failures = 0
        retry = bool(failed and self.app._persist and self.app.auto_next
                     and self._failures < MAX_SESSION_FAILURES)
        if failed and not retry and self.app._persist and self.app.auto_next:
            self.app._log(self.app.t("log.auto_stopped",
                                  count=self._failures), "err")
        pending = bool(retry or (not failed and ended and self.app._persist
                                 and self.app.auto_next))
        if self._stop_requested:
            pending = False
        # Stop at daily goal: a decided match that brings today to the
        # goal ends the chain instead of starting another match.
        if pending and finished and self._goal_stop():
            pending = False
        if not pending and self._break_until is None:
            self._limit_at = None
        self.app.session_card.set_result(result, ended=ended, pending=pending,
                                     failed=failed, summary=summary)
        if failed:
            if pending:
                self.app._status(self.app.t("state.retry"), T.ACCENT,
                                 fill=T.ACCENT_TINT,
                             border=T.mix(T.LINE, T.ACCENT, 0.4))
            else:
                self.app._status(self.app.t("state.failed"), T.BAD,
                             fill=T.mix(T.SURFACE, T.BAD, 0.10),
                             border=T.mix(T.LINE, T.BAD, 0.35))
        elif ended and result == "open":
            self.app._status(self.app.t("state.open"), T.MUTED)
        elif finished:
            color = T.OK if won else T.BAD
            self.app._status(self.app.t("state.won") if won
                             else self.app.t("state.lost"), color,
                         fill=T.mix(T.SURFACE, color, 0.10),
                         border=T.mix(T.LINE, color, 0.35))
        # Only a failed session is waiting to be retried; the wait is a fact
        # of this session, not something a button reads off the pill.
        self._retry_pending = bool(failed and pending)
        if self._break_until is not None:
            # The result of the last match is in the log; the card and the
            # pill still say the sitting is on break.
            self._paint_break()
        if self.app.current_page == "history":
            self.app.pages["history"].on_show()
        if self.app._persist and not failed:
            # Keep the enemy rhythm this mode showed: the next session starts
            # knowing it instead of learning it again from zero.
            self.app.learning.note_cadence(summary.get("mode") or self.app.mode_id,
                                       summary.get("volley"))
        if self.app._persist and not failed:
            run_mode = str(summary.get("mode") or self.app.mode_id or "").strip().lower()
            run_brawler = str(summary.get("brawler") or self.app.pick.id or "").strip().lower()
            run_style = (getattr(self, "_run_style", "")
                         or os.path.basename(self.app.playstyle_file or ""))
            learned = self.app.learning.record(
                summary.get("mode") or self.app.mode_id,
                summary.get("brawler") or self.app.pick.id,
                goals, active, frames, actions,
                finished=finished, won=won, playstyle=run_style)
            if learned:
                self.run_rows.append({
                    "mode": run_mode, "brawler": run_brawler,
                    "goals": goals, "seconds": active,
                    "result": result, "playstyle": run_style,
                })
                self.app._log(self.app.t(
                    "log.learned",
                    goals=(self.app.t("log.one_goal") if goals == 1
                            else self.app.t("log.n_goals", count=goals,
                                            es="es", s="s")),
                    brawler=summary.get("brawler") or self.app.pick.name), "dim")
                self.app._refresh_pick()
                if hasattr(self.app, "update_coach_notice"):
                    self.app.update_coach_notice()
                if self.app.current_page == "profile":
                    self.app.pages["profile"].refresh()
        if self.app._persist:
            self.app._note_save_errors()
        if pending and not self.app.runner:
            if failed:
                self._schedule_next(
                    RETRY_NEXT_MS,
                    self.app.t("log.retry", count=self._failures,
                               total=MAX_SESSION_FAILURES,
                               seconds="%.1f" % (RETRY_NEXT_MS / 1000.0)))
            else:
                self._schedule_next()
            self.app._resume_mode()

    def _goal_stop(self):
        """True when today's decided matches reached the daily goal.

        Only stops when the goal is on and stop-at-goal is on. A failed
        read of the history never stops a session on its own.
        """
        if not self.app.settings.get("stop_at_goal", False):
            return False
        goal = normalise_goal(self.app.settings.get("match_goal", 0))
        if goal == 0:
            return False
        try:
            today = brief_today_matches(week_brief())
        except Exception:
            today = None
        if not goal_stop_reached(goal, today, True):
            return False
        self.app._log(self.app.t("log.goal_stop", done=int(today), goal=goal),
                      "ok")
        return True

    def _limit_stop(self):
        """Stop the chain when the sitting reached its time limit.

        The deadline is set when a sitting starts and kept across auto-next
        matches. A limit of zero, a deadline still in the future, or a
        sitting with nothing running and no next match waiting never logs
        or stops anything.
        """
        settings = getattr(self.app, "settings", None) or {}
        limit = normalise_limit(settings.get("session_limit", 0))
        if limit == 0:
            self._limit_at = None
            return False
        if self._limit_at is None or time.monotonic() < self._limit_at:
            return False
        self._limit_at = None
        if not self.app.runner and not self._auto_job:
            return False
        self.app._log(self.app.t("log.limit_stop", minutes=limit), "ok")
        if self._auto_job:
            self._cancel_next()
        if self.app.runner:
            self.stop()
        return True

    def _break_start(self, now):
        """Rest the chain for BREAK_MINUTES, then start again by itself.

        The sitting keeps its limit deadline: the break is part of the
        sitting, not the end of it. A break with nothing running and no
        next match waiting never starts.
        """
        settings = getattr(self.app, "settings", None) or {}
        every = normalise_every(settings.get("break_every", 0))
        self._break_at = None
        if every == 0:
            return False
        if not self.app.runner and not self._auto_job:
            return False
        self._break_until = now + BREAK_MINUTES * 60.0
        self.app._log(self.app.t("log.break_start", minutes=BREAK_MINUTES),
                      "ok")
        if self._auto_job:
            self._cancel_next()
        if self.app.runner:
            self.stop(keep_limit=True)
        self._paint_break()
        return True

    def _break_end(self, now):
        """The rest is over: start the next match when auto next is on."""
        self._break_until = None
        settings = getattr(self.app, "settings", None) or {}
        every = normalise_every(settings.get("break_every", 0))
        self._break_at = (now + every * 60.0) if every else None
        self.app._log(self.app.t("log.break_end"), "ok")
        if self.app.auto_next and not self.app.runner and not self._stopping:
            self.app._refresh_pick()
            self.start(_auto=True)
        else:
            self.app._live_ui(False)

    def _paint_break(self):
        """One state for the rest: pill, rail, card and Home say on break."""
        self.app._status(self.app.t("state.break"), T.ACCENT,
                         fill=T.ACCENT_TINT,
                         border=T.mix(T.LINE, T.ACCENT, 0.4))
        self.app.session_card.set_state("state.break", T.ACCENT)
        self.app._sync_home()

    def _set_stalled(self, message):
        """One terminal state for a source that stopped answering.

        The Stop button cannot free a blocked thread; leaving it enabled in
        one path and disabled in the other made the same state offer two
        different interfaces. Both now point to the window close the log names.
        """
        self._cancel_stop_poll()
        self._stopping = False
        self._watchdogged = True
        self._dead_at = None
        self._limit_at = None
        self._break_at = None
        self._break_until = None
        self.app._stop_event.set()
        self.app._log(message, "err")
        self.app._status(self.app.t("state.stalled"), T.BAD,
                         fill=T.mix(T.SURFACE, T.BAD, 0.10),
                         border=T.mix(T.LINE, T.BAD, 0.35))
        self.app.session_card.set_state("state.stalled", T.BAD)
        self.app.session_card.set_badge("badge.stall", T.BAD,
                                    fill=T.mix(T.SURFACE, T.BAD, 0.10),
                                    border=T.mix(T.LINE, T.BAD, 0.35))
        self.app.session_card.start_btn.set_enabled(False)
        # The source cannot be joined, so Stop cannot free it. The card's
        # third button is the real way out: close VANTA, named before it
        # closes, instead of leaving a disabled row and no next step.
        self.app.session_card.stop_btn.set_enabled(True)
        self.app.session_card.stop_btn.set_label(
            self.app.t("state.close_app"), "power")
        # Space does not stop a blocked source either: the card replaces
        # its keycap with the Tab path to the one live button.
        self.app.session_card.space_key.pack_forget()
        self.app.session_card.space_hint.configure(
            text=self.app.t("session.close_hint"))
        self.app.session_card.pause_btn.set_enabled(False)
        # The field is not live while its source is blocked: leaving the
        # green LIVE badge on would contradict the Stalled pill above it.
        self.app.live_card.set_live(False)
        self.app._sync_home()

    def _watchdog(self):
        """A source that stops answering must not look like a running match.

        Python cannot safely kill a thread blocked inside a capture call, so
        this stops the retry loop, owns the terminal state and tells the
        truth. A real device may need the app restarted.
        """
        if not self.app.runner or self._watchdogged:
            return
        self._set_stalled(self.app.t("log.watchdog",
                                     seconds="%.0f" % STALL_SECONDS))

    def cancel_timer(self):
        """Drop a pending next-match or stop timer: the window is closing."""
        if self._auto_job:
            try:
                self.app.after_cancel(self._auto_job)
            except Exception:
                pass
        self._auto_job = None
        self._cancel_stop_poll()

    def shutdown(self):
        """Ask the session to leave; the closing window does not wait."""
        if self._live is not None and self.app.runner is self._live:
            job, self._live_job = getattr(self, "_live_job", None), None
            if job is not None:
                try:
                    self.app.after_cancel(job)
                except Exception:
                    pass
            try:
                self.app.runner.stop(timeout=2.0)
            except Exception:
                pass
            self._live = None
            self.app.runner = None
            self._stopping = False
            self._stop_requested = False
            return
        self.stop(announce=False)
        self._cancel_stop_poll()
        self._stopping = False
        self._dead_at = None
