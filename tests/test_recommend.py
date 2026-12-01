import os
import unittest

from vanta import recommend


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
                         "trio_wraith_v4.pyla")
        self.assertEqual(recommend.playstyle_name("bounty"), "universal.pyla")


if __name__ == "__main__":
    unittest.main()
