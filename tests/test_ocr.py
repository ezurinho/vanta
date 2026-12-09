"""The two-pass number reader and the bad-frame gate."""
import os
import tempfile
import unittest

import numpy as np

from vanta.core.framehealth import FrameGuard
from vanta.core.ocr import NumberOCR


class NumberOCRTest(unittest.TestCase):
    def make(self, answers):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        queue = list(answers)

        def runner(_path):
            return queue.pop(0) if queue else ""

        frame = np.full((1080, 1920, 3), 70, dtype=np.uint8)
        return NumberOCR(tmp.name, runner=runner,
                         folder=os.path.join(tmp.name, "captures", "ocr")), frame

    def test_two_passes_must_agree(self):
        ocr, frame = self.make(["15757", "15757", "15757"])
        self.assertEqual(ocr.read_lobby(frame), 15757)
        self.assertEqual(len(ocr.last_crops), 3)
        self.assertTrue(all(os.path.exists(path) for path in ocr.last_crops))

    def test_a_disagreement_is_not_a_number(self):
        ocr, frame = self.make(["15757", "15751"])
        self.assertIsNone(ocr.read_lobby(frame))
        self.assertIn("no agreement", ocr.last_reason)

    def test_empty_answers_are_not_a_number(self):
        ocr, frame = self.make(["", ""])
        self.assertIsNone(ocr.read_result_delta(frame))


class FrameGuardTest(unittest.TestCase):
    def test_black_and_frozen_frames_are_refused(self):
        guard = FrameGuard(repeats=2)
        self.assertEqual(guard.check(None), "no_frame")
        self.assertEqual(guard.check(np.zeros((1080, 1920, 3), np.uint8)),
                         "black")
        still = np.full((1080, 1920, 3), 80, dtype=np.uint8)
        self.assertIsNone(guard.check(still))
        self.assertIsNone(guard.check(still))
        self.assertEqual(guard.check(still), "frozen")

    def test_a_changed_frame_clears_the_repeat(self):
        guard = FrameGuard(repeats=2)
        first = np.full((1080, 1920, 3), 80, dtype=np.uint8)
        second = first.copy()
        second[0, 0] = 1
        self.assertIsNone(guard.check(first))
        self.assertIsNone(guard.check(second))
        guard.reset()
        self.assertIsNone(guard.check(second))


if __name__ == "__main__":
    unittest.main()
