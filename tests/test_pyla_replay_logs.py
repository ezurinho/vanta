"""Exit codes for a replay that cannot produce a measurement."""

import contextlib
import gzip
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from vanta.harness import (
    bundled_playstyle,
    pyla_harness,  # noqa: E402
    replay_logs,  # noqa: E402
)
from vanta.harness.match_log import MatchLogError, parse_log  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

class ReplayExitTest(unittest.TestCase):
    def run_main(self, argv):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = replay_logs.main(["vanta.harness.replay_logs"] + argv)
        return code, out.getvalue(), err.getvalue()

    def test_help_exits_zero_and_shows_the_flags(self):
        code, out, _err = self.run_main(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("usage:", out)
        self.assertIn("--list", out)

    def test_an_unknown_flag_exits_two(self):
        code, _out, err = self.run_main(["--not-a-flag"])
        self.assertEqual(code, 2)
        self.assertIn("unrecognized arguments", err)

    def test_a_zero_count_returns_two_instead_of_raising(self):
        # parser.error() raised SystemExit out of main(argv), so an importer
        # could not read the exit code every other bad flag returns.
        code, _out, err = self.run_main(["0"])
        self.assertEqual(code, 2)
        self.assertIn("count must be at least 1", err)

    def test_a_missing_list_path_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "missing.jsonl.gz")
            code, _out, err = self.run_main(["--list", missing])
        self.assertEqual(code, 2)
        self.assertIn("missing log", err)

    def test_a_file_without_match_frames_exits_one(self):
        # A file without gzip magic is read as plain JSONL now. It still has to
        # fail, because it has no match frame, not with a traceback.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "corrupt.jsonl.gz")
            with open(path, "wb") as handle:
                handle.write(b"\x1f\x8b" + b"garbage")
            code, _out, err = self.run_main(["--list", path])
        self.assertEqual(code, 1)
        self.assertIn("cannot read", err)
        self.assertNotIn("Traceback", err)

    def test_a_plain_file_with_bad_json_is_malformed_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "corrupt.jsonl")
            with open(path, "wb") as handle:
                handle.write(b"not a gzip stream")
            code, _out, err = self.run_main(["--list", path])
        self.assertEqual(code, 1)
        self.assertIn("no match frames", err)
        self.assertNotIn("Traceback", err)

    def test_a_non_utf8_log_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "binary.jsonl.gz")
            with open(path, "wb") as handle:
                handle.write(b"\xff\xfe\x00\x00")
            code, _out, err = self.run_main(["--list", path])
        self.assertEqual(code, 1)
        self.assertIn("cannot read", err)
        self.assertNotIn("Traceback", err)

    def test_a_plain_jsonl_log_replays(self):
        sample = os.path.join(HERE, "fixtures", "pyla", "sample-match-complete.jsonl")
        code, out, err = self.run_main(["--list", sample])
        self.assertEqual(code, 0, err)
        self.assertIn("RESULT: PASS", out)

    def test_a_json_null_line_is_malformed_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "null.jsonl.gz")
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write("null\n")
            code, _out, err = self.run_main(["--list", path])
        self.assertEqual(code, 1)
        self.assertIn("no match frames", err)
        self.assertIn("malformed", err)
        self.assertNotIn("Traceback", err)

    def test_a_non_text_brawler_is_malformed_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad-brawler.jsonl.gz")
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write(json.dumps({"det": {"players": []},
                                         "state": "match",
                                         "_brawler": ["bull"]}) + "\n")
            code, _out, err = self.run_main(["--list", path])
        self.assertEqual(code, 1)
        self.assertIn("malformed", err)
        self.assertNotIn("Traceback", err)

    def test_a_malformed_player_box_is_malformed_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad-player.jsonl.gz")
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write(json.dumps({"det": {"player": [1]},
                                         "state": "match"}) + "\n")
            code, _out, err = self.run_main(["--list", path])
        self.assertEqual(code, 1)
        self.assertIn("malformed", err)
        self.assertIn("det.player", err)
        self.assertNotIn("Traceback", err)

    def test_a_super_used_on_a_frame_that_then_fails_is_still_charged(self):
        body = (
            "if not persistent_data.get('used'):\n"
            "    persistent_data['used'] = True\n"
            "    use_super()\n"
            "raise ValueError('boom')\n"
        )
        frame = {"det": {"player": [[0, 0, 10, 10]]}, "state": "match",
                 "walls": [], "elements_view": {"ball": []}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ability.jsonl.gz")
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write("".join(json.dumps(frame) + "\n" for _ in range(2)))
            result = replay_logs.replay(path, compile(body, "<test>", "exec"), {})
        self.assertEqual(result["frames"], 2)
        self.assertEqual(result["exceptions"], 2)
        self.assertEqual(result["supers"], 1)
        # The use happened before the frame failed, so it is charged and the
        # next frames see the recharge instead of a free super.
        self.assertEqual(result["super_n"], 1)
        self.assertGreater(result["super_wait"], 0)

    def test_a_missing_or_non_numeric_movement_is_invalid_not_skipped(self):
        for body in ("movement = None\n", "movement = ('fast', 2)\n",
                     "movement = (float('nan'), 0)\n",
                     "movement = (float('inf'), 0)\n"):
            with self.subTest(body=body), tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "valid.jsonl.gz")
                with gzip.open(path, "wt", encoding="utf-8") as handle:
                    handle.write(json.dumps({
                        "det": {"player": [[0, 0, 10, 10]]},
                        "state": "match", "walls": [],
                        "elements_view": {"ball": []},
                    }) + "\n")
                result = replay_logs.replay(path, compile(body, "<test>", "exec"), {})
            self.assertEqual(result["frames"], 1)
            self.assertEqual(result["invalid"], 1)
            self.assertEqual(result["exceptions"], 0)

    def test_a_plain_jsonl_log_replays_like_a_gzip_one(self):
        # The validator accepts a plain log, and the replay used to open every
        # input as gzip: a plain log passed `--validate` and then failed in
        # `--list` with "not a gzipped file".
        sample = os.path.join(HERE, "fixtures", "pyla",
                              "sample-match-complete.jsonl")
        code = compile("movement = (1.0, 0.0)\n", "<test>", "exec")
        result = replay_logs.replay(sample, code, {})
        self.assertGreater(result["frames"], 0)
        self.assertEqual(result["malformed"], 0, result["first_bad"])

    def test_a_plain_log_is_not_reported_as_a_bad_gzip(self):
        sample = os.path.join(HERE, "fixtures", "pyla",
                              "sample-match-complete.jsonl")
        code, out, err = self.run_main(["--list", sample])
        self.assertNotIn("Not a gzipped file", err)
        self.assertNotIn("cannot read", err)
        self.assertIn("RESULT:", out)

    def test_a_log_with_no_match_frames_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "empty-state.jsonl.gz")
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write("{}\n")
            code, _out, err = self.run_main(["--list", path])
        self.assertEqual(code, 1)
        self.assertIn("no match frames", err)

