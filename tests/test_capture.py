"""A recorded session is replayable: frames, timestamps and the real pipeline."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

from tests.test_screenvision import drawn_frame
from vanta.core import capture, recorder
from vanta.core.live import Tools


def decoder_available() -> bool:
    try:
        import cv2  # noqa: F401
        return True
    except ImportError:
        try:
            from PIL import Image  # noqa: F401
            return True
        except ImportError:
            return False


DECODER = decoder_available()


class TickingClock:
    """A clock that moves every time it is asked, for reproducible stamps."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.01
        return self.t


class FrameSource:
    name = "test source"

    def __init__(self, frames):
        self.frames = list(frames)
        self.index = 0
        self.closed = False

    def grab(self):
        frame = self.frames[self.index]
        self.index += 1
        return frame

    def close(self):
        self.closed = True


class InterruptingSource(FrameSource):
    def grab(self):
        if self.index >= 1:
            raise KeyboardInterrupt
        return super().grab()


class FailingSource:
    name = "failing source"

    def __init__(self, first=None):
        self.first = first
        self.n = 0

    def grab(self):
        self.n += 1
        if self.first is None or self.n > 1:
            raise OSError("adb: device offline")
        return self.first


def write_session(folder, images, times):
    frames = []
    for index, image in enumerate(images):
        rows, width, height = recorder._rows(image)
        name = "frame-%05d.png" % index
        recorder.write_png(os.path.join(folder, name), rows, width, height)
        frames.append({"file": name, "t": float(times[index]),
                       "width": width, "height": height})
    with open(os.path.join(folder, capture.MANIFEST), "w",
              encoding="utf-8") as handle:
        json.dump({"version": 1, "tool": "vanta capture", "source": "test",
                   "started_at": "2026-12-07T00:00:00+00:00", "fps": 1.0,
                   "seconds": 1.0, "frames": frames, "notes": []}, handle)
    return frames


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="vanta-record-")
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def test_a_session_keeps_frames_size_and_increasing_timestamps(self):
        if not DECODER:
            self.skipTest("reading a recorded PNG needs OpenCV or Pillow")
        source = FrameSource([drawn_frame(640, 360), drawn_frame(1280, 720)])
        clock = TickingClock()
        manifest = capture.record_session(source, self.folder, seconds=0,
                                          fps=1000, max_frames=2,
                                          clock=clock, sleep=lambda _: None)
        self.assertEqual(len(manifest["frames"]), 2)
        self.assertEqual(manifest["source"], "test source")
        times = [entry["t"] for entry in manifest["frames"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual(len(set(times)), 2)
        self.assertEqual(manifest["frames"][1]["width"], 1280)
        self.assertTrue(os.path.exists(
            os.path.join(self.folder, manifest["frames"][0]["file"])))
        on_disk = capture.read_manifest(self.folder)
        self.assertEqual(on_disk["frames"], manifest["frames"])
        frames = capture.frames_from(self.folder)
        self.assertEqual(frames[0].shape, (360, 640, 3))
        self.assertTrue(np.array_equal(frames[1], drawn_frame(1280, 720)),
                        "the PNG round trip is lossless and stays BGR")

    def test_an_offline_source_ends_the_tape_with_its_reason(self):
        source = FailingSource(drawn_frame(640, 360))
        manifest = capture.record_session(source, self.folder, seconds=0,
                                          max_frames=10, fps=1000,
                                          clock=TickingClock(),
                                          sleep=lambda _: None)
        self.assertEqual(len(manifest["frames"]), 1)
        self.assertTrue(manifest["errors"])
        self.assertIn("device offline", manifest["errors"][-1])
        self.assertEqual(len(capture.read_manifest(self.folder)["frames"]), 1,
                         "the manifest was saved before the failure")

    def test_a_take_that_fails_before_its_first_frame_says_why(self):
        source = FailingSource()
        manifest = capture.record_session(source, self.folder, seconds=0,
                                          max_frames=2, fps=1000,
                                          clock=TickingClock(),
                                          sleep=lambda _: None)
        self.assertEqual(manifest["frames"], [])
        self.assertIn("device offline", manifest["errors"][0])
        with self.assertRaises(OSError) as caught:
            capture.read_manifest(self.folder)
        self.assertIn("has no frames", str(caught.exception))
        self.assertIn("device offline", str(caught.exception))

    def test_invalid_rates_are_an_exit_code_not_a_traceback(self):
        for flag, value in (("--fps", "0"), ("--seconds", "-1"),
                            ("--max-frames", "-1")):
            error = io.StringIO()
            with mock.patch.object(capture, "find_tools") as finder, \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(error):
                code = capture.main(["--record", "--out", self.folder,
                                     flag, value])
            self.assertEqual(code, 6)
            self.assertIn("capture:", error.getvalue())
            finder.assert_not_called()

    def test_an_interrupted_recording_keeps_its_frames_and_says_so(self):
        source = InterruptingSource([drawn_frame(320, 240)])
        manifest = capture.record_session(source, self.folder, seconds=0,
                                          max_frames=3, fps=1000,
                                          clock=TickingClock(),
                                          sleep=lambda _: None)
        self.assertEqual(len(manifest["frames"]), 1)
        self.assertIn("interrupted", manifest["errors"][0])

    def test_a_disk_error_ends_the_take_with_a_partial_session(self):
        source = FrameSource([drawn_frame(320, 240)] * 2)
        with mock.patch.object(recorder, "write_png",
                               side_effect=[None, OSError("disk full")]):
            manifest = capture.record_session(source, self.folder, seconds=0,
                                              max_frames=2, fps=1000,
                                              clock=TickingClock(),
                                              sleep=lambda _: None)
        self.assertEqual(len(manifest["frames"]), 1)
        self.assertIn("disk full", manifest["errors"][0])

    def test_the_timestamp_is_the_grab_not_the_png_write(self):
        source = FrameSource([drawn_frame(320, 240)])
        clock = TickingClock()

        def slow_write(*_args, **_kwargs):
            clock.t += 0.5

        with mock.patch.object(recorder, "write_png", side_effect=slow_write):
            manifest = capture.record_session(
                source, self.folder, seconds=0, max_frames=1, fps=1000,
                clock=clock, sleep=lambda _: None)
        self.assertLess(manifest["frames"][0]["t"], 0.1,
                        "the write delay must not move the frame's time")

    def test_a_manifest_that_is_missing_or_empty_is_refused(self):
        with self.assertRaises(OSError) as caught:
            capture.read_manifest(self.folder)
        self.assertIn(capture.MANIFEST, str(caught.exception))
        for payload in ("{", json.dumps({"version": 99, "frames": []}),
                        json.dumps({"version": 1, "frames": []})):
            with open(os.path.join(self.folder, capture.MANIFEST), "w",
                      encoding="utf-8") as handle:
                handle.write(payload)
            with self.assertRaises(OSError):
                capture.read_manifest(self.folder)

    def test_record_cli_writes_a_session_and_closes_the_source(self):
        source = FrameSource([drawn_frame(320, 240)])
        out = io.StringIO()
        with mock.patch.object(capture, "find_tools", return_value=Tools()), \
                mock.patch.object(capture, "open_capture",
                                  return_value=(source, "window",
                                                ["window: fallback note"])), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = capture.main(["--record", "--out", self.folder,
                                 "--seconds", "0", "--max-frames", "1"])
        self.assertEqual(code, 0)
        self.assertTrue(source.closed)
        self.assertIn("wrote 1 frames", out.getvalue())
        self.assertIn("window: fallback note", out.getvalue())
        self.assertEqual(len(capture.read_manifest(self.folder)["frames"]), 1)

    def test_a_partial_record_exits_nonzero_but_keeps_the_frames(self):
        source = FailingSource(drawn_frame(320, 240))
        error = io.StringIO()
        with mock.patch.object(capture, "find_tools", return_value=Tools()), \
                mock.patch.object(capture, "open_capture",
                                  return_value=(source, "window", [])), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(error):
            code = capture.main(["--record", "--out", self.folder,
                                 "--seconds", "0", "--max-frames", "2"])
        self.assertEqual(code, 5)
        self.assertIn("device offline", error.getvalue())
        self.assertEqual(len(capture.read_manifest(self.folder)["frames"]), 1)

    def test_record_cli_reports_every_reason_when_no_source_works(self):
        error = io.StringIO()
        with mock.patch.object(capture, "find_tools", return_value=Tools()), \
                mock.patch.object(capture, "open_capture",
                                  return_value=(None, None,
                                                ["window: no window",
                                                 "adb: no adb"])), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(error):
            code = capture.main(["--record", "--out", self.folder])
        self.assertEqual(code, 4)
        self.assertIn("window: no window", error.getvalue())
        self.assertIn("adb: no adb", error.getvalue())


class ReplayTest(unittest.TestCase):
    def setUp(self):
        if not DECODER:
            self.skipTest("replaying a session needs OpenCV or Pillow")
        self.folder = tempfile.mkdtemp(prefix="vanta-replay-")
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def replay(self, images, times):
        write_session(self.folder, images, times)
        out = io.StringIO()
        result = capture.replay_session(self.folder, playstyle="universal",
                                        out=out)
        return result, out.getvalue().splitlines()

    def test_a_menu_frame_then_a_match_frame_prints_every_field(self):
        result, lines = self.replay(
            [np.zeros((720, 1280, 3), dtype=np.uint8),
             drawn_frame(1280, 720), drawn_frame(1280, 720)],
            [0.0, 1.0, 2.0])
        self.assertEqual(result["frames"], 3)
        first, second, third = lines[1], lines[2], lines[3]
        self.assertIn("#000", first)
        self.assertIn("stage unknown", first)
        self.assertIn("screen no_match", first)
        self.assertIn("walls 0", first)
        self.assertIn("cmd none", first)
        self.assertIn("#001", second)
        self.assertIn("stage match", second)
        self.assertIn("screen match", second)
        self.assertIn("hp ", second)
        self.assertIn("ammo ", second)
        self.assertIn("super ", second)
        self.assertIn("clock ", second)
        self.assertIn("walls ", second)
        # A live shadow run humanizes: the first match decision is held for
        # 120-220 ms, so the command lands on the next frame, not this one.
        self.assertIn("cmd none", second)
        self.assertNotIn("cmd none", third, "the held command is sent here")
        summary = next(line for line in lines if line.startswith("summary:"))
        self.assertIn("no input", summary)
        self.assertIn("1 commands", summary)

    def test_a_rotated_frame_is_not_read_until_the_new_geometry_is_adopted(self):
        result, lines = self.replay(
            [drawn_frame(1280, 720), np.zeros((1280, 720, 3), dtype=np.uint8),
             np.zeros((1280, 720, 3), dtype=np.uint8)], [0.0, 1.0, 2.0])
        mismatch, after = lines[2], lines[3]
        self.assertIn("geometry_mismatch (720x1280 while 1280x720 is active)",
                      mismatch)
        self.assertIn("screen n/a (geometry_mismatch)", mismatch)
        self.assertIn("hp n/a (geometry_mismatch)", mismatch)
        self.assertIn("walls n/a", mismatch)
        self.assertIn("cmd none", mismatch)
        self.assertIn("stage match (held)", mismatch)
        self.assertIn("geometry ok 720x1280", after)
        self.assertNotIn("geometry_mismatch", after)
        self.assertEqual(result["geometry"],
                         [(1, "720x1280 while 1280x720 is active")])

    def test_named_menu_screens_keep_their_own_name(self):
        from tests.test_fullauto import lobby_frame, result_frame

        result, lines = self.replay([lobby_frame(), result_frame()], [0.0, 1.0])
        self.assertIn("screen lobby ", lines[1])
        self.assertIn("screen result ", lines[2])
        self.assertEqual(result["frames"], 2)

    def test_a_corrupt_manifest_is_an_exit_code_not_a_traceback(self):
        for frames in ([{"file": 3, "t": 0.0}],
                       [{"file": "frame-00000.png", "t": float("nan")}]):
            with open(os.path.join(self.folder, capture.MANIFEST), "w",
                      encoding="utf-8") as handle:
                json.dump({"version": 1, "frames": frames}, handle)
            with self.assertRaises(OSError):
                capture.read_manifest(self.folder)
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(capture.main(["--replay", self.folder]), 4)

    def test_a_missing_session_is_an_exit_code_not_a_traceback(self):
        error = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(error):
            code = capture.main(["--replay",
                                 os.path.join(self.folder, "missing")])
        self.assertEqual(code, 4)
        self.assertIn("not a folder", error.getvalue())

    def test_replay_cli_returns_zero_on_a_real_session(self):
        write_session(self.folder, [drawn_frame(640, 360)], [0.0])
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = capture.main(["--replay", self.folder,
                                 "--playstyle", "universal"])
        self.assertEqual(code, 0)

    def test_record_without_out_is_an_argument_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                capture.main(["--record"])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
