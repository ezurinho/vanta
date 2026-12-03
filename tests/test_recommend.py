"""The playstyle each mode asks for, and what happens when it is missing.

The auto choice picks the file before a match starts: a mode that silently
falls back, or a missing file that stops the start, is a match not played.
"""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from vanta.recommend import DEFAULT_PLAYSTYLE, playstyle_name, playstyle_path_for


class PlaystyleNameTest(unittest.TestCase):
    def test_the_mode_asks_for_its_own_file(self):
        self.assertEqual(playstyle_name("brawl_ball"), "ball_hawk.pyla")
        self.assertEqual(playstyle_name("showdown_trio"), "trio_wraith_v4.pyla")

    def test_every_other_mode_runs_the_universal_file(self):
        self.assertEqual(playstyle_name("gem_grab"), DEFAULT_PLAYSTYLE)
        self.assertEqual(playstyle_name(""), DEFAULT_PLAYSTYLE)


class PlaystylePathTest(unittest.TestCase):
    def folders(self, *names):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        for name in names:
            open(os.path.join(folder, name), "w").close()
        patcher = mock.patch("vanta.recommend.playstyles_dirs",
                             return_value=[folder])
        patcher.start()
        self.addCleanup(patcher.stop)
        return folder

    def test_the_modes_file_wins_when_it_is_there(self):
        folder = self.folders("ball_hawk.pyla", DEFAULT_PLAYSTYLE)
        self.assertEqual(playstyle_path_for("brawl_ball"),
                         os.path.join(folder, "ball_hawk.pyla"))

    def test_the_universal_file_plays_when_the_modes_file_is_missing(self):
        folder = self.folders(DEFAULT_PLAYSTYLE, "other.pyla")
        self.assertEqual(playstyle_path_for("brawl_ball"),
                         os.path.join(folder, DEFAULT_PLAYSTYLE))

    def test_any_file_plays_before_the_app_gives_up(self):
        folder = self.folders("only.pyla")
        self.assertEqual(playstyle_path_for("showdown_trio"),
                         os.path.join(folder, "only.pyla"))

    def test_no_file_at_all_is_empty_not_a_crash(self):
        self.folders()
        self.assertEqual(playstyle_path_for("brawl_ball"), "")