class PlaystyleSummaryTest(unittest.TestCase):
    def test_the_same_logs_get_one_summary_row_per_playstyle(self):
        sample = os.path.join(HERE, "fixtures", "pyla", "sample-match-complete.jsonl")
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "one.jsonl.gz")
            with open(sample, encoding="utf-8") as src, gzip.open(log, "wt", encoding="utf-8") as dst:
                dst.write(src.read())
            move = os.path.join(tmp, "move.pyla")
            still = os.path.join(tmp, "still.pyla")
            with open(move, "w", encoding="utf-8") as fh:
                fh.write('{"name": "move"}\nmovement = (1, 0)\n')
            with open(still, "w", encoding="utf-8") as fh:
                fh.write('{"name": "still"}\nmovement = (0, 0)\n')
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log,
                    "--playstyles", move + "," + still,
                ])
        text = out.getvalue()
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("PLAYSTYLE MATCH SUMMARY", text)
        self.assertIn("move.pyla", text)
        self.assertIn("still.pyla", text)
        self.assertRegex(text, r"move\.pyla.*100%.*yes")
        self.assertRegex(text, r"still\.pyla.*0%")
        self.assertIn("best: highest worst-session score", text)
        self.assertIn("RESULT: PASS", text)

class PlaystyleSessionTrendTest(unittest.TestCase):
    def test_one_session_has_no_trend(self):
        self.assertIsNone(replay_logs.session_trend([{"chased": 1, "chased_total": 2}]))

    def test_the_newer_half_is_compared_with_the_older_half(self):
        trend = replay_logs.session_trend([
            {"chased": 1, "chased_total": 4},
            {"chased": 1, "chased_total": 4},
            {"chased": 3, "chased_total": 4},
            {"chased": 4, "chased_total": 4},
        ])
        self.assertAlmostEqual(trend["older"], 25.0)
        self.assertAlmostEqual(trend["newer"], 87.5)
        self.assertAlmostEqual(trend["delta"], 62.5)
        self.assertEqual(trend["metric"], "free ball")

    def test_still_frames_are_the_fallback_without_a_free_ball(self):
        trend = replay_logs.session_trend([
            {"frames": 10, "still": 5},
            {"frames": 10, "still": 1},
        ])
        self.assertAlmostEqual(trend["older"], 50.0)
        self.assertAlmostEqual(trend["newer"], 10.0)
        self.assertEqual(trend["metric"], "still frames")

    def test_a_half_without_a_chase_has_no_trend(self):
        self.assertIsNone(replay_logs.session_trend([
            {"chased": 0, "chased_total": 0},
            {"chased": 1, "chased_total": 2},
        ]))

