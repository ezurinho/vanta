"""The panel keeps its shape after the UI split.

The check reads the page registry everywhere. When a display exists it also
builds the hidden window: the page order, the cards and the current page must
match the panel people used before the split.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

try:
    import tkinter as tk
except ImportError as exc:  # headless text-only Python
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui import app as ui
from vanta.ui.pages import PAGE_CLASSES

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    "home",
    "dashboard",
    "queue",
    "brawlers",
    "playstyles",
    "history",
    "profile",
    "logs",
    "settings",
    "debug",
    "updates",
)


class PanelContractTest(unittest.TestCase):
    def test_the_page_order_does_not_change(self):
        self.assertEqual(tuple(key for key, _page in PAGE_CLASSES), PAGES)

    def test_app_keeps_its_public_controls(self):
        for name in (
            "App", "SessionCard", "SituationCard", "LiveCard", "QueueCard",
            "BrawlerCard", "HistoryRow", "SettingRow", "Pitch",
        ):
            with self.subTest(name=name):
                self.assertTrue(hasattr(ui, name), name)

    def test_the_big_ui_files_stay_split(self):
        limits = {
            "app.py": 500,
            "ui_widgets.py": 500,
            "theme.py": 1000,
            "ui_controls.py": 1200,
        }
        for name, limit in limits.items():
            with self.subTest(module=name):
                lines = (ROOT / "vanta" / "ui" / name).read_text(
                    encoding="utf-8").splitlines()
                self.assertLessEqual(len(lines), limit)

    def test_a_hidden_window_builds_the_same_panel(self):
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("no display")
        try:
            app = ui.App(hidden=True, persist=False, auto_update=False,
                         language="en")
        except tk.TclError as exc:
            self.skipTest("Tk cannot open a display: %s" % exc)
        try:
            app.update_idletasks()
            self.assertEqual(tuple(app.pages), PAGES)
            self.assertEqual(app.current_page, "home")
            self.assertEqual(len(app.nav), 11)
            self.assertTrue(hasattr(app, "session_card"))
            self.assertTrue(hasattr(app, "live_card"))
            self.assertTrue(hasattr(app, "queue_card"))
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
