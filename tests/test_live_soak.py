"""The live soak runner: off-screen rule, completed matches, decisions."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOAK = os.path.join(HERE, "..", "scripts", "live_soak.py")


def load_soak():
    spec = importlib.util.spec_from_file_location("vanta_live_soak_test", SOAK)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class WindowRuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.soak = load_soak()

    def test_the_guard_position_is_off_screen(self):
        self.assertTrue(self.soak.is_offscreen((-30000, -30000, -29811, -29956)))

    def test_a_normal_window_is_visible(self):
        self.assertFalse(self.soak.is_offscreen((100, 100, 900, 700)))

    def test_a_window_half_on_screen_is_visible(self):
        self.assertFalse(self.soak.is_offscreen((-20000, 100, -100, 700)))

    def test_a_missing_rect_is_not_trusted_as_off_screen(self):
        self.assertFalse(self.soak.is_offscreen(None))

    def test_only_the_on_screen_windows_are_reported(self):
        windows = [
            {"hwnd": 1, "rect": (-30000, -30000, -29811, -29956)},
            {"hwnd": 2, "rect": (10, 10, 900, 700)},
            {"hwnd": 3, "rect": (-30000, 0, -29811, 700)},
        ]
        visible = self.soak.visible_windows(windows)
        self.assertEqual([item["hwnd"] for item in visible], [2, 3])


class LedgerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.soak = load_soak()

    def test_a_row_without_a_panel_is_not_a_completed_match(self):
        rows = [{"panel": True}, {"panel": False}, {"panel": None}, {}]
        self.assertEqual(self.soak.completed_rows(rows), 1)

    def test_a_torn_line_is_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "ledger.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"panel": True}) + "\n")
                handle.write('{"panel": true, "torn"\n')
                handle.write("\n")
            rows = self.soak.read_rows(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(self.soak.completed_rows(rows), 1)

    def test_a_missing_ledger_is_empty(self):
        self.assertEqual(self.soak.read_rows("missing.jsonl"), [])


class ProgressTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.soak = load_soak()

    def test_the_last_stage_and_hp_win(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "live.out")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("  11s · 15 frames · stage LOBBY · hp n/a\n")
                handle.write("  60s · 90 frames · stage MATCH · hp 100%\n")
            self.assertEqual(self.soak.read_progress(path), ("MATCH", "100%"))

    def test_no_file_is_unknown_not_lobby(self):
        self.assertEqual(self.soak.read_progress("missing.out"),
                         ("unknown", "n/a"))


class DecisionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.soak = load_soak()

    def test_a_visible_window_aborts_even_at_the_limit(self):
        decision = self.soak.decide(visible=1, completed=10, limit=10)
        self.assertEqual(decision.action, "abort")

    def test_the_run_stops_at_the_limit(self):
        self.assertEqual(self.soak.decide(0, 10, 10).action, "stop")

    def test_below_the_limit_continues(self):
        self.assertEqual(self.soak.decide(0, 9, 10).action, "continue")


if __name__ == "__main__":
    unittest.main()
