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
            self.assertGreaterEqual(pick.match, 1)
            self.assertLessEqual(pick.match, 100)
            self.assertEqual(pick.match, self.picker.best(mode_id)[0])
            self.assertEqual(len(pick.reasons), 2)
            self.assertFalse(pick.pinned or pick.manual)

    def test_the_need_table_covers_every_mode(self):
        self.assertEqual(set(brawlers.MODE_NEEDS), set(modes.MODES))

    def test_a_mode_missing_from_the_table_falls_back_to_its_objective(self):
        saved = brawlers.MODE_NEEDS.pop("bounty")
        try:
            self.assertEqual(brawlers.needs_for("bounty"),
                             brawlers.OBJECTIVE_NEEDS["stars"])
        finally:
            brawlers.MODE_NEEDS["bounty"] = saved

    def test_the_role_follows_the_win_condition(self):
        self.assertEqual(self.picker.choose("bounty").brawler.role, "sniper")
        self.assertEqual(self.picker.choose("knockout").brawler.role, "sniper")
        self.assertEqual(self.picker.choose("hot_zone").brawler.role, "tank")
        self.assertEqual(self.picker.choose("brawl_ball").brawler.role, "tank")
        self.assertIn(self.picker.choose("gem_grab").brawler.role,
                      {"damage", "thrower", "support"})

    def test_the_grid_is_sorted_and_absolute(self):
        rows = self.picker.ranked("bounty")
        self.assertEqual(len(rows), len(brawlers.ROSTER))
        matches = [row[0] for row in rows]
        self.assertLess(matches[0], 100)          # a match, not a rank
        self.assertGreaterEqual(matches[0], 1)
        self.assertEqual(matches, sorted(matches, reverse=True))
        self.assertEqual(matches[0], self.picker.choose("bounty").match)
        self.assertTrue(all(0 <= match <= 100 for match in matches))
        self.assertEqual([row[2].id for row in rows],
                         [row[2].id for row in Picker().ranked("bounty")])

    def test_a_pin_wins_and_an_unknown_pin_is_ignored(self):
        pinned = self.picker.choose("bounty", pinned="bull")
        self.assertTrue(pinned.pinned)
        self.assertEqual(pinned.id, "bull")
        self.assertLess(pinned.match, 100)
        best = self.picker.best("bounty")[2]
        self.assertEqual(self.picker.choose("bounty").id, best.id)
        self.assertEqual(self.picker.choose("bounty", pinned="not-real").id, best.id)

    def test_auto_off_beats_a_pin_and_means_bull(self):
        pick = self.picker.choose("bounty", pinned="piper", auto=False)
        self.assertTrue(pick.manual)
        self.assertFalse(pick.pinned)
        self.assertEqual(pick.id, "bull")
        self.assertEqual(pick.reasons, ("manual pick",))

    def test_a_low_cover_mode_is_not_stretched_to_one_hundred(self):
        matches = {mode: self.picker.best(mode)[0] for mode in modes.MODES}
        self.assertLess(min(matches.values()), 50)
        low = min(matches, key=matches.get)
        self.assertFalse(self.picker.choose(low).confident)
        self.assertTrue(self.picker.choose("brawl_ball").confident)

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
