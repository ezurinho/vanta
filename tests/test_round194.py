"""0.7.1: copy the visible log to the clipboard from the Logs page.

The console holds the engine's own words for the current session. These
tests hold the one-click copy:

* `LifecycleMixin.copy_log` copies the panel text as it stands, counts the
  lines it copied and says so; an empty console copies nothing;
* the Logs header carries the `copy` button wired to `copy_log`;
* the copy exists in all three languages.
"""
import io
import os
import unittest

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
        self.clipboard = None
        self.cleared = False
        self.logged = []

    def clipboard_clear(self):
        self.cleared = True

    def clipboard_append(self, value):
        self.clipboard = value

    def _log(self, key, level="txt", **fmt):
        self.logged.append((key, level, fmt))


class CopyLogTests(unittest.TestCase):
    def test_copy_log_puts_the_console_on_the_clipboard_and_counts_lines(self):
        app = _FakeApp("10:00:01  session started\n10:00:05  match won\n")
        LifecycleMixin.copy_log(app)
        self.assertTrue(app.cleared)
        self.assertEqual(app.clipboard, "10:00:01  session started\n10:00:05  match won")
        self.assertEqual(app.logged, [("log.copied", "ok", {"lines": 2})])

    def test_an_empty_console_copies_nothing(self):
        app = _FakeApp("  \n\n")
        LifecycleMixin.copy_log(app)
        self.assertIsNone(app.clipboard)
        self.assertFalse(app.cleared)
        self.assertEqual(app.logged, [("log.copy_empty", "dim", {})])

    def test_logs_header_has_the_copy_button_and_method(self):
        source = read("vanta", "ui", "pages", "logs.py")
        self.assertIn('app.t("logs.copy"), app.copy_log', source)
        self.assertIn('icon_name="copy"', source)
        self.assertIn("def copy_log(self):", read("vanta", "ui", "ui_app_lifecycle.py"))

    def test_the_copy_exists_in_every_language(self):
        self.assertEqual(tr("en", "logs.copy"), "copy")
        self.assertIn("3 lines", tr("en", "log.copied", lines=3))
        for code in LANGUAGES:
            for key in ("logs.copy", "log.copied", "log.copy_empty"):
                text = tr(code, key)
                self.assertTrue(text and text != key, (code, key))
            line = tr(code, "log.copied", lines=3)
            self.assertIn("3", line)
            self.assertNotIn("{", line)


if __name__ == "__main__":
    unittest.main()
