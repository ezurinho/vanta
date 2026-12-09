"""The CLI must refuse counts that cannot produce a real run."""

import unittest
from unittest import mock

from vanta import __main__ as cli


class CountValidationTest(unittest.TestCase):
    def test_bench_refuses_a_match_count_below_one(self):
        with mock.patch("vanta.core.bench.run_bench") as run:
            self.assertEqual(cli.main(["--bench", "--matches", "0"]), 2)
            self.assertFalse(run.called)

    def test_selftest_refuses_a_frame_count_below_one(self):
        self.assertEqual(cli.main(["--selftest", "--frames", "0"]), 2)

    def test_input_bench_uses_the_requested_frame_count(self):
        # --frames is documented for the input bench, but main called
        # input_bench() with no argument, so every run measured 180 frames.
        with mock.patch("vanta.__main__.input_bench", return_value=0) as run:
            self.assertEqual(cli.main(["--input-bench", "--frames", "1"]), 0)
            run.assert_called_once_with(1)

    def test_input_bench_refuses_a_frame_count_below_one(self):
        with mock.patch("vanta.__main__.input_bench", return_value=0) as run:
            self.assertEqual(cli.main(["--input-bench", "--frames", "0"]), 2)
            self.assertFalse(run.called)

    def test_bench_refuses_an_empty_mode_list(self):
        # A comma-only value used to run no modes, print the header and exit 0.
        # A user reads that as a finished bench with no results.
        with mock.patch("vanta.core.bench.run_bench") as run:
            self.assertEqual(cli.main(["--bench", "--matches", "1", "--mode", ","]), 2)
            self.assertFalse(run.called)
