"""Pure dodge decisions: front, side, two shells, and no exit."""
import math
import unittest

from vanta.core.dodge import dodge_direction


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

    def test_a_shell_inside_the_reaction_window_is_not_reported_as_empty(self):
        self.assertEqual(dodge_direction(
            (0.5, 0.5), [shot(0.49, 0.5, 1.0, 0.0)]), (0.0, 0.0))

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


if __name__ == "__main__":
    unittest.main()
