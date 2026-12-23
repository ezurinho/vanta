"""0.9.11: wins and matches targets in the farm plan.

* The farm plan accepts a wins target (`carl=wins10`) and a matches target
  (`shelly=matches25`): full auto keeps the brawler until its total wins or
  decided matches reach the target, then skips it.
* The Brawlers page has a second row with the wins and matches buttons.
* The live CLI, the window command and the night daemon carry both kinds.
"""
from __future__ import annotations

import contextlib
import gc
import importlib.util
import io
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import farmplan, live, plan_cli, resources
from vanta.core.farm import FarmCycle, FarmPhase, MatchRecord
from vanta.core.live import parse_brawler_targets
from vanta.core.streaks import brawler_totals
from vanta.ui import ui_live

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DAEMON = os.path.join(ROOT, "scripts", "farm_daemon.py")


def load_daemon():
    spec = importlib.util.spec_from_file_location(
        "vanta_farm_daemon_round212", DAEMON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_app(plan=None):
    settings = {"farm_plan": plan or []}
    return SimpleNamespace(
        _persist=True, mode_id="brawl_ball", session=0, paused=False,
        goals=0, trail=[], snaps=[], view={}, runner=None,
        playstyle_file=os.path.join("playstyles", "universal.pyla"),
        pick=SimpleNamespace(id="shelly", name="Shelly"),
        settings=settings,
    )


class WinsMatchesRuleTest(unittest.TestCase):
    def test_wins_and_matches_cycles_and_damaged_values(self):
        self.assertEqual(farmplan.WINS, (0, 5, 10, 25, 50))
        self.assertEqual(farmplan.MATCHES, (0, 10, 25, 50, 100))
        self.assertEqual(farmplan.normalise_wins(10), 10)
        self.assertEqual(farmplan.normalise_wins("25"), 25)
        for bad in (1, 4, -5, None, "many", True, 7, 100):
            self.assertEqual(farmplan.normalise_wins(bad), 0, bad)
        self.assertEqual(farmplan.next_wins(0), 5)
        self.assertEqual(farmplan.next_wins(5), 10)
        self.assertEqual(farmplan.next_wins(10), 25)
        self.assertEqual(farmplan.next_wins(25), 50)
        self.assertEqual(farmplan.next_wins(50), 0)
        self.assertEqual(farmplan.normalise_matches(25), 25)
        self.assertEqual(farmplan.normalise_matches("100"), 100)
        for bad in (1, 5, -10, None, "many", True, 7, 200):
            self.assertEqual(farmplan.normalise_matches(bad), 0, bad)
        self.assertEqual(farmplan.next_matches(0), 10)
        self.assertEqual(farmplan.next_matches(10), 25)
        self.assertEqual(farmplan.next_matches(25), 50)
        self.assertEqual(farmplan.next_matches(50), 100)
        self.assertEqual(farmplan.next_matches(100), 0)

    def test_brawler_totals_reads_dicts_and_objects(self):
        rows = [
            {"brawler": "Bull", "result": "victory"},
            {"brawler": "piper", "result": "victory"},
            {"brawler": "bull", "result": "defeat"},
            {"brawler": "bull", "result": "win"},
            {"brawler": "bull", "result": "draw"},
            {"brawler": "bull", "result": "unknown"},
            {"brawler": "bull", "result": "loss"},
            {"brawler": "bull", "result": ""},
        ]
        self.assertEqual(brawler_totals(rows, "bull"),
                         {"matches": 5, "wins": 2})
        self.assertEqual(brawler_totals(rows, "piper"),
                         {"matches": 1, "wins": 1})
        self.assertEqual(brawler_totals(rows, "carl"),
                         {"matches": 0, "wins": 0})
        self.assertEqual(brawler_totals([], "bull"),
                         {"matches": 0, "wins": 0})
        self.assertEqual(brawler_totals(rows, ""),
                         {"matches": 0, "wins": 0})
        objects = [
            MatchRecord(started="", brawler="bull", mode="",
                        result="victory"),
            MatchRecord(started="", brawler="bull", mode="", result="win"),
            MatchRecord(started="", brawler="bull", mode="", result="loss"),
            MatchRecord(started="", brawler="bull", mode="", result="draw"),
            MatchRecord(started="", brawler="bull", mode="", result="?"),
        ]
        self.assertEqual(brawler_totals(objects, "Bull"),
                         {"matches": 4, "wins": 2})


class FarmPlanKindsTest(unittest.TestCase):
    def test_plan_keeps_wins_and_matches_rows_and_drops_bad_ones(self):
        plan = farmplan.normalise_plan([
            {"brawler": "Bull", "target": 500},
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "shelly", "target": 25, "kind": "matches"},
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "carl", "target": 25, "kind": "matches"},
            {"brawler": "nita", "target": 4, "kind": "wins"},
            {"brawler": "colt", "target": 5, "kind": "matches"},
            {"brawler": "shelly", "target": 100, "kind": "trophies"},
        ])
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "shelly", "target": 25, "kind": "matches"},
            {"brawler": "piper", "target": 3, "kind": "streak"},
        ])

    def test_text_round_trip_and_summary(self):
        text = "bull=500, piper=w3, carl=wins10, shelly=matches25"
        plan = farmplan.parse_plan_text(text)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "shelly", "target": 25, "kind": "matches"},
        ])
        self.assertEqual(farmplan.plan_text(plan), text)
        self.assertEqual(farmplan.parse_plan_text(farmplan.plan_text(plan)),
                         plan)
        self.assertEqual(
            farmplan.plan_summary(plan),
            "bull 500  \u00b7  piper w3  \u00b7  carl wins 10"
            "  \u00b7  shelly matches 25")
        self.assertEqual(farmplan.parse_plan_text("carl wins10"), [
            {"brawler": "carl", "target": 10, "kind": "wins"}])
        self.assertEqual(farmplan.parse_plan_text("shelly: matches25"), [
            {"brawler": "shelly", "target": 25, "kind": "matches"}])
        self.assertEqual(farmplan.parse_plan_text("carl=WINS25"), [
            {"brawler": "carl", "target": 25, "kind": "wins"}])

    def test_plan_row_text_and_target_arg(self):
        rows = [
            ({"brawler": "bull", "target": 500}, "bull 500", "bull=500"),
            ({"brawler": "piper", "target": 3, "kind": "streak"},
             "piper w3", "piper=w3"),
            ({"brawler": "carl", "target": 10, "kind": "wins"},
             "carl wins 10", "carl=wins10"),
            ({"brawler": "shelly", "target": 25, "kind": "matches"},
             "shelly matches 25", "shelly=matches25"),
        ]
        for row, shown, arg in rows:
            self.assertEqual(farmplan.plan_row_text(row), shown)
            self.assertEqual(farmplan.target_arg(row), arg)
        self.assertEqual(
            farmplan.plan_row_text(
                {"brawler": "carl", "target": 10, "kind": "wins"}, "8-Bit"),
            "8-Bit wins 10")
        self.assertEqual(farmplan.plan_row_text("nope"), "")
        self.assertEqual(farmplan.target_arg("nope"), "")

    def test_a_later_row_replaces_the_kind(self):
        self.assertEqual(farmplan.parse_plan_text("bull=wins10, bull=500"),
                         [{"brawler": "bull", "target": 500}])
        self.assertEqual(farmplan.parse_plan_text("bull=500, bull=wins10"),
                         [{"brawler": "bull", "target": 10, "kind": "wins"}])
        self.assertEqual(
            farmplan.parse_plan_text("bull=wins10, bull=matches25"),
            [{"brawler": "bull", "target": 25, "kind": "matches"}])
        self.assertEqual(
            farmplan.parse_plan_text("bull=matches25, bull=w3"),
            [{"brawler": "bull", "target": 3, "kind": "streak"}])
        self.assertEqual(
            farmplan.parse_plan_text("bull=w3, bull=wins10"),
            [{"brawler": "bull", "target": 10, "kind": "wins"}])

    def test_bad_wins_and_matches_are_errors_not_silent_drops(self):
        for text in ("bull=wins1", "bull=wins4", "bull=wins0", "bull=winsx",
                     "bull=wins", "bull=wins100"):
            with self.assertRaises(ValueError, msg=text):
                farmplan.parse_plan_text(text)
        with self.assertRaises(ValueError) as ctx:
            farmplan.parse_plan_text("bull=wins4")
        self.assertEqual(str(ctx.exception),
                         "bad wins: bull=wins4 (choose 5, 10, 25, 50)")
        for text in ("bull=matches1", "bull=matches5", "bull=matches0",
                     "bull=matchesx", "bull=matches", "bull=matches200"):
            with self.assertRaises(ValueError, msg=text):
                farmplan.parse_plan_text(text)
        with self.assertRaises(ValueError) as ctx:
            farmplan.parse_plan_text("bull=matches5")
        self.assertEqual(str(ctx.exception),
                         "bad matches: bull=matches5 (choose 10, 25, 50, 100)")

    def test_kind_set_wins_and_matches_and_next(self):
        plan = [{"brawler": "bull", "target": 500}]
        self.assertEqual(farmplan.plan_kind(plan, "bull"), "trophies")
        self.assertEqual(farmplan.plan_kind(plan, "piper"), "")
        plan = farmplan.set_wins(plan, "piper", 10)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 10, "kind": "wins"},
        ])
        self.assertEqual(farmplan.plan_kind(plan, "piper"), "wins")
        self.assertEqual(farmplan.next_wins_for(plan, "piper"), 25)
        self.assertEqual(farmplan.next_wins_for(plan, "bull"), 5)
        self.assertEqual(farmplan.next_wins_for(plan, "nobody"), 5)
        plan = farmplan.set_wins(plan, "piper", 50)
        self.assertEqual(farmplan.plan_target(plan, "piper"), 50)
        self.assertEqual(farmplan.set_wins(plan, "piper", 0),
                         [{"brawler": "bull", "target": 500}])
        plan = farmplan.set_matches(plan, "piper", 25)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 25, "kind": "matches"},
        ])
        self.assertEqual(farmplan.plan_kind(plan, "piper"), "matches")
        self.assertEqual(farmplan.next_matches_for(plan, "piper"), 50)
        self.assertEqual(farmplan.next_matches_for(plan, "bull"), 10)
        self.assertEqual(farmplan.next_matches_for(plan, "nobody"), 10)
        self.assertEqual(farmplan.set_matches(plan, "piper", 0),
                         [{"brawler": "bull", "target": 500}])
        plan = farmplan.set_streak(plan, "piper", 3)
        self.assertEqual(farmplan.next_target_for(plan, "piper"), 100)
        self.assertEqual(farmplan.next_streak_for(plan, "piper"), 5)
        plan = farmplan.set_wins(plan, "piper", 10)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 10, "kind": "wins"},
        ])
        plan = farmplan.set_matches(plan, "piper", 10)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 10, "kind": "matches"},
        ])
        plan = farmplan.set_streak(plan, "piper", 2)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 2, "kind": "streak"},
        ])
        plan = farmplan.set_target(plan, "piper", 250)
        self.assertEqual(farmplan.plan_kind(plan, "piper"), "trophies")
        self.assertEqual(farmplan.plan_target(plan, "piper"), 250)
        plan = farmplan.set_wins(plan, "bull", 10)
        self.assertEqual(plan, [
            {"brawler": "bull", "target": 10, "kind": "wins"},
            {"brawler": "piper", "target": 250},
        ])

    def test_reached_and_next_brawler_read_wins_and_matches(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 3, "kind": "streak"},
                {"brawler": "carl", "target": 10, "kind": "wins"},
                {"brawler": "shelly", "target": 25, "kind": "matches"}]
        self.assertEqual(farmplan.next_brawler(plan, {}), "bull")
        self.assertEqual(
            farmplan.next_brawler(plan, {"bull": 500}, streaks={"piper": 3},
                                  wins={"carl": 9}, matches={"shelly": 25}),
            "carl")
        self.assertEqual(
            farmplan.next_brawler(plan, {"bull": 500}, streaks={"piper": 3},
                                  wins={"carl": 10}, matches={"shelly": 24}),
            "shelly")
        self.assertIsNone(farmplan.next_brawler(
            plan, {"bull": 500}, streaks={"piper": 3}, wins={"carl": 10},
            matches={"shelly": 25}))
        self.assertEqual(farmplan.next_brawler(
            plan, {"bull": 500}, streaks={"piper": 3}, wins={"carl": 10},
            matches={"shelly": 25}, fallback=("nita",)), "nita")
        self.assertFalse(farmplan.reached(
            plan, {"bull": 500}, streaks={"piper": 3}, wins={"carl": 10},
            matches={"shelly": 24}))
        self.assertFalse(farmplan.reached(
            plan, {"bull": 500}, streaks={"piper": 3}, wins={"carl": 9},
            matches={"shelly": 25}))
        self.assertFalse(farmplan.reached(
            plan, {"bull": 500}, streaks={"piper": 3}, wins={"carl": 10}))
        self.assertTrue(farmplan.reached(
            plan, {"bull": 500}, streaks={"piper": 3}, wins={"carl": 10},
            matches={"shelly": 25}))
        self.assertFalse(farmplan.reached([], {}))
        self.assertEqual(farmplan.sort_plan(plan, "target"), [
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "shelly", "target": 25, "kind": "matches"},
            {"brawler": "bull", "target": 500},
        ])
        self.assertEqual(farmplan.sort_plan(plan, "name"), [
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "shelly", "target": 25, "kind": "matches"},
        ])


