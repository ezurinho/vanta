"""The live route: layout, input policy, guards and the CLI's arming rule.

No emulator, no game and no account: every device here is a stub, and the
one real frame is the calibration screenshot already in `docs/`.
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from tests.test_screenvision import drawn_frame
from vanta.core import format, live, report
from vanta.core.geometry import Rect
from vanta.core.live import (
    AdbSource,
    Check,
    ImageSource,
    InputPolicy,
    Layout,
    LiveSession,
    ShadowDevice,
    Tools,
    decode_png,
    decode_raw,
    find_tools,
    input_latency,
    label_bars,
    png_bytes,
    preflight,
    ready_to_arm,
)
from vanta.core.screenvision import Bar, BarDetector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _have(name):
    return importlib.util.find_spec(name) is not None


def run_route(source, seconds=0.5, fps=20):
    """Wire the real route on `source` and run it in shadow. Nothing is sent."""
    playstyle = os.path.join(ROOT, "playstyles", "universal.pyla")
    _song, detector, bot, device, (width, height) = live.build_session(
        source, Layout(), playstyle, shadow=True)
    if device is not None:
        raise AssertionError("a shadow session built a device")
    shadow = ShadowDevice(Layout(), width, height)
    bot.device = shadow
    summary = LiveSession(source, detector, bot, seconds=seconds,
                          fps=fps).run()
    return bot, shadow, summary


class LayoutTest(unittest.TestCase):
    def test_fractions_become_pixels(self):
        layout = Layout()
        buttons = layout.buttons(1000, 500)
        self.assertEqual(buttons["attack"], (889.0, 373.5))
        self.assertEqual(layout.origin(1000, 500), (85.0, 390.0))
        self.assertIn("super", buttons)

    def test_a_normal_frame_validates(self):
        self.assertEqual(Layout().validate(1297, 752), [])

    def test_a_frame_too_small_is_refused(self):
        self.assertTrue(Layout().validate(200, 100))

    def test_overlapping_targets_are_refused(self):
        # A super 10 px from attack would classify as an attack by distance
        # order and pass an attack-only allow-list.
        layout = Layout(attack=(0.889, 0.747), super_=(0.895, 0.750))
        self.assertTrue(layout.validate(1297, 752))

    def test_a_layout_file_can_move_the_buttons(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "layout.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"joystick": [0.2, 0.8], "attack": [0.8, 0.8],'
                             ' "super": [0.7, 0.9]}')
            layout = Layout.load(path)
        self.assertEqual(layout.joystick, (0.2, 0.8))
        self.assertEqual(layout.attack, (0.8, 0.8))


class FakeDevice:
    def __init__(self):
        self.moves = 0
        self.taps = 0
        self.abilities = 0
        self.centres = []
        self.swipes = []

    def move(self, origin, movement, radius=100.0):
        self.moves += 1

    def tap(self, x, y):
        self.taps += 1

    def ability(self, center, angle=None, rng=None, reach=120.0):
        self.abilities += 1
        self.centres.append(tuple(center))

    def swipe(self, x1, y1, x2, y2, ms=60):
        self.swipes.append((x1, y1, x2, y2, ms))


class CaptureWorkerTest(unittest.TestCase):
    def test_an_unexpected_capture_error_is_exposed_not_silent(self):
        def boom():
            raise ValueError("bad frame")

        worker = live._CaptureWorker(boom, max_fps=80.0)
        worker.start()
        try:
            deadline = time.monotonic() + 1.0
            while worker.error is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertIn("bad frame", worker.error or "")
            self.assertIsNone(worker.latest())
        finally:
            worker.stop_worker()


class PolicyTest(unittest.TestCase):
    def make(self, allow=("attack",), limit=3):
        layout = Layout()
        device = FakeDevice()
        return InputPolicy(device, layout, 1000, 500, allow=allow,
                           max_actions=limit), device

    def test_only_allowed_kinds_reach_the_device(self):
        policy, device = self.make(allow=("attack",))
        policy.tap(889, 373)
        policy.ability((848, 447), angle=0.5)        # super
        self.assertEqual(device.taps, 1)
        self.assertEqual(device.abilities, 0)
        self.assertEqual(policy.blocked, 1)

    def test_a_super_is_allowed_when_it_is_listed(self):
        policy, device = self.make(allow=("attack", "super"))
        policy.ability((848, 447), angle=0.5)
        self.assertEqual(device.abilities, 1)

    def test_the_action_cap_holds(self):
        policy, device = self.make(limit=2)
        for _ in range(5):
            policy.tap(889, 373)
        self.assertEqual(device.taps, 2)
        self.assertEqual(policy.blocked, 3)

    def test_movement_is_never_blocked(self):
        policy, device = self.make(allow=(), limit=0)
        policy.move((85, 390), (10.0, 0.0))
        self.assertEqual(device.moves, 1)
        self.assertEqual(policy.actions, 0)

    def test_a_tap_on_no_known_button_is_refused(self):
        # The brain's hypercharge button is at the legacy offset when the
        # layout does not define one; it must not be sent as an attack.
        policy, device = self.make(allow=("attack",))
        policy.tap(1185, 540)
        self.assertEqual(device.taps, 0)
        self.assertEqual(policy.blocked, 1)

    def test_a_gadget_tap_needs_the_gadget_allowed(self):
        layout = Layout(gadget=(0.62, 0.90))
        device = FakeDevice()
        policy = InputPolicy(device, layout, 1000, 500, allow=("attack",))
        policy.ability((620.0, 450.0))
        self.assertEqual(device.abilities, 0)
        self.assertEqual(policy.blocked, 1)

    def test_a_soft_swipe_counts_as_touch_and_stamps_activity(self):
        policy, device = self.make(allow=("attack",))
        self.assertTrue(policy.swipe(100, 400, 116, 400, ms=80))
        self.assertEqual(device.swipes, [(100, 400, 116, 400, 80)])
        self.assertGreater(policy.last_touch_at, 0.0)
        self.assertEqual(policy.touch_total, 1)

    def test_taps_are_capped_at_eight_per_second(self):
        policy, device = self.make(allow=(), limit=0)
        policy.touch_limit = 2
        for _ in range(4):
            policy.menu_tap_normalized(0.5, 0.5)
        self.assertEqual(device.taps, 2)
        self.assertEqual(policy.rate_limited, 2)
        self.assertEqual(policy.blocked, 2)
        self.assertEqual(policy.touch_stats()["limit"], 2)

    def test_a_dead_channel_stops_before_sending(self):
        class Channel:
            alive = False
            error = "shell closed"

        device = FakeDevice()
        device.channel = Channel()
        policy = InputPolicy(device, Layout(), 1000, 500, allow=("attack",))
        with self.assertRaises(OSError):
            policy.move((85, 390), (10.0, 0.0))
        self.assertEqual(device.moves, 0)


class ShadowTest(unittest.TestCase):
    def test_shadow_records_and_never_needs_a_device(self):
        shadow = ShadowDevice(Layout(), 1000, 500)
        shadow.move((85, 390), (10.0, 10.0))
        shadow.move((85, 390), (10.0, 10.0))      # same direction: one record
        shadow.move((85, 390), (0.0, 0.0))
        shadow.tap(889, 373)
        shadow.ability((848, 447), angle=1.0)
        summary = shadow.summary()
        self.assertEqual(summary["moves"], 3)
        self.assertEqual(summary["actions"], 2)
        # Two swipes, one tap, one ability. The repeated direction is still a
        # command that would have been sent, but it is shown once.
        self.assertEqual(summary["would_send"], 4)
        self.assertEqual(len(shadow.commands), 3)
        self.assertIn("tap 889,373", shadow.commands)
        self.assertIn("aimed", shadow.commands[-1])


class ImageSourceTest(unittest.TestCase):
    def png(self, folder, width=1280, height=720):
        data = png_bytes(drawn_frame(width, height))
        if not data:
            self.skipTest("no PNG encoder available")
        path = os.path.join(folder, "frame.png")
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_a_window_title_bar_is_cropped_from_the_top(self):
        with tempfile.TemporaryDirectory() as folder:
            source = ImageSource(self.png(folder), crop_top=40)
            frame = source.grab()
        self.assertEqual(frame.shape[0], 680)
        self.assertEqual(source.name, "image replay")
        self.assertEqual(source.frames, 1)

    def test_a_strip_of_pixels_is_not_a_frame(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.png(folder, 1280, 30)
            with self.assertRaises(OSError) as caught:
                ImageSource(path)
        self.assertIn("not a usable frame", str(caught.exception))

    def test_a_missing_file_is_an_error_not_a_blank_frame(self):
        with self.assertRaises(OSError):
            ImageSource(os.path.join(tempfile.gettempdir(), "vanta-no-such.png"))

    def test_a_directory_is_read_as_a_frame_sequence(self):
        with tempfile.TemporaryDirectory() as folder:
            data = png_bytes(drawn_frame(1280, 720))
            if not data:
                self.skipTest("no PNG encoder available")
            for name in ("01.png", "02.png"):
                with open(os.path.join(folder, name), "wb") as handle:
                    handle.write(data)
            source = ImageSource(folder)
            first = source.grab()
            second = source.grab()
            third = source.grab()
        self.assertEqual(len(source.sequence), 2)
        self.assertEqual(first.shape, second.shape)
        self.assertEqual(second.shape, third.shape)
        self.assertEqual(source.frames, 3)


class LayoutLoadTest(unittest.TestCase):
    def test_a_button_outside_the_frame_is_a_problem(self):
        layout = Layout(attack=(1.2, 0.5))
        self.assertIn("attack is outside the frame",
                      layout.validate(1280, 720))

    def test_no_layout_file_is_the_measured_one(self):
        self.assertEqual(Layout.load(None), Layout())


class AbortFileTest(unittest.TestCase):
    def test_a_stop_file_is_a_deadman_switch(self):
        with tempfile.TemporaryDirectory() as folder:
            stop = os.path.join(folder, "vanta.stop")
            with mock.patch.object(live, "STOP_FILE", stop):
                self.assertFalse(live.abort_pressed())
                with open(stop, "w", encoding="utf-8") as handle:
                    handle.write("stop")
                self.assertTrue(live.abort_pressed())
                self.assertFalse(os.path.exists(stop), "the file is consumed")
                self.assertFalse(live.abort_pressed())


class StubWorld:
    def __init__(self):
        self.player = Rect(600, 500, 680, 580)
        self.player_hp = 1.0
        self.width = 640
        self.height = 360


class StubStats:
    def __init__(self):
        self.device_errors = 0
        self.last_device_error = None
        self.actions = 0


class StubStage:
    stage = None


class StubBot:
    """A brain that loses the player after N frames, to test the watchdog."""

    def __init__(self, player_frames=3):
        self.player_frames = player_frames
        self.api = type("Api", (), {"world": StubWorld()})()
        self.stats = StubStats()
        self.stage = StubStage()
        self.steps = 0

    def step(self):
        self.steps += 1
        if self.steps > self.player_frames:
            self.api.world.player = None
            self.stats.actions += 0
        else:
            self.stats.actions += 1
        time.sleep(0.005)


class SessionTest(unittest.TestCase):
    def test_a_lost_player_ends_the_run(self):
        bot = StubBot(player_frames=3)
        session = LiveSession(None, None, bot, seconds=2.0, fps=60,
                              player_grace=0.05)
        summary = session.run()
        self.assertEqual(summary["reason"], "player lost")
        self.assertLess(summary["frames"], 40, "the watchdog must be quick")
        self.assertTrue(summary["seen_match"])

    def test_keep_playing_watches_the_next_match_without_sending(self):
        # A real session can span a result and the next match: it must not
        # stop on the first missing bar, and it must send nothing in the lobby.
        bot = StubBot(player_frames=3)
        session = LiveSession(None, None, bot, seconds=0.2, fps=60,
                              player_grace=0.05, keep_playing=True)
        summary = session.run()
        self.assertEqual(summary["reason"], "time")
        self.assertTrue(summary["seen_match"])
        # A Brawl Ball respawn takes 7 s: the default must outlast it,
        # rather than ending the run on the first death.
        default = LiveSession(None, None, StubBot(), seconds=0.01, fps=60)
        self.assertGreaterEqual(default.player_grace, 8.0)

    def test_auto_mode_is_read_when_the_match_starts(self):
        from types import SimpleNamespace

        from vanta.core.loop import Bot
        from vanta.core.scene import Scene

        bot = Bot.__new__(Bot)
        bot.mode = "auto"
        bot._auto_mode = True
        bot._auto_since = None
        seen = []
        bot.api = SimpleNamespace(set_mode=seen.append)
        bot._resolve_auto(Scene(), True, 1000.0)
        self.assertEqual(bot.mode, "auto", "a menu must not start the clock")
        bot._resolve_auto(Scene(), True, 1001.9)
        self.assertEqual(bot.mode, "auto", "the grace is not over")
        bot._resolve_auto(Scene(), True, 1002.1)
        self.assertEqual(bot.mode, "bounty")
        self.assertEqual(seen, ["bounty"])
        # A Brawl Ball respawn takes 7 s and has no loose ball, but the
        # match clock keeps counting: it is not a result and must keep the
        # mode even if the player bar is absent for the whole respawn.
        bot.mode = "brawl_ball"
        bot._awaiting_match = False
        bot._absent_since = None
        bot._last_clock = None
        bot._clock_seen_at = None
        for now, clock in ((3000.0, 60.0), (3003.0, 57.0), (3007.0, 53.0)):
            bot._remember_absence(False, now, time_left=clock)
        bot._resolve_auto(Scene(), False, 3007.5)
        self.assertEqual(bot.mode, "brawl_ball", "a respawn is not a result")
        # A frozen clock is a result even when the result screen still
        # draws it, and a hidden one is a result at once. Fast results
        # must rearm before the next match starts.
        bot._remember_absence(False, 3008.0, time_left=60.0)
        bot._remember_absence(False, 3009.0, time_left=60.0)
        bot._remember_absence(False, 3010.1, time_left=60.0)
        self.assertTrue(bot._awaiting_match)
        bot._remember_absence(True, 3011.0)
        self.assertEqual(bot.mode, "auto")
        bot._resolve_auto(Scene(ball=(320.0, 180.0)), True, 4000.0)
        self.assertEqual(bot.mode, "brawl_ball")
        self.assertEqual(seen[-1], "brawl_ball")
        # A result with no clock rearms on the first next-match frame.
        bot._remember_absence(False, 5000.0, time_left=None)
        self.assertTrue(bot._awaiting_match)
        bot._remember_absence(True, 5001.0)
        self.assertEqual(bot.mode, "auto")

    def test_a_lobby_keeps_watching_but_never_saw_a_match(self):
        # Without a first sighting there is nothing to lose: the run watches
        # until its clock runs out instead of declaring "player lost" in the
        # menus, and it reports that it never saw a match.
        bot = StubBot(player_frames=0)
        session = LiveSession(None, None, bot, seconds=0.2, fps=60,
                              player_grace=0.05)
        summary = session.run()
        self.assertEqual(summary["reason"], "time")
        self.assertFalse(summary["seen_match"],
                         "no player was ever seen, so nothing was in a match")

    def test_escape_stops_the_session(self):
        with mock.patch.object(live, "abort_pressed", return_value=True):
            bot = StubBot(player_frames=100)
            session = LiveSession(None, None, bot, seconds=2.0, fps=60)
            summary = session.run()
        self.assertEqual(summary["reason"], "ESC pressed")
        self.assertEqual(summary["frames"], 0)

    def test_a_frame_resize_ends_the_run(self):
        bot = StubBot(player_frames=1e9)
        session = LiveSession(None, None, bot, seconds=2.0, fps=60,
                              size=(1280, 720))
        summary = session.run()
        self.assertEqual(summary["reason"], "frame size changed")

    def test_the_clock_is_the_cap(self):
        bot = StubBot(player_frames=1e9)
        session = LiveSession(None, None, bot, seconds=0.15, fps=200)
        summary = session.run()
        self.assertEqual(summary["reason"], "time")
        self.assertGreater(summary["frames"], 0)


class SessionHaltTest(unittest.TestCase):
    def test_an_engine_error_ends_the_run_with_its_message(self):
        bot = StubBot()

        def boom():
            raise RuntimeError("boom")

        bot.step = boom
        summary = LiveSession(None, None, bot, seconds=1.0, fps=60).run()
        self.assertEqual(summary["reason"], "engine: boom")
        self.assertEqual(summary["frames"], 0)

    def test_a_lost_input_channel_ends_only_if_it_stays_lost(self):
        # One frame lets `AdbDevice` reopen a channel that had worked; a
        # channel that fails again on the next step is a broken adb, and the
        # session stops before playing into a dead pipe.
        class Flaky(StubBot):
            def step(self):
                self.steps += 1
                if self.steps == 1:
                    self.stats.device_errors += 1
                    self.stats.last_device_error = "input channel closed"
                else:
                    self.stats.last_device_error = None
                time.sleep(0.005)

        transient = LiveSession(None, None, Flaky(player_frames=1e9),
                                seconds=0.2, fps=60).run()
        self.assertNotIn("device", transient["reason"])
        self.assertEqual(transient["reason"], "time")
        bot = StubBot(player_frames=1e9)
        bot.stats.device_errors = 1
        bot.stats.last_device_error = "input channel closed"
        summary = LiveSession(None, None, bot, seconds=1.0, fps=60).run()
        self.assertEqual(summary["reason"], "device: input channel closed")

    def test_a_sigint_in_the_brain_is_an_escape(self):
        def interrupt():
            raise KeyboardInterrupt

        bot = StubBot()
        bot.step = interrupt
        summary = LiveSession(None, None, bot, seconds=1.0, fps=60).run()
        self.assertEqual(summary["reason"], "ESC pressed")

    def test_the_progress_callback_fires_every_fifteen_frames(self):
        bot = StubBot(player_frames=1e9)
        reports = []
        session = LiveSession(None, None, bot, seconds=0.35, fps=400,
                              on_report=reports.append)
        summary = session.run()
        self.assertEqual(len(reports), summary["frames"] // 15)
        self.assertTrue(reports, "the run lasted more than fifteen frames")
        self.assertIs(reports[0], session)


NO_PLAYER = object()


class PreflightFakeTest(unittest.TestCase):
    """The gate that authorizes real input, driven without a device.

    `preflight()` is the only thing that says READY, so its refusals are
    tested one by one: offline device, no game, a capture that will not open,
    a burst that dies, a layout outside the frame, no bar, a reload and the
    one case that arms.
    """

    class FakeAdb:
        def __init__(self, state="device", size=(1080, 1920), pid=4242):
            self.state_now = state
            self.size_now = size
            self.pid = pid

        def state(self):
            return self.state_now

        def connect(self):
            return True

        def size(self):
            return self.size_now

        def game_pid(self):
            return self.pid

        def run(self, *args, **kwargs):
            return (0, b"vanta")

    class FakeSource:
        name = "fake window"

        def __init__(self, frame, fail_after=None):
            self.frame = frame
            self.fail_after = fail_after
            self.grabs = 0

        def grab(self):
            self.grabs += 1
            if self.fail_after is not None and self.grabs > self.fail_after:
                raise OSError("the window went away")
            return self.frame

        def close(self):
            pass

    def check(self, adb=None, source=None, layout=None, capture_seconds=0.05,
              player=NO_PLAYER, hud=None, source_error=None):
        adb = adb or self.FakeAdb()
        source = source or self.FakeSource(drawn_frame(1280, 720))
        patches = [
            mock.patch.object(live, "Adb", lambda path, serial=None: adb),
        ]
        if source_error is not None:
            def refuse(*args, **kwargs):
                raise OSError(source_error)
            patches.append(mock.patch.object(live, "open_source", refuse))
        else:
            patches.append(mock.patch.object(
                live, "open_source", lambda *a, **k: (source, "window")))
        if player is not NO_PLAYER:
            patches.append(mock.patch.object(live, "pick_player", lambda *a: player))
        if hud is not None:
            patches.append(mock.patch.object(
                live, "HudReader",
                lambda: type("H", (), {"read": lambda s, *a, **k: hud})()))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return preflight(Tools(adb="C:/platform-tools/adb.exe", how="env"),
                         capture_seconds=capture_seconds, layout=layout)

    @staticmethod
    def named(checks):
        return {check.name: check for check in checks}

    def test_an_offline_device_stops_before_the_game(self):
        checks = self.check(adb=self.FakeAdb(state="offline"))
        names = [check.name for check in checks]
        self.assertEqual(names[:3], ["adb", "device", "game"])
        self.assertIn("scrcpy", names)
        self.assertIn("onnxruntime", names)
        self.assertIn("model", names)
        self.assertNotIn("capture", names)
        device = self.named(checks)["device"]
        self.assertEqual(device.state, "fail")
        self.assertIn("adb connect", device.hint)

    def test_a_game_that_is_not_running_is_a_failure(self):
        checks = self.named(self.check(adb=self.FakeAdb(pid=None)))
        self.assertEqual(checks["game"].state, "fail")
        self.assertIn("open Brawl Stars", checks["game"].hint)

    def test_a_capture_that_will_not_open_names_the_next_step(self):
        checks = self.check(source_error="no emulator window found")
        capture = self.named(checks)["capture"]
        self.assertEqual(capture.state, "fail")
        self.assertIn("start the emulator window", capture.hint)
        self.assertNotIn("hud", self.named(checks), "no frame, no HUD check")

    def test_a_burst_that_dies_mid_capture_is_a_failure(self):
        # The budget must outlast one detection on a loaded machine: at 0.05 s
        # the burst could end after the first frame, before the fake source
        # fails, and the test then read a slow-capture failure instead. The
        # fake raises on its second grab, so a long budget still ends at once.
        checks = self.named(self.check(
            source=self.FakeSource(drawn_frame(1280, 720), fail_after=1),
            capture_seconds=5.0))
        self.assertEqual(checks["capture"].state, "fail")
        self.assertIn("window went away", checks["capture"].detail)
        self.assertIn("burst", checks["capture"].hint)

    def test_a_button_outside_the_captured_frame_fails_the_layout(self):
        checks = self.named(self.check(
            layout=Layout(attack=(1.2, 0.5)), player=None))
        self.assertEqual(checks["layout"].state, "fail")
        self.assertIn("attack is outside the frame", checks["layout"].detail)

    def test_no_player_bar_is_a_warning_not_a_failure(self):
        checks = self.named(self.check(player=None))
        self.assertEqual(checks["hud"].state, "warn")
        ok, why = ready_to_arm(list(checks.values()))
        self.assertFalse(ok, why)

    def test_a_reload_is_a_warning_with_the_right_next_step(self):
        from types import SimpleNamespace

        checks = self.named(self.check(
            player=SimpleNamespace(pips=1, body=None),
            hud=SimpleNamespace(hp=0.9, ammo=1.0, stale=(), reason="ok")))
        self.assertEqual(checks["hud"].state, "warn")
        self.assertIn("reload", checks["hud"].hint)

    class Counter:
        """A clock that returns each value once, then repeats the last one."""

        def __init__(self, values):
            self.values = list(values)

        def __call__(self):
            return self.values.pop(0) if len(self.values) > 1 else self.values[0]

    def test_a_hung_wm_size_returns_none_from_the_real_adapter(self):
        adb = live.Adb("adb")
        timeout = subprocess.TimeoutExpired("adb shell wm size", 6.0)
        with mock.patch.object(live.subprocess, "run", side_effect=timeout):
            self.assertIsNone(adb.size())
        self.assertIn("TimeoutExpired", adb.last_error)

    def test_a_display_that_does_not_report_its_size_is_a_warning(self):
        checks = self.named(self.check(adb=self.FakeAdb(size=None), player=None))
        self.assertEqual(checks["screen"].state, "warn")
        self.assertIn("--layout", checks["screen"].hint)
        self.assertNotIn("geometry", checks, "no wm size, no geometry check")

    def test_a_portrait_display_and_a_landscape_frame_are_named(self):
        checks = self.named(self.check(
            adb=self.FakeAdb(size=(720, 1280)), player=None))
        geometry = checks["geometry"]
        self.assertEqual(geometry.state, "warn")
        self.assertIn("the other orientation", geometry.detail)

    def test_letterboxing_is_a_geometry_warning(self):
        checks = self.named(self.check(
            adb=self.FakeAdb(size=(1600, 900)), player=None))
        self.assertIn("letterboxing or window chrome",
                      checks["geometry"].detail)

    def test_a_capture_under_five_fps_is_a_failure(self):
        # One frame over a simulated second: 1 fps is not a live route.
        clock = self.Counter([0.0, 0.05, 1.0])
        with mock.patch.object(live.time, "perf_counter", clock), \
                mock.patch.object(live, "input_latency", lambda *a, **k: 10.0):
            checks = self.named(self.check(player=None, capture_seconds=0.1))
        capture = checks["capture"]
        self.assertEqual(capture.state, "fail")
        self.assertIn("cannot keep up", capture.hint)
        self.assertIn("1 fps", capture.detail)

    def test_an_echo_that_does_not_answer_is_a_warning(self):
        with mock.patch.object(live, "input_latency", lambda *a, **k: None):
            checks = self.named(self.check(player=None))
        self.assertEqual(checks["input"].state, "warn")
        self.assertIn("did not answer", checks["input"].detail)

    def test_an_unreadable_bar_is_a_warning_with_its_own_hint(self):
        from types import SimpleNamespace

        checks = self.named(self.check(
            player=SimpleNamespace(pips=3, body=None),
            hud=SimpleNamespace(hp=None, ammo=None, stale=(), reason="unreadable")))
        self.assertEqual(checks["hud"].state, "warn")
        self.assertIn("cannot be read", checks["hud"].hint)

    def test_a_readable_bar_and_a_full_magazine_are_ready(self):
        from types import SimpleNamespace

        checks = self.check(
            player=SimpleNamespace(pips=3, body=None),
            hud=SimpleNamespace(hp=0.9, ammo=1.0, stale=(), reason="ok"))
        ok, why = ready_to_arm(checks)
        self.assertTrue(ok, why)

    def test_a_gated_hud_cannot_arm_even_with_numbers_in_it(self):
        # The stage gate returns no numbers; a reader that somehow carried
        # both a reason and a value must still not authorize real input.
        from types import SimpleNamespace

        checks = self.check(
            player=SimpleNamespace(pips=3, body=None),
            hud=SimpleNamespace(hp=0.9, ammo=1.0, stale=(), reason="no_match"))
        ok, why = ready_to_arm(checks)
        self.assertFalse(ok, why)


class PreflightTest(unittest.TestCase):
    def test_without_adb_reports_the_environment_and_stops_before_capture(self):
        checks = preflight(Tools(adb=None, how="missing"))
        names = [check.name for check in checks]
        self.assertEqual(names[:3], ["adb", "device", "game"])
        self.assertIn("scrcpy", names)
        self.assertIn("onnxruntime", names)
        self.assertIn("model", names)
        self.assertNotIn("capture", names)
        for name in ("adb", "device", "game"):
            self.assertEqual(next(c for c in checks if c.name == name).state, "fail")
        ok, why = ready_to_arm(checks)
        self.assertFalse(ok)
        self.assertIn("adb", why)

    def test_a_lobby_is_not_ready_to_arm(self):
        checks = [Check("adb", "ok", "adb"), Check("device", "ok", "device"),
                  Check("game", "ok", "pid"), Check("capture", "ok", "30 fps"),
                  Check("hud", "warn", "no player bar")]
        ok, why = ready_to_arm(checks)
        self.assertFalse(ok)
        self.assertIn("not in a match", why)

    def test_a_full_house_is_ready(self):
        checks = [Check("adb", "ok", "adb"), Check("device", "ok", "device"),
                  Check("game", "ok", "pid"), Check("capture", "ok", "30 fps"),
                  Check("hud", "ok", "100%")]
        ok, why = ready_to_arm(checks)
        self.assertTrue(ok, why)

    def test_find_tools_always_says_how_it_found_adb(self):
        tools = find_tools()
        self.assertIn(tools.how, ("env", "mumu", "bluestacks", "ldplayer",
                                  "profile", "path", "missing"))
        if tools.adb:
            self.assertTrue(os.path.exists(tools.adb))

    def test_the_last_tools_answer_is_readable_without_a_query(self):
        """A page that paints reads the cache; the query is a worker's."""
        tools = find_tools(fresh=True)
        self.assertIs(live.tools_cached(), tools)


