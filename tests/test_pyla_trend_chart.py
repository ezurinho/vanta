"""The score trend fits the same sessions as the timeline and the ledger."""

import unittest

from vanta.harness import playstyle_chart  # noqa: E402


class SlopeTest(unittest.TestCase):
    def test_a_rising_series_has_a_positive_slope(self):
        self.assertEqual(playstyle_chart.session_slope([10, 20, 30]), {
            "slope": 10.0,
            "direction": "rising",
            "sessions": 3,
            "from": 10.0,
            "to": 30.0,
        })

    def test_a_falling_series_has_a_negative_slope(self):
        data = playstyle_chart.session_slope([90, 80, 70])
        self.assertEqual(data["slope"], -10.0)
        self.assertEqual(data["direction"], "falling")
        self.assertEqual((data["from"], data["to"]), (90.0, 70.0))

    def test_a_flat_series_is_not_a_rise(self):
        data = playstyle_chart.session_slope([50, 50, 50])
        self.assertEqual(data["slope"], 0.0)
        self.assertEqual(data["direction"], "flat")
        self.assertNotEqual(str(data["slope"]), "-0.0")

    def test_one_session_has_no_slope(self):
        self.assertIsNone(playstyle_chart.session_slope([80]))
        self.assertIsNone(playstyle_chart.session_slope([]))
        self.assertIsNone(playstyle_chart.session_slope([None, ""]))

    def test_a_gap_keeps_its_session_position(self):
        data = playstyle_chart.session_slope([None, 10, "", 30])
        self.assertEqual(data["slope"], 10.0)
        self.assertEqual(data["sessions"], 2)
        self.assertEqual((data["from"], data["to"]), (10.0, 30.0))

    def test_the_smallest_rising_slope_is_one_point(self):
        self.assertEqual(playstyle_chart.trend_direction(1.0), "rising")
        self.assertEqual(playstyle_chart.trend_direction(0.9), "flat")
        self.assertEqual(playstyle_chart.trend_direction(-1.0), "falling")

class BestTrendTest(unittest.TestCase):
    def test_the_highest_slope_names_the_style(self):
        rows = [
            ("steady.pyla", 50.0, False, [50, 50, 50]),
            ("rising.pyla", 40.0, False, [10, 40, 70]),
            ("empty.pyla", None, False, []),
        ]
        self.assertEqual(playstyle_chart.best_trend(rows), ("rising.pyla", 30.0))

    def test_a_page_without_a_rise_has_no_steepest_rise(self):
        rows = [
            ("steady.pyla", 50.0, False, [50, 50, 50]),
            ("falling.pyla", 40.0, False, [70, 50, 30]),
        ]
        self.assertIsNone(playstyle_chart.best_trend(rows))
        self.assertIsNone(playstyle_chart.best_trend([]))

class TrendHtmlTest(unittest.TestCase):
    def test_the_section_has_a_value_a_direction_and_a_fit(self):
        html = playstyle_chart.render([
            ("rising.pyla", 40.0, False, [10, 40, 70]),
        ])
        self.assertIn("Score trend", html)
        self.assertIn('data-trend-style="rising.pyla" data-slope="30" '
                      'data-direction="rising"', html)
        self.assertIn("<b>+30</b><span>points per session</span>", html)
        self.assertIn('<span class="trend-tag rising">rising</span>', html)
        self.assertIn("fit 10 to 70 over 3 sessions", html)
        self.assertIn("<span>steepest rise</span><b>rising.pyla (+30/session)</b>", html)

    def test_one_session_gets_a_gap_not_a_zero(self):
        html = playstyle_chart.render([
            ("one.pyla", 80.0, False, [80]),
        ])
        self.assertIn('data-trend-style="one.pyla"', html)
        self.assertIn("needs two scored sessions", html)
        self.assertNotIn('data-trend-style="one.pyla" data-slope', html)

    def test_the_timeline_carries_the_trend_in_its_label(self):
        html = playstyle_chart.render([
            ("rising.pyla", 40.0, False, [10, 40, 70]),
        ])
        self.assertIn('aria-label="rising.pyla: 3 sessions. Scores from 10 to 70. '
                      'Trend rising, +30 points per session."', html)
        self.assertIn('class="spark-fit"', html)

    def test_one_session_has_no_fit_line(self):
        html = playstyle_chart.render([
            ("one.pyla", 80.0, False, [80]),
        ])
        self.assertNotIn('class="spark-fit"', html)
        self.assertIn('aria-label="one.pyla: one scored session. A trend needs two."', html)

    def test_the_contents_list_reaches_the_trend_and_the_ledger(self):
        html = playstyle_chart.render([
            ("rising.pyla", 40.0, False, [10, 40, 70]),
        ])
        self.assertIn('href="#trend-heading"', html)
        self.assertIn('id="trend-heading"', html)
        self.assertIn('href="#session-ledger"', html)
        self.assertIn('id="contents"', html)

    def test_the_trend_keeps_the_flat_policy(self):
        html = playstyle_chart.render([
            ("rising.pyla", 40.0, False, [10, 40, 70]),
        ])
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

class HeadlineTest(unittest.TestCase):
    def test_the_headline_names_the_best_floor_once(self):
        text = playstyle_chart.headline([
            ("move.pyla", 30.0, False, [90, 10, 80]),
        ])
        self.assertIn("move.pyla has the best three-run floor", text)
        self.assertEqual(text.count("move.pyla"), 1)

    def test_an_empty_page_says_what_is_missing(self):
        self.assertIn("No session has a score yet",
                      playstyle_chart.headline([("empty.pyla", None, False, [])]))

if __name__ == "__main__":
    unittest.main(verbosity=2)
