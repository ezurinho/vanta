"""Simple and advanced workspace: the header toggle and the saved choice.

The window is built hidden (`hidden=True`), so nothing is shown on screen.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui import app as ui


class UiModeTest(unittest.TestCase):
    def _app(self, tmp):
        return ui.App(None, persist=True, hidden=True, language="en")

    def test_simple_is_the_default_and_hides_the_advanced_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    self.assertEqual(app.ui_mode, "simple")
                    self.assertEqual(app.mode_pill.text, "simple")
                    for key in ("home", "dashboard", "queue", "settings", "updates"):
                        self.assertTrue(app.nav[key].winfo_manager(), key)
                    for key in ("brawlers", "playstyles", "history", "profile",
                                "logs", "debug"):
                        self.assertFalse(app.nav[key].winfo_manager(), key)
                finally:
                    app.destroy()

    def test_the_toggle_opens_every_page_and_is_remembered(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    app.toggle_ui_mode()
                    self.assertEqual(app.ui_mode, "advanced")
                    self.assertEqual(app.mode_pill.text, "advanced")
                    for key in app.nav:
                        self.assertTrue(app.nav[key].winfo_manager(), key)
                finally:
                    app.destroy()
                again = self._app(tmp)
                try:
                    self.assertEqual(again.ui_mode, "advanced")
                    self.assertEqual(again.mode_pill.text, "advanced")
                    self.assertTrue(again.nav["brawlers"].winfo_manager())
                    again.toggle_ui_mode()
                    self.assertEqual(again.ui_mode, "simple")
                    self.assertFalse(again.nav["brawlers"].winfo_manager())
                finally:
                    again.destroy()

    def test_switching_to_simple_leaves_an_advanced_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    app.toggle_ui_mode()
                    app.show_page("brawlers")
                    self.assertEqual(app.current_page, "brawlers")
                    app.toggle_ui_mode()
                    self.assertEqual(app.ui_mode, "simple")
                    self.assertEqual(app.current_page, "home")
                finally:
                    app.destroy()
