"""The match proof's shape anchors, on frames this file builds itself.

The gate reads two positive anchors, and either one proves: the dark clock
pill at the top centre, or the player's bar with its three-slot ammo strip
under it.  The strip is not a colour threshold: three near-equal runs,
centred on the bar, in the game's orange ammo colour, and a few rows tall.
These tests pin the shape and the wiring, so a future edit cannot make a
green card bar or a two-slot strip prove a live match, and cannot make the
proof need the bar or the attack ring again.
"""
import unittest
from unittest import mock

import numpy as np

from vanta.core.geometry import Rect
from vanta.core.hud import Frame, bar_pips, match_signals

WIDTH, HEIGHT = 1280, 720
BAR = Rect(613.0, 295.0, 666.0, 303.0)
ORANGE = (30, 130, 235)          # BGR: the game's ammo pip
GREEN = (30, 190, 60)


def blank():
    return np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)


def strip(colors, slots=3, rows=7, width=20, gap=3):
    """A synthetic ammo strip under `BAR`; `colors` is one BGR colour."""
    image = blank()
    centre = (BAR.x1 + BAR.x2) / 2.0
    span = slots * width + (slots - 1) * gap
    left = int(centre - span / 2.0)
    top = int(BAR.y2) + 4
    for index in range(slots):
        x1 = left + index * (width + gap)
        image[top:top + rows, x1:x1 + width] = colors
    return image


def empty_strip(rows=8):
    """Three dark slots separated by darker gaps, as an empty magazine."""
    image = blank()
    cx = (BAR.x1 + BAR.x2) / 2.0
    half = max(20.0, (BAR.x2 - BAR.x1) * 0.80)
    x1, x2 = int(cx - half), int(cx + half)
    slot = (x2 - x1) / 3.0
    top = int(BAR.y2) + 6
    for row in range(top, top + rows):
        for index in range(3):
            a = x1 + int(index * slot) + 2
            b = x1 + int((index + 1) * slot) - 2
            image[row, a:b] = (60, 60, 70)
        for index in range(2):
            gap_at = x1 + int((index + 1) * slot)
            image[row, gap_at - 1:gap_at + 2] = (20, 20, 20)
    return image


class StripShapeTest(unittest.TestCase):
    def test_three_orange_pips_under_the_bar_are_the_strip(self):
        frame = Frame(strip(ORANGE), WIDTH, HEIGHT)
        self.assertEqual(bar_pips(frame, BAR), "lit")

    def test_the_strip_needs_the_bar(self):
        frame = Frame(strip(ORANGE), WIDTH, HEIGHT)
        self.assertEqual(bar_pips(frame, None), "")

    def test_three_green_runs_are_not_ammo(self):
        # A collection card's green bar passes the brightness test and must
        # not become match evidence.
        frame = Frame(strip(GREEN), WIDTH, HEIGHT)
        self.assertEqual(bar_pips(frame, BAR), "")

    def test_two_slots_are_not_the_strip(self):
        frame = Frame(strip(ORANGE, slots=2), WIDTH, HEIGHT)
        self.assertEqual(bar_pips(frame, BAR), "")

    def test_the_strip_needs_three_rows(self):
        frame = Frame(strip(ORANGE, rows=2), WIDTH, HEIGHT)
        self.assertEqual(bar_pips(frame, BAR), "")

    def test_three_dark_slots_are_an_empty_magazine(self):
        frame = Frame(empty_strip(), WIDTH, HEIGHT)
        self.assertEqual(bar_pips(frame, BAR), "empty")


class ProofWiringTest(unittest.TestCase):
    def signals(self, pips, clock):
        with mock.patch("vanta.core.hud.locate_player_bar", return_value=BAR), \
                mock.patch("vanta.core.hud.clock_visible", return_value=clock), \
                mock.patch("vanta.core.hud.bar_pips", return_value=pips):
            return match_signals(blank(), WIDTH, HEIGHT)

    def test_the_ammo_strip_proves_a_match_without_the_clock(self):
        signals = self.signals("lit", False)
        self.assertTrue(signals["proven"])
        self.assertEqual(signals["gate_reason"], "pips")
        # The clock keeps its own meaning: `match` is still the pill alone.
        self.assertFalse(signals["match"])

    def test_an_empty_magazine_still_proves_the_bar_is_live(self):
        signals = self.signals("empty", False)
        self.assertTrue(signals["proven"])
        self.assertEqual(signals["gate_reason"], "pips")

    def test_the_clock_proves_even_without_pips(self):
        signals = self.signals("", True)
        self.assertTrue(signals["proven"])
        self.assertEqual(signals["gate_reason"], "clock")

    def test_the_clock_proves_without_the_bar(self):
        with mock.patch("vanta.core.hud.locate_player_bar", return_value=None), \
                mock.patch("vanta.core.hud.clock_visible", return_value=True), \
                mock.patch("vanta.core.hud.bar_pips", return_value=""):
            signals = match_signals(blank(), WIDTH, HEIGHT)
        self.assertTrue(signals["proven"])
        self.assertEqual(signals["gate_reason"], "clock")

    def test_a_bar_alone_does_not_prove(self):
        signals = self.signals("", False)
        self.assertFalse(signals["proven"])
        self.assertEqual(signals["gate_reason"], "bar_only")

    def test_no_hud_at_all_does_not_prove(self):
        with mock.patch("vanta.core.hud.locate_player_bar", return_value=None), \
                mock.patch("vanta.core.hud.clock_visible", return_value=False), \
                mock.patch("vanta.core.hud.bar_pips", return_value=""):
            signals = match_signals(blank(), WIDTH, HEIGHT)
        self.assertFalse(signals["proven"])
        self.assertFalse(signals["match"])
        self.assertEqual(signals["gate_reason"], "no_hud")

    def test_the_attack_ring_is_not_required(self):
        # A black frame has no lit attack ring; the old rule would refuse it.
        # The two shape anchors must carry the proof on their own.
        signals = self.signals("lit", False)
        self.assertFalse(signals["attack"])
        self.assertTrue(signals["proven"])


if __name__ == "__main__":
    unittest.main()
