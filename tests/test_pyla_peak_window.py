"""Peak form: the best three-session mean and the gap to the latest three."""

import unittest

from vanta.harness import (
    doctor,  # noqa: E402
    playstyle_chart,  # noqa: E402
)


class PeakWindowTest(unittest.TestCase):
    def test_the_best_run_names_its_sessions_and_the_latest_gap(self):
        data = playstyle_chart.peak_window([50, 60, 70, 40, 80, 90, 30])
        self.assertEqual(data["mean"], 70)
        self.assertEqual((data["from"], data["to"]), (4, 6))
        self.assertEqual(data["window"], [40.0, 80.0, 90.0])
        self.assertEqual(data["current"], 66.7)
        self.assertEqual(data["delta"], -3.3)

    def test_a_gap_breaks_a_run_and_is_not_a_zero(self):
        self.assertIsNone(playstyle_chart.peak_window([80, None, 90, 95]))
        data = playstyle_chart.peak_window([80, 85, None, 90, 95, 99])
        self.assertEqual(data["mean"], 94.7)
        self.assertEqual((data["from"], data["to"]), (4, 6))

    def test_fewer_than_three_scored_sessions_have_no_peak(self):
        self.assertIsNone(playstyle_chart.peak_window([70, 80]))
        self.assertIsNone(playstyle_chart.peak_window([70, None, 80]))

    def test_the_latest_window_can_hold_a_gap(self):
        data = playstyle_chart.peak_window([70, 80, 90, 60, 65])
        self.assertEqual(data["mean"], 80)
        data = playstyle_chart.peak_window([70, 80, 90, 60, 65, None])
        self.assertIsNone(data["current"])
        self.assertIsNone(data["delta"])

    def test_a_tie_keeps_the_first_window(self):
        data = playstyle_chart.peak_window([70, 70, 70, 70])
        self.assertEqual((data["from"], data["to"]), (1, 3))

    def test_an_empty_style_has_no_peak(self):
        self.assertIsNone(playstyle_chart.peak_window([]))
        self.assertIsNone(playstyle_chart.peak_window([None, None]))

class PeakHtmlTest(unittest.TestCase):
    def test_the_section_shows_the_mean_and_the_gap(self):
        rows = [("pyla_ball_hawk.pyla", 30, True, [50, 60, 70, 40, 80, 90, 30])]
        html = playstyle_chart.render(rows)
        self.assertIn('id="peak-heading"', html)
        self.assertIn('data-peak="70"', html)
        self.assertIn('data-now="66.7"', html)
        self.assertIn("peak mean", html)
        self.assertIn("sessions 4-6", html)

    def test_the_summary_names_the_best_peak_style(self):
        rows = [("alpha", 10, True, [50, 60, 70]),
                ("beta", 10, True, [90, 95, 99])]
        data = playstyle_chart.summary(rows)
        self.assertEqual(data["peak"], ("beta", 94.7))
        html = playstyle_chart.render(rows)
        self.assertIn("best peak window", html)
        self.assertIn("beta (95%)", html)

    def test_a_style_without_a_run_gets_a_plain_gap(self):
        rows = [("alpha", 30, True, [80, 90, 95]),
                ("pyla_ball_hawk.pyla", 30, True, [80, None, 90, 95])]
        html = playstyle_chart.render(rows)
        self.assertIn("needs three scored sessions in a row", html)
        self.assertIn('id="peak-heading"', html)

    def test_a_report_without_any_run_has_no_peak_section(self):
        rows = [("pyla_ball_hawk.pyla", 30, True, [80, None, 90, 95])]
        html = playstyle_chart.render(rows)
        self.assertNotIn('id="peak-heading"', html)

class PeakDoctorTest(unittest.TestCase):
    def test_a_chart_without_the_peak_rule_is_named(self):
        rows = dict(doctor.doctor_report({
            "version": "0.1.49", "playstyle": True, "chart": True,
            "report": True, "peak": False, "logs": 1,
        }))
        self.assertEqual(rows["Peak"], "Missing - peak window")
        self.assertIn("peak-window report", rows["Data needed"])
        self.assertEqual(rows["Setup"], "Fix one item")

    def test_a_ready_setup_has_the_peak_row(self):
        rows = dict(doctor.doctor_report({
            "version": "0.1.49", "playstyle": True, "chart": True,
            "report": True, "peak": True, "logs": 1,
        }))
        self.assertEqual(rows["Peak"], "Ready - peak window")
        self.assertEqual(rows["Setup"], "Ready")

if __name__ == "__main__":
    unittest.main()
