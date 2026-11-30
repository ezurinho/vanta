import unittest

from brawl_wraith.geometry import Rect
from brawl_wraith.vision import Detection, build_world, iou, nms


class NmsTest(unittest.TestCase):
    def test_overlapping_boxes_collapse(self):
        dets = [
            Detection("enemy", Rect(0, 0, 100, 100), 0.9),
            Detection("enemy", Rect(5, 5, 105, 105), 0.8),
            Detection("enemy", Rect(400, 400, 500, 500), 0.7),
        ]
        kept = nms(dets, 0.45)
        self.assertEqual(len(kept), 2)
        self.assertEqual(kept[0].score, 0.9)

    def test_different_classes_never_merge(self):
        dets = [Detection("enemy", Rect(0, 0, 100, 100), 0.9),
                Detection("teammate", Rect(0, 0, 100, 100), 0.8)]
        self.assertEqual(len(nms(dets)), 2)

    def test_iou_bounds(self):
        a = Rect(0, 0, 10, 10)
        self.assertAlmostEqual(iou(a, a), 1.0)
        self.assertEqual(iou(a, Rect(20, 20, 30, 30)), 0.0)


class WorldBuildTest(unittest.TestCase):
    def test_assembles_the_world(self):
        dets = [
            Detection("player", Rect(100, 100, 180, 180), 0.9),
            Detection("enemy", Rect(400, 100, 480, 180), 0.9),
            Detection("teammate", Rect(100, 400, 180, 480), 0.9),
            Detection("wall", Rect(0, 0, 60, 720), 0.9),
            Detection("ball", Rect(300, 300, 320, 320), 0.9),
        ]
        w = build_world(dets, 1280, 720)
        self.assertEqual(w.player.center, (140.0, 140.0))
        self.assertEqual(len(w.enemies), 1)
        self.assertEqual(len(w.teammates), 1)
        self.assertEqual(len(w.walls), 1)
        self.assertEqual(w.ball, (310.0, 310.0))
        self.assertAlmostEqual(w.tile_px, 36.0)

    def test_two_players_keeps_the_best(self):
        dets = [Detection("player", Rect(0, 0, 10, 10), 0.5),
                Detection("player", Rect(100, 100, 200, 200), 0.9)]
        w = build_world(dets, 1280, 720)
        self.assertEqual(w.player.x1, 100)


if __name__ == "__main__":
    unittest.main()
