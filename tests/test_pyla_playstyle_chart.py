"""The worst-session chart draws the same scores as the comparison table."""

import contextlib
import gzip
import io
import os
import tempfile
import unittest

from vanta.harness import (
    playstyle_chart,  # noqa: E402
    replay_logs,  # noqa: E402
)

HERE = os.path.dirname(os.path.abspath(__file__))

class GeometryTest(unittest.TestCase):
    def test_width_follows_the_score(self):
        self.assertEqual(playstyle_chart.geometry(0)["width"], 0)
        self.assertEqual(playstyle_chart.geometry(25)["width"], 150)
        self.assertEqual(playstyle_chart.geometry(100)["width"], 600)

    def test_a_score_outside_the_range_is_clamped(self):
        self.assertEqual(playstyle_chart.geometry(-5)["width"], 0)
        self.assertEqual(playstyle_chart.geometry(150)["width"], 600)

    def test_a_missing_score_has_no_bar(self):
        self.assertIsNone(playstyle_chart.geometry(None))
        self.assertIsNone(playstyle_chart.geometry(""))

class RenderTest(unittest.TestCase):
    def test_one_bar_per_style_and_the_best_mark(self):
        html = playstyle_chart.render([
            ("move.pyla", 100.0, True),
            ("still.pyla", 0.0, False),
            ("quiet.pyla", None, False),
        ])
        self.assertIn('data-style="move.pyla"', html)
        self.assertIn('style="width:100%"', html)
        self.assertIn('style="width:0%"', html)
        self.assertIn("no scored session", html)
        self.assertIn('<span class="best">best</span>', html)
        self.assertIn("lowest worst session", html)
        self.assertIn("most consistent", html)
        self.assertIn("made by ezur", html)

    def test_a_chart_without_scores_shows_an_empty_state(self):
        html = playstyle_chart.render([("a.pyla", None, False), ("b.pyla", None, False)])
        self.assertIn("No scored session in these logs.", html)
        self.assertNotIn('data-style="a.pyla"', html)
        self.assertIn('<div class="stat"><span>scored</span><b>0</b></div>', html)

    def test_the_page_is_flat(self):
        html = playstyle_chart.render([("a.pyla", 50.0, False)])
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

class SessionRangeTest(unittest.TestCase):
    def test_range_names_low_median_and_high(self):
        self.assertEqual(playstyle_chart.session_range([90, 10, 80, 30]), {
            "low": 10.0, "median": 55.0, "high": 90.0, "sessions": 4,
        })
        self.assertIsNone(playstyle_chart.session_range([]))
        self.assertIsNone(playstyle_chart.session_range([None, ""]))

    def test_the_report_draws_a_flat_range_with_a_median_tick(self):
        html = playstyle_chart.render([
            ("move.pyla", 10.0, False, [90, 10, 80, 30]),
            ("quiet.pyla", None, False, []),
        ])
        self.assertIn("Session range", html)
        self.assertIn('data-range-style="move.pyla" data-low="10" '
                      'data-median="55" data-high="90"', html)
        self.assertIn('class="range-band" style="left:10%;width:80%"', html)
        self.assertIn('class="range-tick" style="left:55%"', html)
        self.assertIn('aria-label="move.pyla: range 10 to 90, median 55, 4 '
                      'sessions. The dashed line marks 70, the strong band."', html)
        self.assertIn('no scored session', html)

    def test_a_report_without_scores_has_no_range_section(self):
        html = playstyle_chart.render([("empty.pyla", None, False, [])])
        self.assertNotIn("Session range", html)
        self.assertIn("No data", html)

