"""0.9.6: connection dialogs, the daemon's farm plan and a stuck-loop watchdog.

The night farm stopped on a connection dialog: ScreenVision read the dark
panel with its wide Try again button as UNKNOWN, and the old tap point was
the Idle Disconnect's RELOAD label.  The daemon also hard-coded bull,brock
instead of the saved farm plan and waited forever on a frozen live loop.
This round names the connection dialog, retries its measured button with a
growing wait, makes the daemon follow the saved plan and targets, and
restarts a live loop whose status file stops changing.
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
from vanta.core.fullauto import Screen, ScreenObservation, ScreenVision

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DAEMON = os.path.join(ROOT, "scripts", "farm_daemon.py")
FRAME = np.zeros((180, 320, 3), dtype=np.uint8)
IDLE_720 = os.path.join(ROOT, "assets", "ui", "screen_idle_720.png")
LOBBY_720 = os.path.join(ROOT, "assets", "ui", "screen_lobby_720.png")
RESULT_720 = os.path.join(ROOT, "assets", "ui", "result_proceed_720.png")
MATCH_FRAME = os.path.join(ROOT, "docs", "calibration", "mumu-default.webp")


def load_daemon():
    spec = importlib.util.spec_from_file_location(
        "vanta_farm_daemon_round207", DAEMON)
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


def connection_frame(width=640, height=360, button=(235, 235, 235)):
    """A dark connection panel with a title and a wide bottom button."""
    frame = blank(width, height, (30, 26, 36))
    rect(frame, 0.28, 0.30, 0.72, 0.94, (28, 26, 34))
    for index in range(5):
        rect(frame, 0.36 + 0.05 * index, 0.40,
             0.39 + 0.05 * index, 0.44, (235, 235, 235))
    rect(frame, 0.36, 0.86, 0.65, 0.94, button)
    return frame


def progress_frame():
    """A dark connecting screen with a thin progress bar, not a button."""
    frame = blank()
    rect(frame, 0.28, 0.30, 0.72, 0.94, (28, 26, 34))
    rect(frame, 0.39, 0.905, 0.61, 0.925, (40, 220, 90))
    return frame


class ConnectionDialogTest(unittest.TestCase):
    def setUp(self):
        self.vision = ScreenVision()

    def test_a_connection_dialog_is_named_with_its_bottom_button(self):
        for size in ((640, 360), (1280, 720)):
            with self.subTest(size=size):
                got = self.vision.read(connection_frame(*size))
                self.assertEqual(got.screen, Screen.DISCONNECT, got.signals)
                self.assertEqual(got.signals.get("dialog_kind"), "connection")
                self.assertIsNotNone(got.action)
                self.assertAlmostEqual(got.action[0], 0.50, delta=0.05)
                self.assertAlmostEqual(got.action[1], 0.90, delta=0.05)
                self.assertIn("dialog_button", got.signals)

    def test_a_light_blue_button_is_the_same_dialog(self):
        got = self.vision.read(connection_frame(button=(230, 170, 50)))
        self.assertEqual(got.screen, Screen.DISCONNECT, got.signals)
        self.assertEqual(got.signals.get("dialog_kind"), "connection")
        self.assertAlmostEqual(got.action[1], 0.90, delta=0.05)

    def test_a_thin_progress_bar_is_not_a_button(self):
        got = self.vision.read(progress_frame())
        self.assertNotEqual(got.signals.get("dialog_kind"), "connection")

    def test_the_drawn_lobby_stays_a_lobby(self):
        got = self.vision.read(lobby_frame())
        self.assertEqual(got.screen, Screen.LOBBY, got.signals)

    def test_the_drawn_idle_dialog_is_not_a_connection_dialog(self):
        got = self.vision.read(disconnect_frame())
        self.assertEqual(got.screen, Screen.DISCONNECT, got.signals)
        self.assertNotEqual(got.signals.get("dialog_kind"), "connection")

    def test_real_captures_keep_their_own_labels(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("needs opencv")
        cases = ((IDLE_720, Screen.DISCONNECT, "idle"),
                 (LOBBY_720, Screen.LOBBY, None),
                 (RESULT_720, Screen.RESULT, None),
                 (MATCH_FRAME, Screen.MATCH, None))
        for path, screen, kind in cases:
            if not os.path.exists(path):
                continue
            with self.subTest(path=os.path.basename(path)):
                image = cv2.imread(path)
                self.assertIsNotNone(image)
                got = self.vision.read(image)
                self.assertEqual(got.screen, screen, got.signals)
                self.assertEqual(got.signals.get("dialog_kind"), kind)

    def test_the_real_idle_dialog_keeps_its_reload_point(self):
        if not os.path.exists(IDLE_720):
            self.skipTest("missing the real idle capture")
        import cv2
        got = self.vision.read(cv2.imread(IDLE_720))
        self.assertIsNotNone(got.action)
        self.assertAlmostEqual(got.action[0], 0.30, delta=0.05)
        self.assertAlmostEqual(got.action[1], 0.60, delta=0.05)
        self.assertNotIn("dialog_button", got.signals)


class FarmConnectionTest(unittest.TestCase):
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

    def feed(self, cycle, vision, screen, now, kind=None):
        signals = {"dialog_kind": kind} if kind else {}
        vision.next = ScreenObservation(
            screen, 1.0, screen == Screen.MATCH, signals)
        return cycle.observe(FRAME, now=now)

    def events(self, cycle, name):
        return [event for event in cycle.events
                if event.get("event") == name]

    def test_a_connection_dialog_taps_the_measured_button(self):
        cycle, actions, vision = self.make()
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 2, "connection")
        self.assertEqual(cycle.state.value, "stuck")
        self.assertEqual(cycle.phase, FarmPhase.RECOVER)
        self.assertEqual(actions.calls[-1], "dismiss_dialog")
        self.assertEqual(cycle.connection_reloads, 1)
        reloads = self.events(cycle, "connection_reload")
        self.assertEqual(reloads[-1]["count"], 1)
        self.assertEqual(reloads[-1]["delay"], 2.0)

    def test_the_connection_retry_waits_before_the_next_tap(self):
        cycle, actions, vision = self.make()
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 2, "connection")
        self.feed(cycle, vision, Screen.DISCONNECT, 4.0, "connection")
        self.assertEqual(cycle.connection_reloads, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 5.0, "connection")
        self.assertEqual(cycle.connection_reloads, 2)
        self.feed(cycle, vision, Screen.DISCONNECT, 8.0, "connection")
        self.assertEqual(cycle.connection_reloads, 2)
        self.feed(cycle, vision, Screen.DISCONNECT, 9.0, "connection")
        self.assertEqual(cycle.connection_reloads, 3)
        self.assertEqual(
            [event["delay"] for event in self.events(
                cycle, "connection_reload")],
            [2.0, 4.0, 8.0])

    def test_a_connection_dialog_that_clears_resets_its_counters(self):
        cycle, actions, vision = self.make()
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 2, "connection")
        self.feed(cycle, vision, Screen.LOBBY, 3)
        self.assertEqual(cycle.phase, FarmPhase.LOBBY)
        self.assertEqual(cycle.connection_reloads, 0)
        self.assertEqual(cycle.connection_restarts, 0)
        self.assertIsNone(cycle._connection_next_at)
        self.assertEqual(cycle.disconnect_resolved, 1)

    def test_a_connection_dialog_restarts_after_its_tap_budget(self):
        cycle, actions, vision = self.make(
            max_connection_dismissals=2, connection_backoff=(1.0, 1.0),
            confirm_timeout=1.0)
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 2, "connection")
        self.feed(cycle, vision, Screen.DISCONNECT, 5.1, "connection")
        self.assertEqual(cycle.connection_reloads, 2)
        self.feed(cycle, vision, Screen.DISCONNECT, 8.2, "connection")
        self.assertIn("restart_app", actions.calls)
        self.assertEqual(cycle.connection_restarts, 1)
        self.assertEqual(cycle.connection_reloads, 0)
        self.assertEqual(cycle._restart_wait, 8.2)

    def test_a_connection_dialog_after_a_restart_is_answered(self):
        cycle, actions, vision = self.make(
            max_connection_dismissals=2, connection_backoff=(1.0, 1.0),
            confirm_timeout=1.0)
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 2, "connection")
        self.feed(cycle, vision, Screen.DISCONNECT, 5.1, "connection")
        self.feed(cycle, vision, Screen.DISCONNECT, 8.2, "connection")
        self.assertIn("restart_app", actions.calls)
        self.feed(cycle, vision, Screen.DISCONNECT, 10.0, "connection")
        self.assertIsNone(cycle._restart_wait)
        self.assertEqual(cycle.connection_reloads, 1)
        self.assertEqual(actions.calls[-1], "dismiss_dialog")

    def test_a_connection_dialog_stops_after_the_restart_budget(self):
        cycle, actions, vision = self.make(
            max_connection_dismissals=1, max_connection_restarts=1,
            connection_backoff=(1.0,), confirm_timeout=1.0)
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        for now in (2.0, 5.1, 8.2, 11.3, 14.4, 17.5, 20.6):
            self.feed(cycle, vision, Screen.DISCONNECT, now, "connection")
            if cycle.done:
                break
        self.assertTrue(cycle.done)
        self.assertIn("connection dialog did not clear", cycle.stop_reason)
        self.assertEqual(cycle.connection_restarts, 1)
        stops = self.events(cycle, "stop")
        self.assertEqual(stops[-1]["failure_state"], "disconnect")

    def test_the_connection_path_does_not_spend_the_idle_budget(self):
        cycle, actions, vision = self.make(max_disconnect_dismissals=1)
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 2, "connection")
        self.assertFalse(cycle.done)
        self.assertEqual(cycle.recovery_cases.get("disconnect"), None)
        self.assertNotIn("restart_app", actions.calls)

    def test_an_idle_dialog_keeps_the_old_path_and_counters(self):
        cycle, actions, vision = self.make()
        self.feed(cycle, vision, Screen.LOBBY, 0)
        self.feed(cycle, vision, Screen.MATCH, 1)
        self.feed(cycle, vision, Screen.DISCONNECT, 2)
        self.feed(cycle, vision, Screen.DISCONNECT, 5.1)
        self.feed(cycle, vision, Screen.DISCONNECT, 8.2)
        self.feed(cycle, vision, Screen.DISCONNECT, 11.3)
        self.assertIn("restart_app", actions.calls)
        self.assertEqual(cycle.disconnect_restarts, 1)
        self.assertEqual(cycle.connection_reloads, 0)
        self.assertEqual(cycle.connection_restarts, 0)


class FakeProcess:
    def __init__(self, codes=None):
        self.codes = list(codes if codes is not None else [None, 0])
        self.terminated = False
        self.killed = False
        self.waits = 0

    def poll(self):
        if len(self.codes) > 1:
            return self.codes.pop(0)
        return self.codes[0]

    def terminate(self):
        self.terminated = True
        self.codes = [0]

    def wait(self, timeout=None):
        self.waits += 1
        return 0

    def kill(self):
        self.killed = True


class StubbornProcess(FakeProcess):
    def __init__(self, codes=None):
        super().__init__(codes)

    def wait(self, timeout=None):
        self.waits += 1
        if self.waits == 1:
            raise TimeoutError("still running")
        return 0


class DaemonPlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daemon = load_daemon()

    def value(self, command, flag):
        return command[command.index(flag) + 1]

    def test_the_daemon_follows_the_saved_farm_plan(self):
        plan = [{"brawler": "shelly", "target": 500},
                {"brawler": "piper", "target": 1000}]
        command = self.daemon.live_command(
            {"farm_plan": plan, "playstyle": "universal.pyla"})
        self.assertEqual(self.value(command, "--brawler"), "shelly")
        self.assertEqual(self.value(command, "--brawlers"), "shelly,piper")
        self.assertEqual(self.value(command, "--brawler-targets"),
                         "shelly=500,piper=1000")
        self.assertTrue(
            self.value(command, "--playstyle").endswith("universal.pyla"))

    def test_without_settings_the_old_defaults_stay(self):
        command = self.daemon.live_command()
        self.assertEqual(self.value(command, "--brawler"), "bull")
        self.assertEqual(self.value(command, "--brawlers"), "bull,brock")
        self.assertEqual(self.value(command, "--playstyle"), "universal")
        self.assertNotIn("--brawler-targets", command)
        self.assertNotIn("--ui-status", command)

    def test_an_empty_or_damaged_plan_falls_back(self):
        for plan in ([], "bull", [{"brawler": "bull", "target": 300}]):
            with self.subTest(plan=plan):
                command = self.daemon.live_command({"farm_plan": plan})
                self.assertEqual(self.value(command, "--brawlers"),
                                 "bull,brock")
                self.assertNotIn("--brawler-targets", command)

    def test_the_status_path_reaches_the_live_route(self):
        command = self.daemon.live_command(
            {}, status_path="C:/tmp/farm-status.jsonl")
        self.assertEqual(self.value(command, "--ui-status"),
                         "C:/tmp/farm-status.jsonl")

    def test_a_custom_playstyle_resolves_to_its_file(self):
        command = self.daemon.live_command({"playstyle": "universal.pyla"})
        self.assertTrue(os.path.isabs(self.value(command, "--playstyle")))
        self.assertTrue(
            self.value(command, "--playstyle").endswith("universal.pyla"))


class DaemonWatchdogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daemon = load_daemon()

    def status_file(self, folder):
        path = os.path.join(folder, "farm-status.jsonl")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('{"event":"status"}\n')
        return path

    def test_a_finished_child_returns_its_code(self):
        process = FakeProcess([None, 0])
        outcome, code = self.daemon.watch_live(
            process, "missing", 30.0, stop_path="",
            clock=lambda: 0.0, sleep=lambda _: None, poll=0.0)
        self.assertEqual((outcome, code), ("exited", 0))
        self.assertFalse(process.terminated)

    def test_a_stale_status_file_restarts_the_child(self):
        with tempfile.TemporaryDirectory() as folder:
            status = self.status_file(folder)
            ticks = iter(range(0, 1000, 10))
            process = FakeProcess([None])
            outcome, _code = self.daemon.watch_live(
                process, status, 30.0, stop_path="",
                clock=lambda: float(next(ticks)),
                sleep=lambda _: None, poll=0.0)
        self.assertEqual(outcome, "stalled")
        self.assertTrue(process.terminated)

    def test_a_fresh_status_file_keeps_the_child_alive(self):
        with tempfile.TemporaryDirectory() as folder:
            status = self.status_file(folder)
            ticks = iter(range(0, 1000, 10))
            counter = [0]

            def sleep(_seconds):
                counter[0] += 1
                os.utime(status, (1000 + counter[0], 1000 + counter[0]))

            process = FakeProcess([None, None, None, 5])
            outcome, code = self.daemon.watch_live(
                process, status, 30.0, stop_path="",
                clock=lambda: float(next(ticks)),
                sleep=sleep, poll=0.0)
        self.assertEqual((outcome, code), ("exited", 5))
        self.assertFalse(process.terminated)

    def test_the_stop_file_stops_the_child(self):
        with tempfile.TemporaryDirectory() as folder:
            status = self.status_file(folder)
            stop = os.path.join(folder, "vanta.stop")
            open(stop, "w", encoding="utf-8").close()
            process = FakeProcess([None])
            outcome, _code = self.daemon.watch_live(
                process, status, 30.0, stop_path=stop,
                clock=lambda: 0.0, sleep=lambda _: None, poll=0.0)
        self.assertEqual(outcome, "stopped")
        self.assertTrue(process.terminated)

    def test_a_stuck_child_is_killed_when_terminate_does_not_work(self):
        with tempfile.TemporaryDirectory() as folder:
            status = self.status_file(folder)
            ticks = iter(range(0, 1000, 10))
            process = StubbornProcess([None])
            outcome, _code = self.daemon.watch_live(
                process, status, 30.0, stop_path="",
                clock=lambda: float(next(ticks)),
                sleep=lambda _: None, poll=0.0)
        self.assertEqual(outcome, "stalled")
        self.assertTrue(process.killed)


class DaemonRecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daemon = load_daemon()

    def run_cases(self, responses, args=()):
        commands = []

        def fake_run(command, timeout=30):
            commands.append(command)
            for match, answer in responses:
                if match in command:
                    return answer
            return 0, ""

        patches = [mock.patch.object(self.daemon, "run", fake_run),
                   mock.patch.object(self.daemon, "log"),
                   mock.patch.object(self.daemon.time, "sleep")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return commands

    def test_ensure_game_brings_the_game_back_when_it_is_behind(self):
        commands = self.run_cases([
            ("pidof", (0, "1234\n")),
            ("dumpsys", (0, "mResumedActivity: ActivityRecord{abc u0 "
                            "com.android.launcher3/.Launcher t1}")),
        ])
        self.assertTrue(self.daemon.ensure_game())
        self.assertTrue(any("monkey" in command for command in commands))

    def test_ensure_game_leaves_a_game_in_front_alone(self):
        commands = self.run_cases([
            ("pidof", (0, "1234\n")),
            ("dumpsys", (0, "mResumedActivity: ActivityRecord{abc u0 "
                            "com.supercell.brawlstars/.GameApp t1}")),
        ])
        self.assertTrue(self.daemon.ensure_game())
        self.assertFalse(any("monkey" in command for command in commands))

    def test_ensure_game_starts_a_dead_game(self):
        answers = iter([(1, ""), (0, ""), (0, "1234\n")])

        def fake_run(command, timeout=30):
            if "pidof" in command or "am" in command:
                return next(answers)
            return 0, ""

        with mock.patch.object(self.daemon, "run", fake_run), \
                mock.patch.object(self.daemon, "log"), \
                mock.patch.object(self.daemon.time, "sleep"):
            self.assertTrue(self.daemon.ensure_game())

    def test_recover_screen_taps_the_connection_button(self):
        frames = [connection_frame(), lobby_frame()]
        commands = []

        def fake_run(command, timeout=30):
            commands.append(command)
            return 0, ""

        with mock.patch.object(self.daemon, "screen",
                               lambda: frames.pop(0) if frames else None), \
                mock.patch.object(self.daemon, "run", fake_run), \
                mock.patch.object(self.daemon, "log"), \
                mock.patch.object(self.daemon.time, "sleep"):
            self.assertTrue(self.daemon.recover_screen())
        taps = [command for command in commands
                if "tap" in command and "input" in command]
        self.assertEqual(len(taps), 1)
        index = taps[0].index("tap")
        x, y = int(taps[0][index + 1]), int(taps[0][index + 2])
        self.assertTrue(300 <= x <= 340, taps[0])
        self.assertTrue(300 <= y <= 340, taps[0])

    def test_recover_screen_restarts_after_the_connection_taps(self):
        commands = []

        def fake_run(command, timeout=30):
            commands.append(command)
            return 0, ""

        with mock.patch.object(self.daemon, "screen",
                               lambda: connection_frame()), \
                mock.patch.object(self.daemon, "run", fake_run), \
                mock.patch.object(self.daemon, "log"), \
                mock.patch.object(self.daemon, "ensure_game",
                                  lambda: True), \
                mock.patch.object(self.daemon.time, "sleep"):
            self.assertTrue(self.daemon.recover_screen())
        taps = [command for command in commands
                if "tap" in command and "input" in command]
        self.assertEqual(len(taps), 4)
        self.assertTrue(any("force-stop" in command for command in commands))


if __name__ == "__main__":
    unittest.main()
