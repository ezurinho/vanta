"""Recovery after a weak session is a sequence metric, not an average."""

import unittest

from vanta.harness import playstyle_chart  # noqa: E402


class RecoveryTest(unittest.TestCase):
    def test_a_weak_session_followed_by_a_strong_one_counts(self):
        data = playstyle_chart.recovery([80, 30, 75, 20, 40])
        self.assertEqual(data["weak"], 2)
        self.assertEqual(data["followed"], 2)
        self.assertEqual(data["recovered"], 1)
        self.assertEqual(data["rate"], 50.0)

    def test_a_weak_session_at_the_end_has_no_next_session(self):
        data = playstyle_chart.recovery([70, 20])
        self.assertEqual(data["weak"], 1)
        self.assertEqual(data["followed"], 0)
        self.assertIsNone(data["rate"])

    def test_no_weak_session_has_no_recovery(self):
        data = playstyle_chart.recovery([70, 80, 40])
        self.assertEqual(data["weak"], 0)
        self.assertIsNone(data["rate"])

    def test_empty_scores_have_no_recovery(self):
        self.assertIsNone(playstyle_chart.recovery([]))
        self.assertIsNone(playstyle_chart.recovery([None, ""]))

    def test_unscored_sessions_are_skipped_for_the_next_scored_session(self):
        data = playstyle_chart.recovery([30, None, 80])
        self.assertEqual(data["recovered"], 1)
        self.assertEqual(data["rate"], 100.0)

    def test_the_chart_shows_a_flat_bar_and_a_count(self):
        html = playstyle_chart.render([
            ("move.pyla", 30.0, False, [80, 30, 75, 20, 40]),
        ])
        self.assertIn("Recovery after a weak session", html)
        self.assertIn('data-recovery="move.pyla"', html)
        self.assertIn('data-rate="50"', html)
        self.assertIn('style="width:50%"', html)
        self.assertIn("1 of 2 weak runs", html)
        self.assertIn('role="img"', html)
        self.assertIn("50 percent recovery", html)

    def test_a_style_without_a_weak_session_gets_a_gap_not_a_zero(self):
        html = playstyle_chart.render([("quiet.pyla", 80.0, False, [80, 90])])
        self.assertIn("no weak session under 40", html)
        self.assertNotIn('data-recovery="quiet.pyla" data-rate', html)

    def test_the_recovery_section_keeps_the_flat_policy(self):
        html = playstyle_chart.render([
            ("move.pyla", 30.0, False, [80, 30, 75, 20, 40]),
        ])
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

if __name__ == "__main__":
    unittest.main(verbosity=2)