class FarmCycleKindsTest(unittest.TestCase):
    def make(self, targets=None, streaks=None, wins=None, matches=None,
             brawlers=("bull", "piper", "carl", "shelly")):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        actions = SimpleNamespace(choose_brawler=lambda *a, **k: True)
        return FarmCycle(actions, brawlers=brawlers, targets=targets,
                         streaks=streaks, wins=wins, matches=matches,
                         root=tmp.name, clock=lambda: 0.0, mode="Brawl Ball")

    def add(self, auto, brawler, result):
        auto.ledger.rows.append(MatchRecord(
            started="", brawler=brawler, mode="", result=result))

    def test_wins_and_matches_are_cleaned_and_priority(self):
        auto = self.make(
            targets={"bull": 500, "piper": 1000, "carl": 250, "shelly": 750},
            streaks={"bull": 3},
            wins={"bull": 10, "piper": 10, "carl": 5, "nobody": 5},
            matches={"bull": 25, "piper": 25, "carl": 25, "shelly": 25})
        self.assertEqual(auto.streaks, {"bull": 3})
        self.assertEqual(auto.wins, {"piper": 10, "carl": 5})
        self.assertEqual(auto.matches, {"shelly": 25})
        self.assertEqual(auto.targets, {})
        summary = auto.summary()
        self.assertEqual(summary["streaks"], {"bull": 3})
        self.assertEqual(summary["wins"], {"piper": 10, "carl": 5})
        self.assertEqual(summary["matches"], {"shelly": 25})
        auto = self.make(wins={"piper": 4, "carl": "5"},
                         matches={"shelly": 5, "bull": "25"})
        self.assertEqual(auto.wins, {"carl": 5})
        self.assertEqual(auto.matches, {"bull": 25})

    def test_pick_skips_a_brawler_after_its_wins_or_matches(self):
        auto = self.make(wins={"bull": 5, "carl": 5},
                         matches={"shelly": 10},
                         brawlers=("bull", "carl", "shelly"))
        self.assertEqual(auto._pick_name(), "bull")
        for _ in range(4):
            self.add(auto, "bull", "win")
        self.assertEqual(auto._pick_name(), "bull")
        self.add(auto, "bull", "victory")
        self.assertEqual(auto._pick_name(), "carl")
        self.add(auto, "bull", "loss")
        self.assertEqual(auto._pick_name(), "carl")
        for _ in range(5):
            self.add(auto, "carl", "win")
        self.assertEqual(auto._pick_name(), "shelly")
        for _ in range(5):
            self.add(auto, "shelly", "draw")
        self.assertEqual(auto._pick_name(), "shelly")
        for _ in range(5):
            self.add(auto, "shelly", "loss")
        self.assertIsNone(auto._pick_name())

    def test_a_finished_wins_and_matches_plan_stops_without_a_retry(self):
        auto = self.make(wins={"bull": 5}, matches={"piper": 10},
                         brawlers=("bull", "piper"))
        for _ in range(5):
            self.add(auto, "bull", "win")
        for _ in range(10):
            self.add(auto, "piper", "loss")
        self.assertIsNone(auto._pick_name())
        auto._plan_done(10.0)
        self.assertTrue(auto.done)
        self.assertFalse(auto.policy.retry_failures)
        self.assertIn("plan done", auto.stop_reason)
        self.assertEqual(auto.phase, FarmPhase.ERROR)


