"""The auto pick must always resolve, explain itself and reach the bot."""
from __future__ import annotations

import unittest

from vanta.core import brawlers, modes, resources, session
from vanta.core.picker import Picker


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

    def test_no_mode_is_stretched_to_one_hundred(self):
        # With all 109 brawlers every mode is now covered by at least half the
        # roster, so the old "a mode under 50" example is gone. The invariant
        # the card still has to keep is that no mode is rounded up to a perfect
        # match (and a low-coverage mode would still print its real number).
        matches = {mode: self.picker.best(mode)[0] for mode in modes.MODES}
        self.assertLessEqual(min(matches.values()), 50)
        self.assertLess(max(matches.values()), 100)
        low = min(matches, key=matches.get)
        self.assertEqual(self.picker.choose(low).match, matches[low])
        self.assertGreaterEqual(self.picker.choose(low).match, 1)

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
        self.assertEqual(brawlers.kit_for("piper"), dict(brawlers.KITS["piper"]))
        self.assertEqual(brawlers.kit_for("bull"), dict(brawlers.KITS["bull"]))
        self.assertEqual(brawlers.kit_for("piper")["attack_range"], 640.0)
        self.assertEqual(brawlers.kit_for("bull")["attack_range"], 341.0)
        self.assertGreater(brawlers.kit_for("piper")["attack_range"],
                           brawlers.kit_for("bull")["attack_range"])

    def test_the_coach_can_tune_the_playstyle_risk(self):
        path = resources.playstyle_path("universal.pyla")
        _song, _detector, bot = session.build(
            "bounty", path, brawler="piper", options={"aggression": 1.05})
        self.assertAlmostEqual(bot.options["aggression"], 1.05)


class LearningEdgeTest(unittest.TestCase):
    class Coach:
        def __init__(self, boost):
            self.boost = boost

        def bonus(self, mode_id, brawler_id):
            return self.boost.get((mode_id, brawler_id), 0.0)

    def test_the_edge_can_break_a_close_call_without_changing_the_match(self):
        picker = Picker()
        base = picker.best("bounty")
        underdog = picker.ranked("bounty")[-1][2]
        coach = self.Coach({("bounty", underdog.id): 1.0})
        pick = picker.choose("bounty", learning=coach)
        self.assertEqual(pick.id, underdog.id)
        self.assertNotEqual(pick.id, base[2].id)
        self.assertEqual(pick.match, picker.match_for(underdog.id, "bounty"))
        self.assertEqual(pick.learned, 100)
        self.assertEqual(picker.ranked("bounty", coach)[0][2].id, underdog.id)

    def test_without_a_coach_the_order_is_unchanged(self):
        picker = Picker()
        self.assertEqual(picker.choose("bounty").id,
                         picker.best("bounty")[2].id)
        self.assertEqual(picker.ranked("bounty")[0][0],
                         picker.best("bounty")[0])

    def test_the_card_can_say_what_the_edge_knows(self):
        class Coach:
            def bonus(self, mode_id, brawler_id):
                return 0.04

            def evidence_text(self, mode_id, brawler_id):
                return "3 of 4 recent \u00b7 coach +4% on 4 finished"

        pick = Picker().choose("bounty", learning=Coach())
        self.assertEqual(pick.evidence,
                         "3 of 4 recent \u00b7 coach +4% on 4 finished")
        self.assertEqual(pick.learned, 4)
        self.assertTrue(pick.why.endswith(pick.evidence))
        self.assertTrue(pick.why.startswith(pick.reasons[0]))

    def test_without_a_coach_there_is_no_evidence_to_show(self):
        pick = Picker().choose("bounty")
        self.assertEqual(pick.evidence, "")
        self.assertEqual(pick.learned, 0)
        self.assertEqual(pick.why, "  \u00b7  ".join(pick.reasons))

    def test_a_coach_with_no_sessions_says_nothing(self):
        class Coach:
            def bonus(self, mode_id, brawler_id):
                return 0.0

            def evidence(self, mode_id, brawler_id):
                return {"basis": "none"}

            def evidence_text(self, mode_id, brawler_id):
                return "no sessions yet"

        pick = Picker().choose("bounty", learning=Coach())
        self.assertEqual(pick.evidence, "")
        self.assertEqual(pick.why, "  \u00b7  ".join(pick.reasons))

    def test_an_old_coach_without_evidence_still_picks(self):
        class Coach:
            def bonus(self, mode_id, brawler_id):
                return 0.02

        pick = Picker().choose("bounty", learning=Coach())
        self.assertEqual(pick.learned, 2)
        self.assertEqual(pick.evidence, "")

    def test_a_pin_stays_stronger_than_the_edge(self):
        picker = Picker()
        underdog = picker.ranked("bounty")[-1][2]
        coach = self.Coach({("bounty", underdog.id): 1.0})
        pick = picker.choose("bounty", pinned="bull", learning=coach)
        self.assertTrue(pick.pinned)
        self.assertEqual(pick.id, "bull")


if __name__ == "__main__":
    unittest.main()
