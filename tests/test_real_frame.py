"""The frame guard and the OCR path, on one saved frame from a real session.

`tests/fixtures/real-lobby-640.png` is a 640x360 copy of
`captures/audit/final_lobby2.png`, a 1920x1080 capture taken from the phone.
It is saved as an 8-bit palette PNG so the file stays at 70 KB. The lobby in
the frame shows 12410 cups, so the OCR check has a known answer and a wrong
read fails the test instead of passing as "a number".

These tests need OpenCV and the RapidOCR engine. Both are optional for the
product, so each test skips with the install line when one is missing.
"""
import os
import tempfile
import unittest

import numpy as np

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures",
                       "real-lobby-640.png")
CUPS_IN_FRAME = 12410

try:
    import cv2
    HAS_CV2 = True
except ImportError:                # pragma: no cover - optional live extra
    cv2 = None
    HAS_CV2 = False

try:
    import rapidocr_onnxruntime  # noqa: F401
    HAS_OCR = True
except ImportError:                # pragma: no cover - optional live extra
    HAS_OCR = False

INSTALL = "python3 -m pip install --user --break-system-packages " \
          "opencv-python-headless rapidocr-onnxruntime"


def load_frame():
    return cv2.imread(FIXTURE, cv2.IMREAD_COLOR)


@unittest.skipUnless(HAS_CV2, "opencv is missing: " + INSTALL)
class RealFrame(unittest.TestCase):
    def test_the_saved_frame_loads_as_a_bgr_array(self):
        frame = load_frame()
        self.assertIsNotNone(frame, "cannot read " + FIXTURE)
        self.assertEqual(frame.shape, (360, 640, 3))
        self.assertEqual(frame.dtype, np.uint8)
        # A real frame has many grey levels. A flat grey block does not.
        self.assertGreater(len(np.unique(frame)), 64)
        self.assertLess(os.path.getsize(FIXTURE), 200 * 1024)

    def test_the_guard_accepts_the_real_frame(self):
        from vanta.core.framehealth import FrameGuard, black_reason

        frame = load_frame()
        self.assertIsNone(black_reason(frame))
        self.assertIsNone(FrameGuard().check(frame))

    def test_the_guard_accepts_a_four_channel_copy(self):
        from vanta.core.framehealth import FrameGuard, black_reason

        frame = load_frame()
        bgra = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)
        self.assertIsNone(black_reason(bgra))
        self.assertIsNone(FrameGuard().check(bgra))

    def test_a_black_copy_of_the_frame_is_refused(self):
        from vanta.core.framehealth import FrameGuard, black_reason

        black = np.zeros_like(load_frame())
        self.assertEqual(black_reason(black), "black")
        self.assertEqual(FrameGuard().check(black), "black")

    def test_the_same_real_frame_twice_is_frozen_after_three(self):
        from vanta.core.framehealth import FrameGuard

        frame = load_frame()
        guard = FrameGuard(repeats=3)
        # The first frame is the baseline; three repeats after it is frozen.
        self.assertEqual([guard.check(frame) for _ in range(4)],
                         [None, None, None, "frozen"])
        guard.reset()
        self.assertIsNone(guard.check(frame))

    @unittest.skipUnless(HAS_OCR, "the OCR engine is missing: " + INSTALL)
    def test_the_ocr_reads_the_cups_from_the_real_frame(self):
        from vanta.core.ocr import NumberOCR

        frame = load_frame()
        with tempfile.TemporaryDirectory(prefix="vanta-ocr-") as folder:
            ocr = NumberOCR(os.path.dirname(os.path.dirname(__file__)),
                            folder=folder)
            value = ocr.read_lobby(frame)
            self.assertEqual(value, CUPS_IN_FRAME, ocr.last_reason)
            self.assertIsNone(ocr.last_reason)
            # Every attempt saved the crop it read, so the owner can look at it.
            self.assertEqual(len(ocr.last_crops), 3)
            for path in ocr.last_crops:
                self.assertTrue(os.path.isfile(path), path)
                crop = cv2.imread(path, cv2.IMREAD_COLOR)
                self.assertIsNotNone(crop, path)
                self.assertGreater(crop.shape[0], 100)
                self.assertGreater(float(crop.std()), 1.0)

    @unittest.skipUnless(HAS_OCR, "the OCR engine is missing: " + INSTALL)
    def test_a_black_frame_gives_no_cups(self):
        from vanta.core.ocr import NumberOCR

        frame = np.zeros_like(load_frame())
        with tempfile.TemporaryDirectory(prefix="vanta-ocr-") as folder:
            ocr = NumberOCR(os.path.dirname(os.path.dirname(__file__)),
                            folder=folder)
            self.assertIsNone(ocr.read_lobby(frame))


if __name__ == "__main__":
    unittest.main()
