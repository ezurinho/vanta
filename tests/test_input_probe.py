"""The probe's frame point must be the point adb input takes."""
import unittest

from scripts.live_input_probe import input_point


class InputPointTest(unittest.TestCase):
    def test_a_landscape_frame_is_identity(self):
        self.assertEqual(input_point(1113, 648, (1280, 720), (1280, 720)),
                         (1113, 648))

    def test_a_portrait_frame_is_identity(self):
        self.assertEqual(input_point(200, 560, (720, 1280), (720, 1280)),
                         (200, 560))

    def test_a_landscape_frame_on_a_portrait_panel_is_identity(self):
        # MuMu: the panel is 720x1280, the rotated display (and the input
        # space) is 1280x720. The frame pixel is already the input point.
        self.assertEqual(input_point(1113, 648, (1280, 720), (720, 1280)),
                         (1113, 648))

    def test_a_scaled_frame_scales_to_the_display(self):
        self.assertEqual(input_point(320, 180, (640, 360), (1280, 720)),
                         (640, 360))

    def test_a_point_outside_the_frame_is_refused(self):
        with self.assertRaises(ValueError):
            input_point(1280, 10, (1280, 720), (1280, 720))
        with self.assertRaises(ValueError):
            input_point(-1, 10, (1280, 720), (1280, 720))

    def test_a_portrait_frame_on_a_landscape_display_is_refused(self):
        with self.assertRaises(ValueError):
            input_point(10, 10, (720, 1280), (1280, 720))


if __name__ == "__main__":
    unittest.main()
