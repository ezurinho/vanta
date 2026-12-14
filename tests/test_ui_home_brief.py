"""The Home week brief draws seven days and its empty and error states."""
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


class HomeWeekBriefTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = mock.patch.dict(os.environ,
                                    {"LOCALAPPDATA": self.tmp.name})
        self._old.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS))

    def tearDown(self):
        self._old.stop()
        self.tmp.cleanup()
        gc.collect()

    def test_the_line_draws_seven_days_and_reads_the_numbers(self):
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            home = app.pages["home"]
            home.jobs.stop()
            brief = home.brief
            days = [
                {"wins": 1, "losses": 0, "matches": 1, "rate": 1.0},
                {"wins": 0, "losses": 0, "matches": 0, "rate": None},
                {"wins": 0, "losses": 1, "matches": 1, "rate": 0.0},
                {"wins": 1, "losses": 1, "matches": 2, "rate": 0.5},
                {"wins": 1, "losses": 0, "matches": 1, "rate": 1.0},
                {"wins": 0, "losses": 0, "matches": 0, "rate": None},
                {"wins": 1, "losses": 1, "matches": 2, "rate": 0.5},
            ]
            brief.set_brief({"days": days, "wins": 4, "losses": 2,
                             "matches": 6, "rate": 4 / 6, "net": 38,
                             "known_days": 7})
            self.assertEqual(str(brief.rate.cget("text")), "67%")
            self.assertEqual(str(brief.record.cget("text")), "4W \u00b7 2L")
            self.assertEqual(str(brief.net.cget("text")), "+38 cups")
            self.assertEqual(len(brief.strip.find_all()), 7)
            self.assertEqual(brief.link.text, "history")
            brief._fit(type("Event", (), {"width": 300})())
            self.assertEqual(brief.strip.winfo_manager(), "")
            brief._fit(type("Event", (), {"width": 600})())
            self.assertEqual(brief.strip.winfo_manager(), "pack")
            with mock.patch.object(app, "show_page") as show:
                brief._action()
            show.assert_called_once_with("history")
        finally:
            app.destroy()

    def test_the_line_has_a_loading_empty_and_error_state(self):
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            home = app.pages["home"]
            home.jobs.stop()
            brief = home.brief
            brief.set_loading()
            self.assertEqual(str(brief.record.cget("text")),
                             "reading this week\u2026")
            brief.set_brief({"days": [], "wins": 0, "losses": 0,
                             "matches": 0, "rate": None, "net": None,
                             "known_days": 0})
            self.assertEqual(str(brief.rate.cget("text")), "\u2014")
            self.assertEqual(str(brief.record.cget("text")),
                             "No decided matches in the last 7 days.")
            brief.set_error()
            self.assertEqual(str(brief.rate.cget("text")), "!")
            self.assertEqual(str(brief.record.cget("text")),
                             "History is not readable.")
            self.assertEqual(brief.link.text, "retry")
            with mock.patch.object(brief, "_reload") as reload:
                brief._action()
            reload.assert_called_once_with()
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
