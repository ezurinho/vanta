"""A reward popup is not a match.

The daily-wins cards (MYTHIC, RARE, ...) are full-screen art with a white
DAILY WINS ribbon on a black band.  The green RARE card also carries a wide
green run that the fine player pass reads as a bar, and before this rule the
scene reader called that card MATCH: the farm entered a match and the prewarm
ran on the popup.  These tests pin the ribbon rule on the saved live frames
and keep a real match frame on the MATCH side.
"""
from __future__ import annotations

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def frame(relative: str):
    try:
        import cv2
    except ImportError:
        return None
    path = os.path.join(ROOT, relative)
    if not os.path.exists(path):
        return None
    return cv2.imread(path)


class RewardPopupTest(unittest.TestCase):
    def test_daily_wins_popups_are_offers_not_matches(self):
        from vanta.core.fullauto import Screen, ScreenVision

        seen = 0
        for relative in (
                "captures/session-20261210/"
                "state-20261210-044221-001-match.png",
                "logs/live-now.png"):
            image = frame(relative)
            if image is None:
                continue
            seen += 1
            observation = ScreenVision().read(image, bars=[])
            self.assertEqual(observation.screen, Screen.OFFER, relative)
            self.assertTrue(observation.signals.get("daily_wins"), relative)
        if not seen:
            self.skipTest("needs the saved live popup frames")

    def test_a_real_match_frame_still_reads_match(self):
        from vanta.core.fullauto import Screen, ScreenVision

        seen = 0
        for relative in ("logs/act-a.png", "logs/act-b.png"):
            image = frame(relative)
            if image is None:
                continue
            seen += 1
            observation = ScreenVision().read(image, bars=[])
            self.assertEqual(observation.screen, Screen.MATCH, relative)
        if not seen:
            self.skipTest("needs the saved live match frames")


if __name__ == "__main__":
    unittest.main()
