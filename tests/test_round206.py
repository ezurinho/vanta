"""0.9.5: rare MuMu 12 viewports, stale profile self-heal and scaled taps.

The real failure on the owner's PC: MuMu Player 12 moved to 1920x1080 while
the saved profile was 1280x720, so `--check` refused with "differs from
calibration ... rerun vanta setup".  The real MuMu 12 window frames
(1920x1120, 1297x780) and the scaled scrcpy stream (720x404) were also
refused as "not a supported viewport".  This round accepts any plausible game
frame, moves a stale profile to the live size by itself, scales taps from a
scaled capture to the device, and lets a full-auto run start Brawl Stars when
it is closed.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

import numpy as np  # noqa: F401  (imported before a sys.modules patch runs)

from tests.test_screenvision import drawn_frame
from vanta.core import doctor, live, profiles
from vanta.core.input import AdbDevice
from vanta.core.live import Tools, device_frame_size, preflight, ready_to_arm


class RareViewportTest(unittest.TestCase):
    def test_mumu_12_window_and_scaled_streams_are_plausible(self):
        for pair in ((1297, 780), (1920, 1120), (1600, 928), (1280, 748),
                     (960, 540), (960, 536), (720, 404), (720, 408),
                     (1280, 721), (640, 360)):
            with self.subTest(pair=pair):
                self.assertIsNone(profiles.resolution_problem(*pair))

    def test_tiny_square_and_strip_frames_are_still_refused(self):
        for pair in ((800, 600), (500, 500), (1280, 100), (320, 240),
                     (4000, 1000)):
            with self.subTest(pair=pair):
                problem = profiles.resolution_problem(*pair)
                self.assertIn("not a supported viewport", problem)
                self.assertIn("aspect", problem)

    def test_refusal_names_the_rule_and_the_known_sizes(self):
        problem = profiles.resolution_problem(800, 600)
        self.assertIn("1280x720", problem)
        self.assertIn("640x360", problem)
        self.assertIn("1.5", problem)
        self.assertIn("2.4", problem)


class ProfileRefreshTest(unittest.TestCase):
    def test_refresh_keeps_identity_and_pick_point(self):
        profile = profiles.DeviceProfile(
            "127.0.0.1:16384", "mumu", "C:/MuMu/adb.exe", 1280, 720, 240, 0,
            pick_button=(0.4, 0.6))
        moved = profiles.refresh_profile(profile, 1920, 1080, dpi=280,
                                         rotation=1)
        self.assertEqual(moved.serial, profile.serial)
        self.assertEqual(moved.source, "mumu")
        self.assertEqual(moved.adb, "C:/MuMu/adb.exe")
        self.assertEqual((moved.width, moved.height), (1920, 1080))
        self.assertEqual(moved.dpi, 280)
        self.assertEqual(moved.rotation, 1)
        self.assertEqual(moved.pick_button, (0.4, 0.6))
        self.assertAlmostEqual(moved.scale[0], 1.0 / 1920)
        self.assertAlmostEqual(moved.scale[1], 1.0 / 1080)

    def test_refresh_without_live_dpi_keeps_the_saved_density(self):
        profile = profiles.DeviceProfile(
            "phone", "usb", "adb", 1080, 2400, 420, 0)
        moved = profiles.refresh_profile(profile, 1920, 1080)
        self.assertEqual(moved.dpi, 420)
        self.assertEqual(moved.rotation, 0)

    def test_profile_matches_accepts_a_rotation(self):
        profile = profiles.DeviceProfile(
            "phone", "usb", "adb", 1080, 2400, 420, 0)
        self.assertTrue(profiles.profile_matches(profile, 1080, 2400))
        self.assertTrue(profiles.profile_matches(profile, 2400, 1080))
        self.assertFalse(profiles.profile_matches(profile, 1920, 1080))
        self.assertTrue(profiles.profile_matches(None, 1920, 1080))

    def test_profile_path_does_not_create_the_folder(self):
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "missing")
            path = profiles.profile_path("127.0.0.1:16384", folder)
            self.assertTrue(path.endswith("127.0.0.1_16384.json"))
            self.assertFalse(os.path.isdir(folder))
            self.assertFalse(profiles.profile_exists("127.0.0.1:16384", folder))


class ScreenCheckTest(unittest.TestCase):
    def test_a_stale_profile_is_moved_and_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"VANTA_PROFILE_DIR": folder}):
                profile = profiles.DeviceProfile(
                    "127.0.0.1:16384", "mumu", "C:/MuMu/adb.exe",
                    1280, 720, 240, 0, pick_button=(0.4, 0.6))
                profiles.save_profile(profile, folder)
                tools = Tools(adb="C:/MuMu/adb.exe", serial=profile.serial,
                              how="mumu", profile=profile)
                check = live.screen_check(tools, (1920, 1080), dpi=280,
                                          rotation=1)
                self.assertEqual(check.state, "warn")
                self.assertIn("profile updated from 1280x720 to 1920x1080",
                              check.hint)
                self.assertNotIn("not saved", check.hint)
                saved = profiles.load_profile(profile.serial, folder)
                self.assertEqual((saved.width, saved.height), (1920, 1080))
                self.assertEqual(saved.dpi, 280)
                self.assertEqual(saved.rotation, 1)
                self.assertEqual(saved.pick_button, (0.4, 0.6))
                self.assertEqual(live.profile_check(tools, (1920, 1080)).state,
                                 "ok")

    def test_a_profile_with_no_file_is_moved_in_memory_only(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"VANTA_PROFILE_DIR": folder}):
                profile = profiles.DeviceProfile(
                    "127.0.0.1:16416", "mumu", "C:/MuMu/adb.exe",
                    1280, 720, 240, 0)
                tools = Tools(adb="C:/MuMu/adb.exe", serial=profile.serial,
                              how="mumu", profile=profile)
                check = live.screen_check(tools, (1920, 1080))
                self.assertEqual(check.state, "warn")
                self.assertIn("(not saved)", check.hint)
                self.assertEqual((tools.profile.width, tools.profile.height),
                                 (1920, 1080))
                self.assertFalse(profiles.profile_exists(profile.serial))

    def test_an_implausible_live_size_is_still_a_failure(self):
        profile = profiles.DeviceProfile(
            "phone", "usb", "adb", 1280, 720, 240, 0)
        tools = Tools(adb="adb", serial="phone", profile=profile)
        check = live.screen_check(tools, (800, 600))
        self.assertEqual(check.state, "fail")
        self.assertIn("not a supported viewport", check.hint)
        self.assertEqual((tools.profile.width, tools.profile.height),
                         (1280, 720))

    def test_a_rotation_is_not_drift_and_does_not_rewrite(self):
        profile = profiles.DeviceProfile(
            "phone", "usb", "adb", 1280, 720, 240, 0)
        tools = Tools(adb="adb", serial="phone", profile=profile)
        check = live.screen_check(tools, (720, 1280))
        self.assertEqual(check.state, "ok")
        self.assertEqual(live.profile_check(tools, (720, 1280)).state, "ok")
        self.assertEqual((tools.profile.width, tools.profile.height),
                         (1280, 720))


class _FakeAdb:
    def __init__(self, size=(1280, 720), pid=None, launch=True):
        self.size_now = size
        self.pid = pid
        self.launch = launch
        self.launched = 0
        self.density_reads = 0
        self.rotation_reads = 0

    def state(self):
        return "device"

    def connect(self):
        return True

    def size(self):
        return self.size_now

    def density(self):
        self.density_reads += 1
        return 240

    def rotation(self):
        self.rotation_reads += 1
        return 1

    def game_pid(self):
        return self.pid

    def model(self):
        return "MuMu"

    def launch_game(self, note=None):
        self.launched += 1
        if self.launch:
            self.pid = 4321
        return self.launch

    def run(self, *args, **kwargs):
        return (0, b"vanta")


class _FakeSource:
    name = "fake window"

    def __init__(self, frame):
        self.frame = frame

    def grab(self):
        return self.frame

    def close(self):
        pass


class PreflightTest(unittest.TestCase):
    def _preflight(self, adb, profile=None, launch_game=False):
        source = _FakeSource(drawn_frame(1280, 720))
        patches = [
            mock.patch.object(live, "Adb", lambda *a, **k: adb),
            mock.patch.object(live, "open_source",
                              lambda *a, **k: (source, "window")),
            mock.patch.object(live, "pick_player", lambda *a: None),
            mock.patch.object(live, "input_latency", lambda *a, **k: 10.0),
            mock.patch.object(
                live, "HudReader",
                lambda: type("H", (), {"read": lambda s, *a, **k: None})()),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        tools = Tools(adb="C:/MuMu/adb.exe", serial="127.0.0.1:16384",
                      how="mumu", profile=profile)
        return preflight(tools, capture_seconds=0.05, launch_game=launch_game)

    @staticmethod
    def _named(checks):
        return {check.name: check for check in checks}

    def test_a_stale_profile_does_not_block_a_full_auto_run(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"VANTA_PROFILE_DIR": folder}):
                profile = profiles.DeviceProfile(
                    "127.0.0.1:16384", "mumu", "C:/MuMu/adb.exe",
                    1280, 720, 240, 0)
                profiles.save_profile(profile, folder)
                adb = _FakeAdb(size=(1920, 1080), pid=4242)
                checks = self._named(self._preflight(adb, profile=profile))
                self.assertEqual(checks["screen"].state, "warn")
                self.assertIn("profile updated from 1280x720 to 1920x1080",
                              checks["screen"].hint)
                self.assertEqual(adb.density_reads, 1)
                self.assertEqual(adb.rotation_reads, 1)
                ok, why = ready_to_arm(list(checks.values()),
                                       require_match=False)
                self.assertTrue(ok, why)
                saved = profiles.load_profile(profile.serial, folder)
                self.assertEqual((saved.width, saved.height), (1920, 1080))
                self.assertEqual(saved.dpi, 240)
                self.assertEqual(saved.rotation, 1)

    def test_no_drift_reads_no_density_or_rotation(self):
        profile = profiles.DeviceProfile(
            "127.0.0.1:16384", "mumu", "C:/MuMu/adb.exe", 1280, 720, 240, 0)
        adb = _FakeAdb(size=(1280, 720), pid=4242)
        checks = self._named(self._preflight(adb, profile=profile))
        self.assertEqual(checks["screen"].state, "ok")
        self.assertEqual(adb.density_reads, 0)
        self.assertEqual(adb.rotation_reads, 0)

    def test_full_auto_launches_a_closed_game(self):
        adb = _FakeAdb(pid=None, launch=True)
        checks = self._named(self._preflight(adb, launch_game=True))
        self.assertEqual(adb.launched, 1)
        self.assertEqual(checks["game"].state, "ok")
        self.assertIn("pid 4321 (launched)", checks["game"].detail)

    def test_a_launch_that_fails_names_the_next_step(self):
        adb = _FakeAdb(pid=None, launch=False)
        checks = self._named(self._preflight(adb, launch_game=True))
        self.assertEqual(checks["game"].state, "fail")
        self.assertIn("did not start", checks["game"].detail)
        self.assertIn("open Brawl Stars", checks["game"].hint)

    def test_check_does_not_launch_the_game(self):
        adb = _FakeAdb(pid=None, launch=True)
        checks = self._named(self._preflight(adb, launch_game=False))
        self.assertEqual(adb.launched, 0)
        self.assertEqual(checks["game"].state, "fail")
        self.assertIn("is not running", checks["game"].detail)


class LaunchGameTest(unittest.TestCase):
    def test_launch_waits_for_the_pid(self):
        adb = live.Adb("adb")
        pids = [None, None, 777]
        calls = []

        def run(*args, **kwargs):
            calls.append(args)
            return (0, "Events injected: 1")

        with mock.patch.object(adb, "run", run), \
                mock.patch.object(adb, "game_pid",
                                  lambda: pids.pop(0) if pids else 777):
            self.assertTrue(adb.launch_game(wait=2.0))
        self.assertEqual(len(calls), 1)
        self.assertIn("monkey", " ".join(calls[0]))

    def test_launch_gives_up_after_the_wait(self):
        adb = live.Adb("adb")
        with mock.patch.object(adb, "run", lambda *a, **k: (0, "")), \
                mock.patch.object(adb, "game_pid", lambda: None):
            self.assertFalse(adb.launch_game(wait=0.0))


class _FakeChannel:
    def __init__(self):
        self.alive = True
        self.error = None
        self.commands = []

    def move(self, command):
        self.commands.append(command)

    def run(self, command):
        self.commands.append(command)


class ScaledTapTest(unittest.TestCase):
    def test_frame_pixels_scale_to_the_device(self):
        channel = _FakeChannel()
        device = AdbDevice(channel=channel, frame_size=(720, 404),
                           device_size=(1280, 720))
        device.tap(360, 202)
        self.assertEqual(channel.commands,
                         ["input touchscreen tap 640 360"])

    def test_scaled_swipe_scales_both_ends(self):
        channel = _FakeChannel()
        device = AdbDevice(channel=channel, frame_size=(720, 404),
                           device_size=(1280, 720))
        device.swipe(360, 202, 360, 303, ms=45)
        self.assertEqual(channel.commands,
                         ["input touchscreen swipe 640 360 640 540 45"])

    def test_control_gets_frame_coordinates(self):
        # The scrcpy control server is built with the frame size and maps
        # frame pixels to the display itself; only the adb fallback scales.
        fake = mock.Mock()
        fake.alive = True
        fake.tap.return_value = None
        channel = _FakeChannel()
        device = AdbDevice(channel=channel, control=fake,
                           frame_size=(720, 404), device_size=(1280, 720))
        device.tap(360, 202)
        fake.tap.assert_called_once_with(360, 202)
        self.assertEqual(channel.commands, [])

    def test_equal_or_missing_sizes_do_not_scale(self):
        channel = _FakeChannel()
        device = AdbDevice(channel=channel, frame_size=(1280, 720),
                           device_size=(1280, 720))
        device.tap(10, 20)
        self.assertEqual(channel.commands, ["input touchscreen tap 10 20"])
        channel2 = _FakeChannel()
        plain = AdbDevice(channel=channel2)
        plain.tap(10, 20)
        self.assertEqual(channel2.commands, ["input touchscreen tap 10 20"])

    def test_flip_y_uses_the_device_height(self):
        channel = _FakeChannel()
        device = AdbDevice(channel=channel, frame_size=(720, 404),
                           device_size=(1280, 720))
        device.flip_y = True
        device.tap(360, 101)
        self.assertEqual(channel.commands,
                         ["input touchscreen tap 640 540"])

    def test_device_frame_size_matches_the_frame_orientation(self):
        self.assertEqual(device_frame_size((720, 1280), (1280, 720)),
                         (1280, 720))
        self.assertEqual(device_frame_size((1920, 1080), (720, 404)),
                         (1920, 1080))
        self.assertEqual(device_frame_size((720, 1280), (720, 404)),
                         (1280, 720))
        self.assertIsNone(device_frame_size(None, (1280, 720)))
        self.assertIsNone(device_frame_size((0, 0), (1280, 720)))


class DoctorTest(unittest.TestCase):
    def test_doctor_heals_a_stale_profile_with_the_live_density(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"VANTA_PROFILE_DIR": folder}):
                profile = profiles.DeviceProfile(
                    "127.0.0.1:16384", "mumu", "C:/MuMu/adb.exe",
                    1280, 720, 240, 0)
                profiles.save_profile(profile, folder)
                adb = _FakeAdb(size=(1920, 1080), pid=4242)
                tools = Tools(adb="C:/MuMu/adb.exe", serial=profile.serial,
                              how="mumu", profile=profile)
                with mock.patch.object(doctor.live, "Adb",
                                       lambda *a, **k: adb):
                    report = doctor.inspect(tools=tools)
                self.assertNotIn("screen", report.missing)
                screen = next(check for check in report.checks
                              if check.name == "screen")
                self.assertEqual(screen.state, "warn")
                self.assertIn("profile updated from 1280x720 to 1920x1080",
                              screen.hint)
                saved = profiles.load_profile(profile.serial, folder)
                self.assertEqual((saved.width, saved.height), (1920, 1080))


if __name__ == "__main__":
    unittest.main()
