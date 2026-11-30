import unittest

from brawl_wraith.geometry import Rect
from brawl_wraith.nav import astar, is_path_blocked, path_length_tiles
from brawl_wraith.world import World


def make_world(walls=()):
    w = World(width=1280, height=720)
    w.walls = [Rect(*wall) for wall in walls]
    return w


class AstarTest(unittest.TestCase):
    def test_straight_line_is_shortest(self):
        w = make_world()
        path = astar(w, (100, 360), (300, 360))
        self.assertIsNotNone(path)
        straight = path_length_tiles(w, (100, 360), (300, 360))
        # A grid path is quantised to tile centres: within one tile is straight.
        self.assertLessEqual(straight, 200 / w.tile_px + 1.0)

    def test_detour_is_longer_than_straight(self):
        # A wall right between the two points: the walk must go around it.
        w = make_world([(180, 100, 220, 500)])
        straight = 200 / w.tile_px
        walked = path_length_tiles(w, (100, 300), (300, 300))
        self.assertIsNotNone(walked)
        self.assertGreater(walked, straight + 1.0)

    def test_impossible_is_none(self):
        # Boxed in completely.
        w = make_world([
            (100, 100, 300, 140), (100, 260, 300, 300),
            (100, 100, 140, 300), (260, 100, 300, 300),
        ])
        self.assertIsNone(astar(w, (120, 120), (600, 360)))

    def test_goal_inside_wall_snaps_out(self):
        w = make_world([(400, 340, 440, 380)])
        self.assertIsNotNone(astar(w, (100, 360), (420, 360)))


class BlockedTest(unittest.TestCase):
    def test_wall_ahead_blocks(self):
        w = make_world([(200, 300, 260, 420)])
        self.assertTrue(is_path_blocked(w, [150, 340, 190, 380], (1, 0)))
        self.assertFalse(is_path_blocked(w, [150, 340, 190, 380], (-1, 0)))

    def test_string_direction(self):
        w = make_world([(200, 300, 260, 420)])
        self.assertTrue(is_path_blocked(w, [150, 340, 190, 380], "right"))


if __name__ == "__main__":
    unittest.main()
