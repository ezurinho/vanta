"""The strong-session rate compares the two halves of the same style history."""

import unittest

from vanta.harness import playstyle_chart  # noqa: E402


class RateTest(unittest.TestCase):
    def test_the_rate_counts_sessions_at_or_above_seventy(self):
        self.assertEqual(playstyle_chart.strong_rate([70, 69.9, 100]), 66.7)

    def test_an_empty_list_has_no_rate(self):
        self.assertIsNone(playstyle_chart.strong_rate([]))
        self.assertIsNone(playstyle_chart.strong_rate([None, ""]))

    def test_two_halves_keep_the_older_and_newer_rate(self):
        data = playstyle_chart.retention([80, 60, 90, 70])
        self.assertEqual(data["older"], 50.0)
        self.assertEqual(data["newer"], 100.0)
        self.assertEqual(data["delta"], 50.0)
        self.assertEqual(data["sessions"], 4)
        self.assertEqual(data["threshold"], 70)

    def test_one_session_cannot_split_into_halves(self):
        self.assertIsNone(playstyle_chart.retention([90]))

    def test_spread_uses_the_scored_sessions_only(self):
        self.assertEqual(playstyle_chart.spread([80, 60, None, 90]), 30)
        self.assertIsNone(playstyle_chart.spread([90]))

    def test_the_chart_draws_the_spread_for_each_style(self):
        html = playstyle_chart.render([
            ("move.pyla", 80.0, True, [80, 60, 90, 70]),
        ])
        self.assertIn("Score spread by playstyle", html)
        self.assertIn('data-spread="move.pyla"', html)
        self.assertIn('style="width:30%"', html)

class RetentionRenderTest(unittest.TestCase):
    def test_the_chart_draws_two_flat_bars_per_style(self):
        html = playstyle_chart.render([
            ("move.pyla", 80.0, True, [80, 60, 90, 70]),
            ("still.pyla", 40.0, False, [40, 50, 60, 30]),
        ])
        self.assertIn("Strong-session rate", html)
        self.assertIn("older", html)
        self.assertIn("newer", html)
        self.assertIn("style=\"width:50%\"", html)
        self.assertIn("style=\"width:100%\"", html)
        self.assertIn("made by ezur", html)
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

    def test_a_style_with_one_session_gets_a_gap(self):
        html = playstyle_chart.render([("move.pyla", 80.0, False, [80])])
        # Scope the check to the retention section: the new session-coverage
        # bar may be full while the retention rate still has no two halves.
        retention = html.split('<h2 id="retention-heading">', 1)[1].split("</section>", 1)[0]
        self.assertIn("needs two scored sessions", retention)
        self.assertNotIn('class="bar good" style="width:100%"', retention)
        self.assertNotIn('class="bar bad" style="width:100%"', retention)

    def test_a_three_column_chart_keeps_the_old_layout(self):
        html = playstyle_chart.render([("move.pyla", 80.0, False)])
        self.assertNotIn("Strong-session rate", html)

if __name__ == "__main__":
    unittest.main(verbosity=2)
