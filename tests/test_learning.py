"""The coach must learn from real results, not invent them."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from vanta.learning import Learning


class LearningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "learning.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_session_is_remembered_and_summarised(self):
        coach = Learning(self.path)
        self.assertTrue(coach.record("bounty", "piper", 3, 90.0, 500, 20))
        self.assertTrue(coach.record("bounty", "piper", 5, 90.0, 500, 22))
        summary = coach.summary()
        self.assertEqual(summary["sessions"], 2)
        self.assertEqual(summary["goals"], 8)
        self.assertAlmostEqual(summary["rate"], 4.0)
        self.assertEqual(summary["best"]["id"], "piper")
        self.assertEqual(summary["recent"][0]["goals"], 5)

    def test_a_session_too_short_to_teach_is_ignored(self):
        coach = Learning(self.path)
        self.assertFalse(coach.record("bounty", "piper", 3, 1.0))
        self.assertEqual(coach.summary()["sessions"], 0)

    def test_a_finished_match_keeps_a_real_win_or_loss(self):
        coach = Learning(self.path)
        coach.record("bounty", "piper", 3, 90.0, finished=True, won=True)
        coach.record("bounty", "piper", 4, 90.0, finished=True, won=True)
        coach.record("bounty", "bull", 1, 90.0, finished=True, won=False)
        summary = coach.summary()
        self.assertEqual(summary["finished"], 3)
        self.assertEqual((summary["wins"], summary["losses"]), (2, 1))
        self.assertAlmostEqual(summary["win_rate"], 2.0 / 3.0)
        self.assertEqual(summary["streak"], 0)      # the newest is a loss
        self.assertEqual(summary["recent"][2]["result"], "win")

    def test_an_open_stop_is_not_counted_as_a_loss(self):
        coach = Learning(self.path)
        coach.record("bounty", "piper", 2, 90.0)
        summary = coach.summary()
        self.assertEqual(summary["finished"], 0)
        self.assertEqual(summary["losses"], 0)
        self.assertEqual(summary["recent"][0]["result"], "open")

    def test_an_open_stop_does_not_break_a_win_streak(self):
        coach = Learning(self.path)
        coach.record("bounty", "piper", 3, 90.0, finished=True, won=True)
        coach.record("bounty", "piper", 4, 90.0, finished=True, won=True)
        coach.record("bounty", "piper", 0, 90.0)          # newest: open
        self.assertEqual(coach.summary()["streak"], 2)

    def test_finished_win_rate_beats_raw_goals_for_the_edge(self):
        coach = Learning(self.path)
        for _ in range(2):
            coach.record("hot_zone", "bull", 9, 90.0, finished=True, won=False)
            coach.record("hot_zone", "rosa", 0, 90.0, finished=True, won=True)
        self.assertGreater(coach.bonus("hot_zone", "rosa"), 0.0)
        self.assertLess(coach.bonus("hot_zone", "bull"), 0.0)

    def test_a_winning_brawler_is_the_best_even_with_fewer_goals(self):
        coach = Learning(self.path)
        for _ in range(2):
            coach.record("bounty", "piper", 0, 90.0, finished=True, won=True)
            coach.record("bounty", "bull", 9, 90.0, finished=True, won=False)
        self.assertEqual(coach.summary()["best"]["id"], "piper")

    def test_aggression_follows_the_learned_edge(self):
        coach = Learning(self.path)
        for _ in range(2):
            coach.record("hot_zone", "rosa", 0, 90.0, finished=True, won=True)
            coach.record("hot_zone", "bull", 9, 90.0, finished=True, won=False)
        self.assertGreater(coach.aggression("hot_zone", "rosa"), 1.0)
        self.assertLess(coach.aggression("hot_zone", "bull"), 1.0)
        self.assertEqual(coach.aggression("bounty", "piper"), 1.0)

    def test_the_edge_waits_for_a_sample(self):
        coach = Learning(self.path)
        coach.record("bounty", "piper", 9, 90.0)
        self.assertEqual(coach.bonus("bounty", "piper"), 0.0)
        coach.record("bounty", "piper", 9, 90.0)
        coach.record("bounty", "bull", 0, 90.0)
        coach.record("bounty", "bull", 0, 90.0)
        self.assertGreater(coach.bonus("bounty", "piper"), 0.0)

    def test_an_above_average_brawler_gets_a_small_positive_edge(self):
        coach = Learning(self.path)
        for _ in range(2):
            coach.record("hot_zone", "rosa", 1, 90.0)
            coach.record("hot_zone", "bull", 4, 90.0)
        self.assertGreater(coach.bonus("hot_zone", "bull"), 0.0)
        self.assertLess(coach.bonus("hot_zone", "rosa"), 0.0)
        self.assertLessEqual(coach.bonus("hot_zone", "bull"), 0.06)

    def test_the_edge_is_per_mode_and_does_not_leak(self):
        coach = Learning(self.path)
        for _ in range(2):
            coach.record("bounty", "piper", 5, 90.0)
            coach.record("bounty", "bull", 0, 90.0)
        self.assertGreater(coach.bonus("bounty", "piper"), 0.0)
        self.assertEqual(coach.bonus("gem_grab", "piper"), 0.0)

    def test_the_file_survives_a_reload(self):
        coach = Learning(self.path)
        coach.record("gem_grab", "pam", 2, 90.0)
        again = Learning(self.path)
        self.assertEqual(again.summary()["sessions"], 1)
        self.assertEqual(again.summary()["goals"], 2)

    def test_the_enemy_tempo_is_kept_per_mode_and_survives_a_reload(self):
        coach = Learning(self.path)
        self.assertTrue(coach.note_cadence("gem_grab", 1.5))
        self.assertTrue(coach.note_cadence("gem_grab", 1.7))
        self.assertIsNone(coach.cadence_prior("bounty"))
        again = Learning(self.path)
        prior = again.cadence_prior("gem_grab")
        self.assertIsNotNone(prior)
        self.assertAlmostEqual(prior, 1.58, places=2)

    def test_a_reading_outside_the_range_is_not_a_tempo(self):
        coach = Learning(self.path)
        self.assertFalse(coach.note_cadence("gem_grab", 0.0))
        self.assertFalse(coach.note_cadence("gem_grab", 900.0))
        self.assertIsNone(coach.cadence_prior("gem_grab"))

    def test_reset_forgets_the_tempo_too(self):
        coach = Learning(self.path)
        coach.note_cadence("gem_grab", 1.5)
        coach.reset()
        self.assertIsNone(coach.cadence_prior("gem_grab"))

    def test_a_corrupt_file_starts_empty_instead_of_crashing(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        coach = Learning(self.path)
        self.assertEqual(coach.summary()["sessions"], 0)
        self.assertTrue(coach.record("bounty", "piper", 2, 90.0))

    def test_reset_is_a_clean_slate(self):
        coach = Learning(self.path)
        coach.record("bounty", "piper", 2, 90.0)
        coach.reset()
        self.assertEqual(coach.summary()["sessions"], 0)
        self.assertEqual(Learning(self.path).summary()["sessions"], 0)

    def test_disabled_learning_never_writes(self):
        coach = Learning(self.path, enabled=False)
        self.assertFalse(coach.record("bounty", "piper", 2, 90.0))
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(coach.summary()["sessions"], 0)

    def test_recent_is_capped_and_newest_first(self):
        coach = Learning(self.path)
        for index in range(30):
            coach.record("bounty", "piper", index % 4, 90.0)
        recent = coach.summary()["recent"]
        self.assertEqual(len(recent), 25)
        self.assertEqual(recent[0]["goals"], 29 % 4)

    def test_the_saved_shape_is_json_and_versioned(self):
        coach = Learning(self.path)
        coach.record("bounty", "piper", 2, 90.0)
        with open(self.path, encoding="utf-8") as fh:
            stored = json.load(fh)
        self.assertEqual(stored["version"], 1)
        self.assertIn("bounty", stored["modes"])


if __name__ == "__main__":
    unittest.main()
