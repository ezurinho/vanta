"""Checks for `vanta compare` and its table formatting."""
import io
import unittest
from contextlib import redirect_stdout

from vanta.core import compare


class CompareTableTest(unittest.TestCase):
    def test_format_table_has_rows_and_best_line(self):
        rows = [
            {"name": "alpha", "runs": 2, "done": 2, "done_pct": 100.0, "kills": 5.0,
             "deaths": 1.0, "hit_pct": 60.0, "obj_pct": 90.0},
            {"name": "beta", "runs": 2, "done": 1, "done_pct": 50.0, "kills": 2.0,
             "deaths": 2.0, "hit_pct": 40.0, "obj_pct": 70.0},
        ]
        table = compare.format_table(rows)
        self.assertIn("playstyle", table)
        self.assertIn("alpha", table)
        self.assertIn("100%", table)
        self.assertIn("best: alpha", table)

    def test_empty_rows_is_honest(self):
        self.assertEqual(compare.format_table([]), "no playstyles compared")

    def test_unknown_mode_is_a_setup_error(self):
        err = io.StringIO()
        import contextlib
        with contextlib.redirect_stderr(err):
            code = compare.run_compare(["ball_hawk"], ("nope",), 1, 1)
        self.assertEqual(code, 2)
        self.assertIn("unknown mode", err.getvalue())

    def test_real_bench_compare_one_match(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = compare.run_compare(["ball_hawk"], ("gem_grab",), 1, 1)
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("BALL HAWK", text)
        self.assertIn("best:", text)
        self.assertIn("%", text)


if __name__ == "__main__":
    unittest.main()
