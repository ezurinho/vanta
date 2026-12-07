"""The training path, exercised without a window.

These scripts are the path from a screen recording to a seven-class ONNX
model. The downloader is tested against a fake response, the extractor against
a real tiny AVI, and the labeller against the drawn frame and real PNG files.
"""
import hashlib
import importlib.util
import io
import os
import tempfile
import unittest

from tests.test_screenvision import drawn_frame
from vanta.core.geometry import Rect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")


def load(name):
    """Import `scripts/<name>.py` by path: scripts is not a package."""
    path = os.path.join(SCRIPTS, name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FetchModelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fetch = load("fetch_model")
        self.blob = b"not really an onnx model"
        self.digest = hashlib.sha256(self.blob).hexdigest()

    def opener(self, _request, timeout=None):
        self.assertEqual(timeout, 60)
        return io.BytesIO(self.blob)

    def test_accepting_the_licence_writes_the_model(self):
        path = self.fetch.download(
            "https://example.invalid/entities.onnx", "entities.onnx",
            "CC BY-NC 4.0", True, sha256=self.digest,
            models_dir=self.tmp.name, opener=self.opener)
        self.assertEqual(path, os.path.join(self.tmp.name, "entities.onnx"))
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), self.blob)
        with open(path + ".license.txt", encoding="utf-8") as handle:
            self.assertIn("CC BY-NC 4.0", handle.read())

    def test_the_licence_gate_refuses_before_the_request(self):
        with self.assertRaises(PermissionError):
            self.fetch.download(
                "https://example.invalid/entities.onnx", "entities.onnx",
                "CC BY-NC 4.0", False, models_dir=self.tmp.name,
                opener=self.opener)
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_a_hash_mismatch_leaves_no_partial_file(self):
        with self.assertRaises(ValueError):
            self.fetch.download(
                "https://example.invalid/entities.onnx", "entities.onnx",
                "CC BY-NC 4.0", True, sha256="0" * 64,
                models_dir=self.tmp.name, opener=self.opener)
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_a_plain_http_url_is_refused(self):
        with self.assertRaises(ValueError):
            self.fetch.download(
                "http://example.invalid/entities.onnx", "entities.onnx",
                "CC BY-NC 4.0", True, models_dir=self.tmp.name,
                opener=self.opener)

    def test_a_filename_from_a_url_always_ends_in_onnx(self):
        self.assertEqual(
            self.fetch.model_name("https://example.invalid/models/entities"),
            "entities.onnx")
        self.assertEqual(
            self.fetch.model_name("https://example.invalid/models/entities.bin",
                                  "local Onnx"),
            "local Onnx.onnx")

    def test_the_preset_names_the_licence_conflict_and_has_a_hash(self):
        preset = self.fetch.PRESETS["pyla-specific"]
        self.assertTrue(preset["url"].startswith("https://"))
        self.assertEqual(len(preset["sha256"]), 64)
        self.assertIn("AGPL-3.0", preset["license"])
        self.assertIn("CC BY-NC", preset["license"])
        self.assertEqual(
            self.fetch.classes_sidecar("C:/m/Pyla.onnx"),
            "C:/m/Pyla.classes.json")


