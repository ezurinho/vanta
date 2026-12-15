"""The match record comes from the result line, never from a guess."""

import gzip
import os
import tempfile
import unittest

from vanta.harness import (
    playstyle_chart,  # noqa: E402
    replay_logs,  # noqa: E402
)

HERE = os.path.dirname(os.path.abspath(__file__))

class ReadResultTest(unittest.TestCase):
    def test_a_victory_keeps_the_goals(self):
        result = replay_logs.read_result({
            "state": "result",
            "result": {"outcome": "victory", "score": [2, 1]},
        })
        self.assertEqual(result, {"outcome": "win", "score": [2, 1]})

    def test_a_defeat_and_a_draw_are_named(self):
        self.assertEqual(
            replay_logs.read_result({"state": "result",
                                     "result": {"outcome": "defeat"}})["outcome"],
            "loss",
        )
        self.assertEqual(
            replay_logs.read_result({"state": "result",
                                     "result": {"outcome": "draw"}})["outcome"],
            "draw",
        )

    def test_a_new_outcome_word_keeps_the_score(self):
        result = replay_logs.read_result({
            "state": "result",
            "result": {"outcome": "victory by forfeit", "score": [3, 0]},
        })
        self.assertIsNone(result["outcome"])
        self.assertEqual(result["score"], [3, 0])

    def test_a_line_that_is_not_a_result_is_ignored(self):
        self.assertIsNone(replay_logs.read_result({"state": "match"}))
        self.assertIsNone(replay_logs.read_result({"state": "result",
                                                   "result": {"outcome": 7}}))

class SessionRecordTest(unittest.TestCase):
    def test_wins_draws_losses_and_the_goal_difference(self):
        record = replay_logs.session_record([
            {"outcome": "win", "score": [2, 1]},
            {"outcome": "loss", "score": [0, 2]},
            {"outcome": "draw", "score": [1, 1]},
        ])
        self.assertEqual((record["wins"], record["draws"], record["losses"]),
                         (1, 1, 1))
        self.assertEqual(record["decided"], 3)
        self.assertEqual(record["goal_diff"], -1)
        self.assertEqual(record["win_rate"], 33.3)

    def test_a_missing_goal_makes_the_difference_unknown(self):
        record = replay_logs.session_record([
            {"outcome": "win", "score": [2, 1]},
            {"outcome": "loss", "score": None},
        ])
        self.assertIsNone(record["goal_diff"])
        self.assertEqual(record["with_goals"], 1)
        self.assertEqual(record["losses"], 1)

    def test_a_log_without_a_result_has_no_record(self):
        self.assertIsNone(replay_logs.session_record([{"outcome": None}]))
        self.assertIsNone(replay_logs.session_record([]))

    def test_a_result_without_an_outcome_is_not_a_win(self):
        record = replay_logs.session_record([{"outcome": None, "score": [2, 1]}])
        self.assertIsNone(record)

class ReplayResultTest(unittest.TestCase):
    def test_the_result_line_is_read_and_not_counted_as_a_frame(self):
        sample = os.path.join(HERE, "fixtures", "pyla",
                              "sample-match-complete.jsonl")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "one.jsonl.gz")
            with open(sample, encoding="utf-8") as src, gzip.open(
                    path, "wt", encoding="utf-8") as dst:
                dst.write(src.read())
            code = compile("movement = (1, 0)\n", "<test>", "exec")
            result = replay_logs.replay(path, code, {})
        self.assertEqual(result["frames"], 4)
        self.assertEqual(result["outcome"], "win")
        self.assertEqual(result["score"], [2, 1])

    def test_a_log_without_a_result_keeps_a_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "frames.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    '{"state":"match","det":{"player":[[1,2,3,4]]},'
                    '"elements_view":{"ball":[]}}\n'
                )
            code = compile("movement = (1, 0)\n", "<test>", "exec")
            result = replay_logs.replay(path, code, {})
        self.assertIsNone(result["outcome"])
        self.assertIsNone(result["score"])

class RecordChartTest(unittest.TestCase):
    record = {"wins": 2, "draws": 1, "losses": 0, "decided": 3,
              "with_goals": 3, "goals_for": 5, "goals_against": 3,
              "goal_diff": 2, "win_rate": 66.7}

    def test_the_bar_and_the_table_show_the_counts(self):
        html = playstyle_chart.render([
            ("move.pyla", 80.0, True, [80, 90], self.record),
        ])
        self.assertIn("Match record", html)
        self.assertIn('data-wins="2" data-draws="1" data-losses="0"', html)
        self.assertIn("<b>2 W</b> / 1 D / 0 L", html)
        self.assertIn("goals 5 to 3 (+2)", html)
        self.assertIn('class="record-seg win" style="width:66.6667%"', html)
        self.assertIn("Match results by playstyle", html)
        self.assertIn("<td>2</td><td>1</td><td>0</td><td>5-3 (+2)</td>", html)

    def test_the_bar_has_a_text_label(self):
        html = playstyle_chart.render([
            ("move.pyla", 80.0, True, [80], self.record),
        ])
        self.assertIn(
            'aria-label="move.pyla: 2 wins, 1 draw, 0 losses. '
            'goals 5 to 3 (+2)."', html)

    def test_a_style_without_a_result_draws_a_gap(self):
        html = playstyle_chart.render([
            ("move.pyla", 80.0, True, [80], self.record),
            ("empty.pyla", 50.0, False, [50], None),
        ])
        self.assertIn("no result line in these logs", html)
        self.assertIn("<td>-</td><td>-</td><td>-</td><td>no result</td>", html)
        self.assertNotIn('data-record-style="empty.pyla" data-wins="0"', html)

    def test_a_report_with_no_result_has_no_record_section(self):
        html = playstyle_chart.render([("empty.pyla", 50.0, False, [50])])
        self.assertNotIn("Match record", html)

    def test_the_record_stays_flat(self):
        html = playstyle_chart.render([
            ("move.pyla", 80.0, True, [80], self.record),
        ])
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, html)

if __name__ == "__main__":
    unittest.main()
