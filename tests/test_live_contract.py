"""Tests for the live route's new edges: ports, headless capture and bench.

No emulator, no adb daemon and no visible process. The one subprocess is a
fake object; the frames are numpy arrays.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

from vanta.core import live, setup
from vanta.core.input import hidden_kwargs
from vanta.core.live import InputPolicy, Layout, Tools, mumu_ports, mumu_serials
from vanta.core.livebench import dump_bench, load_bench, parse_duration, run_live_bench


class FakeDevice:
    def __init__(self):
        self.taps = 0
        self.abilities = 0

    def tap(self, x, y):
        self.taps += 1

    def ability(self, center, angle=None, rng=None, reach=120.0):
        self.abilities += 1


class PortTest(unittest.TestCase):
    def test_the_search_list_is_not_one_port(self):
        ports = mumu_ports()
        self.assertIn(16384, ports)
        self.assertIn(16416, ports)
        self.assertIn(16385, ports)
        self.assertIn(7555, ports)
        self.assertEqual(len(ports), len(set(ports)))
        self.assertIn("127.0.0.1:16448", mumu_serials())

    def test_a_manager_answer_wins_over_a_probe(self):
        with mock.patch.object(live, "_manager_instances", return_value=[
                {"index": "0", "is_android_started": False, "adb_port": 16416},
                {"index": "1", "is_android_started": True, "adb_port": 16448,
                 "adb_host_ip": "127.0.0.1"}]):
            self.assertEqual(live._manager_serial("manager"), "127.0.0.1:16448")

    def test_a_manager_string_port_is_accepted(self):
        with mock.patch.object(live, "_manager_instances", return_value=[
                {"is_android_started": True, "adb_port": "16448",
                 "adb_host_ip": "0.0.0.0"}]):
            self.assertEqual(live._manager_serial("manager"), "127.0.0.1:16448")

    def test_a_probe_keeps_the_first_device_that_answers(self):
        def hidden(argv, timeout=8.0):
            return 0, "connected"

        with mock.patch.object(live, "_loopback_open", side_effect=lambda p: p == 16416), \
                mock.patch.object(live, "_run_hidden", side_effect=hidden), \
                mock.patch.object(live, "_adb_state", return_value="device"):
            self.assertEqual(live._probe_serial("adb"), "127.0.0.1:16416")

    def test_a_probe_rejects_a_listener_that_is_not_android(self):
        with mock.patch.object(live, "_loopback_open", return_value=True), \
                mock.patch.object(live, "_run_hidden", return_value=(0, "")), \
                mock.patch.object(live, "_adb_state", return_value="absent"):
            self.assertIsNone(live._probe_serial("adb"))

    def test_an_explicit_serial_skips_manager_and_probe(self):
        with mock.patch.dict(os.environ, {"VANTA_ADB_SERIAL": "127.0.0.1:16512"}), \
                mock.patch.object(live, "_manager_serial") as manager, \
                mock.patch.object(live, "_probe_serial") as probe:
            tools = live.find_tools(fresh=True)
        manager.assert_not_called()
        probe.assert_not_called()
        self.assertEqual(tools.serial, "127.0.0.1:16512")
        self.assertEqual(tools.port_how, "env")


class InventoryToolsTest(unittest.TestCase):
    def test_find_tools_uses_the_inventory_for_an_online_phone(self):
        with tempfile.TemporaryDirectory() as root:
            adb = os.path.join(root, "adb.exe")
            with open(adb, "wb"):
                pass
            info = setup.DeviceInfo(
                serial="phone-1", state="device", source="usb", adb=adb,
                model="Pixel", width=1080, height=2400, dpi=420,
                rotation=0, port=None)
            # A real MuMu on the machine would answer the manager/probe first;
            # this test is about the inventory path alone.
            with mock.patch.object(setup, "discover", return_value=[info]), \
                    mock.patch.object(live, "_manager_serial",
                                      return_value=None), \
                    mock.patch.object(live, "_probe_serial",
                                      return_value=None), \
                    mock.patch.object(live, "_connected_serial",
                                      return_value=None), \
                    mock.patch.object(live.profiles, "latest_profile",
                                      return_value=None):
                tools = live.find_tools(fresh=True)
        self.assertEqual(tools.serial, "phone-1")
        self.assertEqual(tools.adb, adb)
        self.assertEqual(tools.port_how, "inventory")
        self.assertEqual(tools.how, "path")

    def test_find_tools_prefers_the_emulator_that_is_running(self):
        """MuMu installed but idle must not own an LDPlayer session."""
        with tempfile.TemporaryDirectory() as root:
            paths = {}
            specs = []
            for key, process in (("mumu", "MuMuPlayer.exe"),
                                 ("ldplayer", "dnplayer.exe")):
                adb = os.path.join(root, key, "adb.exe")
                os.makedirs(os.path.dirname(adb))
                with open(adb, "wb"):
                    pass
                paths[key] = adb
                specs.append(setup.Emulator(key, key.title(), (adb,),
                                            processes=(process,)))
            with mock.patch.dict(os.environ, {
                    "VANTA_ADB": "", "VANTA_ADB_SERIAL": "127.0.0.1:5555",
                    "VANTA_MUMU_MANAGER": ""}), \
                    mock.patch.object(live, "DEFAULT_MANAGER",
                                      os.path.join(root, "missing", "m.exe")), \
                    mock.patch.object(live.profiles, "latest_profile",
                                      return_value=None), \
                    mock.patch.object(setup, "emulator_specs",
                                      return_value=specs), \
                    mock.patch.object(setup, "running_processes",
                                      return_value={"dnplayer.exe"}):
                tools = live.find_tools(fresh=True)
        self.assertEqual(tools.adb, paths["ldplayer"])
        self.assertEqual(tools.how, "ldplayer")


class HiddenProcessTest(unittest.TestCase):
    def test_windows_helpers_have_no_console_window(self):
        if os.name != "nt":
            self.skipTest("Windows-only flags")
        options = hidden_kwargs()
        self.assertIn("creationflags", options)
        self.assertIn("startupinfo", options)
        self.assertTrue(options["startupinfo"].dwFlags & 1)


class NormalizedTapTest(unittest.TestCase):
    def setUp(self):
        self.device = FakeDevice()
        self.policy = InputPolicy(self.device, Layout(), 1000, 500,
                                  allow=("attack", "super"))

    def test_a_fraction_maps_to_the_same_pixels(self):
        self.policy.tap_normalized(0.889, 0.747)
        self.assertEqual(self.device.taps, 1)

    def test_a_point_outside_the_frame_is_refused(self):
        self.policy.tap_normalized(1.1, 0.5)
        self.assertEqual(self.device.taps, 0)
        self.assertEqual(self.policy.blocked, 1)

    def test_a_nan_point_is_refused(self):
        self.policy.tap_normalized(float("nan"), 0.5)
        self.assertEqual(self.device.taps, 0)
        self.assertEqual(self.policy.blocked, 1)

    def test_normalized_abilities_keep_the_allow_list(self):
        self.policy.ability_normalized((0.848, 0.894))
        self.assertEqual(self.device.abilities, 1)
        only_attack = InputPolicy(self.device, Layout(), 1000, 500,
                                  allow=("attack",))
        only_attack.ability_normalized((0.848, 0.894))
        self.assertEqual(self.device.abilities, 1)
        self.assertEqual(only_attack.blocked, 1)


class DurationTest(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(parse_duration("10s"), 10.0)

    def test_milliseconds_and_minutes(self):
        self.assertEqual(parse_duration("500ms"), 0.5)
        self.assertEqual(parse_duration("2m"), 120.0)

    def test_a_bad_duration_is_refused(self):
        for text in ("", "0", "nope", "-1s"):
            with self.assertRaises(ValueError):
                parse_duration(text)


class FakeSource:
    name = "fake capture"

    def grab(self):
        return np.zeros((48, 64, 3), dtype=np.uint8)

    def close(self):
        pass


class FakeDetector:
    def detect(self, frame):
        return []


class ProviderDetector(FakeDetector):
    device = "dml"
    provider = "DmlExecutionProvider"
    requested_device = "dml"
    fallback = True
    fallback_reason = "DML session failed; using CPU"


class BenchTest(unittest.TestCase):
    def test_the_bench_measures_the_three_stages_without_a_touch(self):
        result = run_live_bench(0.06, FakeSource(), FakeDetector(),
                                adb_path=None, serial=None)
        self.assertGreaterEqual(result["frames"], 1)
        self.assertEqual(result["capture"]["frame_size"], [64, 48])
        self.assertEqual(result["capture"]["samples"], result["frames"])
        self.assertIsNotNone(result["capture"]["fps"])
        self.assertIsNotNone(result["inference"]["ms_p50"])
        self.assertIsNone(result["input"]["ms_p50"])
        self.assertIn("no touch", result["input"]["method"])

    def test_the_inference_block_names_the_provider_and_mean(self):
        result = run_live_bench(0.03, FakeSource(), ProviderDetector(),
                                adb_path=None, serial=None)
        inference = result["inference"]
        self.assertEqual(inference["device"], "dml")
        self.assertEqual(inference["provider"], "DmlExecutionProvider")
        self.assertTrue(inference["fallback"])
        self.assertEqual(inference["fallback_reason"],
                         "DML session failed; using CPU")
        self.assertIsNotNone(inference["ms_mean"])
        self.assertIsNotNone(inference["ms_p50"])
        self.assertIsNotNone(inference["ms_p95"])
        self.assertIsNotNone(inference["fps"])

    def test_the_json_is_the_report(self):
        result = {"schema": 1, "frames": 1}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bench.json")
            text = dump_bench(result, path)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), result)
        self.assertEqual(json.loads(text), result)

    def test_bench_out_parses_auto_dml_cpu_and_rejects_a_broken_row(self):
        dml = {"device": "dml", "provider": "DmlExecutionProvider",
               "requested_device": "dml", "fallback": False,
               "samples": 10, "ms_mean": 18.0, "ms_p50": 17.8,
               "ms_p95": 20.0, "fps": 56.2}
        cpu = {"device": "cpu", "provider": "CPUExecutionProvider",
               "requested_device": "cpu", "fallback": False,
               "samples": 10, "ms_mean": 64.0, "ms_p50": 63.0,
               "ms_p95": 68.0, "fps": 15.9}
        cases = {
            "auto": [dict(dml), dict(cpu)],
            "dml": [dict(dml)],
            "cpu": [dict(cpu)],
        }
        with tempfile.TemporaryDirectory() as folder:
            for requested, rows in cases.items():
                path = os.path.join(folder, "bench-%s.json" % requested)
                dump_bench({"schema": 1, "requested_device": requested,
                            "providers": rows}, path)
                parsed = load_bench(path)
                self.assertEqual(parsed["requested_device"], requested)
                self.assertEqual([row["device"] for row in parsed["providers"]],
                                 [row["device"] for row in rows])
                for row in parsed["providers"]:
                    self.assertFalse(row["fallback"])
                    self.assertIsNotNone(row["ms_p50"])
                    self.assertIsNotNone(row["ms_p95"])
                    self.assertIsNotNone(row["fps"])
            broken = os.path.join(folder, "bench-broken.json")
            dump_bench({"schema": 1, "providers": [{"device": "dml"}]},
                       broken)
            with self.assertRaisesRegex(ValueError, "provider row 0 is missing"):
                load_bench(broken)

    def test_the_bench_cli_prints_json_and_returns_zero(self):
        result = {"schema": 1, "frames": 3, "capture": {}, "inference": {},
                  "input": {}, "pipeline_fps": 12.0}
        output = io.StringIO()
        with mock.patch.object(live, "find_tools", return_value=Tools(adb=None)), \
                mock.patch.object(live, "open_source",
                                  return_value=(FakeSource(), "window")), \
                mock.patch.object(live, "resolve_model",
                                  return_value=("C:/fake/model.onnx", False)), \
                mock.patch.object(live.os.path, "isfile", return_value=True), \
                mock.patch.object(live, "_run_model_bench", return_value=result), \
                contextlib.redirect_stdout(output):
            code = live.main(["--bench", "1s"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue()), result)

        failed = dict(result, input={"error": "no adb binary"})
        with mock.patch.object(live, "find_tools", return_value=Tools(adb=None)), \
                mock.patch.object(live, "open_source",
                                  return_value=(FakeSource(), "window")), \
                mock.patch.object(live, "resolve_model",
                                  return_value=("C:/fake/model.onnx", False)), \
                mock.patch.object(live.os.path, "isfile", return_value=True), \
                mock.patch.object(live, "_run_model_bench", return_value=failed), \
                contextlib.redirect_stdout(io.StringIO()):
            code = live.main(["--bench", "1s"])
        self.assertEqual(code, 4, "an unmeasured input is not a success")

    def test_a_missing_model_is_a_clean_zero(self):
        output = io.StringIO()
        with mock.patch.object(live, "resolve_model", return_value=(None, False)), \
                mock.patch.object(live, "find_tools") as tools, \
                contextlib.redirect_stdout(output):
            code = live.main(["--bench", "1s", "--device", "cpu"])
        self.assertEqual(code, 0)
        tools.assert_not_called()
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["model"]["status"], "missing")
        self.assertIn("no model at", payload["model"]["error"])
        self.assertIn("scripts/fetch_model.py", payload["model"]["error"])
        self.assertEqual(payload["providers"], [])
        self.assertEqual(payload["frames"], 0)

    def test_auto_measures_every_available_provider(self):
        calls = []

        def loader(path, classes, device):
            calls.append(device)
            return ProviderDetector()

        def measured(seconds, source, detector, adb_path=None, serial=None):
            return {
                "schema": 1, "seconds": seconds, "frames": 2,
                "pipeline_fps": 20.0, "capture": {}, "input": {},
                "inference": {
                    "detector": "OnnxDetector", "device": "dml",
                    "provider": "DmlExecutionProvider",
                    "requested_device": "dml", "fallback": False,
                    "samples": 2, "ms_mean": 2.0,
                    "ms_p50": 2.0, "ms_p95": 2.0, "fps": 500.0,
                },
            }

        with mock.patch.object(live, "available_devices",
                               return_value=("dml", "cpu")), \
                mock.patch.object(live, "load_model", side_effect=loader), \
                mock.patch.object(live, "run_live_bench",
                                  side_effect=measured):
            result = live._run_model_bench(
                0.1, FakeSource(), "model.onnx", [], "auto", [64, 48],
                None, None)
        self.assertEqual(calls, ["dml", "cpu"])
        self.assertEqual(result["requested_device"], "auto")
        self.assertEqual(len(result["providers"]), 2)
        self.assertEqual(result["providers"][0]["requested_device"], "dml")
        self.assertEqual(result["providers"][1]["requested_device"], "cpu")

    def test_a_settings_device_reaches_the_bench(self):
        result = {"schema": 1, "frames": 1, "providers": [{}],
                  "inference": {}, "capture": {}, "input": {}}
        with mock.patch.object(live, "load_settings",
                               return_value={"device": "cpu"}), \
                mock.patch.object(live, "find_tools",
                                  return_value=Tools(adb=None)), \
                mock.patch.object(live, "open_source",
                                  return_value=(FakeSource(), "window")), \
                mock.patch.object(live, "resolve_model",
                                  return_value=("C:/fake/model.onnx", False)), \
                mock.patch.object(live.os.path, "isfile", return_value=True), \
                mock.patch.object(live, "_run_model_bench",
                                  return_value=result) as bench:
            with contextlib.redirect_stdout(io.StringIO()):
                code = live.main(["--bench", "1s"])
        self.assertEqual(code, 0)
        self.assertEqual(bench.call_args.args[4], "cpu")


class ScrcpyConstructionTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "creationflags is Windows-only")
    def test_scrcpy_is_started_headless_and_records(self):
        class Proc:
            returncode = None

            def poll(self):
                return None

            def terminate(self):
                pass

            def wait(self, timeout=None):
                return 0

        with mock.patch.object(live.subprocess, "Popen", return_value=Proc()) as popen, \
                mock.patch.object(live.ScrcpySource, "_wait_for_video",
                                  return_value=None), \
                mock.patch.object(live.ScrcpySource, "_first_frame",
                                  return_value=None):
            source = live.ScrcpySource("scrcpy.exe", "127.0.0.1:16416", "adb.exe")
            try:
                argv = popen.call_args.args[0]
                self.assertIn("--no-window", argv)
                self.assertIn("--no-playback", argv)
                self.assertIn("--record", argv)
                self.assertIn("--no-audio", argv)
                self.assertIn("--max-size=720", argv)
                self.assertIn("--max-fps=60", argv)
                self.assertIn("--video-bit-rate=4M", argv)
                self.assertIn("-s", argv)
                self.assertIn("127.0.0.1:16416", argv)
                if os.name == "nt":
                    self.assertIn("creationflags", popen.call_args.kwargs)
                else:
                    self.assertNotIn("creationflags", popen.call_args.kwargs)
            finally:
                source.close()


class ScrcpyBehaviorTest(unittest.TestCase):
    def test_frames_advance_and_a_failed_start_falls_back_to_the_window(self):
        class Cap:
            def __init__(self):
                self.count = 2
                self.pos = 0

            def get(self, prop):
                self.count += 1
                return self.count

            def set(self, prop, value):
                self.pos = value

            def read(self):
                self.pos += 1
                return True, np.full((2, 2, 3), self.pos, dtype=np.uint8)

            def release(self):
                pass

        class Cv2:
            CAP_PROP_FRAME_COUNT = 7
            CAP_PROP_POS_FRAMES = 1
            CAP_PROP_BUFFERSIZE = 38

        source = live.ScrcpySource.__new__(live.ScrcpySource)
        source.cv2 = Cv2
        source._cap = Cap()
        source._pending = None
        source.frames = 0
        source.errors = 0
        source.last_error = None
        source._tail = lambda: ""
        first = source.grab()
        second = source.grab()
        self.assertNotEqual(int(first[0, 0, 0]), int(second[0, 0, 0]))
        self.assertEqual(source.frames, 2)

        with mock.patch.object(live, "ScrcpySource", side_effect=OSError("no video")), \
                mock.patch.object(live, "WindowSource", return_value=object()):
            _source, kind = live.open_source(
                Tools(adb="adb.exe", scrcpy="scrcpy.exe", how="env"), "auto")
        self.assertEqual(kind, "window")

        with mock.patch.dict(sys.modules, {"mss": None}):
            with self.assertRaises(OSError):
                live.WindowSource(region={"left": 0, "top": 0,
                                          "width": 640, "height": 480})


if __name__ == "__main__":
    unittest.main()