class ReportStatusTest(unittest.TestCase):
    def test_ready_counts_styles_and_scored_sessions(self):
        rows = [
            ("a.pyla", 10.0, False, [10, 20]),
            ("b.pyla", 30.0, True, [30]),
            ("c.pyla", None, False, []),
        ]
        info = playstyle_chart.report_status(rows)
        self.assertTrue(info["ready"])
        self.assertEqual(info["styles"], 3)
        self.assertEqual(info["sessions"], 3)
        self.assertEqual(info["scored"], 3)
        self.assertEqual(info["total_sessions"], 3)
        self.assertEqual(info["gaps"], 0)
        self.assertEqual(info["coverage"], 100.0)
        self.assertEqual(info["state"], "ready")
        self.assertIn("Report ready", playstyle_chart.render(rows))
        self.assertIn("3 styles, 3 scored sessions", playstyle_chart.render(rows))

    def test_no_score_is_a_visible_empty_state(self):
        rows = [("empty.pyla", None, False, [])]
        self.assertFalse(playstyle_chart.report_status(rows)["ready"])
        html = playstyle_chart.render(rows)
        self.assertIn('class="status no-data" role="status"', html)
        self.assertIn("No scored session yet.", html)

    def test_the_report_has_a_phone_layout(self):
        html = playstyle_chart.render([("a.pyla", 50.0, False, [50])])
        self.assertIn("@media (max-width: 480px)", html)
        self.assertIn("grid-template-columns: 1fr 48px", html)
        self.assertIn(".record-table thead, .ledger thead { display: none; }", html)

class MedianTest(unittest.TestCase):
    def test_the_middle_score_is_used(self):
        self.assertEqual(playstyle_chart.median_score([10, 90, 50]), 50)
        self.assertEqual(playstyle_chart.median_score([90, 10, 80, 30]), 55)
        self.assertIsNone(playstyle_chart.median_score([]))
        self.assertIsNone(playstyle_chart.median_score([None, ""]))

    def test_the_chart_shows_the_typical_score(self):
        html = playstyle_chart.render([
            ("move.pyla", 40.0, True, [90, 10, 80, 30]),
            ("quiet.pyla", None, False, []),
        ])
        self.assertIn("Typical session score", html)
        self.assertIn('data-median="55"', html)
        self.assertIn('style="width:55%"', html)
        self.assertIn("needs one scored session", html)

class BestSessionTest(unittest.TestCase):
    def test_the_highest_session_names_the_best_style(self):
        rows = [
            ("move.pyla", 40.0, True, [90, 10, 80, 30]),
            ("quiet.pyla", 50.0, False, [50, 52, 49, 51]),
            ("empty.pyla", None, False, []),
        ]
        self.assertEqual(playstyle_chart.best_session(rows), ("move.pyla", 90.0))
        html = playstyle_chart.render(rows)
        self.assertIn("<span>best session</span><b>move.pyla (90%)</b>", html)

    def test_no_scored_session_has_no_best(self):
        self.assertIsNone(playstyle_chart.best_session([]))
        self.assertIsNone(playstyle_chart.best_session([("empty.pyla", None, False, [])]))

class ConsistencyTest(unittest.TestCase):
    def test_the_smallest_spread_names_the_most_consistent_style(self):
        rows = [
            ("move.pyla", 40.0, True, [90, 10, 80, 30]),
            ("quiet.pyla", 50.0, False, [50, 52, 49, 51]),
            ("empty.pyla", None, False, []),
        ]
        self.assertEqual(playstyle_chart.most_consistent(rows), ("quiet.pyla", 3.0))
        html = playstyle_chart.render(rows)
        self.assertIn("<span>most consistent</span><b>quiet.pyla (3)</b>", html)
        self.assertIn('class="ret-row spread-row"', html)

    def test_one_scored_session_has_no_spread(self):
        rows = [("one.pyla", 40.0, True, [40])]
        self.assertIsNone(playstyle_chart.most_consistent(rows))

class DistributionTest(unittest.TestCase):
    def test_buckets_count_low_middle_and_strong_sessions(self):
        buckets = playstyle_chart.score_buckets([10, 39, 40, 69, 70, 100, None, ""])
        self.assertEqual(buckets, {"low": 2, "mid": 2, "high": 2, "total": 6})
        self.assertEqual(playstyle_chart.distribution([("none", None, False, [])]), [])

    def test_the_chart_draws_a_flat_distribution(self):
        html = playstyle_chart.render([
            ("move.pyla", 90.0, True, [20, 55, 80, 90]),
        ])
        self.assertIn("Session score distribution", html)
        self.assertIn('data-style="move.pyla"', html)
        self.assertIn('class="dist-part low" style="width:25%"', html)
        self.assertIn('class="dist-part mid" style="width:25%"', html)
        self.assertIn('class="dist-part high" style="width:50%"', html)
        self.assertIn("4 sessions", html)

    def test_one_session_is_not_plural(self):
        html = playstyle_chart.render([
            ("move.pyla", 90.0, True, [90]),
        ])
        self.assertIn("1 session", html)
        self.assertNotIn("1 sessions", html)

