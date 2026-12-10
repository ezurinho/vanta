"""The daemon's live command: armed, adb png, attack-only."""
import importlib.util
import os
import unittest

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


if __name__ == "__main__":
    unittest.main()
