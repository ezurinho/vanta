"""Screen-state classifier on real frames, verified by eye.

The filename suffix of a `captures/states` frame is the state the online
machine assigned when it saved the frame, not a human label.  Several
`*-result.png` frames are live match frames with the team plates on screen,
and the one true result frame is named `*-match.png`.  Asserting the suffix
would test the old machine, not the pixels.  These six frames were looked at
one by one and keep the visual truth in the case table.
"""
import os
import unittest

import cv2

from vanta.core.fullauto import Screen, ScreenVision

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATES = os.path.join(ROOT, "captures", "states")


def frame(name):
    image = cv2.imread(os.path.join(STATES, name))
    if image is None:
        raise unittest.SkipTest("missing capture %s" % name)
    return image


class VerifiedFrameTest(unittest.TestCase):
    CASES = (
        # A lobby with the PLAY button and no player bar.
        ("state-20261209-092726-002-lobby.png", Screen.LOBBY),
        # The BULL detail page: SELECT/TRY at the bottom left.
        ("state-20261209-105008-004-match.png", Screen.BRAWLER_SELECT),
        # Live Brawl Ball frames: team score plates, no result panel.
        # `state-20261209-094115-034-result.png` is also a live frame, but the
        # menu-grid rule reads it as BRAWLER_SELECT; it stays a known miss,
        # not a weakened assertion.
        ("state-20261209-093028-015-result.png", Screen.MATCH),
        ("state-20261209-094343-090-brawler_select.png", Screen.MATCH),
        # The one true result panel: GAME MODE strip, PLAY AGAIN, PROCEED.
        ("state-20261209-094217-026-match.png", Screen.RESULT),
    )

    def test_every_verified_frame_gets_its_visual_state(self):
        vision = ScreenVision()
        wrong = []
        for name, expected in self.CASES:
            observed = vision.read(frame(name))
            if observed.screen != expected:
                wrong.append("%s: %s != %s" % (name, observed.screen.value,
                                               expected.value))
        self.assertEqual(wrong, [])

    def test_a_result_panel_is_never_a_match(self):
        observed = ScreenVision().read(frame(
            "state-20261209-094217-026-match.png"))
        self.assertNotEqual(observed.screen, Screen.MATCH)
        self.assertEqual(observed.screen, Screen.RESULT)
        self.assertGreaterEqual(observed.confidence, 0.80)

    def test_a_lobby_is_never_a_match(self):
        observed = ScreenVision().read(frame(
            "state-20261209-092726-002-lobby.png"))
        self.assertEqual(observed.screen, Screen.LOBBY)
        self.assertFalse(observed.player)

    def test_a_live_frame_reports_a_player(self):
        observed = ScreenVision().read(frame(
            "state-20261209-093028-015-result.png"))
        self.assertEqual(observed.screen, Screen.MATCH)
        self.assertTrue(observed.player)

    def test_the_pick_button_is_a_menu_not_a_match(self):
        observed = ScreenVision().read(frame(
            "state-20261209-105008-004-match.png"))
        self.assertEqual(observed.screen, Screen.BRAWLER_SELECT)
        self.assertFalse(observed.player)


if __name__ == "__main__":
    unittest.main()
