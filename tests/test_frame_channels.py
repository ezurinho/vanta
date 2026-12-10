"""The frame guard must read a BGR frame and a BGRA frame, and refuse the rest."""

import sys
import types
import unittest

import numpy as np

from vanta.core.framehealth import FrameGuard, black_reason

CODES = {"BGR": 6, "BGRA": 10, "GRAY": 0}


class _Cv2(types.ModuleType):
    COLOR_BGR2GRAY = CODES["BGR"]
    COLOR_BGRA2GRAY = CODES["BGRA"]

    def cvtColor(self, data, code):
        expected = {CODES["BGR"]: 3, CODES["BGRA"]: 4}.get(code)
        if expected is None or data.shape[2] != expected:
            raise ValueError("OpenCV: Invalid number of channels in input image")
        return data[:, :, :3].mean(axis=2)


class FrameChannels(unittest.TestCase):
    def setUp(self):
        self.saved = sys.modules.get("cv2")
        sys.modules["cv2"] = _Cv2("cv2")

    def tearDown(self):
        if self.saved is None:
            sys.modules.pop("cv2", None)
        else:
            sys.modules["cv2"] = self.saved

    def test_a_bgr_frame_is_read(self):
        frame = np.full((32, 32, 3), 120, dtype=np.uint8)
        self.assertIsNone(FrameGuard().check(frame))

    def test_a_bgra_frame_is_read_instead_of_crashing(self):
        frame = np.full((32, 32, 4), 120, dtype=np.uint8)
        self.assertIsNone(FrameGuard().check(frame))

    def test_a_black_bgra_frame_is_still_black(self):
        frame = np.zeros((32, 32, 4), dtype=np.uint8)
        self.assertEqual(FrameGuard().check(frame), "black")

    def test_a_frame_with_an_unknown_channel_count_is_refused(self):
        frame = np.full((32, 32, 2), 120, dtype=np.uint8)
        guard = FrameGuard()
        self.assertEqual(guard.check(frame), "no_frame")
        self.assertEqual(guard.bad, 1)

    def test_the_shared_rule_reads_both_frame_shapes(self):
        self.assertIsNone(black_reason(np.full((32, 32, 3), 120, dtype=np.uint8)))
        self.assertIsNone(black_reason(np.full((32, 32, 4), 120, dtype=np.uint8)))
        self.assertEqual(black_reason(np.zeros((32, 32, 4), dtype=np.uint8)), "black")
        self.assertEqual(black_reason(np.full((32, 32, 5), 120, dtype=np.uint8)), "no_frame")


if __name__ == "__main__":
    unittest.main()
