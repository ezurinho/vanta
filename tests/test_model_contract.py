"""The ONNX contract, exercised with a fake session instead of weights.

The repository has no `.onnx`: this pins the shape, the RGB order, the class
names and the box decoding so a model can be dropped in without changing the
route. It never imports onnxruntime.
"""
import os
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np

from vanta.core.model import load_model, normalize_model_classes
from vanta.core.vision import (
    LIVE_CLASSES,
    MODEL_INPUT,
    MODEL_OUTPUT,
    OnnxDetector,
    decode_yolo,
)


class FakeSession:
    def __init__(self, output):
        self.output = output
        self.fed = None

    def get_inputs(self):
        return [SimpleNamespace(name="images")]

    def run(self, _names, feeds):
        self.fed = feeds["images"]
        return [self.output]


class ContractTest(unittest.TestCase):
    def test_the_seven_live_classes_are_named(self):
        self.assertEqual(LIVE_CLASSES,
                         ("player", "enemy", "teammate", "wall", "bush",
                          "ball", "gem"))
        self.assertIn("RGB", MODEL_INPUT)
        self.assertIn("cx,cy,w,h", MODEL_OUTPUT)

    def test_preprocess_letterboxes_and_flips_bgr_to_rgb(self):
        frame = np.zeros((2, 2, 3), dtype=np.uint8)
        frame[:, :, 0] = 255          # BGR blue
        detector = OnnxDetector("fake.onnx", ["enemy"], session=FakeSession(None))
        image, scale = detector.preprocess(frame)
        self.assertEqual(image.shape, (640, 640, 3))
        self.assertEqual(scale, 320.0)
        self.assertEqual(int(image[0, 0, 0]), 0)      # RGB has no red
        self.assertEqual(int(image[0, 0, 2]), 255)    # blue arrived in blue

        class WrongInput:
            def get_inputs(self):
                return [SimpleNamespace(name="images", shape=[1, 3, 320, 320])]

        with self.assertRaises(ValueError):
            OnnxDetector("fake.onnx", ["enemy"], session=WrongInput())

        class WrongOutput:
            def get_inputs(self):
                return [SimpleNamespace(name="images", shape=None)]

            def get_outputs(self):
                return [SimpleNamespace(shape=[1, 4, 10])]

        with self.assertRaises(ValueError):
            OnnxDetector("fake.onnx", ["enemy"], session=WrongOutput())

    def test_detect_decodes_a_box_back_to_frame_pixels(self):
        output = np.array([[[320.0], [240.0], [100.0], [100.0], [0.9]]],
                          dtype=np.float32)
        session = FakeSession(output)
        detector = OnnxDetector("fake.onnx", ["enemy"], conf=0.5,
                                session=session)
        detections = detector.detect(np.zeros((48, 64, 3), dtype=np.uint8))
        self.assertEqual(session.fed.shape, (1, 3, 640, 640))
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0].cls, "enemy")
        self.assertAlmostEqual(detections[0].box.x1, 27.0)
        self.assertAlmostEqual(detections[0].box.y1, 19.0)
        self.assertAlmostEqual(detections[0].box.x2, 37.0)
        self.assertAlmostEqual(detections[0].box.y2, 29.0)

    def test_a_class_without_a_name_is_still_decoded(self):
        output = np.array([[[10.0], [10.0], [4.0], [4.0], [0.0], [0.9]]],
                          dtype=np.float32)
        detections = decode_yolo(output, ["enemy"], 0.5, 1.0)
        self.assertEqual(detections[0].cls, "1")

    def test_wanted_classes_are_the_only_ones_decoded(self):
        output = np.array([[
            [10.0, 100.0], [10.0, 100.0], [4.0, 4.0], [4.0, 4.0],
            [0.9, 0.1], [0.1, 0.95],
        ]], dtype=np.float32)
        all_boxes = decode_yolo(output, ["enemy", "other"], 0.5, 1.0)
        live_boxes = decode_yolo(output, ["enemy", "other"], 0.5, 1.0,
                                 wanted=[0])
        self.assertEqual(sorted(box.cls for box in all_boxes),
                         ["enemy", "other"])
        self.assertEqual([box.cls for box in live_boxes], ["enemy"])

    def test_position_classes_map_to_the_live_entity_names(self):
        self.assertEqual(
            normalize_model_classes(
                ["player_position", "enemy_position", "teammate_position",
                 "wall", "bush", "ball", "gem"]),
            list(LIVE_CLASSES))

    def test_an_empty_class_order_is_refused(self):
        with self.assertRaises(ValueError):
            OnnxDetector("fake.onnx", [], session=FakeSession(None))

    def test_a_model_without_classes_does_not_reach_onnxruntime(self):
        handle, path = tempfile.mkstemp(suffix=".onnx")
        os.close(handle)
        self.addCleanup(os.unlink, path)
        with self.assertRaises(ValueError):
            load_model(path)
        with self.assertRaises(ValueError) as caught:
            load_model(path, ["player", "enemy", "teammate"])
        self.assertIn("missing live classes", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
