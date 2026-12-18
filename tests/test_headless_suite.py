"""The gate's rule: which test modules run without opening a window.

`scripts/headless_suite.py` is the CI workflow's blocking step, and the
modules it leaves out are the five that build a real Tk window. A change to
that list is a change to what CI promises, so it is tested here.
"""
import contextlib
import importlib.util
import io
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "headless_suite.py")


def load():
    """Import `scripts/headless_suite.py` by path: scripts is not a package."""
    spec = importlib.util.spec_from_file_location("headless_suite", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class HeadlessSuiteTest(unittest.TestCase):
    def test_the_gate_is_every_module_but_the_five_window_ones(self):
        listed = load().names()
        # An empty gate would make `python -m unittest` exit 5 with nothing
        # run; a gate that lists a window module would run it.
        self.assertGreater(len(listed), 30, "the gate names nothing")
        self.assertNotIn("tests.test_ui_app", listed)
        self.assertNotIn("tests.test_persistence_ui", listed)
        self.assertNotIn("tests.test_mark", listed)
        self.assertNotIn("tests.test_ui_home_brief", listed)
        self.assertNotIn("tests.test_ui_mode", listed)
        self.assertIn("tests.test_i18n", listed)
        # If one of the three is renamed, the gate would include the new
        # name silently: the module it promises to leave out must exist.
        for name in load().WINDOW_MODULES:
            with self.subTest(name=name):
                self.assertTrue(
                    os.path.isfile(os.path.join(ROOT, "tests", name + ".py")),
                    "%s is not a test module any more" % name)
        for name in listed:
            with self.subTest(name=name):
                self.assertIsNotNone(importlib.util.find_spec(name), name)


class HeadlessGateExitTest(unittest.TestCase):
    def test_a_gate_whose_modules_all_skipped_fails(self):
        # Every module can skip at import time when a dependency is missing.
        # The runner then reports "Ran 0 tests" and a success status; the gate
        # used to keep that status because the skip list was non-empty.
        module = load()
        original = module.load
        module.load = lambda root=module.ROOT: (
            unittest.TestSuite(),
            ["tests.test_ui_app (Tk is unavailable)"],
        )
        stderr = io.StringIO()
        try:
            with contextlib.redirect_stderr(stderr), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = module.main([])
        finally:
            module.load = original
        self.assertEqual(code, 5)
        self.assertIn("ran no tests", stderr.getvalue())
        self.assertIn("nothing was verified", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
