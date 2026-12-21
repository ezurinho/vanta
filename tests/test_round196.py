"""0.7.3: start VANTA with Windows from the Settings page.

The toggle writes one HKCU Run value and reads it back; these tests hold the
contract without touching the real registry:

* the command quotes the exe and passes `--background`;
* enabling writes the command and reads back as enabled; disabling removes it
  and reads back as disabled;
* a refused read or write reports False instead of claiming success;
* a missing registry (no winreg) is reported as not enabled and not written;
* `start_with_windows` defaults to off and survives a settings round trip;
* the Settings page has the row and the handler; the copy exists in all
  three languages.
"""
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import autostart, resources
from vanta.ui.i18n import LANGUAGES, tr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with io.open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class _FakeBackend:
    def __init__(self, value=None):
        self.value = value

    def read(self):
        return self.value

    def write(self, value):
        self.value = value

    def delete(self):
        self.value = None


class _BrokenBackend:
    def __init__(self):
        self.writes = 0

    def read(self):
        raise OSError("denied")

    def write(self, _value):
        self.writes += 1
        raise OSError("denied")

    def delete(self):
        raise OSError("denied")


class AutostartTests(unittest.TestCase):
    def test_the_command_quotes_the_exe_and_starts_in_the_background(self):
        self.assertEqual(
            autostart.launch_command(r"C:\Apps\VANTA\VANTA.exe"),
            '"C:\\Apps\\VANTA\\VANTA.exe" --background',
        )
        self.assertEqual(
            autostart.launch_command('"C:\\My Apps\\VANTA.exe"'),
            '"C:\\My Apps\\VANTA.exe" --background',
        )

    def test_enable_writes_the_command_and_disable_removes_it(self):
        backend = _FakeBackend()
        self.assertFalse(autostart.is_enabled(backend))
        self.assertTrue(autostart.set_enabled(True, backend, exe=r"C:\A\VANTA.exe"))
        self.assertEqual(backend.value, '"C:\\A\\VANTA.exe" --background')
        self.assertTrue(autostart.is_enabled(backend))
        self.assertTrue(autostart.set_enabled(False, backend))
        self.assertIsNone(backend.value)
        self.assertFalse(autostart.is_enabled(backend))
        # Removing what is not there is still the requested state.
        self.assertTrue(autostart.set_enabled(False, backend))

    def test_a_refused_registry_reports_false(self):
        backend = _BrokenBackend()
        self.assertFalse(autostart.is_enabled(backend))
        self.assertFalse(autostart.set_enabled(True, backend, exe=r"C:\A\VANTA.exe"))
        self.assertFalse(autostart.set_enabled(False, backend))
        self.assertEqual(backend.writes, 1)

    def test_no_registry_means_not_enabled_and_no_write(self):
        self.assertFalse(autostart.is_enabled(backend=False))
        self.assertFalse(autostart.set_enabled(True, backend=False))

    def test_start_with_windows_defaults_off_and_round_trips(self):
        self.assertIs(resources.SETTINGS_DEFAULTS["start_with_windows"], False)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "settings.json")
            with mock.patch("vanta.core.resources.config_path", return_value=path):
                self.assertIs(resources.load_settings()["start_with_windows"], False)
                for stored, wanted in ((True, True), (False, False), ("yes", False)):
                    with io.open(path, "w", encoding="utf-8") as handle:
                        json.dump({"start_with_windows": stored}, handle)
                    self.assertIs(resources.load_settings()["start_with_windows"], wanted)

    def test_settings_page_has_the_row_and_handler(self):
        source = read("vanta", "ui", "pages", "settings.py")
        self.assertIn('app.t("settings.start_with_windows")', source)
        self.assertIn("self._set_startup", source)
        self.assertIn("self.startup_row", source)
        self.assertIn("autostart.set_enabled(wanted)", source)

    def test_the_copy_exists_in_every_language(self):
        self.assertEqual(tr("en", "settings.start_with_windows"), "start with Windows")
        self.assertEqual(tr("en", "log.startup_on"), "start with Windows on")
        for code in LANGUAGES:
            for key in ("settings.start_with_windows", "settings.start_with_windows_hint",
                        "log.startup_on", "log.startup_off", "log.startup_failed"):
                text = tr(code, key)
                self.assertTrue(text and text != key, (code, key))


if __name__ == "__main__":
    unittest.main()
