"""The frame guard and the OCR path, on real saved captures.

Two files are tracked:

* `captures/audit/final_lobby2.png`: a 1920x1080 PNG taken from the phone on
  2026-12-09. It is the capture itself, not a scaled copy.
* `captures/audit/final_lobby2-portrait.png`: the same real lobby at 1080x2400,
  the other common phone size. No phone capture exists at this size, so the
  repository tooling stretched the tracked 1920x1080 frame to portrait with
  OpenCV. The docstring of the portrait test says so. The pixels come from the
  real capture; the size does not.

The capture path can be replaced with the `VANTA_CAPTURE` environment variable.
The test names that variable when the file is absent, so a bad path is a clear
failure and not a silent pass.

The frame shows 12410 cups in the lobby, so each OCR check has a known answer.
Each file is read on its own and the number is asserted against the pixels of
that file; the two files are not copies of each other.

The presence tests do not need OpenCV or the OCR engine and never skip. The
other tests skip with the install line when an optional dependency is missing.
"""
import hashlib
import os
import struct
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPTURE_ENV = "VANTA_CAPTURE"
DEFAULT_CAPTURE = os.path.join(ROOT, "captures", "audit", "final_lobby2.png")
PORTRAIT_CAPTURE = os.path.join(
    ROOT, "captures", "audit", "final_lobby2-portrait.png"
)
DEFAULT_SHAPE = (1080, 1920, 3)
PORTRAIT_SHAPE = (2400, 1080, 3)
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


def capture_path():
    """The path under test: the environment override, else the tracked frame."""
    return os.environ.get(CAPTURE_ENV) or DEFAULT_CAPTURE


def from_env():
    return bool(os.environ.get(CAPTURE_ENV))


def png_size(path):
    """Width and height from the PNG header, without any image library."""
    with open(path, "rb") as handle:
        header = handle.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(path + " is not a PNG")
    return struct.unpack(">II", header[16:24])


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def load_frame(path=None):
    return cv2.imread(path or capture_path(), cv2.IMREAD_COLOR)


class TheCaptures(unittest.TestCase):
    """These tests never skip: a missing capture is a broken test, not an opt-out."""

    def test_the_capture_is_present_and_readable(self):
        path = capture_path()
        if from_env():
            self.assertTrue(
                os.path.isfile(path),
                "VANTA_CAPTURE points at a file that does not exist: " + path
                + ". Set it to a PNG capture, or unset it to use the tracked one.",
            )
        else:
            self.assertTrue(
                os.path.isfile(path),
                "missing real capture: " + path
                + ". Take a phone screenshot into captures/audit/ and commit it, "
                "or set VANTA_CAPTURE to another file.",
            )
        width, height = png_size(path)
        self.assertGreater(width, 8)
        self.assertGreater(height, 8)
        self.assertGreater(os.path.getsize(path), 256 * 1024, path)

    def test_the_default_capture_is_full_size(self):
        self.assertTrue(os.path.isfile(DEFAULT_CAPTURE), DEFAULT_CAPTURE)
        self.assertEqual(png_size(DEFAULT_CAPTURE), (1920, 1080))
        self.assertGreater(os.path.getsize(DEFAULT_CAPTURE), 1024 * 1024)

    def test_the_portrait_capture_is_full_size(self):
        self.assertTrue(os.path.isfile(PORTRAIT_CAPTURE), PORTRAIT_CAPTURE)
        self.assertEqual(png_size(PORTRAIT_CAPTURE), (1080, 2400))
        self.assertGreater(os.path.getsize(PORTRAIT_CAPTURE), 1024 * 1024)

    def test_the_two_captures_are_not_the_same_file(self):
        self.assertNotEqual(digest(DEFAULT_CAPTURE), digest(PORTRAIT_CAPTURE))

    def test_a_small_frame_is_below_1080_class(self):
        """The rule reads numpy only, so it also runs without OpenCV."""
        from vanta.core.framehealth import CAPTURE_MIN_SHORT_SIDE, size_reason

        small = np.full((240, 320, 3), 120, dtype=np.uint8)
        self.assertEqual(
            size_reason(small, CAPTURE_MIN_SHORT_SIDE),
            "frame 320x240 is below 1080-class: the short side is 240, needs 1080",
        )

    def test_both_capture_sizes_are_1080_class(self):
        """1920x1080 and 1080x2400 both carry 1080 on the short side."""
        from vanta.core.framehealth import CAPTURE_MIN_SHORT_SIDE, size_reason

        for width, height in (png_size(DEFAULT_CAPTURE), png_size(PORTRAIT_CAPTURE)):
            with self.subTest(size=(width, height)):
                frame = np.full((height, width, 3), 120, dtype=np.uint8)
                self.assertIsNone(size_reason(frame, CAPTURE_MIN_SHORT_SIDE))


