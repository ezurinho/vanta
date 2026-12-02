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
                    app.pages["settings"].refresh_persistence()
                    text = app.pages["settings"].persistence.cget("text")
                    self.assertIn("disk full", text)
                finally:
                    app.destroy()
                    resources.LAST_SAVE_ERROR = None
