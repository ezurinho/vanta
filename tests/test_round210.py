"""0.9.9: the trophy stop guard and farm plan tools.

- A sitting can stop after losing 10, 20, 30 or 50 trophies.  Only matches
  with a real trophy read count; a missing read is skipped, never guessed.
- The farm plan can be sorted by target or name and one brawler removed,
  from `python -m vanta plan` and the Brawlers page.
- The night daemon stops when the live loop finishes a farm plan or spends
  the trophy stop, instead of starting the same run again.
"""
from __future__ import annotations

import contextlib
import gc
import importlib.util
import io
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from tests.test_farm_cycle import FakeActions, FakeOCR, FakeVision, obs
from vanta.core import farmplan, plan_cli, resources
from vanta.core.farm import FarmCycle, MatchRecord
from vanta.core.fullauto import Screen
from vanta.core.resources import load_settings, save_settings
from vanta.core.trophystop import (
    TROPHY_STOPS,
    net_trophies,
    next_stop,
    normalise_stop,
    stop_reached,
)
from vanta.ui import ui_live

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DAEMON = os.path.join(ROOT, "scripts", "farm_daemon.py")


def load_daemon():
    spec = importlib.util.spec_from_file_location(
        "vanta_farm_daemon_round210", DAEMON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def record(delta):
    return MatchRecord(started="2026-12-23 10:00:00", brawler="hank",
                       mode="brawl_ball", panel=True, trophy_delta=delta)


def fake_app(plan=None, trophy_stop=0):
    settings = {"farm_plan": plan or []}
    if trophy_stop:
        settings["trophy_stop"] = trophy_stop
    return SimpleNamespace(
        _persist=True, mode_id="brawl_ball", session=0, paused=False,
        goals=0, trail=[], snaps=[], view={}, runner=None,
        playstyle_file=os.path.join("playstyles", "universal.pyla"),
        pick=SimpleNamespace(id="shelly", name="Shelly"),
        settings=settings,
    )


class TrophyStopRuleTest(unittest.TestCase):
    def test_the_cycle_and_damaged_values(self):
        self.assertEqual(TROPHY_STOPS, (0, 10, 20, 30, 50))
        self.assertEqual(normalise_stop(30), 30)
        self.assertEqual(normalise_stop("50"), 50)
        for bad in (15, -10, None, "many", True, 7):
            self.assertEqual(normalise_stop(bad), 0, bad)
        self.assertEqual(next_stop(0), 10)
        self.assertEqual(next_stop(10), 20)
        self.assertEqual(next_stop(20), 30)
        self.assertEqual(next_stop(30), 50)
        self.assertEqual(next_stop(50), 0)

    def test_only_known_deltas_count(self):
        rows = [
            {"trophy_delta": -5},
            SimpleNamespace(trophy_delta=-10),
            {"trophy_delta": None},
            {"trophy_delta": True},
            {"trophy_delta": "bad"},
            {},
            {"trophy_delta": 3},
        ]
        self.assertEqual(net_trophies(rows), -12)
        self.assertEqual(net_trophies(rows, start=2), 3)
        self.assertIsNone(net_trophies(rows, start=7))
        self.assertIsNone(net_trophies([]))
        self.assertIsNone(net_trophies(None))

    def test_the_stop_is_reached_at_the_cap_only(self):
        self.assertFalse(stop_reached([{"trophy_delta": -19}], 20))
        self.assertTrue(stop_reached([{"trophy_delta": -20}], 20))
        self.assertTrue(stop_reached([{"trophy_delta": -12},
                                      {"trophy_delta": -9}], 20))
        self.assertFalse(stop_reached([{"trophy_delta": -30}], 0))
        self.assertFalse(stop_reached([{"trophy_delta": None}], 20))
        self.assertFalse(stop_reached([{"trophy_delta": 25}], 20))


class TrophyStopFarmTest(unittest.TestCase):
    def make(self, ledger=None, stop=20):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        actions = FakeActions()
        vision = FakeVision()
        cycle = FarmCycle(actions, brawlers=("hank",), vision=vision,
                          root=self.tmp.name, clock=lambda: 0.0,
                          ledger=ledger, trophy_stop=stop)
        cycle.ocr = FakeOCR()
        return cycle, actions, vision

    def test_a_lost_sitting_stops_with_a_clear_reason(self):
        cycle, _actions, vision = self.make()
        cycle.ledger.rows.append(record(-25))
        vision.next = obs(Screen.UNKNOWN)
        cycle.observe(object(), now=1.0)
        self.assertTrue(cycle.done)
        self.assertEqual(cycle.stop_reason,
                         "farm: trophy stop: lost 25 trophies")
        self.assertFalse(cycle.policy.retry_failures)
        summary = cycle.summary()
        self.assertEqual(summary["trophy_stop"], 20)
        self.assertEqual(summary["trophy_net"], -25)

    def test_rows_before_the_cycle_do_not_count(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        from vanta.core.farm import MatchLedger
        ledger = MatchLedger(self.tmp.name)
        ledger.rows.append(record(-50))
        cycle = FarmCycle(FakeActions(), brawlers=("hank",),
                          vision=FakeVision(), root=self.tmp.name,
                          clock=lambda: 0.0, ledger=ledger, trophy_stop=20)
        cycle.ocr = FakeOCR()
        ledger.rows.append(record(-15))
        cycle.vision.next = obs(Screen.UNKNOWN)
        cycle.observe(object(), now=1.0)
        self.assertFalse(cycle.done)
        self.assertEqual(cycle.summary()["trophy_net"], -15)
        ledger.rows.append(record(-10))
        cycle.observe(object(), now=2.0)
        self.assertTrue(cycle.done)
        self.assertEqual(cycle.stop_reason,
                         "farm: trophy stop: lost 25 trophies")

    def test_missing_reads_never_stop_the_sitting(self):
        cycle, _actions, vision = self.make()
        cycle.ledger.rows.append(record(None))
        cycle.ledger.rows.append(record(None))
        vision.next = obs(Screen.LOBBY)
        cycle.observe(object(), now=1.0)
        self.assertFalse(cycle.done)
        self.assertIsNone(cycle.summary()["trophy_net"])


class TrophyStopLiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_the_window_command_carries_the_saved_stop(self):
        command = ui_live.live_command(fake_app(trophy_stop=20))
        self.assertEqual(command[command.index("--trophy-stop") + 1], "20")
        self.assertNotIn("--trophy-stop", ui_live.live_command(fake_app()))

    def test_the_daemon_command_carries_the_saved_stop(self):
        daemon = load_daemon()
        command = daemon.live_command({"trophy_stop": 30})
        self.assertEqual(command[command.index("--trophy-stop") + 1], "30")
        self.assertNotIn("--trophy-stop", daemon.live_command({}))

    def test_a_bad_stop_is_refused_before_any_capture(self):
        from vanta.core import live
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = live.main(["--shot", "x.png", "--trophy-stop", "15"])
        self.assertEqual(code, 6)
        self.assertIn("bad trophy stop: 15 (choose 0, 10, 20, 30, 50)",
                      out.getvalue())

    def test_settings_round_trip_the_stop(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["trophy_stop"], 0)
        self.assertEqual(load_settings()["trophy_stop"], 0)
        save_settings(dict(resources.SETTINGS_DEFAULTS, trophy_stop=30))
        self.assertEqual(load_settings()["trophy_stop"], 30)
        save_settings(dict(resources.SETTINGS_DEFAULTS, trophy_stop=15))
        self.assertEqual(load_settings()["trophy_stop"], 0)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"trophy_stop": 20}')
        self.assertEqual(load_settings()["trophy_stop"], 20)


class PlanToolsTest(unittest.TestCase):
    def test_sort_plan_by_target_and_name(self):
        plan = [{"brawler": "bull", "target": 1000},
                {"brawler": "piper", "target": 250},
                {"brawler": "shelly", "target": 500}]
        self.assertEqual(farmplan.sort_plan(plan, "target"), [
            {"brawler": "piper", "target": 250},
            {"brawler": "shelly", "target": 500},
            {"brawler": "bull", "target": 1000},
        ])
        self.assertEqual(farmplan.sort_plan(plan, "name"), [
            {"brawler": "bull", "target": 1000},
            {"brawler": "piper", "target": 250},
            {"brawler": "shelly", "target": 500},
        ])
        with self.assertRaises(ValueError):
            farmplan.sort_plan(plan, "speed")

    def test_cli_sorts_and_removes_one_brawler(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = os.path.join(tmp.name, "settings.json")
        with mock.patch.dict(os.environ, {"VANTA_CONFIG": config}):
            def run(argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(err):
                    code = plan_cli.main(argv)
                return code, out.getvalue(), err.getvalue()

            self.assertEqual(run(["--set", "bull=1000, piper=250, "
                                          "shelly=500"])[0], 0)
            code, out, err = run(["--sort", "target"])
            self.assertEqual(code, 0, err)
            self.assertEqual(out.strip(),
                             "farm plan: piper 250, shelly 500, bull 1000")
            code, out, _err = run(["--sort", "name"])
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(),
                             "farm plan: bull 1000, piper 250, shelly 500")
            code, out, _err = run(["--remove", "Piper"])
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "farm plan: bull 1000, shelly 500")
            self.assertEqual(load_settings()["farm_plan"], [
                {"brawler": "bull", "target": 1000},
                {"brawler": "shelly", "target": 500},
            ])

    def test_cli_remove_refuses_unknown_or_missing_brawlers(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = os.path.join(tmp.name, "settings.json")
        with mock.patch.dict(os.environ, {"VANTA_CONFIG": config}):
            def run(argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(err):
                    code = plan_cli.main(argv)
                return code, out.getvalue(), err.getvalue()

            self.assertEqual(run(["--set", "bull=500"])[0], 0)
            code, _out, err = run(["--remove", "nobody"])
            self.assertEqual(code, 2)
            self.assertIn("unknown brawler: nobody", err)
            code, _out, err = run(["--remove", "piper"])
            self.assertEqual(code, 2)
            self.assertIn("not in plan: piper", err)
            code, _out, err = run(["--sort", "name", "--clear"])
            self.assertEqual(code, 2)
            self.assertIn("choose one of", err)
            self.assertEqual(load_settings()["farm_plan"],
                             [{"brawler": "bull", "target": 500}])

    def test_sorting_an_empty_plan_is_quiet(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = os.path.join(tmp.name, "settings.json")
        with mock.patch.dict(os.environ, {"VANTA_CONFIG": config}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = plan_cli.main(["--sort", "target"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), "farm plan: empty")


class DaemonCleanStopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daemon = load_daemon()

    def test_clean_stop_reason_reads_the_last_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "farm-status.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"event": "status", "fps": 4}) + "\n")
                handle.write(json.dumps({
                    "event": "result", "outcome": "ended",
                    "reason": "farm: trophy stop: lost 20 trophies",
                }) + "\n")
            self.assertEqual(
                self.daemon.clean_stop_reason(path),
                "farm: trophy stop: lost 20 trophies")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "event": "result", "outcome": "ended",
                    "reason": "farm: plan done: every brawler reached its target",
                }) + "\n")
            self.assertTrue(self.daemon.clean_stop_reason(path).startswith(
                "farm: plan done"))
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "event": "result", "outcome": "victory",
                    "reason": "result screen",
                }) + "\n")
            self.assertEqual(self.daemon.clean_stop_reason(path), "")
        self.assertEqual(
            self.daemon.clean_stop_reason(os.path.join(folder, "missing")), "")

    def test_the_daemon_stops_after_a_trophy_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            stop = os.path.join(folder, "vanta.stop")
            sleeps = []

            def run_live(command, env, out, status_path, stall):
                with open(status_path, "w", encoding="utf-8") as handle:
                    handle.write(json.dumps({
                        "event": "result", "outcome": "ended",
                        "reason": "farm: trophy stop: lost 20 trophies",
                    }) + "\n")
                return "exited", 0

            with mock.patch.object(self.daemon, "ensure_mumu",
                                   lambda: True), \
                    mock.patch.object(self.daemon, "ensure_game",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "recover_screen",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "run_live", run_live), \
                    mock.patch.object(self.daemon, "live_command",
                                      lambda *a, **k: ["live"]), \
                    mock.patch.object(self.daemon, "_load_settings",
                                      lambda: {}), \
                    mock.patch.object(self.daemon, "start_guard"), \
                    mock.patch.object(self.daemon, "stop_stale_live"), \
                    mock.patch.object(self.daemon, "log"), \
                    mock.patch.object(self.daemon.time, "sleep",
                                      lambda seconds: sleeps.append(seconds)), \
                    mock.patch.object(self.daemon, "STOP_FILE", stop), \
                    mock.patch.object(self.daemon, "_logs_folder",
                                      lambda: folder):
                code = self.daemon.main([])
        self.assertEqual(code, 0)
        self.assertEqual(sleeps, [], "a clean stop ends the daemon at once")

    def test_a_plain_exit_still_restarts_after_the_wait(self):
        with tempfile.TemporaryDirectory() as folder:
            stop = os.path.join(folder, "vanta.stop")
            sleeps = []
            seen = {"calls": 0}

            def run_live(command, env, out, status_path, stall):
                seen["calls"] += 1
                with open(status_path, "w", encoding="utf-8") as handle:
                    handle.write(json.dumps({
                        "event": "result", "outcome": "ended",
                        "reason": "time",
                    }) + "\n")
                return "exited", 0

            def sleep(seconds):
                sleeps.append(seconds)
                open(stop, "w", encoding="utf-8").close()

            with mock.patch.object(self.daemon, "ensure_mumu",
                                   lambda: True), \
                    mock.patch.object(self.daemon, "ensure_game",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "recover_screen",
                                      lambda: True), \
                    mock.patch.object(self.daemon, "run_live", run_live), \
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
        self.assertEqual(seen["calls"], 1)
        self.assertEqual(sleeps, [15])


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

    def test_settings_trophy_row_cycles_and_saves(self):
        app = self._app()
        page = app.pages["settings"]
        self.assertEqual(page.trophy_button.text, "trophy stop off")
        page.trophy_button.invoke()
        self.assertEqual(app.settings["trophy_stop"], 10)
        self.assertEqual(page.trophy_button.text, "stop at -10")
        for _ in range(4):
            page.trophy_button.invoke()
        self.assertEqual(app.settings["trophy_stop"], 0)
        self.assertEqual(page.trophy_button.text, "trophy stop off")
        self.assertIn(page.trophy_row, page._all_rows)
        self.assertNotIn(page.trophy_row, page._simple_rows)

    def test_brawlers_page_sorts_the_farm_plan(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        self.assertEqual(page.sort_btn.text, "sort plan")
        page.sort_btn.invoke()
        page.update()
        self.assertIn("no plan to sort",
                      app.pages["logs"].text.get("1.0", "end"))
        app.settings["farm_plan"] = [
            {"brawler": "bull", "target": 1000},
            {"brawler": "piper", "target": 250},
        ]
        page.refresh_hero()
        page.sort_btn.invoke()
        page.update()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": "piper", "target": 250},
            {"brawler": "bull", "target": 1000},
        ])
        self.assertIn("plan sorted", app.pages["logs"].text.get("1.0", "end"))


if __name__ == "__main__":
    unittest.main()
