"""Profiles, device inventory, live viewport changes and `vanta doctor`.

Everything here is offline: the ADB implementations are small fakes with the
same strings a real `adb shell` prints, and no emulator, game, window or
network endpoint is touched.
"""
import contextlib
import io
import os
import tempfile
import time
import unittest
from unittest import mock

from tests.test_screenvision import drawn_frame
from vanta import __main__ as cli
from vanta.core import doctor, emulators, live, profiles, setup
from vanta.core.geometry import Rect
from vanta.core.live import InputPolicy, Layout, LiveSession, Tools
from vanta.core.loop import Bot


class ProfileFileTest(unittest.TestCase):
    def test_the_bundled_profiles_cover_the_supported_sources(self):
        found = emulators.load_profiles()
        self.assertEqual([item.key for item in found],
                         ["mumu", "bluestacks", "ldplayer", "generic"])
        by_key = {item.key: item for item in found}
        self.assertIn(16384, by_key["mumu"].ports)
        self.assertIn(16416, by_key["mumu"].ports)
        self.assertIn(7555, by_key["mumu"].ports)
        self.assertIn("MuMuManager.exe", by_key["mumu"].manager_paths[0])
        self.assertIn("HD-Adb.exe", by_key["bluestacks"].adb_paths[0])
        self.assertIn("dnplayer.exe", by_key["ldplayer"].processes)
        self.assertTrue(by_key["generic"].usb)
        self.assertEqual(by_key["generic"].ports, ())

    def test_a_custom_profile_expands_environment_paths(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "emulators.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    'schema = 1\n'
                    '[profiles.custom]\n'
                    'label = "Custom"\n'
                    'adb_paths = ["${ProgramFiles}/Custom/adb.exe"]\n'
                    'port_base = 17000\nport_step = 2\nport_instances = 2\n'
                    'port_offsets = [0, 1]\n'
                    '[profiles.generic]\nlabel = "Android"\nusb = true\n')
            found = emulators.load_profiles(
                path, env={"ProgramFiles": os.path.join(root, "PF")})
        self.assertEqual(found[0].label, "Custom")
        self.assertEqual(found[0].adb_paths[0],
                         os.path.join(root, "PF", "Custom", "adb.exe"))
        self.assertEqual(found[0].ports, (17000, 17001, 17002, 17003))

    def test_a_config_without_a_generic_profile_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "emulators.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('schema = 1\n[profiles.one]\nlabel = "One"\n')
            with self.assertRaises(emulators.EmulatorConfigError):
                emulators.load_profiles(path)

    def test_a_serial_maps_to_a_declared_port_without_probing(self):
        found = emulators.load_profiles()
        self.assertEqual(
            emulators.profile_for_serial("127.0.0.1:16416", found).key, "mumu")
        self.assertEqual(
            emulators.profile_for_serial("emulator-5557", found).key, "ldplayer")
        self.assertEqual(
            emulators.profile_for_serial("emulator-5554", found).key, "ldplayer")
        self.assertIsNone(
            emulators.profile_for_serial("127.0.0.1:17777", found))

    def test_a_phone_over_wifi_is_not_stolen_by_an_emulator_port(self):
        found = emulators.load_profiles()
        self.assertIsNone(
            emulators.profile_for_serial("192.168.1.50:5555", found))
        self.assertIsNone(
            emulators.profile_for_serial("192.168.1.50:16416", found))
        self.assertEqual(
            setup._classify_source("192.168.1.50:5555", None, None, []),
            "generic")

    def test_a_running_emulator_names_the_shared_5555_port(self):
        """BlueStacks and LDPlayer both use 5555; the live process decides."""
        with tempfile.TemporaryDirectory() as root:
            system = os.path.join(root, "system", "adb.exe")
            os.makedirs(os.path.dirname(system))
            with open(system, "wb"):
                pass
            specs = [
                setup.Emulator("bluestacks", "BlueStacks", (system,),
                               ports=(5555, 5554),
                               processes=("HD-Player.exe",)),
                setup.Emulator("ldplayer", "LDPlayer", (system,),
                               ports=(5555,), processes=("dnplayer.exe",)),
            ]

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "127.0.0.1:5555\tdevice\n")
                if "size" in argv:
                    return 0, "Physical size: 1920x1080\n"
                if "density" in argv:
                    return 0, "Physical density: 240\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 1\n"
                return 0, ""

            found = setup.discover(
                env={"VANTA_ADB": system}, exists=os.path.isfile,
                which=lambda name: None, run=run,
                port_open=lambda port: False, specs=specs,
                running={"dnplayer.exe"}, probe_ports=False)
        self.assertEqual([(item.serial, item.source) for item in found],
                         [("127.0.0.1:5555", "ldplayer")])


