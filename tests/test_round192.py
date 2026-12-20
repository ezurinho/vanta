"""0.6.0: a failure is retried with backoff, never a red 'failed' state.

The owner saw VANTA close and reopen Brawl Stars every ~10 s and then give
up in `failed`.  These tests hold the three promises of the fix:

* a running game is never relaunched (the skip decision, 100 bad frames);
* a failed cycle or a dead live child waits 2, 5, 15 s and retries instead
  of giving up; only Stop and the time limit end the run;
* a 1920x1080 MuMu window is read as landscape content: letterbox and
  pillarbox bars are trimmed before the guard and the taps see the frame.
"""
import os
import tempfile
import unittest

import numpy as np

from vanta.core.framehealth import (
    FrameGuard,
    min_short_side_for_device,
    relaunch_decision,
    trim_letterbox,
)
from vanta.core.fullauto import (
    CyclePolicy,
    CycleState,
    FullAuto,
    MenuLayout,
    RotatingEventLog,
    Screen,
    ScreenObservation,
)
from vanta.core.recovery import (
    RETRY_DELAYS,
    Backoff,
    SessionRecovery,
    retry_delay,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = "com.supercell.brawlstars"


def observation(screen):
    return ScreenObservation(screen, 1.0, False, {})


class Actions:
    """Every tap accepted; calls recorded."""

    def __init__(self):
        self.calls = []
        self.sent = 0
        self.layout = MenuLayout()

    def _call(self, name):
        self.calls.append(name)
        self.sent += 1
        return True

    def play(self):
        return self._call("play")

    def confirm(self):
        return self._call("confirm")

    def continue_result(self):
        return self._call("continue_result")

    def requeue(self):
        return self._call("requeue")

    def dismiss_dialog(self):
        return self._call("dismiss_dialog")

    def back_to_lobby(self):
        return self._call("back_to_lobby")

    def cancel_exit(self):
        return self._call("cancel_exit")

    def choose_brawler(self, name, point=None):
        return self._call("choose:" + name)


class RetrySchedule(unittest.TestCase):
    def test_backoff_is_two_five_fifteen_then_fifteen(self):
        backoff = Backoff()
        self.assertEqual([backoff.next() for _ in range(5)],
                         [2.0, 5.0, 15.0, 15.0, 15.0])
        backoff.reset()
        self.assertEqual(backoff.next(), 2.0)

    def test_retry_delay_never_raises(self):
        self.assertEqual(retry_delay(-3), 2.0)
        self.assertEqual(retry_delay("bad"), 2.0)
        self.assertEqual(RETRY_DELAYS, (2.0, 5.0, 15.0))

    def test_session_recovery_waits_then_is_ready(self):
        recovery = SessionRecovery()
        self.assertEqual(recovery.fail("stuck", 0.0), 2.0)
        self.assertTrue(recovery.waiting(1.9))
        self.assertFalse(recovery.ready(1.9))
        self.assertTrue(recovery.ready(2.0))
        self.assertEqual(recovery.fail("stuck", 2.0), 5.0)
        self.assertEqual(recovery.fail("stuck", 7.0), 15.0)
        self.assertEqual(recovery.fail("stuck", 22.0), 15.0)
        self.assertEqual(recovery.failures, 4)
        self.assertEqual(recovery.reason, "stuck")

    def test_session_recovery_never_stops_and_resets_on_progress(self):
        recovery = SessionRecovery()
        for attempt in range(50):
            recovery.fail("capture unreadable", float(attempt))
            self.assertTrue(recovery.active)
        self.assertTrue(recovery.succeeded())
        self.assertFalse(recovery.active)
        self.assertEqual(recovery.failures, 0)
        self.assertIsNone(recovery.reason)
        self.assertEqual(recovery.fail("again", 100.0), 2.0)


class FailedCycleRetries(unittest.TestCase):
    def test_cycle_hits_the_recovery_limit_then_retries_instead_of_giving_up(self):
        actions = Actions()
        log_path = os.path.join(tempfile.mkdtemp(prefix="vanta192-"), "auto.jsonl")
        log = RotatingEventLog(log_path)
        auto = FullAuto(actions, brawlers=("bull",), policy=CyclePolicy(),
                        log=log)
        auto.step(observation(Screen.LOBBY), 0)
        auto.step(observation(Screen.LOBBY), 12)
        auto.step(observation(Screen.LOBBY), 16)
        self.assertEqual(auto.state, CycleState.STUCK)
        now = 20
        while not auto.done and now < 200:
            auto.step(observation(Screen.LOBBY), now)
            now += 3
        self.assertTrue(auto.done)
        self.assertIsNotNone(auto.stop_reason)
        self.assertTrue(auto.retry_failed(now))
        self.assertEqual(auto.state, CycleState.IDLE)
        self.assertIsNone(auto.stop_reason)
        self.assertEqual(auto.recoveries, 0)
        self.assertEqual(auto.retries, 1)
        self.assertFalse(auto.retry_failed(now), "nothing to retry when running")
        # The auto log stays open across a retry: the events after the
        # failure are still written to the same file.
        auto.step(observation(Screen.LOBBY), now + 1)
        with open(log_path, encoding="utf-8") as handle:
            lines = [line for line in handle if line.strip()]
        self.assertTrue([line for line in lines if '"retry"' in line])
        self.assertTrue([line for line in lines if '"play"' in line])

    def test_retry_failures_false_keeps_the_old_give_up_and_closes_the_log(self):
        actions = Actions()

        class Sink:
            closed = False

            def write(self, _record):
                return None

            def close(self):
                Sink.closed = True

        auto = FullAuto(actions, brawlers=("bull",),
                        policy=CyclePolicy(retry_failures=False,
                                           max_recoveries=0),
                        log=Sink())
        auto.step(observation(Screen.LOBBY), 0)
        auto.step(observation(Screen.LOBBY), 12)
        auto.step(observation(Screen.LOBBY), 16)
        self.assertTrue(auto.done)
        self.assertTrue(Sink.closed)

    def test_hundred_ticks_of_a_running_game_never_launch_it(self):
        launches = []
        resumes = []

        def ensure_running(alive, foreground):
            action = relaunch_decision(alive, foreground, PACKAGE)
            if action == "launch":
                launches.append(1)
            elif action == "resume":
                resumes.append(1)
            return action

        guard = FrameGuard(repeats=20, min_short_side=min_short_side_for_device(1920, 1080))
        bad = np.zeros((1080, 1920, 3), dtype=np.uint8)
        for _ in range(100):
            reason = guard.check(bad)
            self.assertEqual(reason, "black")
            action = ensure_running(alive=True, foreground=PACKAGE)
            self.assertEqual(action, "skip")
            guard.reset()
        self.assertEqual(launches, [])
        self.assertEqual(resumes, [])

    def test_hundred_ticks_of_a_match_cycle_never_fail(self):
        actions = Actions()
        auto = FullAuto(actions, brawlers=("bull",), policy=CyclePolicy())
        cycle = [Screen.LOBBY, Screen.MATCHMAKING, Screen.COUNTDOWN,
                 Screen.MATCH, Screen.MATCH, Screen.RESULT, Screen.LOBBY]
        now = 0.0
        for index in range(100):
            auto.step(observation(cycle[index % len(cycle)]), now)
            now += 1.0
            self.assertNotEqual(auto.state, CycleState.ERROR,
                                "tick %d must not fail" % index)
        self.assertFalse(auto.done)
        self.assertIn("play", actions.calls)
        self.assertIn("requeue", actions.calls)

    def test_live_source_retries_instead_of_halting(self):
        source = open(os.path.join(ROOT, "vanta", "core", "live.py"),
                      encoding="utf-8").read()
        block = source[source.index("if self.recovery.active:"):]
        block = block[:block.index("capturer = getattr(self.bot")]
        self.assertIn("self.full_auto.retry_failed(now)", block)
        self.assertIn("self.recovery.waiting(now)", block)
        self.assertNotIn("_halt", block)
        self.assertNotIn('self._halt("renderer stayed black after 3 reloads")', source)
        self.assertIn("self.recovery.fail(reason", source)

    def test_window_retries_instead_of_staying_failed(self):
        source = open(os.path.join(ROOT, "vanta", "ui", "ui_session.py"),
                      encoding="utf-8").read()
        block = source[source.index("def _finish_live("):]
        block = block[:block.index("def _cancel_next(")]
        self.assertIn("retry_delay(self._live_failures)", block)
        self.assertIn('"state.retry"', block)
        self.assertIn("_schedule_next(", block)


class WindowFrameLandscape(unittest.TestCase):
    def frame(self, width, height, bar=0):
        data = np.full((height, width, 3), 120, dtype=np.uint8)
        if bar:
            data[:, :bar] = 0
            data[:, width - bar:] = 0
        return data

    def test_full_1920x1080_picture_is_unchanged(self):
        data = self.frame(1920, 1080)
        trimmed = trim_letterbox(data)
        self.assertEqual(trimmed.shape, (1080, 1920, 3))
        self.assertTrue(np.array_equal(trimmed, data))

    def test_pillarbox_bars_are_trimmed(self):
        data = self.frame(1920, 1080, bar=240)
        trimmed = trim_letterbox(data)
        self.assertEqual(trimmed.shape, (1080, 1440, 3))
        self.assertEqual(int(trimmed[0, 0, 0]), 120)

    def test_letterbox_bars_are_trimmed(self):
        data = np.full((1080, 1920, 3), 100, dtype=np.uint8)
        data[:135] = 0
        data[-135:] = 0
        trimmed = trim_letterbox(data)
        self.assertEqual(trimmed.shape, (810, 1920, 3))

    def test_small_mock_frames_are_left_alone(self):
        data = np.zeros((3, 4, 3), dtype=np.uint8)
        self.assertEqual(trim_letterbox(data).shape, (3, 4, 3))

    def test_guard_accepts_1920x1080_for_a_1080p_device(self):
        floor = min_short_side_for_device(1920, 1080)
        self.assertEqual(floor, 378)
        guard = FrameGuard(min_short_side=floor)
        frame = np.full((1080, 1920, 3), 90, dtype=np.uint8)
        frame[200:900, 300:1600] = (40, 180, 220)
        self.assertIsNone(guard.check(frame))

    def test_window_source_trims_bars_on_grab(self):
        from vanta.core.live import WindowSource

        class Shot:
            def __init__(self, data):
                self._data = data

            def __array__(self, dtype=None):
                return self._data

        bgra = np.zeros((1080, 1920, 4), dtype=np.uint8)
        bgra[:, :] = (120, 90, 60, 255)
        bgra[:, :240] = 0
        bgra[:, 1680:] = 0

        class Sct:
            def grab(self, _region):
                return Shot(bgra)

            def close(self):
                return None

        region = {"left": 0, "top": 0, "width": 1920, "height": 1080,
                  "hwnd": None}
        source = WindowSource(region=region, sct=Sct())
        frame = source.grab()
        self.assertEqual(frame.shape, (1080, 1440, 3))
        self.assertEqual(tuple(int(v) for v in frame[0, 0]), (120, 90, 60))


if __name__ == "__main__":
    unittest.main()
