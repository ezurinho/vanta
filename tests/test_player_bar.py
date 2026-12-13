"""The player's bar on the real HUD, not the green HUD buttons.

The generic half-scale scan found the player's bar on the saved Hot Zone
frames but missed it on a live Showdown frame: the thin bar became two rows
at half scale and fell below its floor, while the bottom joystick and super
buttons still matched.  `find_player_bar` reads full rows in the camera band
and uses position and shape, not colour alone.  These tests pin the counts on
every real capture in the repository.
"""
from __future__ import annotations

import glob
import os
import unittest

from vanta.core.hud import locate_player_bar, match_signals
from vanta.core.screenvision import find_player_bar

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATCH_FRAMES = sorted(glob.glob(os.path.join(ROOT, "captures", "match",
                                             "*.png")))
NEGATIVES = [
    os.path.join(ROOT, "captures", "reward", "coins-200.png"),
    os.path.join(ROOT, "captures", "reward", "daily-wins.png"),
    os.path.join(ROOT, "captures", "live-hud", "probe.png"),
    os.path.join(ROOT, "captures", "live-hud", "burst-25.png"),
    os.path.join(ROOT, "captures", "live-hud", "burst-60.png"),
]
NEGATIVES += sorted(glob.glob(os.path.join(
    ROOT, "captures", "states", "*-lobby.png")))[:2]
NEGATIVES += sorted(glob.glob(os.path.join(
    ROOT, "captures", "states", "*-brawler_select.png")))[:2]
NEGATIVES += sorted(glob.glob(os.path.join(
    ROOT, "captures", "states", "*-092757-009-offer.png")))
# The one known menu false: a brawler card's bar at the frame centre.  It is
# a menu, so the live stage rejects it by node before any proof is used; the
# test below pins that it never proves a match by itself.
KNOWN_OFFER = os.path.join(ROOT, "captures", "states",
                           "state-20261209-093021-007-offer.png")


def _image(path):
    import cv2

    return cv2.imread(path)


class PlayerBarTest(unittest.TestCase):
    def test_every_saved_match_frame_has_the_player_bar(self):
        if len(MATCH_FRAMES) < 11:
            self.skipTest("missing the saved match frames")
        hits = 0
        for path in MATCH_FRAMES:
            image = _image(path)
            if image is None:
                self.fail("cannot read %s" % path)
            height, width = image.shape[:2]
            bar = locate_player_bar(image, width, height)
            self.assertIsNotNone(bar, "no player bar on %s" % path)
            centre_x = bar.center[0] / width
            centre_y = bar.center[1] / height
            self.assertLess(abs(centre_x - 0.5), 0.12, path)
            self.assertLess(abs(centre_y - 0.41), 0.25, path)
            self.assertGreater(bar.width / bar.height, 4.0, path)
            hits += 1
        self.assertEqual(hits, len(MATCH_FRAMES))

    def test_the_low_player_live_frame_is_the_player(self):
        path = os.path.join(ROOT, "captures", "match",
                            "042-live-low-player.png")
        if not os.path.exists(path):
            self.skipTest("missing the live low-player frame")
        image = _image(path)
        height, width = image.shape[:2]
        bar = locate_player_bar(image, width, height)
        self.assertIsNotNone(bar)
        # The full-resolution pass reads the lit fill; the generic scan reads
        # the track.  Both are the same bar, within a few pixels.
        self.assertAlmostEqual(bar.center[0], 536, delta=20)
        self.assertAlmostEqual(bar.center[1], 404, delta=20)

    def test_the_buttons_and_the_menus_are_not_the_player(self):
        checked = 0
        for path in NEGATIVES:
            if not os.path.exists(path):
                continue
            image = _image(path)
            if image is None:
                continue
            height, width = image.shape[:2]
            self.assertIsNone(locate_player_bar(image, width, height), path)
            checked += 1
        self.assertGreaterEqual(checked, 5)

    def test_the_known_offer_card_false_never_proves_a_match(self):
        if not os.path.exists(KNOWN_OFFER):
            self.skipTest("missing the known offer capture")
        image = _image(KNOWN_OFFER)
        height, width = image.shape[:2]
        signals = match_signals(image, width, height)
        self.assertFalse(signals["proven"],
                         "a menu card must not prove a live match")


class HighResolutionTest(unittest.TestCase):
    """The thin-bar pass reads the same shape at any window size."""

    def test_a_1440p_player_bar_is_found(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        frame = np.zeros((1440, 2560, 3), dtype=np.uint8)
        frame[:] = (30, 24, 40)
        # A bar is about 0.09 of the height: 130 px at 1440p, at the camera
        # anchor. The old flat 110 px ceiling dropped it.
        frame[566:574, 1215:1345] = (40, 200, 60)
        bar = find_player_bar(frame)
        self.assertIsNotNone(bar, "a 130 px bar is a 1440p player bar")
        self.assertAlmostEqual(bar.rect.width, 130, delta=2)
        self.assertAlmostEqual(bar.rect.height, 8, delta=1)
