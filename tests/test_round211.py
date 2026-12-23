"""0.9.10: win-streak targets, farm hours and the frozen screen restart.

* The farm plan accepts a win-streak target (`bull=w3`): full auto keeps
  the brawler until its current win run reaches the target, then skips it.
* Farm hours keep the night daemon inside a local-time window (22-06,
  23-07, 00-08 or 01-09); off is always on.
* A frozen screen for a full minute restarts Brawl Stars even when the
  game process is alive in front; a good frame resets the timer.
"""
from __future__ import annotations

import contextlib
import gc
import importlib.util
import io
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import farmplan, live, plan_cli, resources, schedule
from vanta.core.farm import FarmCycle, FarmPhase, MatchRecord
from vanta.core.framehealth import FROZEN_RESTART_SECONDS, FrozenScreen
from vanta.core.live import LiveSession, parse_brawler_targets
from vanta.core.streaks import current_win_streak
from vanta.ui import ui_live

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DAEMON = os.path.join(ROOT, "scripts", "farm_daemon.py")


def load_daemon():
    spec = importlib.util.spec_from_file_location(
        "vanta_farm_daemon_round211", DAEMON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def local_time(hour, minute=0, day=23):
    return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))


def fake_app(plan=None, farm_hours=""):
    settings = {"farm_plan": plan or [], "farm_hours": farm_hours}
    return SimpleNamespace(
        _persist=True, mode_id="brawl_ball", session=0, paused=False,
        goals=0, trail=[], snaps=[], view={}, runner=None,
        playstyle_file=os.path.join("playstyles", "universal.pyla"),
        pick=SimpleNamespace(id="shelly", name="Shelly"),
        settings=settings,
    )


class StreakRuleTest(unittest.TestCase):
    def test_streak_cycle_and_damaged_values(self):
        self.assertEqual(farmplan.STREAKS, (0, 2, 3, 5, 10))
        self.assertEqual(farmplan.normalise_streak(3), 3)
        self.assertEqual(farmplan.normalise_streak("10"), 10)
        for bad in (1, 4, -3, None, "many", True, 7):
            self.assertEqual(farmplan.normalise_streak(bad), 0, bad)
        self.assertEqual(farmplan.next_streak(0), 2)
        self.assertEqual(farmplan.next_streak(2), 3)
        self.assertEqual(farmplan.next_streak(3), 5)
        self.assertEqual(farmplan.next_streak(5), 10)
        self.assertEqual(farmplan.next_streak(10), 0)

    def test_current_win_streak_reads_dicts_and_objects(self):
        rows = [
            {"brawler": "bull", "result": "victory"},
            {"brawler": "piper", "result": "victory"},
            {"brawler": "bull", "result": "defeat"},
            {"brawler": "bull", "result": "victory"},
            {"brawler": "bull", "result": "draw"},
            {"brawler": "bull", "result": "unknown"},
            {"brawler": "bull", "result": "victory"},
        ]
        self.assertEqual(current_win_streak(rows, "Bull"), 2)
        self.assertEqual(current_win_streak(rows, "piper"), 1)
        self.assertEqual(current_win_streak(rows, "carl"), 0)
        self.assertEqual(current_win_streak([], "bull"), 0)
        self.assertEqual(current_win_streak(rows, ""), 0)
        objects = [
            MatchRecord(started="", brawler="bull", mode="", result="victory"),
            MatchRecord(started="", brawler="bull", mode="", result="win"),
            MatchRecord(started="", brawler="bull", mode="", result="loss"),
        ]
        self.assertEqual(current_win_streak(objects, "bull"), 0)
        objects.append(
            MatchRecord(started="", brawler="bull", mode="", result="win"))
        self.assertEqual(current_win_streak(objects, "bull"), 1)