class GeometryTest(unittest.TestCase):
    def test_normalized_points_use_the_live_frame_and_dpi_is_carried(self):
        geometry = profiles.ScreenGeometry(1280, 720, dpi=240, rotation=1)
        self.assertEqual(geometry.point(0.25, 0.75), (320.0, 540.0))
        self.assertEqual(geometry.normalized(320.0, 540.0), (0.25, 0.75))
        self.assertEqual(geometry.rotated().resolution, "720x1280")

    def test_supported_resolutions_include_both_orientations(self):
        self.assertIsNone(profiles.resolution_problem(1280, 720))
        self.assertIsNone(profiles.resolution_problem(1080, 2400))
        self.assertIsNone(profiles.resolution_problem(2400, 1080))
        self.assertIn("not a supported viewport",
                      profiles.resolution_problem(800, 600))
        self.assertIn("not a supported viewport",
                      profiles.resolution_problem(1280, 100))

    def test_rare_mumu_and_scaled_frames_are_accepted(self):
        for pair in ((1297, 780), (1920, 1120), (1600, 928), (1280, 748),
                     (960, 540), (960, 536), (720, 404), (720, 408),
                     (1280, 721), (640, 360), (780, 1297), (1120, 1920)):
            with self.subTest(pair=pair):
                self.assertIsNone(profiles.resolution_problem(*pair))
        for pair in ((800, 600), (500, 500), (1280, 100), (4000, 1000),
                     (320, 240), (100, 100)):
            with self.subTest(pair=pair):
                problem = profiles.resolution_problem(*pair)
                self.assertIn("not a supported viewport", problem)
                self.assertIn("aspect", problem)

    def test_rotation_is_not_calibration_drift(self):
        profile = profiles.DeviceProfile(
            "phone", "usb", "adb", 1080, 2400, 420, 0)
        self.assertIsNone(profiles.profile_drift(profile, 2400, 1080))
        self.assertIsNone(profiles.profile_drift(profile, 1080, 2400))
        drift = profiles.profile_drift(profile, 1920, 1080)
        self.assertIn("differs from calibration", drift)
        self.assertIn("vanta setup", drift)


class FakeShellAdb:
    """The subset of `setup.Adb` a phone exposes, with realistic output."""

    def __init__(self, serial="127.0.0.1:16416", state="device",
                 size="Physical size: 1920x1080\n",
                 density="Physical density: 240\n",
                 rotation="SurfaceOrientation: 1\n"):
        self.path = "C:/MuMu/adb.exe"
        self.serial = serial
        self.state_now = state
        self.size = size
        self.density = density
        self.rotation = rotation
        self.calls = []

    def devices(self):
        return [(self.serial, self.state_now)]

    def shell(self, serial, *args):
        self.calls.append((serial, args))
        joined = " ".join(args)
        if joined == "getprop ro.product.model":
            return "MuMu"
        if joined == "wm size":
            return self.size
        if joined == "wm density":
            return self.density
        if joined == "dumpsys input":
            return self.rotation
        if joined == "settings get system user_rotation":
            return ""
        return ""

    def state(self, serial):
        return self.state_now


class DeviceInventoryTest(unittest.TestCase):
    def test_read_device_reports_model_resolution_dpi_rotation_and_port(self):
        info = setup.read_device(FakeShellAdb(), "127.0.0.1:16416",
                                 "mumu", lang="en")
        self.assertEqual(info.model, "MuMu")
        self.assertEqual(info.resolution, (1920, 1080))
        self.assertEqual(info.dpi, 240)
        self.assertEqual(info.rotation, 1)
        self.assertEqual(info.port, 16416)
        self.assertEqual(info.source, "mumu")
        self.assertEqual(info.as_profile().resolution, "1920x1080")

    def test_list_devices_keeps_only_online_rows_and_uses_adb_devices(self):
        class TwoPhones(FakeShellAdb):
            def devices(self):
                return [("phone", "device"), ("offline", "offline")]

            def shell(self, serial, *args):
                if "getprop ro.product.model" in " ".join(args):
                    return serial
                return super().shell(serial, *args)

        found = setup.list_devices(TwoPhones(), "usb", accept=setup._is_usb,
                                   lang="en")
        self.assertEqual([item.serial for item in found], ["phone"])
        self.assertEqual(found[0].port, None)
        self.assertEqual(found[0].model, "phone")

    def test_a_half_answered_device_is_still_listed_for_the_doctor(self):
        adb = FakeShellAdb(size="", density="")
        info = setup.list_devices(adb, "generic")[0]
        self.assertIsNone(info.width)
        self.assertIsNone(info.dpi)


