"""The pipeline bench's own contract: timers, sizes, budget and NMS.

The heavy path needs a model and real fixtures, and is exercised by
`vanta bench --pipeline`; these tests pin the parts that must not drift.
"""
import os
import tempfile
import unittest
from unittest.mock import patch

from vanta.core.pipeline_bench import (
    Fixture,
    ImageError,
    MovingSource,
    PipelineProfiler,
    _aggregate,
    _provider_row,
    _stage_metrics,
    attach_profiler,
    budget_report,
    format_case,
    format_moving_case,
    parse_scenarios,
    parse_sizes,
    run_pipeline_bench,
)
from vanta.core.screenvision import Bar
from vanta.core.vision import Detection, Rect, _nms_python, nms


class ProfilerTest(unittest.TestCase):
    def test_stages_add_up_within_one_frame_and_step_is_separate(self):
        profiler = PipelineProfiler()
        profiler.begin()
        with profiler("bars"):
            pass
        with profiler("bars"):
            pass
        with profiler("screen"):
            pass
        profiler.finish(12.0, 9.0)
        frame = profiler.frames[0]
        self.assertEqual(frame["total"], 12.0)
        self.assertEqual(frame["step"], 9.0)
        self.assertGreaterEqual(frame["bars"], 0.0)
        self.assertIn("screen", frame)
        self.assertEqual(len(profiler.values("bars")), 1)

    def test_measure_outside_a_frame_is_a_no_op(self):
        profiler = PipelineProfiler()
        with profiler("capture"):
            pass
        self.assertEqual(profiler.frames, [])

    def test_reset_drops_the_frames(self):
        profiler = PipelineProfiler()
        profiler.begin()
        profiler.finish(1.0)
        profiler.reset()
        self.assertEqual(profiler.frames, [])


class SizesTest(unittest.TestCase):
    def test_sizes_and_native(self):
        self.assertEqual(parse_sizes("1920x1080, 1280x720,native"),
                         [(1920, 1080), (1280, 720), None])

    def test_invalid_size_is_named(self):
        with self.assertRaises(ValueError):
            parse_sizes("big")
        with self.assertRaises(ValueError):
            parse_sizes("100x100")


class BudgetTest(unittest.TestCase):
    def stages(self, total_p95=40.0, total_max=50.0):
        return {
            "total": {"samples": 2, "ms_p50": 20.0, "ms_p95": total_p95,
                      "ms_max": total_max},
            "model": {"samples": 2, "ms_p95": 25.0},
            "screen": {"samples": 2, "ms_p95": 8.0},
        }

    def test_over_budget_names_the_worst_stage(self):
        report = budget_report([{"total": 10.0}, {"total": 40.0}],
                               self.stages(), 33.3)
        self.assertTrue(report["over"])
        self.assertEqual(report["over_frames"], 1)
        self.assertEqual(report["worst_stage"], "model")
        self.assertIn("33.3 ms", report["warning"])
        self.assertIn("model", report["warning"])

    def test_the_budget_measures_the_whole_frame(self):
        stages = self.stages()
        stages["step"] = {"samples": 2, "ms_p95": 30.0, "ms_max": 30.0}
        report = budget_report([{"step": 30.0, "total": 40.0}],
                               stages, 33.3)
        self.assertEqual(report["measured"], "total")
        self.assertTrue(report["over"])

    def test_under_budget_has_no_warning(self):
        report = budget_report([{"total": 10.0}, {"total": 12.0}],
                               self.stages(12.0, 13.0), 33.3)
        self.assertFalse(report["over"])
        self.assertEqual(report["warning"], "")
        self.assertFalse(report["p95_over"])


class NmsTest(unittest.TestCase):
    def test_vectorised_nms_matches_the_greedy_loop(self):
        boxes = [
            Detection("enemy", Rect(0, 0, 10, 10), 0.9),
            Detection("enemy", Rect(1, 1, 11, 11), 0.8),
            Detection("enemy", Rect(40, 40, 50, 50), 0.7),
            Detection("wall", Rect(0, 0, 10, 10), 0.6),
            Detection("wall", Rect(0, 0, 10, 10), 0.6),
        ]
        expected = []
        by_class = {}
        for det in boxes:
            by_class.setdefault(det.cls, []).append(det)
        for items in by_class.values():
            expected.extend(_nms_python(items, 0.45))
        self.assertEqual([(d.cls, d.score, d.box) for d in nms(boxes)],
                         [(d.cls, d.score, d.box) for d in expected])


