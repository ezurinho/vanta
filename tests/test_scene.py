"""The scene reader: walls, bushes and the objective, on real and drawn frames.

Every threshold in `vanta/scene.py` came from these captures. The two real
frames are the same ones `test_screenvision.py` pins: a 1080p Duo Showdown
`screencap` and the MuMu window capture. The drawn frames carry the ball and
the gems, because no capture of those modes ships with the repository.
"""
import os
import unittest

from vanta.core.geometry import Rect
from vanta.core.scene import SceneDetector, SceneReader, _components, _rects
from vanta.core.screenvision import Bar, find_bars, pick_player
from vanta.core.vision import BUSH, ENEMY, PLAYER, TEAMMATE, WALL, build_world

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUO_CAPTURE = os.path.join(ROOT, "docs", "calibration", "showdown-duo-1080p.webp")
MUMU_CAPTURE = os.path.join(ROOT, "docs", "calibration", "mumu-default.webp")
TITLE_BAR = 28


def _frame(path: str, crop: int = 0):
    """A saved capture as the BGR frame the live route hands the detectors."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return None
    if not os.path.exists(path):
        return None
    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return rgb[crop:, :, ::-1].copy()


def duo_frame():
    return _frame(DUO_CAPTURE)


def mumu_frame():
    return _frame(MUMU_CAPTURE, TITLE_BAR)


def drawn_field(width=640, height=360, ground=(70, 55, 80)):
    """An empty map: one flat floor colour, BGR, no game needed."""
    import numpy as np

    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = ground
    return frame


def block(frame, x1, y1, x2, y2, color):
    frame[int(y1):int(y2), int(x1):int(x2)] = color


def disc(frame, cx, cy, radius, color):
    import numpy as np

    yy, xx = np.mgrid[0:frame.shape[0], 0:frame.shape[1]]
    frame[(xx - cx) ** 2 + (yy - cy) ** 2 <= radius * radius] = color


def drawn_ball(width=640, height=360):
    """A green pitch with the ball on it: white disc, dark pentagon patches."""
    frame = drawn_field(width, height, ground=(60, 110, 70))
    radius = max(6, int(round(width * 0.0375 / 2)))
    disc(frame, width // 2, height // 2, radius, (245, 245, 240))
    patch = max(2, radius // 6)
    for ox, oy in ((-radius // 3, -radius // 4), (radius // 3, -radius // 4),
                   (0, radius // 3)):
        disc(frame, width // 2 + ox, height // 2 + oy, patch, (20, 20, 25))
    return frame


def coverage(rects, width: float, height: float) -> float:
    return sum(rect.width * rect.height for rect in rects) / (width * height)


class RealSushiCaptureTest(unittest.TestCase):
    """A 1080p screencap of a Duo Showdown match: mauve floor, sushi walls."""

    def setUp(self):
        self.frame = duo_frame()
        if self.frame is None:
            self.skipTest("needs numpy + Pillow and docs/calibration/showdown-duo-1080p.webp")
        self.height, self.width = self.frame.shape[:2]
        self.scene = SceneReader().read(
            self.frame, bars=find_bars(self.frame))

    def test_the_floor_is_the_dominant_colour(self):
        # Measured: RGB 131/59/97, i.e. BGR 97/59/131.
        red, green, blue = self.scene.floor[2], self.scene.floor[1], self.scene.floor[0]
        self.assertLess(abs(red - 131), 22, self.scene.floor)
        self.assertLess(abs(green - 59), 22, self.scene.floor)
        self.assertLess(abs(blue - 97), 22, self.scene.floor)

    def test_the_hedges_are_bushes_and_the_sushi_is_stone(self):
        self.assertGreaterEqual(len(self.scene.bushes), 20, self.scene.describe())
        self.assertGreaterEqual(len(self.scene.walls), 20, self.scene.describe())
        self.assertGreater(coverage(self.scene.bushes, self.width, self.height), 0.08)
        self.assertGreater(coverage(self.scene.walls, self.width, self.height), 0.05)
        # The hedge at 52%/17% is drawn leaves; the sushi cluster at 16%/55%
        # is a full roll, and a roll is a wall.
        self.assertTrue(self.scene.is_bush((0.52 * self.width, 0.17 * self.height)))
        self.assertTrue(any(rect.contains((0.16 * self.width, 0.55 * self.height))
                            for rect in self.scene.walls))
        # Open floor is neither.
        floor = (0.30 * self.width, 0.30 * self.height)
        self.assertFalse(self.scene.is_bush(floor))
        self.assertFalse(any(rect.contains(floor) for rect in self.scene.walls))

    def test_the_player_is_not_standing_in_cover(self):
        # The ring under a brawler is drawn in the team colour, which is the
        # exact green a bush is made of. Left in, the brain would believe it
        # is hidden for the whole match.
        player = pick_player(find_bars(self.frame), self.width, self.height)
        self.assertIsNotNone(player)
        centre = player.body.center
        self.assertFalse(self.scene.is_bush(centre))
        self.assertFalse(any(rect.contains(centre) for rect in self.scene.walls))

    def test_the_frame_does_not_invent_an_objective(self):
        reader = SceneReader()
        bars = find_bars(self.frame)
        # A Brawl Ball read of this frame must reject the white sushi rice:
        # it has no dark pentagons and it is not a sphere.
        self.assertIsNone(reader.read(self.frame, bars=bars, objective="ball").ball)
        # The magenta pink of the map is decoration, not a gem.
        self.assertEqual(reader.read(self.frame, bars=bars, objective="gems").gems, [])


class RealMumuCaptureTest(unittest.TestCase):
    """The window capture: teal coral and grey stone, a different palette."""

    def setUp(self):
        self.frame = mumu_frame()
        if self.frame is None:
            self.skipTest("needs numpy + Pillow and docs/calibration/mumu-default.webp")
        self.height, self.width = self.frame.shape[:2]
        self.scene = SceneReader().read(
            self.frame, bars=find_bars(self.frame))

    def test_the_coral_is_a_bush_even_though_it_is_teal(self):
        self.assertTrue(self.scene.is_bush((0.29 * self.width, 0.85 * self.height)))
        self.assertGreaterEqual(len(self.scene.bushes), 15, self.scene.describe())

    def test_the_stone_structures_are_walls(self):
        self.assertGreaterEqual(len(self.scene.walls), 10, self.scene.describe())
        self.assertTrue(any(rect.contains((0.86 * self.width, 0.10 * self.height))
                            for rect in self.scene.walls))

    def test_the_player_is_not_standing_in_cover(self):
        player = pick_player(find_bars(self.frame), self.width, self.height)
        self.assertIsNotNone(player)
        self.assertFalse(self.scene.is_bush(player.body.center))

    def test_the_pink_fence_is_not_a_gem(self):
        scene = SceneReader().read(
            self.frame, bars=find_bars(self.frame), objective="gems")
        self.assertEqual(scene.gems, [], scene.describe())


class DrawnObjectiveTest(unittest.TestCase):
    def setUp(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy")

    def test_a_drawn_ball_is_found_and_is_not_a_wall(self):
        frame = drawn_ball()
        scene = SceneReader().read(frame, objective="ball")
        self.assertIsNotNone(scene.ball, scene.describe())
        x, y = scene.ball
        self.assertLess(abs(x - 320), 10, scene.ball)
        self.assertLess(abs(y - 180), 10, scene.ball)
        # The ball is the brightest thing on the pitch; the map must not also
        # call it a wall, or the brain would path around what it must carry.
        self.assertFalse(any(rect.contains((x, y)) for rect in scene.walls),
                         scene.describe())

    def test_a_drawn_set_of_gems_is_found(self):
        frame = drawn_field()
        spots = ((150, 200), (320, 260), (500, 140))
        for gx, gy in spots:
            for dy in range(-5, 6):
                for dx in range(-5, 6):
                    if abs(dx) + abs(dy) <= 5:
                        frame[gy + dy, gx + dx] = (200, 40, 190)
        scene = SceneReader().read(frame, objective="gems")
        self.assertEqual(len(scene.gems), 3, scene.describe())
        for (gx, gy), rect in zip(spots, scene.gems, strict=False):
            self.assertLess(abs(rect.center[0] - gx), 8, rect)
            self.assertLess(abs(rect.center[1] - gy), 8, rect)

    def test_a_green_pitch_reports_no_invented_bushes(self):
        # On a Brawl Ball pitch the floor is green: the colour rule cannot
        # separate grass from bush, so the honest answer is none, not all.
        scene = SceneReader().read(drawn_ball())
        self.assertEqual(scene.bushes, [], scene.describe())


class DrawnMapTest(unittest.TestCase):
    def setUp(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy")

    def test_a_bright_brawler_is_a_wall_only_without_its_bar(self):
        frame = drawn_field()
        block(frame, 300, 150, 340, 190, (250, 250, 250))
        without = SceneReader().read(frame)
        self.assertTrue(any(rect.contains((320, 170)) for rect in without.walls))
        bar = Bar(Rect(300, 132, 340, 140), ally=True)
        with_bar = SceneReader().read(frame, bars=[bar])
        self.assertFalse(any(rect.contains((320, 170)) for rect in with_bar.walls))

    def test_the_same_map_at_two_scales_reads_the_same(self):
        import numpy as np

        small = drawn_field(640, 360)
        block(small, 60, 40, 180, 140, (170, 170, 180))      # stone wall
        block(small, 380, 60, 560, 160, (70, 170, 90))       # hedge
        large = np.repeat(np.repeat(small, 2, axis=0), 2, axis=1)
        one = SceneReader().read(small)
        two = SceneReader().read(large)
        self.assertAlmostEqual(
            coverage(one.walls, 640, 360),
            coverage(two.walls, 1280, 720), delta=0.05)
        self.assertAlmostEqual(
            coverage(one.bushes, 640, 360),
            coverage(two.bushes, 1280, 720), delta=0.05)

    def test_a_reused_reader_refreshes_the_floor_by_default(self):
        import numpy as np

        first = np.full((108, 192, 3), (30, 24, 40), dtype=np.uint8)
        second = np.full((108, 192, 3), (80, 170, 90), dtype=np.uint8)
        reader = SceneReader()
        one = reader.read(first)
        two = reader.read(second)
        self.assertNotEqual(one.floor, two.floor)
        cached = reader.read(second, reuse_floor=True)
        self.assertEqual(cached.floor, two.floor)


class MergeTest(unittest.TestCase):
    """The grid-to-rectangles step: exact boxes, no L-shaped bounding boxes."""

    def test_one_block_is_one_rectangle(self):
        import numpy as np

        kinds = np.zeros((10, 10), dtype=np.uint8)
        kinds[2:5, 3:7] = 2
        rects = _rects(kinds, 2, cell=10, step=2)
        self.assertEqual(len(rects), 1)
        self.assertEqual(rects[0], Rect(60, 40, 140, 100))

    def test_a_corner_is_two_rectangles_and_not_a_blocked_field(self):
        import numpy as np

        kinds = np.zeros((10, 10), dtype=np.uint8)
        kinds[2:5, 3:7] = 1
        kinds[5:8, 3:5] = 1
        rects = _rects(kinds, 1, cell=10, step=1)
        self.assertEqual(len(rects), 2, rects)
        # The open ground right of the leg is not inside any rectangle.
        self.assertFalse(any(rect.contains((60, 65)) for rect in rects))

    def test_one_cell_is_noise_and_a_pair_is_a_bush(self):
        lone = [[False, True, False], [False, False, False], [False, False, False]]
        pair = [[False, True, False], [False, True, False], [False, False, False]]
        self.assertEqual(_components(lone, 2), [])
        self.assertEqual(len(_components(pair, 2)), 1)


class DetectorTest(unittest.TestCase):
    def setUp(self):
        self.frame = duo_frame()
        if self.frame is None:
            self.skipTest("needs numpy + Pillow and docs/calibration/showdown-duo-1080p.webp")

    def test_the_live_detector_answers_bodies_and_scene_together(self):
        height, width = self.frame.shape[:2]
        detector = SceneDetector(width, height)
        detections = detector.detect(self.frame)
        classes = {det.cls for det in detections}
        self.assertTrue({PLAYER, WALL, BUSH} <= classes, classes)
        self.assertTrue({TEAMMATE, ENEMY} & classes, classes)
        self.assertGreater(detector.ids, 0)
        self.assertIsNotNone(detector.scene)
        world = build_world(detections, width, height)
        self.assertTrue(world.walls, "the brain gets the walls")
        self.assertTrue(world.bushes, "the brain gets the cover")
        self.assertIsNotNone(world.player)

    def test_the_objective_is_chosen_by_the_mode(self):
        from vanta.core.live import objective_for

        self.assertEqual(objective_for("brawl_ball"), "ball")
        self.assertEqual(objective_for("gem_grab"), "gems")
        self.assertIsNone(objective_for("bounty"))
        self.assertIsNone(objective_for("heist"))


if __name__ == "__main__":
    unittest.main()