class UnexpectedViewportTest(unittest.TestCase):
    def test_an_unsupported_screen_fails_preflight_and_names_the_sizes(self):
        class Adb:
            def state(self):
                return "device"

            def connect(self):
                return True

            def size(self):
                return (800, 600)

            def game_pid(self):
                return 1

            def run(self, *args, **kwargs):
                return (0, b"vanta")

        class Source:
            name = "fake"

            def grab(self):
                return drawn_frame(1280, 720)

            def close(self):
                pass

        with mock.patch.object(live, "Adb", lambda *a, **k: Adb()), \
                mock.patch.object(live, "open_source",
                                  lambda *a, **k: (Source(), "window")):
            checks = live.preflight(Tools(adb="adb"), capture_seconds=0.01)
            screen = next(check for check in checks if check.name == "screen")
        self.assertEqual(screen.state, "fail")
        self.assertIn("not a supported viewport", screen.hint)
        self.assertIn("1280x720", screen.hint)


class ResizeTest(unittest.TestCase):
    def test_input_policy_recomputes_buttons_after_a_rotation(self):
        class Device:
            def __init__(self):
                self.taps = []

            def tap(self, x, y):
                self.taps.append((x, y))

        device = Device()
        policy = InputPolicy(device, Layout(), 1280, 720, allow=("attack",))
        policy.resize(1920, 1080, Layout())
        policy.tap_normalized(0.889, 0.747)
        self.assertEqual(len(device.taps), 1)
        self.assertAlmostEqual(device.taps[0][0], 0.889 * 1920)
        self.assertAlmostEqual(device.taps[0][1], 0.747 * 1080)

    def test_bot_rescale_moves_origin_and_buttons(self):
        bot = Bot.__new__(Bot)
        bot.origin = (0, 0)
        bot.buttons = {}
        bot.rescale(Layout(), 1920, 1080)
        self.assertEqual(bot.origin, Layout().origin(1920, 1080))
        self.assertEqual(bot.buttons["attack"], Layout().buttons(1920, 1080)["attack"])
        self.assertEqual(bot.buttons["gadget"], (-1.0, -1.0))

    def test_a_live_session_recalculates_zones_instead_of_halting(self):
        class Resizer:
            def __init__(self):
                self.sizes = []

            def resize(self, width, height, layout):
                self.sizes.append((width, height))

        class World:
            width = 1280
            height = 720
            player = Rect(20, 20, 40, 40)

        class Stats:
            last_device_error = None
            actions = 0

        class Stage:
            stage = None

        class BotStub:
            def __init__(self):
                self.api = type("Api", (), {"world": World()})()
                self.stats = Stats()
                self.stage = Stage()
                self.device = Resizer()
                self.steps = 0
                self.rescaled = []

            def step(self):
                self.steps += 1
                if self.steps == 2:
                    self.api.world.width = 1920
                    self.api.world.height = 1080
                time.sleep(0.001)

            def rescale(self, layout, width, height):
                self.rescaled.append((width, height))

        bot = BotStub()
        session = LiveSession(None, None, bot, seconds=0.2, fps=200,
                              size=(1280, 720), layout=Layout())
        summary = session.run()
        self.assertEqual(summary["reason"], "time")
        self.assertGreaterEqual(summary["resizes"], 1)
        self.assertIn((1920, 1080), bot.rescaled)
        self.assertIn((1920, 1080), bot.device.sizes)

    def test_an_unsupported_resize_stops_before_sending_old_pixels(self):
        class World:
            width = 1280
            height = 720
            player = Rect(20, 20, 40, 40)

        class BotStub:
            def __init__(self):
                self.api = type("Api", (), {"world": World()})()
                self.stats = type("Stats", (), {"last_device_error": None,
                                                "actions": 0})()
                self.stage = type("Stage", (), {"stage": None})()
                self.steps = 0

            def step(self):
                self.steps += 1
                self.api.world.width = 800
                self.api.world.height = 600

            def rescale(self, layout, width, height):
                raise AssertionError("unsupported size must not rescale")

        session = LiveSession(None, None, BotStub(), seconds=1.0, fps=60,
                              size=(1280, 720), layout=Layout())
        summary = session.run()
        self.assertIn("not a supported viewport", summary["reason"])
        self.assertEqual(summary["resizes"], 0)


