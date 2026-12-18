"""The headless gate: every test except the five that build a Tk window.

The CI workflow runs this headless slice on Windows and Ubuntu. It does not
run the full `discover`: `test_ui_app`, `test_persistence_ui`, `test_mark`,
`test_ui_home_brief` and `test_ui_mode` build a Tk root, and those windowed checks are not
part of the headless gate. The rule lives here, once, where a test can read
it (`tests/test_headless_suite.py`): a gate that silently listed nothing
would exit 5, and a gate that listed the window modules would run them. A run
where every module skipped itself also exits 5: no test verified anything,
and a missing dependency must not turn the gate green.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The five modules that build a real window; everything else is headless.
WINDOW_MODULES = ("test_ui_app", "test_persistence_ui", "test_mark",
                  "test_ui_home_brief", "test_ui_mode")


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


def load(root: str = ROOT) -> tuple[unittest.TestSuite, list[str]]:
    """Every module's tests, plus the modules that skipped themselves.

    A module may raise `unittest.SkipTest` at import time when its dependency
    is missing (the Tk modules on a host without Tk). Loading the whole list
    at once would turn that into a loader error, so each module is loaded on
    its own and a self-skip is reported rather than failed.
    """
    if root not in sys.path:
        sys.path.insert(0, root)
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite()
    skipped = []
    for name in names(root):
        try:
            suite.addTests(loader.loadTestsFromName(name))
        except unittest.SkipTest as exc:
            skipped.append("%s (%s)" % (name, exc))
    return suite, skipped


def main(argv=None) -> int:
    suite, skipped = load()
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    for line in skipped:
        print("skipped module: %s" % line, file=sys.stderr)
    if not result.testsRun:
        # A module that skips at import time is not a test. If every module
        # does, nothing was checked, and reporting success is the same lie as
        # an empty list. CPython itself exits 5 for an empty run; the skip
        # list used to hide that from this gate.
        print("the headless gate ran no tests", file=sys.stderr)
        if skipped:
            print("every listed module skipped itself; nothing was verified",
                  file=sys.stderr)
        return 5
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
