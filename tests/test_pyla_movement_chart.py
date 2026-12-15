"""The chart widths follow the counts, and a missing row is a gap."""

import contextlib
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

from vanta.harness import (
    bundled_playstyle,
    check_env,  # noqa: E402
    movement_chart,  # noqa: E402
)


class ChartGeometry(unittest.TestCase):
    def test_widths_follow_the_counts(self):
        bar = movement_chart.geometry(8, 4, 2, track=600)
        self.assertEqual(bar["moved"], 300)
        self.assertEqual(bar["allowed"], 150)
        self.assertEqual(bar["refused"], 150)
        self.assertEqual(
            bar["moved"] + bar["allowed"] + bar["refused"], bar["track"])

    def test_zero_frames_show_a_gap_not_a_zero_bar(self):
        self.assertIsNone(movement_chart.geometry(0, 0, 0))
        html = movement_chart.render([("nothing", 0, 0, 0)])
        self.assertIn("no frames", html)
        self.assertIn('class="track gap"', html)
        self.assertNotIn("0 of 0 frames held", html)

    def test_a_missing_movement_row_is_a_gap(self):
        report = (
            "MOVEMENT ball_free: 1 held (0 allowed, 1 refused) of 8 frames.\n"
            "MOVEMENT enemy_close: 0 held (0 allowed, 0 refused) of 8 frames.\n"
        )
        scenarios = ["ball_free", "enemy_close", "holding_ball"]
        rows = movement_chart.parse_movement_rows(report, scenarios)
        self.assertEqual(rows[0], ("ball_free", 8, 1, 0))
        self.assertEqual(rows[1], ("enemy_close", 8, 0, 0))
        self.assertEqual(rows[2], ("holding_ball", None, None, None))

        html = movement_chart.render(rows)
        self.assertIn('<div class="name">holding_ball</div>', html)
        self.assertIn("no MOVEMENT row", html)
        self.assertIn('class="track gap"', html)
        self.assertNotIn("0 of 0 frames held", html)
        self.assertEqual(html.count('class="row missing"'), 1)

    def test_a_line_for_an_unknown_scenario_gets_no_slot(self):
        report = "MOVEMENT ghost: 0 held (0 allowed, 0 refused) of 8 frames.\n"
        rows = movement_chart.parse_movement_rows(report, ["ball_free"])
        self.assertEqual(rows, [("ball_free", None, None, None)])

    def test_a_held_frame_beyond_the_count_is_clamped(self):
        bar = movement_chart.geometry(4, 9, 9, track=600)
        self.assertEqual(bar["moved"], 0)
        self.assertEqual(bar["allowed"] + bar["refused"], 600)

    def test_the_page_is_flat(self):
        html = movement_chart.render([("a", 8, 4, 2)])
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

    def test_the_summary_counts_frames_and_names_the_worst_stall(self):
        rows = [("idle", 8, 8, 2), ("gap", None, None, None),
                ("run", 4, 0, 0)]
        data = movement_chart.summary(rows)
        self.assertEqual(data["scenarios"], 3)
        self.assertEqual(data["missing"], 1)
        self.assertEqual(data["frames"], 12)
        self.assertEqual(data["moved"], 4)
        self.assertEqual(data["allowed"], 2)
        self.assertEqual(data["refused"], 6)
        self.assertEqual(data["worst"], ("idle", 6))

        html = movement_chart.render(rows)
        self.assertIn("worst refused hold", html)
        self.assertIn("idle (6)", html)
        self.assertIn("missing rows", html)
        self.assertLess(html.index('class="summary"'), html.index('class="legend"'))
        self.assertNotIn(">#1f6f43<", html)
        self.assertNotIn('"&gt;held', html)

    def test_the_table_view_lists_the_same_rows(self):
        rows = [("run", 8, 0, 0), ("stall", 8, 8, 2),
                ("gap", None, None, None)]
        html = movement_chart.render(rows)
        self.assertIn('<details class="data-table">', html)
        self.assertIn("<summary>table view</summary>", html)
        self.assertIn("<td>stall</td><td>8</td><td>0</td><td>2</td><td>6</td><td>stall</td>", html)
        self.assertIn('<td colspan="4">no MOVEMENT row</td><td>missing</td>', html)
        self.assertIn("<th>scenario</th>", html)
        # The bars stay the primary view: the table comes after them.
        self.assertLess(html.index('class="legend"'), html.index('class="data-table"'))

    def test_a_missing_row_does_not_add_zero_frames(self):
        data = movement_chart.summary([("gap", None, None, None)])
        self.assertEqual(data["frames"], 0)
        self.assertEqual(data["missing"], 1)
        self.assertIsNone(data["worst"])

    def test_an_allowed_hold_is_not_a_stall(self):
        data = movement_chart.summary([("wait", 6, 6, 6)])
        self.assertEqual(data["refused"], 0)
        self.assertIsNone(data["worst"])

    def test_a_chart_path_that_cannot_be_written_names_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = check_env.main(["--chart", tmp])
        self.assertEqual(code, 2)
        self.assertIn("cannot write chart " + tmp, err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_the_chart_cannot_replace_the_playstyle_it_reads(self):
        # The write happens after the style was read, so this used to overwrite
        # the input file with HTML and leave no playstyle behind.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("metadata\nmovement = (1.0, 0.0)\n")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = check_env.main([path, "--chart", path])
            with open(path, encoding="utf-8") as fh:
                after = fh.read()
        self.assertEqual(code, 2)
        self.assertIn("cannot replace an input playstyle", err.getvalue())
        self.assertEqual(after, "metadata\nmovement = (1.0, 0.0)\n")

    def test_a_failed_chart_write_keeps_the_previous_chart(self):
        # open(path, "w") emptied the old chart before the new page was written,
        # so a full disk destroyed the last good report. The temp file plus
        # os.replace keeps the old page until the new one is complete.
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "movement.html")
            with open(target, "w", encoding="utf-8") as fh:
                fh.write("old chart")
            with mock.patch.object(movement_chart.os, "replace",
                                   side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    movement_chart.write(target, [("run", 8, 0, 0)])
            with open(target, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "old chart")
            self.assertFalse(os.path.exists(target + ".tmp"))

    def test_one_chart_names_every_checked_style(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = os.path.join(tmp, "alpha.pyla")
            second = os.path.join(tmp, "beta.pyla")
            source = bundled_playstyle()
            shutil.copyfile(source, first)
            shutil.copyfile(source, second)
            chart = os.path.join(tmp, "both.html")
            with contextlib.redirect_stdout(io.StringIO()):
                code = check_env.main([first, second, "--chart", chart])
            self.assertEqual(code, 0)
            with open(chart, encoding="utf-8") as fh:
                html = fh.read()
            self.assertIn("Movement by scenario · alpha.pyla, beta.pyla", html)

    def test_the_check_writes_the_chart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "movement.html")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = check_env.main(["--chart", path])
            self.assertEqual(code, 0, out.getvalue().splitlines()[-1])
            self.assertIn("CHART: " + path, out.getvalue())
            with open(path, encoding="utf-8") as fh:
                html = fh.read()
            self.assertIn("Movement by scenario", html)
            self.assertIn("ball_free", html)
            self.assertIn("of 8 frames held", html)

class ShellTest(unittest.TestCase):
    def test_a_partial_movement_report_is_visible(self):
        html = movement_chart.render([("idle", 8, 4, 2),
                                      ("gap", None, None, None)])
        self.assertIn("Partial data", html)
        self.assertIn('class="status partial" role="status"', html)
        self.assertIn("1 scenario has no MOVEMENT row", html)
        self.assertIn('class="cover"', html)
        self.assertIn('class="state-card" aria-label="Report state"', html)

    def test_a_complete_movement_report_is_ready(self):
        html = movement_chart.render([("idle", 8, 4, 2)])
        self.assertIn("Report ready", html)
        self.assertNotIn("Partial data", html)
        self.assertIn("1 scenario, 8 frames", html)

    def test_the_movement_page_has_the_new_shell(self):
        html = movement_chart.render([("idle", 8, 4, 2)])
        self.assertIn('class="masthead"', html)
        self.assertIn("pyla / movement report", html)
        self.assertIn('class="state-card"', html)
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

    def test_the_movement_page_has_a_360_layout(self):
        html = movement_chart.render([("idle", 8, 4, 2)])
        self.assertIn("@media (max-width: 480px)", html)
        self.assertIn(".row { grid-template-columns: 1fr; }", html)
        self.assertIn("white-space: normal;", html)

if __name__ == "__main__":
    unittest.main(verbosity=2)
