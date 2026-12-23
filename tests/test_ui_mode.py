"""Simple and advanced workspace: the header switch, the saved choice and
the rows each mode shows.

The window is built hidden (`hidden=True`), so nothing is shown on screen.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace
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
                    self.assertEqual(app.mode_switch.value, "simple")
                    for key in ("home", "dashboard", "queue", "settings", "updates"):
                        self.assertTrue(app.nav[key].winfo_manager(), key)
                    for key in ("brawlers", "playstyles", "history", "profile",
                                "logs", "debug"):
                        self.assertFalse(app.nav[key].winfo_manager(), key)
                    settings = app.pages["settings"]
                    self.assertFalse(settings.record.winfo_manager())
                    self.assertFalse(settings.tilt_row.winfo_manager())
                    self.assertFalse(settings.engine.panel.winfo_manager())
                    self.assertFalse(settings.data_panel.winfo_manager())
                    self.assertTrue(settings.simple_panel.winfo_manager())
                    self.assertIn("advanced",
                                  settings.simple_note.cget("text"))
                    self.assertFalse(
                        app.pages["updates"].doctor_button.winfo_manager())
                finally:
                    app.destroy()

    def test_the_toggle_opens_every_page_and_is_remembered(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    app.set_ui_mode("advanced")
                    self.assertEqual(app.ui_mode, "advanced")
                    self.assertEqual(app.mode_switch.value, "advanced")
                    for key in app.nav:
                        self.assertTrue(app.nav[key].winfo_manager(), key)
                    settings = app.pages["settings"]
                    # The row set is the mode's, whatever the screen folds:
                    # a small runner window may show only the first rows.
                    self.assertEqual(settings._rows, settings._all_rows)
                    self.assertIn(settings.record, settings._rows)
                    self.assertIn(settings.tilt_row, settings._rows)
                    self.assertTrue(settings.engine.panel.winfo_manager())
                    self.assertTrue(settings.data_panel.winfo_manager())
                    self.assertFalse(settings.simple_panel.winfo_manager())
                    self.assertTrue(
                        app.pages["updates"].doctor_button.winfo_manager())
                finally:
                    app.destroy()
                again = self._app(tmp)
                try:
                    self.assertEqual(again.ui_mode, "advanced")
                    self.assertEqual(again.mode_switch.value, "advanced")
                    self.assertTrue(again.nav["brawlers"].winfo_manager())
                    again.toggle_ui_mode()
                    self.assertEqual(again.ui_mode, "simple")
                    self.assertEqual(again.mode_switch.value, "simple")
                    self.assertFalse(again.nav["brawlers"].winfo_manager())
                    simple = again.pages["settings"]
                    self.assertEqual(simple._rows, simple._simple_rows)
                    self.assertNotIn(simple.record, simple._rows)
                    self.assertNotIn(simple.tilt_row, simple._rows)
                    self.assertFalse(simple.record.winfo_manager())
                finally:
                    again.destroy()

    def test_switching_to_simple_leaves_an_advanced_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    app.set_ui_mode("advanced")
                    app.show_page("brawlers")
                    self.assertEqual(app.current_page, "brawlers")
                    app.set_ui_mode("simple")
                    self.assertEqual(app.ui_mode, "simple")
                    self.assertEqual(app.current_page, "home")
                finally:
                    app.destroy()

    def test_clicking_the_switch_selects_that_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    switch = app.mode_switch
                    advanced = next(box for box in switch._boxes
                                    if box[0] == "advanced")
                    switch._click(SimpleNamespace(
                        x=(advanced[1] + advanced[2]) / 2))
                    self.assertEqual(app.ui_mode, "advanced")
                    self.assertEqual(switch.value, "advanced")
                    simple = next(box for box in switch._boxes
                                  if box[0] == "simple")
                    switch._click(SimpleNamespace(
                        x=(simple[1] + simple[2]) / 2))
                    self.assertEqual(app.ui_mode, "simple")
                    self.assertEqual(switch.value, "simple")
                finally:
                    app.destroy()

    def test_the_switch_keys_move_the_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    switch = app.mode_switch
                    switch._step(1)
                    self.assertEqual(app.ui_mode, "advanced")
                    switch._step(-1)
                    self.assertEqual(app.ui_mode, "simple")
                finally:
                    app.destroy()

    def test_the_simple_card_switches_to_advanced(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = self._app(tmp)
                try:
                    page = app.pages["settings"]
                    page.simple_open.invoke()
                    self.assertEqual(app.ui_mode, "advanced")
                    self.assertEqual(app.mode_switch.value, "advanced")
                    self.assertTrue(page.engine.panel.winfo_manager())
                    self.assertFalse(page.simple_panel.winfo_manager())
                finally:
                    app.destroy()


class SettingsModeLayoutTest(unittest.TestCase):
    def _window(self, ui_mode):
        app = ui.App(None, persist=False, hidden=True, language="en")
        app.minsize(1, 1)
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("1120x700+-16000+-16000")
        app.deiconify()
        app.update()
        if ui_mode != "simple":
            app.set_ui_mode(ui_mode)
        app.show_page("settings")
        app.update()
        app.update()
        return app

    def test_the_settings_page_fits_in_both_modes_at_the_minimum(self):
        for mode in ("simple", "advanced"):
            with self.subTest(mode=mode):
                app = self._window(mode)
                try:
                    page = app.pages["settings"]
                    self.assertGreaterEqual(page.left.winfo_height(),
                                            page.left.winfo_reqheight(), mode)
                    self.assertGreaterEqual(page.right.winfo_height(),
                                            page.right.winfo_reqheight(), mode)
                    if mode == "simple":
                        self.assertTrue(page.simple_panel.winfo_ismapped())
                        self.assertFalse(page.engine.panel.winfo_ismapped())
                        self.assertFalse(page.data_panel.winfo_ismapped())
                    else:
                        self.assertTrue(page.engine.panel.winfo_ismapped())
                        self.assertTrue(page.data_panel.winfo_ismapped())
                        self.assertFalse(page.simple_panel.winfo_ismapped())
                finally:
                    app.destroy()


if __name__ == "__main__":
    unittest.main()