class CaptureTest(unittest.TestCase):
    def payload(self):
        frame = drawn_frame()
        if frame is None:
            self.skipTest("needs numpy")
        return frame, png_bytes(frame)

    def test_png_round_trip(self):
        frame, data = self.payload()
        if not data:
            self.skipTest("no PNG encoder available")
        back = decode_png(data)
        self.assertIsNotNone(back)
        self.assertEqual(back.shape[:2], frame.shape[:2])
        self.assertEqual(int(back[120, 410, 2]), int(frame[120, 410, 2]))

    def test_adb_source_reports_a_failed_capture(self):
        class Dead:
            def screencap(self):
                return 1, b""

        source = AdbSource(Dead())
        with self.assertRaises(OSError):
            source.grab()
        self.assertEqual(source.errors, 1)
        self.assertIn("screencap", source.last_error)

    def test_decode_raw_reads_the_header_and_swaps_the_channels(self):
        if not _have("numpy"):
            self.skipTest("needs numpy")
        import struct

        width, height = 4, 5
        plane = bytearray(width * height * 4)
        # The device writes R, G, B, A; pixel (row 2, col 1) is a red.
        plane[(2 * width + 1) * 4:(2 * width + 1) * 4 + 4] = bytes((255, 0, 0, 0))
        header = struct.pack("<III", width, height, 1)
        frame = decode_raw(header + bytes(plane))
        self.assertIsNotNone(frame)
        self.assertEqual(frame.shape, (height, width, 3))
        self.assertEqual(int(frame[2, 1, 2]), 255)   # red stayed red
        self.assertEqual(int(frame[2, 1, 0]), 0)     # in BGR order
        self.assertEqual(decode_raw(bytes(10)), None)
        self.assertEqual(decode_raw(header + bytes(8)), None)

    def test_adb_source_reads_the_raw_frames_and_falls_back_once(self):
        if not _have("numpy"):
            self.skipTest("needs numpy")
        import struct

        class RawOnly:
            def __init__(self):
                self.raws = 0

            def screencap_raw(self):
                self.raws += 1
                return 0, struct.pack("<III", 4, 5, 1) + bytes(4 * 5 * 4)

            def screencap(self):
                raise AssertionError("the raw path should not fall back")

        adb = RawOnly()
        source = AdbSource(adb)
        self.assertEqual(source.grab().shape, (5, 4, 3))
        source.grab()
        self.assertEqual(adb.raws, 2)
        self.assertTrue(source.raw)

        class PngOnly:
            def __init__(self):
                self.raws = 0

            def screencap_raw(self):
                self.raws += 1
                return 1, b""

            def screencap(self):
                return 1, b""

        fallback = PngOnly()
        source = AdbSource(fallback)
        with self.assertRaises(OSError):
            source.grab()
        self.assertFalse(source.raw)
        self.assertEqual(fallback.raws, 2)   # one retry before the fallback

        class Flaky:
            def __init__(self):
                self.raws = 0

            def screencap_raw(self):
                self.raws += 1
                if self.raws == 1:
                    return 1, b""
                return 0, struct.pack("<III", 4, 5, 1) + bytes(4 * 5 * 4)

            def screencap(self):
                raise AssertionError("a transient raw must not fall back")

        flaky = Flaky()
        source = AdbSource(flaky)
        self.assertEqual(source.grab().shape, (5, 4, 3))
        self.assertTrue(source.raw)
        self.assertEqual(flaky.raws, 2)

    def test_adb_source_decodes_a_real_png(self):
        _frame, data = self.payload()
        if not data:
            self.skipTest("no PNG encoder available")

        class Alive:
            def screencap(self):
                return 0, data

        source = AdbSource(Alive())
        frame = source.grab()
        self.assertEqual(frame.shape[:2], drawn_frame().shape[:2])
        self.assertEqual(source.frames, 1)

    def test_image_source_repeats_and_crops(self):
        frame, data = self.payload()
        if not data:
            self.skipTest("no PNG encoder available")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frame.png")
            with open(path, "wb") as handle:
                handle.write(data)
            source = ImageSource(path, crop_top=40)
            first = source.grab()
            second = source.grab()
        self.assertEqual(first.shape[0], frame.shape[0] - 40)
        self.assertEqual(second.shape, first.shape)


