import math
import unittest

from vanta.core.geometry import (
    Rect,
    first_hit_distance,
    line_of_sight,
    seg_point_dist,
    segment_rect_entry,
    segment_rect_hit,
)


class SegmentRectTest(unittest.TestCase):
    def setUp(self):
        self.wall = Rect(100, 100, 200, 200)

    def test_crosses(self):
        self.assertTrue(segment_rect_hit((0, 150), (300, 150), self.wall))

    def test_passes_beside(self):
        self.assertFalse(segment_rect_hit((0, 90), (300, 90), self.wall))

    def test_graze_counts_with_margin(self):
        self.assertFalse(segment_rect_hit((0, 90), (300, 90), self.wall))
        self.assertTrue(segment_rect_hit((0, 90), (300, 90), self.wall, margin=12))

    def test_ends_inside(self):
        self.assertTrue(segment_rect_hit((0, 150), (150, 150), self.wall))

    def test_miss_by_a_pixel(self):
        self.assertFalse(segment_rect_hit((0, 99), (300, 99), self.wall, margin=0))


class BlindSpotTest(unittest.TestCase):
    def test_body_at_the_aim_point_is_caught_by_distance(self):
        # line_of_sight ignores nothing, but a target sitting exactly on the
        # endpoint is what enemy_near_point covers in the playstyle. Here we
        # pin the primitive: distance to a zero-length segment.
        self.assertAlmostEqual(seg_point_dist((5, 5), (5, 5), (8, 9)), 5.0)


class LineOfSightTest(unittest.TestCase):
    def test_blocked(self):
        walls = [Rect(100, 0, 120, 500)]
        self.assertFalse(line_of_sight((0, 250), (300, 250), walls))

    def test_clear(self):
        walls = [Rect(100, 0, 120, 200)]
        self.assertTrue(line_of_sight((0, 250), (300, 250), walls))

    def test_first_hit_distance(self):
        walls = [Rect(100, 0, 120, 500)]
        dist = first_hit_distance((0, 250), (300, 250), walls)
        self.assertIsNotNone(dist)
        self.assertLess(dist, 120)
        self.assertGreater(dist, 80)

    def test_a_diagonal_wall_is_hit_at_its_exact_entry(self):
        # The old four-pixel walk hit this corner at 140 px instead of the
        # physical 142.835: a wall the aim thought it could shoot past.
        wall = Rect(101, 101, 200, 200)
        entry = segment_rect_entry((0, 0), (300, 300), wall)
        self.assertIsNotNone(entry)
        self.assertAlmostEqual(entry, 101.0 / 300.0, places=6)
        dist = first_hit_distance((0, 0), (300, 300), [wall])
        self.assertAlmostEqual(dist, 101.0 * math.sqrt(2.0), places=4)


class RectTest(unittest.TestCase):
    def test_center_and_inflate(self):
        r = Rect(0, 0, 10, 20)
        self.assertEqual(r.center, (5.0, 10.0))
        self.assertEqual(r.inflated(5).width, 20)
        self.assertTrue(r.contains((5, 5)))

    def test_round_trip(self):
        r = Rect(1, 2, 3, 4)
        self.assertEqual(Rect.from_list(r.as_list()), r)


if __name__ == "__main__":
    unittest.main()
