"""The repo's quality gates, run with the tests: lint when ruff is installed.

The gate is defined once, in `pyproject.toml` (`[tool.ruff.lint]`), and this
runs exactly that: no rule list here to drift from the config. Without ruff
the test skips instead of failing a checkout that only wants the engine.
"""
import os
import re
import subprocess
import sys
import unittest
from importlib.util import find_spec
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ruff_missing() -> bool:
    """True when the gate cannot run: no ruff in this interpreter."""
    return find_spec("ruff") is None


class LintGateTest(unittest.TestCase):
    def test_the_lint_gate_passes(self):
        if ruff_missing():
            self.skipTest("ruff is not installed: pip install -e .[dev]")
        result = subprocess.run(
            [sys.executable, "-m", "ruff", "check", ".", "--no-cache"],
            cwd=ROOT, capture_output=True, text=True)
        output = (result.stdout or "") + (result.stderr or "")
        self.assertEqual(result.returncode, 0, output)

    def test_a_checkout_without_ruff_skips_instead_of_passing(self):
        # The skip is the honest outcome, not a silent green: the runner shows
        # it as skipped and says how to install the gate.
        with mock.patch.object(sys.modules[__name__], "ruff_missing",
                               return_value=True):
            with self.assertRaises(unittest.SkipTest) as caught:
                self.test_the_lint_gate_passes()
        self.assertIn("pip install -e .[dev]", str(caught.exception))


class VersionTest(unittest.TestCase):
    def test_every_declaration_matches_the_package(self):
        """The package, the tag helper and the notes cannot drift apart."""
        from vanta import __version__
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as fh:
            text = fh.read()
        declared = re.search(r'^version = "([^"]+)"', text, re.M)
        self.assertIsNotNone(declared)
        self.assertEqual(declared.group(1), __version__)

        with open(os.path.join(ROOT, ".github", "version"), encoding="utf-8") as fh:
            tag_version = fh.read().strip()
        self.assertEqual(tag_version, __version__, ".github/version is the tag source")

        with open(os.path.join(ROOT, "docs", "RELEASE_NOTES.md"), encoding="utf-8") as fh:
            heading = fh.readline().strip()
        self.assertEqual(heading, "# VANTA " + __version__,
                         "the release notes must name the version they ship")
