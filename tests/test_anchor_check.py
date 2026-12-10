"""The camera anchor owns the live player; the raw pick is a witness.

Measured on the real frames: the 11 saved match frames give the same bar from
the anchor and from the raw pick (11/11).  The first 60 match-labelled state
frames agree in 41; in 14 the raw pick is a bottom HUD bar the anchor rejects,
and in 5 neither finds a player.  The fine player pass moved some raw picks
away from the anchor, so the floor follows the measured count.
"""
from __future__ import annotations

import glob
import os
import unittest

from vanta.core.hud import locate_player_bar
from vanta.core.live import anchor_choice
from vanta.core.screenvision import Bar, find_bars, pick_player
from vanta.core.vision import Rect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATCH = sorted(glob.glob(os.path.join(ROOT, "captures", "match", "*.png")))
STATES = sorted(glob.glob(os.path.join(ROOT, "captures", "states",
                                       "*-match.png")))[:60]


def candidates(path):
    import cv2

    image = cv2.imread(path)
    if image is None:
        return None
    height, width = image.shape[:2]
    anchor = locate_player_bar(image, width, height)
    raw = pick_player(find_bars(image), width, height)
    return anchor, raw


class AnchorChoiceTest(unittest.TestCase):
    def test_a_different_raw_pick_is_a_disagreement(self):
        anchor = Rect(100, 100, 160, 110)
        raw = Bar(Rect(300, 400, 360, 410), ally=True)
        winner, disagreed = anchor_choice(anchor, raw)
        self.assertIs(winner, anchor)
        self.assertTrue(disagreed)

    def test_the_same_pick_is_not_a_disagreement(self):
        anchor = Rect(100, 100, 160, 110)
        raw = Bar(Rect(103, 101, 163, 111), ally=True)
        winner, disagreed = anchor_choice(anchor, raw)
        self.assertIs(winner, anchor)
        self.assertFalse(disagreed)

    def test_a_raw_pick_without_the_anchor_is_rejected(self):
        raw = Bar(Rect(486, 590, 559, 602), ally=True)
        winner, disagreed = anchor_choice(None, raw)
        self.assertIsNone(winner)
        self.assertTrue(disagreed)


class RealFramesTest(unittest.TestCase):
    def test_every_saved_match_frame_agrees(self):
        if not MATCH:
            self.skipTest("missing match frames")
        agrees = 0
        for path in MATCH:
            pair = candidates(path)
            if pair is None:
                continue
            anchor, raw = pair
            self.assertIsNotNone(anchor, "no anchor player on %s" % path)
            winner, disagreed = anchor_choice(anchor, raw)
            self.assertIs(winner, anchor)
            if not disagreed:
                agrees += 1
        self.assertEqual(agrees, len(MATCH), "the anchor and the raw pick differ")

    def test_the_state_match_sample_never_uses_a_hud_bar(self):
        if not STATES:
            self.skipTest("missing labelled state frames")
        agrees = 0
        rejected = 0
        for path in STATES:
            pair = candidates(path)
            if pair is None:
                continue
            anchor, raw = pair
            winner, _disagreed = anchor_choice(anchor, raw)
            if anchor is None:
                self.assertIsNone(winner, "a raw HUD bar won on %s" % path)
                if raw is not None:
                    rejected += 1
            else:
                self.assertIs(winner, anchor)
                if raw is not None and abs(
                        anchor.center[0] - raw.rect.center[0]) <= 20 and abs(
                        anchor.center[1] - raw.rect.center[1]) <= 20:
                    agrees += 1
        self.assertGreaterEqual(agrees, 40, (agrees, rejected))
