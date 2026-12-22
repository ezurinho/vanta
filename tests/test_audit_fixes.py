"""Regression checks for the HOME-4 audit fixes.

The harness paths now check a playstyle with `check_source_detail` before
compiling it, every frame has a line/time budget, `fetch_model` refuses an
unhashed URL, `WindowSource` reads mss's raw BGRA bytes directly, and the live
crash/result files land under the app data folder instead of the cwd.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from vanta.core import live, modes
from vanta.core.sandbox import Playstyle, check_source, compile_source, load
from vanta.harness import check_env, fuzz_env, replay_logs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_LOG = os.path.join(ROOT, "tests", "fixtures", "pyla",
                          "sample-match-complete.jsonl")


def load_script(name):
    path = os.path.join(ROOT, "scripts", name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SandboxStaticTest(unittest.TestCase):
    def test_a_while_without_a_break_is_refused_even_when_the_test_is_not_constant(self):
        ok, why = check_source("i = 0\nwhile i < 1:\n    pass\n")
        self.assertFalse(ok)
        self.assertIn("frame budget", why)

    def test_a_while_with_a_break_is_allowed(self):
        self.assertEqual(check_source("while True:\n    break\n"), (True, ""))

    def test_a_huge_sequence_repeat_is_refused(self):
        ok, why = check_source("x = [0] * 10**7\n")
        self.assertFalse(ok)
        self.assertIn("sequence repeat", why)

    def test_a_huge_constant_power_is_refused(self):
        ok, why = check_source("x = 10**10**10\n")
        self.assertFalse(ok)
        self.assertIn("constant expression", why)

    def test_a_small_constant_expression_is_allowed(self):
        self.assertEqual(check_source("x = (10**10)**10\n"), (True, ""))

    def test_a_huge_shift_is_refused(self):
        ok, why = check_source("x = 1 << 10000\n")
        self.assertFalse(ok)
        self.assertIn("constant expression", why)

    def test_control_flow_that_can_hide_the_budget_is_refused(self):
        cases = {
            "with": (
                "class C:\n"
                "    def __enter__(self):\n"
                "        return self\n"
                "    def __exit__(self, *a):\n"
                "        return True\n"
                "with C():\n"
                "    pass\n"
            ),
            "finally": "try:\n    pass\nfinally:\n    pass\n",
            "mro": "x = Exception.mro()\n",
            "__del__": "class X:\n    def __del__(self):\n        pass\n",
        }
        expected = {"with": "with blocks", "finally": "finally blocks",
                    "mro": "mro", "__del__": "__del__"}
        for name, source in cases.items():
            with self.subTest(case=name):
                ok, why = check_source(source)
                self.assertFalse(ok, name)
                self.assertIn(expected[name], why)


class SandboxBudgetTest(unittest.TestCase):
    def test_a_loop_with_a_break_that_never_fires_stops_at_the_budget(self):
        code = compile(
            "i = 0\n"
            "while True:\n"
            "    if i < 0:\n"
            "        break\n"
            "    i += 1\n"
            "movement = (1.0, 0.0)\n",
            "<budget>", "exec")
        song = Playstyle(path="<budget>", code=code)
        self.assertEqual(song.run({}), (0.0, 0.0))
        self.assertEqual(song.exceptions, 1)
        self.assertIn("FrameBudgetExceeded", song.last_error)

    def test_a_playstyle_cannot_swallow_the_budget_exception(self):
        code = compile(
            "i = 0\n"
            "while True:\n"
            "    try:\n"
            "        i += 1\n"
            "    except Exception:\n"
            "        pass\n"
            "    if i < 0:\n"
            "        break\n"
            "movement = (1.0, 0.0)\n",
            "<budget>", "exec")
        song = Playstyle(path="<budget>", code=code)
        self.assertEqual(song.run({}), (0.0, 0.0))
        self.assertIn("FrameBudgetExceeded", song.last_error)

    def test_a_bare_except_cannot_swallow_the_budget(self):
        body = (
            "i = 0\n"
            "while True:\n"
            "    try:\n"
            "        i += 1\n"
            "    except:\n"
            "        movement = (1.0, 0.0)\n"
            "        break\n"
            "    if i < 0:\n"
            "        break\n"
            "movement = (1.0, 0.0)\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bare.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"name": "bare"}\n' + body)
            song = load(path)
        self.assertEqual(song.run({}), (0.0, 0.0))
        self.assertIn("FrameBudgetExceeded", song.last_error)

    def test_a_bare_except_still_catches_normal_errors(self):
        code = compile_source(
            "try:\n"
            "    x = 1 / 0\n"
            "except:\n"
            "    movement = (5.0, 0.0)\n",
            "<bare>")
        song = Playstyle(path="<bare>", code=code)
        self.assertEqual(song.run({}), (5.0, 0.0))
        self.assertEqual(song.exceptions, 0)

    def test_a_huge_range_is_refused_at_runtime(self):
        code = compile("x = list(range(10**9))\nmovement = (1.0, 0.0)\n",
                       "<range>", "exec")
        song = Playstyle(path="<range>", code=code)
        self.assertEqual(song.run({}), (0.0, 0.0))
        self.assertIn("range is too large", song.last_error)

    def test_a_normal_frame_still_returns_its_movement(self):
        song = Playstyle(path="<ok>", code=compile(
            "movement = (10.0, -5.0)\n", "<ok>", "exec"))
        self.assertEqual(song.run({}), (10.0, -5.0))
        self.assertEqual(song.exceptions, 0)

    def test_infinite_and_bool_movements_are_replaced(self):
        from vanta.core.sandbox import validate_movement
        self.assertEqual(validate_movement((float("inf"), 0.0)), (0.0, 0.0))
        self.assertEqual(validate_movement((float("-inf"), 0.0)), (0.0, 0.0))
        self.assertEqual(validate_movement((True, False)), (0.0, 0.0))


class HarnessSandboxTest(unittest.TestCase):
    def write(self, folder, name, body):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('{"name": "probe"}\n' + body)
        return path

    def test_fuzz_refuses_an_unsafe_playstyle_before_compiling(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "evil.pyla",
                              "import os\nmovement = (0.0, 0.0)\n")
            with self.assertRaises(ValueError) as caught:
                fuzz_env.load_playstyle_code(path)
        self.assertIn("unsafe playstyle", str(caught.exception))

    def test_check_env_refuses_an_unsafe_playstyle(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "evil.pyla",
                              "import os\nmovement = (0.0, 0.0)\n")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = check_env.main([path])
        self.assertEqual(code, 2)
        self.assertIn("unsafe playstyle", err.getvalue())
        self.assertNotIn("BALL HAWK", out.getvalue())

    def test_replay_refuses_an_unsafe_style(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "evil.pyla",
                              "import os\nmovement = (0.0, 0.0)\n")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = replay_logs.main([
                    "vanta.harness.replay_logs", "--list", SAMPLE_LOG,
                    "--playstyles", path])
        self.assertEqual(code, 2)
        self.assertIn("unsafe", err.getvalue())

    def test_fuzz_reports_a_bare_except_budget_frame(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(
                folder, "bare_loop.pyla",
                "i = 0\n"
                "while True:\n"
                "    try:\n"
                "        i += 1\n"
                "    except:\n"
                "        movement = (1.0, 0.0)\n"
                "        break\n"
                "    if i < 0:\n"
                "        break\n"
                "movement = (1.0, 0.0)\n")
            info = fuzz_env.load_brawlers()
            result = fuzz_env.fuzz_one(path, 1, 1000, info)
        self.assertFalse(result["ok"])
        self.assertTrue(any("FrameBudgetExceeded" in key
                            for key in result["failures"]))

    def test_fuzz_reports_a_budget_exceeded_frame_instead_of_hanging(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(
                folder, "loop.pyla",
                "i = 0\nwhile True:\n    if i < 0:\n        break\n    i += 1\n"
                "movement = (1.0, 0.0)\n")
            info = fuzz_env.load_brawlers()
            result = fuzz_env.fuzz_one(path, 1, 1000, info)
        self.assertFalse(result["ok"])
        self.assertTrue(any("FrameBudgetExceeded" in key
                            for key in result["failures"]))


class FetchModelHashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fetch = load_script("fetch_model")
        self.blob = b"not really an onnx model"
        self.digest = hashlib.sha256(self.blob).hexdigest()
        self.calls = []

    def opener(self, _request, timeout=None):
        self.calls.append(timeout)
        return io.BytesIO(self.blob)

    def test_a_url_without_a_hash_is_refused_before_the_request(self):
        with self.assertRaises(ValueError) as caught:
            self.fetch.download(
                "https://example.invalid/entities.onnx", "entities.onnx",
                "CC BY-NC 4.0", True, sha256=None,
                models_dir=self.tmp.name, opener=self.opener)
        self.assertIn("SHA-256 is required", str(caught.exception))
        self.assertEqual(self.calls, [])
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_main_refuses_a_url_without_a_hash(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.fetch.main([
                "--url", "https://example.invalid/entities.onnx",
                "--license", "CC BY-NC 4.0", "--accept-license"])
        self.assertEqual(code, 2)
        self.assertIn("--sha256 is required", out.getvalue())

    def test_a_hash_still_installs_the_model(self):
        path = self.fetch.download(
            "https://example.invalid/entities.onnx", "entities.onnx",
            "CC BY-NC 4.0", True, sha256=self.digest,
            models_dir=self.tmp.name, opener=self.opener)
        self.assertTrue(os.path.isfile(path))
        with open(path + ".license.txt", encoding="utf-8") as handle:
            self.assertIn(self.digest, handle.read())


class WindowSourceMssTest(unittest.TestCase):
    class Shot:
        def __init__(self, width, height):
            self.width = width
            self.height = height
            # mss raw pixels are BGRA, 4 bytes per pixel.
            self.raw = bytearray((10, 20, 30, 255)) * (width * height)
            self.bgra = bytes(self.raw)

        @property
        def rgb(self):
            raise AssertionError("the fast path must not build mss rgb bytes")

        def __array_interface__(self):
            raise AssertionError("the fast path must not use the NumPy array interface")

    class Sct:
        def __init__(self, shot):
            self.shot = shot

        def grab(self, region):
            return self.shot

        def close(self):
            pass

    def test_grab_reads_raw_bgra_bytes_without_numpy_array_protocol(self):
        shot = self.Shot(4, 3)
        source = live.WindowSource(
            region={"left": 0, "top": 0, "width": 4, "height": 3, "hwnd": None},
            sct=self.Sct(shot), on_top=lambda _hwnd: True)
        frame = source.grab()
        self.assertEqual(frame.shape, (3, 4, 3))
        self.assertEqual(tuple(int(v) for v in frame[0, 0]), (10, 20, 30))
        self.assertEqual(source.frames, 1)


class LivePathsTest(unittest.TestCase):
    def test_halt_writes_to_the_app_logs_folder_not_the_cwd(self):
        session = object.__new__(live.LiveSession)
        session.reason = ""
        session._captured_frame = None
        session.full_auto = SimpleNamespace(last_screen="match", state="running")
        session.frames, session.actions = 4, 2
        session.stop = mock.Mock()
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                    session._halt("stop")
            finally:
                os.chdir(old)
            crash = os.path.join(folder, "Vanta", "logs", "run-crash.json")
            self.assertTrue(os.path.isfile(crash), crash)
            self.assertFalse(os.path.exists(os.path.join(folder, "logs")))
        session.stop.set.assert_called_once()

    def test_an_unknown_live_mode_warns_instead_of_being_silent(self):
        err = io.StringIO()
        with mock.patch.object(live, "preflight", return_value=[]), \
                mock.patch.object(live, "ready_to_arm",
                                  return_value=(False, "not ready")), \
                mock.patch.object(live, "load_settings", return_value={}), \
                mock.patch.object(live, "find_tools", return_value=live.Tools()), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            code = live._main(["--mode", "not_a_mode", "--check", "--json"])
        self.assertEqual(code, 5)
        self.assertIn("unknown mode", err.getvalue())
        self.assertIn("Brawl Ball", err.getvalue())

    def test_modes_known_matches_the_table(self):
        self.assertTrue(modes.known("gem_grab"))
        self.assertFalse(modes.known("not_a_mode"))
        self.assertEqual(modes.get("not_a_mode").id, "brawl_ball")


class FarmDaemonPathsTest(unittest.TestCase):
    def setUp(self):
        self.daemon = load_script("farm_daemon")

    def test_env_overrides_the_emulator_paths_and_serial(self):
        with mock.patch.dict(os.environ, {
                "VANTA_MUMU_MANAGER": r"D:\MuMu\nx_main\MuMuManager.exe",
                "VANTA_ADB": r"D:\MuMu\nx_main\adb.exe",
                "VANTA_ADB_SERIAL": "127.0.0.1:5555"}):
            manager, adb = self.daemon._mumu_paths()
            serial = self.daemon._serial()
        self.assertEqual(manager, r"D:\MuMu\nx_main\MuMuManager.exe")
        self.assertEqual(adb, r"D:\MuMu\nx_main\adb.exe")
        self.assertEqual(serial, "127.0.0.1:5555")

    def test_logs_folder_can_be_moved_out_of_the_repo(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"VANTA_FARM_LOGS": folder}):
                self.assertEqual(self.daemon._logs_folder(), folder)
                self.daemon.log("probe")
            self.assertTrue(os.path.isfile(os.path.join(folder, "farm-daemon.log")))

    def test_a_relative_logs_folder_is_made_absolute(self):
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                with mock.patch.dict(os.environ, {"VANTA_FARM_LOGS": "output"}):
                    resolved = self.daemon._logs_folder()
            finally:
                os.chdir(old)
            expected = os.path.join(folder, "output")
            self.assertEqual(os.path.normcase(resolved),
                             os.path.normcase(expected))
            self.assertTrue(os.path.isdir(resolved))

    def test_the_live_command_uses_the_current_interpreter_when_no_venv_exists(self):
        command = self.daemon.live_command()
        self.assertEqual(command[0], self.daemon._python())
        self.assertIn("--arm", command)


if __name__ == "__main__":
    unittest.main()
