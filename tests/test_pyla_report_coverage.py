"""The report says how many saved sessions have a score."""

import unittest

from vanta.harness import playstyle_chart  # noqa: E402


class CoverageTest(unittest.TestCase):
    rows = [
        ("a.pyla", 80.0, True, [90, None, 80]),
        ("b.pyla", 40.0, False, [40, 50]),
    ]

    def test_coverage_counts_the_gap(self):
        self.assertEqual(playstyle_chart.coverage(self.rows), [
            ("a.pyla", 2, 3, 1),
            ("b.pyla", 2, 2, 0),
        ])
        self.assertEqual(playstyle_chart.coverage([]), [])

    def test_partial_data_names_scored_and_total(self):
        info = playstyle_chart.report_status(self.rows)
        self.assertTrue(info["ready"])
        self.assertEqual(info["scored"], 4)
        self.assertEqual(info["sessions"], 4)
        self.assertEqual(info["total_sessions"], 5)
        self.assertEqual(info["gaps"], 1)
        self.assertEqual(info["coverage"], 80.0)
        self.assertEqual(info["state"], "partial")

    def test_partial_data_is_visible_and_has_the_next_step(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn("Partial data", html)
        self.assertIn('class="status partial" role="status"', html)
        self.assertIn("4 of 5 sessions scored", html)
        self.assertIn("Replay the 1 session with no score", html)

    def test_coverage_section_has_a_row_label_and_a_total(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn("Session coverage", html)
        self.assertIn('data-coverage-style="a.pyla" data-scored="2" data-total="3"', html)
        self.assertIn('aria-label="a.pyla: 2 of 3 sessions scored, 66.7 percent, 1 gap."', html)
        self.assertIn("2 of 3 sessions", html)
        self.assertIn("1 gap", html)
        self.assertIn("4 of 5 sessions scored (80%)", html)

    def test_a_full_report_is_ready_without_a_partial_warning(self):
        rows = [("a.pyla", 80.0, True, [90, 80])]
        info = playstyle_chart.report_status(rows)
        self.assertEqual(info["state"], "ready")
        self.assertEqual(info["gaps"], 0)
        html = playstyle_chart.render(rows)
        self.assertIn("Report ready", html)
        self.assertNotIn("Partial data", html)
        self.assertIn("Every saved session has a score.", html)
        self.assertIn("2 of 2 sessions scored (100%)", html)

    def test_no_score_keeps_the_empty_state_and_no_coverage_section(self):
        html = playstyle_chart.render([("empty.pyla", None, False, [])])
        self.assertIn("No data", html)
        self.assertNotIn("Session coverage", html)
        self.assertIn("No session has a score yet.", html)

    def test_the_cover_and_state_card_are_present(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn('class="cover"', html)
        self.assertIn('class="state-card" aria-label="Report state"', html)
        self.assertIn('class="state-metric"', html)
        self.assertIn("Playstyle report / 58", html)
        self.assertIn("made by ezur", html)

    def test_the_page_is_still_flat(self):
        html = playstyle_chart.render(self.rows)
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

    def test_the_phone_layout_stacks_the_cover_and_coverage(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn("@media (max-width: 480px)", html)
        self.assertIn(".coverage-row { grid-template-columns: 1fr 48px;", html)
        self.assertIn(".cover { grid-template-columns: 1fr;", html)

if __name__ == "__main__":
    unittest.main()