class FarmPlanStreakTest(unittest.TestCase):
    def test_plan_keeps_streak_rows_and_drops_bad_ones(self):
        plan = farmplan.normalise_plan([
            {"brawler": "Bull", "target": 500},
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "carl", "target": 4, "kind": "streak"},
            {"brawler": "shelly", "target": 100, "kind": "trophies"},
            {"brawler": "piper", "target": 1000},
        ])
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "shelly", "target": 100},
        ])

    def test_text_round_trip_and_summary(self):
        plan = farmplan.parse_plan_text("bull=500, piper=w3")
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 3, "kind": "streak"},
        ])
        self.assertEqual(farmplan.plan_text(plan), "bull=500, piper=w3")
        self.assertEqual(farmplan.parse_plan_text(farmplan.plan_text(plan)),
                         plan)
        self.assertEqual(farmplan.plan_summary(plan),
                         "bull 500  \u00b7  piper w3")
        self.assertEqual(farmplan.parse_plan_text("bull w3"), [
            {"brawler": "bull", "target": 3, "kind": "streak"}])
        self.assertEqual(farmplan.parse_plan_text("piper: w10"), [
            {"brawler": "piper", "target": 10, "kind": "streak"}])

    def test_a_later_row_replaces_the_kind(self):
        plan = farmplan.parse_plan_text("bull=w3, bull=500")
        self.assertEqual(plan, [{"brawler": "bull", "target": 500}])
        plan = farmplan.parse_plan_text("bull=500, bull=w5")
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 5, "kind": "streak"}])

    def test_bad_streaks_are_errors_not_silent_drops(self):
        for text in ("bull=w1", "bull=w4", "bull=w0", "bull=wx", "bull=w"):
            with self.assertRaises(ValueError, msg=text):
                farmplan.parse_plan_text(text)

    def test_kind_set_streak_and_next_streak(self):
        plan = [{"brawler": "bull", "target": 500}]
        self.assertEqual(farmplan.plan_kind(plan, "bull"), "trophies")
        self.assertEqual(farmplan.plan_kind(plan, "piper"), "")
        plan = farmplan.set_streak(plan, "piper", 3)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 3, "kind": "streak"},
        ])
        self.assertEqual(farmplan.plan_kind(plan, "piper"), "streak")
        self.assertEqual(farmplan.next_streak_for(plan, "piper"), 5)
        self.assertEqual(farmplan.next_streak_for(plan, "bull"), 2)
        self.assertEqual(farmplan.next_streak_for(plan, "nobody"), 2)
        plan = farmplan.set_streak(plan, "piper", 10)
        self.assertEqual(farmplan.plan_target(plan, "piper"), 10)
        self.assertEqual(farmplan.set_streak(plan, "piper", 0),
                         [{"brawler": "bull", "target": 500}])
        plan = farmplan.set_target(plan, "piper", 250)
        self.assertEqual(farmplan.plan_kind(plan, "piper"), "trophies")
        self.assertEqual(farmplan.plan_target(plan, "piper"), 250)

    def test_reached_and_next_brawler_read_streaks(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 3, "kind": "streak"}]
        self.assertEqual(farmplan.next_brawler(plan, {"bull": 500}), "piper")
        self.assertEqual(
            farmplan.next_brawler(plan, {"bull": 500}, streaks={"piper": 2}),
            "piper")
        self.assertEqual(
            farmplan.next_brawler(plan, {"bull": 500}, streaks={"piper": 3}),
            None)
        self.assertEqual(
            farmplan.next_brawler(plan, {"bull": 500}, streaks={"piper": 3},
                                  fallback=("shelly",)), "shelly")
        self.assertFalse(farmplan.reached(plan, {"bull": 500}))
        self.assertFalse(farmplan.reached(plan, {"bull": 500},
                                          {"piper": 2}))
        self.assertTrue(farmplan.reached(plan, {"bull": 500},
                                         {"piper": 3}))
        self.assertEqual(farmplan.sort_plan(plan, "target"), [
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "bull", "target": 500},
        ])


