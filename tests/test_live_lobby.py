"""The lobby clock and the faster first-frame poll."""
from __future__ import annotations

import unittest

from vanta.ui.ui_session import (
    LIVE_POLL_MS,
    LOBBY_POLL_MS,
    live_poll_delay,
    lobby_wait_seconds,
    telemetry_has_frame,
)


class LobbyPollTest(unittest.TestCase):
    def test_an_empty_lobby_polls_faster(self):
        self.assertFalse(telemetry_has_frame({}))
        self.assertEqual(live_poll_delay({}), LOBBY_POLL_MS)
        self.assertLess(LOBBY_POLL_MS, LIVE_POLL_MS)

    def test_a_real_frame_returns_to_the_normal_poll(self):
        self.assertTrue(telemetry_has_frame({"fps": 30.0}))
        self.assertTrue(telemetry_has_frame({"match_s": 1.2}))
        self.assertEqual(live_poll_delay({"fps": 30.0}), LIVE_POLL_MS)
        self.assertEqual(live_poll_delay({"match_s": 1.2}), LIVE_POLL_MS)

    def test_bad_telemetry_is_still_a_lobby(self):
        self.assertFalse(telemetry_has_frame({"fps": "bad"}))
        self.assertEqual(live_poll_delay(None), LOBBY_POLL_MS)

    def test_wait_seconds_are_whole_and_never_negative(self):
        self.assertEqual(lobby_wait_seconds(10.0, now=22.9), 12)
        self.assertEqual(lobby_wait_seconds(20.0, now=19.0), 0)
        self.assertEqual(lobby_wait_seconds(0, now=99.0), 0)


class LobbyLabelTest(unittest.TestCase):
    def test_the_card_shows_the_lobby_clock(self):
        from vanta.ui.ui_live_cards import LiveStatsCard

        class App:
            def t(self, key):
                return "lobby %ds" if key == "live.stats.lobby" else key

        class Card:
            app = App()
            seen = {}

            def _set(self, key, text):
                self.seen[key] = text

        card = Card()
        LiveStatsCard.set_waiting(card, 12)
        self.assertEqual(card.seen["objective"], "lobby 12s")
        self.assertEqual(card.seen["fps"], "\u2014")
        self.assertEqual(card.seen["time"], "00:00")

        LiveStatsCard.set_waiting(card, -5)
        self.assertEqual(card.seen["objective"], "lobby 0s")


if __name__ == "__main__":
    unittest.main()
