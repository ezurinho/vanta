"""fuzz --playstyle and --all: every bundled playstyle survives the fuzzer."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.harness import fuzz_env  # noqa: E402


def run_fuzz(*argv):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = fuzz_env.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class FuzzAllTest(unittest.TestCase):
    def test_every_bundled_playstyle_passes_the_fuzzer(self) -> None:
        code, out, _ = run_fuzz("5", "--seed", "1000", "--all")
        self.assertEqual(code, 0, out)
        files = [n for n in os.listdir(os.path.join(ROOT, "playstyles"))
                 if n.lower().endswith(".pyla")]
        self.assertIn("SUMMARY: %d files, %d passed, 0 failed" % (len(files), len(files)), out)
        for name in files:
            self.assertIn("PASS %s" % name, out)
        self.assertNotIn("FAIL", out.replace("0 failed", ""))

    def test_all_covers_the_three_fixed_files(self) -> None:
        _, out, _ = run_fuzz("5", "--seed", "1000", "--all")
        for name in ("universal.pyla", "trio_hybrid_p11_community.pyla",
                     "trio_showdown_v4.pyla", "zone_holder.pyla",
                     "gem_grabber.pyla"):
            self.assertIn("PASS %s" % name, out)

    def test_the_gem_grab_brain_survives_hostile_states(self) -> None:
        path = os.path.join(ROOT, "playstyles", "gem_grabber.pyla")
        info = fuzz_env.load_brawlers()
        result = fuzz_env.fuzz_one(path, 250, 1000, info)
        self.assertEqual(result["failures"], {})

    def test_playstyle_flag_runs_only_that_file(self) -> None:
        path = os.path.join(ROOT, "playstyles", "universal.pyla")
        code, out, _ = run_fuzz("5", "--seed", "1000", "--playstyle", path)
        self.assertEqual(code, 0, out)
        self.assertIn("UNIVERSAL / fuzz", out)
        self.assertIn("RESULT: PASS", out)
        self.assertNotIn("SUMMARY", out)

    def test_missing_playstyle_exits_two_without_a_traceback(self) -> None:
        code, _, err = run_fuzz("5", "--playstyle", "does-not-exist.pyla")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        self.assertNotIn("Traceback", err)

    def test_playstyle_and_all_together_exit_two(self) -> None:
        code, _, err = run_fuzz("5", "--all", "--playstyle",
                                os.path.join(ROOT, "playstyles", "universal.pyla"))
        self.assertEqual(code, 2)
        self.assertIn("not both", err)

    def test_the_harness_command_forwards_playstyle_and_all(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "vanta.harness.pyla_harness", "fuzz", "3",
             "--seed", "1000", "--all"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("SUMMARY:", result.stdout)
        self.assertIn("0 failed", result.stdout)

    def test_universal_survives_the_seeds_that_used_to_crash(self) -> None:
        path = os.path.join(ROOT, "playstyles", "universal.pyla")
        info = fuzz_env.load_brawlers()
        result = fuzz_env.fuzz_one(path, 250, 1000, info)
        self.assertEqual(result["failures"], {})


if __name__ == "__main__":
    unittest.main()
