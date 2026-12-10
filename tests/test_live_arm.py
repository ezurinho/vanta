"""The prewarm arm gate: honest rate, named source, clear failure.

The live run measured 4.28 fps on the ADB PNG fallback and a gate with
player=True, attack=True and enemy=False for all five frames.  The route
refused to arm a match its input could already play, and the failure message
named neither the source nor the failing half of the gate.
"""
import unittest

from vanta.core.live import ADB_WARMUP_MIN_FPS, dominant_source, prewarm_reason, warmup_min_fps
from vanta.core.sourcehealth import WARMUP_MIN_FPS


class WarmupSourceTest(unittest.TestCase):
    def test_adb_uses_its_measured_floor(self):
        sources = {"scrcpy (headless)": {"seconds": 0.0},
                   "adb png": {"seconds": 30.1}}
        self.assertEqual(warmup_min_fps(sources), ADB_WARMUP_MIN_FPS)
        self.assertEqual(ADB_WARMUP_MIN_FPS, 3.0)

    def test_a_scrcpy_only_warmup_keeps_the_fast_threshold(self):
        sources = {"scrcpy (headless)": {"seconds": 30.0}}
        self.assertEqual(warmup_min_fps(sources), WARMUP_MIN_FPS)
        self.assertEqual(warmup_min_fps({}), WARMUP_MIN_FPS)

    def test_the_dominant_source_is_the_one_with_the_most_seconds(self):
        sources = {"scrcpy (headless)": {"seconds": 0.0},
                   "adb png": {"seconds": 30.1}}
        self.assertEqual(dominant_source(sources), "adb png")
        self.assertEqual(dominant_source({}), "unknown")

    def test_a_slow_prewarm_names_the_source_and_the_rate(self):
        report = {"fps": 2.0, "min_fps": 3.0, "source": "adb png", "gate": {}}
        reason = prewarm_reason(report)
        self.assertIn("adb png", reason)
        self.assertIn("2.0 fps", reason)
        self.assertIn("need 3.0", reason)

    def test_a_gate_failure_names_the_three_evidence_counts(self):
        report = {
            "fps": 4.28, "min_fps": 3.0, "source": "adb png",
            "gate": {"passed": False, "best_streak": 0, "need": 5,
                     "readings": [{"player": True, "attack": True,
                                   "enemy": False} for _ in range(5)]},
        }
        reason = prewarm_reason(report)
        self.assertIn("adb png", reason)
        self.assertIn("own bar 5", reason)
        self.assertIn("attack 5", reason)
        self.assertIn("enemy 0", reason)

    def test_a_bad_frame_rate_is_named_as_such(self):
        report = {"fps": 30.0, "min_fps": 8.0, "bad_pct": 12.0,
                  "source": "scrcpy (headless)", "gate": {}}
        reason = prewarm_reason(report)
        self.assertIn("12.0% bad frames", reason)
        self.assertIn("scrcpy", reason)

    def test_an_error_keeps_its_own_text(self):
        report = {"source": "adb png", "error": "device offline"}
        self.assertEqual(prewarm_reason(report),
                         "prewarm failed on adb png: device offline")


if __name__ == "__main__":
    unittest.main()