class LiveTargetsKindsTest(unittest.TestCase):
    def known(self, name):
        return name in ("bull", "piper", "carl", "shelly")

    def test_targets_streaks_wins_and_matches_parse_together(self):
        targets, streaks, wins, matches = parse_brawler_targets(
            "bull=500, piper=w3, carl=wins10, shelly=matches25", self.known)
        self.assertEqual(targets, {"bull": 500})
        self.assertEqual(streaks, {"piper": 3})
        self.assertEqual(wins, {"carl": 10})
        self.assertEqual(matches, {"shelly": 25})
        targets, streaks, wins, matches = parse_brawler_targets(
            "carl=wins10, carl=500", self.known)
        self.assertEqual(targets, {"carl": 500})
        self.assertEqual(wins, {})
        targets, streaks, wins, matches = parse_brawler_targets(
            "carl=500, carl=wins25", self.known)
        self.assertEqual(targets, {})
        self.assertEqual(wins, {"carl": 25})
        targets, streaks, wins, matches = parse_brawler_targets(
            "carl=wins10, carl=matches25", self.known)
        self.assertEqual(wins, {})
        self.assertEqual(matches, {"carl": 25})
        targets, streaks, wins, matches = parse_brawler_targets(
            "carl=matches25, carl=w3", self.known)
        self.assertEqual(matches, {})
        self.assertEqual(streaks, {"carl": 3})
        targets, streaks, wins, matches = parse_brawler_targets(
            "carl=w3, carl=wins10", self.known)
        self.assertEqual(streaks, {})
        self.assertEqual(wins, {"carl": 10})

    def test_bad_and_unknown_wins_and_matches_raise(self):
        with self.assertRaises(ValueError) as ctx:
            parse_brawler_targets("bull=wins4", self.known)
        self.assertEqual(str(ctx.exception), "bad brawler target: bull=wins4")
        with self.assertRaises(ValueError) as ctx:
            parse_brawler_targets("bull=matches5", self.known)
        self.assertEqual(str(ctx.exception),
                         "bad brawler target: bull=matches5")
        with self.assertRaises(ValueError) as ctx:
            parse_brawler_targets("bull=winsx", self.known)
        self.assertEqual(str(ctx.exception), "bad brawler target: bull=winsx")
        with self.assertRaises(ValueError) as ctx:
            parse_brawler_targets("nobody=wins10", self.known)
        self.assertEqual(str(ctx.exception),
                         "unknown brawler target: nobody=wins10")

    def test_the_cli_refuses_bad_wins_and_matches_before_capture(self):
        for value in ("bull=wins4", "bull=matches5"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = live.main(["--shot", "x.png", "--brawlers", "bull",
                                  "--brawler-targets", value])
            self.assertEqual(code, 6)
            self.assertIn("bad brawler target: %s" % value, out.getvalue())

    def test_the_window_command_carries_wins_and_matches(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 3, "kind": "streak"},
                {"brawler": "carl", "target": 10, "kind": "wins"},
                {"brawler": "shelly", "target": 25, "kind": "matches"}]
        command = ui_live.live_command(fake_app(plan))
        self.assertEqual(command[command.index("--brawler-targets") + 1],
                         "bull=500,piper=w3,carl=wins10,shelly=matches25")

    def test_the_daemon_command_carries_wins_and_matches(self):
        daemon = load_daemon()
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 3, "kind": "streak"},
                {"brawler": "carl", "target": 10, "kind": "wins"},
                {"brawler": "shelly", "target": 25, "kind": "matches"}]
        command = daemon.live_command({"farm_plan": plan})
        self.assertEqual(command[command.index("--brawler-targets") + 1],
                         "bull=500,piper=w3,carl=wins10,shelly=matches25")


