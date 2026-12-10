"""Pure dodge decisions: front, side, two shells, and no exit."""
import math
import unittest

from vanta.core.dodge import dodge_direction, dodge_from_config, dodge_threats
from vanta.core.projectiles import DodgeConfig


def shot(x, y, vx, vy, radius=0.01):
    return {"x": x, "y": y, "vx": vx, "vy": vy, "radius": radius}


class DodgeTest(unittest.TestCase):
    def test_a_front_shell_is_stepped_around_sideways(self):
        direction = dodge_direction((0.5, 0.5), [shot(0.1, 0.5, 1.0, 0.0)])
        self.assertIsNotNone(direction)
        self.assertLess(abs(direction[0]), 0.2)
        self.assertGreater(abs(direction[1]), 0.7)
        self.assertAlmostEqual(math.hypot(*direction), 1.0, places=6)

    def test_a_shell_from_the_left_is_avoided_to_a_side(self):
        direction = dodge_direction(
            (0.5, 0.5), [shot(0.1, 0.5, 1.0, 0.0)], preferred=(0.0, -1.0))
        self.assertIsNotNone(direction)
        self.assertGreater(direction[1], 0.7)

    def test_two_shells_at_once_leave_a_diagonal(self):
        direction = dodge_direction(
            (0.5, 0.5),
            [shot(0.1, 0.5, 1.0, 0.0), shot(0.9, 0.5, -1.0, 0.0)])
        self.assertIsNotNone(direction)
        self.assertGreater(abs(direction[1]), 0.7)

    def test_no_exit_stands_still(self):
        # The body is boxed in; every sampled step stays inside a wall.
        direction = dodge_direction(
            (0.5, 0.5), [shot(0.1, 0.5, 1.0, 0.0)],
            walls=[(0.4, 0.4, 0.6, 0.6)])
        self.assertEqual(direction, (0.0, 0.0))

    def test_nothing_on_the_line_returns_none(self):
        self.assertIsNone(dodge_direction((0.5, 0.5), []))
        self.assertIsNone(dodge_direction(
            (0.5, 0.5), [shot(0.1, 0.1, 1.0, 0.0)]))

    def test_a_shell_already_past_is_not_a_threat(self):
        self.assertIsNone(dodge_direction(
            (0.5, 0.5), [shot(0.6, 0.5, 1.0, 0.0)]))

    def test_a_shell_inside_the_reaction_window_is_still_judged(self):
        # The near shell used to be dropped from the judge set, so the search
        # only cleared the far ones.  It must judge this one too.
        direction = dodge_direction(
            (0.5, 0.5), [shot(0.49, 0.5, 1.0, 0.0)])
        self.assertIsNotNone(direction)
        self.assertGreater(abs(direction[1]), 0.7)

    def test_the_farther_shell_vetoes_a_step_that_clears_the_near_one(self):
        near = shot(0.35, 0.5, 1.0, 0.0)      # line y = 0.5
        far = shot(0.5, 0.9, 0.0, -1.0)       # line x = 0.5
        blind = dodge_direction((0.5, 0.5), [near, far], priority="closest")
        worst = dodge_direction((0.5, 0.5), [near, far])
        self.assertLess(abs(blind[0]), 0.2, "the near-only rule steps onto the far line")
        self.assertGreater(abs(worst[0]), 0.5, "the worst shell vetoes the axis step")
        self.assertGreater(abs(worst[1]), 0.5)

    def test_a_shell_inside_the_horizon_is_dodged_before_it_is_close(self):
        # 0.6 s away is outside the 450 ms horizon; 0.44 s is inside it and
        # must produce a step in this same frame, not when it is near.
        self.assertIsNone(dodge_direction(
            (0.5, 0.5), [shot(0.02, 0.5, 0.8, 0.0)]))
        direction = dodge_direction((0.5, 0.5), [shot(0.06, 0.5, 1.0, 0.0)])
        self.assertIsNotNone(direction)
        self.assertGreater(abs(direction[1]), 0.7)

    def test_a_step_cannot_enter_the_bottom_band(self):
        direction = dodge_direction(
            (0.5, 0.85), [shot(0.5, 0.45, 0.0, 1.0)],
            walls=[(0.0, 0.88, 1.0, 1.0)])
        self.assertIsNotNone(direction)
        point = (0.5 + direction[0] * 0.070, 0.85 + direction[1] * 0.070)
        self.assertLess(point[1], 0.88, "the step entered the HUD band")
        self.assertNotEqual(direction, (0.0, 0.0))

    def test_the_frame_edge_rejects_a_step_out(self):
        direction = dodge_direction((0.5, 0.99), [shot(0.5, 0.55, 0.0, 1.0)])
        self.assertIsNotNone(direction)
        self.assertLessEqual(0.99 + direction[1] * 0.070, 1.0)

    def test_a_wide_shell_inside_the_reaction_window_is_not_a_threat(self):
        self.assertIsNone(dodge_direction(
            (0.5, 0.5), [shot(0.5, 0.0, 1.0, 0.0)]))

    def test_a_thin_wall_blocks_a_step_that_would_cross_it(self):
        direction = dodge_direction(
            (0.5, 0.5), [shot(0.5, 0.1, 0.0, 1.0)],
            walls=[(0.55, 0.0, 0.57, 1.0)])
        self.assertIsNotNone(direction)
        self.assertLess(direction[0], 0.5)

    def test_a_wall_on_one_side_forces_the_other(self):
        direction = dodge_direction(
            (0.5, 0.5), [shot(0.1, 0.5, 1.0, 0.0)],
            walls=[(0.3, 0.55, 0.7, 0.7)])
        self.assertIsNotNone(direction)
        self.assertLess(direction[1], 0.0)

    def test_the_same_input_is_deterministic(self):
        args = ((0.5, 0.5), [shot(0.1, 0.5, 1.0, 0.0)])
        self.assertEqual(dodge_direction(*args), dodge_direction(*args))

    def test_distance_margin_is_off_by_default_and_can_widen_the_body(self):
        wide = shot(0.1, 0.56, 1.0, 0.0)
        self.assertIsNone(dodge_direction((0.5, 0.5), [wide]))
        direction = dodge_direction((0.5, 0.5), [wide], margin=0.02)
        self.assertIsNotNone(direction)

    def test_soonest_priority_narrows_the_threat_set(self):
        threats = [shot(0.1, 0.5, 1.0, 0.0),
                   shot(0.46, 0.5, 1.0, 0.0)]
        all_threats = dodge_threats(
            (0.5, 0.5), threats, reaction_ms=0.0, priority="worst")
        soonest = dodge_threats(
            (0.5, 0.5), threats, reaction_ms=0.0, priority="soonest")
        self.assertEqual(len(all_threats), 2)
        self.assertEqual(len(soonest), 1)
        self.assertLessEqual(soonest[0].t, all_threats[1].t)

    def test_the_configured_reaction_window_caps_the_horizon(self):
        late = shot(0.1, 0.5, 1.0, 0.0)
        config = DodgeConfig(max_reaction_ms=100.0)
        self.assertIsNone(dodge_direction(
            (0.5, 0.5), [late], horizon_ms=config.max_reaction_ms))
        self.assertIsNone(dodge_from_config(
            (0.5, 0.5), [late], config=config))
        self.assertIsNotNone(dodge_direction((0.5, 0.5), [late]))

    def test_an_old_long_horizon_is_not_capped_by_the_new_zero_default(self):
        # Existing TOMLs may set horizon_ms without the new key. Zero means
        # "follow horizon_ms", so that file keeps its old behaviour.
        long_shot = shot(0.1, 0.5, 0.5, 0.0)
        config = DodgeConfig(horizon_ms=900.0)
        self.assertIsNotNone(dodge_from_config(
            (0.5, 0.5), [long_shot], config=config))


if __name__ == "__main__":
    unittest.main()
