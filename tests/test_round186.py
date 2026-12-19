"""MuMu Nx detection, forwarded ports and the capture state (0.5.86)."""
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import doctor, emulators, resources, setup


class MumuConfigPortsTest(unittest.TestCase):
    def test_host_ports_are_read_from_the_instance_config(self):
        text = ('{"vm": {"port_forward": {"adb": {"host_port": "16384"},'
                ' "x": {"host_port": 17422}, "bad": {"host_port": "no"},'
                ' "out": {"host_port": 70000}}}}')
        self.assertEqual(setup.parse_mumu_config_ports(text), [16384, 17422])
        self.assertEqual(setup.parse_mumu_config_ports("not json"), [])
        self.assertEqual(setup.parse_mumu_config_ports("{}"), [])

    def test_emulator_ports_uses_the_config_before_the_documented_list(self):
        spec = emulators.EmulatorProfile(
            key="mumu", label="MuMu", config_paths=("C:/vm/vm_config.json",),
            manager_paths=(), ports=(16384, 16416))
        calls = []

        def reader(path):
            calls.append(path)
            return '{"port_forward": {"adb": {"host_port": "17422"}}}'

        ports = setup.emulator_ports(spec, exists=lambda _p: False,
                                     run=lambda *a, **k: (1, ""), reader=reader)
        self.assertEqual(calls, ["C:/vm/vm_config.json"])
        self.assertEqual(ports[:3], [17422, 16384, 16416])


class MumuInstallerPathsTest(unittest.TestCase):
    def test_nx_device_wildcard_expands_to_the_installed_adb(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "Netease", "MuMuPlayer", "nx_device",
                               "15.0", "shell")
            os.makedirs(adb)
            open(os.path.join(adb, "adb.exe"), "wb").close()
            path = os.path.join(root, "emulators.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    'schema = 1\n[profiles.mumu]\nlabel = "MuMu"\n'
                    'adb_paths = ["${ProgramFiles}/Netease/MuMuPlayer/'
                    'nx_device/*/shell/adb.exe"]\n'
                    '[profiles.generic]\nlabel = "Android"\nusb = true\n')
            found = emulators.load_profiles(path, env={"ProgramFiles": root})
        self.assertEqual(found[0].adb_paths,
                         (os.path.join(root, "Netease", "MuMuPlayer",
                                       "nx_device", "15.0", "shell",
                                       "adb.exe"),))

    def test_the_bundled_profile_covers_the_nx_installer(self):
        mumu = [p for p in emulators.load_profiles() if p.key == "mumu"][0]
        self.assertTrue(any("nx_device" in path for path in mumu.adb_paths)
                        or any("MuMuPlayer" in path and "nx_main" in path
                               for path in mumu.adb_paths))
        self.assertIn("MuMuNxMain.exe", mumu.processes)
        self.assertIn("MuMuPlayerRemoteBackend.exe", mumu.processes)
        self.assertIn("NemuPlayer.exe", mumu.processes)
        self.assertIn(5555, mumu.ports)


class CaptureStateTest(unittest.TestCase):
    def test_adb_counts_as_a_capture_backend_without_mss(self):
        fake_tools = mock.Mock(adb="adb.exe")
        with mock.patch.dict("sys.modules", {"mss": None}), \
                mock.patch("vanta.core.live.find_tools",
                           return_value=fake_tools), \
                mock.patch("vanta.core.live.device_status",
                           return_value=(False, "device.offline", ("error",))):
            status = resources.engine_status()
        self.assertEqual(status["capture"], (True, "engine.adb_capture", ()))

    def test_no_mss_and_no_adb_reports_no_capture(self):
        fake_tools = mock.Mock(adb=None)
        with mock.patch.dict("sys.modules", {"mss": None}), \
                mock.patch("vanta.core.live.find_tools",
                           return_value=fake_tools), \
                mock.patch("vanta.core.live.device_status",
                           return_value=(False, "device.none", ())):
            status = resources.engine_status()
        self.assertEqual(status["capture"], (False, "engine.no_capture", ()))


class ResolutionGuideTest(unittest.TestCase):
    def test_supported_landscape_has_no_guide(self):
        self.assertIsNone(doctor.resolution_guide((1280, 720), 240, "MuMu"))

    def test_unsupported_size_and_portrait_get_the_mumu_target(self):
        text = doctor.resolution_guide((1080, 1920), 240, "MuMu")
        self.assertIn("1280x720", text)
        self.assertIn("1080x1920", text)
        self.assertIn("1280x720", doctor.resolution_guide((1280, 721), 240))


if __name__ == "__main__":
    unittest.main()