class DiscoveryTest(unittest.TestCase):
    def _spec(self, root, key, port):
        adb = os.path.join(root, key, "adb.exe")
        os.makedirs(os.path.dirname(adb), exist_ok=True)
        with open(adb, "wb"):
            pass
        return setup.Emulator(key, key.title(), (adb,), ports=(port,))

    def test_each_emulator_profile_saves_the_simulated_device(self):
        cases = (("mumu", 16416), ("bluestacks", 5555), ("ldplayer", 5557))
        for key, port in cases:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as root:
                spec = self._spec(root, key, port)
                folder = os.path.join(root, "profiles")
                calls = []

                def run(argv, timeout=8.0, calls=calls):
                    calls.append(list(argv))
                    if "devices" in argv:
                        return 0, "List of devices attached\n"
                    if "connect" in argv:
                        return 0, "connected\n"
                    if "get-state" in argv:
                        return 0, "device\n"
                    if "size" in argv:
                        return 0, "Physical size: 1920x1080\n"
                    if "density" in argv:
                        return 0, "Physical density: 240\n"
                    if "dumpsys" in argv:
                        return 0, "SurfaceOrientation: 1\n"
                    return 0, ""

                out = io.StringIO()
                with mock.patch.object(setup, "emulator_specs",
                                       return_value=[spec]), \
                        contextlib.redirect_stdout(out):
                    code = setup.detect(
                        env={}, exists=os.path.isfile, which=lambda name: None,
                        run=run,
                        port_open=lambda candidate, port=port: candidate == port,
                        folder=folder, lang="en")
                self.assertEqual(code, 0, out.getvalue())
                saved = profiles.latest_profile(folder)
                self.assertEqual(saved.source, key)
                self.assertEqual(saved.serial, "127.0.0.1:%d" % port)
                self.assertEqual(saved.resolution, "1920x1080")
                self.assertEqual(calls[0][1:], ["devices"],
                                 "adb devices must be the first query")

    def test_the_profile_that_matches_a_connected_port_wins_before_guessing(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "adb.exe")
            with open(adb, "wb"):
                pass
            munu = setup.Emulator("mumu", "MuMu", (adb,), ports=(16384, 16416))
            calls = []

            def run(argv, timeout=8.0):
                calls.append(list(argv))
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "127.0.0.1:16416\tdevice\n")
                if "get-state" in argv:
                    return 0, "device\n"
                if "size" in argv:
                    return 0, "Physical size: 1280x720\n"
                if "density" in argv:
                    return 0, "Physical density: 240\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 1\n"
                return 0, ""

            out = io.StringIO()
            with mock.patch.object(setup, "emulator_specs",
                                   return_value=[munu]), \
                    contextlib.redirect_stdout(out):
                code = setup.detect(
                    env={}, exists=os.path.isfile, which=lambda name: None,
                    run=run, port_open=lambda port: False,
                    folder=os.path.join(root, "profiles"), lang="en")
            self.assertEqual(code, 0, out.getvalue())
            saved = profiles.load_profile("127.0.0.1:16416",
                                          os.path.join(root, "profiles"))
            self.assertEqual(saved.source, "mumu")
            self.assertFalse(any("connect" in call for call in calls),
                             "a serial already listed must not be reconnected")

    def test_an_unknown_tcp_serial_gets_a_generic_profile(self):
        with tempfile.TemporaryDirectory() as root:
            spec = self._spec(root, "mumu", 16384)

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "127.0.0.1:17000\tdevice\n")
                if "size" in argv:
                    return 0, "Physical size: 1080x2400\n"
                if "density" in argv:
                    return 0, "Physical density: 420\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 0\n"
                return 0, ""

            found = setup.discover(env={}, exists=os.path.isfile,
                                   which=lambda name: None, run=run,
                                   specs=[spec])
        self.assertEqual([item.serial for item in found], ["127.0.0.1:17000"])
        self.assertEqual(found[0].source, "generic")
        self.assertEqual(found[0].resolution, (1080, 2400))

    def test_a_live_manager_port_outside_the_declared_list_is_kept(self):
        with tempfile.TemporaryDirectory() as root:
            manager = os.path.join(root, "MuMuManager.exe")
            system = os.path.join(root, "platform-tools", "adb.exe")
            os.makedirs(os.path.dirname(system))
            for path in (manager, system):
                with open(path, "wb"):
                    pass
            spec = setup.Emulator("mumu", "MuMu", (), ports=(16384,),
                                  manager_paths=(manager,))

            def run(argv, timeout=8.0):
                if manager in argv:
                    return 0, '{"adb_port": "17000", "is_android_started": "true"}\n'
                if "devices" in argv:
                    return 0, "List of devices attached\n"
                if "connect" in argv:
                    return 0, "connected\n"
                if "get-state" in argv:
                    return 0, "device\n"
                if "size" in argv:
                    return 0, "Physical size: 1280x720\n"
                if "density" in argv:
                    return 0, "Physical density: 240\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 1\n"
                return 0, ""

            found = setup.discover(
                env={}, exists=os.path.isfile,
                which=lambda name: system if name == "adb" else None,
                run=run, port_open=lambda port: port == 17000, specs=[spec])
        self.assertEqual([item.serial for item in found],
                         ["127.0.0.1:17000"])
        self.assertEqual(found[0].source, "mumu")

    def test_the_fallback_cannot_relabel_an_exact_ldplayer_serial(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "adb.exe")
            with open(adb, "wb"):
                pass
            specs = [
                setup.Emulator("bluestacks", "BlueStacks", (adb,),
                               ports=(5555, 5554)),
                setup.Emulator("ldplayer", "LDPlayer", (adb,),
                               ports=(5555,), serials=("emulator-5554",)),
            ]

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, "List of devices attached\nemulator-5554\tdevice\n"
                if "size" in argv:
                    return 0, "Physical size: 1280x720\n"
                if "density" in argv:
                    return 0, "Physical density: 240\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 1\n"
                return 0, ""

            found = setup.discover(env={}, exists=os.path.isfile,
                                   which=lambda name: None, run=run,
                                   port_open=lambda port: False, specs=specs)
        by_serial = {item.serial: item for item in found}
        self.assertEqual(by_serial["emulator-5554"].source, "ldplayer")
        self.assertNotIn("bluestacks", [item.source for item in found])

    def test_two_online_devices_are_both_kept(self):
        with tempfile.TemporaryDirectory() as root:
            spec = self._spec(root, "mumu", 16384)

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "R58M12345\tdevice\n"
                               "127.0.0.1:16384\tdevice\n")
                if "size" in argv:
                    return 0, "Physical size: 1280x720\n"
                if "density" in argv:
                    return 0, "Physical density: 240\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 1\n"
                return 0, ""

            found = setup.discover(env={}, exists=os.path.isfile,
                                   which=lambda name: None, run=run,
                                   specs=[spec])
        by_serial = {item.serial: item for item in found}
        self.assertEqual(set(by_serial), {"R58M12345", "127.0.0.1:16384"})
        self.assertEqual(by_serial["R58M12345"].source, "usb")
        self.assertEqual(by_serial["127.0.0.1:16384"].source, "mumu")

    def test_a_blue_stacks_device_is_not_relabelled_by_an_ldplayer_probe(self):
        """Both profiles declare 5555; a probe must not steal the owner."""
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "adb.exe")
            with open(adb, "wb"):
                pass
            specs = [
                setup.Emulator("bluestacks", "BlueStacks", (adb,),
                               ports=(5555,), processes=("HD-Player.exe",)),
                setup.Emulator("ldplayer", "LDPlayer", (adb,),
                               ports=(5555,), processes=("dnplayer.exe",)),
            ]

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "127.0.0.1:5555\tdevice\n")
                if "size" in argv:
                    return 0, "Physical size: 1920x1080\n"
                if "density" in argv:
                    return 0, "Physical density: 240\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 1\n"
                if "getprop" in argv:
                    return 0, "BlueStacks 5\n"
                return 0, ""

            found = setup.discover(
                env={"VANTA_ADB": adb}, exists=os.path.isfile,
                which=lambda name: None, run=run,
                port_open=lambda port: False, specs=specs,
                running={"HD-Player.exe"})
        self.assertEqual([(item.serial, item.source) for item in found],
                         [("127.0.0.1:5555", "bluestacks")])

    def test_a_wifi_phone_stays_generic_end_to_end(self):
        with tempfile.TemporaryDirectory() as root:
            specs = []
            for key in ("bluestacks", "ldplayer"):
                adb = os.path.join(root, key, "adb.exe")
                os.makedirs(os.path.dirname(adb))
                with open(adb, "wb"):
                    pass
                specs.append(setup.Emulator(key, key.title(), (adb,),
                                            ports=(5555,)))

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "192.168.1.50:5555\tdevice\n")
                if "get-state" in argv:
                    return 0, "absent\n"
                if "size" in argv:
                    return 0, "Physical size: 1080x2400\n"
                if "density" in argv:
                    return 0, "Physical density: 420\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 0\n"
                if "getprop" in argv:
                    return 0, "Pixel 7\n"
                return 0, ""

            folder = os.path.join(root, "profiles")
            out = io.StringIO()
            with mock.patch.object(setup, "emulator_specs",
                                   return_value=specs), \
                    contextlib.redirect_stdout(out):
                code = setup.detect(
                    env={}, exists=os.path.isfile, which=lambda name: None,
                    run=run, port_open=lambda port: False, folder=folder,
                    lang="en")
            saved = profiles.latest_profile(folder)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIsNotNone(saved, out.getvalue())
        self.assertEqual(saved.serial, "192.168.1.50:5555")
        self.assertEqual(saved.source, "generic")

    def test_two_serials_of_one_boot_are_saved_once(self):
        """MuMu 15 listens on 16384 and 5555; that is one device, not two.

        Repeated with the serials in both orders, without process knowledge
        (`psutil` is not a dependency, so `running=None` is the real case on a
        source install) and with only 5555 online: the chosen adb's own port
        must win every time, not whichever serial `adb devices` listed first.
        """
        for order in (("127.0.0.1:16384", "127.0.0.1:5555"),
                      ("127.0.0.1:5555", "127.0.0.1:16384")):
            for running in ({"MuMuPlayer.exe"}, None):
                for online in (order, ("127.0.0.1:5555",)):
                    with self.subTest(order=order, running=running,
                                      online=online):
                        self._one_boot_is_one_device(order, running, online)

    def _one_boot_is_one_device(self, order, running, online):
        with tempfile.TemporaryDirectory() as root:
            paths = {}
            specs = []
            # The shipped table's shape: 16384 is MuMu's alone, 5555 is shared.
            for key, process, ports in (
                    ("mumu", "MuMuPlayer.exe", (16384,)),
                    ("bluestacks", "HD-Player.exe", (5555,)),
                    ("ldplayer", "dnplayer.exe", (5555,))):
                adb = os.path.join(root, key, "adb.exe")
                os.makedirs(os.path.dirname(adb))
                with open(adb, "wb"):
                    pass
                paths[key] = adb
                specs.append(setup.Emulator(key, key.title(), (adb,),
                                            ports=ports,
                                            processes=(process,)))

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, "List of devices attached\n" + "".join(
                        "%s\tdevice\n" % serial for serial in online)
                if "connect" in argv:
                    return 0, "connected\n"
                if "get-state" in argv:
                    return 0, "device\n"
                if any("boot_id" in arg for arg in argv):
                    return 0, "86965954-579f-42b6-a587-8ceeb6d3b2f4\n"
                if "size" in argv:
                    return 0, "Physical size: 1080x1920\n"
                if "density" in argv:
                    return 0, "Physical density: 240\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 1\n"
                return 0, ""

            # `None` means "no process knowledge" in this test, not "scan
            # the host": a real BlueStacks on the developer's machine must
            # not change the expected source. An empty set is that answer.
            found = setup.discover(
                env={"VANTA_ADB": paths["mumu"]}, exists=os.path.isfile,
                which=lambda name: None, run=run,
                port_open=lambda port: port == 5555, specs=specs,
                running=set() if running is None else running)
        self.assertEqual(len(found), 1, "one boot is one profile")
        item = found[0]
        if "127.0.0.1:16384" in online:
            self.assertEqual((item.serial, item.source),
                             ("127.0.0.1:16384", "mumu"),
                             "the manager port names MuMu, whatever adb's order")
        elif running:
            self.assertEqual((item.serial, item.source),
                             ("127.0.0.1:5555", "mumu"),
                             "the running process names MuMu on a shared port")
        else:
            # Only the shared 5555, and no process list: naming BlueStacks
            # would be a guess about another emulator's device.
            self.assertEqual((item.serial, item.source),
                             ("127.0.0.1:5555", "generic"))

    def test_the_usb_spelling_wins_over_a_tcp_copy_of_the_same_phone(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "adb.exe")
            with open(adb, "wb"):
                pass
            spec = setup.Emulator("mumu", "MuMu", (adb,), ports=(16384,))

            def run(argv, timeout=8.0):
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "R58M12345\tdevice\n"
                               "192.168.1.50:5555\tdevice\n")
                if "connect" in argv:
                    return 0, "connected\n"
                if "get-state" in argv:
                    return 0, "device\n"
                if any("boot_id" in arg for arg in argv):
                    return 0, "same-phone\n"
                if "size" in argv:
                    return 0, "Physical size: 1080x2400\n"
                if "density" in argv:
                    return 0, "Physical density: 420\n"
                if "dumpsys" in argv:
                    return 0, "SurfaceOrientation: 0\n"
                return 0, ""

            found = setup.discover(
                env={}, exists=os.path.isfile, which=lambda name: None,
                run=run, port_open=lambda port: False, specs=[spec],
                running=set())
        self.assertEqual([(item.serial, item.source) for item in found],
                         [("R58M12345", "usb")],
                         "one boot has one stable spelling: its USB serial")


