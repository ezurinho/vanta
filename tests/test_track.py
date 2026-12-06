"""The track rule both readers share, tested once.

A bar's unfilled part is a dark, blue-led navy strip. The HUD and the scan
used to keep separate copies of the thresholds; these tests pin the rule
itself so a change lands in one place and is checked here.
"""

import unittest

from vanta.core.track import TRACK_TOLERANCE, close_to, track_like


class TrackLikeTest(unittest.TestCase):
    def test_the_measured_track_pixels_are_track(self):
        # BGR (98, 48, 49): the track on a real damaged 1080p frame.
        self.assertTrue(track_like(98, 48, 49))

    def test_the_pink_map_beside_it_is_not(self):
        # BGR (83, 44, 163): red-led, so no run of track can cross the map.
        self.assertFalse(track_like(83, 44, 163))

    def test_an_empty_ammo_slot_is_not(self):
        # BGR (65, 41, 113): dark, but red-led.
        self.assertFalse(track_like(65, 41, 113))

    def test_a_lit_fill_is_not(self):
        self.assertFalse(track_like(53, 227, 72))

    def test_a_bright_pixel_is_not(self):
        self.assertFalse(track_like(250, 250, 250))

    def test_the_rule_is_elementwise_on_arrays(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        blue = np.array([98, 83, 65], dtype=np.int16)
        green = np.array([48, 44, 41], dtype=np.int16)
        red = np.array([49, 163, 113], dtype=np.int16)
        got = track_like(blue, green, red)
        self.assertEqual([bool(v) for v in got], [True, False, False])


class CloseToTest(unittest.TestCase):
    def test_the_same_navy_is_close(self):
        self.assertTrue(close_to(98, 48, 49, (98, 48, 49)))

    def test_a_channel_past_the_tolerance_is_not(self):
        self.assertTrue(close_to(98 + TRACK_TOLERANCE, 48, 49, (98, 48, 49)))
        self.assertFalse(close_to(98 + TRACK_TOLERANCE + 1, 48, 49,
                                  (98, 48, 49)))

    def test_the_rule_is_elementwise_on_arrays(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        blue = np.array([98, 98 + TRACK_TOLERANCE + 1], dtype=np.int16)
        green = np.array([48, 48], dtype=np.int16)
        red = np.array([49, 49], dtype=np.int16)
        got = close_to(blue, green, red, (98, 48, 49))
        self.assertEqual([bool(v) for v in got], [True, False])


if __name__ == "__main__":
    unittest.main()
