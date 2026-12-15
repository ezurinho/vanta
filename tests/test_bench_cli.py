"""The synthetic bench command: exit codes, one row per run, no crash.

The bench drives the real pipeline on the simulator. These checks read its
return code and its printed table, so a bad flag stays an error with a reason
and never a traceback.
"""
import contextlib
import io
import os
import unittest

from vanta.core.bench import run_bench

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSAL = os.path.join(HERE, "..", "playstyles", "universal.pyla")


class BenchCommandTest(unittest.TestCase):
    def test_an_unknown_mode_is_exit_two_with_a_reason(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(err):
            code = run_bench(UNIVERSAL, modes=("not_a_mode",), matches=1)
        self.assertEqual(code, 2)
        self.assertIn("unknown mode", err.getvalue())

    def test_an_unknown_brawler_is_exit_two_with_a_reason(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(err):
            code = run_bench(UNIVERSAL, modes=("brawl_ball",), matches=1,
                             brawler="not_a_brawler")
        self.assertEqual(code, 2)
        self.assertIn("unknown brawler", err.getvalue())

    def test_one_mode_and_one_match_prints_its_row_and_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run_bench(UNIVERSAL, modes=("brawl_ball",), matches=1,
                             seed=1, ally=True, brawler="bull")
        text = out.getvalue()
        self.assertEqual(code, 0, text)
        self.assertIn("playstyle:", text)
        self.assertIn("brawler: bull", text)
        self.assertIn("seeds 1-1", text)
        self.assertIn("brawl_ball", text)

    def test_the_summary_lists_each_mode_once(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run_bench(UNIVERSAL, modes=("brawl_ball", "heist"), matches=1, seed=2)
        rows = [line for line in out.getvalue().splitlines() if line.startswith("heist")]
        self.assertEqual(len(rows), 1, rows)


if __name__ == "__main__":
    unittest.main()
