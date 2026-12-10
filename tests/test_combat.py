"""The pure combat policy: target, super and one step.

These tests use synthetic geometry in frame fractions. No frame is read and
no game is touched: the dodge is the real `dodge_from_config`, and the rest
is the rule set this module owns.
"""
import os
import tempfile
import unittest

from vanta.core.combat import (
    CombatConfig,
    TargetWeights,
    combat_decision,
    load_combat_config,
    rank_targets,
    super_shot,
)

WALL = (0.55, 0.44, 0.58, 0.56)


class TargetTest(unittest.TestCase):
    def test_prefers_the_weak_enemy_in_range(self):
        enemies = [{"x": 0.62, "y": 0.5, "hp": 0.9},
                   {"x": 0.60, "y": 0.5, "hp": 0.2}]
        ranked = rank_targets((0.5, 0.5), enemies)
        self.assertEqual(ranked[0].hp, 0.2)
        self.assertTrue(ranked[0].in_range)
        self.assertIn("low hp", ranked[0].reasons)

    def test_out_of_range_does_not_win(self):
        enemies = [{"x": 0.95, "y": 0.95, "hp": 0.1},
                   {"x": 0.58, "y": 0.5, "hp": 0.9}]
        ranked = rank_targets((0.5, 0.5), enemies)
        self.assertEqual(ranked[0].index, 1,
                         "the weak far enemy must not win on hp alone")
        self.assertTrue(ranked[0].in_range)
        self.assertFalse(ranked[1].in_range)

    def test_a_wall_removes_the_line_of_sight(self):
        clear = rank_targets((0.5, 0.5), [{"x": 0.62, "y": 0.5, "hp": 0.5}])[0]
        behind = rank_targets(
            (0.5, 0.5), [{"x": 0.62, "y": 0.5, "hp": 0.5}], walls=[WALL])[0]
        self.assertTrue(clear.line_of_sight)
        self.assertFalse(behind.line_of_sight)
        self.assertLess(behind.score, clear.score)
        self.assertIn("wall blocks", behind.reasons)

    def test_unknown_health_stays_unknown(self):
        ranked = rank_targets((0.5, 0.5), [{"x": 0.6, "y": 0.5}])
        self.assertIsNone(ranked[0].hp)

    def test_a_shell_near_the_enemy_on_our_line_is_a_threat(self):
        shot = {"x": 0.75, "y": 0.45, "vx": -1.0, "vy": 0.1,
                "radius": 0.01}
        ranked = rank_targets((0.5, 0.5), [{"x": 0.7, "y": 0.5, "hp": 0.5}],
                              shots=[shot])
        self.assertTrue(ranked[0].threat)
        self.assertIn("threat in flight", ranked[0].reasons)

    def test_a_shell_on_the_far_side_is_not_from_that_enemy(self):
        shot = {"x": 0.2, "y": 0.5, "vx": 1.0, "vy": 0.0, "radius": 0.01}
        ranked = rank_targets((0.5, 0.5), [{"x": 0.7, "y": 0.5}],
                              shots=[shot])
        self.assertFalse(ranked[0].threat)


class SuperTest(unittest.TestCase):
    def still(self, **fields):
        data = {"x": 0.6, "y": 0.5, "hp": 0.5}
        data.update(fields)
        return rank_targets((0.5, 0.5), [data])[0]

    def test_a_still_target_in_range_fires(self):
        decision = super_shot((0.5, 0.5), self.still())
        self.assertTrue(decision.fire)
        self.assertGreaterEqual(decision.chance, 0.6)
        self.assertEqual(decision.aim, (0.6, 0.5))

    def test_a_strafing_target_does_not_fire(self):
        target = self.still(vx=0.0, vy=2.0)
        decision = super_shot((0.5, 0.5), target)
        self.assertFalse(decision.fire)
        self.assertLess(decision.chance, 0.6)
        self.assertIn("<", decision.reason)

    def test_out_of_range_does_not_fire(self):
        target = self.still(x=0.95, y=0.9)
        decision = super_shot((0.5, 0.5), target)
        self.assertFalse(decision.fire)
        self.assertEqual(decision.chance, 0.0)
        self.assertIn("range", decision.reason)

    def test_a_wall_blocks_the_super(self):
        target = rank_targets((0.5, 0.5),
                              [{"x": 0.62, "y": 0.5, "hp": 0.5}],
                              walls=[WALL])[0]
        decision = super_shot((0.5, 0.5), target, walls=[WALL])
        self.assertFalse(decision.fire)
        self.assertIn("wall", decision.reason)

    def test_no_target_does_not_fire(self):
        decision = super_shot((0.5, 0.5), None)
        self.assertFalse(decision.fire)
        self.assertIn("no target", decision.reason)


class DecisionTest(unittest.TestCase):
    def test_a_dodge_keeps_the_target_side(self):
        shot = {"x": 0.5, "y": 0.1, "vx": 0.0, "vy": 2.0,
                "radius": 0.01}
        decision = combat_decision(
            (0.5, 0.5), [{"x": 0.9, "y": 0.5, "hp": 0.5}], [shot])
        self.assertTrue(decision.dodge)
        self.assertGreater(decision.move[0], 0.5,
                           "the dodge must not turn its back on the target")

    def test_low_health_close_target_retreats(self):
        decision = combat_decision(
            (0.5, 0.5), [{"x": 0.55, "y": 0.5, "hp": 0.9}], [], hp=0.1)
        self.assertFalse(decision.dodge)
        self.assertLess(decision.move[0], 0.0)
        self.assertIn("retreat", decision.reasons[0])

    def test_no_target_stands_still(self):
        decision = combat_decision((0.5, 0.5), [], [])
        self.assertEqual(decision.move, (0.0, 0.0))
        self.assertIsNone(decision.target)
        self.assertFalse(decision.super.fire)

    def test_super_ready_uses_the_target_gate(self):
        decision = combat_decision(
            (0.5, 0.5), [{"x": 0.6, "y": 0.5, "hp": 0.5}], [],
            super_ready=True)
        self.assertTrue(decision.super.fire)
        self.assertEqual(decision.move, (1.0, 0.0))


class ConfigTest(unittest.TestCase):
    def test_the_bundled_table_loads(self):
        config = load_combat_config()
        self.assertEqual(config.max_range, 0.45)
        self.assertEqual(config.super_min_chance, 0.60)
        self.assertIsInstance(config.weights, TargetWeights)

    def test_a_file_round_trips(self):
        text = ("[combat]\nmax_range = 0.30\nsuper_min_chance = 0.75\n"
                "samples = 4\n\n[combat.weights]\nhp = 0.5\n")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "combat.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            config = load_combat_config(path)
        self.assertEqual(config.max_range, 0.30)
        self.assertEqual(config.super_min_chance, 0.75)
        self.assertEqual(config.samples, 4)
        self.assertEqual(config.weights.hp, 0.5)

    def test_a_bad_number_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "combat.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("[combat]\nmax_range = -1.0\n")
            with self.assertRaises(ValueError):
                load_combat_config(path)

    def test_a_missing_explicit_file_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            load_combat_config(os.path.join("no-such", "combat.toml"))

    def test_defaults_are_complete(self):
        config = CombatConfig()
        self.assertEqual(config.retreat_hp, 0.25)
        self.assertGreater(config.samples, 1)


if __name__ == "__main__":
    unittest.main()
