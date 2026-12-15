"""The report says how repeatable a style is.

The consistency band is the share of scored sessions within ten points of the
style median. These checks read the helper, the section, the empty state and
the JSON key, so a later edit cannot drop the mark strip or count a gap as a
session outside the band.
"""

import unittest

from vanta.harness import (
    playstyle_chart,  # noqa: E402
    replay_logs,  # noqa: E402
)


class ConsistencyTest(unittest.TestCase):
    rows = [
        ("a.pyla", 80.0, True, [90, None, 80, 72, 68, 95]),
        ("b.pyla", 40.0, False, [40, 50, 30]),
    ]

    def test_band_counts_only_scored_sessions(self):
        data = playstyle_chart.consistency([90, None, 80, 72, 68, 95])
        self.assertEqual(data["scored"], 5)
        self.assertEqual(data["band"], 10)
        self.assertEqual(data["median"], 80.0)
        # 90, 80 and 72 sit within ten of 80; 68 is 12 away and 95 is outside.
        self.assertEqual(data["inside"], 3)
        self.assertEqual(data["pct"], 60.0)

    def test_empty_and_gap_only_inputs(self):
        self.assertIsNone(playstyle_chart.consistency([]))
        self.assertIsNone(playstyle_chart.consistency([None, ""]))

    def test_one_session_is_inside_its_own_band(self):
        data = playstyle_chart.consistency([64])
        self.assertEqual((data["inside"], data["scored"], data["pct"]),
                         (1, 1, 100.0))

    def test_even_count_uses_the_mean_of_the_two_middle_scores(self):
        data = playstyle_chart.consistency([60, 80])
        self.assertEqual(data["median"], 70.0)
        self.assertEqual(data["inside"], 2)

    def test_section_has_a_row_a_strip_and_a_note(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn("Consistency band", html)
        self.assertIn('href="#consistency-heading"', html)
        self.assertIn('data-consistency-style="a.pyla" data-inside="3" '
                      'data-scored="5" data-band="10"', html)
        self.assertIn('aria-label="a.pyla: 3 of 5 sessions within 10 points '
                      'of the median 80, 60 percent."', html)
        self.assertIn("<span>near the median</span>", html)
        self.assertIn("3 of 5 · median 80", html)

    def test_strip_marks_inside_outside_and_the_gap(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn('data-score="95" data-inside="0"', html)
        self.assertIn('data-score="90" data-inside="1"', html)
        self.assertIn('class="recent-gap" data-session="2"', html)

    def test_tag_names_the_band_width(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn('<span class="recent-tag up">steady</span>', html)
        wide = playstyle_chart.render([("d.pyla", 10.0, False, [95, 20, 90, 15, 45])])
        self.assertIn('<span class="recent-tag down">wide</span>', wide)
        mixed = playstyle_chart.render([("e.pyla", 10.0, False, [90, 90, 60, 90, 60])])
        self.assertIn('<span class="recent-tag level">mixed</span>', mixed)

    def test_a_style_without_a_score_is_a_gap_not_a_zero(self):
        html = playstyle_chart.render([("c.pyla", None, False, [None])])
        self.assertNotIn("Consistency band", html)
        html = playstyle_chart.render(self.rows + [("c.pyla", None, False, [])])
        self.assertIn('data-consistency-style="c.pyla">'
                      '<div class="name">c.pyla</div>'
                      '<div class="ret-gap">no scored session</div>', html)

    def test_json_carries_the_band(self):
        row = ("a.pyla", "12", "3%", 0, 0, "41%", 80.0, "yes")
        payload = replay_logs._json_style(row, [90, None, 80, 72, 68, 95])
        self.assertEqual(payload["consistency"], {
            "band": 10, "median": 80.0, "inside": 3, "scored": 5, "pct": 60.0,
        })
        empty = replay_logs._json_style(row, [])
        self.assertIsNone(empty["consistency"])

if __name__ == "__main__":
    unittest.main()