class PlumbingTest(unittest.TestCase):
    def test_stage_metrics_skip_stages_that_did_not_run(self):
        metrics = _stage_metrics([{"capture": 0.0, "total": 10.0}])
        self.assertEqual(metrics["capture"]["samples"], 1)
        self.assertEqual(metrics["total"]["ms_p50"], 10.0)
        self.assertEqual(metrics["hud"]["samples"], 0)

    def test_aggregate_keeps_every_frame(self):
        frames = [{"capture": 0.0, "detect": 4.0, "total": 5.0},
                  {"capture": 0.0, "detect": 6.0, "total": 7.0}]
        aggregate = _aggregate([{"_frames": frames}])
        self.assertEqual(aggregate["frames"], 2)
        self.assertEqual(aggregate["detect"]["ms_p50"], 4.0)

    def test_provider_row_carries_the_fallback(self):
        row = _provider_row({
            "fixture": "x", "size": [1280, 720],
            "inference": {"device": "cpu", "provider": "CPUExecutionProvider",
                          "requested_device": "dml", "fallback": True,
                          "fallback_reason": "no dml", "samples": 1,
                          "ms_mean": 1.0, "ms_p50": 1.0, "ms_p95": 1.0,
                          "ms_max": 1.0, "fps": 1000.0},
        })
        self.assertEqual(row["provider"], "CPUExecutionProvider")
        self.assertTrue(row["fallback"])

    def test_attach_profiler_reaches_the_primary(self):
        class Fake:
            profile = None

        primary, wrapper = Fake(), Fake()
        wrapper.primary = primary
        profiler = PipelineProfiler()
        attach_profiler(wrapper, profiler)
        self.assertIs(wrapper.profile, profiler)
        self.assertIs(primary.profile, profiler)

    def test_no_readable_fixture_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Fixture("missing", os.path.join(folder, "missing.png"))
            with self.assertRaises(ImageError):
                run_pipeline_bench([fixture], sizes=[(1280, 720)], out=None,
                                   log=lambda *_: None)


class RunnerTest(unittest.TestCase):
    def test_run_collects_cases_and_uses_the_model_metric(self):
        frames = [{"capture": 0.0, "detect": 8.0, "model": 5.0,
                   "screen": 2.0, "step": 10.0, "total": 12.0}]
        stages = _stage_metrics(frames)
        case = {
            "fixture": "fake", "size": [1280, 720], "stage": "match",
            "screen": "match", "frames": 1, "seconds": 0.1,
            "pipeline_fps": 100.0,
            "walls": 0, "bushes": 0, "bars": 0, "warnings": [],
            "stages": stages, "_frames": frames,
            "budget": {"measured": "step", "over": False,
                       "over_frames": 0, "frames": 1, "worst_stage": "model",
                       "worst_ms_p95": 5.0, "detail": [], "warning": ""},
            "inference": {"device": "dml", "provider": "DmlExecutionProvider",
                          "requested_device": "auto", "fallback": False,
                          "fallback_reason": None, "samples": 1,
                          "ms_mean": 5.0, "ms_p50": 5.0, "ms_p95": 5.0,
                          "ms_max": 5.0, "fps": 200.0},
            "capture": {}, "input": {},
        }
        fixture = Fixture("fake", os.path.join(tempfile.gettempdir(), "fake.png"))
        with patch("vanta.core.pipeline_bench.load_fixture",
                   return_value=object()), patch(
                       "vanta.core.pipeline_bench.run_case", return_value=case):
            result = run_pipeline_bench([fixture], sizes=[(1280, 720)],
                                        out=None, log=lambda *_: None)
        self.assertEqual(result["frames"], 1)
        self.assertEqual(result["inference"]["ms_p50"], 5.0)
        self.assertEqual(result["providers"][0]["provider"],
                         "DmlExecutionProvider")
        self.assertNotIn("_frames", result["cases"][0])


