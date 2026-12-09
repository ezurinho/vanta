"""The select-screen button is measured from pixels, not guessed."""
import unittest

import numpy as np

from vanta.core.pickbutton import find_pick_button


def frame_with(yellow_box, size=(640, 360)):
    frame = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    x, y, width, height = yellow_box
    frame[y:y + height, x:x + width] = (0, 200, 255)
    return frame


class PickButtonTest(unittest.TestCase):
    def test_the_wide_yellow_select_button_is_measured(self):
        frame = frame_with((60, 320, 240, 25))
        button = find_pick_button(frame)
        self.assertIsNotNone(button)
        self.assertEqual(button.pixels, (180, 332))
        self.assertAlmostEqual(button.center[0], 180 / 640, places=4)
        self.assertAlmostEqual(button.center[1], 332 / 360, places=4)
        self.assertEqual(button.box, (60, 320, 240, 25))

    def test_a_small_icon_is_not_a_button(self):
        frame = frame_with((420, 330, 30, 20))
        self.assertIsNone(find_pick_button(frame))

    def test_a_control_above_the_band_is_not_a_button(self):
        frame = frame_with((60, 250, 240, 25))
        self.assertIsNone(find_pick_button(frame))

    def test_a_missing_frame_is_not_a_button(self):
        self.assertIsNone(find_pick_button(None))
        self.assertIsNone(find_pick_button(object()))


if __name__ == "__main__":
    unittest.main()
