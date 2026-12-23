"""0.9.4: session breaks, never-tap words and the farm plan queue.

* `breaks` rests the chain for ten minutes after 30, 45, 60 or 90 minutes
  of play and starts it again by itself; the sitting keeps its limit.
* `purchaseguard` never taps ACCEPT, EQUIP NOW, UPGRADE, BUY, GET, VAULT or
  a gem price, even on a frame that is not a pay sheet.
* `farmplan` stores a queue of brawlers with a trophy target; the Brawlers
  page cycles the picked brawler's target, the live route passes the plan
  and full auto skips a brawler that reached its target.
* The session limit now waits for its deadline: before this round the first
  poll after Start stopped the sitting at once.
"""
from __future__ import annotations

import contextlib
import gc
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

from vanta.core import breaks, farmplan, live, resources
from vanta.core.farm import FarmCycle, FarmPhase
from vanta.ui import ui_live

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def console(app):
    return app.pages["logs"].text.get("1.0", "end-1c")


def _cancel(app, name):
    job = getattr(app, name, None)
    setattr(app, name, None)
    if job is not None:
        try:
            app.after_cancel(job)
        except Exception:
            pass


def poll_once(app):
    _cancel(app, "_poll_job")
    app.controller._poll()
    _cancel(app, "_poll_job")


class BreakRuleTest(unittest.TestCase):
    def test_normalise_and_cycle(self):
        self.assertEqual(breaks.BREAK_EVERY, (0, 30, 45, 60, 90))
        self.assertEqual(breaks.BREAK_MINUTES, 10)
        self.assertEqual(breaks.normalise_every(45), 45)
        self.assertEqual(breaks.normalise_every("60"), 60)
        for bad in (15, -30, None, "many", True, 7):
            self.assertEqual(breaks.normalise_every(bad), 0, bad)
        self.assertEqual(breaks.next_every(0), 30)
        self.assertEqual(breaks.next_every(30), 45)
        self.assertEqual(breaks.next_every(45), 60)
        self.assertEqual(breaks.next_every(60), 90)
        self.assertEqual(breaks.next_every(90), 0)

    def test_state_counts_down_and_never_lies(self):
        off = breaks.break_state(99999, 0)
        self.assertFalse(off["due"])
        self.assertEqual(off["remaining"], 0.0)
        early = breaks.break_state(1799, 30)
        self.assertFalse(early["due"])
        self.assertAlmostEqual(early["remaining"], 1.0)
        self.assertAlmostEqual(early["ratio"], 1799 / 1800.0)
        due = breaks.break_state(1800, 30)
        self.assertTrue(due["due"])
        self.assertEqual(due["remaining"], 0.0)
        self.assertEqual(due["ratio"], 1.0)
        damaged = breaks.break_state("bad", 60)
        self.assertFalse(damaged["due"])
        self.assertEqual(damaged["elapsed"], 0.0)


