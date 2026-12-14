"""The history header names the sessions whose fields could not be read."""

from __future__ import annotations

import os
import unittest
from unittest import mock

if os.name != "nt" and not os.environ.get("DISPLAY"):
    raise unittest.SkipTest("Tk needs a display")

from vanta.ui import app as ui
from vanta.ui.pages import history as history_page


class HistoryDamagedTest(unittest.TestCase):
    def test_the_header_counts_damaged_sessions(self) -> None:
        totals = {"sessions": 3, "seconds": 10.0, "frames": 5, "size": 100,
                  "damaged": 2}
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            with mock.patch.object(history_page, "scan_history",
                                   return_value=([], totals)):
                page = app.pages["history"]
                page.reload()
                self.assertEqual(page.damaged.cget("text"),
                                 "sessions with unreadable fields: 2")
                self.assertEqual(page.damaged.winfo_manager(), "grid")
        finally:
            app.destroy()

    def test_a_clean_scan_hides_the_damaged_line(self) -> None:
        totals = {"sessions": 1, "seconds": 5.0, "frames": 2, "size": 10,
                  "damaged": 0}
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            with mock.patch.object(history_page, "scan_history",
                                   return_value=([], totals)):
                page = app.pages["history"]
                page.reload()
                self.assertEqual(page.damaged.winfo_manager(), "")
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
