"""The screen reader against the real 720p captures saved in this repo.

Each case names the frame and the proof that makes the label safe: a result
panel is the VICTORY/DEFEAT title and its two buttons, an offer card is a
named shop overlay and never a panel, and a live arena keeps its player bar
and clock.  A bright live frame with a kill effect is not a reward, and the
960x540 BATTLE CARD editor (a dense icon grid) is not a result panel.

Spectate has no saved frame in this repo: the 16:18 captures are an offer, a
disconnect and a match.  Until a real spectate frame exists, no new label is
invented; the live fixtures below pin only that they are neither RESULT nor
OFFER.
"""
import os
import unittest

import cv2

from vanta.core.fullauto import Screen, ScreenVision

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    path = os.path.join(ROOT, *parts)
    frame = cv2.imread(path)
    if frame is None:
        raise AssertionError("missing fixture: %s" % path)
    return ScreenVision().read(frame)


class ResultFixtureTest(unittest.TestCase):
    def test_the_720p_victory_panel_is_a_result_with_its_title(self):
        for parts in (("assets", "ui", "panel_720.png"),
                      ("captures", "states",
                       "state-20261210-165808-007-result.png")):
            with self.subTest(parts=parts):
                observation = read(*parts)
                self.assertEqual(observation.screen, Screen.RESULT)
                self.assertGreaterEqual(
                    observation.signals.get("result_title", 0.0), 0.45)
                self.assertTrue(observation.signals.get("result_buttons"))

    def test_the_720p_defeat_panel_is_a_result_with_its_title(self):
        observation = read("assets", "ui", "result_proceed_720.png")
        self.assertEqual(observation.screen, Screen.RESULT)
        self.assertGreaterEqual(
            observation.signals.get("result_title", 0.0), 0.45)
        self.assertEqual(observation.signals.get("outcome"), "defeat")


class OfferFixtureTest(unittest.TestCase):
    def test_the_coin_card_is_a_named_overlay_not_a_result(self):
        observation = read("captures", "reward", "coins-200.png")
        self.assertNotEqual(observation.screen, Screen.RESULT)
        self.assertFalse(observation.signals.get("result_buttons"))

    def test_the_daily_win_card_is_an_offer_not_a_result(self):
        observation = read("captures", "reward", "daily-wins.png")
        self.assertEqual(observation.screen, Screen.OFFER)
        self.assertFalse(observation.signals.get("result_buttons"))


class LiveFixtureTest(unittest.TestCase):
    def test_a_match_keeps_its_player_bar_and_clock(self):
        observation = read("captures", "states",
                           "state-20261210-165842-010-match.png")
        self.assertEqual(observation.screen, Screen.MATCH)
        self.assertTrue(observation.signals.get("player"))
        self.assertTrue(observation.signals.get("clock"))

    def test_a_live_arena_frame_is_neither_result_nor_offer(self):
        # 16:42: an arena frame with a bright kill effect read UNKNOWN; the
        # farm took it for a reward 25 s before the real panel.
        for parts in (("assets", "ui", "live_bright_720.png"),
                      ("captures", "match11", "05.png")):
            with self.subTest(parts=parts):
                observation = read(*parts)
                self.assertNotIn(observation.screen,
                                 (Screen.RESULT, Screen.OFFER))
                self.assertFalse(observation.signals.get("player"))


class MenuFixtureTest(unittest.TestCase):
    def test_the_lobby_is_a_lobby(self):
        observation = read("assets", "ui", "screen_lobby_720.png")
        self.assertEqual(observation.screen, Screen.LOBBY)

    def test_the_540p_battle_card_editor_is_not_a_result(self):
        # 960x540: the reader's small-frame fallback (for drawn unit-test
        # frames) named this icon grid RESULT, then its lit blue panel made
        # it LOBBY.  A result panel is sparse and a lobby carries the yellow
        # PLAY; this editor has 35 tile cells and no yellow, so it stays
        # unnamed instead of pretending to be either.
        observation = read("assets", "ui", "screen_battlecard.png")
        self.assertEqual(observation.screen, Screen.UNKNOWN)
        self.assertGreaterEqual(observation.signals.get("tile_cells", 0), 24)
        self.assertGreaterEqual(
            observation.signals.get("centre_texture", 0.0), 0.90)


if __name__ == "__main__":
    unittest.main()