class ShadowReplayTest(unittest.TestCase):
    def test_a_small_saved_frame_is_not_rejected_as_a_live_viewport(self):
        frame = drawn_frame(640, 360)
        if frame is None:
            self.skipTest("needs numpy")
        data = png_bytes(frame)
        if not data:
            self.skipTest("no PNG encoder available")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "replay.png")
            with open(path, "wb") as handle:
                handle.write(data)
            source = ImageSource(path)
            playstyle = os.path.join(ROOT, "playstyles", "universal.pyla")
            _song, _det, bot, _device, (width, height) = live.build_session(
                source, Layout(), playstyle, shadow=True)
            self.assertEqual((width, height), (640, 360))
            # A saved frame is not a live viewport. The live gate still runs
            # through preflight and the armed session; this shadow path keeps
            # the offline replay contract.
            bot.step()


class AttackRouteTest(unittest.TestCase):
    """A real decision must reach the device gate, and only there."""

    def test_an_enemy_in_range_produces_an_attack(self):
        frame = drawn_frame(1280, 720)
        if frame is None:
            self.skipTest("needs numpy")
        # Put the enemy inside Bull's engage range at this resolution. The
        # bars are drawn at 640x360 coordinates and scaled by drawn_frame, so
        # this is 120 px from the player's body.
        frame[360:372, 700:788] = (40, 40, 210)
        data = png_bytes(frame)
        if not data:
            self.skipTest("no PNG encoder available")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frame.png")
            with open(path, "wb") as handle:
                handle.write(data)
            source = ImageSource(path)
            playstyle = os.path.join(ROOT, "playstyles", "universal.pyla")
            # The device is injected below, so the session is built in shadow
            # mode: asking for the real one needs an adb binary, and this gate
            # runs on a runner that has none (the suite's rule is that what
            # needs a device is skipped, not that the gate installs MuMu).
            _song, _det, bot, _device, (width, height) = live.build_session(
                source, Layout(), playstyle, shadow=True)
        device = FakeDevice()
        policy = InputPolicy(device, Layout(), width, height,
                             allow=("attack",))
        normalized = []
        original_tap = policy.tap_normalized
        original_ability = policy.ability_normalized

        def record_tap(x, y):
            normalized.append(("tap", x, y))
            return original_tap(x, y)

        def record_ability(center, angle=None, rng=None, reach=120.0):
            normalized.append(("ability", center, angle))
            return original_ability(center, angle=angle, rng=rng, reach=reach)

        policy.tap_normalized = record_tap
        policy.ability_normalized = record_ability
        bot.device = policy
        for _ in range(40):
            bot.step()
        # A plain attack taps; an aimed one drags from the attack button. Both
        # are attacks, and both must be the attack button.
        total = device.taps + len(device.centres)
        self.assertGreater(total, 0, "the brain was in range and did not fire")
        self.assertTrue(normalized, "the live path did not use normalized taps")
        for center in device.centres:
            self.assertLess(abs(center[0] - 0.889 * width), 2)
            self.assertLess(abs(center[1] - 0.747 * height), 2)