class LightInventoryTest(unittest.TestCase):
    def test_the_light_inventory_ranks_without_reading_a_boot_id(self):
        with tempfile.TemporaryDirectory() as root:
            paths = {}
            specs = []
            for key, process, ports in (
                    ("mumu", "MuMuPlayer.exe", (16384,)),
                    ("bluestacks", "HD-Player.exe", (5555,)),
                    ("ldplayer", "dnplayer.exe", (5555,))):
                adb = os.path.join(root, key, "adb.exe")
                os.makedirs(os.path.dirname(adb))
                with open(adb, "wb"):
                    pass
                paths[key] = adb
                specs.append(setup.Emulator(key, key.title(), (adb,),
                                            ports=ports,
                                            processes=(process,)))
            boot_reads = []

            def run(argv, timeout=8.0):
                if any("boot_id" in arg for arg in argv):
                    boot_reads.append(argv)
                    return 0, "same-boot\n"
                if "devices" in argv:
                    return 0, ("List of devices attached\n"
                               "127.0.0.1:5555\tdevice\n"
                               "127.0.0.1:16384\tdevice\n")
                return 0, ""

            found = setup.discover(
                env={}, exists=os.path.isfile, which=lambda name: None,
                run=run, port_open=lambda port: False, specs=specs,
                probe_ports=False, light=True,
                running={"MuMuPlayer.exe"})
        self.assertEqual(found[0].serial, "127.0.0.1:16384",
                         "the manager port ranks first, whatever adb's order")
        self.assertEqual(found[0].source, "mumu")
        self.assertEqual(boot_reads, [],
                         "the Settings page must not shell out per device")