class PlaystyleTrendReasonTest(unittest.TestCase):
    def test_a_single_session_says_why_there_is_no_trend(self):
        self.assertEqual(
            replay_logs.session_trend_reason([{"frames": 1}]),
            "needs at least two sessions",
        )

    def test_a_missing_metric_says_what_is_needed(self):
        self.assertEqual(
            replay_logs.session_trend_reason([
                {"chased": 0, "chased_total": 0, "frames": 0},
                {"chased": 1, "chased_total": 2, "frames": 0},
            ]),
            "needs free-ball or frame totals",
        )

class PlaystyleScoreTest(unittest.TestCase):
    def test_a_full_chase_scores_one_hundred(self):
        score = replay_logs.playstyle_score({
            "frames": 10, "chased": 4, "chased_total": 4,
            "exceptions": 0, "invalid": 0,
        })
        self.assertEqual(score, 100.0)

    def test_errors_and_invalid_moves_reduce_the_score(self):
        score = replay_logs.playstyle_score({
            "frames": 10, "still": 2, "chased": 2, "chased_total": 4,
            "exceptions": 1, "invalid": 1,
        })
        self.assertEqual(score, 30.0)

    def test_a_session_without_frames_has_no_score(self):
        self.assertIsNone(replay_logs.playstyle_score({"frames": 0}))

    def test_the_minimum_is_the_worst_session(self):
        results = [
            {"frames": 4, "chased": 4, "chased_total": 4},
            {"frames": 4, "chased": 1, "chased_total": 4},
            {"frames": 4, "chased": 3, "chased_total": 4},
        ]
        self.assertEqual(replay_logs.minimum_score(results), 25.0)

    def test_no_measurable_session_has_no_minimum(self):
        self.assertIsNone(replay_logs.minimum_score([{"frames": 0}]))

class PlaystyleBestTest(unittest.TestCase):
    def test_the_highest_worst_session_gets_the_mark(self):
        self.assertEqual(replay_logs.best_playstyle_indexes([50.0, 75.0, 60.0]), [1])

    def test_a_tie_shares_the_mark(self):
        self.assertEqual(replay_logs.best_playstyle_indexes([75.0, 75.0, 20.0]), [0, 1])

    def test_a_style_without_a_score_has_no_mark(self):
        self.assertEqual(replay_logs.best_playstyle_indexes([None, None]), [])

    def test_an_unscored_style_does_not_hide_a_scored_one(self):
        self.assertEqual(replay_logs.best_playstyle_indexes([None, 40.0]), [1])

class PlaystyleCsvTest(unittest.TestCase):
    def test_the_csv_starts_with_the_header_and_has_no_rows_for_empty_input(self):
        text = replay_logs.playstyle_csv([])
        self.assertEqual(
            text,
            "playstyle,frames,still_pct,exceptions,invalid,free_ball_pct,"
            "min_score,best,wins,losses,draws,goal_diff\n",
        )

    def test_a_name_with_a_comma_and_quotes_stays_one_cell(self):
        text = replay_logs.playstyle_csv([('a,"b".pyla', 10, 20, 0, 0, "50%", 50.0, "yes")])
        self.assertIn('"a,""b"".pyla",10,20,0,0,50%,50.0,yes', text)

    def test_the_cli_writes_the_compared_summary_to_a_csv_file(self):
        sample = os.path.join(HERE, "fixtures", "pyla", "sample-match-complete.jsonl")
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "one.jsonl.gz")
            with open(sample, encoding="utf-8") as src, gzip.open(log, "wt", encoding="utf-8") as dst:
                dst.write(src.read())
            move = os.path.join(tmp, "move.pyla")
            with open(move, "w", encoding="utf-8") as fh:
                fh.write('{"name": "move"}\nmovement = (1, 0)\n')
            out_csv = os.path.join(tmp, "styles.csv")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log,
                    "--playstyles", move, "--playstyles-csv", out_csv,
                ])
            with open(out_csv, encoding="utf-8") as fh:
                text = fh.read()
        self.assertEqual(code, 0, err.getvalue())
        self.assertTrue(text.startswith(
            "playstyle,frames,still_pct,exceptions,invalid,free_ball_pct,"
            "min_score,best,wins,losses,draws,goal_diff\n"))
        self.assertIn("move.pyla,", text)
        self.assertIn(",yes,", text)
        self.assertIn("csv: " + out_csv, out.getvalue())