class IntegrationTest(unittest.TestCase):
    """The whole route on one frame: detect, read, decide, record. No device."""

    def test_a_real_route_rehearsal(self):
        frame = drawn_frame(1280, 720)
        if frame is None:
            self.skipTest("needs numpy")
        data = png_bytes(frame)
        if not data:
            self.skipTest("no PNG encoder available")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frame.png")
            with open(path, "wb") as handle:
                handle.write(data)
            source = ImageSource(path)
            _bot, shadow, summary = run_route(source, seconds=0.6)
        self.assertTrue(summary["seen_match"], "the player bar must be found")
        self.assertGreater(summary["frames"], 0)
        self.assertGreater(shadow.total, 0, "the brain must want to do something")
        self.assertGreater(shadow.moves, 0)


class ReportTest(unittest.TestCase):
    """The command line reads like a tool, not like a debug dump."""

    def test_a_shadow_summary_reads_like_a_tool(self):
        self.assertEqual(
            report.device_line({"moves": 61, "actions": 58,
                                "would_send": 62, "shown": 3}),
            "61 moves · 58 actions · 62 commands (3 shown)")

    def test_an_input_summary_reads_like_a_tool(self):
        self.assertEqual(
            report.device_line({"moves": 4, "actions": 2, "blocked": 1}),
            "4 moves · 2 actions · 1 blocked")

    def test_a_missing_summary_is_not_a_dictionary(self):
        self.assertEqual(report.device_line({}), "none")

    def test_the_banner_carries_the_version(self):
        from vanta import __version__

        self.assertEqual(format.banner(), "VANTA " + __version__)
        self.assertEqual(format.banner("preflight"),
                         "VANTA %s · preflight" % __version__)

    def test_a_stage_is_spelled_one_way(self):
        from vanta.core.stage import Stage

        self.assertEqual(report.stage(Stage.MATCH), "MATCH")
        self.assertEqual(report.stage("Stage.MATCH"), "MATCH")
        self.assertEqual(report.stage("match"), "MATCH")
        self.assertEqual(report.stage(None), "unknown")

    def test_the_live_policy_is_part_of_the_header(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            live._open_report(True, "adb", 60.0, 30, ("attack", "super"), 50)
        text = out.getvalue()
        self.assertTrue(text.startswith("\nVANTA"), text)
        self.assertIn("LIVE INPUT · adb · 60.0 s at up to 30 fps", text)
        self.assertIn("allow   attack, super · max 50 actions", text)

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            live._open_report(True, "adb", 60.0, 30, ("attack",), 50,
                              keep_playing=True)
        text = out.getvalue()
        self.assertIn("keeps watching the next match", text)
        self.assertNotIn("stops", text, "a keep-playing run does not stop")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            live._open_report(False, "image replay", 5.0, 30, ("attack",), 50)
        text = out.getvalue()
        self.assertIn("SHADOW (no input) · image replay", text)
        self.assertNotIn("allow", text, "a shadow run has no contract to print")

    def test_a_live_run_prints_the_contract_before_the_first_frame(self):
        """The allow-list is a promise made before input starts, not a note."""
        frame = drawn_frame(1280, 720)
        data = png_bytes(frame)
        if not data:
            self.skipTest("no PNG encoder available")

        class StubBot:
            device = None

            class stage:
                stage = None

            class api:
                class world:
                    player_hp = None

        seen = {}

        class StubSession:
            def __init__(self, *args, **kwargs):
                pass

            def run(self):
                seen["before"] = out.getvalue()
                return {"frames": 30, "fps": 30.0, "seconds": 1.0,
                        "reason": "time", "seen_match": True,
                        "stage": "Stage.MATCH", "bars": 2, "held": 0,
                        "identified": 2}

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frame.png")
            with open(path, "wb") as handle:
                handle.write(data)
            out = io.StringIO()
            hud = Check("hud", "ok", "ally 72x8 · hp 100%", "")
            with mock.patch.object(live, "find_tools",
                                   lambda **_: Tools(adb=None, how="missing")), \
                    mock.patch.object(live, "preflight", lambda *a, **k: [hud]), \
                    mock.patch.object(live, "open_source",
                                      lambda *a, **k: (ImageSource(path), "image")), \
                    mock.patch.object(
                        live, "build_session",
                        lambda *a, **k: (None, None, StubBot(), None, (1280, 720))), \
                    mock.patch.object(live, "LiveSession", StubSession), \
                    contextlib.redirect_stdout(out):
                code = live.main(["--live", "1", "--arm", "--allow", "attack"])
        text = seen["before"]
        self.assertIn("\n" + format.banner("LIVE INPUT"), text)
        self.assertIn("OK   hud", text, "the preflight comes first")
        self.assertIn("allow   attack · max 5000 actions", text)
        self.assertNotIn("  frames  ", text, "the summary is not written yet")
        self.assertEqual(code, 0, out.getvalue())

    def test_a_replay_ends_with_a_readable_report(self):
        frame = drawn_frame(1280, 720)
        data = png_bytes(frame)
        if not data:
            self.skipTest("no PNG encoder available")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frame.png")
            with open(path, "wb") as handle:
                handle.write(data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = live.main(["--replay", path, "--shadow", "0.4",
                                  "--fps", "20"])
        text = out.getvalue()
        self.assertEqual(code, 0, text)
        self.assertIn("VANTA", text)
        self.assertIn("SHADOW (no input)", text)
        self.assertIn("  frames  ", text)
        self.assertIn("  match   seen · stage MATCH", text)
        self.assertNotIn("Stage.", text)
        self.assertIn("  bars    ", text)
        self.assertIn("  device  ", text)
        self.assertIn("no device is touched", text)
        self.assertNotIn('{"moves"', text, "a dict is not a report")

    def test_shot_saves_and_reports_without_a_device(self):
        data = png_bytes(drawn_frame(1280, 720))
        if not data:
            self.skipTest("no PNG encoder available")
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "frame.png")
            with open(source, "wb") as handle:
                handle.write(data)
            shot = os.path.join(folder, "shot.png")
            out = io.StringIO()
            with mock.patch.object(live, "find_tools",
                                   lambda **_: Tools(adb=None, how="missing")), \
                    mock.patch.object(
                        live, "open_source",
                        lambda *a, **k: (ImageSource(source), "image")), \
                    contextlib.redirect_stdout(out):
                code = live.main(["--shot", shot])
            text = out.getvalue()
            self.assertEqual(code, 0, text)
            self.assertTrue(os.path.exists(shot))
            self.assertIn("saved", text)
            self.assertIn("  player  ", text)

    def test_a_replay_never_asks_the_machine_for_a_device(self):
        frame = drawn_frame(1280, 720)
        data = png_bytes(frame)
        if not data:
            self.skipTest("no PNG encoder available")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frame.png")
            with open(path, "wb") as handle:
                handle.write(data)
            asked = []
            def refuse():
                asked.append(True)
                raise AssertionError("a replay must not look for adb or MuMu")
            out = io.StringIO()
            with mock.patch.object(live, "find_tools", refuse), \
                    contextlib.redirect_stdout(out):
                code = live.main(["--replay", path, "--shadow", "0.2"])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(asked, [], "find_tools was called for a replay")


class VersionTest(unittest.TestCase):
    def test_each_entry_point_prints_the_version(self):
        from vanta import __main__ as cli
        from vanta import __version__

        for module in (live, cli):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), \
                    self.assertRaises(SystemExit) as closed:
                module.main(["--version"])
            self.assertEqual(closed.exception.code, 0, module.__name__)
            self.assertIn("VANTA " + __version__, out.getvalue())


