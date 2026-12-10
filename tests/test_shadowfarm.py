"""The shadow frame harness: sorted load, timing, log and error limits."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

from vanta.core.shadowfarm import (
    ShadowActions,
    ShadowClock,
    load_frames,
    main,
    replay,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write_png(path, size=(8, 6), color=(255, 0, 0)):
    Image.new("RGB", size, color).save(path)


class LoadFramesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = self.tmp.name

    def test_load_sorts_pngs_and_reports_an_unreadable_one(self):
        write_png(os.path.join(self.folder, "b.png"))
        write_png(os.path.join(self.folder, "a.png"))
        with open(os.path.join(self.folder, "note.txt"), "w") as handle:
            handle.write("not a frame")
        with open(os.path.join(self.folder, "bad.png"), "wb") as handle:
            handle.write(b"not a png")
        report = {}
        frames = load_frames(self.folder, report=report)
        self.assertEqual([name for name, _frame in frames],
                         ["a.png", "b.png"])
        self.assertEqual([item["name"] for item in report["skipped"]],
                         ["bad.png"])
        self.assertIsNone(report["reason"])

    def test_prefix_and_limit_keep_the_name_order(self):
        for name in ("one-1.png", "one-2.png", "one-3.png", "two-1.png"):
            write_png(os.path.join(self.folder, name))
        frames = load_frames(self.folder, prefix="one-", limit=2)
        self.assertEqual([name for name, _frame in frames],
                         ["one-1.png", "one-2.png"])

    def test_a_missing_folder_is_reported_not_raised(self):
        report = {}
        frames = load_frames(os.path.join(self.folder, "absent"),
                             report=report)
        self.assertEqual(frames, [])
        self.assertTrue(report["reason"])

    def test_a_png_arrives_as_bgr(self):
        write_png(os.path.join(self.folder, "red.png"), color=(255, 0, 0))
        frames = load_frames(self.folder)
        self.assertEqual(len(frames), 1)
        frame = frames[0][1]
        self.assertEqual(tuple(frame[0, 0]), (0, 0, 255))


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = self.tmp.name

    def frames(self, count=3):
        names = []
        for index in range(count):
            name = "frame-%02d.png" % index
            write_png(os.path.join(self.folder, name))
            names.append(name)
        return load_frames(self.folder)

    def test_step_timing_and_summary(self):
        seen = []
        clock = ShadowClock()
        summary = replay(self.frames(), lambda frame, now: seen.append(now),
                         step=0.5, clock=clock)
        self.assertEqual(seen, [0.0, 0.5, 1.0])
        self.assertEqual(summary["frames"], 3)
        self.assertEqual(summary["loaded"], 3)
        self.assertEqual(summary["seconds"], 1.0)
        self.assertEqual(summary["errors"], [])
        self.assertIsNone(summary["stopped_reason"])

    def test_events_jsonl_has_one_line_per_observation(self):
        path = os.path.join(self.tmp.name, "out", "events.jsonl")
        summary = replay(self.frames(2), lambda frame, now: {"n": int(now * 2)},
                         events_path=path)
        with open(path, encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle if line.strip()]
        self.assertEqual(summary["frames"], 2)
        self.assertEqual([line["index"] for line in lines], [0, 1])
        self.assertEqual(lines[0]["result"], {"n": 0})
        self.assertEqual(lines[1]["t"], 0.5)
        self.assertIn("name", lines[0])

    def test_one_error_is_recorded_and_the_replay_continues(self):
        def observe(frame, now):
            if now == 0.5:
                raise RuntimeError("bad frame")
            return "ok"

        summary = replay(self.frames(), observe)
        self.assertEqual(summary["frames"], 2)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertEqual(summary["errors"][0]["error"], "bad frame")
        self.assertIsNone(summary["stopped_reason"])

    def test_three_consecutive_errors_stop_cleanly(self):
        def observe(frame, now):
            raise RuntimeError("always")

        summary = replay(self.frames(5), observe)
        self.assertEqual(summary["frames"], 0)
        self.assertEqual(len(summary["errors"]), 3)
        self.assertIn("three consecutive", summary["stopped_reason"])
        self.assertEqual(summary["loaded"], 5)

    def test_no_frames_is_a_clean_summary(self):
        summary = replay([], lambda frame, now: "never")
        self.assertEqual(summary["frames"], 0)
        self.assertEqual(summary["seconds"], 0.0)


class ShadowActionsTest(unittest.TestCase):
    def test_every_action_records_and_returns_true(self):
        actions = ShadowActions()
        self.assertTrue(actions.play())
        self.assertTrue(actions.confirm())
        self.assertTrue(actions.pick_confirm((0.5, 0.9)))
        self.assertTrue(actions.continue_result())
        self.assertTrue(actions.result_again())
        self.assertTrue(actions.requeue())
        self.assertTrue(actions.dismiss_dialog())
        self.assertTrue(actions.back_to_lobby())
        self.assertTrue(actions.back_hard())
        self.assertTrue(actions.restart_app())
        self.assertTrue(actions.home())
        self.assertTrue(actions.cancel_exit())
        self.assertTrue(actions.choose_brawler("bull", (0.3, 0.5)))
        self.assertTrue(actions.nudge(True))
        self.assertTrue(actions.attack())
        self.assertTrue(actions.result_center())
        self.assertEqual(actions.calls[0], "play")
        self.assertIn("choose:bull", actions.calls)
        self.assertIn("nudge:match", actions.calls)
        self.assertEqual(actions.points, [(0.5, 0.9), (0.3, 0.5)])


class PurityTest(unittest.TestCase):
    def test_importing_the_harness_loads_no_device_module(self):
        code = ("import sys; import vanta.core.shadowfarm; "
                "print('vanta.core.live' in sys.modules or "
                "'vanta.core.farm' in sys.modules)")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True,
            cwd=ROOT, creationflags=flags, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "False")


class MainTest(unittest.TestCase):
    def test_main_reads_frames_and_writes_the_log(self):
        with tempfile.TemporaryDirectory() as folder:
            write_png(os.path.join(folder, "a.png"))
            write_png(os.path.join(folder, "b.png"))
            out = os.path.join(folder, "events.jsonl")
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(["--frames", folder, "--out", out,
                             "--step", "0.25"])
            self.assertEqual(code, 0)
            with open(out, encoding="utf-8") as handle:
                self.assertEqual(len(handle.readlines()), 2)

    def test_main_exits_4_when_nothing_loads(self):
        with tempfile.TemporaryDirectory() as folder:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--frames", folder]), 4)


if __name__ == "__main__":
    unittest.main()
