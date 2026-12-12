"""A black or stale source switches to the ADB PNG alternative."""
import time
import unittest

import numpy as np

from vanta.core.sourcehealth import SwitchingSource, WatchdogSource, warmup_verdict


class FakeSource:
    def __init__(self, frames, name="primary"):
        self.frames = list(frames)
        self.name = name
        self.index = 0
        self.closed = False
        self.errors = 0
        self.last_error = None

    def grab(self):
        frame = self.frames[min(self.index, len(self.frames) - 1)]
        self.index += 1
        return frame

    def close(self):
        self.closed = True


def frame(value=100):
    return np.full((64, 64, 3), value, dtype=np.uint8)


class SwitchingSourceTest(unittest.TestCase):
    def test_black_primary_switches_once_and_keeps_per_source_stats(self):
        primary = FakeSource([frame(0), frame(0)], "scrcpy")
        fallback = FakeSource([frame(120)], "adb png")
        source = SwitchingSource(primary, lambda: fallback, repeats=1)
        got = source.grab()
        self.assertEqual(int(got[0, 0, 0]), 120)
        stats = source.stats()
        self.assertEqual(stats["switches"], 1)
        self.assertEqual(stats["sources"]["scrcpy"]["frames"], 1)
        self.assertEqual(stats["sources"]["scrcpy"]["bad"], 1)
        self.assertEqual(stats["sources"]["adb png"]["frames"], 1)
        events = source.drain_events()
        self.assertEqual(events[0]["event"], "source_switch")
        self.assertEqual(events[0]["reason"], "black")
        source.grab()
        self.assertEqual(source.stats()["switches"], 1,
                         "a second switch would be a source storm")
        source.close()
        self.assertTrue(primary.closed)
        self.assertTrue(fallback.closed)

    def test_identical_frames_switch_after_the_repeat_limit(self):
        repeated = frame(130)
        primary = FakeSource([repeated, repeated], "adb")
        fallback = FakeSource([frame(140)], "adb png")
        source = SwitchingSource(primary, lambda: fallback, repeats=1,
                                 freeze_seconds=0.0)
        source.grab()
        self.assertEqual(int(source.grab()[0, 0, 0]), 140)
        self.assertEqual(source.stats()["switches"], 1)

    def test_a_failed_fallback_keeps_the_primary_and_logs_it(self):
        primary = FakeSource([frame(0)], "adb")
        source = SwitchingSource(primary, lambda: (_ for _ in ()).throw(
            OSError("no adb")), repeats=1)
        got = source.grab()
        self.assertEqual(int(got[0, 0, 0]), 0)
        events = source.drain_events()
        self.assertEqual(events[0]["event"], "source_switch_failed")
        self.assertEqual(source.stats()["switches"], 0)

    def test_a_stale_parallel_source_falls_back_and_is_retried(self):
        stale = FakeSource([frame(100)], "parallel")
        fallback = FakeSource([frame(120)], "simple")
        source = WatchdogSource(lambda: stale, lambda: fallback)
        source.STALE_SECONDS = 0.02
        first = source.grab()
        self.assertEqual(int(first[0, 0, 0]), 100)
        # Move the age directly: Windows timer granularity made a 30 ms sleep
        # race the 20 ms threshold and sometimes return the old frame.
        source._same_since -= source.STALE_SECONDS + 0.01
        got = source.grab()
        self.assertEqual(int(got[0, 0, 0]), 120)
        self.assertEqual(source.stats()["active"], "adb screencap")
        self.assertEqual(source.stats()["switches"], 1)
        source._switched_at -= source.RETRY_SECONDS + 1.0
        got = source.grab()
        self.assertEqual(int(got[0, 0, 0]), 100)
        self.assertEqual(source.stats()["switches"], 2)
        self.assertEqual(source.stats()["active"], "adb raw x2")
        source.close()

    def test_the_warmup_gate_needs_eight_fps_and_under_five_percent_bad(self):
        self.assertTrue(warmup_verdict(240, 30.0, 0)["passed"])
        self.assertFalse(warmup_verdict(239, 30.0, 0)["passed"])
        self.assertFalse(warmup_verdict(240, 30.0, 12)["passed"])
        self.assertTrue(warmup_verdict(240, 30.0, 11)["passed"])
        self.assertFalse(warmup_verdict(0, 30.0, 0)["passed"])

    def test_the_gate_can_use_the_measured_adb_floor(self):
        # A 1280x720 ADB PNG pump measured 4.28 fps against the 8 fps rule.
        self.assertTrue(warmup_verdict(128, 30.0, 0, min_fps=3.0)["passed"])
        self.assertEqual(warmup_verdict(128, 30.0, 0,
                                        min_fps=3.0)["min_fps"], 3.0)
        self.assertFalse(warmup_verdict(128, 30.0, 0)["passed"])


if __name__ == "__main__":
    unittest.main()
