"""The live player bar: HP from real match frames, and a missing bar is unknown."""
import glob
import os
import unittest

import cv2
import numpy as np

from vanta.core.hud import HudReader, locate_player_bar

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
MATCH = sorted(glob.glob(os.path.join(ROOT, "captures", "match", "*.png")))


class RealMatchHpTest(unittest.TestCase):
    def test_every_saved_match_frame_reads_hp_without_a_player_box(self):
        self.assertGreaterEqual(len(MATCH), 5, "real match frames are required")
        for path in MATCH:
            frame = cv2.imread(path)
            self.assertIsNotNone(frame, path)
            hud = HudReader().read(frame, None, width=1280, height=720,
                                   stage="match")
            self.assertIsNotNone(hud.hp, path)
            self.assertGreaterEqual(hud.hp, 0.0, path)
            self.assertLessEqual(hud.hp, 1.0, path)

    def test_the_bar_is_near_the_camera_anchor(self):
        frame = cv2.imread(MATCH[0])
        box = locate_player_bar(frame, 1280, 720)
        self.assertIsNotNone(box)
        self.assertLessEqual(abs(box.center[0] - 640), 128)
        self.assertLessEqual(abs(box.center[1] - 720 * 0.41), 720 * 0.12)

    def test_a_lobby_bar_is_not_the_player_bar(self):
        lobby_frames = sorted(glob.glob(os.path.join(ROOT, "captures", "states", "*-lobby.png")))
        if not lobby_frames:
            self.skipTest("missing a real lobby frame")
        lobby = sorted(glob.glob(os.path.join(
            ROOT, "captures", "states", "*lobby*.png")))
        self.assertTrue(lobby)
        frame = cv2.imread(lobby[0])
        self.assertIsNone(locate_player_bar(frame, 1280, 720))
        hud = HudReader().read(frame, None, stage=None)
        self.assertIsNone(hud.hp)

    def test_a_blank_frame_stays_unknown(self):
        frame = np.zeros((720, 1280, 3), np.uint8)
        self.assertIsNone(locate_player_bar(frame, 1280, 720))
        hud = HudReader().read(frame, None, stage="match")
        self.assertIsNone(hud.hp)


if __name__ == "__main__":
    unittest.main()
