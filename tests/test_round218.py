"""0.9.17: trophy goal for today.

* `vanta/core/trophygoal.py` holds the goals (off, 50, 100, 200, 300) and
  sums today's net trophies from the farm ledger; a missing read is skipped,
  never guessed.
* Settings (advanced) gains a `trophy goal` row that cycles and saves
  `trophy_goal`; the Home week brief shows the progress beside today's
  record.
"""
from __future__ import annotations

import gc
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

from vanta.core import resources, trophygoal
from vanta.core.history_week import week_brief


def _now():
    return time.mktime((2026, 12, 28, 12, 0, 0, 0, 0, -1))


class TrophyGoalTest(unittest.TestCase):
    def test_the_cycle_and_damaged_values(self):
        self.assertEqual(trophygoal.GOALS, (0, 50, 100, 200, 300))
        self.assertEqual(trophygoal.normalise_goal(0), 0)
        self.assertEqual(trophygoal.normalise_goal(50), 50)
        self.assertEqual(trophygoal.normalise_goal(300), 300)
        self.assertEqual(trophygoal.normalise_goal(77), 0)
        self.assertEqual(trophygoal.normalise_goal(-50), 0)
        self.assertEqual(trophygoal.normalise_goal("100"), 100)
        self.assertEqual(trophygoal.normalise_goal("bad"), 0)
        self.assertEqual(trophygoal.normalise_goal(None), 0)
        self.assertEqual(trophygoal.normalise_goal(True), 0)
        self.assertEqual(trophygoal.next_goal(0), 50)
        self.assertEqual(trophygoal.next_goal(50), 100)
        self.assertEqual(trophygoal.next_goal(100), 200)
        self.assertEqual(trophygoal.next_goal(200), 300)
        self.assertEqual(trophygoal.next_goal(300), 0)
        self.assertEqual(trophygoal.next_goal(77), 50)

    def test_today_trophies_sums_only_real_reads_from_today(self):
        now = _now()
        rows = [
            {"started": "2026-12-28 09:00:00", "trophy_delta": 8},
            {"started": "2026-12-28 10:00:00", "trophy_delta": -3},
            {"started": "2026-12-27 23:59:59", "trophy_delta": 10},
            {"started": "2026-12-28 13:00:00", "trophy_delta": 5},
            {"started": "bad", "trophy_delta": 5},
            {"started": "2026-12-28 11:00:00", "trophy_delta": None},
            {"started": "2026-12-28 11:00:00", "trophy_delta": True},
            {"started": "2026-12-28 11:00:00", "trophy_delta": "bad"},
            {"started": "2026-12-28 11:00:00", "trophy_delta": float("inf")},
            SimpleNamespace(started="2026-12-28 11:30:00", trophy_delta=4),
            {"when": now - 60, "trophy_delta": 2},
            {"started": time.localtime(now - 30), "trophy_delta": 1},
        ]
        self.assertEqual(trophygoal.today_trophies(rows, now=now), 12)

    def test_today_trophies_unknown_is_not_zero(self):
        now = _now()
        self.assertIsNone(trophygoal.today_trophies([], now=now))
        self.assertIsNone(trophygoal.today_trophies(None, now=now))
        self.assertIsNone(trophygoal.today_trophies(
            [{"started": "2026-12-27 10:00:00", "trophy_delta": 9}], now=now))
        self.assertIsNone(trophygoal.today_trophies(
            [{"started": "2026-12-28 10:00:00", "trophy_delta": None}],
            now=now))
        self.assertEqual(trophygoal.today_trophies(
            [{"started": "2026-12-28 10:00:00", "trophy_delta": 0}],
            now=now), 0)

    def test_progress_from_net(self):
        off = trophygoal.progress_from_net(45, 0)
        self.assertEqual(off["goal"], 0)
        self.assertEqual(off["trophies"], 45)
        self.assertIsNone(off["remaining"])
        self.assertFalse(off["reached"])
        self.assertTrue(off["known"])
        unknown = trophygoal.progress_from_net(None, 100)
        self.assertEqual(unknown["goal"], 100)
        self.assertIsNone(unknown["trophies"])
        self.assertEqual(unknown["remaining"], 100)
        self.assertFalse(unknown["reached"])
        self.assertFalse(unknown["known"])
        part = trophygoal.progress_from_net(45, 100)
        self.assertEqual(part["remaining"], 55)
        self.assertFalse(part["reached"])
        self.assertTrue(part["known"])
        done = trophygoal.progress_from_net(100, 100)
        self.assertEqual(done["remaining"], 0)
        self.assertTrue(done["reached"])
        over = trophygoal.progress_from_net(120, 100)
        self.assertEqual(over["remaining"], 0)
        self.assertTrue(over["reached"])
        down = trophygoal.progress_from_net(-10, 50)
        self.assertEqual(down["remaining"], 60)
        self.assertFalse(down["reached"])
        bad = trophygoal.progress_from_net(45, 77)
        self.assertEqual(bad["goal"], 0)

    def test_goal_progress_reads_today_rows(self):
        now = _now()
        rows = [
            {"started": "2026-12-28 09:00:00", "trophy_delta": 30},
            {"started": "2026-12-28 10:00:00", "trophy_delta": -18},
            {"started": "2026-12-27 10:00:00", "trophy_delta": 90},
        ]
        progress = trophygoal.goal_progress(rows, 50, now=now)
        self.assertEqual(progress["trophies"], 12)
        self.assertEqual(progress["remaining"], 38)
        self.assertFalse(progress["reached"])
        reached = trophygoal.goal_progress(
            [{"started": "2026-12-28 09:00:00", "trophy_delta": 55}], 50,
            now=now)
        self.assertTrue(reached["reached"])
        self.assertEqual(reached["remaining"], 0)
        empty = trophygoal.goal_progress([], 100, now=now)
        self.assertFalse(empty["known"])
        self.assertEqual(empty["remaining"], 100)

    def test_goal_line(self):
        self.assertEqual(trophygoal.goal_line(
            trophygoal.progress_from_net(None, 0)), "")
        self.assertEqual(trophygoal.goal_line(
            trophygoal.progress_from_net(None, 100)),
            "trophy goal: no trophies read yet")
        self.assertEqual(trophygoal.goal_line(
            trophygoal.progress_from_net(45, 100)),
            "trophy goal: +45 of 100")
        self.assertEqual(trophygoal.goal_line(
            trophygoal.progress_from_net(-10, 100)),
            "trophy goal: -10 of 100")
        self.assertEqual(trophygoal.goal_line(
            trophygoal.progress_from_net(0, 50)),
            "trophy goal: +0 of 50")
        self.assertEqual(trophygoal.goal_line(
            trophygoal.progress_from_net(120, 100)),
            "trophy goal: 100 reached")


