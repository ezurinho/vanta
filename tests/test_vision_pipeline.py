"""The typed normalized pipeline: model optional, fallback explicit."""
import unittest
from unittest import mock

from vanta.core.geometry import Rect
from vanta.core.vision import LIVE_CLASSES, PROJECTILE, Detection
from vanta.core.vision_pipeline import TypedDetection, VisionPipeline


class Frame:
    shape = (720, 1280, 3)


class Model:
    bars = "base-bars"

    def __init__(self, detections=None, error=None):
        self.detections = detections or []
        self.error = error
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        if self.error:
            raise self.error
        return list(self.detections)


class Fallback:
    def __init__(self, detections=None, error=None):
        self.detections = detections or []
        self.error = error

    def detect(self, frame):
        if self.error:
            raise self.error
        return list(self.detections)


class TypedBase:
    def __init__(self, detections=None):
        self.detections = detections or []

    def detect(self, frame):
        return list(self.detections)


def box(x1, y1, x2, y2, cls="enemy", score=0.9):
    return Detection(cls, Rect(x1, y1, x2, y2), score)


class PipelineTest(unittest.TestCase):
    def test_all_seven_contract_classes_are_normalized(self):
        detections = [box(100 + i * 10, 100, 180 + i * 10, 180, cls=name)
                      for i, name in enumerate(LIVE_CLASSES)]
        result = VisionPipeline(Model(detections)).detect(Frame())
        self.assertEqual(result.model_status, "ok")
        self.assertEqual(len(result.detections), len(LIVE_CLASSES))
        first = result.detections[0]
        self.assertEqual(first.cls, "player")
        self.assertAlmostEqual(first.box.x1, 100 / 1280.0, places=6)
        self.assertAlmostEqual(first.box.y1, 100 / 720.0, places=6)
        self.assertAlmostEqual(first.center[0], 140 / 1280.0, places=6)

    def test_no_model_is_empty_and_says_so(self):
        result = VisionPipeline(None).detect(Frame())
        self.assertEqual(result.detections, [])
        self.assertEqual(result.model_status, "missing")
        self.assertIn("no model", result.note)

    def test_a_broken_model_is_a_status_not_a_crash(self):
        result = VisionPipeline(Model(error=RuntimeError("bad weights"))).detect(Frame())
        self.assertEqual(result.detections, [])
        self.assertEqual(result.model_status, "error")
        self.assertIn("bad weights", result.note)

    def test_the_fallback_fills_only_what_the_model_missed(self):
        model = Model([box(100, 100, 200, 200, cls="ball")])
        fallback = Fallback([
            box(102, 102, 198, 198, cls="ball"),
            box(300, 300, 320, 320, cls=PROJECTILE),
        ])
        result = VisionPipeline(model, fallback=fallback).detect(Frame())
        self.assertEqual(len(result.detections), 2)
        ball = [item for item in result.detections if item.cls == "ball"]
        self.assertEqual(ball[0].source, "model")
        self.assertEqual(result.fallback_detections[0].source, "hsv")

    def test_a_fallback_error_does_not_hide_the_model(self):
        result = VisionPipeline(
            Model([box(100, 100, 200, 200)]),
            fallback=Fallback(error=RuntimeError("no cv2")),
        ).detect(Frame())
        self.assertEqual(len(result.detections), 1)
        self.assertEqual(result.fallback_status, "error")
        self.assertIn("no cv2", result.note)

    def test_a_fallback_that_cannot_load_says_so_even_when_empty(self):
        fallback = Fallback()
        fallback.last_error = "opencv-python is not installed"
        result = VisionPipeline(Model(), fallback=fallback).detect(Frame())
        self.assertEqual(result.detections, [])
        self.assertEqual(result.fallback_status, "error")
        self.assertIn("opencv-python", result.note)

    def test_an_unknown_class_is_filtered(self):
        result = VisionPipeline(Model([box(10, 10, 20, 20, cls="safe")])).detect(Frame())
        self.assertEqual(result.detections, [])

    def test_pixels_round_trip_for_the_existing_world(self):
        pipeline = VisionPipeline(Model([box(100, 100, 200, 200)]))
        pixels = pipeline.detect_pixels(Frame())
        self.assertEqual(len(pixels), 1)
        self.assertAlmostEqual(pixels[0].box.x1, 100.0, places=6)
        self.assertAlmostEqual(pixels[0].box.center[0], 150.0, places=6)

    def test_a_measured_bar_fill_survives_the_typed_round_trip(self):
        measured = Detection("enemy", Rect(100, 100, 200, 200), 0.9,
                             fill=0.404)
        pixels = VisionPipeline(Model([measured])).detect_pixels(Frame())
        self.assertEqual(pixels[0].fill, 0.404)

    def test_adapter_delegates_the_scene_attributes(self):
        adapter = VisionPipeline(Model([box(100, 100, 200, 200)])).as_detector()
        self.assertEqual(adapter.bars, "base-bars")
        self.assertEqual(len(adapter.detect(Frame())), 1)

    def test_a_rule_detector_is_not_mistaken_for_a_model(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy is needed for the scene reader")
        from vanta.core.live import build_pipeline

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        with mock.patch("vanta.core.model.find_model", return_value=None):
            pipeline = build_pipeline(1280, 720, fallback=False,
                                      on_skip=lambda text: None)
        result = pipeline.detect(frame)
        self.assertEqual(result.model_status, "missing")
        self.assertIn("no model", result.note)
        self.assertEqual(result.detections, [])
        self.assertTrue(all(item.source == "rules"
                            for item in result.base_detections))

    def test_a_typed_base_box_is_always_labelled_rules(self):
        base = TypedBase([TypedDetection(
            "enemy", Rect(0.1, 0.1, 0.2, 0.2), 0.9, source="model")])
        pipeline = VisionPipeline(None, base=base)
        result = pipeline.detect(Frame())
        self.assertEqual(result.model_status, "missing")
        self.assertEqual(result.detections, [])
        self.assertEqual(result.base_detections[0].source, "rules")
        self.assertEqual(len(pipeline.detect_pixels(Frame())), 1)

    def test_a_rule_ball_and_a_hsv_ball_are_one_ball(self):
        base = TypedBase([Detection("ball", Rect(639, 359, 641, 361), 0.9)])
        fallback = Fallback([Detection("ball", Rect(630, 350, 650, 370), 0.8)])
        pixels = VisionPipeline(None, fallback=fallback, base=base).detect_pixels(Frame())
        self.assertEqual(len(pixels), 1)
        self.assertEqual(pixels[0].cls, "ball")


if __name__ == "__main__":
    unittest.main()
