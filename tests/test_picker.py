"""The auto pick must always resolve, explain itself and reach the bot."""
from __future__ import annotations

import unittest

from brawl_wraith import brawlers, modes, resources, session
from brawl_wraith.picker import Picker


class PickerTest(unittest.TestCase):
    def setUp(self):
        self.picker = Picker()

    def test_every_mode_resolves_to_a_real_brawler(self):
        for mode_id in modes.MODES:
            pick = self.picker.choose(mode_id)
            self.assertIn(pick.id, brawlers.BY_ID)
            self.assertEqual(pick.fit, 100)
            self.assertEqual(len(pick.reasons), 2)
            self.assertFalse(pick.pinned or pick.manual)

    def test_the_role_follows_the_win_condition(self):
        self.assertEqual(self.picker.choose("bounty").brawler.role, "sniper")
        self.assertEqual(self.picker.choose("knockout").brawler.role, "sniper")
        self.assertEqual(self.picker.choose("hot_zone").brawler.role, "tank")
        self.assertEqual(self.picker.choose("brawl_ball").brawler.role, "tank")
        self.assertIn(self.picker.choose("gem_grab").brawler.role,
                      {"damage", "thrower", "support"})

    def test_the_grid_is_sorted_and_relative(self):
        rows = self.picker.ranked("bounty")
        self.assertEqual(len(rows), len(brawlers.ROSTER))
        fits = [row[0] for row in rows]
        self.assertEqual(fits[0], 100)
        self.assertEqual(fits, sorted(fits, reverse=True))
        self.assertEqual([row[2].id for row in rows],
                         [row[2].id for row in Picker().ranked("bounty")])

    def test_a_pin_wins_and_an_unknown_pin_is_ignored(self):
        pinned = self.picker.choose("bounty", pinned="bull")
        self.assertTrue(pinned.pinned)
        self.assertEqual(pinned.id, "bull")
        self.assertLess(pinned.fit, 100)
        best = self.picker.best("bounty")[2]
        self.assertEqual(self.picker.choose("bounty").id, best.id)
        self.assertEqual(self.picker.choose("bounty", pinned="not-real").id, best.id)

    def test_manual_uses_bull_and_never_none(self):
        pick = self.picker.choose("bounty", auto=False)
        self.assertTrue(pick.manual)
        self.assertEqual(pick.id, "bull")
        self.assertEqual(pick.reasons, ("manual pick",))

    def test_reasons_come_from_the_mode_weights(self):
        pick = self.picker.choose("bounty")
        self.assertIn("range", pick.reasons)
        self.assertIn(pick.brawler, brawlers.ROSTER)


class BuildBrawlerTest(unittest.TestCase):
    def test_the_pick_reaches_the_bot_and_its_kit(self):
        path = resources.playstyle_path("universal.pyla")
        _song, _detector, bot = session.build("bounty", path, brawler="piper")
        self.assertEqual(bot.actions["brawler"], "piper")
        self.assertEqual(bot.info["piper"]["attack_range"],
                         brawlers.kit_for("piper")["attack_range"])
        self.assertEqual(brawlers.kit_for("piper"), dict(brawlers.KITS["long"]))
        self.assertEqual(brawlers.kit_for("bull"), dict(brawlers.KITS["short"]))
        self.assertGreater(brawlers.kit_for("piper")["attack_range"],
                           brawlers.kit_for("bull")["attack_range"])


if __name__ == "__main__":
    unittest.main()
