"""0.7.5: the sitting today on the Home week brief.

The week brief already answers how the last seven days went. These tests
hold the smaller question a player asks before pressing Start:

* session_stats counts only decided matches of the local day (wins, losses,
  rate) and ignores draws, failed runs and other days;
* the minutes are the span between the first and last decided match today,
  at least one minute, and zero without matches;
* a day without decided matches is unknown, never a false zero;
* session_line is the compact text for the clipboard;
* week_brief carries the `today` block, the Home page paints it and the copy
  exists in all three languages.
"""
import io
import os
import time
import unittest

from vanta.core.history_week import week_brief
from vanta.core.session_stats import session_line, session_stats
from vanta.ui.i18n import LANGUAGES, tr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with io.open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def stamp(day, hour, minute, second=0):
    return time.mktime((2026, 12, day, hour, minute, second, 0, 0, -1))


NOW = stamp(21, 18, 0, 0)


def entries():
    return [
        {"result": "win", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp(21, 16, 0)))},
        {"result": "loss", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp(21, 16, 20)))},
        {"result": "win", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp(21, 16, 48)))},
        {"result": "draw", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp(21, 16, 10)))},
        {"result": "error", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp(21, 16, 12)))},
        {"result": "win", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp(20, 23, 0)))},
        {"result": "win", "when": "garbage"},
        "junk",
    ]


class SessionStatsTests(unittest.TestCase):
    def test_only_today_decided_matches_count(self):
        stats = session_stats(entries(), now=NOW)
        self.assertEqual((stats["wins"], stats["losses"], stats["matches"]), (2, 1, 3))
        self.assertAlmostEqual(stats["rate"], 2 / 3.0)
        self.assertTrue(stats["known"])
        self.assertEqual(stats["date"], "2026-12-21")

    def test_minutes_are_the_span_between_first_and_last_match(self):
        stats = session_stats(entries(), now=NOW)
        # 16:00:00 to 16:48:00 is 48 minutes.
        self.assertEqual(stats["minutes"], 48)

    def test_a_short_sitting_is_at_least_one_minute(self):
        one = [{"result": "win", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp(21, 17, 0)))}]
        self.assertEqual(session_stats(one, now=NOW)["minutes"], 1)

    def test_no_decided_matches_today_is_unknown_not_zero(self):
        stats = session_stats(entries()[:0], now=NOW)
        self.assertIsNone(stats["rate"])
        self.assertFalse(stats["known"])
        self.assertEqual(stats["minutes"], 0)
        self.assertEqual(session_stats(None, now=NOW)["matches"], 0)
        self.assertEqual(session_stats("nope", now=NOW)["matches"], 0)

    def test_line_text(self):
        self.assertEqual(session_line(session_stats(entries(), now=NOW)),
                         "today \u00b7 2W 1L \u00b7 67% \u00b7 48 min")
        self.assertEqual(session_line({}), "today \u00b7 no decided matches yet")
        self.assertEqual(session_line(None), "today \u00b7 no decided matches yet")

    def test_week_brief_carries_today_and_home_paints_it(self):
        brief = week_brief(entries=entries(), trophies=[], now=NOW)
        self.assertIn("today", brief)
        self.assertEqual(brief["today"]["matches"], 3)
        self.assertEqual(brief["today"]["minutes"], 48)
        source = read("vanta", "ui", "pages", "home.py")
        self.assertIn("self.today", source)
        self.assertIn("def _paint_today", source)
        self.assertIn('app.t("home.brief.today"', source)

    def test_the_copy_exists_in_every_language(self):
        self.assertEqual(
            tr("en", "home.brief.today", wins=2, losses=1, rate=67, minutes=48),
            "today \u00b7 2W 1L \u00b7 67% \u00b7 48 min")
        for code in LANGUAGES:
            text = tr(code, "home.brief.today", wins=2, losses=1, rate=67, minutes=48)
            self.assertTrue(text and text != "home.brief.today", code)
            for placeholder in ("2", "1", "67%", "48 min"):
                self.assertIn(placeholder, text, (code, placeholder))


if __name__ == "__main__":
    unittest.main()
