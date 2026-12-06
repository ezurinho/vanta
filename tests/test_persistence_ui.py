"""Failures the user can see, and the place the window remembers.

The Settings page names a failed save, and a mapped window keeps its place
across a close and a reopen.
"""
import os
import tempfile
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core import resources
from vanta.ui import app as ui


class PersistenceNoticeTest(unittest.TestCase):
    def test_the_settings_page_names_a_failed_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = ui.App(persist=False, hidden=True, language="en")
                try:
                    resources.LAST_SAVE_ERROR = "settings: disk full"
                    app._note_save_errors()
                    text = app.pages["settings"].persistence.cget("text")
                    self.assertIn("disk full", text)
                    log = app.pages["logs"].text.get("1.0", "end")
                    self.assertIn("settings: disk full", log)
                finally:
                    app.destroy()
                    resources.LAST_SAVE_ERROR = None

    def test_a_learning_failure_reaches_the_log_and_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                app = ui.App(persist=False, hidden=True, language="en")
                try:
                    app.learning.last_save_error = "learning: disk full"
                    app._note_save_errors()
                    text = app.pages["settings"].persistence.cget("text")
                    self.assertIn("learning: disk full", text)
                    log = app.pages["logs"].text.get("1.0", "end")
                    self.assertIn("learning: disk full", log)
                finally:
                    app.destroy()
                    app.learning.last_save_error = None
                    resources.LAST_SAVE_ERROR = None


class RememberedPlaceTest(unittest.TestCase):
    """The window place survives a mapped close and a hidden reopen.

    `test_persistence` pins the save/restore with a fake window and no Tk
    root; this walks the same path in a real, mapped window.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        # Collect the destroyed Tk roots in the thread that built them.
        import gc
        gc.collect()

    @staticmethod
    def _mapped(app):
        """Map the window at zero alpha: a real place, never on screen.

        The trick from `scripts/screenshots.py`: Tk lays out and maps a
        real window, so `winfo_*` reports the place, and zero alpha keeps
        it off the monitor.
        """
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.deiconify()
        app.update()

    def test_the_place_survives_a_mapped_close_and_a_hidden_reopen(self):
        app = ui.App(None, persist=True, hidden=True, language="en")
        try:
            self._mapped(app)
            self.assertEqual(app.winfo_ismapped(), 1)
            self.assertEqual(float(app.attributes("-alpha")), 0.0)
            # A place that differs from the default size and fits this
            # desktop: closing it has to remember both halves, not only the
            # position the default size would open at anyway.
            width = max(app.minsize()[0], app.winfo_width() - 80)
            height = max(app.minsize()[1], app.winfo_height() - 80)
            x = min(120, max(0, app.winfo_screenwidth() - width))
            y = min(80, max(0, app.winfo_screenheight() - height))
            place = "%dx%d+%d+%d" % (width, height, x, y)
            app.geometry(place)
            app.update()
            self.assertEqual(app.winfo_geometry(), place)
            app._close()          # what the title bar's close button runs
            self.assertEqual(resources.load_settings()["window"], place)
        finally:
            try:
                app.destroy()
            except tk.TclError:
                pass              # `_close` already destroyed it
        reopened = ui.App(None, persist=True, hidden=True, language="en")
        try:
            self._mapped(reopened)
            self.assertEqual(reopened.winfo_ismapped(), 1)
            self.assertEqual(float(reopened.attributes("-alpha")), 0.0)
            self.assertEqual(reopened.winfo_geometry(), place)
        finally:
            reopened.destroy()