class ArmingTest(unittest.TestCase):
    def test_live_without_arm_is_refused_before_anything_else(self):
        self.assertEqual(live.main(["--live", "1"]), 6)

    def test_replay_refuses_live(self):
        self.assertEqual(live.main(["--replay", "x.png", "--live", "1", "--arm"]), 6)

    def test_shadow_and_live_together_are_refused(self):
        self.assertEqual(live.main(["--shadow", "5", "--live", "5", "--arm"]), 6)

    def test_a_broken_layout_file_is_an_error_not_a_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bad.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            self.assertEqual(live.main(["--check", "--layout", path]), 9)


class HintTest(unittest.TestCase):
    """Every line of a preflight says what to do about it."""

    def test_a_missing_adb_is_a_list_of_next_steps(self):
        checks = preflight(Tools(adb=None, how="missing"))
        self.assertTrue(checks)
        for check in checks:
            if check.state != "ok":
                self.assertTrue(check.hint, "%s has no next step" % check.name)
        failures = {check.name for check in checks if check.state == "fail"}
        self.assertTrue({"adb", "device", "game"} <= failures)
        self.assertNotIn("capture", [check.name for check in checks])

    def test_the_json_carries_the_hint(self):
        payload = json.loads(json.dumps(
            [check.__dict__ for check in
             preflight(Tools(adb=None, how="missing"))]))
        self.assertIn("hint", payload[0])
        self.assertTrue(payload[0]["hint"])

    def test_a_failed_line_prints_its_next_step_below_it(self):
        checks = [Check("adb", "fail", "missing", "install it"),
                  Check("device", "ok", "device", "")]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report.print_checks(checks)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 4, out.getvalue())
        self.assertTrue(lines[0].startswith("FAIL"))
        self.assertIn("install it", lines[1])
        self.assertTrue(lines[1].startswith("     -> "))
        self.assertTrue(lines[2].startswith("OK"))
        self.assertIn("2 checks · 1 ok · 0 warn · 1 fail", lines[3])

    def test_a_slow_input_is_a_warning_not_a_refusal(self):
        # A WARN never refuses arming: the run still needs the hud and the
        # device, and a slow echo is advice, not a reason to stop.
        checks = [Check("adb", "ok", "adb"), Check("device", "ok", "device"),
                  Check("game", "ok", "pid"),
                  Check("input", "warn", "150 ms", "use the long-lived shell"),
                  Check("capture", "ok", "30 fps"), Check("hud", "ok", "100%")]
        ok, why = ready_to_arm(checks)
        self.assertTrue(ok, why)


