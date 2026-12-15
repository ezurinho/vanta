"""The harness must reject a move the engine cannot use."""

import unittest

from vanta.harness import check_env  # noqa: E402


class ValidMoveTest(unittest.TestCase):
    def test_a_short_move_is_valid(self):
        self.assertTrue(check_env.valid_move((0.0, -75.0)))
        self.assertTrue(check_env.valid_move((75.0, 0.0)))
        self.assertTrue(check_env.valid_move([10, 20]))
        self.assertTrue(check_env.valid_move((0, 0)))

    def test_the_joystick_is_a_circle_not_a_square(self):
        # Each axis is inside 75 on its own, but the vector points past the rim.
        self.assertFalse(check_env.valid_move((75.0, 75.0)))
        self.assertFalse(check_env.valid_move((-60.0, 60.0)))

    def test_a_bool_is_not_an_axis(self):
        self.assertFalse(check_env.valid_move((True, False)))
        self.assertFalse(check_env.valid_move((1, False)))

    def test_a_wrong_shape_is_not_a_move(self):
        self.assertFalse(check_env.valid_move(None))
        self.assertFalse(check_env.valid_move((1.0,)))
        self.assertFalse(check_env.valid_move((1.0, 2.0, 3.0)))
        self.assertFalse(check_env.valid_move("10,20"))
        self.assertFalse(check_env.valid_move((1.0, "2")))

if __name__ == "__main__":
    unittest.main()