class FarmPlanRuleTest(unittest.TestCase):
    def test_target_cycle(self):
        self.assertEqual(farmplan.TARGETS, (0, 100, 250, 500, 750, 1000))
        self.assertEqual(farmplan.normalise_target(500), 500)
        self.assertEqual(farmplan.normalise_target("750"), 750)
        for bad in (300, -100, None, "many", True, 7):
            self.assertEqual(farmplan.normalise_target(bad), 0, bad)
        self.assertEqual(farmplan.next_target(0), 100)
        self.assertEqual(farmplan.next_target(100), 250)
        self.assertEqual(farmplan.next_target(250), 500)
        self.assertEqual(farmplan.next_target(500), 750)
        self.assertEqual(farmplan.next_target(750), 1000)
        self.assertEqual(farmplan.next_target(1000), 0)

    def test_plan_cleans_and_keeps_order(self):
        plan = farmplan.normalise_plan([
            {"brawler": "Bull", "target": 500},
            {"brawler": "bull", "target": 1000},
            {"brawler": "piper", "target": 0},
            {"brawler": "", "target": 250},
            {"brawler": "shelly", "target": 300},
            "nope",
            {"brawler": "carl", "target": 1000},
        ])
        self.assertEqual(plan, [{"brawler": "bull", "target": 500},
                                {"brawler": "carl", "target": 1000}])
        self.assertEqual(farmplan.normalise_plan(None), [])
        self.assertEqual(farmplan.normalise_plan({"bull": 500}), [])
        many = [{"brawler": "b%d" % i, "target": 100} for i in range(20)]
        self.assertEqual(len(farmplan.normalise_plan(many)),
                         farmplan.MAX_PLAN)

    def test_set_target_adds_updates_and_removes(self):
        plan = farmplan.set_target([], "bull", 500)
        self.assertEqual(plan, [{"brawler": "bull", "target": 500}])
        plan = farmplan.set_target(plan, "piper", 1000)
        self.assertEqual(farmplan.plan_names(plan), ["bull", "piper"])
        plan = farmplan.set_target(plan, "bull", 250)
        self.assertEqual(plan, [{"brawler": "bull", "target": 250},
                                {"brawler": "piper", "target": 1000}])
        self.assertEqual(farmplan.plan_target(plan, "piper"), 1000)
        self.assertEqual(farmplan.plan_target(plan, "nobody"), 0)
        self.assertEqual(farmplan.next_target_for(plan, "piper"), 0)
        self.assertEqual(farmplan.next_target_for(plan, "nobody"), 100)
        self.assertEqual(farmplan.set_target(plan, "bull", 0),
                         [{"brawler": "piper", "target": 1000}])
        self.assertEqual(farmplan.plan_summary(plan),
                         "bull 250  \u00b7  piper 1000")
        self.assertEqual(farmplan.plan_summary([]), "")

    def test_next_brawler_skips_reached_and_never_guesses(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 1000}]
        self.assertEqual(farmplan.next_brawler(plan, {"bull": 499}), "bull")
        self.assertEqual(farmplan.next_brawler(plan, {"bull": 500}), "piper")
        self.assertEqual(
            farmplan.next_brawler(plan, {"bull": 500, "piper": 999}),
            "piper")
        # An unknown count is not reached: the grid read may not have run.
        self.assertEqual(farmplan.next_brawler(plan, {}), "bull")
        self.assertFalse(farmplan.reached(plan, {"bull": 500}))
        self.assertFalse(farmplan.reached(plan, {"bull": 500, "piper": 999}))
        self.assertTrue(farmplan.reached(plan, {"bull": 500, "piper": 1000}))
        self.assertFalse(farmplan.reached([], {"bull": 500}))
        self.assertEqual(
            farmplan.next_brawler(plan, {"bull": 500, "piper": 1000},
                                  fallback=("shelly",)), "shelly")
        self.assertIsNone(
            farmplan.next_brawler(plan, {"bull": 500, "piper": 1000}))
        self.assertIsNone(farmplan.next_brawler([], {}))


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_break_every_defaults_off_and_round_trips(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["break_every"], 0)
        self.assertEqual(resources.load_settings()["break_every"], 0)
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     break_every=45))
        self.assertEqual(resources.load_settings()["break_every"], 45)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"break_every": 15}')
        self.assertEqual(resources.load_settings()["break_every"], 0)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"break_every": "60"}')
        self.assertEqual(resources.load_settings()["break_every"], 0)

    def test_farm_plan_defaults_empty_and_round_trips(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["farm_plan"], [])
        self.assertEqual(resources.load_settings()["farm_plan"], [])
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 1000}]
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     farm_plan=plan))
        self.assertEqual(resources.load_settings()["farm_plan"], plan)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"farm_plan": [{"brawler": "bull", "target": 300}, '
                         '{"brawler": "piper", "target": 1000}]}')
        self.assertEqual(resources.load_settings()["farm_plan"],
                         [{"brawler": "piper", "target": 1000}])
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"farm_plan": "bull"}')
        self.assertEqual(resources.load_settings()["farm_plan"], [])
        first = resources.load_settings()
        first["farm_plan"].append({"brawler": "bull", "target": 100})
        self.assertEqual(resources.SETTINGS_DEFAULTS["farm_plan"], [])


class _FakeActions:
    def __init__(self):
        self.calls = []

    def choose_brawler(self, name, point=None):
        self.calls.append("choose:" + name)
        return True

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append(name)
            return True
        return call