class InputProbeTest(unittest.TestCase):
    def test_the_probe_never_sends_a_touch(self):
        class Quiet:
            def __init__(self):
                self.commands = []

            def run(self, *args, **kwargs):
                self.commands.append(args)
                return 0, "vanta\n"

        adb = Quiet()
        value = input_latency(adb)
        self.assertIsNotNone(value)
        self.assertGreaterEqual(value, 0.0)
        self.assertTrue(adb.commands)
        for args in adb.commands:
            self.assertEqual(args[:2], ("shell", "echo"))

    def test_a_failed_probe_is_unknown_not_zero(self):
        class Broken:
            def run(self, *args, **kwargs):
                return 1, ""

        self.assertIsNone(input_latency(Broken()))

    def test_a_probe_without_adb_is_unknown(self):
        self.assertIsNone(input_latency(None))


class IdentityTest(unittest.TestCase):
    def test_a_label_carries_the_identity(self):
        bars = [Bar(Rect(298, 140, 342, 146), True, pips=3, id=7),
                Bar(Rect(400, 120, 444, 126), False, id=2)]
        text = label_bars(bars)
        self.assertIn("ally#7", text)
        self.assertIn("enemy#2", text)
        self.assertIn("3pips", text)
        self.assertIn("2pips", label_bars([Bar(Rect(1, 2, 3, 9), False, pips=2)]))
        self.assertEqual(label_bars([]), "no health bars")

    def test_the_same_frame_keeps_the_same_ids(self):
        frame = drawn_frame(640, 360)
        if frame is None:
            self.skipTest("needs numpy")
        detector = BarDetector(640, 360)
        detector.detect(frame)
        first = [(bar.rect.center, bar.id) for bar in detector.bars]
        detector.detect(frame)
        second = [(bar.rect.center, bar.id) for bar in detector.bars]
        self.assertEqual(first, second)
        self.assertEqual(detector.ids, 2, "two bodies, two ids")
        self.assertTrue(all(bar.frames == 2 for bar in detector.bars))

    def test_the_session_reports_bars_held_and_ids(self):
        class Detector:
            bars = [1, 2]
            hold = [3]
            ids = 5

        bot = StubBot(player_frames=1e9)
        session = LiveSession(None, Detector(), bot, seconds=0.15, fps=60,
                               size=(640, 360))
        summary = session.run()
        self.assertEqual(summary["bars"], 2)
        self.assertEqual(summary["held"], 1)
        self.assertEqual(summary["identified"], 5)