class SingleAdbTest(unittest.TestCase):
    def test_an_explicit_empty_env_is_not_replaced_by_the_real_one(self):
        # A CI runner has a real system adb on PATH. `env={}` must mean "no
        # environment", not "fall back to os.environ", or these tests would
        # pick up the runner's adb and query it.
        with mock.patch.dict(os.environ, {"VANTA_ADB": "",
                                         "ANDROID_HOME": "",
                                         "ANDROID_SDK_ROOT": ""}), \
                mock.patch("shutil.which", return_value=None):
            chosen, key = setup.choose_adb(env={}, exists=lambda path: False,
                                           which=lambda name: None, specs=[])
        self.assertIsNone(chosen)
        self.assertEqual(key, "missing")
    def test_discovery_uses_one_adb_instead_of_restarting_every_server(self):
        with tempfile.TemporaryDirectory() as root:
            paths = {}
            for key in ("mumu", "bluestacks", "ldplayer"):
                adb = os.path.join(root, key, "adb.exe")
                os.makedirs(os.path.dirname(adb))
                with open(adb, "wb"):
                    pass
                paths[key] = adb
            specs = [setup.Emulator(key, key.title(), (paths[key],),
                                    ports=(16416, 5555, 5557)[index])
                     for index, key in enumerate(("mumu", "bluestacks",
                                                  "ldplayer"))]
            used = []

            def run(argv, timeout=8.0, used=used):
                used.append(argv[0])
                if "devices" in argv:
                    return 0, "List of devices attached\n"
                return 0, ""

            setup.discover(env={}, exists=os.path.isfile,
                           which=lambda name: None, run=run,
                           port_open=lambda port: False, specs=specs,
                           probe_ports=False, running=set())
        self.assertEqual(set(used), {paths["mumu"]},
                         "every installed adb would restart the shared server")

    def test_the_running_emulator_chooses_the_adb(self):
        with tempfile.TemporaryDirectory() as root:
            mumu = os.path.join(root, "mumu", "adb.exe")
            ld = os.path.join(root, "ld", "adb.exe")
            for path in (mumu, ld):
                os.makedirs(os.path.dirname(path))
                with open(path, "wb"):
                    pass
            specs = [setup.Emulator("mumu", "MuMu", (mumu,),
                                    processes=("MuMuPlayer.exe",)),
                     setup.Emulator("ldplayer", "LDPlayer", (ld,),
                                    processes=("dnplayer.exe",))]
            chosen, key = setup.choose_adb(
                env={}, exists=os.path.isfile, which=lambda name: None,
                specs=specs, running={"dnplayer.exe"})
        self.assertEqual(chosen, ld)
        self.assertEqual(key, "ldplayer")


