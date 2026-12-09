"""The viewport gate, the window source contract and the fallback reasons."""
import unittest
from unittest import mock

import numpy as np

from vanta.core import live
from vanta.core.fullauto import Screen
from vanta.core.gate import GEOMETRY_MISMATCH, OK
from vanta.core.geometry_gate import GeometryGate
from vanta.core.live import Layout, LiveSession, ShadowDevice, Tools, WindowSource, open_capture
from vanta.core.loop import Bot, GeometryError
from vanta.core.sandbox import Playstyle
from vanta.core.scene import SceneDetector


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Frames:
    def __init__(self, frames):
        self.frames = list(frames)
        self.index = 0

    def grab(self):
        frame = self.frames[self.index]
        self.index += 1
        return frame


class CountingDetector:
    def __init__(self):
        self.n = 0
        self.rescaled = []

    def detect(self, frame):
        self.n += 1
        return []

    def rescale(self, width, height):
        self.rescaled.append((width, height))


class Device:
    def __init__(self):
        self.moves = []

    def move(self, origin, movement, radius=100.0):
        self.moves.append((origin, movement))

    def tap(self, x, y):
        pass

    def ability(self, center, angle=None, rng=None, reach=120.0):
        pass


def playstyle(code: str) -> Playstyle:
    song = Playstyle(path="<test>")
    song.code = compile(code, "<test>", "exec")
    return song


MOVE = "movement = (10.0, 0.0)\n"


def blank(width, height):
    return np.zeros((height, width, 3), dtype=np.uint8)


def make_bot(frames, layout=True, enforce=False):
    return Bot(playstyle(MOVE), Frames(frames), CountingDetector(), Device(),
               humanize=False, clock=Clock(),
               layout=Layout() if layout else None,
               enforce_viewport=enforce)


class GeometryGateTest(unittest.TestCase):
    def test_the_first_frame_adopts_its_geometry(self):
        gate = GeometryGate()
        reading = gate.check(1920, 1080)
        self.assertTrue(reading.ok)
        self.assertEqual(gate.active, (1920, 1080))

    def test_the_same_size_stays_ok(self):
        gate = GeometryGate(1280, 720)
        self.assertTrue(gate.check(1280, 720).ok)

    def test_rotation_is_a_mismatch_with_its_reason(self):
        gate = GeometryGate(1920, 1080)
        reading = gate.check(1080, 1920)
        self.assertFalse(reading.ok)
        self.assertEqual(reading.reason, GEOMETRY_MISMATCH)
        self.assertIn("1080x1920", reading.detail)
        self.assertIn("1920x1080", reading.detail)
        self.assertEqual(gate.active, (1920, 1080), "the active geometry is kept")

    def test_resolve_adopts_the_pending_size(self):
        gate = GeometryGate(1280, 720)
        gate.check(720, 1280)
        self.assertTrue(gate.resolve())
        self.assertEqual(gate.active, (720, 1280))
        self.assertTrue(gate.check(720, 1280).ok)
        self.assertFalse(gate.resolve())


class BotGeometryTest(unittest.TestCase):
    def test_a_rotated_frame_reads_nothing_and_the_next_reads_again(self):
        bot = make_bot([blank(1280, 720), blank(720, 1280), blank(720, 1280)])
        bot.step(now=0.0)
        self.assertEqual(bot.detector.n, 1)
        self.assertEqual(len(bot.device.moves), 1)
        self.assertEqual(bot.last_geometry_reason, OK)

        bot.step(now=1.0)
        self.assertEqual(bot.last_geometry_reason, GEOMETRY_MISMATCH)
        self.assertEqual(bot.detector.n, 1, "the mismatch frame is not detected")
        self.assertEqual(len(bot.device.moves), 1, "and it sends no command")
        self.assertIn("720x1280", bot.last_geometry.detail)
        self.assertEqual(bot.geometry.active, (720, 1280),
                         "a supported size is adopted for the next frame")
        self.assertEqual(bot.detector.rescaled, [(720, 1280)],
                         "the detector's zones move with the viewport")

        bot.step(now=2.0)
        self.assertEqual(bot.last_geometry_reason, OK)
        self.assertEqual(bot.detector.n, 2)
        self.assertEqual(len(bot.device.moves), 2)

    def test_an_unsupported_size_is_never_adopted(self):
        bot = make_bot([blank(1280, 720), blank(640, 360), blank(640, 360)])
        bot.step(now=0.0)
        bot.step(now=1.0)
        self.assertEqual(bot.last_geometry_reason, GEOMETRY_MISMATCH)
        self.assertEqual(bot.geometry.active, (1280, 720))
        self.assertEqual(bot.geometry.pending, None)
        self.assertEqual(bot.detector.rescaled, [],
                         "an unsupported viewport is never adopted")
        bot.step(now=2.0)
        self.assertEqual(bot.detector.n, 1)
        self.assertEqual(bot.last_geometry_reason, GEOMETRY_MISMATCH)

    def test_a_live_run_stops_with_the_reason(self):
        bot = make_bot([blank(1280, 720), blank(640, 360)], enforce=True)
        bot.step(now=0.0)
        with self.assertRaises(GeometryError) as caught:
            bot.step(now=1.0)
        self.assertEqual(caught.exception.reason, GEOMETRY_MISMATCH)
        self.assertIn("geometry_mismatch", str(caught.exception))

    def test_without_a_layout_the_new_size_is_adopted(self):
        bot = make_bot([blank(1280, 720), blank(720, 1280),
                        blank(720, 1280)], layout=False)
        bot.step(now=0.0)
        bot.step(now=1.0)
        self.assertEqual(bot.geometry.active, (720, 1280))
        bot.step(now=2.0)
        self.assertEqual(bot.last_geometry_reason, OK)