class PlanCliKindsTest(unittest.TestCase):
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

    def test_set_show_and_remove_wins_and_matches(self):
        code, out, err = self.run_cli(
            ["--set", "bull=wins10, piper=matches25, carl=500"])
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.strip(),
            "farm plan: bull wins 10, piper matches 25, carl 500")
        self.assertEqual(resources.load_settings()["farm_plan"], [
            {"brawler": "bull", "target": 10, "kind": "wins"},
            {"brawler": "piper", "target": 25, "kind": "matches"},
            {"brawler": "carl", "target": 500},
        ])
        code, out, _err = self.run_cli(["--remove", "bull"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "farm plan: piper matches 25, carl 500")
        code, _out, err = self.run_cli(["--set", "bull=wins4"])
        self.assertEqual(code, 2)
        self.assertIn("bad wins", err)
        code, _out, err = self.run_cli(["--set", "bull=matches5"])
        self.assertEqual(code, 2)
        self.assertIn("bad matches", err)

    def test_export_and_import_keep_wins_and_matches(self):
        path = os.path.join(self.tmp.name, "plan.txt")
        self.assertEqual(
            self.run_cli(["--set", "bull=wins10, piper=matches25"])[0], 0)
        self.assertEqual(self.run_cli(["--export", path])[0], 0)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(),
                             "bull=wins10, piper=matches25")
        self.assertEqual(self.run_cli(["--clear"])[0], 0)
        self.assertEqual(self.run_cli(["--import", path])[0], 0)
        self.assertEqual(resources.load_settings()["farm_plan"], [
            {"brawler": "bull", "target": 10, "kind": "wins"},
            {"brawler": "piper", "target": 25, "kind": "matches"},
        ])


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

    def test_brawlers_page_cycles_wins_and_matches(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        pick = app.pick.id
        self.assertEqual(page.wins_btn.text, "wins off")
        self.assertEqual(page.matches_btn.text, "matches off")
        page.wins_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": pick, "target": 5, "kind": "wins"}])
        self.assertEqual(page.wins_btn.text, "wins 5")
        self.assertEqual(page.plan_btn.text, "plan off")
        self.assertEqual(page.streak_btn.text, "streak off")
        self.assertEqual(page.matches_btn.text, "matches off")
        self.assertIn("wins 5", page.note.cget("text"))
        page.wins_btn.invoke()
        self.assertEqual(page.wins_btn.text, "wins 10")
        for _ in range(3):
            page.wins_btn.invoke()
        self.assertEqual(page.wins_btn.text, "wins off")
        self.assertEqual(app.settings["farm_plan"], [])
        page.matches_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": pick, "target": 10, "kind": "matches"}])
        self.assertEqual(page.matches_btn.text, "matches 10")
        self.assertEqual(page.wins_btn.text, "wins off")
        self.assertIn("matches 10", page.note.cget("text"))
        page.matches_btn.invoke()
        self.assertEqual(page.matches_btn.text, "matches 25")
        for _ in range(3):
            page.matches_btn.invoke()
        self.assertEqual(page.matches_btn.text, "matches off")
        self.assertEqual(app.settings["farm_plan"], [])
        page.wins_btn.invoke()
        page.matches_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": pick, "target": 10, "kind": "matches"}])
        self.assertEqual(page.wins_btn.text, "wins off")
        self.assertEqual(page.matches_btn.text, "matches 10")
        page.plan_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": pick, "target": 100}])
        self.assertEqual(page.plan_btn.text, "plan 100")
        self.assertEqual(page.matches_btn.text, "matches off")
        page.wins_btn.invoke()
        page.streak_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": pick, "target": 2, "kind": "streak"}])
        self.assertEqual(page.wins_btn.text, "wins off")
        self.assertEqual(page.streak_btn.text, "streak 2")

    def test_the_plan_note_shows_wins_and_matches(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        text = page._plan_text([
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "shelly", "target": 25, "kind": "matches"},
        ])
        self.assertEqual(text, "Bull 500  \u00b7  Piper w3  \u00b7  "
                               "Carl wins 10  \u00b7  Shelly matches 25")

    def test_the_goal_row_fits_the_hero_at_the_floor(self):
        for language, hint in (("en", "other targets"),
                               ("es", "otras metas")):
            app = self.ui.App(None, persist=False, hidden=True,
                              language=language)
            try:
                app.minsize(1, 1)
                app.overrideredirect(True)
                app.attributes("-alpha", 0.0)
                app.geometry("1120x700+-16000+-16000")
                app.deiconify()
                app.update()
                app.show_page("brawlers")
                for _ in range(6):
                    app.update_idletasks()
                    app.update()
                page = app.pages["brawlers"]
                self.assertEqual(page.goal_hint.cget("text"), hint)
                self.assertTrue(page.wins_btn.winfo_ismapped())
                self.assertTrue(page.matches_btn.winfo_ismapped())
                self.assertLessEqual(page.goal_row.winfo_reqwidth(),
                                     page.hero.body.winfo_width(), language)
                left = page.goal_row.winfo_rootx()
                right = left + page.goal_row.winfo_width()
                body_left = page.hero.body.winfo_rootx()
                body_right = body_left + page.hero.body.winfo_width()
                self.assertGreaterEqual(left, body_left - 1, language)
                self.assertLessEqual(right, body_right + 1, language)
                if language == "es":
                    page.wins_btn.invoke()
                    self.assertEqual(page.wins_btn.text, "victorias 5")
                    page.matches_btn.invoke()
                    self.assertEqual(page.matches_btn.text, "partidas 10")
            finally:
                app.destroy()
                gc.collect()


if __name__ == "__main__":
    unittest.main()