class FarmCyclePlanTest(unittest.TestCase):
    def make(self, targets=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        actions = _FakeActions()
        auto = FarmCycle(actions, brawlers=("bull", "piper", "carl"),
                         targets=targets, root=tmp.name, clock=lambda: 0.0,
                         mode="Brawl Ball")
        return auto, actions

    def test_targets_are_cleaned_and_unknown_ones_dropped(self):
        auto, _ = self.make({"Bull": 500, "piper": 300, "carl": "1000",
                             "nobody": 250})
        self.assertEqual(auto.targets, {"bull": 500, "carl": 1000})

    def test_pick_name_skips_a_brawler_that_reached_its_target(self):
        auto, _ = self.make({"bull": 500, "piper": 1000})
        self.assertEqual(auto._pick_name(), "bull")
        auto.stats.grid_trophies["bull"] = 500
        self.assertEqual(auto._pick_name(), "piper")
        auto.stats.grid_trophies["piper"] = 1000
        self.assertEqual(auto._pick_name(), "carl")
        auto._pick_index = 1
        self.assertEqual(auto._pick_name(), "carl")

    def test_a_finished_plan_stops_without_a_retry(self):
        auto, _ = self.make({"bull": 500, "piper": 1000, "carl": 250})
        auto.stats.grid_trophies.update({"bull": 500, "piper": 1000,
                                         "carl": 250})
        self.assertIsNone(auto._pick_name())
        auto._plan_done(10.0)
        self.assertTrue(auto.done)
        self.assertFalse(auto.policy.retry_failures)
        self.assertIn("plan done", auto.stop_reason)
        self.assertEqual(auto.phase, FarmPhase.ERROR)


def fake_app(plan=None, pick="shelly"):
    return SimpleNamespace(
        _persist=True, mode_id="brawl_ball", session=0, paused=False,
        goals=0, trail=[], snaps=[], view={}, runner=None,
        playstyle_file=os.path.join("playstyles", "universal.pyla"),
        pick=SimpleNamespace(id=pick, name=pick.title()),
        settings={"farm_plan": plan or []},
    )


class LiveCommandPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_the_picked_brawler_reaches_full_auto(self):
        command = ui_live.live_command(fake_app())
        self.assertEqual(command[command.index("--brawler") + 1], "shelly")
        self.assertEqual(command[command.index("--brawlers") + 1], "shelly")
        self.assertNotIn("--brawler-targets", command)

    def test_a_plan_is_the_queue_and_carries_its_targets(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 1000}]
        command = ui_live.live_command(fake_app(plan))
        self.assertEqual(command[command.index("--brawler") + 1], "bull")
        self.assertEqual(command[command.index("--brawlers") + 1],
                         "bull,piper")
        self.assertEqual(command[command.index("--brawler-targets") + 1],
                         "bull=500,piper=1000")

    def test_a_damaged_plan_is_ignored(self):
        command = ui_live.live_command(fake_app([{"brawler": "bull",
                                                  "target": 300}]))
        self.assertEqual(command[command.index("--brawlers") + 1], "shelly")
        self.assertNotIn("--brawler-targets", command)