class WeekBriefTodayTest(unittest.TestCase):
    def test_today_trophies_comes_from_the_last_day(self):
        now = _now()
        self.assertIsNone(week_brief([], [], now=now)["today_trophies"])
        self.assertEqual(week_brief(
            [], [{"known": True, "net": 12}], now=now)["today_trophies"], 12)
        self.assertIsNone(week_brief(
            [], [{"known": False, "net": 0}], now=now)["today_trophies"])
        self.assertEqual(week_brief(
            [], [{"known": True, "net": 5}, {"known": True, "net": -2}],
            now=now)["today_trophies"], -2)


class SettingsGoalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_trophy_goal_defaults_off_and_round_trips(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["trophy_goal"], 0)
        self.assertEqual(resources.load_settings()["trophy_goal"], 0)
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     trophy_goal=100))
        self.assertEqual(resources.load_settings()["trophy_goal"], 100)
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     trophy_goal=77))
        self.assertEqual(resources.load_settings()["trophy_goal"], 0)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"trophy_goal": 200}')
        self.assertEqual(resources.load_settings()["trophy_goal"], 200)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"trophy_goal": "100"}')
        self.assertEqual(resources.load_settings()["trophy_goal"], 0)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"trophy_goal": 50}')
        self.assertEqual(resources.load_settings()["trophy_goal"], 50)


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

    def _app(self, language="en"):
        app = self.ui.App("bounty", persist=False, hidden=True,
                          language=language)
        self.addCleanup(app.destroy)
        return app

    def test_settings_trophy_goal_row_cycles_and_saves(self):
        app = self._app()
        page = app.pages["settings"]
        self.assertEqual(page.trophy_goal_button.text, "trophy goal off")
        page.trophy_goal_button.invoke()
        self.assertEqual(app.settings["trophy_goal"], 50)
        self.assertEqual(page.trophy_goal_button.text, "goal +50")
        page.trophy_goal_button.invoke()
        self.assertEqual(app.settings["trophy_goal"], 100)
        self.assertEqual(page.trophy_goal_button.text, "goal +100")
        for _ in range(3):
            page.trophy_goal_button.invoke()
        self.assertEqual(app.settings["trophy_goal"], 0)
        self.assertEqual(page.trophy_goal_button.text, "trophy goal off")
        self.assertIn(page.trophy_goal_row, page._all_rows)
        self.assertNotIn(page.trophy_goal_row, page._simple_rows)

    def test_settings_trophy_goal_row_in_spanish(self):
        app = self._app(language="es")
        page = app.pages["settings"]
        self.assertEqual(page.trophy_goal_button.text, "meta apagada")
        page.trophy_goal_button.invoke()
        self.assertEqual(page.trophy_goal_button.text, "meta +50")

    def test_brief_goal_line(self):
        app = self._app()
        brief = app.pages["home"].brief
        app.settings["trophy_goal"] = 100
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 45})
        self.assertEqual(brief.goal.cget("text"), "goal +45 of 100")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": -10})
        self.assertEqual(brief.goal.cget("text"), "goal -10 of 100")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 120})
        self.assertEqual(brief.goal.cget("text"), "goal 100 reached")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": None})
        self.assertEqual(brief.goal.cget("text"),
                         "goal: no trophies read yet")
        app.settings["trophy_goal"] = 0
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 45})
        self.assertEqual(brief.goal.cget("text"), "")

    def test_brief_goal_line_in_spanish_and_portuguese(self):
        app = self._app(language="es")
        brief = app.pages["home"].brief
        app.settings["trophy_goal"] = 100
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 45})
        self.assertEqual(brief.goal.cget("text"), "meta +45 de 100")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 120})
        self.assertEqual(brief.goal.cget("text"), "meta 100 lista")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": None})
        self.assertEqual(brief.goal.cget("text"), "meta: sin copas le\u00eddas")
        app.language = "pt"
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 45})
        self.assertEqual(brief.goal.cget("text"), "meta +45 de 100")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 120})
        self.assertEqual(brief.goal.cget("text"), "meta 100 atingida")


if __name__ == "__main__":
    unittest.main()
