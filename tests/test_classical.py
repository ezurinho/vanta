"""The provisional HSV fallback, exercised on synthetic frames only."""
import unittest

from vanta.core.projectiles import ClassicalConfig


class ClassicalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import cv2
            import numpy as np
        except ImportError as error:
            raise unittest.SkipTest(
                "opencv-python and numpy are needed: %s" % error) from None
        cls.cv2 = cv2
        cls.np = np

    def detector(self, **changes):
        from vanta.core.classical import ClassicalProjectileDetector

        values = dict(min_radius=0.005, max_radius=0.050, min_speed=0.010,
                      circularity=0.30)
        values.update(changes)
        return ClassicalProjectileDetector(ClassicalConfig(**values))

    def frame(self):
        return self.np.zeros((240, 320, 3), dtype=self.np.uint8)

    def test_a_saturated_projectile_is_found(self):
        frame = self.frame()
        self.cv2.circle(frame, (100, 120), 6, (0, 0, 255), -1)
        found = self.detector().detect(frame, now=0.0)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].cls, "projectile")

    def test_a_moving_projectile_survives_the_speed_gate(self):
        detector = self.detector()
        first = self.frame()
        second = self.frame()
        self.cv2.circle(first, (100, 120), 6, (0, 0, 255), -1)
        self.cv2.circle(second, (130, 120), 6, (0, 0, 255), -1)
        self.assertEqual(len(detector.detect(first, now=0.0)), 1)
        self.assertEqual(len(detector.detect(second, now=0.05)), 1)

    def test_a_duplicate_static_frame_is_not_a_new_shell(self):
        detector = self.detector()
        frame = self.frame()
        self.cv2.circle(frame, (100, 120), 6, (0, 0, 255), -1)
        self.assertEqual(len(detector.detect(frame, now=0.0)), 1)
        self.assertEqual(detector.detect(frame, now=0.05), [])

    def test_a_ragged_blob_needs_a_second_frame(self):
        detector = self.detector()
        first = self.frame()
        second = self.frame()
        # A square passes the shape gates (circularity 0.79, fill 0.64) but
        # is not a clean disc, so one sighting is not enough.
        self.cv2.rectangle(first, (94, 114), (106, 126), (0, 0, 255), -1)
        self.cv2.rectangle(second, (114, 114), (126, 126), (0, 0, 255), -1)
        self.assertEqual(detector.detect(first, now=0.0), [])
        self.assertEqual(len(detector.detect(second, now=0.05)), 1)

    def test_a_tiny_blob_is_rejected(self):
        frame = self.frame()
        self.cv2.circle(frame, (100, 120), 1, (0, 0, 255), -1)
        self.assertEqual(self.detector().detect(frame, now=0.0), [])

    def test_a_huge_blob_is_rejected(self):
        frame = self.frame()
        self.cv2.circle(frame, (160, 120), 40, (0, 0, 255), -1)
        self.assertEqual(self.detector().detect(frame, now=0.0), [])

    def test_a_teleport_is_rejected(self):
        detector = self.detector()
        first = self.frame()
        second = self.frame()
        self.cv2.circle(first, (100, 120), 6, (0, 0, 255), -1)
        self.cv2.circle(second, (125, 120), 6, (0, 0, 255), -1)
        self.assertEqual(len(detector.detect(first, now=0.0)), 1)
        # 25 px in 10 ms is 10.4 frame-heights per second: a cut, not a shell.
        self.assertEqual(detector.detect(second, now=0.01), [])

    def test_a_painted_disc_that_does_not_change_pixels_is_rejected(self):
        detector = self.detector()
        first = self.frame()
        second = self.frame()
        # The same barrel-top disc at a neighbour's position: the nearest
        # match shows speed, but the pixels there did not change.
        self.cv2.circle(first, (100, 120), 6, (0, 0, 255), -1)
        self.cv2.circle(first, (140, 120), 6, (0, 0, 200), -1)
        self.cv2.circle(second, (100, 120), 6, (0, 0, 255), -1)
        self.cv2.circle(second, (140, 120), 6, (0, 0, 200), -1)
        detector.detect(first, now=0.0)
        self.assertEqual(detector.detect(second, now=0.01), [])

    def test_a_white_ball_with_a_dark_patch_is_found(self):
        frame = self.frame()
        self.cv2.circle(frame, (200, 120), 6, (255, 255, 255), -1)
        self.cv2.circle(frame, (200, 120), 2, (0, 0, 0), -1)
        found = self.detector().detect(frame, now=0.0)
        self.assertTrue(any(item.cls == "ball" for item in found))

    def test_an_empty_frame_returns_nothing(self):
        self.assertEqual(self.detector().detect(self.frame(), now=0.0), [])

    def test_no_frame_is_a_clear_error(self):
        detector = self.detector()
        self.assertEqual(detector.detect(None), [])
        self.assertIn("no frame", detector.last_error)


if __name__ == "__main__":
    unittest.main()