class ExtractFramesTest(unittest.TestCase):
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

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.extract = load("extract_frames")
        self.video = os.path.join(self.tmp.name, "tiny.avi")
        writer = self.cv2.VideoWriter(
            self.video, self.cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
        if not writer.isOpened():
            raise unittest.SkipTest("this OpenCV cannot write MJPG AVI")
        for index in range(10):
            frame = self.np.full((48, 64, 3), index * 10, dtype=self.np.uint8)
            writer.write(frame)
        writer.release()

    def test_every_nth_frame_is_saved_with_the_limit(self):
        out = os.path.join(self.tmp.name, "frames")
        saved = self.extract.extract(self.video, out, step=3, start=1, limit=2)
        self.assertEqual(saved, 2)
        self.assertEqual(sorted(os.listdir(out)),
                         ["frame-000001.png", "frame-000002.png"])

    def test_crop_removes_rows_from_the_top(self):
        out = os.path.join(self.tmp.name, "cropped")
        self.extract.extract(self.video, out, step=4, limit=1, crop=8)
        frame = self.cv2.imread(os.path.join(out, "frame-000001.png"))
        self.assertEqual(frame.shape, (40, 64, 3))

    def test_a_zero_step_is_refused(self):
        with self.assertRaises(ValueError):
            self.extract.extract(self.video, os.path.join(self.tmp.name, "x"),
                                 step=0)

    def test_a_start_past_the_end_is_an_error(self):
        with self.assertRaises(OSError):
            self.extract.extract(self.video, os.path.join(self.tmp.name, "past"),
                                 step=1, start=100)

    def test_scrcpy_is_headless_and_time_limited(self):
        argv = self.extract.scrcpy_argv(
            "C:/scrcpy/scrcpy.exe", "C:/tmp/capture.mkv", 12, "127.0.0.1:16384")
        self.assertIn("--no-window", argv)
        self.assertIn("--no-playback", argv)
        self.assertIn("--no-control", argv)
        self.assertIn("--time-limit=12.000", argv)
        self.assertEqual(argv[-2:], ["-s", "127.0.0.1:16384"])


class LabelHelperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.labels = load("label_helper")

    def test_a_line_is_normalized_and_clipped(self):
        line = self.labels.yolo_line(
            "player", Rect(-10, -10, 30, 20), 100, 50)
        self.assertEqual(line, "0 0.150000 0.200000 0.300000 0.400000")
        self.assertIsNone(self.labels.yolo_line("unknown", Rect(0, 0, 1, 1), 10, 10))
        self.assertIsNone(self.labels.yolo_line("player", Rect(0, 0, 0, 1), 10, 10))

    def test_the_drawn_frame_gets_the_bar_classes(self):
        frame = drawn_frame()
        if frame is None:
            self.skipTest("needs numpy")
        found = self.labels.boxes_for_frame(frame, objective="none")
        classes = {cls for cls, _box in found}
        self.assertIn("player", classes)
        self.assertIn("enemy", classes)

    def test_the_dataset_has_the_fixed_class_order_and_a_label_per_image(self):
        frame = drawn_frame()
        if frame is None:
            self.skipTest("needs numpy")
        import cv2

        raw = os.path.join(self.tmp.name, "raw")
        os.makedirs(raw)
        for index in range(2):
            cv2.imwrite(os.path.join(raw, "frame-%02d.png" % index), frame)
        out = os.path.join(self.tmp.name, "dataset")
        result = self.labels.write_dataset(raw, out, val=0.5, seed=0,
                                           objective="none")
        self.assertEqual(result["frames"], 2)
        with open(os.path.join(out, "classes.txt"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().split(),
                             ["player", "enemy", "teammate", "wall", "bush",
                              "ball", "gem"])
        with open(os.path.join(out, "data.yaml"), encoding="utf-8") as handle:
            yaml = handle.read()
        self.assertIn("nc: 7", yaml)
        # A relative `path:` would resolve from the CWD, not the YAML folder.
        self.assertNotIn("path:", yaml)
        labels = []
        for split in ("train", "val"):
            folder = os.path.join(out, "labels", split)
            for name in os.listdir(folder):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    labels.extend(line for line in handle.read().splitlines()
                                  if line.strip())
        self.assertTrue(labels)
        for line in labels:
            fields = line.split()
            self.assertEqual(len(fields), 5)
            self.assertIn(int(fields[0]), range(7))

    def test_a_high_validation_share_keeps_one_training_frame(self):
        frame = drawn_frame()
        if frame is None:
            self.skipTest("needs numpy")
        import cv2

        raw = os.path.join(self.tmp.name, "raw-two")
        os.makedirs(raw)
        for index in range(2):
            cv2.imwrite(os.path.join(raw, "frame-%02d.png" % index), frame)
        result = self.labels.write_dataset(raw, os.path.join(self.tmp.name, "high-val"),
                                           val=0.99, seed=0, objective="none")
        self.assertEqual(result["train"], 1)
        self.assertEqual(result["val"], 1)


if __name__ == "__main__":
    unittest.main()
