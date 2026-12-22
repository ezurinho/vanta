"""The report must total how often the playstyle stood still."""

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest

from vanta.harness import (
    bundled_playstyle,
    check_env,  # noqa: E402
)


class MovementSummary(unittest.TestCase):
    def run_check(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("metadata\n")
                fh.write(body)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = check_env.main([path])
        return code, out.getvalue()

    def test_a_missing_playstyle_stops_before_a_half_run(self):
        # parser.error() raised SystemExit past pyla_harness.main, and the
        # first file was already replayed when the second one failed.
        with tempfile.TemporaryDirectory() as tmp:
            good = os.path.join(tmp, "good.pyla")
            with open(good, "w", encoding="utf-8") as fh:
                fh.write("metadata\nmovement = (1.0, 0.0)\n")
            missing = os.path.join(tmp, "missing.pyla")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = check_env.main([good, missing])
        self.assertEqual(code, 2)
        self.assertNotIn("BALL HAWK", out.getvalue())
        self.assertIn("cannot read", err.getvalue())

    def test_a_playstyle_that_never_moves_is_reported_as_still(self):
        _code, out = self.run_check("movement = (0.0, 0.0)\n")
        line = [row for row in out.splitlines() if row.startswith("MOVEMENT:")][0]
        still, total, failed = (int(n) for n in re.findall(r"\d+", line))
        self.assertEqual(still, total, line)
        self.assertEqual(failed, 0, line)

    def test_the_bundled_playstyle_moves(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            check_env.main([])
        line = [row for row in out.getvalue().splitlines() if row.startswith("MOVEMENT:")][0]
        still, total, failed = (int(n) for n in re.findall(r"\d+", line))
        self.assertLess(still, total, line)
        self.assertEqual(failed, 0, line)

    def test_a_playstyle_that_raises_is_not_counted_as_movement(self):
        _code, out = self.run_check("x = 1 / 0\n")
        line = [row for row in out.splitlines() if row.startswith("MOVEMENT:")][0]
        still, total, failed = (int(n) for n in re.findall(r"\d+", line))
        self.assertEqual(failed, total, line)
        self.assertEqual(still, 0, line)

    def test_a_playstyle_that_never_moves_fails_a_rule_scenario(self):
        code, out = self.run_check("movement = (0.0, 0.0)\n")
        self.assertEqual(code, 1, out.splitlines()[-1])
        self.assertIn("never moved", out)

    def test_summary_json_names_each_style_and_the_worst_stall(self):
        with tempfile.TemporaryDirectory() as tmp:
            moving = os.path.join(tmp, "moving.pyla")
            still = os.path.join(tmp, "still.pyla")
            summary = os.path.join(tmp, "summary.json")
            # The bundled style passes every rule; a bare movement does not
            # answer the kick scenarios, so it is not a clean comparison.
            shutil.copyfile(bundled_playstyle(), moving)
            with open(still, "w", encoding="utf-8") as fh:
                fh.write("metadata\nmovement = (0.0, 0.0)\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = check_env.main([moving, still, "--summary-json", summary])
            self.assertEqual(code, 1, out.getvalue())
            with open(summary, encoding="utf-8") as fh:
                payload = json.load(fh)
        self.assertEqual(payload["tool"], "check_env")
        self.assertEqual(payload["result"], "fail")
        rows = {row["playstyle"]: row for row in payload["styles"]}
        self.assertEqual(rows["moving.pyla"]["result"], "pass")
        self.assertIsNone(rows["moving.pyla"]["worst_scenario"])
        self.assertEqual(rows["still.pyla"]["result"], "fail")
        self.assertGreater(rows["still.pyla"]["refused"], 0)
        self.assertIsNotNone(rows["still.pyla"]["worst_scenario"])
        self.assertGreater(rows["still.pyla"]["worst_refused"], 0)

    def test_summary_cannot_replace_an_input_playstyle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("metadata\nmovement = (1.0, 0.0)\n")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = check_env.main([path, "--summary-json", path])
            self.assertEqual(code, 2)
            self.assertIn("cannot replace an input", err.getvalue())
            self.assertTrue(os.path.exists(path))

    def test_each_playstyle_gets_its_own_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            moving = os.path.join(tmp, "moving.pyla")
            still = os.path.join(tmp, "still.pyla")
            for name, body in (("moving", "movement = (1.0, 0.0)\n"),
                               ("still", "movement = (0.0, 0.0)\n")):
                with open(os.path.join(tmp, "%s.pyla" % name), "w", encoding="utf-8") as fh:
                    fh.write("metadata\n")
                    fh.write(body)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                check_env.main([moving, still])
        lines = out.getvalue().splitlines()
        per_file = [row for row in lines if row.startswith("MOVEMENT ") and ".pyla:" in row]
        self.assertEqual(len(per_file), 2, per_file)
        self.assertIn("MOVEMENT moving.pyla: 0 of 232 frames held position, 0 frames failed.", per_file)
        self.assertIn("MOVEMENT still.pyla: 232 of 232 frames held position, 0 frames failed.", per_file)
        total = [row for row in lines if row.startswith("MOVEMENT:")][0]
        self.assertIn("232 of 464 frames held position", total)

    def test_a_file_without_a_metadata_header_says_so(self):
        # The first line is always dropped before compiling. Without the JSON
        # header that line is code, and it used to disappear in silence.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bare.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("movement = (1.0, 0.0)\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                check_env.main([path])
        self.assertIn("header      not JSON metadata", out.getvalue())

    def test_a_json_header_is_not_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('{"name": "probe"}\nmovement = (1.0, 0.0)\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                check_env.main([path])
        self.assertNotIn("header      ", out.getvalue())

    def test_the_failed_scenarios_are_named_again_at_the_end(self):
        code, out = self.run_check("x = 1 / 0\n")
        self.assertEqual(code, 1)
        self.assertIn("FAILED (", out)
        self.assertIn("probe.pyla ball_free: ZeroDivisionError", out)

    def test_a_playstyle_with_no_kick_still_gets_a_line(self):
        code, out = self.run_check("movement = (1.0, 0.0)\n")
        self.assertEqual(code, 1, out.splitlines()[-1])
        per_file = [row for row in out.splitlines() if row.startswith("MOVEMENT ") and ".pyla:" in row]
        self.assertEqual(len(per_file), 1, per_file)
        self.assertIn("probe.pyla: 0 of 232 frames held position, 0 frames failed", per_file[0])

class HeldSplit(unittest.TestCase):
    """A held frame is allowed in three scenarios and a stall in the rest."""

    def run_check(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("metadata\n")
                fh.write(body)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = check_env.main([path])
        return code, out.getvalue()

    def test_a_file_reports_allowed_and_refused_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("metadata\n")
                fh.write("movement = (0.0, 0.0)\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                check_env.main([path])
        lines = out.getvalue().splitlines()
        held = [row for row in lines if row.startswith("HELD probe.pyla:")][0]
        allowed, refused = (int(n) for n in re.findall(r"\d+", held))
        self.assertEqual(allowed, 8 * len(check_env.HOLD_OK), held)
        self.assertEqual(refused, 8 * (len(check_env.SCENARIOS) - len(check_env.HOLD_OK)), held)
        total = [row for row in lines if row.startswith("HELD:")][0]
        total_allowed, total_refused = (int(n) for n in re.findall(r"\d+", total))
        self.assertEqual((total_allowed, total_refused), (allowed, refused), total)

    def test_each_scenario_splits_allowed_and_refused_holds(self):
        """A held frame is allowed only where the engine answers None."""
        _code, out = self.run_check("movement = (0.0, 0.0)\n")
        allowed = [
            row for row in out.splitlines()
            if row.startswith("MOVEMENT engine_returns_none:")
        ][0]
        self.assertIn("8 held (8 allowed, 0 refused) of 8 frames", allowed)
        refused = [
            row for row in out.splitlines() if row.startswith("MOVEMENT ball_free:")
        ][0]
        self.assertIn("8 held (0 allowed, 8 refused) of 8 frames", refused)

    def test_a_scenario_with_refused_holds_still_fails(self):
        code, out = self.run_check("movement = (0.0, 0.0)\n")
        self.assertEqual(code, 1, out.splitlines()[-1])
        self.assertIn("ball_free", out)
        self.assertIn("never moved in 8 frames", out)

class MovementCsv(unittest.TestCase):
    """The movement counts are also readable by a script."""

    def test_the_csv_has_one_lowercase_row_per_scenario(self):
        import csv

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "counts.csv")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = check_env.main(["--movement-csv", path])
            self.assertEqual(code, 0, out.getvalue().splitlines()[-1])
            self.assertIn("CSV: " + path, out.getvalue())
            with open(path, encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), len(check_env.SCENARIOS))
            self.assertEqual(list(rows[0]), [
                "playstyle", "scenario", "frames", "moved", "held_allowed",
                "held_refused", "invalid", "kicks", "result"
            ])
            for row in rows:
                frames = int(row["frames"])
                self.assertEqual(
                    int(row["moved"]) + int(row["held_allowed"]) +
                    int(row["held_refused"]), frames)
                self.assertIn(row["result"], ("pass", "fail"))
                self.assertEqual(row["playstyle"], "pyla_ball_hawk.pyla")

    def test_the_csv_cannot_replace_the_playstyle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.pyla")
            body = "metadata\nmovement = (1.0, 0.0)\n"
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = check_env.main([path, "--movement-csv", path])
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), body)
        self.assertEqual(code, 2)
        self.assertIn("--movement-csv cannot replace an input playstyle", err.getvalue())

    def test_the_chart_and_csv_cannot_share_a_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "both")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = check_env.main(["--chart", path, "--movement-csv", path])
        self.assertEqual(code, 2)
        self.assertIn("--chart and --movement-csv must be different files", err.getvalue())


class SandboxNamesTest(unittest.TestCase):
    """The harness gives a playstyle the same builtins as the live sandbox."""

    def test_every_sandbox_builtin_is_in_the_harness_globals(self):
        from vanta.core.sandbox import SAFE_BUILTINS

        for name in SAFE_BUILTINS:
            self.assertIn(name, check_env.SAFE_GLOBALS, name)

    def test_bool_and_sorted_run_in_the_harness(self):
        body = ("flags = sorted([bool(1), bool(0)])\n"
                "movement = (1.0, 0.0) if flags[-1] else (0.0, 0.0)\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "names.pyla")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("metadata\n")
                fh.write(body)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                check_env.main([path])
        text = out.getvalue()
        self.assertNotIn("NameError", text)
        line = [row for row in text.splitlines() if row.startswith("MOVEMENT:")][0]
        still, total, failed = (int(n) for n in re.findall(r"\d+", line))
        self.assertEqual(failed, 0, line)
        self.assertLess(still, total, line)


if __name__ == "__main__":
    unittest.main()
