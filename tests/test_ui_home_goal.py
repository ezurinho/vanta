"""The Home daily goal line: words, states, fold and the saved choice."""
from __future__ import annotations

import gc
import os
import tempfile
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

if os.name != "nt" and not os.environ.get("DISPLAY"):
    raise unittest.SkipTest("no display for the window test")

from vanta.core import resources
from vanta.ui import app as ui
from vanta.ui import theme as T


class HomeGoalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = mock.patch.dict(os.environ,
                                    {"LOCALAPPDATA": self.tmp.name})
        self._old.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, match_goal=10))

    def tearDown(self):
        self._old.stop()
        self.tmp.cleanup()
        gc.collect()

    def test_the_line_reads_progress_and_saves_the_next_goal(self):
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            home = app.pages["home"]
            home.jobs.stop()
            goal = home.goal
            goal.set_matches(3)
            goal.set_days([{"matches": 4}, {"matches": 10}, {"matches": 11}])
            self.assertEqual(str(goal.streak.cget("text")), "2d at goal")
            week_days = [{"matches": 3}, {"matches": 10}, {"matches": None},
                         {"matches": 12}, {"matches": 9}, {"matches": 10},
                         {"matches": 10}]
            goal.set_days(week_days)
            self.assertEqual(str(goal.week_note.cget("text")),
                             "4 of 7 at goal")
            self.assertEqual(goal.week_cells[0].cget("bg"), T.SURFACE3)
            self.assertEqual(goal.week_cells[1].cget("bg"), T.OK)
            self.assertEqual(goal.week_cells[2].cget("bg"), T.SURFACE3)
            goal.set_days([{"matches": 4}, {"matches": 10}, {"matches": 11}])
            self.assertEqual(str(goal.value.cget("text")), "3 / 10")
            self.assertEqual(str(goal.note.cget("text")), "7 to go")
            goal._minutes_left = 300
            goal._minutes_elapsed = 1140
            goal.refresh()
            self.assertEqual(str(goal.pace.cget("text")), "1.4/h to goal")
            self.assertEqual(goal.button.text, "goal 10")
            self.assertAlmostEqual(goal._ratio, 0.3)
            goal.button.invoke()
            self.assertEqual(app.settings["match_goal"], 20)
            self.assertEqual(goal.button.text, "goal 20")
            goal.set_matches(20)
            self.assertEqual(str(goal.value.cget("text")), "20 / 20")
            self.assertEqual(str(goal.note.cget("text")), "goal reached")
            self.assertEqual(goal._ratio, 1.0)
        finally:
            app.destroy()

    def test_empty_missing_and_off_states_are_named(self):
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            home = app.pages["home"]
            home.jobs.stop()
            goal = home.goal
            goal.set_matches(0)
            self.assertEqual(str(goal.note.cget("text")), "no matches today")
            goal.set_matches(None)
            self.assertEqual(str(goal.value.cget("text")), "\u2014")
            self.assertEqual(str(goal.note.cget("text")), "reading history\u2026")
            app.settings["match_goal"] = 0
            goal.set_days([{"matches": 4}])
            goal.set_matches(4)
            self.assertEqual(str(goal.streak.cget("text")), "")
            self.assertEqual(str(goal.value.cget("text")), "4")
            self.assertEqual(str(goal.note.cget("text")), "matches today")
            self.assertEqual(goal.button.text, "goal off")
            goal._fit(type("Event", (), {"width": 300})())
            self.assertEqual(goal.note.winfo_manager(), "")
            self.assertEqual(goal.pace.winfo_manager(), "")
            self.assertEqual(goal.bar.winfo_manager(), "")
            self.assertEqual(goal.week_line.winfo_manager(), "")
            goal._fit(type("Event", (), {"width": 600})())
            self.assertEqual(goal.note.winfo_manager(), "pack")
            self.assertEqual(goal.pace.winfo_manager(), "pack")
            self.assertEqual(goal.bar.winfo_manager(), "pack")
            self.assertEqual(goal.week_line.winfo_manager(), "pack")
        finally:
            app.destroy()


    def test_the_forecast_joins_the_pace_when_today_reaches_the_goal(self):
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            home = app.pages["home"]
            home.jobs.stop()
            goal = home.goal
            goal._minutes_left = 300
            goal._minutes_elapsed = 1140
            goal.set_matches(9)
            # Nine matches in nineteen hours: the last one lands before midnight.
            self.assertEqual(str(goal.pace.cget("text")),
                             "0.2/h to goal \u00b7 ~2h 7m to goal")
            goal.set_matches(0)
            self.assertEqual(str(goal.pace.cget("text")), "2.0/h to goal")
            goal.set_matches(10)
            self.assertEqual(str(goal.pace.cget("text")), "")
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
