"""The three-run floor and the session ledger use the same scored sessions."""

import unittest

from vanta.harness import playstyle_chart  # noqa: E402


class FloorTest(unittest.TestCase):
    def test_the_floor_is_the_mean_of_the_three_lowest_scores(self):
        data = playstyle_chart.floor_score([90, 10, 80, 30, 70])
        self.assertEqual(data, {"score": 36.7, "used": 3, "total": 5})

    def test_scores_outside_the_range_are_clamped_by_the_old_geometry(self):
        self.assertEqual(playstyle_chart.geometry(150)["width"], 600)
        self.assertEqual(playstyle_chart.geometry(-5)["width"], 0)

    def test_fewer_than_three_runs_use_what_exists(self):
        self.assertEqual(playstyle_chart.floor_score([50])["used"], 1)
        self.assertEqual(playstyle_chart.floor_score([50, 10])["score"], 30.0)

    def test_unscored_sessions_do_not_enter_the_floor(self):
        data = playstyle_chart.floor_score([90, None, "", 30, 10])
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["score"], 43.3)

    def test_no_score_has_no_floor(self):
        self.assertIsNone(playstyle_chart.floor_score([]))
        self.assertIsNone(playstyle_chart.floor_score([None, ""]))

    def test_the_highest_floor_names_the_best_style(self):
        rows = [
            ("move.pyla", 40.0, False, [90, 10, 80, 30]),
            ("quiet.pyla", 50.0, True, [50, 52, 49, 51]),
            ("empty.pyla", None, False, []),
        ]
        self.assertEqual(playstyle_chart.best_floor(rows), ("quiet.pyla", 50.0))
        self.assertIsNone(playstyle_chart.best_floor([]))

    def test_the_chart_draws_a_flat_bar_count_and_summary(self):
        html = playstyle_chart.render([
            ("move.pyla", 30.0, False, [90, 10, 80, 30]),
        ])
        self.assertIn("Three-run floor", html)
        self.assertIn('data-floor="move.pyla"', html)
        self.assertIn('data-floor-score="40"', html)
        self.assertIn('style="width:40%"', html)
        self.assertIn("3 of 4 runs", html)
        self.assertIn("<span>best three-run floor</span><b>move.pyla (40%)</b>", html)
        self.assertIn("three-run floor 40 percent", html)

    def test_a_style_without_a_score_gets_a_gap_not_a_zero(self):
        html = playstyle_chart.render([
            ("move.pyla", 80.0, True, [90, 80]),
            ("empty.pyla", None, False, []),
        ])
        self.assertIn('data-floor="empty.pyla"', html)
        self.assertIn("needs one scored session", html)
        self.assertNotIn('data-floor="empty.pyla" data-floor-score', html)

    def test_fewer_than_three_runs_says_so(self):
        html = playstyle_chart.render([("one.pyla", 80.0, False, [80])])
        self.assertIn("1 of 1 runs - needs 3", html)

class BandTest(unittest.TestCase):
    def test_bands_have_words_not_only_colour(self):
        self.assertEqual(playstyle_chart.band_label(70), "strong")
        self.assertEqual(playstyle_chart.band_label(69.9), "middle")
        self.assertEqual(playstyle_chart.band_label(40), "middle")
        self.assertEqual(playstyle_chart.band_label(39.9), "weak")
        self.assertEqual(playstyle_chart.band_label(None), "no score")

class LedgerTest(unittest.TestCase):
    def test_the_ledger_keeps_order_and_unscored_gaps(self):
        rows = [("move.pyla", 30.0, False, [90, None, 80])]
        self.assertEqual(playstyle_chart.ledger(rows), [
            ("move.pyla", 1, 90.0, "strong"),
            ("move.pyla", 2, None, "no score"),
            ("move.pyla", 3, 80.0, "strong"),
        ])

    def test_the_table_has_a_caption_headers_and_a_dash_for_no_score(self):
        html = playstyle_chart.render([
            ("move.pyla", 30.0, False, [90, None, 80]),
        ])
        self.assertIn('<table class="ledger">', html)
        self.assertIn("<caption>Session scores by playstyle</caption>", html)
        for heading in ("Playstyle", "Session", "Score", "Band"):
            self.assertIn('scope="col">%s</th>' % heading, html)
        self.assertIn("<td>-</td><td>no score</td>", html)
        self.assertIn('data-ledger-style="move.pyla" data-session="2"', html)

    def test_the_table_is_the_text_alternative_and_is_linked(self):
        html = playstyle_chart.render([("move.pyla", 30.0, False, [90, 80])])
        self.assertIn('href="#session-ledger"', html)
        self.assertIn('id="session-ledger"', html)
        self.assertIn("text alternative", html)

    def test_a_page_without_scores_has_no_empty_ledger(self):
        html = playstyle_chart.render([("empty.pyla", None, False, [None])])
        self.assertNotIn('<table class="ledger">', html)
        self.assertNotIn('href="#session-ledger"', html)

    def test_the_new_sections_keep_the_flat_policy(self):
        html = playstyle_chart.render([
            ("move.pyla", 30.0, False, [90, 10, 80, 30]),
        ])
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

if __name__ == "__main__":
    unittest.main(verbosity=2)
