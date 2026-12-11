"""The daemon's live command: armed, adb png, attack-only."""
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
DAEMON = os.path.join(HERE, "..", "scripts", "farm_daemon.py")


def load_daemon():
    """Import the script by path; it has no package and must not run main."""
    spec = importlib.util.spec_from_file_location(
        "vanta_farm_daemon_test", DAEMON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LiveCommandTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.command = list(load_daemon().live_command())

    def value(self, flag):
        index = self.command.index(flag)
        return self.command[index + 1]

    def test_the_route_is_armed_and_keeps_playing(self):
        self.assertIn("--arm", self.command)
        self.assertIn("--keep-playing", self.command)

    def test_the_capture_is_adb_png_at_1280(self):
        # scrcpy went stale on this machine and the adb fallback is the source
        # that delivers frames.  The short warmup keeps the idle timer alive.
        self.assertEqual(self.value("--source"), "adb")
        self.assertEqual(self.value("--max-size"), "1280")
        self.assertEqual(self.value("--warmup"), "20")

    def test_the_engine_playstyle_is_universal(self):
        self.assertEqual(self.value("--playstyle"), "universal")

    def test_the_allow_list_is_attack_only(self):
        self.assertEqual(self.value("--allow"), "attack")

    def test_the_overlay_stays_off_the_desktop(self):
        self.assertIn("--no-overlay", self.command)

    def test_the_stuck_collection_picker_is_not_enabled(self):
        self.assertNotIn("--auto-pick", self.command)
        self.assertNotIn("super", self.value("--allow"))

    def test_no_window_flag_or_window_source(self):
        self.assertNotIn("--window", self.command)
        self.assertNotIn("window", self.command)
        self.assertEqual(self.value("--source"), "adb")

    def test_the_entry_point_is_the_live_module(self):
        self.assertIn("vanta.live", self.command)


class FakeProcess:
    def __init__(self, pid, cmdline):
        self.info = {"pid": pid, "cmdline": cmdline}
        self.terminated = False

    def terminate(self):
        self.terminated = True


class StopStaleLiveTest(unittest.TestCase):
    """One live loop, never two: the daemon kills the orphan at startup."""

    @classmethod
    def setUpClass(cls):
        cls.daemon = load_daemon()

    def run_with(self, processes):
        fake = types.SimpleNamespace(process_iter=lambda attrs: iter(processes))
        with mock.patch.dict(sys.modules, {"psutil": fake}), \
                mock.patch.object(self.daemon, "log"):
            self.daemon.stop_stale_live()
        return processes

    def test_a_leftover_live_loop_is_terminated(self):
        orphan = FakeProcess(41, ["python.exe", "-u", "-m", "vanta.live",
                                  "--live", "7200", "--arm"])
        other = FakeProcess(42, ["python.exe", "-m", "vanta.ui"])
        self.run_with([orphan, other])
        self.assertTrue(orphan.terminated)
        self.assertFalse(other.terminated)

    def test_a_live_loop_without_the_flag_is_left_alone(self):
        probe = FakeProcess(43, ["python.exe", "-m", "vanta.live", "--probe"])
        self.run_with([probe])
        self.assertFalse(probe.terminated)


if __name__ == "__main__":
    unittest.main()
