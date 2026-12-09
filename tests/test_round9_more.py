"""More real paths: the ledger, the pipeline report, OCR and ADB capture."""

import os
import tempfile
import unittest
from unittest import mock

import numpy as np

from vanta.core import farm, live, ocr, pipeline_bench
from vanta.core.fullauto import Screen, ScreenObservation


class LedgerTest(unittest.TestCase):
    def test_a_record_formats_every_column(self):
        record = farm.MatchRecord("2026-12-09 10:11:12", "bull", "gemGrab",
                                  result="victory", panel=True,
                                  trophies_before=100, trophies_after=108,
                                  trophy_delta=8, seconds=61.0)
        row = record.row()
        self.assertEqual(len(row), len(farm.MatchLedger.HEADER))
        self.assertEqual(row[11:15], ["100", "108", "+8", "61"])
        empty = farm.MatchRecord("", "", "").row()
        self.assertIn("n/d", empty)

    def test_start_panel_finish_and_summary(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            self.assertIsNone(ledger.panel(ScreenObservation(Screen.RESULT)))
            self.assertIsNone(ledger.finish(1.0))
            record = ledger.start("bull", "gemGrab", 100.0, trophies_before=100)
            self.assertEqual(ledger.current, record)
            done = ledger.panel(ScreenObservation(Screen.RESULT,
                                                signals={"outcome": "victory"}),
                                trophies_after=108)
            self.assertTrue(done.panel)
            self.assertEqual(done.trophy_delta, 8)
            finished = ledger.finish(130.0, reason="panel", panel=True)
            self.assertEqual(finished.seconds, 30.0)
            self.assertIsNone(ledger.finish(140.0))
            self.assertIsNone(ledger.current)
            self.assertTrue(os.path.exists(ledger.csv_path))
            self.assertTrue(os.path.exists(ledger.jsonl_path))
            self.assertIn("Farm automático", open(ledger.md_path, encoding="utf-8").read())
            summary = ledger.summary()
            self.assertEqual(summary["matches"], 1)
            self.assertEqual(summary["panels"], 1)
            self.assertEqual(summary["ocr_matches"], 1)
            again = farm.MatchLedger(root)
            self.assertEqual(len(again.rows), 1)
            self.assertEqual(again.rows[0].result, "victory")

    def test_a_failure_row_and_a_bad_existing_line(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            ledger.start("eve", "solo", 1.0)
            ledger.panel(ScreenObservation(Screen.RESULT, signals={"outcome": "loss"}))
            ledger.finish(2.0, reason="stuck", failure_state="lobby_timeout")
            summary = ledger.summary()
            self.assertEqual(summary["panel_loss_pct"], 100.0)
            self.assertEqual(summary["worst_state"], "lobby_timeout")
            self.assertEqual(summary["failures"], {"lobby_timeout": 1})
            with open(ledger.jsonl_path, "a", encoding="utf-8") as handle:
                handle.write("not json\n")
            self.assertEqual(len(farm.MatchLedger(root).rows), 1)

    def test_a_pending_match_survives_and_is_adopted(self):
        with tempfile.TemporaryDirectory() as root:
            first = farm.MatchLedger(root)
            first.start("bull", "gemGrab", 10.0, trophies_before=100)
            first.panel(ScreenObservation(Screen.RESULT,
                                          signals={"outcome": "victory"}))
            self.assertTrue(os.path.exists(first.pending_path))
            second = farm.MatchLedger(root)
            adopted = second.adopt_pending()
            self.assertIsNotNone(adopted)
            self.assertEqual(adopted.result, "victory")
            self.assertTrue(adopted.panel)
            done = second.finish(20.0, reason="result confirmed", panel=True,
                                 trophies_after=100)
            self.assertEqual(done.trophy_delta, 0)
            self.assertFalse(os.path.exists(second.pending_path))
            self.assertEqual(len(farm.MatchLedger(root).rows), 1)

    def test_a_panel_finish_without_a_known_result(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            ledger.start("", "", 0.0)
            ledger.panel(ScreenObservation(Screen.RESULT, signals={}))
            record = ledger.finish(1.0, panel=True)
            self.assertTrue(record.panel)
            self.assertEqual(record.result, "unknown")
            self.assertEqual(ledger.summary()["panels"], 1)


class PipelineReportTest(unittest.TestCase):
    def test_sizes_resize_and_fps(self):
        frame = np.zeros((480, 640, 3), np.uint8)
        self.assertIs(pipeline_bench.resize_frame(frame, 640, 480), frame)
        self.assertEqual(pipeline_bench.resize_frame(frame, 1280, 720).shape,
                         (720, 1280, 3))
        self.assertEqual(pipeline_bench.parse_sizes("native,320x240,1280x720"),
                         [None, (320, 240), (1280, 720)])
        self.assertEqual(pipeline_bench.parse_sizes("auto"), [None])
        for bad in ("", "300x200", "wide", "320x240,900"):
            with self.assertRaises(ValueError):
                pipeline_bench.parse_sizes(bad)
        self.assertIsNone(pipeline_bench._fps(None))
        self.assertIsNone(pipeline_bench._fps(0))
        self.assertEqual(pipeline_bench._fps(20.0), 50.0)

    def test_stage_metrics_and_budget(self):
        frames = [{"capture": 2.0, "total": 40.0},
                  {"capture": 4.0, "total": 20.0}]
        stages = pipeline_bench._stage_metrics(frames)
        self.assertEqual(stages["capture"]["samples"], 2)
        self.assertEqual(stages["capture"]["ms_max"], 4.0)
        self.assertIsNone(stages["map"]["ms_p50"])
        report = pipeline_bench.budget_report(frames, stages, 33.0)
        self.assertTrue(report["over"])
        self.assertEqual(report["over_frames"], 1)
        self.assertEqual(report["frames"], 2)
        self.assertEqual(report["worst_stage"], "capture")
        self.assertIn("budget 33.0 ms", report["warning"])
        under = pipeline_bench.budget_report([{"total": 1.0}], {}, 33.0)
        self.assertFalse(under["over"])
        self.assertIsNone(under["worst_stage"])
        self.assertEqual(under["warning"], "")

    def test_attach_profiler_reaches_primary_and_extra(self):
        class Node:
            def __init__(self):
                self.profile = None
                self.primary = None
                self.extra = ()

        outer, inner, extra = Node(), Node(), Node()
        outer.primary = inner
        outer.extra = (extra,)
        profiler = pipeline_bench.PipelineProfiler()
        pipeline_bench.attach_profiler(outer, profiler)
        pipeline_bench.attach_profiler(None, profiler)
        self.assertIs(outer.profile, profiler)
        self.assertIs(inner.profile, profiler)
        self.assertIs(extra.profile, profiler)

    def test_profiler_measures_and_finishes(self):
        profiler = pipeline_bench.PipelineProfiler()
        with profiler.measure("capture"):
            pass
        self.assertEqual(profiler.frames, [])
        profiler.begin()
        with profiler("capture"):
            pass
        with profiler.measure("total"):
            pass
        profiler.finish(5.0, 2.0)
        self.assertEqual(len(profiler.frames), 1)
        self.assertEqual(profiler.values("total"), [profiler.frames[0]["total"]])
        profiler.begin()
        profiler.reset()
        profiler.finish(1.0)

    def test_scenarios_and_the_two_tables(self):
        self.assertEqual(pipeline_bench.parse_scenarios("shift,band,shift"),
                         ["shift", "band"])
        with self.assertRaises(ValueError):
            pipeline_bench.parse_scenarios("")
        with self.assertRaises(ValueError):
            pipeline_bench.parse_scenarios("spin")
        budget = pipeline_bench.budget_report(
            [{"total": 50.0}],
            {"total": {"ms_p95": 50.0, "ms_max": 60.0},
             "capture": {"ms_p95": 10.0}},
            33.0)
        case = {"fixture": "match-real", "moving": "shift", "size": (640, 480),
                "frames": 2, "bar_misses": 0, "bar_extras": 0,
                "stages": {"capture": {"samples": 2, "ms_p50": 1.0,
                                       "ms_p95": 2.0, "ms_max": 3.0}},
                "budget": budget, "warnings": ["one"]}
        moving = pipeline_bench.format_moving_case(case)
        self.assertIn("shift", moving[0])
        self.assertIn("warning: one", moving[-1])
        case["stage"] = None
        case["screen"] = "match"
        case["pipeline_fps"] = 30.0
        case["stages"]["capture"]["fps"] = 500.0
        fixed = pipeline_bench.format_case(case)
        self.assertTrue(any("budget" in line for line in fixed))
        case["budget"] = dict(budget, over=False, warning="")
        self.assertTrue(any("under" in line for line in pipeline_bench.format_case(case)))

    def test_helpers_and_missing_fixture(self):
        self.assertEqual(pipeline_bench._number(None), "-")
        self.assertEqual(pipeline_bench._number(float("nan")), "-")
        self.assertEqual(pipeline_bench._number(2.5), "2.50")
        self.assertEqual(pipeline_bench._number(3), "3")
        self.assertIsNone(pipeline_bench._module_version("module_that_is_absent"))
        fixture = pipeline_bench.Fixture("missing", "/tmp/absent-frame.png")
        with self.assertRaises(pipeline_bench.ImageError):
            pipeline_bench.load_fixture(fixture)
        self.assertTrue(pipeline_bench.default_fixtures())


class OcrTest(unittest.TestCase):
    def frame(self):
        return np.full((720, 1280, 3), 40, np.uint8)

    def test_lobby_agreement_cache_and_saved_crop(self):
        calls = []

        def reader(path):
            calls.append(path)
            return "1,234"

        with tempfile.TemporaryDirectory() as root:
            reader_ocr = ocr.NumberOCR(root, runner=reader)
            self.assertEqual(reader_ocr.read_lobby(self.frame()), 1234)
            self.assertEqual(len(calls), 3)
            self.assertEqual(len(reader_ocr.last_crops), 3)
            self.assertTrue(all(path.endswith(".png") for path in reader_ocr.last_crops))
            self.assertEqual(reader_ocr.read_lobby(self.frame()), 1234)
            self.assertEqual(len(calls), 3)

    def test_result_reading_uses_the_signed_value(self):
        with tempfile.TemporaryDirectory() as root:
            reader_ocr = ocr.NumberOCR(root, runner=lambda path: "-12")
            self.assertEqual(reader_ocr.read_result_delta(self.frame()), -12)
            self.assertIsNone(reader_ocr.read_result_delta(None))

    def test_disagreement_and_unwritable_crops(self):
        values = iter(["1111", "2222", "3333"])
        with tempfile.TemporaryDirectory() as root:
            reader_ocr = ocr.NumberOCR(root, runner=lambda path: next(values, ""))
            self.assertIsNone(reader_ocr.read_lobby(self.frame()))
            self.assertIn("no agreement", reader_ocr.last_reason)
            folder = os.path.join(root, "file")
            open(folder, "w").close()
            bad = ocr.NumberOCR(root, runner=lambda path: "1", folder=folder)
            self.assertIsNone(bad.read_lobby(self.frame()))
            self.assertTrue(bad.last_error)

    def test_parse_and_rapid_text(self):
        reader = ocr.NumberOCR("/tmp/absent-vanta-root")
        parse = reader._parse
        self.assertIsNone(parse(None, signed=False))
        self.assertIsNone(parse("---", signed=True))
        self.assertEqual(parse("-7", signed=True), -7)
        self.assertIsNone(parse("-7", signed=False))
        self.assertIsNone(parse("+", signed=True))
        result = reader._rapid_text
        self.assertEqual(result(None), "")
        self.assertEqual(result([]), "")
        boxes = [([[10, 0], [20, 0], [20, 5], [10, 5]], "2"),
                 ([[1, 0], [2, 0], [2, 5], [1, 5]], "1"),
                 ("bad",)]
        self.assertEqual(result(boxes), "12")
        with mock.patch.dict(os.environ, {"VANTA_OCR": "0"}):
            self.assertFalse(ocr.ocr_available("/tmp/absent-vanta-root"))


class LiveCaptureTest(unittest.TestCase):
    def test_png_and_raw_decode_round_trip(self):
        frame = np.zeros((4, 6, 3), np.uint8)
        frame[:, :, 1] = 200
        png = live.png_bytes(frame)
        decoded = live.decode_png(png)
        self.assertEqual(decoded.shape, frame.shape)
        self.assertIsNone(live.decode_png(b""))
        self.assertIsNone(live.decode_raw(b""))
        self.assertIsNone(live.decode_raw(b"\x00" * 20))
        raw = (6).to_bytes(4, "little") + (4).to_bytes(4, "little") + \
              (3).to_bytes(4, "little") + bytes(6 * 4 * 3)
        self.assertEqual(live.decode_raw(raw).shape, (4, 6, 3))
        rgba = (1).to_bytes(4, "little") + (1).to_bytes(4, "little") + \
               (1).to_bytes(4, "little") + bytes(4)
        self.assertEqual(live.decode_raw(rgba).shape, (1, 1, 3))

    def test_adb_fields_from_patched_outputs(self):
        adb = live.Adb("/bin/adb", serial="emulator-1")
        self.assertEqual(adb.argv("shell", "ls"),
                         ["/bin/adb", "-s", "emulator-1", "shell", "ls"])
        with mock.patch.object(adb, "run", return_value=(0, "device\n")):
            self.assertEqual(adb.state(), "device")
        with mock.patch.object(adb, "run", return_value=(1, "")):
            self.assertEqual(adb.state(), "error")
        with mock.patch.object(adb, "run", return_value=(0, "Physical size: 720x1280")):
            self.assertEqual(adb.size(), (720, 1280))
        with mock.patch.object(adb, "run", return_value=(0, "Physical density: 480")):
            self.assertEqual(adb.density(), 480)
        with mock.patch.object(adb, "run", side_effect=[(0, "garbage"), (0, "1")]):
            self.assertEqual(adb.rotation(), 1)
        with mock.patch.object(adb, "run", side_effect=[(0, ""), (0, "Acme")]):
            self.assertEqual(adb.model(), "Acme")
        with mock.patch.object(adb, "run", side_effect=[(0, "123"), (0, "")]):
            self.assertEqual(adb.game_pid(), 123)
        with mock.patch.object(adb, "run", side_effect=[(1, ""), (0, "x 456 " + live.PACKAGE)]):
            self.assertEqual(adb.game_pid(), 456)
        with mock.patch.object(adb, "run", side_effect=[(1, ""), (1, "")]):
            self.assertIsNone(adb.game_pid())
        with mock.patch.object(adb, "run", return_value=(0, "weird")):
            self.assertEqual(adb.state(), "absent")

    def test_adb_sources_read_a_raw_frame_and_a_png(self):
        frame = np.full((4, 6, 3), 9, np.uint8)
        raw = (6).to_bytes(4, "little") + (4).to_bytes(4, "little") + \
              (3).to_bytes(4, "little") + bytes(6 * 4 * 3)

        class Fake:
            def __init__(self):
                self.calls = 0

            def screencap_raw(self):
                return 0, raw

            def screencap(self):
                self.calls += 1
                return 0, live.png_bytes(frame)

        source = live.AdbSource(Fake())
        self.assertEqual(source.grab().shape, (4, 6, 3))
        source.raw = False
        self.assertEqual(source.grab().shape, (4, 6, 3))

        class Bad(Fake):
            def screencap(self):
                return 1, b""

        broken = live.AdbSource(Bad())
        broken.raw = False
        with self.assertRaises(OSError):
            broken.grab()
        png = live.AdbPngSource(Fake())
        self.assertEqual(png.grab().shape, (4, 6, 3))
        self.assertEqual(png.frames, 1)
        self.assertIn("sources", png.stats())
        with self.assertRaises(OSError):
            live.AdbPngSource(Bad()).grab()


if __name__ == "__main__":
    unittest.main()
