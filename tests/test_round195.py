"""0.7.2: save the visible log to a timestamped file from the Logs page.

The console holds the engine's own words for the current session. These
tests hold the one-click save:

* `LifecycleMixin.save_log` writes the panel text to `console-<stamp>.txt`
  in the logs folder, trims only the trailing newline and reports the file
  name; an empty console writes nothing; a write error is reported;
* the Logs header carries the `save log` button wired to `save_log`;
* the save exists in all three languages.
"""
import io
import os
import tempfile
import unittest
from unittest import mock

from vanta.ui.i18n import LANGUAGES, tr
from vanta.ui.ui_app_lifecycle import LifecycleMixin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with io.open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class _Text:
    def __init__(self, value):
        self.value = value

    def get(self, _start, _end):
        return self.value


class _FakeApp:
    def __init__(self, text=""):
        self.pages = {"logs": type("P", (), {"text": _Text(text)})()}
        self.logged = []

    def _log(self, key, level="txt", **fmt):
        self.logged.append((key, level, fmt))


class SaveLogTests(unittest.TestCase):
    def test_save_log_writes_the_console_to_a_timestamped_file(self):
        app = _FakeApp("10:00:01  session started\n10:00:05  match won\n")
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch("vanta.ui.ui_app_lifecycle.logs_dir", return_value=folder):
                LifecycleMixin.save_log(app)
            files = os.listdir(folder)
            self.assertEqual(len(files), 1)
            self.assertRegex(files[0], r"^console-\d{8}-\d{6}\.txt$")
            with io.open(os.path.join(folder, files[0]), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "10:00:01  session started\n10:00:05  match won\n")
        self.assertEqual(app.logged, [("log.saved", "ok", {"name": files[0]})])

    def test_an_empty_console_saves_nothing(self):
        app = _FakeApp("  \n\n")
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch("vanta.ui.ui_app_lifecycle.logs_dir", return_value=folder):
                LifecycleMixin.save_log(app)
            self.assertEqual(os.listdir(folder), [])
        self.assertEqual(app.logged, [("log.save_empty", "dim", {})])

    def test_a_write_error_is_reported(self):
        app = _FakeApp("10:00:01  session started\n")
        with mock.patch("vanta.ui.ui_app_lifecycle.logs_dir", side_effect=OSError("no disk")):
            LifecycleMixin.save_log(app)
        self.assertEqual(app.logged, [("log.save_failed", "err", {})])

    def test_logs_header_has_the_save_button_and_method(self):
        source = read("vanta", "ui", "pages", "logs.py")
        self.assertIn('app.t("logs.save"), app.save_log', source)
        self.assertIn('icon_name="disk"', source)
        self.assertIn("def save_log(self):", read("vanta", "ui", "ui_app_lifecycle.py"))

    def test_the_save_exists_in_every_language(self):
        self.assertEqual(tr("en", "logs.save"), "save log")
        self.assertIn("console-1.txt", tr("en", "log.saved", name="console-1.txt"))
        for code in LANGUAGES:
            for key in ("logs.save", "log.saved", "log.save_empty", "log.save_failed"):
                text = tr(code, key)
                self.assertTrue(text and text != key, (code, key))
            line = tr(code, "log.saved", name="console-1.txt")
            self.assertIn("console-1.txt", line)
            self.assertNotIn("{", line)


if __name__ == "__main__":
    unittest.main()
