"""The frame guard and the OCR path, on the real saved capture.

The test reads `captures/audit/final_lobby2.png`: a 1920x1080 PNG taken from the
phone on 2026-12-09 and tracked in the repository. It is the capture itself, not
a scaled copy, so a change in the layout, the colours or the font shows up here.

The frame shows 12410 cups in the lobby, so the OCR check has a known answer and
a wrong read fails the test instead of passing as "a number".

The presence test does not need OpenCV or the OCR engine: a missing or resized
capture fails, it never skips. The other tests skip with the install line when
an optional dependency is missing.
"""
import os
import struct
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "captures", "audit", "final_lobby2.png")
EXPECTED_SHAPE = (1080, 1920, 3)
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


def png_size(path):
    """Width and height from the PNG header, without any image library."""
    with open(path, "rb") as handle:
        header = handle.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(path + " is not a PNG")
    return struct.unpack(">II", header[16:24])


def load_frame():
    return cv2.imread(FIXTURE, cv2.IMREAD_COLOR)


class TheCapture(unittest.TestCase):
    """This test never skips: a missing capture is a broken test, not an opt-out."""

    def test_the_capture_is_present_and_full_size(self):
        self.assertTrue(
            os.path.isfile(FIXTURE),
            "missing real capture: " + FIXTURE
            + ". Take a phone screenshot into captures/audit/ and commit it.",
        )
        width, height = png_size(FIXTURE)
        self.assertEqual(
            (width, height), (1920, 1080),
            "the capture must be the full-size frame, not a scaled copy: "
            + FIXTURE,
        )
        # A downscaled copy is small. The real 1920x1080 PNG is above 1 MB.
        self.assertGreater(os.path.getsize(FIXTURE), 1024 * 1024)


@unittest.skipUnless(HAS_CV2, "opencv is missing: " + INSTALL)
class RealFrame(unittest.TestCase):
    def test_the_saved_frame_loads_as_a_bgr_array(self):
        frame = load_frame()
        self.assertIsNotNone(frame, "cannot read " + FIXTURE)
        self.assertEqual(frame.shape, EXPECTED_SHAPE)
        self.assertEqual(frame.dtype, np.uint8)
        # A real frame has many grey levels. A flat grey block does not.
        self.assertGreater(len(np.unique(frame)), 64)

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
            ocr = NumberOCR(ROOT, folder=folder)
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
            ocr = NumberOCR(ROOT, folder=folder)
            self.assertIsNone(ocr.read_lobby(frame))


if __name__ == "__main__":
    unittest.main()
