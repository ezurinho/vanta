"""The model socket: finding a file, reading its classes, merging its boxes."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from vanta.core.geometry import Rect
from vanta.core.model import (
    CompositeDetector,
    find_model,
    load_into,
    load_model,
    merge,
    model_classes,
    resolve_model,
    same_body,
)
from vanta.core.vision import BUSH, ENEMY, LIVE_CLASSES, PLAYER, WALL, Detection


class FakeDetector:
    def __init__(self, detections=None, error=None):
        self.detections = detections or []
        self.error = error
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return list(self.detections)


class FakePrimary(FakeDetector):
    def __init__(self, detections=None):
        super().__init__(detections)
        self.bars = ["a bar"]
        self.ids = 7
        self.hold = [{"id": 7}]
        self.frames = 3
        self.scene = "a scene"


class MergeTest(unittest.TestCase):
    def box(self, x=100, y=100, size=60):
        return Rect(x, y, x + size, y + size)

    def test_a_model_box_on_a_bar_body_is_the_same_body(self):
        base = [Detection(ENEMY, self.box(100, 100), 0.90)]
        extra = [Detection(ENEMY, self.box(106, 104, 56), 0.80)]
        self.assertTrue(same_body(base[0], extra[0]))
        self.assertEqual(len(merge(base, extra)), 1)

    def test_a_model_box_away_from_the_bar_is_a_second_body(self):
        base = [Detection(ENEMY, self.box(100, 100), 0.90)]
        extra = [Detection(ENEMY, self.box(400, 300), 0.80)]
        self.assertEqual(len(merge(base, extra)), 2)

    def test_the_bar_detector_wins_the_duplicate(self):
        base = [Detection(ENEMY, self.box(100, 100), 0.90, fill=0.42)]
        extra = [Detection(ENEMY, self.box(104, 104), 0.99)]
        merged = merge(base, extra)
        self.assertEqual(len(merged), 1)
        self.assertAlmostEqual(merged[0].fill, 0.42)

    def test_an_enemy_box_never_merges_with_a_teammate(self):
        base = [Detection(PLAYER, self.box(100, 100), 0.99)]
        extra = [Detection(ENEMY, self.box(100, 100), 0.99)]
        self.assertEqual(len(merge(base, extra)), 2)

    def test_a_model_wall_and_a_rule_bush_are_added(self):
        base = [Detection(BUSH, self.box(10, 10, 30), 0.85)]
        extra = [Detection(WALL, self.box(200, 200, 40), 0.80)]
        merged = merge(base, extra)
        self.assertEqual(len(merged), 2)
        self.assertIn(WALL, {det.cls for det in merged})


class CompositeTest(unittest.TestCase):
    def test_identity_and_scene_are_forwarded(self):
        primary = FakePrimary([Detection(PLAYER, Rect(0, 0, 40, 40), 0.99)])
        composite = CompositeDetector(primary, [FakeDetector([])])
        composite.detect(None)
        self.assertEqual(composite.bars, ["a bar"])
        self.assertEqual(composite.ids, 7)
        self.assertEqual(composite.hold, [{"id": 7}])
        self.assertEqual(composite.frames, 3)
        self.assertEqual(composite.scene, "a scene")

    def test_a_broken_model_is_counted_and_skipped(self):
        primary = FakePrimary([Detection(PLAYER, Rect(0, 0, 40, 40), 0.99)])
        model = FakeDetector(error=RuntimeError("bad tensor"))
        composite = CompositeDetector(primary, [model])
        model.fallback_reason = "a provider failed"
        self.assertEqual(composite.fallback_reason, "a provider failed")
        detections = composite.detect(None)
        self.assertEqual([det.cls for det in detections], [PLAYER])
        self.assertEqual(composite.errors, 1)
        self.assertIn("bad tensor", composite.last_error)

    def test_every_model_box_reaches_the_output(self):
        primary = FakePrimary([])
        extra = FakeDetector([Detection(WALL, Rect(5, 5, 20, 20), 0.7)])
        self.assertEqual(len(CompositeDetector(primary, [extra]).detect(None)), 1)


class FindModelTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="vanta-model-")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.folder, ignore_errors=True)

    def write(self, name="entities.onnx"):
        path = os.path.join(self.folder, name)
        with open(path, "wb") as handle:
            handle.write(b"not really a model")
        return path

    def test_the_first_onnx_in_the_folder_is_the_model(self):
        path = self.write()
        self.assertEqual(find_model(self.folder), path)

    def test_an_empty_folder_has_no_model(self):
        self.assertIsNone(find_model(self.folder))

    def test_the_environment_variable_wins(self):
        path = self.write()
        with mock.patch.dict(os.environ, {"VANTA_MODEL": path}):
            self.assertEqual(find_model(self.folder), path)

    def test_a_missing_environment_path_is_ignored(self):
        with mock.patch.dict(os.environ, {"VANTA_MODEL": os.path.join(self.folder, "gone.onnx")}):
            self.assertIsNone(find_model(self.folder))

    def test_classes_json_beside_the_model_is_used(self):
        path = self.write()
        with open(os.path.join(self.folder, "classes.json"), "w", encoding="utf-8") as handle:
            json.dump(["wall", "bush", "ball"], handle)
        self.assertEqual(model_classes(None, path), ["wall", "bush", "ball"])

    def test_a_per_model_sidecar_beats_the_shared_classes_json(self):
        path = self.write("entities.onnx")
        with open(os.path.join(self.folder, "classes.json"), "w", encoding="utf-8") as handle:
            json.dump(["wall"], handle)
        with open(os.path.join(self.folder, "entities.classes.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(["player", "enemy"], handle)
        self.assertEqual(model_classes(None, path), ["player", "enemy"])

    def test_the_argument_beats_the_sidecar(self):
        path = self.write()
        with open(os.path.join(self.folder, "classes.json"), "w", encoding="utf-8") as handle:
            json.dump(["wall"], handle)
        self.assertEqual(model_classes(["a", "b"], path), ["a", "b"])

    def test_without_a_list_the_order_is_not_guessed(self):
        # V1 and the v0.8 play.py disagree on the order: an empty list makes
        # `load_model` refuse instead of reading index 1 as the wrong team.
        self.assertEqual(model_classes(), [])


class ResolveModelTest(unittest.TestCase):
    def test_an_explicit_path_wins_and_is_marked_explicit(self):
        self.assertEqual(resolve_model("a/entities.onnx"), ("a/entities.onnx", True))

    def test_without_an_argument_the_folder_is_asked(self):
        with mock.patch("vanta.core.model.find_model", return_value="b/entities.onnx"):
            self.assertEqual(resolve_model(), ("b/entities.onnx", False))


class LoadIntoTest(unittest.TestCase):
    def test_without_a_model_the_primary_is_returned_untouched(self):
        primary = object()
        with mock.patch("vanta.core.model.find_model", return_value=None):
            self.assertIs(load_into(primary), primary)

    def test_an_explicit_missing_model_is_an_error_not_a_silent_skip(self):
        with self.assertRaises(FileNotFoundError):
            load_into(object(), model=os.path.join("nowhere", "entities.onnx"))

    def test_an_unexpected_decoder_error_is_skipped_when_auto(self):
        class InvalidProtobuf(Exception):
            pass

        primary = object()
        folder = tempfile.mkdtemp(prefix="vanta-model-")
        try:
            path = os.path.join(folder, "entities.onnx")
            with open(path, "wb") as handle:
                handle.write(b"\x00")
            with mock.patch("vanta.core.model.find_model", return_value=path), \
                    mock.patch("vanta.core.model.load_model",
                               side_effect=InvalidProtobuf("bad protobuf")):
                skipped = []
                self.assertIs(load_into(primary, on_skip=skipped.append), primary)
            self.assertIn("bad protobuf", skipped[0])
        finally:
            import shutil

            shutil.rmtree(folder, ignore_errors=True)

    def test_an_unexpected_decoder_error_becomes_a_runtime_error_when_explicit(self):
        class InvalidProtobuf(Exception):
            pass

        folder = tempfile.mkdtemp(prefix="vanta-model-")
        try:
            path = os.path.join(folder, "entities.onnx")
            with open(path, "wb") as handle:
                handle.write(b"\x00")
            with mock.patch("vanta.core.model.load_model",
                            side_effect=InvalidProtobuf("bad protobuf")):
                with self.assertRaisesRegex(RuntimeError, "bad protobuf"):
                    load_into(object(), model=path)
        finally:
            import shutil

            shutil.rmtree(folder, ignore_errors=True)

    def test_an_auto_discovered_model_that_cannot_load_is_skipped(self):
        # A half download or a missing runtime in models/ must not stop the
        # rule-based route: only a model the operator named can do that.
        primary = object()
        folder = tempfile.mkdtemp(prefix="vanta-model-")
        try:
            path = os.path.join(folder, "entities.onnx")
            with open(path, "wb") as handle:
                handle.write(b"\x00")
            with mock.patch("vanta.core.model.find_model", return_value=path):
                skipped = []
                self.assertIs(load_into(primary, on_skip=skipped.append), primary)
            self.assertEqual(len(skipped), 1)
            self.assertIn("model skipped", skipped[0])
        finally:
            import shutil

            shutil.rmtree(folder, ignore_errors=True)

    def test_an_explicit_model_without_a_class_list_is_an_error(self):
        folder = tempfile.mkdtemp(prefix="vanta-model-")
        try:
            path = os.path.join(folder, "entities.onnx")
            with open(path, "wb") as handle:
                handle.write(b"\x00")
            with self.assertRaisesRegex(ValueError, "class order"):
                load_into(object(), model=path)
        finally:
            import shutil

            shutil.rmtree(folder, ignore_errors=True)

    def test_a_real_file_needs_onnxruntime(self):
        import importlib.util

        if importlib.util.find_spec("onnxruntime") is not None:
            self.skipTest("onnxruntime is installed: this is the setup-error path")

        folder = tempfile.mkdtemp(prefix="vanta-model-")
        try:
            path = os.path.join(folder, "entities.onnx")
            with open(path, "wb") as handle:
                handle.write(b"\x00")
            with self.assertRaisesRegex(RuntimeError, "onnxruntime"):
                load_model(path, ["player", "enemy", "teammate", "wall",
                                  "bush", "ball", "gem"])
        finally:
            import shutil

            shutil.rmtree(folder, ignore_errors=True)


class DeviceLoadTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="vanta-device-")
        self.path = os.path.join(self.folder, "entities.onnx")
        with open(self.path, "wb") as handle:
            handle.write(b"not really a model")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.folder, ignore_errors=True)

    def test_load_model_forwards_the_requested_device(self):
        # CI installs the engine and the test extras, not onnxruntime. The
        # real package must not decide whether this forwarding test runs.
        with mock.patch.dict(sys.modules, {"onnxruntime": mock.MagicMock()}), \
                mock.patch("vanta.core.model.OnnxDetector") as detector:
            result = load_model(self.path, list(LIVE_CLASSES), device="dml")
        self.assertIs(result, detector.return_value)
        detector.assert_called_once_with(
            self.path, list(LIVE_CLASSES), conf=0.35, device="dml")

    def test_load_into_forwards_the_requested_device(self):
        primary = object()
        with mock.patch("vanta.core.model.find_model", return_value=self.path), \
                mock.patch("vanta.core.model.load_model",
                           return_value=object()) as loader:
            load_into(primary, classes=list(LIVE_CLASSES), device="cuda")
        loader.assert_called_once_with(self.path, list(LIVE_CLASSES),
                                       device="cuda")

    def test_a_provider_that_cannot_start_falls_back_to_cpu(self):
        from types import SimpleNamespace

        from vanta.core.runtime import CPU, RuntimeChoice
        from vanta.core.vision import OnnxDetector

        class Session:
            def get_inputs(self):
                return [SimpleNamespace(name="images", shape=[1, 3, 640, 640])]

            def get_outputs(self):
                return []

            def get_providers(self):
                return [CPU]

        calls = []

        def factory(path, providers):
            calls.append(tuple(providers))
            if len(calls) == 1:
                raise RuntimeError("DML library missing")
            return Session()

        with mock.patch("vanta.core.vision.choose_device", side_effect=[
                RuntimeChoice("dml", "dml", "DmlExecutionProvider",
                              ("DmlExecutionProvider", CPU)),
                RuntimeChoice("cpu", "cpu", CPU, (CPU,))]):
            detector = OnnxDetector(
                self.path, list(LIVE_CLASSES), device="dml",
                session_factory=factory)
        self.assertEqual(calls, [("DmlExecutionProvider", CPU), (CPU,)])
        self.assertEqual(detector.device, "cpu")
        self.assertTrue(detector.fallback)
        self.assertIn("DML library missing", detector.fallback_reason)

    def test_a_provider_that_fails_on_a_frame_reloads_on_cpu(self):
        from types import SimpleNamespace

        import numpy as np

        from vanta.core.runtime import CPU, RuntimeChoice
        from vanta.core.vision import OnnxDetector

        class Session:
            def __init__(self, fail=False, provider=CPU):
                self.fail = fail
                self.provider = provider

            def get_inputs(self):
                return [SimpleNamespace(name="images", shape=[1, 3, 640, 640])]

            def get_outputs(self):
                return []

            def get_providers(self):
                return [self.provider]

            def run(self, names, feed):
                if self.fail:
                    raise RuntimeError("GPU lost")
                return [np.zeros((1, 4 + len(LIVE_CLASSES), 2), dtype=np.float32)]

        calls = []

        def factory(path, providers):
            calls.append(tuple(providers))
            return Session(fail=len(calls) == 1, provider=providers[0])

        with mock.patch("vanta.core.vision.choose_device", side_effect=[
                RuntimeChoice("dml", "dml", "DmlExecutionProvider",
                              ("DmlExecutionProvider", CPU)),
                RuntimeChoice("cpu", "cpu", CPU, (CPU,)),
                RuntimeChoice("cpu", "cpu", CPU, (CPU,))]):
            detector = OnnxDetector(
                self.path, list(LIVE_CLASSES), device="dml",
                session_factory=factory)
            detector.detect(np.zeros((64, 64, 3), dtype=np.uint8))
        self.assertEqual(calls[0], ("DmlExecutionProvider", CPU))
        self.assertEqual(calls[-1], (CPU,))
        self.assertEqual(detector.device, "cpu")
        self.assertTrue(detector.fallback)
        self.assertIn("GPU lost", detector.fallback_reason)

    def test_the_provider_the_session_reports_wins_over_the_request(self):
        from types import SimpleNamespace

        from vanta.core.runtime import CPU, RuntimeChoice
        from vanta.core.vision import OnnxDetector

        class Session:
            def get_inputs(self):
                return [SimpleNamespace(name="images", shape=[1, 3, 640, 640])]

            def get_outputs(self):
                return []

            def get_providers(self):
                return [CPU]

        with mock.patch("vanta.core.vision.choose_device", return_value=
                        RuntimeChoice("dml", "dml", "DmlExecutionProvider",
                                      ("DmlExecutionProvider", CPU))):
            detector = OnnxDetector(
                self.path, list(LIVE_CLASSES), device="dml",
                session_factory=lambda path, providers: Session())
        self.assertEqual(detector.device, "cpu")
        self.assertEqual(detector.provider, CPU)
        self.assertTrue(detector.fallback)
        self.assertIn("CPUExecutionProvider", detector.fallback_reason)


class BuildDetectorTest(unittest.TestCase):
    def test_without_a_model_the_live_route_is_the_rule_based_detector(self):
        from vanta.core.live import build_detector
        from vanta.core.scene import SceneDetector

        with mock.patch("vanta.core.model.find_model", return_value=None):
            detector = build_detector(1280, 720, "bounty")
        self.assertIsInstance(detector, SceneDetector)
        self.assertIsNone(detector.objective)

    def test_the_mode_sets_the_objective_and_the_model_classes_arg_splits(self):
        from vanta.core.live import build_detector, model_classes_arg

        with mock.patch("vanta.core.model.find_model", return_value=None):
            ball = build_detector(1280, 720, "brawl_ball")
            gems = build_detector(1280, 720, "gem_grab")
        self.assertEqual(ball.objective, "ball")
        self.assertEqual(gems.objective, "gems")
        self.assertEqual(model_classes_arg("enemy, player"), ["enemy", "player"])
        self.assertIsNone(model_classes_arg(""))


if __name__ == "__main__":
    unittest.main()
