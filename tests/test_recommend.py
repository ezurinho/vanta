import os
import shutil
import tempfile
import unittest
from unittest import mock

from vanta.core import recommend, resources
from vanta.core.recommend import DEFAULT_PLAYSTYLE, playstyle_name, playstyle_path_for


class RecommendationTests(unittest.TestCase):
    def test_each_special_mode_names_a_real_bundled_file(self):
        for mode_id, name in recommend.PLAYSTYLE_BY_MODE.items():
            path = recommend.playstyle_path_for(mode_id)
            self.assertTrue(os.path.isfile(path), "%s: %s" % (mode_id, path))
            self.assertEqual(os.path.basename(path), name)

    def test_solo_showdown_and_unknown_modes_fall_back_to_universal(self):
        for mode_id in ("showdown_solo", "gem_grab", "not-a-mode"):
            path = recommend.playstyle_path_for(mode_id)
            self.assertEqual(os.path.basename(path), "universal.pyla")

    def test_the_name_is_known_before_the_file_is(self):
        self.assertEqual(recommend.playstyle_name("showdown_trio"),
                         "universal.pyla")
        self.assertEqual(recommend.playstyle_name("bounty"), "universal.pyla")

    def test_an_old_saved_name_resolves_to_the_renamed_file(self):
        old = "trio_wraith_v4.pyla"
        new = "trio_showdown_v4.pyla"
        self.assertEqual(resources.PLAYSTYLE_ALIASES.get(old), new)
        self.assertEqual(os.path.basename(resources.resolve_playstyle(old)), new)
        absolute = os.path.join(os.path.dirname(os.path.abspath(__file__)), old)
        self.assertEqual(os.path.basename(resources.resolve_playstyle(absolute)), new)


class PlaystyleNameTest(unittest.TestCase):
    def test_every_mode_asks_for_universal(self):
        self.assertEqual(playstyle_name("brawl_ball"), "universal.pyla")
        self.assertEqual(playstyle_name("showdown_trio"), "universal.pyla")

    def test_every_other_mode_runs_the_universal_file(self):
        self.assertEqual(playstyle_name("gem_grab"), DEFAULT_PLAYSTYLE)
        self.assertEqual(playstyle_name(""), DEFAULT_PLAYSTYLE)


class PlaystylePathTest(unittest.TestCase):
    def folders(self, *names):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        for name in names:
            open(os.path.join(folder, name), "w").close()
        patcher = mock.patch("vanta.core.recommend.playstyles_dirs",
                             return_value=[folder])
        patcher.start()
        self.addCleanup(patcher.stop)
        return folder

    def test_the_universal_file_wins_even_when_a_mode_file_is_there(self):
        folder = self.folders("ball_hawk.pyla", DEFAULT_PLAYSTYLE)
        self.assertEqual(playstyle_path_for("brawl_ball"),
                         os.path.join(folder, DEFAULT_PLAYSTYLE))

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


if __name__ == "__main__":
    unittest.main()
