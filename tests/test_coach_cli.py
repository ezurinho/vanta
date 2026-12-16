"""`python -m vanta coach`: the report on stdout, the mode filter and usage."""
from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from vanta.core import coach_cli, resources
from vanta.core.learning import Learning


class CoachCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ,
                                   {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        folder = resources.app_data_dir()
        learning = Learning(os.path.join(folder, "learning.json"))
        for _ in range(3):
            learning.record("bounty", "piper", 2, 60.0, finished=True,
                            won=True, playstyle="hawk.pyla")
        for _ in range(2):
            learning.record("bounty", "bull", 0, 60.0, finished=True,
                            won=False, playstyle="base.pyla")

    def _run(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = coach_cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_default_prints_the_report_across_every_mode(self):
        code, text, err = self._run()
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("# VANTA coach report", text)
        self.assertIn("mode: all modes", text)
        self.assertIn("| Piper | 3 | 3-0 | 100% | 2.0 | 3/5 |", text)
        self.assertIn("## mode pick", text)
        self.assertIn("best in all modes: Piper (3-0, 100%)", text)

    def test_a_mode_narrows_the_report_and_writes_nothing(self):
        folder = resources.app_data_dir()
        before = sorted(os.listdir(folder))
        code, text, err = self._run("--mode", "bounty")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("mode: bounty", text)
        self.assertIn("best in bounty: Piper (3-0, 100%)", text)
        self.assertIn("| hawk.pyla (best) | 3 | 3-0 | 100% | 2.0 |", text)
        self.assertEqual(sorted(os.listdir(folder)), before)

    def test_an_unknown_mode_is_a_usage_error(self):
        code, text, err = self._run("--mode", "mystery")
        self.assertEqual(code, 2)
        self.assertEqual(text, "")
        self.assertIn("unknown mode: mystery", err)
        self.assertIn("gem_grab", err)


if __name__ == "__main__":
    unittest.main()
