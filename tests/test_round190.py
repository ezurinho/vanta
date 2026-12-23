"""0.5.90: the game is never relaunched while it is already running (the
10-second restart loop) and the capture floor follows the real device size.

Root cause in the 0.5.89 log: MuMu at 1280x720, scrcpy headless captured
720x404, the guard demanded a 1080-class short side (404 < 1080), every frame
was refused, each refusal sent HOME + a launcher start, and after three
relaunches the run stopped with 'renderer stayed black after 3 reloads'.
"""
import os
import unittest

import numpy as np

from vanta.core import fullauto
from vanta.core.framehealth import (
    CAPTURE_MIN_SHORT_SIDE,
    FrameGuard,
    min_short_side_for_device,
    parse_foreground_package,
    relaunch_decision,
    size_reason,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = "com.supercell.brawlstars"


def _frame(width, height, fill=110):
    return np.full((height, width, 3), fill, dtype=np.uint8)


class DeviceFloor(unittest.TestCase):
    def test_floor_follows_the_device(self):
        self.assertEqual(min_short_side_for_device(1280, 720), 252)
        self.assertEqual(min_short_side_for_device(1920, 1080), 378)
        self.assertEqual(min_short_side_for_device(1080, 2400), 378)
        self.assertEqual(min_short_side_for_device(0, 0), 0)
        self.assertEqual(min_short_side_for_device(None, None), 0)

    def test_720p_capture_passes_on_a_720p_device(self):
        frame = _frame(720, 404)
        floor = min_short_side_for_device(1280, 720)
        self.assertIsNone(size_reason(frame, floor))

    def test_the_old_fixed_1080_floor_refused_the_same_frame(self):
        frame = _frame(720, 404)
        self.assertEqual(
            size_reason(frame, CAPTURE_MIN_SHORT_SIDE),
            "frame 720x404 is below 1080-class: the short side is 404, needs 1080",
        )

    def test_floor_message_names_the_device_floor(self):
        frame = _frame(320, 240)
        self.assertEqual(
            size_reason(frame, 252),
            "frame 320x240 is below the capture floor for this device: "
            "the short side is 240, needs 252",
        )

    def test_guard_accepts_the_real_720p_capture(self):
        guard = FrameGuard(repeats=20,
                           min_short_side=min_short_side_for_device(1280, 720))
        self.assertIsNone(guard.check(_frame(720, 404, 100)))
        self.assertIsNone(guard.check(_frame(720, 404, 130)))

    def test_portrait_capture_still_accepted_on_1080x2400(self):
        floor = min_short_side_for_device(1080, 2400)
        self.assertIsNone(size_reason(_frame(404, 720), floor))


class ForegroundDump(unittest.TestCase):
    def test_resumed_activity(self):
        dump = ("  mResumedActivity: ActivityRecord{123 u0 "
                "com.supercell.brawlstars/com.supercell.brawlstars.GameAppActivity t42}")
        self.assertEqual(parse_foreground_package(dump), PACKAGE)

    def test_top_resumed_and_focus(self):
        dump = "  topResumedActivity=ActivityRecord{9 u0 com.android.launcher3/.uio.HomeActivity t1}"
        self.assertEqual(parse_foreground_package(dump), "com.android.launcher3")
        dump = "  mCurrentFocus=Window{abc u0 com.supercell.brawlstars/com.supercell.brawlstars.GameAppActivity}"
        self.assertEqual(parse_foreground_package(dump), PACKAGE)

    def test_no_activity(self):
        self.assertIsNone(parse_foreground_package(""))
        self.assertIsNone(parse_foreground_package("nothing here"))


class RelaunchDecision(unittest.TestCase):
    def test_alive_in_front_is_skipped(self):
        self.assertEqual(relaunch_decision(True, PACKAGE, PACKAGE), "skip")

    def test_alive_behind_is_resumed_not_restarted(self):
        self.assertEqual(relaunch_decision(True, "com.android.launcher3", PACKAGE),
                         "resume")
        self.assertEqual(relaunch_decision(True, None, PACKAGE), "resume")

    def test_dead_is_launched(self):
        self.assertEqual(relaunch_decision(False, PACKAGE, PACKAGE), "launch")


class RestartCooldown(unittest.TestCase):
    def test_first_restart_allowed(self):
        self.assertTrue(fullauto.restart_allowed(100.0, 0.0))

    def test_second_restart_inside_cooldown_blocked(self):
        self.assertFalse(fullauto.restart_allowed(100.0, 50.0))
        self.assertFalse(fullauto.restart_allowed(139.0, 50.0))

    def test_restart_after_cooldown_allowed(self):
        self.assertTrue(fullauto.restart_allowed(141.0, 50.0))

    def test_restart_app_skips_the_force_stop_inside_cooldown(self):
        import time

        class FakeDevice:
            adb = "adb.exe"
            serial = "127.0.0.1:16384"

        layout = fullauto.MenuLayout.__new__(fullauto.MenuLayout)
        actions = fullauto.MenuActions(FakeDevice(), layout, 720, 404)
        saved = fullauto._LAST_RESTART_AT
        try:
            fullauto._LAST_RESTART_AT = time.monotonic() - 5.0
            result = actions.restart_app()
            self.assertTrue(result)
            self.assertIn("restart skipped", actions.last_error or "")
        finally:
            fullauto._LAST_RESTART_AT = saved


class SourceContract(unittest.TestCase):
    def test_reload_never_closes_a_running_game(self):
        source = open(os.path.join(ROOT, "vanta", "core", "live.py"),
                      encoding="utf-8").read()
        block = source[source.index("def reload_brawl("):]
        block = block[:block.index("on_bad_frame = reload_brawl")]
        self.assertIn("pidof", block)
        self.assertIn("parse_foreground_package", block)
        self.assertIn("relaunch_decision", block)
        # A running game is never closed for a plain bad frame; only a full
        # minute of frozen screen restarts the stuck game.
        self.assertIn("frozen.note(reason, time.monotonic())", block)
        self.assertIn("reload_restart", block)
        self.assertLess(block.index("if frozen.note("),
                        block.index("force-stop"))
        self.assertNotIn("keyevent\", \"3\"", block)
        self.assertIn("return False", block)

    def test_guard_uses_device_floor(self):
        source = open(os.path.join(ROOT, "vanta", "core", "live.py"),
                      encoding="utf-8").read()
        self.assertIn("min_short_side_for_device(*device_dims)", source)
        self.assertIn("min_short_side=guard_floor", source)

    def test_skip_has_its_own_stop_reason(self):
        source = open(os.path.join(ROOT, "vanta", "core", "live.py"),
                      encoding="utf-8").read()
        self.assertIn("self._bad_skips", source)
        self.assertIn("capture unreadable while Brawl Stars is", source)
        self.assertIn("acted is False", source)


if __name__ == "__main__":
    unittest.main()
