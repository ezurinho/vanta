from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

from vanta import gui


class UiSmokeDispatchTest(unittest.TestCase):
    def test_ui_smoke_runs_before_the_main_window(self):
        calls = []
        fake = types.ModuleType("vanta.ui.ui_smoke")
        fake.smoke_ui = lambda: calls.append("smoke") or 0
        fake.run_ui = lambda *args, **kwargs: calls.append("run") or 0
        fake.selftest_ui = lambda *args, **kwargs: 0
        with mock.patch.dict(sys.modules, {"vanta.ui.ui_smoke": fake}):
            code = gui.main(["--ui-smoke"])
        self.assertEqual(code, 0)
        self.assertEqual(calls, ["smoke"])

    def test_a_failed_smoke_returns_its_code(self):
        fake = types.ModuleType("vanta.ui.ui_smoke")
        fake.smoke_ui = lambda: 1
        fake.run_ui = lambda *args, **kwargs: 0
        fake.selftest_ui = lambda *args, **kwargs: 0
        with mock.patch.dict(sys.modules, {"vanta.ui.ui_smoke": fake}):
            self.assertEqual(gui.main(["--ui-smoke"]), 1)


if __name__ == "__main__":
    unittest.main()
