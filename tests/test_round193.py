"""0.7.0: stop at the daily goal.

The Home goal line counts today's decided matches but nothing used it to end
a chain. These tests hold the new option:

* `goal_stop_reached` is pure: a goal of zero, the option off, an unknown
  count or a damaged value never stop a session;
* `brief_today_matches` reads today from the last day row of a week brief;
* `stop_at_goal` defaults to off and survives a settings round trip;
* the Settings page carries the toggle, and a decided match that brings today
  to the goal clears the next-match countdown instead of chaining another.
"""
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import resources
from vanta.core.goal import brief_today_matches, goal_stop_reached
from vanta.ui.i18n import LANGUAGES, tr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class GoalStopRuleTests(unittest.TestCase):
    def test_reached_only_with_goal_option_and_count(self):
        self.assertTrue(goal_stop_reached(5, 5, True))
        self.assertTrue(goal_stop_reached(5, 9, True))
        self.assertFalse(goal_stop_reached(5, 4, True))
        # Option off, goal off, unknown count: never stop.
        self.assertFalse(goal_stop_reached(5, 9, False))
        self.assertFalse(goal_stop_reached(0, 9, True))
        self.assertFalse(goal_stop_reached(5, None, True))
        # A value outside the goal list is off, and junk never raises.
        self.assertFalse(goal_stop_reached(7, 9, True))
        self.assertFalse(goal_stop_reached("ten", 9, True))
        self.assertFalse(goal_stop_reached(5, "many", True))
        self.assertTrue(goal_stop_reached(5, "5", True))

    def test_brief_today_matches_reads_the_last_day_row(self):
        brief = {"days": [{"matches": 1}, {"matches": 2}, {"matches": 5}]}
        self.assertEqual(brief_today_matches(brief), 5)
        self.assertIsNone(brief_today_matches(None))
        self.assertIsNone(brief_today_matches({}))
        self.assertIsNone(brief_today_matches({"days": []}))
        self.assertIsNone(brief_today_matches({"days": [{"wins": 2}]}))
        self.assertIsNone(brief_today_matches({"days": ["bad"]}))
        self.assertIsNone(brief_today_matches("nope"))
        self.assertEqual(brief_today_matches({"days": [{"matches": "3"}]}), 3)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_stop_at_goal_defaults_off_and_round_trips(self):
        self.assertIs(resources.SETTINGS_DEFAULTS["stop_at_goal"], False)
        loaded = resources.load_settings()
        self.assertIs(loaded["stop_at_goal"], False)
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     stop_at_goal=True, match_goal=10))
        loaded = resources.load_settings()
        self.assertIs(loaded["stop_at_goal"], True)
        self.assertEqual(loaded["match_goal"], 10)
        # A damaged value falls back to off instead of raising.
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"stop_at_goal": "yes"}')
        self.assertIs(resources.load_settings()["stop_at_goal"], False)


class WiringTests(unittest.TestCase):
    def test_settings_page_has_the_toggle_and_it_saves(self):
        source = read("vanta", "ui", "pages", "settings.py")
        self.assertIn('self.goal_stop_row = SettingRow(session.body, app.t("settings.goal_stop")', source)
        self.assertIn('app.settings.get("stop_at_goal", False)', source)
        self.assertIn("self.goal_stop_row.attach(self.goal_stop_toggle)", source)
        self.assertIn("self.tilt_row, self.goal_stop_row,", source)
        self.assertIn('self.app.settings["stop_at_goal"] = bool(value)', source)

    def test_a_decided_match_at_the_goal_clears_the_next_match(self):
        source = read("vanta", "ui", "ui_session.py")
        self.assertIn("def _goal_stop(self):", source)
        self.assertIn("if pending and finished and self._goal_stop():", source)
        self.assertIn("pending = False", source)
        self.assertIn('self.app.settings.get("stop_at_goal", False)', source)
        self.assertIn('goal_stop_reached(goal, today, True)', source)
        # The log line is written before the stop.
        self.assertIn('self.app.t("log.goal_stop", done=int(today), goal=goal)', source)
        # The rule lives in the core, not in Tk.
        self.assertIn("def goal_stop_reached(goal, matches, enabled=True):",
                      read("vanta", "core", "goal.py"))
        self.assertIn("def brief_today_matches(brief):",
                      read("vanta", "core", "goal.py"))

    def test_the_copy_exists_in_every_language(self):
        self.assertIn("daily goal reached", tr("en", "log.goal_stop", done=5, goal=5))
        for code in LANGUAGES:
            for key in ("settings.goal_stop", "settings.goal_stop_hint"):
                text = tr(code, key)
                self.assertTrue(text and text != key, (code, key))
            line = tr(code, "log.goal_stop", done=5, goal=5)
            self.assertIn("5", line)
            self.assertNotIn("{", line)


if __name__ == "__main__":
    unittest.main()