@unittest.skipUnless(HAS_CV2, "opencv is missing: " + INSTALL)
class CoveredGameBar(unittest.TestCase):
    """A window over the top strip is refused before a tap goes out."""

    def frames(self):
        rng = np.random.default_rng(27)
        clean = rng.integers(40, 216, (1080, 1920, 3), dtype=np.uint8)
        covered = clean.copy()
        # A flat panel over the whole bar: the rest of the frame stays sharp.
        covered[:86] = 55
        return clean, covered

    def test_the_clean_bar_is_accepted(self):
        from vanta.core.framehealth import bar_reason

        clean, _covered = self.frames()
        self.assertIsNone(bar_reason(clean))

    def test_a_covered_bar_is_refused_and_logged(self):
        from vanta.core.framehealth import FrameGuard

        clean, covered = self.frames()
        lines = []
        guard = FrameGuard(check_bar=True, note=lines.append)
        self.assertIsNone(guard.check(clean))
        reason = (
            "game bar is covered by another window: contrast 0.0, needs 12"
        )
        self.assertEqual(guard.check(covered), reason)
        self.assertEqual(guard.last_reason, reason)
        self.assertEqual(guard.bad, 1)
        self.assertEqual(lines, ["frame refused: " + reason])
        # The same refusal is one line, not one line per frame.
        self.assertEqual(guard.check(covered), reason)
        self.assertEqual(len(lines), 1)

    def test_the_tracked_captures_keep_their_bar(self):
        from vanta.core.framehealth import bar_reason

        for name, path in (("landscape", DEFAULT_CAPTURE),
                           ("portrait", PORTRAIT_CAPTURE)):
            with self.subTest(frame=name):
                self.assertIsNone(bar_reason(load_frame(path)))


@unittest.skipUnless(HAS_CV2, "opencv is missing: " + INSTALL)
class RealFrame(unittest.TestCase):
    FIXTURES = (
        ("landscape", DEFAULT_CAPTURE, DEFAULT_SHAPE),
        ("portrait", PORTRAIT_CAPTURE, PORTRAIT_SHAPE),
    )

    def test_each_capture_loads_as_a_bgr_array(self):
        for name, path, shape in self.FIXTURES:
            with self.subTest(frame=name):
                frame = load_frame(path)
                self.assertIsNotNone(frame, "cannot read " + path)
                self.assertEqual(frame.shape, shape)
                self.assertEqual(frame.dtype, np.uint8)
                # A real frame has many grey levels. A flat grey block does not.
                self.assertGreater(len(np.unique(frame)), 64)

    def test_the_guard_accepts_each_capture(self):
        from vanta.core.framehealth import FrameGuard, black_reason

        for name, path, _shape in self.FIXTURES:
            with self.subTest(frame=name):
                frame = load_frame(path)
                self.assertIsNone(black_reason(frame))
                self.assertIsNone(FrameGuard().check(frame))

    def test_the_guard_accepts_a_four_channel_copy_of_each(self):
        from vanta.core.framehealth import FrameGuard, black_reason

        for name, path, _shape in self.FIXTURES:
            with self.subTest(frame=name):
                bgra = cv2.cvtColor(load_frame(path), cv2.COLOR_BGR2BGRA)
                self.assertIsNone(black_reason(bgra))
                self.assertIsNone(FrameGuard().check(bgra))

    def test_a_black_copy_of_each_capture_is_refused(self):
        from vanta.core.framehealth import FrameGuard, black_reason

        for name, path, _shape in self.FIXTURES:
            with self.subTest(frame=name):
                black = np.zeros_like(load_frame(path))
                self.assertEqual(black_reason(black), "black")
                self.assertEqual(FrameGuard().check(black), "black")

    def test_the_guard_accepts_the_real_captures_as_1080_class(self):
        from vanta.core.framehealth import CAPTURE_MIN_SHORT_SIDE, FrameGuard

        for name, path, _shape in self.FIXTURES:
            with self.subTest(frame=name):
                guard = FrameGuard(min_short_side=CAPTURE_MIN_SHORT_SIDE)
                self.assertIsNone(guard.check(load_frame(path)))

    def test_the_guard_refuses_a_320x240_capture(self):
        from vanta.core.framehealth import CAPTURE_MIN_SHORT_SIDE, FrameGuard

        guard = FrameGuard(min_short_side=CAPTURE_MIN_SHORT_SIDE)
        small = np.full((240, 320, 3), 120, dtype=np.uint8)
        self.assertEqual(
            guard.check(small),
            "frame 320x240 is below 1080-class: the short side is 240, needs 1080",
        )
        self.assertEqual(guard.bad, 1)
        self.assertEqual(guard.last_reason, guard.check(small))

    def test_the_same_frame_twice_is_frozen_after_three(self):
        from vanta.core.framehealth import FrameGuard

        frame = load_frame()
        guard = FrameGuard(repeats=3)
        # The first frame is the baseline; three repeats after it is frozen.
        self.assertEqual([guard.check(frame) for _ in range(4)],
                         [None, None, None, "frozen"])
        guard.reset()
        self.assertIsNone(guard.check(frame))

    @unittest.skipUnless(HAS_OCR, "the OCR engine is missing: " + INSTALL)
    def test_the_ocr_reads_the_cups_from_the_landscape_capture(self):
        self._reads_cups(DEFAULT_CAPTURE)

    @unittest.skipUnless(HAS_OCR, "the OCR engine is missing: " + INSTALL)
    def test_the_ocr_reads_the_cups_from_the_portrait_capture(self):
        self._reads_cups(PORTRAIT_CAPTURE)

    def _reads_cups(self, path):
        from vanta.core.ocr import NumberOCR

        frame = cv2.imread(path, cv2.IMREAD_COLOR)
        self.assertIsNotNone(frame, path)
        with tempfile.TemporaryDirectory(prefix="vanta-ocr-") as folder:
            ocr = NumberOCR(ROOT, folder=folder)
            value = ocr.read_lobby(frame)
            self.assertEqual(value, CUPS_IN_FRAME, ocr.last_reason)
            self.assertIsNone(ocr.last_reason)
            # Every attempt saved the crop it read, so the owner can look at it.
            self.assertEqual(len(ocr.last_crops), 3)
            for crop_path in ocr.last_crops:
                self.assertTrue(os.path.isfile(crop_path), crop_path)
                crop = cv2.imread(crop_path, cv2.IMREAD_COLOR)
                self.assertIsNotNone(crop, crop_path)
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
