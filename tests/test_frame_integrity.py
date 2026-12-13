"""A frame that cannot be read is reported, not raised.

A capture can come back truncated, with the wrong number of channels, or
greyscale. The HUD readers used to unpack the first three values and raise on
all of those, which stopped the match loop one frame in. These tests pin the
small contract that replaced it: the frame says what is wrong, and a reader
answers with no reading.
"""
from __future__ import annotations

import unittest

import numpy as np

from vanta.core.gate import UNREADABLE
from vanta.core.geometry import Rect
from vanta.core.hud import (
    HUD_FIELDS,
    Frame,
    HudReader,
    _bar_rows_numpy,
    read_hp,
)
from vanta.core.screenvision import find_player_bar


class BadBufferTest(unittest.TestCase):
    def test_a_short_buffer_names_its_problem(self):
        frame = Frame(bytearray(30), 160, 100)

        self.assertEqual(frame.problem, "unexpected buffer size")

    def test_a_short_buffer_does_not_reach_the_numpy_bar_scan(self):
        frame = Frame(bytearray(30), 160, 100)

        self.assertIsNone(_bar_rows_numpy(frame, 10, 90, 20, 140, 40.0, 80.0))

    def test_a_short_buffer_reads_as_unreadable(self):
        hud = HudReader().read(bytearray(30), width=160, height=100, stage="match")

        self.assertEqual(hud.reason, UNREADABLE)
        self.assertEqual(set(hud.confidence), set(HUD_FIELDS))
        self.assertEqual(hud.hp, None)


class FourChannelTest(unittest.TestCase):
    def _rgba(self) -> np.ndarray:
        pixels = np.zeros((100, 160, 4), dtype=np.uint8)
        pixels[:, :, 0] = 70      # blue
        pixels[:, :, 1] = 210     # green
        pixels[:, :, 2] = 40      # red
        pixels[:, :, 3] = 255     # alpha, never a colour
        return pixels

    def test_alpha_is_dropped_at_the_door(self):
        frame = Frame(self._rgba(), 160, 100)

        self.assertIsNone(frame.problem)
        self.assertEqual(frame.channels, 3)
        self.assertEqual(frame.at(10, 10), (70, 210, 40))

    def test_a_four_channel_frame_reads_the_health_bar(self):
        value = read_hp(Frame(self._rgba(), 160, 100), Rect(40, 40, 120, 60))

        self.assertIsNotNone(value)
        self.assertGreater(value, 0.9)


class GreyFrameTest(unittest.TestCase):
    def test_a_greyscale_frame_has_no_player_bar(self):
        grey = np.zeros((120, 160), dtype=np.uint8)

        self.assertIsNone(find_player_bar(grey))


if __name__ == "__main__":
    unittest.main()