class DoctorTest(unittest.TestCase):
    def test_no_device_still_reports_every_environment_fact(self):
        with tempfile.TemporaryDirectory() as root:
            missing_model = os.path.join(root, "missing.onnx")
            report = doctor.inspect(
                tools=Tools(adb=None, how="missing"),
                model=missing_model)
        text = "\n".join(report.lines("es"))
        self.assertIn("emulador", text)
        self.assertIn("scrcpy", text)
        self.assertIn("onnxruntime", text)
        self.assertIn("playstyle", text)
        self.assertIn("adb", report.missing)
        self.assertIn("device", report.missing)
        self.assertIn("model", report.missing)
        self.assertFalse(report.ready)

    def test_a_device_is_named_with_its_live_geometry(self):
        class Adb:
            def state(self):
                return "device"

            def connect(self):
                return True

            def size(self):
                return (1920, 1080)

            def density(self):
                return 240

            def rotation(self):
                return 1

            def model(self):
                return "MuMu"

            def game_pid(self):
                return 1234

        tools = Tools(adb="C:/MuMu/adb.exe", serial="127.0.0.1:16416",
                      how="mumu", scrcpy=None)
        with mock.patch.object(doctor.live, "Adb", lambda *a, **k: Adb()):
            report = doctor.inspect(tools=tools)
        self.assertEqual(report.emulator, "MuMu Player 12")
        self.assertEqual(report.serial, "127.0.0.1:16416")
        self.assertEqual(report.resolution, "1920x1080")
        self.assertEqual(report.dpi, 240)
        self.assertEqual(report.rotation, 1)
        self.assertTrue(report.onnxruntime is not None)

    def test_doctor_and_check_heal_a_stale_calibration(self):
        profile = profiles.DeviceProfile(
            "127.0.0.1:16416", "mumu", "C:/MuMu/adb.exe", 1920, 1080, 240, 1)

        class Adb:
            def state(self):
                return "device"

            def connect(self):
                return True

            def size(self):
                return (1280, 720)

            def density(self):
                return 240

            def rotation(self):
                return 1

            def model(self):
                return "MuMu"

            def game_pid(self):
                return 1234

        tools = Tools(adb="C:/MuMu/adb.exe", serial="127.0.0.1:16416",
                      how="mumu", profile=profile)
        with mock.patch.object(doctor.live, "Adb", lambda *a, **k: Adb()):
            report = doctor.inspect(tools=tools)
        self.assertNotIn("screen", report.missing,
                         "a supported live size must not block the run")
        screen = next(check for check in report.checks
                      if check.name == "screen")
        self.assertEqual(screen.state, "warn")
        self.assertIn("profile updated from 1920x1080 to 1280x720",
                      screen.hint)
        self.assertEqual((tools.profile.width, tools.profile.height),
                         (1280, 720))
        self.assertEqual(tools.profile.dpi, 240)
        self.assertEqual(tools.profile.rotation, 1)
        self.assertEqual(live.profile_check(tools, (1280, 720)).state, "ok")

    def test_saved_geometry_is_never_presented_as_live(self):
        profile = profiles.DeviceProfile(
            "phone-1", "usb", "C:/adb.exe", 1080, 2400, 420, 0)
        tools = Tools(adb=None, serial="phone-1", how="profile", profile=profile)
        report = doctor.inspect(tools=tools)
        screen = next(check for check in report.checks
                      if check.name == "screen")
        self.assertEqual(screen.state, "warn")
        self.assertIn("saved profile", screen.detail)
        self.assertIn("start the device", screen.hint)
        self.assertIn("(perfil)", report.resolution)
        self.assertIsNone(report.dpi)
        self.assertIsNone(report.rotation)

    def test_a_saved_unsupported_size_still_fails(self):
        profile = profiles.DeviceProfile(
            "phone-1", "usb", "C:/adb.exe", 800, 600, 240, 0)
        tools = Tools(adb=None, serial="phone-1", how="profile",
                      profile=profile)
        report = doctor.inspect(tools=tools)
        screen = next(check for check in report.checks
                      if check.name == "screen")
        self.assertEqual(screen.state, "fail")
        self.assertIn("not a supported viewport", screen.detail)
        self.assertIn("screen", report.missing)
        self.assertIn("(perfil)", report.resolution)

    def test_an_online_phone_without_a_profile_is_named_generic(self):
        class Adb:
            def state(self):
                return "device"

            def connect(self):
                return True

            def size(self):
                return (1080, 2400)

            def density(self):
                return 420

            def rotation(self):
                return 0

            def model(self):
                return "Pixel 7"

            def game_pid(self):
                return None

        tools = Tools(adb="C:/adb.exe", serial="192.168.1.50:5555",
                      how="path")
        with mock.patch.object(doctor.live, "Adb", lambda *a, **k: Adb()):
            report = doctor.inspect(tools=tools)
        self.assertEqual(report.emulator, "Android (ADB)")

    def test_a_named_serial_overrides_the_newest_profile(self):
        tools = Tools(adb=None, serial="old", how="missing")
        with mock.patch.object(doctor.profiles, "load_profile",
                               return_value=None):
            report = doctor.inspect(tools=tools, serial="phone-2")
        self.assertEqual(report.serial, "phone-2")

    def test_doctor_prints_a_report_without_a_window(self):
        report = doctor.DoctorReport(adb=None, missing=["adb"])
        out = io.StringIO()
        with mock.patch.object(doctor, "inspect", return_value=report), \
                contextlib.redirect_stdout(out):
            code = doctor.main(["--lang", "es"])
        self.assertEqual(code, doctor.EXIT_MISSING)
        self.assertIn("VANTA", out.getvalue())
        self.assertIn("NO LISTO", out.getvalue())

    def test_cli_dispatches_doctor_before_argparse(self):
        with mock.patch("vanta.core.doctor.main", return_value=7) as main:
            code = cli.main(["doctor", "--json"])
        self.assertEqual(code, 7)
        main.assert_called_once_with(["--json"])


if __name__ == "__main__":
    unittest.main()