class TimelineTest(unittest.TestCase):
    def test_sessions_keep_log_order_and_unscored_sessions_stay_gaps(self):
        rows = [
            ("move.pyla", 40.0, True, [90, None, 10, 80]),
            ("quiet.pyla", 50.0, False, [50, 52]),
            ("empty.pyla", None, False, [None, ""]),
        ]
        self.assertEqual(playstyle_chart.timeline(rows), [
            ("move.pyla", [90.0, None, 10.0, 80.0]),
            ("quiet.pyla", [50.0, 52.0]),
        ])

    def test_the_chart_draws_the_timeline_and_the_gap(self):
        html = playstyle_chart.render([
            ("move.pyla", 40.0, True, [90, None, 10, 80]),
        ])
        self.assertIn("Session score timeline", html)
        self.assertIn("oldest to newest", html)
        self.assertIn('class="spark-bar good" data-session="1" data-score="90"', html)
        self.assertIn("<title>session 1: 90</title>", html)
        self.assertIn("<title>session 2: no score</title>", html)
        self.assertIn('class="spark-gap" data-session="2"', html)
        self.assertIn('class="spark-bar bad" data-session="3" data-score="10"', html)
        self.assertIn("4 sessions", html)
        self.assertIn('class="spark-fit"', html)
        self.assertIn('aria-label="move.pyla: 4 sessions. Scores from 90 to 80. '
                      'Trend falling, -8.6 points per session."', html)

    def test_a_style_with_no_score_has_no_timeline(self):
        self.assertEqual(playstyle_chart.timeline([
            ("empty.pyla", None, False, [None, ""]),
        ]), [])
        html = playstyle_chart.render([("empty.pyla", None, False, [])])
        self.assertNotIn("Session score timeline", html)

class CliTest(unittest.TestCase):
    def _log(self, folder):
        sample = os.path.join(HERE, "fixtures", "pyla", "sample-match-complete.jsonl")
        path = os.path.join(folder, "one.jsonl.gz")
        with open(sample, encoding="utf-8") as src, gzip.open(path, "wt", encoding="utf-8") as dst:
            dst.write(src.read())
        return path

    def _style(self, folder, name, movement):
        path = os.path.join(folder, name + ".pyla")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('{"name": "%s"}\nmovement = %s\n' % (name, movement))
        return path

    def test_the_comparison_writes_the_chart(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = self._log(tmp)
            move = self._style(tmp, "move", "(1, 0)")
            still = self._style(tmp, "still", "(0, 0)")
            chart = os.path.join(tmp, "worst.html")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log,
                    "--playstyles", move + "," + still,
                    "--playstyles-chart", chart,
                ])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("chart: " + chart, out.getvalue())
            with open(chart, encoding="utf-8") as handle:
                html = handle.read()
            self.assertIn("move.pyla", html)
            self.assertIn("still.pyla", html)
            self.assertIn('style="width:100%"', html)
            self.assertIn('style="width:0%"', html)

    def test_the_chart_flag_needs_a_comparison(self):
        code = replay_logs.main(["vanta.harness.replay_logs", "--playstyles-chart", "x.html"])
        self.assertEqual(code, 2)

    def test_a_chart_path_that_cannot_be_written_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = self._log(tmp)
            move = self._style(tmp, "move", "(1, 0)")
            chart = os.path.join(tmp, "missing", "worst.html")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log,
                    "--playstyles", move,
                    "--playstyles-chart", chart,
                ])
            self.assertEqual(code, 2)
            self.assertIn("cannot write " + chart, err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())

class AtomicWriteTest(unittest.TestCase):
    def test_a_failed_replace_keeps_the_previous_chart(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chart.html")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("old")
            with mock.patch.object(playstyle_chart.os, "replace",
                                   side_effect=OSError("locked")):
                with self.assertRaises(OSError):
                    playstyle_chart.write(path, [("move.pyla", 100.0, True)])
            with open(path, encoding="utf-8") as handle:
                kept = handle.read()
            leftovers = [name for name in os.listdir(tmp) if name.endswith(".tmp")]
        self.assertEqual(kept, "old")
        self.assertEqual(leftovers, [])

if __name__ == "__main__":
    unittest.main(verbosity=2)
