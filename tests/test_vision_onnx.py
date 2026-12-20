"""ONNX vision entry point: optional runtime, injected session, honest status."""
from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace

from vanta.core import vision_onnx
from vanta.core.vision import OnnxDetector


class FakeSession:
    def __init__(self):
        self.fed = None

    def get_inputs(self):
        return [SimpleNamespace(name="images")]

    def run(self, _names, feeds):
        self.fed = feeds["images"]
        return [None]


class VisionOnnxTest(unittest.TestCase):
    def test_no_model_and_no_session_returns_none(self):
        self.assertIsNone(vision_onnx.create_onnx_detector(None))
        self.assertIsNone(vision_onnx.create_onnx_detector(os.path.join(tempfile.gettempdir(), "missing-xyz.onnx")))
        self.assertFalse(vision_onnx.model_present(None))

    def test_an_empty_file_is_not_a_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "empty.onnx")
            open(path, "wb").close()
            self.assertFalse(vision_onnx.model_present(path))

    def test_injected_session_builds_the_detector(self):
        detector = vision_onnx.create_onnx_detector("memory.onnx", session=FakeSession())
        self.assertIsInstance(detector, OnnxDetector)
        self.assertEqual(detector.classes, vision_onnx.DEFAULT_CLASSES)
        self.assertEqual(detector.provider, "custom")

    def test_a_real_file_without_runtime_is_none_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model.onnx")
            with open(path, "wb") as handle:
                handle.write(b"not really a model")
            self.assertTrue(vision_onnx.model_present(path))
            if not vision_onnx.onnx_available():
                self.assertIsNone(vision_onnx.create_onnx_detector(path))
            self.assertIsNone(vision_onnx.create_onnx_detector(
                path, session_factory=lambda *_: (_ for _ in ()).throw(RuntimeError("bad model"))))

    def test_status_lines_are_plain_english(self):
        ok, line = vision_onnx.vision_status(None)
        self.assertFalse(ok)
        self.assertIn("no model file", line)
        ok, line = vision_onnx.vision_status("x.onnx", session=FakeSession())
        self.assertTrue(ok)
        self.assertIn("injected session ready", line)


if __name__ == "__main__":
    unittest.main()
