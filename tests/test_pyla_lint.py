"""The linter is what keeps a playstyle honest between game patches: it loads
the real 1.1 API from the install and runs the file against it. A test here is
not about the current playstyle - it is about the harness still biting, so the
files in playstyles/ are checked on every run the machine can do it."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "pyla_lint.py"

# The real API is the point of the lint, so it is read from the install. The
# path comes from PYLA_API first: another machine can point it anywhere.
CANDIDATES = (
    os.environ.get("PYLA_API"),
    r"C:/Games/jsjsjsjs/brawl stars/pyla-stable-v1.1/cfgs_and_internal/playstyles/skeleton.py",
    str(ROOT.parent / "pyla-stable-v1.1" / "cfgs_and_internal" / "playstyles" / "skeleton.py"),
)
API = next((p for p in CANDIDATES if p and Path(p).is_file()), None)


@unittest.skipUnless(API, "the Pyla install's skeleton.py was not found (set PYLA_API)")
class PlaystyleLintTest(unittest.TestCase):
    def lint(self, playstyle, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(playstyle), "--api", API,
             "--frames", "30", *extra],
            cwd=ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace")

    def assert_clean(self, playstyle, *extra):
        proc = self.lint(playstyle, *extra)
        self.assertRegex(proc.stdout, r"scenarios failed: 0/\d+",
                         "%s failed:\n%s%s" % (playstyle, proc.stdout, proc.stderr))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_trio_showdown_v4_passes(self):
        self.assert_clean("playstyles/trio_showdown_v4.pyla", "--brawler", "bull")

    def test_trio_showdown_v4_passes_on_a_ranged_body(self):
        self.assert_clean("playstyles/trio_showdown_v4.pyla", "--brawler", "piper")

    def test_ball_hawk_passes(self):
        self.assert_clean("playstyles/ball_hawk.pyla")

    def test_universal_passes(self):
        # The shipped brain is the one file every mode loads, and it is the
        # one the lint did not cover: a NameError on its first frame would
        # only appear in a real match, where nobody is watching a stack trace.
        self.assert_clean("playstyles/universal.pyla", "--brawler", "bull")

    def test_universal_passes_on_a_ranged_body(self):
        self.assert_clean("playstyles/universal.pyla", "--brawler", "piper")

    def test_the_harness_still_bites(self):
        # A file that only walks left fails the gas scenarios: the point of the
        # harness is that a regression here cannot pass.
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "walks_left.pyla"
            bad.write_text(
                '{"name": "walks left", "gamemodes": ["trio showdown"]}\n'
                "movement = (-100.0, 0.0)\n", encoding="utf-8")
            proc = self.lint(bad)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        # The direction check is what has to fail: a file that never sets a
        # movement fails too, and that must not be able to stand in for this.
        self.assertIn("cube_in_gas", proc.stdout)
        self.assertIn("should not walk into it", proc.stdout)
        self.assertNotRegex(proc.stdout, re.compile(r"scenarios failed: 0/"))


if __name__ == "__main__":
    unittest.main()
