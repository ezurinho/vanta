"""The recent-form block reads the last five sessions, gaps included."""

import unittest

from vanta.harness import playstyle_chart  # noqa: E402


class RecentFormTest(unittest.TestCase):
    def test_last_five_sessions_and_their_mean(self):
        data = playstyle_chart.recent_form([90, 80, 70, 60, 50, 40])
        self.assertEqual(data["window"], [80, 70, 60, 50, 40])
        self.assertEqual(data["mean"], 60.0)
        self.assertEqual(data["sessions"], 6)
        self.assertEqual(data["gaps"], 0)

    def test_a_short_history_uses_what_it_has(self):
        data = playstyle_chart.recent_form([75, 65])
        self.assertEqual(data["window"], [75, 65])
        self.assertEqual(data["mean"], 70.0)

    def test_the_tag_compares_the_mean_with_the_style_median(self):
        data = playstyle_chart.recent_form([90, 90, 80, 40, 30])
        self.assertEqual(data["median"], 80.0)
        self.assertEqual(data["mean"], 66.0)
        self.assertEqual(data["delta"], -14.0)
        self.assertEqual(data["direction"], "down")

    def test_a_gap_in_the_window_stays_a_gap(self):
        data = playstyle_chart.recent_form([80, None, 60, 40, 20, 90])
        self.assertEqual(data["window"], [None, 60, 40, 20, 90])
        self.assertEqual(data["mean"], 52.5)
        self.assertEqual(data["gaps"], 1)
        self.assertEqual(len(data["scored"]), 4)

    def test_a_window_with_only_gaps_has_no_mean(self):
        data = playstyle_chart.recent_form([90, None, None, None, None, None])
        self.assertIsNone(data["mean"])
        self.assertEqual(data["direction"], "none")
        self.assertEqual(data["gaps"], 5)

    def test_no_score_at_all_has_no_block(self):
        self.assertIsNone(playstyle_chart.recent_form([None, "", None]))
        self.assertIsNone(playstyle_chart.recent_form([]))

    def test_the_section_is_visible_and_has_a_text_alternative(self):
        html = playstyle_chart.render([("a.pyla", 80.0, True, [90, 80, 70, 60, 50])])
        self.assertIn('id="recent-heading"', html)
        self.assertIn('data-recent-style="a.pyla"', html)
        self.assertIn('data-mean="70"', html)
        self.assertIn('class="recent-mean"', html)
        self.assertIn("recent mean", html)
        self.assertIn("a.pyla: last 5 sessions, mean 70 percent", html)

    def test_a_style_without_a_score_gets_a_named_gap(self):
        html = playstyle_chart.render([("empty.pyla", None, False, [])])
        self.assertNotIn('id="recent-heading"', html)
        html = playstyle_chart.render([
            ("a.pyla", 80.0, True, [90, 80]),
            ("empty.pyla", None, False, []),
        ])
        self.assertIn("empty.pyla", html)
        self.assertIn('id="recent-heading"', html)

    def test_the_phone_layout_has_its_own_row_shape(self):
        html = playstyle_chart.render([("a.pyla", 80.0, True, [90, 80])])
        self.assertIn(".recent-row { grid-template-columns: 1fr 72px;", html)
        self.assertIn(".recent-bars { grid-column: 1;", html)

    def test_the_ledger_names_the_bands(self):
        html = playstyle_chart.render([("a.pyla", 80.0, True, [90, 30])])
        self.assertIn("Bands: 1 strong, 0 middle, 1 weak, 0 no score.", html)

if __name__ == "__main__":
    unittest.main()
