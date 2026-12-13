"""The live session history: order, the lobby clock and one count per frame."""
from __future__ import annotations

import time
import unittest
from unittest.mock import Mock, patch

from vanta.ui import i18n
from vanta.ui.ui_session import SessionController
from vanta.ui.ui_session_history import (
    LiveSessionHistory,
    lobby_alert_seconds,
    record_text,
)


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

    def test_poll_wires_the_order_and_the_lobby_clock(self):
        app = Mock()
        route = Mock()
        route.drain.return_value = []
        route.telemetry.side_effect = [{}, {}, {"fps": 30, "match_s": 1}]
        route.exit_code.return_value = None
        app.after.return_value = None
        app.live_stats = Mock()
        controller = SessionController.__new__(SessionController)
        controller.app = app
        controller._live = route
        controller._live_job = None
        controller.history = LiveSessionHistory()
        controller.history.start(10.0)

        with patch("vanta.ui.ui_session.time.monotonic", side_effect=[10.5, 15.4, 15.5]):
            controller._poll_live()
            controller._poll_live()
            controller._poll_live()

        self.assertEqual([call.args[0] for call in app.live_stats.set_waiting.call_args_list], [0, 5])
        app.live_stats.set_telemetry.assert_called_once_with({"fps": 30, "match_s": 1})
        entry = controller.history.finish(16.0, result="win", fps=30.0)
        self.assertAlmostEqual(entry.lobby_seconds, 5.5)

    def test_a_stuck_lobby_warns_only_after_the_threshold(self):
        history = LiveSessionHistory()
        history.start(10.0)
        self.assertIsNone(lobby_alert_seconds(history, 99.9))
        self.assertEqual(lobby_alert_seconds(history, 100.0), 90)
        history.first_frame(101.0)
        self.assertIsNone(lobby_alert_seconds(history, 140.0), "a match is not a lobby")

    def test_average_lobby_uses_lobby_waits_not_session_length(self):
        history = LiveSessionHistory()
        history.start(10.0)
        history.first_frame(12.0)
        history.finish(20.0, result="win", fps=30.0)
        history.start(30.0)
        history.first_frame(34.0)
        history.finish(50.0, result="loss", fps=30.0)
        self.assertAlmostEqual(history.average_lobby(), 3.0)

    def test_record_counts_only_decided_matches(self):
        history = LiveSessionHistory()
        for index, result in enumerate(("win", "win", "loss", "failed",
                                        "stopped", "ended")):
            history.start(float(index))
            history.finish(float(index) + 1.0, result=result, fps=30.0)
        wins, losses, rate = history.record()
        self.assertEqual((wins, losses), (2, 1))
        self.assertAlmostEqual(rate, 2 / 3)

    def test_record_has_no_rate_before_a_win_or_loss(self):
        history = LiveSessionHistory()
        self.assertEqual(history.record(), (0, 0, None))
        history.start(1.0)
        history.finish(2.0, result="failed", fps=0.0)
        self.assertEqual(history.record(), (0, 0, None),
                         "a failed launch became a loss")

    def test_the_card_line_names_the_decided_record(self):
        def english(key, **fmt):
            return i18n.tr("en", key, **fmt)

        def spanish(key, **fmt):
            return i18n.tr("es", key, **fmt)
        self.assertEqual(record_text(english, 2, 1, 2 / 3),
                         "wins 2 \u00b7 losses 1 \u00b7 67% win rate")
        self.assertEqual(record_text(spanish, 0, 0, None),
                         "sin resultados cerrados")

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
            history.finish(float(index) + 1.0, result="win", fps=30.0,
                           at=float(index))
        self.assertEqual(len(history.rows), 2)
        self.assertEqual([round(row.at) for row in history.rows], [2, 1])

    def test_the_row_time_comes_from_the_wall_clock(self):
        history = LiveSessionHistory()
        history.start(10.0)
        history.first_frame(11.0)
        entry = history.finish(12.0, result="win", fps=30.0)

        # Monotonic seconds have no defined epoch: formatting 12.0 as a clock
        # reads as 1970, not as the minute the match ended.
        self.assertGreater(entry.at, 1_700_000_000.0)
        self.assertLess(abs(entry.at - time.time()), 60)


if __name__ == "__main__":
    unittest.main()
