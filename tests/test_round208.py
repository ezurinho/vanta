"""0.9.7: Showdown rank panels, connecting screens and daemon recovery.

Three real night problems:
- A Showdown 4th-place panel paints PLAY AGAIN gray, so the yellow button
  test missed it and the panel read as MATCHMAKING.  The farm waited on it.
- A dark connecting screen with a thin bottom progress bar read as UNKNOWN,
  and the farm sent Android Back and dropped the reconnect.
- The daemon retried a dead MuMu or a wedged game forever, and two frozen
  live loops in a row never got a game restart.

This round names the gray result row, waits on connecting screens with a
longer timeout, and adds the daemon's MuMu / game / stall recovery chain.
"""
from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from unittest import mock

import numpy as np  # noqa: F401  (imported before a sys.modules patch runs)

from tests.test_farm_cycle import FakeActions, FakeOCR, FakeVision
from tests.test_fullauto import disconnect_frame, lobby_frame
from vanta.core.farm import FarmCycle, FarmPhase, FarmPolicy
from vanta.core.fullauto import (
    Screen,
    ScreenObservation,
    ScreenThresholds,
    ScreenVision,
    _progress_bar,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DAEMON = os.path.join(ROOT, "scripts", "farm_daemon.py")
RANK4 = os.path.join(ROOT, "captures", "audit", "result-rank4.png")
RANK3 = os.path.join(ROOT, "captures", "audit", "result-rank3.png")
COINS = os.path.join(ROOT, "captures", "reward", "coins-200.png")
DAILY = os.path.join(ROOT, "captures", "reward", "daily-wins.png")
LIVE_MATCH = os.path.join(ROOT, "captures", "match11", "01.png")
FRAME = np.zeros((360, 640, 3), dtype=np.uint8)


def load_daemon():
    spec = importlib.util.spec_from_file_location(
        "vanta_farm_daemon_round208", DAEMON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def blank(width=640, height=360, colour=(20, 18, 28)):
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = colour
    return frame


def rect(frame, x1, y1, x2, y2, colour):
    height, width = frame.shape[:2]
    frame[int(y1 * height):int(y2 * height),
          int(x1 * width):int(x2 * width)] = colour


def connecting_frame(width=640, height=360, bar_colour=(235, 235, 235),
                     label=False):
    """A dark connecting screen with a thin bottom progress bar."""
    frame = blank(width, height, (20, 18, 26))
    rect(frame, 0.28, 0.30, 0.72, 0.94, (28, 26, 34))
    if label:
        rect(frame, 0.38, 0.46, 0.62, 0.52, (220, 220, 220))
    rect(frame, 0.39, 0.905, 0.61, 0.925, bar_colour)
    return frame


def dialog_frame(width=640, height=360):
    """A dark connection dialog with a wide tall Try again button."""
    frame = blank(width, height, (30, 26, 36))
    rect(frame, 0.28, 0.30, 0.72, 0.94, (28, 26, 34))
    for index in range(5):
        rect(frame, 0.36 + 0.05 * index, 0.40,
             0.39 + 0.05 * index, 0.44, (235, 235, 235))
    rect(frame, 0.36, 0.86, 0.65, 0.94, (235, 235, 235))
    return frame


def gray_result_frame(width=1920, height=1080):
    """A panel with gray PLAY AGAIN, a bright rank corner and no title."""
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (30, 28, 34)
    rect(frame, 0.0, 0.0, 0.32, 0.20, (40, 170, 240))
    rect(frame, 0.55, 0.86, 0.75, 0.99, (190, 190, 190))
    rect(frame, 0.80, 0.84, 0.98, 0.99, (235, 200, 60))
    return frame


class ShowdownGrayResultTest(unittest.TestCase):
    def setUp(self):
        self.vision = ScreenVision()

    def test_the_real_rank4_panel_reads_result(self):
        if not os.path.exists(RANK4):
            self.skipTest("missing the real rank 4 capture")
        import cv2
        got = self.vision.read(cv2.imread(RANK4))
        self.assertEqual(got.screen, Screen.RESULT, got.signals)
        self.assertEqual(got.signals.get("result_buttons"), 1)
        self.assertEqual(got.signals.get("gray_buttons"), 1)
        self.assertEqual(got.action, (0.87, 0.92))
        # The printed trophy sign reads the loss with no OCR.
        self.assertEqual(got.signals.get("outcome"), "defeat")
        self.assertEqual(got.signals.get("outcome_reason"), "trophy_sign")
        self.assertEqual(got.signals.get("trophy_sign"), -1)

    def test_the_real_rank3_panel_keeps_the_yellow_path(self):
        if not os.path.exists(RANK3):
            self.skipTest("missing the real rank 3 capture")
        import cv2
        got = self.vision.read(cv2.imread(RANK3))
        self.assertEqual(got.screen, Screen.RESULT, got.signals)
        self.assertEqual(got.signals.get("result_buttons"), 1)
        self.assertEqual(got.signals.get("gray_buttons"), 0)

    def test_the_reward_panels_keep_their_own_labels(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("needs opencv")
        cases = ((COINS, Screen.MATCHMAKING), (DAILY, Screen.OFFER))
        for path, screen in cases:
            if not os.path.exists(path):
                continue
            with self.subTest(path=os.path.basename(path)):
                got = self.vision.read(cv2.imread(path))
                self.assertEqual(got.screen, screen, got.signals)
                self.assertNotIn("gray_buttons", got.signals)

    def test_a_real_live_match_is_not_a_gray_result(self):
        if not os.path.exists(LIVE_MATCH):
            self.skipTest("missing a real live capture")
        import cv2
        got = self.vision.read(cv2.imread(LIVE_MATCH))
        self.assertEqual(got.screen, Screen.MATCH, got.signals)
        self.assertNotIn("gray_buttons", got.signals)

    def test_gray_buttons_without_a_title_are_not_a_result(self):
        got = self.vision.read(gray_result_frame())
        self.assertNotEqual(got.screen, Screen.RESULT, got.signals)
        self.assertNotEqual(got.signals.get("result_buttons"), 1)

    def test_the_drawn_lobby_is_still_a_lobby(self):
        got = self.vision.read(lobby_frame())
        self.assertEqual(got.screen, Screen.LOBBY, got.signals)
        self.assertNotEqual(got.signals.get("gray_buttons"), 1)
        self.assertNotIn("connecting", got.signals)


class ConnectingScreenTest(unittest.TestCase):
    def setUp(self):
        self.vision = ScreenVision()
        self.thresholds = ScreenThresholds()

    def test_a_dark_progress_bar_screen_is_loading_connecting(self):
        for size in ((640, 360), (1280, 720)):
            with self.subTest(size=size):
                got = self.vision.read(connecting_frame(*size))
                self.assertEqual(got.screen, Screen.LOADING, got.signals)
                self.assertEqual(got.signals.get("connecting"), 1)
                self.assertIsNone(got.action)
                self.assertEqual(got.signals.get("player"), False)

    def test_a_connecting_label_above_the_bar_is_still_connecting(self):
        got = self.vision.read(connecting_frame(label=True))
        self.assertEqual(got.screen, Screen.LOADING, got.signals)
        self.assertEqual(got.signals.get("connecting"), 1)
        self.assertIsNone(got.action)

    def test_the_progress_bar_helper_rejects_a_dialog_button(self):
        self.assertTrue(_progress_bar(connecting_frame(), self.thresholds))
        self.assertFalse(_progress_bar(dialog_frame(), self.thresholds))
        self.assertFalse(_progress_bar(lobby_frame(), self.thresholds))

    def test_a_connection_dialog_stays_a_dialog(self):
        got = self.vision.read(dialog_frame())
        self.assertEqual(got.screen, Screen.DISCONNECT, got.signals)
        self.assertEqual(got.signals.get("dialog_kind"), "connection")
        self.assertNotIn("connecting", got.signals)
        self.assertIsNotNone(got.action)

    def test_the_drawn_idle_dialog_stays_a_dialog(self):
        got = self.vision.read(disconnect_frame())
        self.assertEqual(got.screen, Screen.DISCONNECT, got.signals)
        self.assertNotEqual(got.signals.get("dialog_kind"), "connection")
        self.assertNotIn("connecting", got.signals)

    def test_real_captures_are_not_read_as_connecting(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("needs opencv")
        paths = (
            os.path.join(ROOT, "assets", "ui", "screen_brawlers.png"),
            os.path.join(ROOT, "assets", "ui", "screen_battlecard.png"),
            os.path.join(ROOT, "assets", "ui", "screen_brawlpass.png"),
            os.path.join(ROOT, "assets", "ui", "screen_lobby.png"),
            os.path.join(ROOT, "assets", "ui", "screen_idle.png"),
            os.path.join(ROOT, "captures", "match11", "04.png"),
            os.path.join(ROOT, "captures", "match11", "menus", "lobby.png"),
            DAILY,
        )
        for path in paths:
            if not os.path.exists(path):
                continue
            with self.subTest(path=os.path.basename(path)):
                image = cv2.imread(path)
                got = self.vision.read(image)
                self.assertFalse(got.signals.get("connecting"),
                                 (path, got.screen, got.signals))


class FarmConnectingTest(unittest.TestCase):
    def make(self, **fields):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        actions = FakeActions()
        vision = FakeVision()
        policy = FarmPolicy(recover_timeout=90.0)
        for name, value in fields.items():
            setattr(policy, name, value)
        cycle = FarmCycle(actions, brawlers=("hank",), policy=policy,
                          vision=vision, root=self.tmp.name,
                          clock=lambda: 0.0, mode="Brawl Ball")
        cycle.ocr = FakeOCR()
        return cycle, actions, vision

    def feed(self, cycle, vision, screen, now, signals=None):
        vision.next = ScreenObservation(
            screen, 1.0, screen == Screen.MATCH, signals or {})
        return cycle.observe(FRAME, now=now)

    def events(self, cycle, name):
        return [event for event in cycle.events
                if event.get("event") == name]

    def test_connecting_waits_longer_than_a_loading_screen(self):
        cycle, actions, vision = self.make(
            loading_timeout=2.0, connecting_timeout=60.0,
            max_loading_restarts=1)
        for now in (0.0, 1.0, 3.0, 30.0, 50.0):
            self.feed(cycle, vision, Screen.LOADING, now, {"connecting": 1})
        self.assertFalse(cycle.done)
        self.assertNotIn("restart_app", actions.calls,
                         "connecting must outlast the loading timeout")
        self.feed(cycle, vision, Screen.LOADING, 61.0, {"connecting": 1})
        self.assertIn("restart_app", actions.calls)
        recover = self.events(cycle, "recover")
        self.assertTrue(recover)
        self.assertEqual(recover[0]["case"], "loading")
        self.assertTrue(recover[0]["reason"].startswith(
            "connecting screen stuck"))

    def test_a_plain_loading_screen_keeps_the_short_timeout(self):
        cycle, actions, vision = self.make(
            loading_timeout=2.0, connecting_timeout=90.0,
            max_loading_restarts=1)
        for now in (0.0, 1.0, 3.0):
            self.feed(cycle, vision, Screen.LOADING, now)
        self.assertIn("restart_app", actions.calls)
        recover = self.events(cycle, "recover")
        self.assertTrue(recover)
        self.assertTrue(recover[0]["reason"].startswith(
            "loading screen stuck"))

    def test_the_connecting_clock_starts_when_the_bar_appears(self):
        cycle, actions, vision = self.make(
            loading_timeout=5.0, connecting_timeout=30.0,
            max_loading_restarts=1)
        self.feed(cycle, vision, Screen.LOADING, 0.0)
        self.feed(cycle, vision, Screen.LOADING, 2.0, {"connecting": 1})
        for now in (10.0, 20.0, 31.0):
            self.feed(cycle, vision, Screen.LOADING, now,
                      {"connecting": 1})
        self.assertNotIn("restart_app", actions.calls,
                         "the loading clock must not spend the connecting wait")
        self.feed(cycle, vision, Screen.LOADING, 33.0, {"connecting": 1})
        self.assertIn("restart_app", actions.calls)

    def test_a_connecting_screen_is_read_as_loading_not_unknown(self):
        vision = ScreenVision()
        got = vision.read(connecting_frame())
        self.assertEqual(got.screen, Screen.LOADING, got.signals)
        self.assertEqual(got.signals.get("connecting"), 1)
        cycle, actions, _vision = self.make(loading_timeout=45.0,
                                            connecting_timeout=90.0)
        cycle.vision = vision
        self.feed(cycle, vision, Screen.LOADING, 0.0, {"connecting": 1})
        self.assertNotIn("back", actions.calls)
        self.assertEqual(cycle.phase, FarmPhase.IDLE)


class FakeProcess:
    def __init__(self, codes=None):
        self.codes = list(codes if codes is not None else [None])
        self.terminated = False

    def poll(self):
        if len(self.codes) > 1:
            return self.codes.pop(0)
        return self.codes[0]

    def terminate(self):
        self.terminated = True
        self.codes = [0]

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.terminated = True


class DaemonRecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daemon = load_daemon()

    def test_two_failures_trigger_one_recovery(self):
        self.assertEqual(self.daemon.next_failure(0), (False, 1))
        self.assertEqual(self.daemon.next_failure(1), (True, 0))
        self.assertEqual(self.daemon.next_failure(0, limit=3), (False, 1))
        self.assertEqual(self.daemon.next_failure(1, limit=3), (False, 2))
        self.assertEqual(self.daemon.next_failure(2, limit=3), (True, 0))

    def test_restart_mumu_uses_the_manager_control_command(self):
        calls = []

        def fake_run(command, timeout=30):
            calls.append((list(command), timeout))
            return 0, "ok"

        with mock.patch.object(self.daemon, "run", fake_run), \
                mock.patch.object(self.daemon, "log"):
            self.daemon.restart_mumu()
        self.assertEqual(len(calls), 1)
        command, timeout = calls[0]
        self.assertEqual(command, [self.daemon.MANAGER, "control", "-v",
                                   "0", "restart"])
        self.assertEqual(timeout, 90)

    def test_restart_mumu_logs_a_failed_command(self):
        logs = []
        with mock.patch.object(self.daemon, "run",
                               lambda command, timeout=30: (1, "broken")), \
                mock.patch.object(self.daemon, "log",
                                  lambda message: logs.append(message)):
            self.daemon.restart_mumu()
        self.assertTrue(any("MuMu restart failed" in line
                            for line in logs), logs)

    def test_restart_game_force_stops_then_launches(self):
        calls = []
        ensured = []

        def fake_run(command, timeout=30):
            calls.append(list(command))
            return 0, ""

        with mock.patch.object(self.daemon, "run", fake_run), \
                mock.patch.object(self.daemon, "ensure_game",
                                  lambda: ensured.append(True) or True), \
                mock.patch.object(self.daemon.time, "sleep",
                                  lambda _seconds: None), \
                mock.patch.object(self.daemon, "log"):
            ok = self.daemon.restart_game()
        self.assertTrue(ok)
        self.assertEqual(ensured, [True])
        self.assertEqual(len(calls), 1)
        command = calls[0]
        self.assertIn("force-stop", command)
        self.assertEqual(command[-1], self.daemon.PACKAGE)
        self.assertIn(self.daemon.SERIAL, command)

    def test_two_mumu_failures_restart_the_emulator(self):
        with tempfile.TemporaryDirectory() as folder:
            stop = os.path.join(folder, "vanta.stop")
            state = {"mumu": 0, "restarts": 0}

            def ensure_mumu():
                state["mumu"] += 1
                return False

            def restart_mumu():
                state["restarts"] += 1

            def sleep(_seconds):
                if state["mumu"] >= 3:
                    open(stop, "w", encoding="utf-8").close()

            with mock.patch.object(self.daemon, "ensure_mumu", ensure_mumu), \
                    mock.patch.object(self.daemon, "restart_mumu",
                                      restart_mumu), \
                    mock.patch.object(self.daemon, "start_guard"), \
                    mock.patch.object(self.daemon, "stop_stale_live"), \
                    mock.patch.object(self.daemon, "log"), \
                    mock.patch.object(self.daemon.time, "sleep", sleep), \
                    mock.patch.object(self.daemon, "STOP_FILE", stop), \
                    mock.patch.object(self.daemon, "_logs_folder",
                                      lambda: folder):
                code = self.daemon.main([])
        self.assertEqual(code, 0)
        self.assertEqual(state["restarts"], 1,
                         "only the second failure restarts MuMu")
        self.assertEqual(state["mumu"], 3)

    def test_two_game_failures_restart_the_game(self):
        with tempfile.TemporaryDirectory() as folder:
            stop = os.path.join(folder, "vanta.stop")
            state = {"game": 0, "restarts": 0, "restarted": False}

            def ensure_game():
                if state["restarted"]:
                    return True
                state["game"] += 1
                return False

            def restart_game():
                state["restarts"] += 1
                state["restarted"] = True
                return True

            def sleep(_seconds):
                if state["restarted"]:
                    open(stop, "w", encoding="utf-8").close()

            with mock.patch.object(self.daemon, "ensure_mumu",
                                   lambda: True), \
                    mock.patch.object(self.daemon, "ensure_game",
                                      ensure_game), \
                    mock.patch.object(self.daemon, "restart_game",
                                      restart_game), \
                    mock.patch.object(self.daemon, "start_guard"), \
                    mock.patch.object(self.daemon, "stop_stale_live"), \
                    mock.patch.object(self.daemon, "recover_screen",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "log"), \
                    mock.patch.object(self.daemon.time, "sleep", sleep), \
                    mock.patch.object(self.daemon, "STOP_FILE", stop), \
                    mock.patch.object(self.daemon, "_logs_folder",
                                      lambda: folder):
                code = self.daemon.main([])
        self.assertEqual(code, 0)
        self.assertEqual(state["restarts"], 1)
        self.assertEqual(state["game"], 2)

    def test_two_stalled_live_loops_restart_the_game(self):
        with tempfile.TemporaryDirectory() as folder:
            stop = os.path.join(folder, "vanta.stop")
            state = {"stalls": 0, "restarts": 0}

            def run_live(*args, **kwargs):
                state["stalls"] += 1
                return "stalled", None

            def restart_game():
                state["restarts"] += 1
                return True

            def sleep(_seconds):
                if state["restarts"] >= 1:
                    open(stop, "w", encoding="utf-8").close()

            with mock.patch.object(self.daemon, "ensure_mumu",
                                   lambda: True), \
                    mock.patch.object(self.daemon, "ensure_game",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "recover_screen",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "run_live", run_live), \
                    mock.patch.object(self.daemon, "restart_game",
                                      restart_game), \
                    mock.patch.object(self.daemon, "live_command",
                                      lambda *a, **k: ["live"]), \
                    mock.patch.object(self.daemon, "_load_settings",
                                      lambda: {}), \
                    mock.patch.object(self.daemon, "start_guard"), \
                    mock.patch.object(self.daemon, "stop_stale_live"), \
                    mock.patch.object(self.daemon, "log"), \
                    mock.patch.object(self.daemon.time, "sleep", sleep), \
                    mock.patch.object(self.daemon, "STOP_FILE", stop), \
                    mock.patch.object(self.daemon, "_logs_folder",
                                      lambda: folder):
                code = self.daemon.main([])
        self.assertEqual(code, 0)
        self.assertEqual(state["stalls"], 2)
        self.assertEqual(state["restarts"], 1,
                         "one stall waits; the second restarts the game")

    def test_a_single_stall_after_a_clean_exit_does_not_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            stop = os.path.join(folder, "vanta.stop")
            outcomes = iter(("stalled", "exited", "stalled"))
            state = {"runs": 0, "restarts": 0}

            def run_live(*args, **kwargs):
                state["runs"] += 1
                return next(outcomes), 0

            def restart_game():
                state["restarts"] += 1
                return True

            def sleep(_seconds):
                if state["runs"] >= 3:
                    open(stop, "w", encoding="utf-8").close()

            with mock.patch.object(self.daemon, "ensure_mumu",
                                   lambda: True), \
                    mock.patch.object(self.daemon, "ensure_game",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "recover_screen",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "run_live", run_live), \
                    mock.patch.object(self.daemon, "restart_game",
                                      restart_game), \
                    mock.patch.object(self.daemon, "live_command",
                                      lambda *a, **k: ["live"]), \
                    mock.patch.object(self.daemon, "_load_settings",
                                      lambda: {}), \
                    mock.patch.object(self.daemon, "start_guard"), \
                    mock.patch.object(self.daemon, "stop_stale_live"), \
                    mock.patch.object(self.daemon, "log"), \
                    mock.patch.object(self.daemon.time, "sleep", sleep), \
                    mock.patch.object(self.daemon, "STOP_FILE", stop), \
                    mock.patch.object(self.daemon, "_logs_folder",
                                      lambda: folder):
                code = self.daemon.main([])
        self.assertEqual(code, 0)
        self.assertEqual(state["runs"], 3)
        self.assertEqual(state["restarts"], 0,
                         "a clean exit resets the stall streak")

    def test_a_dialog_that_never_closes_restarts_the_game(self):
        frame = dialog_frame()
        calls = []
        restarted = []

        def fake_run(command, timeout=30):
            calls.append(list(command))
            return 0, ""

        with mock.patch.object(self.daemon, "screen", lambda: frame), \
                mock.patch.object(self.daemon, "run", fake_run), \
                mock.patch.object(self.daemon.time, "sleep",
                                  lambda _seconds: None), \
                mock.patch.object(self.daemon, "restart_game",
                                  lambda: restarted.append(True) or True), \
                mock.patch.object(self.daemon, "log"):
            ok = self.daemon.recover_screen()
        self.assertTrue(ok)
        self.assertEqual(len(restarted), 1)
        taps = [command for command in calls
                if "input" in command and "tap" in command]
        self.assertEqual(len(taps), 4)


class DaemonWatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daemon = load_daemon()

    def test_a_stale_status_file_still_stalls(self):
        with tempfile.TemporaryDirectory() as folder:
            status = os.path.join(folder, "farm-status.jsonl")
            with open(status, "w", encoding="utf-8") as handle:
                handle.write('{"event":"status"}\n')
            ticks = iter(range(0, 1000, 10))
            process = FakeProcess([None])
            outcome, _code = self.daemon.watch_live(
                process, status, 30.0, stop_path="",
                clock=lambda: float(next(ticks)),
                sleep=lambda _: None, poll=0.0)
        self.assertEqual(outcome, "stalled")
        self.assertTrue(process.terminated)


if __name__ == "__main__":
    unittest.main()
