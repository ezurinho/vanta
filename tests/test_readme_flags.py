"""The README's flags, checked against the parsers and the launcher shim.

``README.md`` drives the operator through ``vanta.cmd setup``, ``--shadow``,
``--shot``, ``--live --arm --allow`` and ``--check --lang``. Those last flags
live in ``vanta/core/live.py``, which the generated ``vanta.cmd`` reaches only
because ``installer.boot_text()`` sends an unknown first argument to
``vanta.live``. This module fails if the README names a flag no parser
registers, or if the shim stops routing to the live entry point. The scanner
reads ``add_argument`` calls, not quoted prose: a flag that only appears in a
docstring or a message is not evidence that a parser accepts it.
"""

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

README = ROOT / "README.md"
SOURCES = (
    "vanta/__main__.py",
    "vanta/core/live.py",
    "vanta/core/setup.py",
    "vanta/core/doctor.py",
    "vanta/core/capture.py",
    "vanta/core/pipeline_bench.py",
    "vanta/pyla.py",
    "vanta/gui.py",
    "vanta/core/draft_cli.py",
    "vanta/core/compare.py",
    "vanta/core/plan_cli.py",
    "vanta/core/backup_cli.py",
    "vanta/core/brief_cli.py",
    "vanta/core/agent_cli.py",
)
FLAG = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]*)")


def readme_flags():
    return set(FLAG.findall(README.read_text(encoding="utf-8")))


def registered_flags(text):
    """The flags a parser registers, not the flags its prose mentions."""
    flags = set()
    for node in ast.walk(ast.parse(text)):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument"):
            continue
        for argument in node.args:
            if (isinstance(argument, ast.Constant)
                    and isinstance(argument.value, str)
                    and argument.value.startswith("--")):
                flags.add(argument.value)
    return flags


def accepted_flags():
    flags = {"--help"}
    for relative in SOURCES:
        flags.update(registered_flags((ROOT / relative).read_text(encoding="utf-8")))
    return flags


class ReadmeFlags(unittest.TestCase):
    def test_every_readme_flag_is_accepted_by_a_parser(self):
        missing = sorted(readme_flags() - accepted_flags())
        self.assertEqual(
            [], missing, "README names flags no parser accepts: %s" % ", ".join(missing))

    def test_the_scanner_ignores_a_flag_that_lives_only_in_prose(self):
        text = '"""Runs --ghost-mode."""\nparser.add_argument("--real-flag")\n'
        self.assertNotIn("--ghost-mode", registered_flags(text))
        self.assertIn("--real-flag", registered_flags(text))

    def test_the_launcher_routes_the_live_flags_to_vanta_live(self):
        import installer

        boot = installer.boot_text()
        top = boot.split("_TOP = ", 1)[1].split("}", 1)[0]
        for flag in ("--shadow", "--shot", "--live", "--arm", "--allow", "--check"):
            self.assertNotIn(
                flag, top, "%s would reach vanta.__main__, which rejects it" % flag)
        self.assertIn("from vanta.live import main", boot)


if __name__ == "__main__":
    unittest.main()