if __name__ == "__main__":
    unittest.main()

class DuplicateListPathTest(unittest.TestCase):
    def test_a_repeated_log_is_measured_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "one.jsonl.gz")
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write(json.dumps({"det": {"players": []},
                                         "state": "match"}) + "\n")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                replay_logs.main(["vanta.harness.replay_logs", "--list", path + "," + path])
        self.assertIn("logs        1", out.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

def _write_style(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"name": "%s"}\n%s' % (name, body))
    return path

def _write_complete_log(folder, extra=""):
    sample = os.path.join(HERE, "fixtures", "pyla", "sample-match-complete.jsonl")
    path = os.path.join(folder, "one.jsonl.gz")
    with open(sample, encoding="utf-8") as source, gzip.open(path, "wt", encoding="utf-8") as target:
        target.write(source.read())
        target.write(extra)
    return path

class PlaystyleMalformedLineTest(unittest.TestCase):
    def test_a_comparison_run_names_a_bad_line_in_the_log(self):
        # JSON Lines requires one valid JSON value per line (jsonlines.org).
        # The single-log path warns about a line it could not read; the
        # comparison used to drop that count and print a clean summary.
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp, "{oops\n")
            move = _write_style(tmp, "move.pyla", "movement = (1, 0)\n")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log, "--playstyles", move,
                ])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("warning: 1 malformed line(s) in move.pyla", err.getvalue())
        self.assertIn("line 9", err.getvalue())
        self.assertIn("RESULT: PASS", out.getvalue())

class MinScoreTest(unittest.TestCase):
    def run_case(self, body, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", body)
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log, "--playstyles", style,
                ] + list(extra))
        return code, out.getvalue(), err.getvalue()

    def test_two_output_flags_cannot_write_the_same_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", "movement = (1, 0)\n")
            target = os.path.join(tmp, "same.json")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log, "--playstyles", style,
                    "--playstyles-json", target, "--playstyles-csv", target,
                ])
        self.assertEqual(code, 2)
        self.assertIn("write the same file", err.getvalue())

    def test_a_worst_session_below_the_minimum_fails_the_run(self):
        # A gate should return a failing exit code, not leave the number to a
        # reader (pytest's strict mode makes the same trade).
        code, out, err = self.run_case("movement = (0, 0)\n", "--min-score", "50")
        self.assertEqual(code, 1, err)
        self.assertIn("below minimum 50%: style.pyla 0%", out)
        self.assertIn("RESULT: FAIL", out)

    def test_an_invalid_frame_fails_the_style_comparison(self):
        code, out, err = self.run_case("movement = (float('nan'), 0)\n")
        self.assertEqual(code, 1, err)
        self.assertIn("no numeric movement pair", err)
        self.assertIn("RESULT: FAIL", out)

    def test_a_run_that_meets_the_minimum_stays_green(self):
        code, out, err = self.run_case("movement = (1, 0)\n", "--min-score", "50")
        self.assertEqual(code, 0, err)
        self.assertIn("minimum: every scored style meets 50%", out)
        self.assertIn("RESULT: PASS", out)

    def test_the_minimum_must_be_a_percentage(self):
        for value in ("-1", "101"):
            with self.subTest(value=value):
                code, _out, err = self.run_case("movement = (1, 0)\n", "--min-score", value)
                self.assertEqual(code, 2)
                self.assertIn("between 0 and 100", err)

    def test_the_minimum_needs_a_style_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main(["vanta.harness.replay_logs", "--list", log, "--min-score", "60"])
        self.assertEqual(code, 2)
        self.assertIn("--min-score needs --playstyles", err.getvalue())

class HarnessMinScoreTest(unittest.TestCase):
    def test_the_packaged_replay_passes_the_minimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", "movement = (0, 0)\n")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = pyla_harness.main([
                    "replay", "--list", log, "--playstyles", style, "--min-score", "50",
                ])
        self.assertEqual(code, 1, err.getvalue())
        self.assertIn("below minimum 50%", out.getvalue())

