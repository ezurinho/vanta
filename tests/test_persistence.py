"""The two disk writes that used to fail without a trace.

Settings and the coach's learning file are written on every change; a full
disk or a locked folder must leave a message the Settings page can show, not
a silently stale file.
"""
import os
import tempfile
import unittest
from unittest import mock

from vanta import resources
from vanta.learning import Learning


class SettingsSaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(setattr, resources, "LAST_SAVE_ERROR", None)

    def test_a_failed_save_is_reported(self):
        with mock.patch("vanta.resources.os.replace",
                        side_effect=OSError("disk full")):
            ok = resources.save_settings(
                dict(resources.SETTINGS_DEFAULTS, mode="gem_grab"))
        self.assertFalse(ok)
        self.assertIn("disk full", resources.LAST_SAVE_ERROR or "")
        self.assertFalse(os.path.exists(resources.settings_path()))
        self.assertFalse(os.path.exists(resources.settings_path() + ".tmp"))

    def test_a_good_save_clears_the_error(self):
        resources.LAST_SAVE_ERROR = "old failure"
        self.assertTrue(resources.save_settings(
            dict(resources.SETTINGS_DEFAULTS, mode="gem_grab")))
        self.assertIsNone(resources.LAST_SAVE_ERROR)
        self.assertEqual(resources.load_settings()["mode"], "gem_grab")


class LearningSaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "learning.json")

    def test_a_failed_save_is_reported(self):
        song = Learning(self.path)
        with mock.patch("vanta.learning.os.replace",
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
