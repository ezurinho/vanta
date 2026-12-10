"""The lobby mode guard and the short pick budget."""
import unittest

from vanta.core.farm import FarmPolicy
from vanta.core.menuflow import RANKED_REQUIRED_LEVEL, mode_guard


class ModeGuardTest(unittest.TestCase):
    def test_a_normal_lobby_plays(self):
        self.assertEqual(mode_guard("BRAWL BALL\nFront Tackle\nPLAY"), "play")
        self.assertEqual(mode_guard("HOT ZONE\nOpen Business"), "play")
        self.assertEqual(mode_guard("GEM GRAB"), "play")

    def test_ranked_without_a_level_is_blocked(self):
        self.assertEqual(mode_guard("RANKED\nRandom Modes"), "blocked")
        self.assertEqual(mode_guard("ranked random modes"), "blocked")

    def test_ranked_with_a_level_11_brawler_plays(self):
        self.assertEqual(mode_guard("RANKED", RANKED_REQUIRED_LEVEL), "play")
        self.assertEqual(mode_guard("RANKED", 13), "play")

    def test_ranked_with_a_low_level_brawler_is_blocked(self):
        self.assertEqual(mode_guard("RANKED", 5), "blocked")
        self.assertEqual(mode_guard("RANKED", 10), "blocked")

    def test_an_empty_label_never_blocks_a_lobby(self):
        self.assertEqual(mode_guard(""), "play")
        self.assertEqual(mode_guard(None), "play")


class PickBudgetTest(unittest.TestCase):
    def test_two_restarts_is_the_default(self):
        self.assertEqual(FarmPolicy().pick_restarts_max, 2)

    def test_the_budget_is_smaller_than_the_old_four(self):
        self.assertLess(FarmPolicy().pick_restarts_max, 4)


if __name__ == "__main__":
    unittest.main()