class MovingReplayTest(unittest.TestCase):
    def source(self, scenario):
        import numpy as np

        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        frame[:] = (40, 80, 120)
        frame[:, ::2] = (200, 30, 10)
        frame[::3, :] = (10, 160, 60)
        bar = Bar(Rect(50, 20, 100, 28), False)
        return MovingSource(frame, [bar], scenario, 160, 120)

    def test_shift_is_deterministic_and_moves_by_subpixels(self):
        try:
            import cv2  # noqa: F401
        except ImportError:
            self.skipTest("needs opencv")
        first, second = self.source("shift"), self.source("shift")
        a = [first.grab() for _ in range(4)]
        b = [second.grab() for _ in range(4)]
        for left, right in zip(a, b, strict=True):
            self.assertTrue((left == right).all())
        self.assertFalse((a[1] == a[0]).all())
        self.assertEqual(first.last_expected, 1)

    def test_band_moves_vertically(self):
        try:
            import cv2  # noqa: F401
        except ImportError:
            self.skipTest("needs opencv")
        source = self.source("band")
        source.grab()
        source.grab()
        self.assertFalse((source.frame == source.base).all())

    def test_band_clears_the_cached_pad(self):
        from vanta.core.pipeline_bench import BAND_AMPLITUDE
        from vanta.core.screenvision import BAND_PAD, DETECT_SCALE

        self.assertGreater(BAND_AMPLITUDE, 2 * BAND_PAD * DETECT_SCALE,
                           "a smaller shift stays inside the cached band")
        try:
            import cv2  # noqa: F401
        except ImportError:
            self.skipTest("needs opencv")
        source = self.source("band")
        offsets = []
        for _ in range(12):
            source.grab()
            offsets.append(abs(source.last_dy))
        self.assertGreater(max(offsets), 2 * BAND_PAD * DETECT_SCALE)

    def test_band_is_reacquired_after_it_leaves_the_cached_band(self):
        try:
            from tests.test_screenvision import drawn_frame
        except ImportError:
            self.skipTest("needs the drawn fixture")
        from vanta.core.pipeline_bench import MovingSource
        from vanta.core.screenvision import BarDetector, find_bars

        frame = drawn_frame(1280, 720)
        if frame is None:
            self.skipTest("needs numpy")
        detector = BarDetector(1280, 720)
        bars = find_bars(frame)
        self.assertGreaterEqual(len(bars), 2)
        detector.detect(frame)
        source = MovingSource(frame, bars, "band", 1280, 720)
        for _ in range(15):
            moved = source.grab()
            detector.detect(moved)
        self.assertGreater(abs(source.last_dy), 40.0)
        self.assertEqual(
            sorted((bar.kind, round(bar.rect.y1)) for bar in detector.bars),
            sorted((bar.kind, round(bar.rect.y1)) for bar in find_bars(moved)),
            "the stripe cycle finds both bars at their new rows")

    def test_leave_hides_the_picked_bar_after_the_phase(self):
        source = self.source("leave")
        for _ in range(46):
            source.grab()
        self.assertEqual(source.last_expected, 0)
        self.assertFalse((source.frame == source.base).all())

    def test_leave_refuses_a_frame_with_only_the_player(self):
        import numpy as np

        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        player = Bar(Rect(70, 45, 90, 53), True, pips=1)
        with self.assertRaises(ValueError):
            MovingSource(frame, [player], "leave", 160, 120)

    def test_scenarios_are_checked(self):
        self.assertEqual(parse_scenarios("shift,leave,band"),
                         ["shift", "leave", "band"])
        with self.assertRaises(ValueError):
            parse_scenarios("shift,nope")

    def test_the_moving_table_names_the_scenario_and_both_mismatch_kinds(self):
        case = {
            "fixture": "x", "moving": "leave", "size": [1280, 720],
            "frames": 30, "bar_misses": 0, "bar_extras": 2,
            "stages": {"total": {"samples": 30, "ms_p50": 20.0,
                                "ms_p95": 21.0, "ms_max": 22.0}},
            "budget": {"ms": 33.3, "over": False, "over_frames": 0,
                       "frames": 30, "worst_stage": "map",
                       "worst_ms_p95": 10.0},
            "warnings": [],
        }
        lines = format_moving_case(case)
        self.assertIn("leave", lines[0])
        self.assertIn("0 bar misses", lines[0])
        self.assertIn("2 extras", lines[0])


class FormatTest(unittest.TestCase):
    def test_a_case_renders_every_present_stage(self):
        stages = {
            "capture": {"samples": 2, "ms_p50": 0.0, "ms_p95": 0.0,
                        "ms_max": 0.0, "fps": None},
            "total": {"samples": 2, "ms_p50": 20.0, "ms_p95": 21.0,
                      "ms_max": 22.0, "fps": 50.0},
        }
        case = {
            "fixture": "x", "size": [1280, 720], "stage": "match",
            "screen": "match", "frames": 2, "pipeline_fps": 50.0,
            "stages": stages, "warnings": [],
            "budget": {"ms": 33.3, "over": False, "over_frames": 0,
                       "frames": 2, "worst_stage": "total",
                       "worst_ms_p95": 21.0},
        }
        lines = format_case(case)
        self.assertTrue(any("total" in line for line in lines))
        self.assertTrue(any("budget 33.3 ms: under" in line for line in lines))

    def test_over_budget_prints_the_top_four_detail(self):
        case = {
            "fixture": "x", "size": [1280, 720], "stage": "match",
            "screen": "match", "frames": 2, "pipeline_fps": 50.0,
            "stages": {"step": {"samples": 2, "ms_p50": 40.0,
                               "ms_p95": 42.0, "ms_max": 43.0, "fps": 25.0}},
            "warnings": [],
            "budget": {"ms": 33.3, "over": True, "over_frames": 2,
                       "frames": 2, "worst_stage": "bars",
                       "worst_ms_p95": 20.0,
                       "detail": [{"stage": "bars", "ms_p95": 20.0},
                                  {"stage": "map", "ms_p95": 10.0}]},
        }
        lines = format_case(case)
        self.assertTrue(any("detail: bars 20.0, map 10.0" in line
                            for line in lines))
        self.assertTrue(any("OVER on 2/2" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