class FarmCycleStreakTest(unittest.TestCase):
    def make(self, targets=None, streaks=None, brawlers=("bull", "piper", "carl")):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        actions = SimpleNamespace(choose_brawler=lambda *a, **k: True)
        auto = FarmCycle(actions, brawlers=brawlers,
                         targets=targets, streaks=streaks, root=tmp.name,
                         clock=lambda: 0.0, mode="Brawl Ball")
        return auto

    def add(self, auto, brawler, result):
        auto.ledger.rows.append(MatchRecord(
            started="", brawler=brawler, mode="", result=result))

    def test_streaks_are_cleaned_and_win_over_trophies(self):
        auto = self.make(targets={"bull": 500, "piper": 1000},
                         streaks={"Bull": 3, "piper": 4, "carl": "5",
                                  "nobody": 2})
        self.assertEqual(auto.streaks, {"bull": 3, "carl": 5})
        self.assertEqual(auto.targets, {"piper": 1000})
        self.assertEqual(auto.summary()["streaks"], {"bull": 3, "carl": 5})

    def test_pick_skips_a_brawler_after_its_win_run(self):
        auto = self.make(streaks={"bull": 3, "carl": 2},
                         brawlers=("bull", "carl"))
        self.assertEqual(auto._pick_name(), "bull")
        self.add(auto, "bull", "victory")
        self.add(auto, "bull", "victory")
        self.assertEqual(auto._pick_name(), "bull")
        self.add(auto, "bull", "victory")
        self.assertEqual(auto._pick_name(), "carl")
        self.add(auto, "bull", "defeat")
        self.assertEqual(auto._pick_name(), "bull")
        self.add(auto, "carl", "win")
        self.add(auto, "carl", "win")
        self.assertEqual(auto._pick_name(), "bull")

    def test_a_finished_streak_plan_stops_without_a_retry(self):
        auto = self.make(streaks={"bull": 2, "piper": 2, "carl": 2})
        for name in ("bull", "piper", "carl"):
            self.add(auto, name, "victory")
            self.add(auto, name, "victory")
        self.assertIsNone(auto._pick_name())
        auto._plan_done(10.0)
        self.assertTrue(auto.done)
        self.assertFalse(auto.policy.retry_failures)
        self.assertIn("plan done", auto.stop_reason)
        self.assertEqual(auto.phase, FarmPhase.ERROR)


class LiveTargetsTest(unittest.TestCase):
    def known(self, name):
        return name in ("bull", "piper", "carl")

    def test_targets_and_streaks_parse_together(self):
        targets, streaks, wins, matches = parse_brawler_targets(
            "bull=500, piper=w3, carl=w10", self.known)
        self.assertEqual(targets, {"bull": 500})
        self.assertEqual(streaks, {"piper": 3, "carl": 10})
        self.assertEqual(wins, {})
        self.assertEqual(matches, {})
        targets, streaks, wins, matches = parse_brawler_targets(
            "bull=w3, bull=500", self.known)
        self.assertEqual(targets, {"bull": 500})
        self.assertEqual(streaks, {})
        self.assertEqual(wins, {})
        self.assertEqual(matches, {})
        targets, streaks, wins, matches = parse_brawler_targets(
            "bull=500, bull=w2", self.known)
        self.assertEqual(targets, {})
        self.assertEqual(streaks, {"bull": 2})
        self.assertEqual(wins, {})
        self.assertEqual(matches, {})

    def test_bad_and_unknown_targets_raise(self):
        with self.assertRaises(ValueError) as ctx:
            parse_brawler_targets("bull=w4", self.known)
        self.assertEqual(str(ctx.exception), "bad brawler target: bull=w4")
        with self.assertRaises(ValueError) as ctx:
            parse_brawler_targets("nobody=w3", self.known)
        self.assertEqual(str(ctx.exception),
                         "unknown brawler target: nobody=w3")

    def test_the_cli_refuses_a_bad_streak_before_capture(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = live.main(["--shot", "x.png", "--brawlers", "bull",
                              "--brawler-targets", "bull=w4"])
        self.assertEqual(code, 6)
        self.assertIn("bad brawler target: bull=w4", out.getvalue())

    def test_the_window_command_carries_streak_targets(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 3, "kind": "streak"}]
        command = ui_live.live_command(fake_app(plan))
        self.assertEqual(command[command.index("--brawler-targets") + 1],
                         "bull=500,piper=w3")

    def test_the_daemon_command_carries_streak_targets(self):
        daemon = load_daemon()
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 3, "kind": "streak"}]
        command = daemon.live_command({"farm_plan": plan})
        self.assertEqual(command[command.index("--brawler-targets") + 1],
                         "bull=500,piper=w3")


class PlanCliStreakTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "settings.json")
        self.env = mock.patch.dict(os.environ, {"VANTA_CONFIG": self.config})
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = plan_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_set_show_and_remove_a_streak_row(self):
        code, out, err = self.run_cli(["--set", "bull=w3, piper=500"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "farm plan: bull w3, piper 500")
        self.assertEqual(resources.load_settings()["farm_plan"], [
            {"brawler": "bull", "target": 3, "kind": "streak"},
            {"brawler": "piper", "target": 500},
        ])
        code, out, _err = self.run_cli(["--remove", "bull"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "farm plan: piper 500")
        code, out, _err = self.run_cli(["--set", "bull=w4"])
        self.assertEqual(code, 2)
        self.assertIn("bad streak", out + _err)

    def test_export_and_import_keep_the_streak(self):
        path = os.path.join(self.tmp.name, "plan.txt")
        self.assertEqual(self.run_cli(["--set", "bull=w3"])[0], 0)
        self.assertEqual(self.run_cli(["--export", path])[0], 0)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), "bull=w3")
        self.assertEqual(self.run_cli(["--clear"])[0], 0)
        self.assertEqual(self.run_cli(["--import", path])[0], 0)
        self.assertEqual(resources.load_settings()["farm_plan"], [
            {"brawler": "bull", "target": 3, "kind": "streak"}])


class ScheduleRuleTest(unittest.TestCase):
    def test_windows_and_cycle(self):
        self.assertEqual(schedule.WINDOWS,
                         ("", "22-06", "23-07", "00-08", "01-09"))
        self.assertEqual(schedule.normalise_hours("22-06"), "22-06")
        self.assertEqual(schedule.normalise_hours("22:00-06:00"), "22-06")
        self.assertEqual(schedule.normalise_hours("0-8"), "00-08")
        for bad in ("", "off", "none", "0", "22-22", "25-06", "bad",
                    "22", None, 22):
            self.assertEqual(schedule.normalise_hours(bad), "", bad)
        self.assertEqual(schedule.next_hours(""), "22-06")
        self.assertEqual(schedule.next_hours("22-06"), "23-07")
        self.assertEqual(schedule.next_hours("23-07"), "00-08")
        self.assertEqual(schedule.next_hours("00-08"), "01-09")
        self.assertEqual(schedule.next_hours("01-09"), "")
        self.assertEqual(schedule.next_hours("bad"), "22-06")

    def test_in_window_wraps_midnight(self):
        self.assertTrue(schedule.in_window(local_time(23), "22-06"))
        self.assertTrue(schedule.in_window(local_time(0), "22-06"))
        self.assertTrue(schedule.in_window(local_time(5, 59), "22-06"))
        self.assertFalse(schedule.in_window(local_time(6), "22-06"))
        self.assertFalse(schedule.in_window(local_time(12), "22-06"))
        self.assertFalse(schedule.in_window(local_time(21, 59), "22-06"))
        self.assertTrue(schedule.in_window(local_time(0), "00-08"))
        self.assertFalse(schedule.in_window(local_time(8), "00-08"))
        self.assertTrue(schedule.in_window(local_time(12), ""))

    def test_next_start_end_and_seconds_left(self):
        noon = local_time(12)
        self.assertIsNone(schedule.next_start(noon, ""))
        self.assertIsNone(schedule.next_start(local_time(23), "22-06"))
        start = schedule.next_start(noon, "22-06")
        self.assertAlmostEqual(start - noon, 10 * 3600, delta=1)
        self.assertAlmostEqual(schedule.seconds_left(local_time(23), "22-06"),
                               7 * 3600, delta=1)
        self.assertAlmostEqual(schedule.seconds_left(local_time(1), "22-06"),
                               5 * 3600, delta=1)
        self.assertEqual(schedule.seconds_left(noon, "22-06"), 0.0)
        self.assertEqual(schedule.seconds_left(noon, ""), 0.0)
        self.assertIsNone(schedule.window_end(noon, ""))
        self.assertEqual(schedule.parse_hours("22-06"), (22, 6))
        self.assertIsNone(schedule.parse_hours(""))


class SettingsHoursTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_farm_hours_defaults_off_and_round_trips(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["farm_hours"], "")
        self.assertEqual(resources.load_settings()["farm_hours"], "")
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     farm_hours="22-06"))
        self.assertEqual(resources.load_settings()["farm_hours"], "22-06")
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     farm_hours="bad"))
        self.assertEqual(resources.load_settings()["farm_hours"], "")
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"farm_hours": "23:00-07:00"}')
        self.assertEqual(resources.load_settings()["farm_hours"], "23-07")
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"farm_hours": "22-22"}')
        self.assertEqual(resources.load_settings()["farm_hours"], "")

    def test_a_streak_plan_round_trips(self):
        plan = [{"brawler": "bull", "target": 3, "kind": "streak"},
                {"brawler": "piper", "target": 500}]
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     farm_plan=plan))
        self.assertEqual(resources.load_settings()["farm_plan"], plan)


class DaemonWindowTest(unittest.TestCase):
    def setUp(self):
        self.daemon = load_daemon()

    def test_off_and_inside_the_window_start_at_once(self):
        sleeps = []
        logs = []
        self.assertTrue(self.daemon.wait_for_window(
            {"farm_hours": ""}, None, clock=lambda: local_time(12),
            sleep=sleeps.append, log=logs.append))
        self.assertTrue(self.daemon.wait_for_window(
            {"farm_hours": "22-06"}, None, clock=lambda: local_time(23),
            sleep=sleeps.append, log=logs.append))
        self.assertEqual(sleeps, [])
        self.assertEqual(logs, [])

    def test_outside_the_window_waits_in_short_chunks(self):
        now = [local_time(12)]
        sleeps = []
        logs = []

        def clock():
            return now[0]

        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds

        self.assertTrue(self.daemon.wait_for_window(
            {"farm_hours": "22-06"}, None, clock=clock, sleep=sleep,
            log=logs.append))
        self.assertAlmostEqual(now[0] - local_time(12), 10 * 3600, delta=1)
        self.assertTrue(all(0 < value <= 60 for value in sleeps))
        self.assertIn("outside farm hours 22-06", logs[0])
        self.assertIn("farm hours 22-06 open", logs[-1])

    def test_the_stop_file_ends_the_wait(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        stop = os.path.join(tmp.name, "vanta.stop")
        with open(stop, "w", encoding="utf-8") as handle:
            handle.write("stop")
        sleeps = []
        self.assertFalse(self.daemon.wait_for_window(
            {"farm_hours": "22-06"}, stop, clock=lambda: local_time(12),
            sleep=sleeps.append, log=lambda line: None))
        self.assertEqual(sleeps, [])

    def test_once_outside_the_window_does_nothing(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        logs = []
        with mock.patch.object(self.daemon, "_load_settings",
                               return_value={"farm_hours": "22-06"}), \
                mock.patch.object(self.daemon, "log", logs.append), \
                mock.patch.object(self.daemon, "STOP_FILE",
                                  os.path.join(tmp.name, "none.stop")), \
                mock.patch.object(self.daemon.time, "time",
                                  return_value=local_time(12)):
            code = self.daemon.main(["--once"])
        self.assertEqual(code, 0)
        self.assertTrue(any("outside farm hours" in line for line in logs))

    def test_live_command_seconds_default_and_floor(self):
        self.assertEqual(
            self.daemon.live_command()[
                self.daemon.live_command().index("--live") + 1], "7200")
        command = self.daemon.live_command(seconds=120)
        self.assertEqual(command[command.index("--live") + 1], "120")
        command = self.daemon.live_command(seconds=10)
        self.assertEqual(command[command.index("--live") + 1], "60")


class FrozenScreenTest(unittest.TestCase):
    def test_a_full_minute_of_frozen_frames_restarts(self):
        self.assertEqual(FROZEN_RESTART_SECONDS, 60.0)
        frozen = FrozenScreen()
        self.assertFalse(frozen.note("frozen", 0.0))
        self.assertFalse(frozen.note("frozen", 59.9))
        self.assertTrue(frozen.note("frozen", 60.0))
        frozen.reset()
        self.assertFalse(frozen.note("frozen", 100.0))
        self.assertFalse(frozen.note("frozen", 159.0))
        self.assertTrue(frozen.note("frozen", 160.0))

    def test_any_other_reason_resets_the_timer(self):
        frozen = FrozenScreen()
        self.assertFalse(frozen.note("frozen", 0.0))
        self.assertFalse(frozen.note("black", 30.0))
        self.assertFalse(frozen.note("frozen", 31.0))
        self.assertFalse(frozen.note("frozen", 90.0))
        self.assertTrue(frozen.note("frozen", 91.0))
        self.assertFalse(frozen.note("", 200.0))
        self.assertFalse(frozen.note(None, 201.0))
        self.assertFalse(frozen.note("frozen", 202.0))

    def test_a_custom_threshold(self):
        frozen = FrozenScreen(seconds=5)
        self.assertFalse(frozen.note("frozen", 0.0))
        self.assertTrue(frozen.note("frozen", 5.0))

    def test_a_good_frame_calls_the_hook(self):
        calls = []
        session = LiveSession(
            None, None, SimpleNamespace(capture=lambda: object()),
            on_good_frame=lambda: calls.append(1))
        frame, bad = session._capture_step_frame()
        self.assertIsNotNone(frame)
        self.assertIsNone(bad)
        self.assertEqual(calls, [1])

    def test_a_bad_frame_does_not_call_the_hook(self):
        calls = []

        class Guard:
            def check(self, frame):
                return "frozen"

            def reset(self):
                pass

        session = LiveSession(
            None, None, SimpleNamespace(capture=lambda: object()),
            frame_guard=Guard(), on_good_frame=lambda: calls.append(1))
        with mock.patch.object(live.time, "sleep", lambda seconds: None):
            _frame, bad = session._capture_step_frame()
        self.assertEqual(bad, "frozen")
        self.assertEqual(calls, [])

    def test_the_live_route_wires_the_frozen_restart(self):
        with open(os.path.join(ROOT, "vanta", "core", "live.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("frozen = FrozenScreen()", source)
        self.assertIn("on_good_frame = frozen.reset", source)
        self.assertIn("reload_restart", source)
        self.assertIn('"am", "force-stop", PACKAGE', source)
        self.assertIn("on_good_frame=on_good_frame", source)


class WindowTest(unittest.TestCase):
    def setUp(self):
        if tk is None:
            raise unittest.SkipTest("Tk is unavailable")
        self.addCleanup(gc.collect)
        try:
            probe = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        probe.withdraw()
        probe.destroy()
        del probe
        gc.collect()
        from vanta.ui import app as ui
        self.ui = ui
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _app(self):
        app = self.ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        return app

    def test_settings_farm_hours_row_cycles_and_saves(self):
        app = self._app()
        page = app.pages["settings"]
        self.assertEqual(page.farm_button.text, "always on")
        page.farm_button.invoke()
        self.assertEqual(app.settings["farm_hours"], "22-06")
        self.assertEqual(page.farm_button.text, "22:00-06:00")
        page.farm_button.invoke()
        self.assertEqual(app.settings["farm_hours"], "23-07")
        self.assertEqual(page.farm_button.text, "23:00-07:00")
        for _ in range(3):
            page.farm_button.invoke()
        self.assertEqual(app.settings["farm_hours"], "")
        self.assertEqual(page.farm_button.text, "always on")
        self.assertIn(page.farm_row, page._all_rows)
        self.assertNotIn(page.farm_row, page._simple_rows)

    def test_brawlers_page_cycles_the_streak_target(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        pick = app.pick.id
        self.assertEqual(page.streak_btn.text, "streak off")
        page.streak_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": pick, "target": 2, "kind": "streak"}])
        self.assertEqual(page.streak_btn.text, "streak 2")
        self.assertEqual(page.plan_btn.text, "plan off")
        self.assertIn("w2", page.note.cget("text"))
        page.streak_btn.invoke()
        self.assertEqual(page.streak_btn.text, "streak 3")
        for _ in range(3):
            page.streak_btn.invoke()
        self.assertEqual(page.streak_btn.text, "streak off")
        self.assertEqual(app.settings["farm_plan"], [])
        page.streak_btn.invoke()
        page.plan_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": pick, "target": 100}])
        self.assertEqual(page.plan_btn.text, "plan 100")
        self.assertEqual(page.streak_btn.text, "streak off")

    def test_the_plan_note_uses_display_names(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        text = page._plan_text([
            {"brawler": "bull", "target": 3, "kind": "streak"},
            {"brawler": "piper", "target": 500},
        ])
        self.assertEqual(text, "Bull w3  \u00b7  Piper 500")


if __name__ == "__main__":
    unittest.main()