class RealCaptureRouteTest(unittest.TestCase):
    """The shipped 1080p captures through the whole route: detect, read, decide.

    `IntegrationTest` rehearses the route on a drawn frame; these run the two
    real captures the bot was calibrated on, through the detector, the HUD
    reader and the real playstyle. A change that breaks the wiring between
    them - a HUD that stops seeing the detector's enemy health, a box that
    stops being a player - is caught here instead of in a match. No device is
    built and nothing is sent.
    """

    def rehearsal(self, name, seconds=0.5):
        path = os.path.join(ROOT, "docs", "calibration", name)
        if not os.path.exists(path):
            self.skipTest("missing %s" % name)
        try:
            import numpy  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy + Pillow")
        # A capture that no longer decodes is a regression, not a skip.
        source = ImageSource(path)
        return run_route(source, seconds=seconds)

    def test_the_wounded_capture_drives_the_whole_route(self):
        from vanta.core.stage import Stage

        bot, shadow, summary = self.rehearsal("showdown-duo-damaged-1080p.webp")
        self.assertTrue(summary["seen_match"], "the player bar is there")
        self.assertEqual(summary["bars"], 2, summary)
        self.assertEqual(summary["held"], 0, summary)
        world = bot.api.world
        self.assertIsNotNone(world.player, "the body under the bar is the player")
        self.assertAlmostEqual(world.player_hp, 0.775, delta=0.03)
        self.assertEqual(len(world.enemy_hp), 1, world.enemy_hp)
        # The HUD's number must be the detector's, not a second reading of
        # the bar: that path measured 0.4167 here, and delta=0.005 tells the
        # two apart, so a reverted owner fails this test.
        enemy_bars = [bar for bar in bot.detector.bars
                      if not bar.ally and not bar.mate]
        self.assertEqual(len(enemy_bars), 1, label_bars(bot.detector.bars))
        self.assertAlmostEqual(world.enemy_hp[0], enemy_bars[0].fill, places=6)
        self.assertAlmostEqual(world.enemy_hp[0], 0.404, delta=0.005)
        self.assertEqual(bot.stage.stage, Stage.MATCH)
        self.assertGreater(shadow.moves, 0, "the brain wants to move")

    def test_the_single_frame_report_reads_like_a_tool(self):
        from vanta.core.screenvision import BarDetector, pick_player

        path = os.path.join(ROOT, "docs", "calibration",
                            "showdown-duo-damaged-1080p.webp")
        if not os.path.exists(path):
            self.skipTest("missing the wounded capture")
        source = ImageSource(path)
        try:
            frame = source.grab()
        finally:
            source.close()
        height, width = int(frame.shape[0]), int(frame.shape[1])
        detector = BarDetector(width, height)
        detector.detect(frame)
        player = pick_player(detector.bars, width, height)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            live._frame_report(detector, player, frame, width, height)
        text = out.getvalue()
        self.assertIn("VANTA", text)
        self.assertIn("frame %dx%d" % (width, height), text)
        self.assertIn("  bars    ally#1 111x12", text)
        self.assertIn("  ids     2 handed out", text)
        self.assertIn("  player  111x12", text)
        self.assertIn("hp 77%", text)

    def test_the_full_health_capture_drives_the_whole_route(self):
        from vanta.core.stage import Stage

        bot, _shadow, summary = self.rehearsal("showdown-duo-1080p.webp")
        self.assertTrue(summary["seen_match"])
        self.assertEqual(summary["bars"], 2, summary)
        world = bot.api.world
        self.assertIsNotNone(world.player)
        self.assertAlmostEqual(world.player_hp, 1.0, delta=0.02)
        self.assertEqual(world.enemy_hp, [])
        self.assertEqual(bot.stage.stage, Stage.MATCH)


    def test_the_cli_preflight_answers_json_without_a_device(self):
        """The biggest blind region: --check --json runs on a clean runner."""
        out = io.StringIO()
        with mock.patch.object(live, "find_tools",
                               return_value=Tools(adb=None)):
            with contextlib.redirect_stdout(out):
                code = live.main(["--check", "--json"])
        checks = json.loads(out.getvalue())
        self.assertTrue(checks)
        self.assertEqual(checks[0]["state"], "fail")
        self.assertEqual(code, 5)

    def test_the_cli_preflight_answers_ok_when_the_device_is_there(self):
        out = io.StringIO()
        with mock.patch.object(live, "find_tools",
                               return_value=Tools(adb="adb")):
            with contextlib.redirect_stdout(out):
                code = live.main(["--check", "--json"])
        checks = json.loads(out.getvalue())
        self.assertTrue(checks)
        self.assertIn(checks[0]["state"], ("ok", "warn"))
        self.assertIn(code, (0, 5))

    def test_the_cli_refuses_a_replay_that_would_send_input(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = live.main(["--replay", "x.png", "--live", "5"])
        self.assertEqual(code, 6)
        self.assertIn("never sends input", out.getvalue())


class ModelCheckTest(unittest.TestCase):
    """The `--check` model line: optional, but never silently broken.

    `preflight` needs a device before it reaches this line, so the split
    function is what makes the warn/fail difference testable: a model the
    operator named must block arming, one that was auto-discovered must not.
    """

    def setUp(self):
        handle, self.path = tempfile.mkstemp(suffix=".onnx")
        os.close(handle)
        self.addCleanup(os.unlink, self.path)

    def test_no_model_is_a_warning(self):
        with mock.patch.dict(os.environ, {"VANTA_MODEL": ""}):
            check = live.model_check(None, False)
        self.assertEqual(check.state, "warn")
        self.assertIn("bars + scene", check.detail)
        self.assertIn("training/README.md", check.hint)

    def test_a_stale_vanta_model_is_named_not_hidden(self):
        with mock.patch.dict(os.environ, {"VANTA_MODEL": "C:/gone/entities.onnx"}):
            check = live.model_check(None, False)
        self.assertEqual(check.state, "warn")
        self.assertIn("VANTA_MODEL", check.detail)
        self.assertIn("C:/gone/entities.onnx", check.detail)
        self.assertIn("fix VANTA_MODEL", check.hint)

    def test_an_unexpected_loader_error_is_a_check_not_a_traceback(self):
        class InvalidProtobuf(Exception):
            pass

        def boom(path, classes):
            raise InvalidProtobuf("protobuf parsing failed")

        check = live.model_check(self.path, True, loader=boom)
        self.assertEqual(check.state, "fail")
        self.assertIn("protobuf parsing failed", check.detail)
        self.assertIn("readable .onnx", check.hint)

    def test_a_named_model_that_is_missing_fails(self):
        check = live.model_check(os.path.join("nope", "model.onnx"), True)
        self.assertEqual(check.state, "fail")
        self.assertIn("--model", check.hint)

    def test_an_auto_model_that_is_missing_only_warns(self):
        check = live.model_check("nope/model.onnx", False)
        self.assertEqual(check.state, "warn")
        self.assertIn("VANTA_MODEL", check.hint)

    def test_a_named_model_that_cannot_load_fails(self):
        def boom(path, classes):
            raise RuntimeError("onnxruntime is not installed")

        check = live.model_check(self.path, True, loader=boom)
        self.assertEqual(check.state, "fail")
        self.assertIn("onnxruntime", check.hint)
        self.assertIn("onnxruntime is not installed", check.detail)

    def test_an_auto_model_that_cannot_load_only_warns(self):
        def boom(path, classes):
            raise ValueError("the model's class order is required")

        check = live.model_check(self.path, False, loader=boom)
        self.assertEqual(check.state, "warn")
        self.assertIn("class order", check.detail)

    def test_a_model_that_loads_names_its_classes(self):
        class Probe:
            classes = ["player", "enemy", "teammate", "wall", "bush",
                       "ball", "gem"]

        check = live.model_check(self.path, False, loader=lambda path, classes: Probe())
        self.assertEqual(check.state, "ok")
        self.assertIn("7 classes", check.detail)

        class Partial:
            classes = ["player", "enemy", "teammate"]

        partial = live.model_check(self.path, False,
                                   loader=lambda path, classes: Partial())
        self.assertEqual(partial.state, "warn")
        self.assertIn("wall", partial.detail)
        explicit = live.model_check(self.path, True,
                                    loader=lambda path, classes: Partial())
        self.assertEqual(explicit.state, "fail")


class EnvironmentCheckTest(unittest.TestCase):
    """The setup lines `--check` prints even when adb is not installed."""

    def test_missing_scrcpy_warns_for_auto_and_fails_when_selected(self):
        tools = Tools(adb="C:/platform-tools/adb.exe", scrcpy=None)
        automatic = live.scrcpy_check(tools, "auto")
        self.assertEqual(automatic.state, "warn")
        self.assertIn("winget install --exact Genymobile.scrcpy", automatic.hint)
        required = live.scrcpy_check(tools, "scrcpy")
        self.assertEqual(required.state, "fail")
        self.assertIn("Genymobile.scrcpy", required.hint)

    def test_a_found_scrcpy_is_ok(self):
        path = os.path.abspath(__file__)
        check = live.scrcpy_check(Tools(adb="adb.exe", scrcpy=path))
        self.assertEqual(check.state, "ok")
        self.assertEqual(check.detail, path)

    def test_a_stale_scrcpy_path_is_not_called_ok(self):
        tools = Tools(adb="adb.exe", scrcpy="C:/gone/scrcpy.exe")
        automatic = live.scrcpy_check(tools, "auto")
        self.assertEqual(automatic.state, "warn")
        self.assertIn("is not a file", automatic.detail)
        required = live.scrcpy_check(tools, "scrcpy")
        self.assertEqual(required.state, "fail")
        self.assertIn("Genymobile.scrcpy", required.hint)

    def test_missing_onnxruntime_names_the_windows_install_command(self):
        check = live.runtime_check(False)
        self.assertEqual(check.state, "warn")
        self.assertIn('python -m pip install -e ".[live]"', check.hint)
        self.assertIn("python -m pip install onnxruntime", check.hint)

    def test_an_importable_onnxruntime_is_ok(self):
        self.assertEqual(live.runtime_check(True).state, "ok")


class BrawlerGuardTest(unittest.TestCase):
    def test_an_unknown_brawler_refuses_before_the_capture(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = live.main(["--shot", "x.png", "--brawler", "nobody"])
        self.assertEqual(code, 4)
        self.assertIn("unknown brawler: nobody", out.getvalue())


class ShotFailureTest(unittest.TestCase):
    """`--shot` with a model that cannot load fails as a report, not a traceback."""

    def test_a_shot_capture_with_a_missing_model_exits_4(self):
        import numpy as np

        class Source:
            def grab(self):
                return np.zeros((720, 1280, 3), dtype=np.uint8)

        out = io.StringIO()
        with mock.patch.object(live, "find_tools",
                               return_value=Tools(adb="adb", serial="s")), \
                mock.patch.object(live, "open_source",
                                  return_value=(Source(), "window")), \
                contextlib.redirect_stdout(out):
            code = live.main(["--shot", os.path.join(tempfile.gettempdir(),
                                                     "vanta-shot.png"),
                              "--model", os.path.join("nope", "model.onnx")])
        self.assertEqual(code, 4)
        self.assertIn("cannot start", out.getvalue())
        self.assertIn("no model", out.getvalue())


if __name__ == "__main__":
    unittest.main()
