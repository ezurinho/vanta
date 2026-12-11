"""Measured cases for target urgency and the super's hit gate.

These are synthetic frame fractions: no capture, no game touch.  Each case
states the number it expects, so a change to the weights or the hit model
shows up as a changed number, not as a test that only says "fire".
"""
import math
import unittest

from vanta.core.combat import (
    CombatConfig,
    rank_targets,
    super_shot,
)

WALL = (0.55, 0.44, 0.58, 0.56)


def target(x, y, **fields):
    data = {"x": x, "y": y, "hp": 0.5}
    data.update(fields)
    return rank_targets((0.5, 0.5), [data])[0]


class SuperBodyTest(unittest.TestCase):
    def test_the_body_turns_a_near_line_drift_into_a_fire(self):
        # vy 0.25 for 180 ms moves the target 0.045 across the intercept.
        # The shell radius alone scores 0.50 and holds; a 0.02 body plus the
        # 0.02 shell covers the drift and fires.
        drift = target(0.6, 0.5, vy=0.25)
        shell_only = super_shot((0.5, 0.5), drift, target_radius=0.0)
        with_body = super_shot((0.5, 0.5), drift)
        self.assertAlmostEqual(shell_only.chance, 0.5, places=6)
        self.assertFalse(shell_only.fire)
        self.assertAlmostEqual(with_body.chance, 1.0, places=6)
        self.assertTrue(with_body.fire)

    def test_a_hard_strafe_still_holds(self):
        # 2.0 units/s across the line over 180 ms is 0.36 of offset: the
        # body does not make that a sure hit, and the gate must say so.
        strafe = target(0.6, 0.5, vy=2.0)
        decision = super_shot((0.5, 0.5), strafe)
        self.assertLess(decision.chance, 0.6)
        self.assertFalse(decision.fire)

    def test_a_lead_behind_the_shooter_aims_at_the_body(self):
        # A target 0.03 away closing at 1.0 gets a fixed lead 0.15 behind
        # the shooter.  Firing backwards is never right: the aim falls back
        # to the body and the super fires.
        walking = target(0.53, 0.5, vx=-1.0)
        decision = super_shot((0.5, 0.5), walking)
        self.assertEqual(decision.aim, (0.53, 0.5))
        self.assertAlmostEqual(decision.chance, 1.0, places=6)
        self.assertTrue(decision.fire)


class ThreatUrgencyTest(unittest.TestCase):
    def test_equal_scores_break_by_the_soonest_shell(self):
        # Two symmetric enemies, same range, hp and distance: the scores are
        # equal.  The left one (index 1) owns the shell that arrives in
        # 0.09 s; the right one's shell arrives in 0.12 s.  The left one must
        # rank first even though it has the larger index.
        enemies = [{"x": 0.7, "y": 0.5, "hp": 0.5},
                   {"x": 0.3, "y": 0.5, "hp": 0.5}]
        shots = [{"x": 0.62, "y": 0.5, "vx": -1.0, "vy": 0.0,
                  "radius": 0.01},
                 {"x": 0.41, "y": 0.5, "vx": 1.0, "vy": 0.0,
                  "radius": 0.01}]
        ranked = rank_targets((0.5, 0.5), enemies, shots=shots)
        self.assertEqual(ranked[0].score, ranked[1].score)
        self.assertAlmostEqual(ranked[0].threat_time, 0.09, places=6)
        self.assertAlmostEqual(ranked[1].threat_time, 0.12, places=6)
        self.assertEqual(ranked[0].index, 1,
                         "the sooner shell must win the tie")

    def test_no_shell_leaves_the_urgency_unknown(self):
        ranked = rank_targets((0.5, 0.5),
                              [{"x": 0.6, "y": 0.5, "hp": 0.5}], shots=[])
        self.assertIsNone(ranked[0].threat_time)
        self.assertFalse(ranked[0].threat)


class SuperGuardsTest(unittest.TestCase):
    def test_a_wall_blocks_the_super(self):
        blocked = rank_targets((0.5, 0.5),
                               [{"x": 0.62, "y": 0.5, "hp": 0.5}],
                               walls=[WALL])[0]
        decision = super_shot((0.5, 0.5), blocked, walls=[WALL])
        self.assertFalse(decision.fire)
        self.assertIn("wall", decision.reason)

    def test_a_downed_target_holds_the_super(self):
        downed = target(0.6, 0.5, hp=0.0)
        decision = super_shot((0.5, 0.5), downed)
        self.assertFalse(decision.fire)
        self.assertEqual(decision.reason, "target down")

    def test_an_out_of_range_target_holds_the_super(self):
        far = target(0.95, 0.9)
        decision = super_shot((0.5, 0.5), far)
        self.assertFalse(decision.fire)
        self.assertIn("range", decision.reason)

    def test_a_negative_target_radius_is_ignored(self):
        # A bad caller must not shrink the shell below its real radius.
        near = target(0.6, 0.5)
        decision = super_shot((0.5, 0.5), near, target_radius=-1.0)
        self.assertTrue(decision.fire)
        self.assertGreaterEqual(decision.chance, 0.6)

    def test_the_default_config_is_unchanged(self):
        config = CombatConfig()
        self.assertEqual(config.super_min_chance, 0.60)
        self.assertEqual(config.lead_ms, 180.0)
        self.assertTrue(math.isclose(config.shell_radius, 0.020))


if __name__ == "__main__":
    unittest.main()
