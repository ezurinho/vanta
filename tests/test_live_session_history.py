"""The live session history: order, the lobby clock and one count per frame."""
from __future__ import annotations

import unittest
from unittest.mock import Mock

from vanta.ui.ui_session_history import LiveSessionHistory


class LiveSessionHistoryTest(unittest.TestCase):
    def test_first_frame_is_counted_once_and_in_order(self):
        history = LiveSessionHistory()
        self.assertTrue(history.start(10.0))
        self.assertFalse(history.start(11.0), "a second start overwrote the first")
        self.assertFalse(history.first_frame(9.0), "a frame before start was accepted")
        self.assertTrue(history.first_frame(12.5))
        self.assertFalse(history.first_frame(13.5), "the first frame moved")
        entry = history.finish(15.5, result="win", fps=30.0)
        self.assertAlmostEqual(entry.lobby_seconds, 2.5)
        self.assertFalse(history.active)
        self.assertIsNone(history.finish(16.0, result="win", fps=30.0),
                          "a repeated finish added the session twice")
        self.assertEqual(len(history.rows), 1)

    def test_clock_does_not_drift_when_polling_is_late(self):
        history = LiveSessionHistory()
        history.start(10.0)
        # Polls at 100 ms, then one poll that took 1.4 s. The clock reads
        # elapsed time, not the number of polls.
        self.assertEqual(history.clock(10.1), 0)
        self.assertEqual(history.clock(10.9), 0)
        self.assertEqual(history.clock(11.1), 1)
        self.assertEqual(history.clock(15.4), 5)
        history.first_frame(15.4)
        entry = history.finish(19.0, result="loss", fps=29.5, match_seconds=3.6)
        self.assertAlmostEqual(entry.lobby_seconds, 5.4)
        self.assertAlmostEqual(history.average_lobby(), 5.4)

    def test_bad_telemetry_does_not_break_the_finish(self):
        history = LiveSessionHistory()
        history.start(1.0)
        entry = history.finish(2.0, result="failed", fps=Mock(),
                               match_seconds=Mock())
        self.assertEqual(entry.fps, 0.0)
        self.assertEqual(entry.match_seconds, 0.0)

    def test_a_session_without_a_frame_has_no_lobby_average(self):
        history = LiveSessionHistory()
        history.start(1.0)
        entry = history.finish(9.0, result="failed", fps=0.0)
        self.assertIsNone(entry.lobby_seconds)
        self.assertIsNone(history.average_lobby())

    def test_history_is_newest_first_and_bounded(self):
        history = LiveSessionHistory(limit=2)
        for index in range(3):
            history.start(float(index))
            history.first_frame(float(index) + 0.5)
            history.finish(float(index) + 1.0, result="win", fps=30.0)
        self.assertEqual(len(history.rows), 2)
        self.assertEqual([round(row.at) for row in history.rows], [3, 2])


if __name__ == "__main__":
    unittest.main()
