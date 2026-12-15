"""Strong streak: the longest run of strong sessions and the run alive now."""

import unittest

from vanta.harness import (
    doctor,  # noqa: E402
    playstyle_chart,  # noqa: E402
)


class StrongStreakTest(unittest.TestCase):
    def test_every_strong_session_is_one_run(self):
        data = playstyle_chart.strong_streak([88, 74, 91, 82, 86])
        self.assertEqual(data["longest"], 5)
        self.assertEqual(data["current"], 5)
        self.assertEqual((data["from"], data["to"]), (1, 5))
        self.assertEqual(data["strong"], 5)
        self.assertEqual(data["last"], "strong")

    def test_a_weak_session_breaks_the_run(self):
        data = playstyle_chart.strong_streak([80, 85, 60, 90, 95])
        self.assertEqual(data["longest"], 2)
        self.assertEqual((data["from"], data["to"]), (1, 2))
        self.assertEqual(data["current"], 2)

    def test_a_gap_breaks_a_run_and_is_not_a_zero(self):
        data = playstyle_chart.strong_streak([80, 85, None, 90, 95, 99])
        self.assertEqual(data["longest"], 3)
        self.assertEqual((data["from"], data["to"]), (4, 6))
        self.assertEqual(data["sessions"], 6)
        self.assertEqual(data["strong"], 5)

    def test_a_gap_at_the_end_leaves_no_run_now(self):
        data = playstyle_chart.strong_streak([80, 90, 70, None])
        self.assertEqual(data["longest"], 3)
        self.assertEqual(data["current"], 0)
        self.assertEqual(data["last"], "gap")

    def test_a_weak_last_session_leaves_no_run_now(self):
        data = playstyle_chart.strong_streak([80, 90, 70, 60])
        self.assertEqual(data["longest"], 3)
        self.assertEqual(data["current"], 0)
        self.assertEqual(data["last"], "weak")

    def test_a_tie_keeps_the_first_run(self):
        data = playstyle_chart.strong_streak([80, 90, 60, 85, 95])
        self.assertEqual((data["from"], data["to"]), (1, 2))
        self.assertEqual(data["current"], 2)

    def test_a_style_with_no_strong_session_has_no_run(self):
        data = playstyle_chart.strong_streak([30, 40, 69.9])
        self.assertEqual(data["longest"], 0)
        self.assertEqual(data["current"], 0)
        self.assertIsNone(data["from"])
        self.assertEqual(data["strong"], 0)

    def test_a_style_with_no_score_has_no_streak(self):
        self.assertIsNone(playstyle_chart.strong_streak([]))
        self.assertIsNone(playstyle_chart.strong_streak([None, ""]))

    def test_one_strong_session_is_a_run_of_one(self):
        data = playstyle_chart.strong_streak([75])
        self.assertEqual((data["longest"], data["current"]), (1, 1))
        self.assertEqual((data["from"], data["to"]), (1, 1))

class StrongStreakHtmlTest(unittest.TestCase):
    rows = [
        ("pyla_ball_hawk.pyla", 74.0, True, [88, 74, 91, 82, 86]),
        ("keeper.pyla", 58.0, False, [64, 58, 71, 62, 69]),
        ("chaser.pyla", 38.0, False, [42, 55, 38, 61, 47]),
        ("empty.pyla", None, False, []),
    ]

    def test_the_section_names_the_longest_run_and_the_run_now(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn('id="streak-heading"', html)
        self.assertIn('data-streak-style="pyla_ball_hawk.pyla" data-longest="5" '
                      'data-current="5"', html)
        self.assertIn("at the longest run", html)
        self.assertIn("sessions 1-5 - now 5 in a row", html)
        self.assertIn("<span>longest run</span>", html)

    def test_one_mark_per_session_and_a_text_cue(self):
        html = playstyle_chart.render(self.rows)
        self.assertEqual(html.count('class="streak-cell strong"'), 6)
        self.assertEqual(html.count('class="streak-cell weak"'), 4)
        self.assertIn("Solid marks a session at 70 or more", html)
        self.assertIn('role="img" aria-label="pyla_ball_hawk.pyla: longest strong '
                      'run 5 sessions', html)

    def test_a_weak_last_session_says_there_is_no_run_now(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn('data-streak-style="keeper.pyla" data-longest="1" '
                      'data-current="0"', html)
        self.assertIn("no run now", html)
        self.assertIn("now: none (last session is weak)", html)

    def test_a_style_without_a_strong_session_says_so(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn("no strong session yet", html)
        self.assertNotIn('data-streak-style="chaser.pyla" data-longest="0"',
                         html)

    def test_an_empty_style_gets_a_plain_gap(self):
        html = playstyle_chart.render(self.rows)
        self.assertIn("no scored session", html)

    def test_a_report_without_a_score_has_no_streak_section(self):
        html = playstyle_chart.render([("empty.pyla", None, False, [])])
        self.assertNotIn('id="streak-heading"', html)

class StrongStreakDoctorTest(unittest.TestCase):
    def test_a_chart_without_the_rule_is_named(self):
        rows = dict(doctor.doctor_report({
            "version": "0.1.51", "playstyle": True, "chart": True,
            "report": True, "peak": True, "streak": False, "logs": 1,
        }))
        self.assertEqual(rows["Streak"], "Missing - strong streak")
        self.assertIn("strong-streak report", rows["Data needed"])
        self.assertEqual(rows["Setup"], "Fix one item")

    def test_a_ready_setup_has_the_streak_row(self):
        rows = dict(doctor.doctor_report({
            "version": "0.1.51", "playstyle": True, "chart": True,
            "report": True, "peak": True, "streak": True, "logs": 1,
        }))
        self.assertEqual(rows["Streak"], "Ready - strong streak")
        self.assertEqual(rows["Setup"], "Ready")

    def test_the_source_chart_reports_the_rule(self):
        self.assertTrue(hasattr(playstyle_chart, "strong_streak"))

if __name__ == "__main__":
    unittest.main()
