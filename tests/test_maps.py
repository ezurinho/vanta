"""What a player knows about the map before the first shot."""
import unittest

from vanta.core.geometry import Rect
from vanta.core.maps import (
    covered_step,
    hold_point,
    lane_anchor,
    lane_name,
    lane_of,
    own_side,
    playbook,
    retreat_anchor,
)


class LaneTest(unittest.TestCase):
    def test_three_lanes_on_thirds(self):
        self.assertEqual(lane_of(0, 1280), 0)
        self.assertEqual(lane_of(200, 1280), 0)
        self.assertEqual(lane_of(640, 1280), 1)
        self.assertEqual(lane_of(1100, 1280), 2)

    def test_a_broken_width_still_answers(self):
        self.assertEqual(lane_of(10, 0), 1)

    def test_names_and_anchors_line_up(self):
        self.assertEqual(lane_name(0), "left")
        self.assertEqual(lane_name(2), "right")
        self.assertEqual(lane_name(9), "center")
        left_x, _ = lane_anchor(0, 300, 1280)
        right_x, _ = lane_anchor(2, 300, 1280)
        self.assertLess(left_x, 1280 * 0.2)
        self.assertGreater(right_x, 1280 * 0.8)


class HoldTest(unittest.TestCase):
    def test_three_tiles_on_this_side_of_the_point(self):
        point = hold_point((640.0, 200.0), (640.0, 600.0), 36.0, tiles=3.0)
        self.assertAlmostEqual(point[0], 640.0)
        self.assertAlmostEqual(point[1], 200.0 + 108.0)

    def test_an_objective_at_your_feet_is_not_a_hold(self):
        # This is the ball a carrier is pushing: holding at it walks the body
        # into its own ball. The answer must be no hold at all.
        self.assertIsNone(hold_point((640.0, 600.0), (640.0, 600.0), 36.0))
        self.assertIsNone(hold_point((640.0, 630.0), (640.0, 600.0), 36.0))

    def test_a_gem_within_a_tile_is_not_a_hold_either(self):
        self.assertIsNone(hold_point((640.0, 636.0), (640.0, 600.0), 36.0))

    def test_without_geometry_nothing_moves(self):
        self.assertEqual(hold_point(None, (1.0, 2.0), 36.0), None)


class SideTest(unittest.TestCase):
    def test_own_half_is_the_half_the_body_stands_on(self):
        self.assertTrue(own_side((640.0, 200.0), (640.0, 300.0), 720.0))
        self.assertFalse(own_side((640.0, 200.0), (640.0, 600.0), 720.0))

    def test_retreat_anchor_steps_back_towards_this_edge(self):
        point = retreat_anchor((640.0, 600.0), (640.0, 200.0), 36.0, tiles=4.0)
        self.assertGreater(point[1], 600.0)


class PlaybookTest(unittest.TestCase):
    def test_gem_grab_says_what_wins_it(self):
        notes = playbook("gem_grab")
        self.assertIn("ten gems", notes["win"])
        self.assertIn("15", notes["win"])
        self.assertTrue(notes["mistake"])

    def test_an_unknown_mode_still_answers(self):
        notes = playbook("some_new_mode")
        self.assertEqual(notes["mode"], "some_new_mode")
        self.assertTrue(notes["win"])


class CoverTest(unittest.TestCase):
    def test_a_waypoint_through_a_wall_is_skipped(self):
        wall = Rect(400, 300, 500, 400)
        point = covered_step((100.0, 350.0), (900.0, 350.0), 36.0, [wall])
        self.assertFalse(wall.contains(point))


if __name__ == "__main__":
    unittest.main()