class LoopingSource:
    def __init__(self, frames):
        self.frames = list(frames)
        self.index = 0

    def grab(self):
        frame = self.frames[min(self.index, len(self.frames) - 1)]
        self.index += 1
        return frame


class SpyAuto:
    """A FullAuto stand-in that records every frame it is given."""

    def __init__(self, bot):
        self.bot = bot
        self.reasons = []
        self.shapes = []
        self.done = False
        self.stop_reason = None
        # The live loop reads this before it observes a frame.
        self.last_screen = Screen.MATCH

    def observe(self, frame, bars=None, now=None, stage=None, observation=None):
        self.reasons.append(self.bot.last_geometry_reason)
        self.shapes.append(frame.shape)

    def summary(self):
        return {"frames": len(self.reasons)}


class LiveGeometryBypassTest(unittest.TestCase):
    def test_a_rejected_frame_never_reaches_full_auto(self):
        bot = Bot(playstyle(MOVE),
                  LoopingSource([blank(1280, 720), blank(720, 1280)]),
                  CountingDetector(), Device(), humanize=False, clock=Clock(),
                  layout=Layout(), enforce_viewport=False)
        spy = SpyAuto(bot)
        session = LiveSession(bot.source, bot.detector, bot, seconds=0.05,
                              fps=200, size=(1280, 720), full_auto=spy,
                              layout=bot.layout)
        session.run()
        self.assertEqual(session.geometry_skips, 1)
        self.assertEqual(len(spy.reasons), session.frames - 1)
        self.assertTrue(all(reason == OK for reason in spy.reasons),
                        "FullAuto saw a geometry_mismatch frame")
        self.assertEqual(spy.shapes[0], (720, 1280, 3))


class FakeShot:
    def __init__(self, array):
        self.array = array

    def __array__(self, dtype=None, copy=None):
        return self.array


class FakeSct:
    def __init__(self, shot=None, error=None):
        self.shot = shot
        self.error = error
        self.grabs = 0
        self.regions = []
        self.closed = False

    def grab(self, region):
        self.grabs += 1
        self.regions.append(region)
        if self.error:
            raise self.error
        return self.shot

    def close(self):
        self.closed = True


class FakeFinder:
    """A window rect that can move, disappear or stay still."""

    def __init__(self, regions):
        self.regions = list(regions)
        self.calls = 0

    def __call__(self, _title):
        region = self.regions[min(self.calls, len(self.regions) - 1)]
        self.calls += 1
        return region


class SceneRescaleTest(unittest.TestCase):
    def test_the_scene_detector_moves_its_bar_viewport(self):
        detector = SceneDetector(1280, 720)
        detector.rescale(720, 1280)
        self.assertEqual((detector.detector.width, detector.detector.height),
                         (720, 1280))


