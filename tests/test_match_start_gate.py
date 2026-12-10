"""The five-frame match-start gate: own bar, ready attack and one enemy."""
import unittest
from unittest import mock

from tests.test_screenvision import drawn_frame
from vanta.core.match_gate import GateFrame, consecutive, read_frame


class MatchStartGateTest(unittest.TestCase):
    def setUp(self):
        self.frame = drawn_frame(1280, 720)
        if self.frame is None:
            self.skipTest("needs numpy")

    def _ring(self, value):
        frame = self.frame.copy()
        frame[500:620, 900:1160] = (value, value, value)
        return frame

    def test_five_consecutive_frames_pass(self):
        report = consecutive([self._ring(160) for _ in range(5)])
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["best_streak"], 5)
        self.assertEqual(len(report["window"]), 5)

    def test_a_dark_attack_button_fails(self):
        report = consecutive([self._ring(20) for _ in range(5)])
        self.assertFalse(report["passed"], report)
        self.assertFalse(read_frame(self._ring(20)).attack)

    def test_a_short_streak_fails(self):
        frames = [self._ring(160), self._ring(20), self._ring(160),
                  self._ring(160), self._ring(160), self._ring(160)]
        report = consecutive(frames)
        self.assertFalse(report["passed"], report)
        self.assertLess(report["best_streak"], 5)

    def test_own_bar_and_attack_pass_without_an_enemy(self):
        # The live prewarm saw player=True and attack=True for all five
        # frames and enemy=False, and refused to arm a playable match.
        readings = [GateFrame(True, True, False) for _ in range(5)]
        with mock.patch("vanta.core.match_gate.read_frame",
                        side_effect=readings):
            report = consecutive([object() for _ in range(5)])
        self.assertTrue(report["passed"], report)
        self.assertFalse(report["enemy_seen"])
        self.assertFalse(report["require_enemy"])

    def test_the_strict_rule_still_requires_an_enemy(self):
        readings = [GateFrame(True, True, False) for _ in range(5)]
        with mock.patch("vanta.core.match_gate.read_frame",
                        side_effect=readings):
            report = consecutive([object() for _ in range(5)],
                                 require_enemy=True)
        self.assertFalse(report["passed"], report)
        self.assertEqual(report["best_streak"], 0)


if __name__ == "__main__":
    unittest.main()
