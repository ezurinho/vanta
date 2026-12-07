import contextlib
import io
import os
import time
import unittest

from vanta.core.bench import duel, run_bench, run_match
from vanta.core.sim import SimDetector

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSAL = os.path.join(HERE, "..", "playstyles", "universal.pyla")
TRIO = os.path.join(HERE, "..", "playstyles", "trio_showdown_v4.pyla")


class OutcomeTest(unittest.TestCase):
    def test_two_goals_end_the_match(self):
        sim = SimDetector("brawl_ball")
        sim.goals = 2
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.won)
        self.assertTrue(sim.finished)

    def test_brawl_ball_never_holds_at_the_ball_it_carries(self):
        # A full match on the seed that exposed it: the hold point used to sit
        # at the carrier's own ball, so it pushed into the side wall for the
        # whole 150 s and scored nothing. Two goals in a few seconds now, and
        # the engine's hold rule (not a mode-name exception) keeps it that way.
        result = run_match("brawl_ball", UNIVERSAL, seed=2)
        self.assertTrue(result.won, result)
        self.assertEqual(result.goals, 2, result)
        self.assertLess(result.seconds, 10.0, result)

    def test_gem_grab_needs_the_fifteen_second_hold(self):
        sim = SimDetector("gem_grab")
        sim.collected = 10
        sim.advance((0.0, 0.0))
        self.assertIsNotNone(sim.gem_countdown)
        self.assertFalse(sim.finished)
        sim.gem_countdown = 0.001
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.won)

    def test_dying_drops_the_gems_and_the_hold(self):
        sim = SimDetector("gem_grab")
        sim.collected = 10
        sim.gem_countdown = 5.0
        sim.hp = 0.0
        sim.player = [sim.enemies[0][0] + 10.0, sim.enemies[0][1]]
        sim.advance((0.0, 0.0))
        self.assertEqual(sim.collected, 0)
        self.assertIsNone(sim.gem_countdown)

    def test_heist_safe_takes_damage_and_shields(self):
        sim = SimDetector("heist")
        sim.player = [640.0, 200.0]
        before = sim.safe_hp
        sim.advance((0.0, 0.0), attacked=True)
        self.assertLess(sim.safe_hp, before)
        sim.safe_hp = 100.0
        sim.safe_shields = []
        sim.safe_shield = 0.0
        sim.advance((0.0, 0.0), attacked=True)
        self.assertTrue(sim.won)
        self.assertTrue(sim.finished)

    def test_hot_zone_fills_and_wins(self):
        sim = SimDetector("hot_zone")
        sim.player = [640.0, 360.0]
        sim.zone_pct = 0.9999
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.won)

    def test_timeout_ends_without_a_win(self):
        sim = SimDetector("gem_grab")
        sim.t = sim.duration
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.finished)
        self.assertFalse(sim.won)

    def test_any_brawler_kit_plays_the_same_playstyle(self):
        # The playstyle reads `speed`, range and `super_type` from the kit, so
        # a kit it was not written against is the real check.
        for brawler in ("shelly", "colt", "piper"):
            result = run_match("brawl_ball", UNIVERSAL, seed=1, brawler=brawler)
            self.assertTrue(result.won, (brawler, result))
            self.assertEqual(result.goals, 2, (brawler, result))

    def test_an_unknown_brawler_is_an_error_not_bull(self):
        # `kit_for` answers the short kit for anything, so a typo used to be
        # reported as a Bull row with the brawler label of the typo.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run_bench(UNIVERSAL, modes=("brawl_ball",), matches=1,
                             brawler="nobody")
        self.assertEqual(code, 2)
        self.assertIn("unknown brawler: nobody", out.getvalue())

    def test_a_seeded_run_returns_its_result(self):
        result = run_match("brawl_ball", UNIVERSAL, seed=3, max_seconds=2.0)
        self.assertEqual(result.mode, "brawl_ball")
        self.assertEqual(result.seed, 3)
        self.assertGreater(result.seconds, 0.0)

    def test_the_lead_hits_more_than_aiming_at_the_body(self):
        # 200 px of flight is 0.42 s, and the crossing enemy covers more than
        # a body in that time: this is the measurement the sim exists for.
        fired, lead_hits = duel(200.0, True, shots=20)
        _fired, body_hits = duel(200.0, False, shots=20)
        self.assertEqual(fired, 20)
        self.assertGreater(lead_hits, body_hits)
        self.assertGreater(lead_hits, 0)

    def test_showdown_solo_runs_through_the_pipeline(self):
        # The survival branch is mode-gated; this exercises the real playstyle
        # loader, the bot and the sim with that mode id, not a copy of them.
        result = run_match("showdown_solo", UNIVERSAL, seed=1,
                           max_seconds=20.0, ally=False)
        self.assertEqual(result.mode, "showdown_solo")
        self.assertGreaterEqual(result.seconds, 0.0)
        self.assertEqual(result.deaths, 0)

    def test_the_same_seed_plays_the_same_match(self):
        # The queue must run on game time: a slow CPU may not change the run.
        first = run_match("brawl_ball", UNIVERSAL, seed=7, max_seconds=3.0)
        time.sleep(0.2)
        second = run_match("brawl_ball", UNIVERSAL, seed=7, max_seconds=3.0)
        self.assertEqual(
            (first.goals, first.seconds, first.deaths, round(first.damage, 6)),
            (second.goals, second.seconds, second.deaths, round(second.damage, 6)))

    def test_a_real_map_training_match_fights(self):
        """A practice seed on a real map must hit, not only walk there."""
        result = run_match("showdown_trio", TRIO, seed=1,
                           brawler="shelly", map_id="15000751",
                           max_seconds=30.0, train=True)
        self.assertTrue(result.finished)
        self.assertEqual(result.map_name, "Skull Creek")
        self.assertGreater(result.dealt, 0.0)
        self.assertGreater(result.shots, 0)


if __name__ == "__main__":
    unittest.main()
