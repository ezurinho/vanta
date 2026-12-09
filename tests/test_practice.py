"""The practice command must reject a map id it cannot resolve.

A typo used to fall back to the mode's pool, so `--practice --map typo` ran a
full match on an unrelated map and looked successful.
"""
import contextlib
import io
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from vanta.core.training import practice

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNIVERSAL = os.path.join(ROOT, "playstyles", "universal.pyla")


class PracticeMapTest(unittest.TestCase):
    def test_an_unknown_map_is_rejected_before_a_match(self):
        out = io.StringIO()
        result = SimpleNamespace(won=False, finished=True, map_name="",
                                 seconds=0.0, goals=0, kills=0, deaths=0,
                                 dealt=0.0)
        with mock.patch("vanta.core.training.run_match", return_value=result) as run:
            with contextlib.redirect_stdout(out):
                code = practice(UNIVERSAL, modes=("showdown_trio",), matches=1,
                                map_id="not-a-map", record=False)
        self.assertEqual(code, 2)
        self.assertIn("unknown map: not-a-map", out.getvalue())
        run.assert_not_called()