class WindowSourceTest(unittest.TestCase):
    def source(self, sct, hwnd=None, on_top=None):
        region = {"left": 0, "top": 0, "width": 4, "height": 3, "hwnd": hwnd}
        return WindowSource(region=region, sct=sct, on_top=on_top)

    def test_the_frame_is_bgr_with_the_same_contract_as_adb(self):
        bgra = np.zeros((3, 4, 4), dtype=np.uint8)
        bgra[:, :] = (10, 20, 30, 255)
        source = self.source(FakeSct(FakeShot(bgra)))
        frame = source.grab()
        self.assertEqual(frame.shape, (3, 4, 3))
        self.assertEqual(tuple(int(v) for v in frame[0, 0]), (10, 20, 30))
        self.assertEqual(source.frames, 1)
        self.assertIsNone(source.last_error)

    def test_a_failed_grab_names_the_reason(self):
        source = self.source(FakeSct(error=RuntimeError("device lost")))
        with self.assertRaises(OSError) as caught:
            source.grab()
        self.assertIn("window grab failed", str(caught.exception))
        self.assertIn("device lost", source.last_error)
        self.assertEqual(source.errors, 1)

    def test_a_covered_window_is_refused_before_the_grab(self):
        sct = FakeSct(FakeShot(np.zeros((3, 4, 4), dtype=np.uint8)))
        source = self.source(sct, hwnd=7, on_top=lambda _hwnd: False)
        with self.assertRaises(OSError) as caught:
            source.grab()
        self.assertIn("covered", str(caught.exception))
        self.assertEqual(sct.grabs, 0)

    def test_a_moved_window_is_followed_on_the_next_grab(self):
        first = {"left": 0, "top": 0, "width": 4, "height": 3, "hwnd": None}
        second = {"left": 100, "top": 50, "width": 4, "height": 3,
                  "hwnd": None}
        finder = FakeFinder([first, second])
        sct = FakeSct(FakeShot(np.zeros((3, 4, 4), dtype=np.uint8)))
        source = WindowSource(sct=sct, region_finder=finder)
        source.grab()
        self.assertEqual(source.region, second)
        self.assertEqual(sct.regions[-1], second)

    def test_a_window_that_disappears_names_the_reason(self):
        first = {"left": 0, "top": 0, "width": 4, "height": 3, "hwnd": None}
        source = WindowSource(
            sct=FakeSct(FakeShot(np.zeros((3, 4, 4), dtype=np.uint8))),
            region_finder=FakeFinder([first, None]))
        with self.assertRaises(OSError) as caught:
            source.grab()
        self.assertIn("closed or moved", str(caught.exception))
        self.assertIn("closed or moved", source.last_error)

    @unittest.skip("a real window capture needs a visible emulator window; "
                   "the contract is tested with an injected mss grab")
    def test_a_real_window_capture(self):        # pragma: no cover
        pass


class CaptureFallbackTest(unittest.TestCase):
    def test_every_rejected_path_leaves_a_reason(self):
        with mock.patch.object(live, "ScrcpySource", side_effect=OSError("no video")), \
                mock.patch.object(live, "WindowSource",
                                  side_effect=OSError("no emulator window found")), \
                mock.patch.object(live, "Adb") as adb_class:
            adb_class.return_value.state.return_value = "offline"
            adb_class.return_value.connect.return_value = False
            source, kind, notes = open_capture(
                Tools(adb="adb.exe", scrcpy="scrcpy.exe"), "auto")
        self.assertIsNone(source)
        self.assertIsNone(kind)
        self.assertTrue(any("scrcpy" in note for note in notes))
        self.assertTrue(any("window" in note and "no emulator" in note
                            for note in notes))
        self.assertTrue(any("adb" in note for note in notes),
                        "an adb that is not a device says so")

    def test_auto_names_a_missing_scrcpy(self):
        with mock.patch.object(live, "WindowSource",
                               side_effect=OSError("no emulator window")):
            source, _kind, notes = open_capture(
                Tools(adb=None, scrcpy=None), "auto")
        self.assertIsNone(source)
        self.assertTrue(any(note.startswith("scrcpy: not found")
                            for note in notes))

    def test_a_window_failure_says_which_window_reason(self):
        with mock.patch.object(live, "WindowSource",
                               side_effect=OSError("mss is not installed")):
            source, _kind, notes = open_capture(Tools(adb=None), "window")
        self.assertIsNone(source)
        self.assertEqual(notes, ["window: mss is not installed"])

    def test_open_source_still_raises_every_reason(self):
        with mock.patch.object(live, "ScrcpySource", side_effect=OSError("no video")), \
                mock.patch.object(live, "WindowSource",
                                  side_effect=OSError("no emulator window found")):
            with self.assertRaises(OSError) as caught:
                live.open_source(Tools(adb=None), "auto")
        message = str(caught.exception)
        self.assertIn("window:", message)
        self.assertIn("adb:", message)


class ShadowCommandTest(unittest.TestCase):
    def test_the_last_command_is_kept_even_when_the_list_deduplicates(self):
        device = ShadowDevice(Layout(), 1280, 720)
        device.move((100, 500), (10.0, 0.0))
        first = device.last_command
        device.move((100, 500), (10.0, 0.0))
        self.assertEqual(device.last_command, first)
        self.assertEqual(len(device.commands), 1, "the list still deduplicates")


if __name__ == "__main__":
    unittest.main()
