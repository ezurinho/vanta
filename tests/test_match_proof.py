"""The match proof: own bar + clock pill + lit attack ring, and the stage."""
import glob
import os
import unittest

import cv2

from vanta.core.hud import DEFAULT_LAYOUT, Frame, clock_visible, match_signals
from vanta.core.stage import Stage, StageManager

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
MATCH = sorted(glob.glob(os.path.join(ROOT, "captures", "match", "*.png")))
STATES = os.path.join(ROOT, "captures", "states")
MENU_LABELS = ("lobby", "brawler_select", "offer", "loading", "disconnect",
               "matchmaking")


def menu_frames():
    frames = []
    for label in MENU_LABELS:
        frames.extend(sorted(glob.glob(os.path.join(
            STATES, "*-%s.png" % label)))[:3])
    return frames


class RealFrameProofTest(unittest.TestCase):
    def test_every_real_match_frame_proves(self):
        self.assertGreaterEqual(len(MATCH), 5, "real match frames are required")
        for path in MATCH:
            frame = cv2.imread(path)
            self.assertIsNotNone(frame, path)
            height, width = frame.shape[:2]
            signals = match_signals(frame, width, height)
            self.assertTrue(signals["bar"] is not None, path)
            self.assertTrue(signals["clock"], path)
            self.assertTrue(signals["attack"], path)
            self.assertTrue(signals["proven"], path)

    def test_no_menu_frame_proves(self):
        if len(menu_frames()) < 10:
            self.skipTest("missing the real menu frames")
        frames = menu_frames()
        self.assertGreaterEqual(len(frames), 10)
        for path in frames:
            frame = cv2.imread(path)
            if frame is None:
                continue
            height, width = frame.shape[:2]
            signals = match_signals(frame, width, height)
            self.assertFalse(signals["proven"], path)

    def test_the_clock_pill_is_on_match_and_off_a_lobby(self):
        lobbies = sorted(glob.glob(os.path.join(STATES, "*-lobby.png")))
        if not lobbies:
            self.skipTest("missing a real lobby frame")
        frame = cv2.imread(MATCH[0])
        height, width = frame.shape[:2]
        self.assertTrue(clock_visible(Frame(frame, width, height),
                                      DEFAULT_LAYOUT.clock))
        lobby = lobbies[0]
        frame = cv2.imread(lobby)
        height, width = frame.shape[:2]
        self.assertFalse(clock_visible(Frame(frame, width, height),
                                       DEFAULT_LAYOUT.clock))


class StageNeedsProofTest(unittest.TestCase):
    def test_a_player_detector_hit_without_proof_is_unknown(self):
        manager = StageManager()
        self.assertEqual(manager.observe(True, match_seen=False),
                         Stage.UNKNOWN)

    def test_the_proof_is_what_makes_a_match(self):
        manager = StageManager()
        self.assertEqual(manager.observe(True, match_seen=True), Stage.MATCH)

    def test_a_named_lobby_wins_without_a_proof(self):
        manager = StageManager()
        self.assertEqual(manager.observe(True, lobby_seen=True,
                                         match_seen=False), Stage.LOBBY)

    def test_a_lobby_with_no_proof_and_no_lobby_flag_is_unknown(self):
        manager = StageManager()
        self.assertEqual(manager.observe(False, match_seen=False),
                         Stage.UNKNOWN)
        self.assertEqual(manager.observe(False, match_seen=False),
                         Stage.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