class CorruptEncodingTest(unittest.TestCase):
    def test_a_bad_utf8_byte_is_named_and_the_rest_of_the_log_replays(self):
        # `errors="ignore"` used to drop the byte, so the damaged line became
        # a valid frame and the summary said nothing about the damage.
        line = json.dumps({"det": {"player": [[0, 0, 10, 10]]},
                           "state": "match", "_brawler": "bull"}).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad-byte.jsonl.gz")
            with gzip.open(path, "wb") as handle:
                handle.write(line + b"\n")
                handle.write(line.replace(b"bull", b"b\xffull") + b"\n")
            result = replay_logs.replay(
                path, compile("movement = (1, 0)\n", "<test>", "exec"), {})
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main(["vanta.harness.replay_logs", "--list", path])
            with self.assertRaises(MatchLogError):
                parse_log(path)
        self.assertEqual(result["frames"], 1)
        self.assertEqual(result["malformed"], 1)
        self.assertIn("not UTF-8", result["first_bad"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("warning: 1 malformed line(s)", err.getvalue())
        self.assertIn("not UTF-8", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

class CsvFormulaTest(unittest.TestCase):
    def test_a_style_name_that_starts_a_formula_is_exported_as_text(self):
        # OWASP CSV injection: =, +, -, @, tab, CR, LF and their full-width
        # forms start a formula in a spreadsheet.
        for name in ("=cmd.pyla", "+cmd.pyla", "-cmd.pyla", "@cmd.pyla",
                     "\uFF1Dcmd.pyla", "\uFF0Bcmd.pyla"):
            with self.subTest(name=name):
                row = replay_logs.playstyle_csv(
                    [(name, 1, 0, 0, 0, "-", "", "")]).splitlines()[1]
                self.assertTrue(row.startswith("'" + name + ","), row)

    def test_a_plain_name_keeps_its_first_character(self):
        row = replay_logs.playstyle_csv(
            [("pyla_ball_hawk.pyla", 1, 0, 0, 0, "-", "", "")]).splitlines()[1]
        self.assertTrue(row.startswith("pyla_ball_hawk.pyla,"), row)

class AtomicWriteTest(unittest.TestCase):
    def test_a_failed_csv_replace_keeps_the_previous_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "move.pyla", "movement = (1, 0)\n")
            target = os.path.join(tmp, "styles.csv")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("old\n")
            out = io.StringIO()
            err = io.StringIO()
            with mock.patch.object(replay_logs.os, "replace",
                                   side_effect=OSError("disk full")):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = replay_logs.main([
                        "vanta.harness.replay_logs", "--list", log, "--playstyles", style,
                        "--playstyles-csv", target,
                    ])
            with open(target, encoding="utf-8") as handle:
                kept = handle.read()
            leftovers = [name for name in os.listdir(tmp) if name.endswith(".tmp")]
        self.assertEqual(code, 2)
        self.assertEqual(kept, "old\n")
        self.assertEqual(leftovers, [])
        self.assertIn("cannot write " + target, err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

class StyleLabelTest(unittest.TestCase):
    def test_two_styles_with_the_same_name_get_a_parent_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = os.path.join(tmp, "v1", "attack.pyla")
            second = os.path.join(tmp, "v2", "attack.pyla")
            os.makedirs(os.path.dirname(first))
            os.makedirs(os.path.dirname(second))
            labels = replay_logs.style_labels([first, second])
        self.assertEqual(labels, ["v1/attack.pyla", "v2/attack.pyla"])

    def test_a_lone_style_keeps_its_plain_name(self):
        self.assertEqual(replay_logs.style_labels(["logs/attack.pyla"]), ["attack.pyla"])

    def test_a_repeated_parent_name_still_gets_a_unique_label(self):
        labels = replay_logs.style_labels(
            [os.path.join("a", "styles", "attack.pyla"),
             os.path.join("b", "styles", "attack.pyla")])
        self.assertEqual(labels, ["styles/attack.pyla", "styles/attack.pyla (2)"])

class PlaystyleJsonTest(unittest.TestCase):
    def test_the_same_log_spelled_two_ways_is_measured_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", "movement = (1, 0)\n")
            target = os.path.join(tmp, "out.json")
            alias = os.path.join(tmp, ".", "one.jsonl.gz")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log + "," + alias,
                    "--playstyles", style, "--playstyles-json", target,
                ])
            self.assertEqual(code, 0, err.getvalue())
            with open(target, encoding="utf-8") as handle:
                payload = json.load(handle)
            frames = len(parse_log(log))
        self.assertIn("measured once", err.getvalue())
        self.assertEqual(payload["logs"], 1)
        self.assertEqual(payload["log_files"], ["one.jsonl.gz"])
        self.assertEqual(payload["styles"][0]["frames"], frames)
        self.assertIn("logs        1 file(s): one.jsonl.gz", out.getvalue())

    def test_the_table_is_exported_as_json_values(self):
        payload = replay_logs.playstyle_json(
            [("move.pyla", 10, 20, 1, 2, "50%", 60.0, "yes")], logs=1,
            scores_by_style=[[60.0]])
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["logs"], 1)
        style = payload["styles"][0]
        self.assertEqual(style["free_ball_pct"], 50.0)
        self.assertEqual(style["worst_session"], 60.0)
        self.assertEqual(style["sessions"], 1)
        self.assertEqual(style["best_session"], 60.0)
        self.assertEqual(style["spread"], 0.0)
        self.assertEqual(style["strong_session_pct"], 0.0)
        self.assertEqual(style["median_session"], 60.0)
        self.assertIsNone(style["retention"], "one session has no halves")
        self.assertTrue(style["best"])
        self.assertEqual(set(style), {"playstyle", "frames", "still_pct",
                                      "exceptions", "invalid", "free_ball_pct",
                                      "worst_session", "sessions", "best_session",
                                      "spread", "strong_session_pct", "median_session",
                                      "consistency", "retention", "session_scores",
                                      "best"})
        self.assertEqual(style["consistency"], {
            "band": 10, "median": 60.0, "inside": 1, "scored": 1, "pct": 100.0,
        })

    def test_the_json_names_each_log_score_in_file_order(self):
        style = replay_logs.playstyle_json(
            [("move.pyla", 10, 20, 0, 0, "50%", 40.0, "")], 2,
            scores_by_style=[[80.0, None]],
            log_files=["a/match.jsonl.gz", "b/match.jsonl.gz"]
        )["styles"][0]
        self.assertEqual(style["session_scores"], [
            {"log": "a/match.jsonl.gz", "score": 80.0},
            {"log": "b/match.jsonl.gz", "score": None},
        ])
        unnamed = replay_logs.playstyle_json(
            [("move.pyla", 10, 20, 0, 0, "50%", 40.0, "")], 1,
            scores_by_style=[[80.0]]
        )["styles"][0]
        self.assertEqual(unnamed["session_scores"], [{"log": "log 1", "score": 80.0}])

    def test_an_unreadable_log_keeps_its_place_in_the_scores(self):
        # The loop skipped a truncated gzip, so every later score moved one log
        # name up and the artifact blamed the wrong file.
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            bad = os.path.join(tmp, "bad.jsonl.gz")
            with open(bad, "wb") as handle:
                handle.write(b"\x1f\x8b\x08\x00")
            style = _write_style(tmp, "style.pyla", "movement = (1, 0)\n")
            target = os.path.join(tmp, "scores.json")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log + "," + bad,
                    "--playstyles", style, "--playstyles-json", target,
                ])
            with open(target, encoding="utf-8") as handle:
                payload = json.load(handle)
        self.assertEqual(code, 1)
        scores = payload["styles"][0]["session_scores"]
        self.assertEqual([entry["log"] for entry in scores],
                         [os.path.basename(log), "bad.jsonl.gz"])
        self.assertIsNotNone(scores[0]["score"])
        self.assertIsNone(scores[1]["score"])
        self.assertEqual(payload["unreadable_logs"], ["bad.jsonl.gz"])

    def test_the_json_carries_the_run_verdict(self):
        rows = [("move.pyla", 10, 20, 0, 0, "50%", 40.0, "")]

        below = replay_logs.playstyle_json(
            rows, 1, [[40.0]], passed=False, min_score=50.0)
        green = replay_logs.playstyle_json(rows, 1, [[40.0]], passed=True)

        self.assertFalse(below["passed"])
        self.assertEqual(below["min_score"], 50.0)
        self.assertTrue(green["passed"])
        self.assertNotIn("min_score", green)

    def test_the_json_names_the_styles_below_the_minimum(self):
        rows = [("slow.pyla", 10, 20, 0, 0, "50%", 40.0, "")]
        below = replay_logs.playstyle_json(
            rows, 1, [[40.0]], passed=False, min_score=50.0,
            below_minimum=[{"playstyle": "slow.pyla", "worst_session": 40.0}])
        plain = replay_logs.playstyle_json(rows, 1, [[40.0]], passed=True)

        self.assertEqual(below["below_minimum"],
                         [{"playstyle": "slow.pyla", "worst_session": 40.0}])
        self.assertNotIn("below_minimum", plain)

    def test_an_unscored_style_carries_null(self):
        style = replay_logs.playstyle_json(
            [("quiet.pyla", 0, 0, 0, 0, "-", "", "")], 1)["styles"][0]
        self.assertIsNone(style["free_ball_pct"])
        self.assertIsNone(style["worst_session"])
        self.assertEqual(style["sessions"], 0)
        self.assertIsNone(style["best_session"])
        self.assertIsNone(style["spread"])
        self.assertIsNone(style["strong_session_pct"])
        self.assertIsNone(style["median_session"])
        self.assertFalse(style["best"])

    def test_the_json_reports_the_session_count_and_the_spread(self):
        # Two scored sessions, one unscored: the spread is the distance
        # between the best and the worst score, so a script does not have to
        # rebuild it from a private score list.
        style = replay_logs.playstyle_json(
            [("move.pyla", 10, 20, 0, 0, "50%", 40.0, "")], 2,
            scores_by_style=[[40.0, 90.0, None]])["styles"][0]

        self.assertEqual(style["sessions"], 2)
        self.assertEqual(style["best_session"], 90.0)
        self.assertEqual(style["worst_session"], 40.0)
        self.assertEqual(style["spread"], 50.0)

    def test_a_long_style_name_is_not_cut_in_the_json_or_the_csv(self):
        # The console table pads a name to 28 columns. The export used to
        # store that shortened label, so two long names could look the same
        # to a script.
        name = "ball_hawk_counter_press_defence.pyla"
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, name, "movement = (1, 0)\n")
            target = os.path.join(tmp, "styles.json")
            out_csv = os.path.join(tmp, "styles.csv")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log, "--playstyles", style,
                    "--playstyles-json", target, "--playstyles-csv", out_csv,
                ])
            with open(target, encoding="utf-8") as handle:
                payload = json.load(handle)
            with open(out_csv, encoding="utf-8") as handle:
                table = handle.read()
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(payload["styles"][0]["playstyle"], name)
        self.assertIn(name + ",", table)

    def test_the_cli_writes_the_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "move.pyla", "movement = (1, 0)\n")
            target = os.path.join(tmp, "styles.json")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log, "--playstyles", style,
                    "--playstyles-json", target,
                ])
            with open(target, encoding="utf-8") as handle:
                payload = json.load(handle)
            frames = len(parse_log(log))
            leftovers = [name for name in os.listdir(tmp) if name.endswith(".tmp")]
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(payload["logs"], 1)
        self.assertEqual(payload["log_files"], [os.path.basename(log)])
        self.assertEqual(payload["styles"][0]["playstyle"], "move.pyla")
        self.assertEqual(payload["styles"][0]["frames"], frames)
        self.assertTrue(payload["passed"])
        self.assertNotIn("min_score", payload)
        self.assertIsNone(payload["styles"][0]["trend"])
        self.assertEqual(leftovers, [])
        self.assertIn("json: " + target, out.getvalue())

    def test_two_logs_with_one_basename_are_named_by_folder(self):
        # `a/match.jsonl.gz` and `b/match.jsonl.gz` were both exported as
        # "match.jsonl.gz", so the artifact could not say which files it ran.
        sample = os.path.join(HERE, "fixtures", "pyla", "sample-match-complete.jsonl")
        with tempfile.TemporaryDirectory() as tmp:
            logs = []
            for folder in ("a", "b"):
                os.makedirs(os.path.join(tmp, folder))
                path = os.path.join(tmp, folder, "match.jsonl.gz")
                with open(sample, encoding="utf-8") as source, \
                        gzip.open(path, "wt", encoding="utf-8") as target:
                    target.write(source.read())
                logs.append(path)
            style = _write_style(tmp, "move.pyla", "movement = (1, 0)\n")
            target = os.path.join(tmp, "styles.json")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", ",".join(logs),
                    "--playstyles", style, "--playstyles-json", target,
                ])
            with open(target, encoding="utf-8") as handle:
                payload = json.load(handle)
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(payload["log_files"],
                         ["a/match.jsonl.gz", "b/match.jsonl.gz"])
        self.assertIn("a/match.jsonl.gz, b/match.jsonl.gz", out.getvalue())

    def test_the_json_carries_the_session_trend(self):
        trend = {"metric": "free ball", "older": 25.0, "newer": 75.0, "delta": 50.0}
        payload = replay_logs.playstyle_json(
            [("move.pyla", 10, 20, 0, 0, "50%", 40.0, "")], 2,
            scores_by_style=[[40.0, 60.0]], trends=[trend])
        self.assertEqual(payload["styles"][0]["trend"], trend)
        plain = replay_logs.playstyle_json(
            [("move.pyla", 10, 20, 0, 0, "50%", 40.0, "")], 1)
        self.assertNotIn("trend", plain["styles"][0])

    def test_the_json_carries_the_strong_session_rate_by_half(self):
        payload = replay_logs.playstyle_json(
            [("move.pyla", 10, 20, 0, 0, "50%", 40.0, "")], 4,
            scores_by_style=[[40.0, 80.0, 75.0, 90.0]])
        retention = payload["styles"][0]["retention"]
        self.assertEqual(retention["older"], 50.0)
        self.assertEqual(retention["newer"], 100.0)
        self.assertEqual(retention["delta"], 50.0)
        self.assertEqual(retention["threshold"], 70)

    def test_the_json_reports_a_run_below_the_minimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "still.pyla", "movement = (0, 0)\n")
            target = os.path.join(tmp, "styles.json")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log, "--playstyles", style,
                    "--playstyles-json", target, "--min-score", "50",
                ])
            with open(target, encoding="utf-8") as handle:
                payload = json.load(handle)
        self.assertEqual(code, 1, err.getvalue())
        self.assertFalse(payload["passed"])
        self.assertEqual(payload["min_score"], 50.0)

    def test_a_playstyle_listed_twice_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", "movement = (1, 0)\n")
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = replay_logs.main(["vanta.harness.replay_logs", "--list", log,
                                         "--playstyles", style + "," + style])
        self.assertEqual(code, 2)
        self.assertIn("listed twice", err.getvalue())

    def test_an_output_cannot_replace_the_style(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", "movement = (1, 0)\n")
            with open(style, encoding="utf-8") as handle:
                before = handle.read()
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = replay_logs.main(["vanta.harness.replay_logs", "--list", log,
                                         "--playstyles", style,
                                         "--playstyles-json", style])
            with open(style, encoding="utf-8") as handle:
                after = handle.read()
        self.assertEqual(code, 2)
        self.assertIn("cannot replace an input file", err.getvalue())
        self.assertEqual(after, before)

    def test_an_output_cannot_replace_the_builtin_playstyle(self):
        # ball_hawk.pyla is read on every run but is not in --playstyles, so the
        # input guard missed it and an artifact replaced the playstyle.
        target = bundled_playstyle()
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", "movement = (1, 0)\n")
            with open(target, "rb") as handle:
                before = handle.read()
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", log, "--playstyles", style,
                    "--playstyles-csv", target,
                ])
            with open(target, "rb") as handle:
                after = handle.read()
        self.assertEqual(code, 2)
        self.assertIn("cannot replace an input file", err.getvalue())
        self.assertEqual(after, before)

    def test_an_output_cannot_replace_a_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "style.pyla", "movement = (1, 0)\n")
            with open(log, "rb") as handle:
                before = handle.read()
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = replay_logs.main(["vanta.harness.replay_logs", "--list", log,
                                         "--playstyles", style,
                                         "--playstyles-csv", log])
            with open(log, "rb") as handle:
                after = handle.read()
        self.assertEqual(code, 2)
        self.assertIn("cannot replace an input file", err.getvalue())
        self.assertEqual(after, before)

    def test_the_json_flag_needs_a_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            target = os.path.join(tmp, "styles.json")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main(["vanta.harness.replay_logs", "--list", log,
                                         "--playstyles-json", target])
            self.assertFalse(os.path.exists(target))
        self.assertEqual(code, 2)
        self.assertIn("--playstyles-json needs --playstyles", err.getvalue())

class HarnessJsonTest(unittest.TestCase):
    def test_the_packaged_replay_passes_the_json_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = _write_complete_log(tmp)
            style = _write_style(tmp, "move.pyla", "movement = (1, 0)\n")
            target = os.path.join(tmp, "styles.json")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = pyla_harness.main([
                    "replay", "--list", log, "--playstyles", style,
                    "--playstyles-json", target,
                ])
            with open(target, encoding="utf-8") as handle:
                payload = json.load(handle)
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(payload["styles"][0]["playstyle"], "move.pyla")
