"""The two disk writes that used to fail without a trace.

Settings and the coach's learning file are written on every change; a full
disk or a locked folder must leave a message the Settings page can show, not
a silently stale file.
"""
import os
import tempfile
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core import resources
from vanta.core.learning import Learning
from vanta.ui import app as ui


class SettingsSaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(setattr, resources, "LAST_SAVE_ERROR", None)

    def test_a_failed_save_is_reported(self):
        with mock.patch("vanta.core.resources.os.replace",
                        side_effect=OSError("disk full")):
            ok = resources.save_settings(
                dict(resources.SETTINGS_DEFAULTS, mode="gem_grab"))
        self.assertFalse(ok)
        self.assertIn("disk full", resources.LAST_SAVE_ERROR or "")
        self.assertFalse(os.path.exists(resources.settings_path()))
        self.assertFalse(os.path.exists(resources.settings_path() + ".tmp"))

    def test_a_good_save_clears_the_error_and_keeps_the_window_place(self):
        resources.LAST_SAVE_ERROR = "old failure"
        self.assertTrue(resources.save_settings(
            dict(resources.SETTINGS_DEFAULTS, mode="gem_grab")))
        self.assertIsNone(resources.LAST_SAVE_ERROR)
        self.assertEqual(resources.load_settings()["mode"], "gem_grab")

        self.assertTrue(resources.save_settings(
            dict(resources.SETTINGS_DEFAULTS, window="1180x740-1000+80")))
        self.assertEqual(resources.load_settings()["window"],
                         "1180x740-1000+80")
        self.assertEqual(resources.window_geometry("1180x740-1000+80"),
                         (1180, 740, -1000, 80))
        self.assertIsNone(resources.window_geometry("not-a-geometry"))

        # No Tk root here: the save/restore methods only touch the window's
        # own geometry and the settings dict, so a headless test can walk
        # them while the user is playing.
        class Window:
            _persist = True
            placed = ""

            def __init__(self):
                self.settings = {"window": "1180x740-1000+80"}
                self.vrooty = 0
                self.vrootheight = 1080

            def state(self):
                return "normal"

            def winfo_width(self):
                return 1180

            def winfo_height(self):
                return 740

            def winfo_x(self):
                return -1000

            def winfo_y(self):
                return 80

            def winfo_vrootx(self):
                return 0

            def winfo_vrooty(self):
                return self.vrooty

            def winfo_vrootwidth(self):
                return 1920

            def winfo_vrootheight(self):
                return self.vrootheight

            def geometry(self, value):
                self.placed = value

        window = Window()
        ui.App._remember_geometry(window)
        self.assertEqual(window.settings["window"], "1180x740-1000+80")
        ui.App._restore_geometry(window)
        self.assertEqual(window.placed, "1180x740-1000+80")

        # A monitor above the primary has a negative y and a virtual root that
        # starts above zero; the restore must keep the window there.
        window.vrooty = -1080
        window.vrootheight = 2160
        window.settings["window"] = "1180x740-1000-500"
        window.placed = ""
        ui.App._restore_geometry(window)
        self.assertEqual(window.placed, "1180x740-1000-500")

        window.settings["window"] = "not-a-geometry"
        window.placed = ""
        ui.App._restore_geometry(window)
        self.assertEqual(window.placed, "")

    def test_an_old_app_folder_is_copied_and_left_in_place(self):
        old = os.path.join(self.tmp.name, resources.LEGACY_APP_DIRS[0])
        os.makedirs(os.path.join(old, "logs"))
        with open(os.path.join(old, "settings.json"), "w", encoding="utf-8") as fh:
            fh.write('{"mode": "bounty"}')
        with open(os.path.join(old, "logs", "match.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        target = resources.app_data_dir()
        self.assertEqual(target, os.path.join(self.tmp.name, "Vanta"))
        self.assertEqual(resources.load_settings()["mode"], "bounty")
        self.assertTrue(os.path.exists(os.path.join(target, "logs", "match.json")))
        self.assertTrue(os.path.exists(os.path.join(old, "settings.json")))


class LearningSaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "learning.json")

    def test_a_failed_save_is_reported(self):
        song = Learning(self.path)
        with mock.patch("vanta.core.learning.os.replace",
                        side_effect=OSError("disk full")):
            song.record("bounty", "bull", 1, 30.0, 10, 1,
                        finished=True, won=True)
        self.assertIn("disk full", song.last_save_error or "")

    def test_a_good_save_clears_the_error(self):
        song = Learning(self.path)
        song.last_save_error = "old failure"
        song.record("bounty", "bull", 1, 30.0, 10, 1,
                    finished=True, won=True)
        self.assertIsNone(song.last_save_error)
        self.assertTrue(os.path.exists(self.path))
