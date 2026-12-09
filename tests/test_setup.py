"""Tests for setup detection, adb paths and saved profiles.

Nothing here starts an emulator, opens a window or touches the registry. The
path tests use a temporary directory as the filesystem root and the adb tests
use small fakes that return the same strings a device would.
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from tests.test_screenvision import drawn_frame
from vanta import __main__ as cli
from vanta.core import live, profiles, report, setup


class ParseTest(unittest.TestCase):
    def test_size_prefers_an_override(self):
        text = "Physical size: 720x1280\nOverride size: 1280x720"
        self.assertEqual(setup.parse_size(text), (1280, 720))

    def test_density_prefers_an_override(self):
        text = "Physical density: 240\nOverride density: 320"
        self.assertEqual(setup.parse_density(text), 320)

    def test_rotation_reads_all_common_spellings(self):
        self.assertEqual(setup.parse_rotation("SurfaceOrientation: 1"), 1)
        self.assertEqual(setup.parse_rotation("mRotation=2"), 2)
        self.assertEqual(setup.parse_rotation("ROTATION_270"), 3)
        self.assertEqual(setup.parse_rotation("3"), 3)
        self.assertEqual(setup.parse_rotation("SurfaceOrientation: 0"), 0)
        self.assertIsNone(setup.parse_rotation(""))
        self.assertIsNone(setup.parse_rotation("no orientation here"))

    def test_adb_devices_ignores_the_heading(self):
        text = ("List of devices attached\n"
                "R58M123456\tdevice\n"
                "127.0.0.1:5555\toffline\n")
        self.assertEqual(setup.parse_devices(text),
                         [("R58M123456", "device"), ("127.0.0.1:5555", "offline")])

    def test_bluestacks_reads_status_before_stale_port(self):
        text = ('bst.instance.Pie64.adb_port="5554"\n'
                'bst.instance.Pie64.status.adb_port="5555"\n')
        self.assertEqual(setup.parse_bluestacks_ports(text), [5555, 5554])

    def test_ldplayer_reads_json_style_config(self):
        text = '"adb_port": 5557\n'
        self.assertEqual(setup.parse_ldplayer_ports(text), [5557])

    def test_mumu_manager_puts_a_running_instance_first(self):
        text = json.dumps({
            "0": {"is_android_started": False, "adb_port": 16384},
            "1": {"is_android_started": True, "adb_port": 16416},
        })
        self.assertEqual(setup.parse_mumu_ports(text), [16416, 16384])


class PathTest(unittest.TestCase):
    def test_emulator_order_is_mumu_bluestacks_ldplayer(self):
        specs = setup.emulator_specs({"ProgramFiles": r"C:\PF",
                                     "ProgramData": r"C:\PD",
                                     "SystemDrive": "C:"})
        self.assertEqual([spec.key for spec in specs],
                         ["mumu", "bluestacks", "ldplayer"])

    def test_find_adb_uses_the_emulator_copy(self):
        spec = setup.Emulator("mumu", "MuMu", ("C:/MuMu/adb.exe",))
        hits = {"C:/MuMu/adb.exe"}
        self.assertEqual(setup.find_adb(spec, exists=lambda path: path in hits),
                         "C:/MuMu/adb.exe")

    def test_find_adb_returns_none_when_no_copy_exists(self):
        spec = setup.Emulator("blue", "BlueStacks", ("C:/Blue/HD-Adb.exe",))
        self.assertIsNone(setup.find_adb(spec, exists=lambda path: False))

    def test_system_adb_checks_path_and_sdk_without_registry(self):
        with tempfile.TemporaryDirectory() as root:
            sdk = os.path.join(root, "Android", "Sdk", "platform-tools", "adb.exe")
            os.makedirs(os.path.dirname(sdk))
            with open(sdk, "wb"):
                pass
            self.assertEqual(
                setup.system_adb({"LOCALAPPDATA": root},
                                 which=lambda name: None,
                                 exists=os.path.isfile), sdk)

    def test_bluestacks_config_port_is_read_before_fallbacks(self):
        spec = setup.Emulator(
            "bluestacks", "BlueStacks", ("C:/Blue/HD-Adb.exe",),
            config_paths=("C:/PD/bluestacks.conf",), ports=(5555,))
        ports = setup.emulator_ports(
            spec,
            exists=lambda path: path == "C:/PD/bluestacks.conf",
            reader=lambda path: 'bst.instance.Pie64.status.adb_port="5565"')
        self.assertEqual(ports[0], 5565)
        self.assertIn(5555, ports)

    def test_mumu_manager_port_is_read_before_known_ports(self):
        spec = setup.Emulator(
            "mumu", "MuMu", ("C:/MuMu/adb.exe",),
            manager_paths=("C:/MuMu/MuMuManager.exe",), ports=(16384,))
        text = json.dumps({"0": {"is_android_started": True,
                                "adb_port": 16448}})
        ports = setup.emulator_ports(
            spec,
            exists=lambda path: path == "C:/MuMu/MuMuManager.exe",
            run=lambda argv, timeout=8.0: (0, text))
        self.assertEqual(ports[0], 16448)
        self.assertEqual(ports, [16448])


class ProbeTest(unittest.TestCase):
    class FakeAdb:
        def __init__(self, state_for=None):
            self.state_for = state_for or {}
            self.connected = []

        def state(self, serial):
            return self.state_for.get(serial, "absent")

        def connect(self, serial):
            self.connected.append(serial)
            return True

        def devices(self):
            return []

    def test_first_serial_is_the_first_device_not_the_first_port(self):
        adb = self.FakeAdb({"127.0.0.1:5557": "device"})
        serial = setup.first_serial(
            adb, ports=(5555, 5557), port_open=lambda port: port == 5557)
        self.assertEqual(serial, "127.0.0.1:5557")
        self.assertEqual(adb.connected, ["127.0.0.1:5557"])

    def test_closed_ports_are_not_connected(self):
        adb = self.FakeAdb({"127.0.0.1:5555": "device"})
        serial = setup.first_serial(
            adb, ports=(5555,), port_open=lambda port: False)
        self.assertIsNone(serial)
        self.assertEqual(adb.connected, [])

    def test_usb_accepts_a_non_loopback_serial(self):
        class UsbAdb(self.FakeAdb):
            def devices(self):
                return [("R58M123456", "device")]

        serial = setup.first_serial(UsbAdb(), accept=setup._is_usb)
        self.assertEqual(serial, "R58M123456")


class ProfileTest(unittest.TestCase):
    def test_round_trip_and_scale(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = profiles.DeviceProfile(
                "127.0.0.1:16384", "mumu", "C:/MuMu/adb.exe",
                1280, 720, 240, 1)
            path = profiles.save_profile(profile, folder)
            self.assertTrue(path.endswith("127.0.0.1_16384.json"))
            loaded = profiles.load_profile("127.0.0.1:16384", folder)
            self.assertEqual(loaded.scale, (1 / 1280, 1 / 720))
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertEqual(data["resolution"], {"width": 1280, "height": 720})
            self.assertEqual(data["dpi"], 240)
            self.assertEqual(data["rotation"], 1)

    def test_corrupt_profile_is_an_error_but_newest_skips_it(self):
        with tempfile.TemporaryDirectory() as folder:
            good = profiles.DeviceProfile(
                "usb-phone", "usb", "C:/adb.exe", 1080, 2400, 420, 0)
            profiles.save_profile(good, folder)
            with open(os.path.join(folder, "broken.json"), "w",
                      encoding="utf-8") as handle:
                handle.write("{not json")
            with self.assertRaises(profiles.ProfileError):
                profiles.load_profile("broken", folder)
            self.assertEqual(profiles.latest_profile(folder).serial, "usb-phone")

    def test_active_profile_matches_serial(self):
        with tempfile.TemporaryDirectory() as folder:
            first = profiles.DeviceProfile("a", "usb", "C:/adb.exe",
                                           1080, 2400, 420, 0)
            second = profiles.DeviceProfile("b", "usb", "C:/adb.exe",
                                            720, 1280, 320, 0)
            profiles.save_profile(first, folder)
            profiles.save_profile(second, folder)
            self.assertEqual(profiles.active_profile("a", folder).serial, "a")
            self.assertEqual(profiles.active_profile("missing", folder), None)

    def test_profile_check_shows_the_scale_and_flags_stale_size(self):
        profile = profiles.DeviceProfile("phone", "usb", "C:/adb.exe",
                                         1080, 2400, 420, 0)
        tools = live.Tools(adb="C:/adb.exe", serial="phone", profile=profile)
        check = live.profile_check(tools)
        self.assertEqual(check.state, "ok")
        self.assertIn("1080x2400", check.detail)
        stale = live.profile_check(tools, size=(720, 1280))
        self.assertEqual(stale.state, "warn")
        self.assertIn("720x1280", stale.hint)

    def test_find_tools_uses_an_emulator_adb_before_path(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "PF", "BlueStacks_nxt", "HD-Adb.exe")
            os.makedirs(os.path.dirname(adb))
            with open(adb, "wb"):
                pass
            env = {"ProgramFiles": os.path.join(root, "PF"),
                   "ProgramData": os.path.join(root, "PD"),
                   "SystemDrive": root,
                   "VANTA_ADB": "",
                   "VANTA_MUMU_MANAGER": os.path.join(root, "missing.exe"),
                   "VANTA_PROFILE_DIR": os.path.join(root, "profiles")}
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(live, "_probe_serial", return_value=None), \
                    mock.patch.object(live, "_connected_serial", return_value=None):
                tools = live.find_tools(fresh=True)
        self.assertEqual(tools.adb, adb)
        self.assertEqual(tools.how, "bluestacks")

    def test_find_tools_reads_a_saved_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            adb = os.path.join(folder, "adb.exe")
            with open(adb, "wb"):
                pass
            profile = profiles.DeviceProfile(
                "127.0.0.1:16416", "mumu", adb, 1280, 720, 240, 1)
            profiles.save_profile(profile, folder)
            env = {"VANTA_PROFILE_DIR": folder, "VANTA_MUMU_MANAGER":
                   os.path.join(folder, "missing-manager.exe"),
                   "VANTA_ADB": "", "VANTA_ADB_SERIAL": ""}
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(live, "_probe_serial", return_value=None), \
                    mock.patch.object(live, "_connected_serial", return_value=None):
                tools = live.find_tools(fresh=True)
        self.assertEqual(tools.adb, adb)
        self.assertEqual(tools.serial, "127.0.0.1:16416")
        self.assertEqual(tools.profile.serial, "127.0.0.1:16416")
        self.assertEqual(tools.how, "profile")


class DetectTest(unittest.TestCase):
    @staticmethod
    def fake_run(argv, timeout=8.0):
        if argv[0].endswith("MuMuManager.exe"):
            return 1, ""
        if "get-state" in argv:
            # The fake USB phone is the only online serial here; a declared
            # emulator serial must still answer absent, as real adb would.
            if any(str(arg).startswith("emulator-") for arg in argv):
                return 1, "absent\n"
            return 0, "device\n"
        if "connect" in argv:
            return 0, "connected\n"
        if "devices" in argv:
            return 0, "List of devices attached\nR58M123456\tdevice\n"
        if "size" in argv:
            return 0, "Physical size: 1280x720\n"
        if "density" in argv:
            return 0, "Physical density: 240\n"
        if "dumpsys" in argv:
            return 0, "SurfaceOrientation: 1\n"
        return 0, ""

    def test_detect_saves_the_first_emulator_profile(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "Program Files", "Netease",
                               "MuMuPlayer", "nx_main", "adb.exe")
            os.makedirs(os.path.dirname(adb))
            with open(adb, "wb"):
                pass
            profiles_dir = os.path.join(root, "profiles")
            env = {"ProgramFiles": os.path.join(root, "Program Files"),
                   "ProgramData": os.path.join(root, "ProgramData"),
                   "SystemDrive": root, "LOCALAPPDATA": os.path.join(root, "local")}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = setup.detect(env=env, exists=os.path.isfile,
                                    run=self.fake_run,
                                    port_open=lambda port: port == 16384,
                                    folder=profiles_dir)
            self.assertEqual(code, 0, out.getvalue())
            saved = profiles.load_profile("127.0.0.1:16384", profiles_dir)
            self.assertEqual(saved.source, "mumu")
            self.assertEqual(saved.resolution, "1280x720")
            self.assertEqual(saved.dpi, 240)
            self.assertEqual(saved.rotation, 1)

    def test_detect_explains_a_profile_read_failure_instead_of_no_device(self):
        def run(argv, timeout=8.0):
            if argv[0].endswith("MuMuManager.exe"):
                return 1, ""
            if "get-state" in argv:
                return 0, "device\n"
            if "devices" in argv:
                return 0, "List of devices attached\n127.0.0.1:16384\tdevice\n"
            if "size" in argv:
                return 0, "Physical size: 1280x720\n"
            if "density" in argv:
                return 0, "Physical density: 240\n"
            return 0, ""

        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "Program Files", "Netease",
                               "MuMuPlayer", "nx_main", "adb.exe")
            os.makedirs(os.path.dirname(adb))
            with open(adb, "wb"):
                pass
            env = {"ProgramFiles": os.path.join(root, "Program Files"),
                   "ProgramData": os.path.join(root, "ProgramData"),
                   "SystemDrive": root, "LOCALAPPDATA": os.path.join(root, "local")}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = setup.detect(env=env, exists=os.path.isfile,
                                    which=lambda name: None, run=run,
                                    port_open=lambda port: port == 16384,
                                    folder=os.path.join(root, "profiles"),
                                    lang="es")
        text = out.getvalue()
        self.assertEqual(code, 4)
        self.assertIn("no se pudo guardar el perfil", text)
        self.assertIn("rotación no respondida", text)
        self.assertNotIn("No respondió ningún dispositivo", text)

    def test_detect_without_adb_prints_the_official_command(self):
        with tempfile.TemporaryDirectory() as root:
            env = {"ProgramFiles": os.path.join(root, "PF"),
                   "ProgramData": os.path.join(root, "PD"),
                   "SystemDrive": root, "LOCALAPPDATA": os.path.join(root, "local")}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = setup.detect(env=env, exists=lambda path: False,
                                    which=lambda name: None,
                                    run=lambda argv, timeout=8.0: (1, ""),
                                    folder=os.path.join(root, "profiles"))
        self.assertEqual(code, 4)
        self.assertIn("winget install --id Google.PlatformTools -e", out.getvalue())

    def test_detect_falls_back_to_a_usb_phone(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "platform-tools", "adb.exe")
            os.makedirs(os.path.dirname(adb))
            with open(adb, "wb"):
                pass
            env = {"VANTA_ADB": adb, "ProgramFiles": os.path.join(root, "PF"),
                   "ProgramData": os.path.join(root, "PD"),
                   "SystemDrive": root, "LOCALAPPDATA": os.path.join(root, "local")}
            profiles_dir = os.path.join(root, "profiles")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = setup.detect(env=env, exists=os.path.isfile,
                                    run=self.fake_run,
                                    port_open=lambda port: False,
                                    folder=profiles_dir)
            self.assertEqual(code, 0, out.getvalue())
            saved = profiles.latest_profile(profiles_dir)
            self.assertEqual(saved.source, "usb")
            self.assertNotIn(":", saved.serial)


class LanguageTest(unittest.TestCase):
    def test_setup_defaults_to_english(self):
        out = io.StringIO()
        with mock.patch.object(setup, "detect", return_value=0) as detect, \
                contextlib.redirect_stdout(out):
            code = setup.main([])
        self.assertEqual(code, 0)
        detect.assert_called_once_with(folder=None, lang="en")

    def test_spanish_preflight_has_three_plain_labels(self):
        checks = [live.Check("adb", "ok", "adb"),
                  live.Check("device", "warn", "missing", "run setup",
                             detail_es="falta el dispositivo",
                             hint_es="ejecuta vanta setup"),
                  live.Check("game", "fail", "missing", "open it",
                             detail_es="no abierto", hint_es="abrelo")]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report.print_checks(checks, lang="es")
        text = out.getvalue()
        self.assertIn("OK   adb", text)
        self.assertIn("FALTA dispositivo", text)
        self.assertIn("FALLA juego", text)
        self.assertIn("3 comprobaciones", text)
        self.assertIn("1 falta", text)
        self.assertIn("1 falla", text)
        self.assertNotIn("WARN", text)

    def test_main_dispatches_vanta_setup_before_argparse(self):
        with mock.patch("vanta.core.setup.main", return_value=7) as main:
            code = cli.main(["setup", "--lang", "en"])
        self.assertEqual(code, 7)
        main.assert_called_once_with(["--lang", "en"])

    def test_a_warning_only_check_does_not_report_success(self):
        checks = [live.Check("adb", "ok", "adb"),
                  live.Check("device", "ok", "device"),
                  live.Check("game", "ok", "pid"),
                  live.Check("capture", "ok", "30 fps"),
                  live.Check("hud", "warn", "no player bar", "start a match")]
        out = io.StringIO()
        with mock.patch.object(live, "find_tools",
                               return_value=live.Tools(adb="adb")), \
                mock.patch.object(live, "preflight", lambda *a, **k: checks), \
                contextlib.redirect_stdout(out):
            code = live.main(["--check", "--lang", "es"])
        text = out.getvalue()
        self.assertEqual(code, 5)
        self.assertIn("NO LISTO", text)
        self.assertIn("FALTA hud", text)

    def test_cli_check_spanish_without_a_device(self):
        out = io.StringIO()
        with mock.patch.object(live, "find_tools",
                               return_value=live.Tools(adb=None)), \
                contextlib.redirect_stdout(out):
            code = live.main(["--check", "--lang", "es"])
        text = out.getvalue()
        self.assertEqual(code, 5)
        self.assertIn("FALTA perfil", text)
        self.assertIn("FALLA dispositivo", text)
        self.assertIn("NO LISTO", text)
        self.assertNotIn("WARN", text)

    def test_spanish_preflight_with_a_device_names_every_line(self):
        class FakeAdb:
            def __init__(self, _path, _serial):
                pass

            def state(self):
                return "device"

            def size(self):
                return (800, 600)

            def game_pid(self):
                return 1234

        class FakeSource:
            name = "stub"

            def grab(self):
                return drawn_frame()

            def close(self):
                pass

        profile = profiles.DeviceProfile(
            "R58M123456", "test", "adb", 1280, 720, 240, 0)
        tools = live.Tools(adb="adb", serial=profile.serial, profile=profile)
        with mock.patch.object(live, "Adb", FakeAdb), \
                mock.patch.object(live, "open_source",
                                  return_value=(FakeSource(), "window")), \
                mock.patch.object(live, "input_latency", return_value=12.0):
            checks = live.preflight(tools, capture_seconds=0.01,
                                    layout=live.Layout())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report.print_checks(checks, lang="es")
        text = out.getvalue()
        for label in ("pantalla", "entrada", "captura", "layout",
                      "geometría", "hud"):
            self.assertIn(label, text)
        self.assertNotIn(" WARN ", text)
        self.assertNotIn(" FAIL ", text)


if __name__ == "__main__":
    unittest.main()
