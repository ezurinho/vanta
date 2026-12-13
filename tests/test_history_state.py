"""The History page tells a failed scan apart from an empty folder."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

MODULE = (Path(__file__).resolve().parent.parent
          / "vanta" / "ui" / "pages" / "history_state.py")


def load():
    spec = importlib.util.spec_from_file_location("history_state", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class HistoryPlaceholderTest(unittest.TestCase):
    def test_an_empty_folder_offers_the_empty_page(self):
        self.assertEqual(load().history_placeholder(False, False), "empty")

    def test_a_failed_scan_offers_the_error_block_not_the_start_button(self):
        self.assertEqual(load().history_placeholder(True, False), "error")

    def test_rows_that_are_already_painted_stay_on_screen(self):
        self.assertIsNone(load().history_placeholder(True, True))


if __name__ == "__main__":
    unittest.main()
