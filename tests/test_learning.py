"""The coach must learn from real results, not invent them."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from vanta.core.learning import Learning


class LearningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "learning.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _pairs(self, coach, mode_id, brawler_id, other_id, count):
        """`count` finished matches: one win for `brawler_id`, one loss for the other."""
        for _ in range(count):
            coach.record(mode_id, brawler_id, 0, 90.0, finished=True, won=True)
            coach.record(mode_id, other_id, 0, 90.0, finished=True, won=False)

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

    def test_two_lucky_matches_do_not_earn_the_cap(self):
        coach = Learning(self.path)
        self._pairs(coach, "hot_zone", "rosa", "bull", 2)
        edge = coach.bonus("hot_zone", "rosa")
        self.assertGreater(edge, 0.0)
        self.assertLess(edge, 0.06 / 2)      # a fraction of the cap, not the cap

    def test_a_full_sample_earns_the_cap(self):
        coach = Learning(self.path)
        self._pairs(coach, "hot_zone", "rosa", "bull", 20)
        self.assertAlmostEqual(coach.bonus("hot_zone", "rosa"), 0.06, places=3)
        self.assertAlmostEqual(coach.bonus("hot_zone", "bull"), -0.04, places=3)

    def test_a_long_record_earns_more_than_a_short_one(self):
        short = Learning(os.path.join(self.tmp.name, "short.json"))
        long = Learning(os.path.join(self.tmp.name, "long.json"))
        self._pairs(short, "hot_zone", "rosa", "bull", 2)
        self._pairs(long, "hot_zone", "rosa", "bull", 20)
        self.assertGreater(long.bonus("hot_zone", "rosa"),
                           short.bonus("hot_zone", "rosa"))
        self.assertLessEqual(long.bonus("hot_zone", "rosa"), 0.06)

    def test_recency_favours_the_brawler_that_won_last(self):
        coach = Learning(self.path)
        # The same 3-3 record for both; only the order is different.
        for _ in range(3):
            coach.record("bounty", "rosa", 0, 90.0, finished=True, won=True)
            coach.record("bounty", "bull", 0, 90.0, finished=True, won=False)
        for _ in range(3):
            coach.record("bounty", "rosa", 0, 90.0, finished=True, won=False)
            coach.record("bounty", "bull", 0, 90.0, finished=True, won=True)
        self.assertGreater(coach.bonus("bounty", "bull"),
                           coach.bonus("bounty", "rosa"))
        self.assertGreater(coach.bonus("bounty", "bull"), 0.0)
        self.assertLess(coach.bonus("bounty", "rosa"), 0.0)

    def test_a_mode_with_no_contrast_has_no_edge(self):
        coach = Learning(self.path)
        for _ in range(4):
            coach.record("duels", "edgar", 0, 90.0, finished=True, won=True)
        self.assertEqual(coach.bonus("duels", "edgar"), 0.0)
        self.assertEqual(coach.aggression("duels", "edgar"), 1.0)
        self.assertIn("no edge yet", coach.evidence_text("duels", "edgar"))

    def test_the_two_uses_of_the_edge_agree(self):
        coach = Learning(self.path)
        self._pairs(coach, "gem_grab", "pam", "bull", 6)
        for brawler_id in ("pam", "bull"):
            edge = coach.bonus("gem_grab", brawler_id)
            risk = coach.aggression("gem_grab", brawler_id)
            self.assertEqual(edge > 0.0, risk > 1.0)
            self.assertEqual(edge < 0.0, risk < 1.0)
            self.assertLessEqual(abs(risk - 1.0), 0.08 + 1e-9)
        self.assertEqual(coach.aggression("gem_grab", "piper"), 1.0)

    def test_the_risk_tune_reaches_eight_percent_at_the_cap(self):
        coach = Learning(self.path)
        self._pairs(coach, "hot_zone", "rosa", "bull", 20)
        self.assertAlmostEqual(coach.aggression("hot_zone", "rosa"), 1.08)
        self.assertAlmostEqual(coach.aggression("hot_zone", "bull"), 0.92)

    def test_the_evidence_counts_the_newest_results(self):
        coach = Learning(self.path)
        self.assertEqual(coach.evidence_text("bounty", "piper"),
                         "no sessions yet")
        data = coach.evidence("bounty", "piper")
        self.assertEqual((data["basis"], data["sessions"], data["finished"]),
                         ("none", 0, 0))
        self._pairs(coach, "bounty", "piper", "bull", 3)
        data = coach.evidence("bounty", "piper")
        self.assertEqual(data["basis"], "wins")
        self.assertEqual(data["recent"], (3, 3))
        self.assertAlmostEqual(data["rate"], 1.0)
        self.assertGreater(data["edge"], 0.0)
        text = coach.evidence_text("bounty", "piper")
        self.assertIn("3 of 3 recent", text)
        self.assertIn("coach +", text)
        self.assertIn("3 finished", text)
        lost = coach.evidence_text("bounty", "bull")
        self.assertIn("0 of 3 recent", lost)
        self.assertIn("coach -", lost)

    def test_a_stopped_session_reports_goals_not_a_win_rate(self):
        coach = Learning(self.path)
        for _ in range(2):
            coach.record("heist", "colt", 6, 90.0)
            coach.record("heist", "barley", 1, 90.0)
        data = coach.evidence("heist", "colt")
        self.assertEqual(data["basis"], "goals")
        self.assertEqual(data["recent"], (0, 0))
        self.assertGreater(data["rate"], 1.0)
        self.assertIn("goals a session", coach.evidence_text("heist", "colt"))

    def test_half_a_point_of_edge_still_reads_as_one_percent(self):
        from vanta.core.learning import _percent
        self.assertEqual(_percent(0.005), "+1%")
        self.assertEqual(_percent(-0.005), "-1%")
        self.assertEqual(_percent(0.0149), "+1%")
        self.assertEqual(_percent(0.06), "+6%")
        self.assertEqual(_percent(-0.04), "-4%")

    def test_the_file_survives_a_reload(self):
        coach = Learning(self.path)
        coach.record("gem_grab", "pam", 2, 90.0)
        again = Learning(self.path)
        self.assertEqual(again.summary()["sessions"], 1)
        self.assertEqual(again.summary()["goals"], 2)

    def test_the_versions_are_read_and_written(self):
        coach = Learning(self.path)
        coach.record("bounty", "piper", 2, 90.0)
        with open(self.path, encoding="utf-8") as fh:
            stored = json.load(fh)
        self.assertEqual(stored["version"], 3)
        self.assertIn("bounty", stored["modes"])
        # Every version 1 field is still written, so an older build reads it.
        for key in ("sessions", "goals", "seconds", "best", "frames",
                    "actions", "wins", "losses", "finished"):
            self.assertIn(key, stored["modes"]["bounty"]["piper"])
        self.assertIn("rwins", stored["modes"]["bounty"]["piper"])

    def test_a_version_one_file_loads_as_evenly_weighted_sessions(self):
        row_won = {"sessions": 4, "goals": 2, "seconds": 360.0, "best": 1,
                   "frames": 100, "actions": 10, "wins": 4, "losses": 0,
                   "finished": 4}
        row_lost = dict(row_won, wins=0, losses=4)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"version": 1,
                       "modes": {"hot_zone": {"rosa": row_won,
                                              "bull": row_lost}}}, fh)
        coach = Learning(self.path)
        self.assertEqual(coach.summary()["sessions"], 8)
        self.assertEqual(coach.summary()["finished"], 8)
        self.assertGreater(coach.bonus("hot_zone", "rosa"), 0.0)
        self.assertLess(coach.bonus("hot_zone", "bull"), 0.0)
        # The next save upgrades the file, and the decayed counters are the
        # version 1 totals until a session ages them.
        coach.record("hot_zone", "rosa", 0, 90.0, finished=True, won=True)
        with open(self.path, encoding="utf-8") as fh:
            stored = json.load(fh)
        self.assertEqual(stored["version"], 3)
        self.assertIn("rwins", stored["modes"]["hot_zone"]["rosa"])

    def test_a_corrupt_edge_never_invents_a_sample(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"version": 2, "modes": {"hot_zone": {
                "rosa": {"sessions": 2, "goals": 0, "seconds": 180.0,
                         "wins": 2, "finished": 2, "rwins": 99.0,
                         "rfinished": 99.0},
                "bull": {"sessions": 2, "goals": 0, "seconds": 180.0,
                         "wins": 0, "losses": 2, "finished": 2,
                         "rwins": -5.0, "rfinished": 99.0}}}}, fh)
        coach = Learning(self.path)
        data = coach.evidence("hot_zone", "rosa")
        self.assertLessEqual(data["wins"], 2)
        self.assertLessEqual(coach.bonus("hot_zone", "rosa"), 0.06)
        self.assertGreaterEqual(coach.bonus("hot_zone", "bull"), -0.04)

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
        self.assertEqual(coach.bonus("bounty", "piper"), 0.0)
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
        self.assertEqual(coach.bonus("bounty", "piper"), 0.0)

    def test_recent_is_capped_and_newest_first(self):
        coach = Learning(self.path)
        for index in range(30):
            coach.record("bounty", "piper", index % 4, 90.0)
        recent = coach.summary()["recent"]
        self.assertEqual(len(recent), 25)
        self.assertEqual(recent[0]["goals"], 29 % 4)
        coach.record("bounty", "piper", 3, 90.0, finished=True, won=True,
                     playstyle="C:\plays\Hawk.PYLA")
        coach.record("hot_zone", "bull", 0, 45.0, finished=False,
                     playstyle="base.pyla")
        coach.record("bounty", "piper", 1, 45.0, finished=True, won=False,
                     playstyle="other.pyla")
        rows = coach.recent_rows(limit=2)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["playstyle"], "other.pyla")
        self.assertEqual(rows[0]["result"], "loss")
        bounty = coach.recent_rows(mode_id="bounty", decided_only=True)
        self.assertEqual([row["playstyle"] for row in bounty[:2]],
                         ["other.pyla", "hawk.pyla"])
        self.assertEqual(coach.recent_rows(limit=0), [])
        reloaded = Learning(self.path).recent_rows(limit=3)
        self.assertEqual(reloaded[1]["playstyle"], "base.pyla")
        self.assertEqual(reloaded[2]["playstyle"], "hawk.pyla")


if __name__ == "__main__":
    unittest.main()
