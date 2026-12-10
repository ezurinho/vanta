"""Eleven real match frames, including the ones the reader misnames.

The frames are saved from live matches.  The screen reader named only one of
them MATCH: seven came back brawler_select/unknown while the HUD was on
screen, and the combat route stayed closed for the whole match.  The state
must come from the HUD evidence (the match clock pill), never from the label
alone.
"""
import os
import unittest

import cv2

from vanta.core.fullauto import ScreenVision
from vanta.core.hud import match_signals

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES = os.path.join(ROOT, "captures", "match11")


class Match11FramesTest(unittest.TestCase):
    def test_the_eleven_frames_are_saved(self):
        names = sorted(name for name in os.listdir(FRAMES)
                       if name.endswith(".png"))
        self.assertEqual(len(names), 11, names)

    def test_every_frame_reads_as_a_match_from_the_hud(self):
        vision = ScreenVision()
        misnamed = 0
        for name in sorted(os.listdir(FRAMES)):
            if not name.endswith(".png"):
                continue
            frame = cv2.imread(os.path.join(FRAMES, name))
            self.assertIsNotNone(frame, name)
            signals = match_signals(frame, frame.shape[1], frame.shape[0])
            self.assertTrue(signals["match"], "%s: %s" % (name, signals))
            self.assertTrue(signals["clock"], "%s: %s" % (name, signals))
            label = vision.read(frame).screen.value
            if label != "match":
                misnamed += 1
        # The test is only meaningful while the reader still misnames them.
        self.assertGreaterEqual(misnamed, 7, "the reader learned the frames")

    def test_a_false_bar_without_the_clock_is_not_a_match(self):
        # The 09:29 capture has no clock pill and a 4 px bright band that the
        # quick path took for a player bar; it opened a row right after the
        # panel closed.
        path = os.path.join(FRAMES, "menus", "false-match-0929.png")
        frame = cv2.imread(path)
        self.assertIsNotNone(frame, path)
        signals = match_signals(frame, frame.shape[1], frame.shape[0])
        self.assertFalse(signals["match"], signals)
        observation = ScreenVision().read(frame)
        # The label alone may still say match; the farm needs the clock in
        # the signals before it opens a row, and this frame carries it false.
        self.assertIn("clock", observation.signals, observation.signals)
        self.assertFalse(observation.signals["clock"], observation.signals)

    def test_the_lobby_and_the_result_panel_are_not_matches(self):
        # lobby-0820.png is the real capture where the old rule armed the
        # prewarm on the brawler lobby: the clock pill alone said "match".
        for name in ("lobby.png", "lobby-0820.png", "result.png"):
            path = os.path.join(FRAMES, "menus", name)
            frame = cv2.imread(path)
            self.assertIsNotNone(frame, name)
            signals = match_signals(frame, frame.shape[1], frame.shape[0])
            self.assertFalse(signals["match"], "%s: %s" % (name, signals))


if __name__ == "__main__":
    unittest.main()