class LiveCliTargetsTest(unittest.TestCase):
    def test_a_bad_target_is_refused_before_any_capture(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = live.main(["--shot", "x.png", "--brawlers", "bull",
                              "--brawler-targets", "bull=300"])
        self.assertEqual(code, 6)
        self.assertIn("bad brawler target: bull=300", out.getvalue())

    def test_an_unknown_target_brawler_is_refused(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = live.main(["--shot", "x.png", "--brawlers", "bull",
                              "--brawler-targets", "nobody=500"])
        self.assertEqual(code, 4)
        self.assertIn("unknown brawler target: nobody=500", out.getvalue())


class _FakeRunner:
    def __init__(self):
        self.last_progress = time.monotonic()

    def is_alive(self):
        return True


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

    def test_settings_break_row_cycles_and_saves(self):
        app = self._app()
        page = app.pages["settings"]
        self.assertEqual(page.break_button.text, "breaks off")
        page.break_button.invoke()
        self.assertEqual(app.settings["break_every"], 30)
        self.assertEqual(page.break_button.text, "break every 30 min")
        for _ in range(4):
            page.break_button.invoke()
        self.assertEqual(app.settings["break_every"], 0)
        self.assertEqual(page.break_button.text, "breaks off")
        self.assertIn(page.break_row, page._all_rows)
        self.assertNotIn(page.break_row, page._simple_rows)

    def test_a_break_stops_the_chain_keeps_the_limit_and_starts_again(self):
        app = self._app()
        app.set_recording(False)
        app.settings["break_every"] = 30
        app.settings["session_limit"] = 120
        app.controller._limit_at = time.monotonic() + 3600
        app.controller._auto_job = app.after(60000, lambda: None)
        app.controller._break_at = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNone(app.controller._break_at)
        self.assertIsNotNone(app.controller._break_until)
        self.assertIsNone(app.controller._auto_job)
        self.assertIsNotNone(app.controller._limit_at)
        self.assertIn("break time \u00b7 10 min rest", console(app))
        self.assertEqual(app.status_pill.text, "on break")
        # The break ends: the chain starts again by itself.
        app.controller._break_until = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNone(app.controller._break_until)
        self.assertIsNotNone(app.controller._break_at)
        self.assertIn("break over \u00b7 session starts again", console(app))
        self.assertIsNotNone(app.runner)
        app.stop()
        deadline = time.monotonic() + 3.0
        while app.runner is not None and time.monotonic() < deadline:
            app.update()
            time.sleep(0.01)

    def test_a_break_never_starts_with_nothing_running(self):
        app = self._app()
        app.settings["break_every"] = 30
        app.controller._break_at = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNone(app.controller._break_at)
        self.assertIsNone(app.controller._break_until)
        self.assertNotIn("break time", console(app))

    def test_an_off_break_never_stops_a_sitting(self):
        app = self._app()
        app.settings["break_every"] = 0
        app.runner = _FakeRunner()
        app.controller._break_at = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNone(app.controller._break_at)
        self.assertIsNone(app.controller._break_until)
        self.assertFalse(app._stop_event.is_set())
        self.assertNotIn("break time", console(app))
        app.runner = None

    def test_stop_cancels_a_break(self):
        app = self._app()
        app.settings["break_every"] = 30
        app.controller._break_until = time.monotonic() + 600.0
        app.controller._break_at = time.monotonic() + 1800.0
        app.stop()
        self.assertIsNone(app.controller._break_until)
        self.assertIsNone(app.controller._break_at)
        poll_once(app)
        self.assertIsNone(app.runner)
        self.assertNotIn("break over", console(app))

    def test_a_break_keeps_the_limit_deadline_across_the_stop(self):
        app = self._app()
        app.settings["break_every"] = 30
        app.settings["session_limit"] = 60
        app.runner = _FakeRunner()
        app.controller._limit_at = time.monotonic() + 3600.0
        app.controller._break_at = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNotNone(app.controller._break_until)
        self.assertIsNotNone(app.controller._limit_at)
        self.assertTrue(app._stop_event.is_set())
        # The runner leaves without a summary: the break state stays up and
        # the limit deadline is still the sitting's.
        app.controller._finish(None)
        self.assertIsNotNone(app.controller._limit_at)
        self.assertEqual(app.status_pill.text, "on break")
        app.runner = None
        app.controller._cancel_stop_poll()

    def test_the_limit_waits_until_the_break_ends(self):
        app = self._app()
        app.settings["break_every"] = 30
        app.settings["session_limit"] = 30
        app.controller._break_until = time.monotonic() + 600.0
        app.controller._limit_at = time.monotonic() - 1.0
        poll_once(app)
        # On break: the limit deadline is kept, not cleared or fired.
        self.assertIsNotNone(app.controller._limit_at)
        self.assertIsNotNone(app.controller._break_until)
        self.assertNotIn("session limit", console(app))
        # The break ends with auto next off: the sitting is idle and the
        # next poll sees the deadline with nothing running.
        app.auto_next = False
        app.controller._break_until = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNone(app.controller._break_until)
        self.assertIsNotNone(app.controller._limit_at)
        poll_once(app)
        self.assertIsNone(app.controller._limit_at)
        self.assertNotIn("session limit", console(app))

    def test_the_limit_does_not_stop_a_fresh_sitting(self):
        app = self._app()
        app.set_recording(False)
        app.settings["session_limit"] = 30
        app.start()
        self.assertIsNotNone(app.controller._limit_at)
        poll_once(app)
        self.assertIsNotNone(app.controller._limit_at)
        self.assertFalse(app._stop_event.is_set())
        self.assertNotIn("session limit", console(app))
        app.stop()
        deadline = time.monotonic() + 3.0
        while app.runner is not None and time.monotonic() < deadline:
            app.update()
            time.sleep(0.01)

    def test_brawlers_page_cycles_the_farm_plan(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        pick = app.pick.id
        self.assertEqual(page.plan_btn.text, "plan off")
        self.assertEqual(page.note.cget("text"),
                         "Coverage, coach and form: the lobby is read, not touched.")
        page.plan_btn.invoke()
        self.assertEqual(app.settings["farm_plan"],
                         [{"brawler": pick, "target": 100}])
        self.assertEqual(page.plan_btn.text, "plan 100")
        self.assertIn("farm plan:", page.note.cget("text"))
        for _ in range(4):
            page.plan_btn.invoke()
        self.assertEqual(page.plan_btn.text, "plan 1000")
        self.assertEqual(app.settings["farm_plan"],
                         [{"brawler": pick, "target": 1000}])
        page.plan_btn.invoke()
        self.assertEqual(page.plan_btn.text, "plan off")
        self.assertEqual(app.settings["farm_plan"], [])


if __name__ == "__main__":
    unittest.main()
