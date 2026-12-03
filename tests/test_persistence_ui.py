"""The Settings page is where a failed save has to become visible."""
import os
import tempfile
import unittest
from unittest import mock

from vanta import resources, ui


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
