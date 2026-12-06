"""The headless gate: every test except the three that build a Tk window.

The CI workflow also runs the full `discover`: `test_ui_app`,
`test_persistence_ui` and `test_mark` build a Tk root, and the windowed
layout checks at 1120x700 are green, so the whole suite blocks like this
slice. The rule
lives here, once, where a test can read it
(`tests/test_headless_suite.py`): a gate that silently listed nothing would
exit 5, and a gate that listed the window modules would run them.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The three modules that build a real window; everything else is headless.
WINDOW_MODULES = ("test_ui_app", "test_persistence_ui", "test_mark")


def names(root: str = ROOT) -> list:
    """`tests.<module>` for every test module that never opens a window."""
    folder = os.path.join(root, "tests")
    found = []
    for name in sorted(os.listdir(folder)):
        if not (name.startswith("test_") and name.endswith(".py")):
            continue
        if name[:-3] in WINDOW_MODULES:
            continue
        found.append("tests.%s" % name[:-3])
    return found


def main(argv=None) -> int:
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    suite = unittest.defaultTestLoader.loadTestsFromNames(names())
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
