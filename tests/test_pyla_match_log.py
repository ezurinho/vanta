"""The match log parser keeps its line numbers and names the bad field."""

import contextlib
import gzip
import io
import json
import os
import shutil
import tempfile
import unittest

from vanta.harness import (
    pyla_harness,  # noqa: E402
    replay_logs,  # noqa: E402
)
from vanta.harness.match_log import MatchLogError, parse_events, parse_log, validate_frame  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

SHAPE = os.path.join(HERE, "fixtures", "pyla", "sample-match-shape.jsonl")
COMPLETE = os.path.join(HERE, "fixtures", "pyla", "sample-match-complete.jsonl")

def write_log(folder, lines, name="match.jsonl"):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        for line in lines:
            handle.write(line + "\n")
    return path

class ParseTest(unittest.TestCase):
    def test_the_shape_example_has_three_match_frames(self):
        frames = parse_log(SHAPE)
        self.assertEqual(len(frames), 3)
        self.assertEqual(frames[0]["map_position"], {"col": 10, "row": 8})
        self.assertEqual(frames[1]["map_position"], [11, 8])
        self.assertEqual(frames[2]["elements_view"]["ball"], [])
        self.assertEqual(frames[0]["det"]["player"][0], [900, 500, 940, 540])

    def test_a_real_gzip_log_reads_the_same_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match.jsonl.gz")
            with open(SHAPE, "rb") as source, gzip.open(path, "wb") as target:
                shutil.copyfileobj(source, target)
            self.assertEqual(len(parse_log(path)), 3)

    def test_the_complete_log_covers_every_match_event(self):
        events = parse_events(COMPLETE)
        self.assertEqual([event["state"] for event in events], [
            "lobby", "countdown", "match", "match", "match", "match",
            "result", "rewards"])
        self.assertEqual(events[1]["countdown"], 3)
        self.assertEqual(events[6]["result"]["outcome"], "victory")
        self.assertEqual(events[7]["rewards"][0]["name"], "coins")
        self.assertEqual(len(parse_log(COMPLETE)), 4)

    def test_a_bad_reward_names_its_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({
                "state": "rewards",
                "rewards": [{"name": "coins", "amount": 200}, {"name": "tokens"}],
            })])
            with self.assertRaises(MatchLogError) as caught:
                parse_events(path)
        self.assertIn("rewards[1].amount", str(caught.exception))

    def test_validate_frame_skips_a_lobby_line(self):
        self.assertFalse(validate_frame({"state": "lobby", "det": {}}))
        self.assertTrue(validate_frame({
            "state": "match", "det": {"player": [[0, 0, 10, 10]]},
            "walls": [], "elements_view": {"ball": []},
        }))

    def test_invalid_json_names_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({"state": "lobby"}), "{oops"])
            with self.assertRaises(MatchLogError) as caught:
                parse_log(path)
        self.assertIn("line 2", str(caught.exception))
        self.assertIn("invalid JSON", str(caught.exception))

    def test_a_walls_string_names_walls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({
                "state": "match", "det": {"player": [[0, 0, 10, 10]]},
                "walls": "wall",
            })])
            with self.assertRaises(MatchLogError) as caught:
                parse_log(path)
        self.assertIn("line 1", str(caught.exception))
        self.assertIn("walls is not a list of boxes", str(caught.exception))

    def test_a_bad_ball_point_names_the_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({
                "state": "match", "det": {"player": [[0, 0, 10, 10]]},
                "elements_view": {"ball": [{"point": [1]}]},
            })])
            with self.assertRaises(MatchLogError) as caught:
                parse_log(path)
        self.assertIn("elements_view.ball[0].point", str(caught.exception))

    def test_a_non_text_brawler_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({
                "state": "match", "det": {"player": [[0, 0, 10, 10]]},
                "_brawler": ["bull"],
            })])
            with self.assertRaises(MatchLogError) as caught:
                parse_log(path)
        self.assertIn("_brawler is not text", str(caught.exception))

    def test_a_bad_map_position_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({
                "state": "match", "det": {"player": [[0, 0, 10, 10]]},
                "map_position": {"col": 3},
            })])
            with self.assertRaises(MatchLogError) as caught:
                parse_log(path)
        self.assertIn("map_position needs col and row", str(caught.exception))

    def test_a_blank_line_names_its_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, ["", "{}"])
            with self.assertRaises(MatchLogError) as caught:
                parse_log(path)
        self.assertIn("line 1: blank line", str(caught.exception))

    def test_a_log_without_match_frames_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({"state": "lobby", "det": {}})])
            with self.assertRaises(MatchLogError) as caught:
                parse_log(path)
        self.assertIn("no match frames", str(caught.exception))

    def test_a_missing_path_is_a_clear_error(self):
        with self.assertRaises(MatchLogError) as caught:
            parse_log("/missing/match.jsonl.gz")
        self.assertIn("missing log", str(caught.exception))

class ValidateCommandTest(unittest.TestCase):
    def run_main(self, argv):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = replay_logs.main(["vanta.harness.replay_logs"] + argv)
        return code, out.getvalue(), err.getvalue()

    def test_the_complete_example_passes(self):
        code, out, err = self.run_main(["--validate", COMPLETE])
        self.assertEqual(code, 0, err)
        self.assertIn("log OK: 4 match frames", out)
        # The fixture is one bull match. The validator names it, so a mixed log
        # can no longer pass as a clean frame count.
        self.assertIn("brawler bull", out)

    def test_mixed_brawlers_are_named(self):
        frames = [{"_brawler": "bull"}, {"_brawler": "colt"}, {"_brawler": "bull"}]
        self.assertEqual(replay_logs.brawler_summary(frames),
                         "mixed brawlers: bull, colt")
        self.assertEqual(replay_logs.brawler_summary([{}]), "brawler unknown")

    def test_the_packaged_command_reaches_the_parser(self):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pyla_harness.main(["validate", COMPLETE])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("log OK: 4 match frames", out.getvalue())

    def test_an_invalid_log_exits_two_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, [json.dumps({"state": "lobby"}), "{oops"])
            code, _out, err = self.run_main(["--validate", path])
        self.assertEqual(code, 2)
        self.assertIn("line 2", err)
        self.assertNotIn("Traceback", err)

if __name__ == "__main__":
    unittest.main()
