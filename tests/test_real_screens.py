"""The owner's real MuMu frames, not drawn test rectangles.

These pin the four states that used to stall the live cycle:
the Sunny Soccer lobby, its match countdown, the roster browser and the
Idle Disconnect. They are headless and open no window.
"""
from __future__ import annotations

import os
import unittest

from vanta.core.fullauto import (
    CycleState,
    FullAuto,
    MenuLayout,
    Screen,
    ScreenObservation,
    ScreenVision,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOBBY = os.path.join(ROOT, "assets", "ui", "screen_lobby.png")
LOADING = os.path.join(ROOT, "assets", "ui", "screen_loading.png")
BROWSERS = os.path.join(ROOT, "assets", "ui", "screen_brawlers.png")
BRAWL_PASS = os.path.join(ROOT, "assets", "ui", "screen_brawlpass.png")
IDLE = os.path.join(ROOT, "assets", "ui", "screen_idle.png")


def frame(path):
    try:
        import cv2
    except ImportError as error:  # pragma: no cover - live extras are optional
        raise unittest.SkipTest("OpenCV is needed for the real-screen tests") from error
    image = cv2.imread(path)
    if image is None:
        raise unittest.SkipTest("missing capture %s" % path)
    # The assets are reduced copies of the owner's 1920x1080 frames. The
    # viewport guard runs at the live size, so scale them back up first.
    if image.shape[1] < 1920:
        image = cv2.resize(image, (1920, 1080), interpolation=cv2.INTER_LINEAR)
    return image


class FakeActions:
    def __init__(self):
        self.calls = []
        self.layout = MenuLayout()
        self.sent = 0
        self.action_point = None

    def use_action_point(self, point):
        self.action_point = point

    def _call(self, name):
        self.calls.append(name)
        self.sent += 1
        return True

    def play(self):
        return self._call("play")

    def continue_result(self):
        return self._call("continue_result")

    def requeue(self):
        return self._call("requeue")

    def choose_brawler(self, name, point=None):
        return self._call("choose")

    def confirm(self):
        return self._call("confirm")

    def dismiss_dialog(self):
        return self._call("dismiss")

    def back_to_lobby(self):
        return self._call("back")


class RealLobbyTest(unittest.TestCase):
    def test_the_real_lobby_is_a_lobby_and_finds_the_play_button(self):
        observation = ScreenVision().read(frame(LOBBY))
        self.assertEqual(observation.screen, Screen.LOBBY, observation.signals)
        self.assertIsNotNone(observation.action, observation.signals)
        self.assertGreater(observation.action[0], 0.80)
        self.assertGreater(observation.action[1], 0.70)

    def test_lobby_play_then_a_match_player_bar_enters_the_cycle(self):
        actions = FakeActions()
        auto = FullAuto(actions, brawlers=("brock",))
        lobby = ScreenVision().read(frame(LOBBY))
        auto.step(lobby, 0)
        self.assertIn("play", actions.calls)
        auto.step(ScreenObservation(Screen.MATCH, 0.95, True), 1)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertTrue(auto.seen_match)

    def test_the_live_match_stage_wins_over_a_lobby_template(self):
        # The first seconds of a real match can still match the lobby
        # thumbnail. Once PLAY was sent and the pipeline is in MATCH, that
        # template must not send a second menu tap into the arena.
        actions = FakeActions()
        auto = FullAuto(actions, brawlers=("brock",))
        auto.step(ScreenVision().read(frame(LOBBY)), 0)
        auto.observe(frame(LOBBY), now=1, stage="MATCH")
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertEqual(actions.calls.count("play"), 1)

    def test_the_real_match_countdown_is_its_own_node_and_sends_no_tap(self):
        observation = ScreenVision().read(frame(LOADING))
        self.assertEqual(observation.screen, Screen.COUNTDOWN,
                         observation.signals)
        self.assertTrue(observation.signals.get("pre_match"))
        self.assertGreater(observation.signals.get("countdown", 0.0), 0.90)
        actions = FakeActions()
        auto = FullAuto(actions, brawlers=("brock",))
        auto.step(observation, 0)
        self.assertEqual(actions.calls, [])
        # FullAuto has no countdown state of its own; it stays out of the
        # way until the first real MATCH frame.  The FarmCycle owns COUNTDOWN.
        self.assertEqual(auto.state, CycleState.IDLE)

    def test_the_real_brawl_pass_is_not_a_match(self):
        # Its green progress strip passes `find_bars`; the full-frame
        # template must win before the bar scan opens the input gate.
        observation = ScreenVision().read(frame(BRAWL_PASS))
        self.assertEqual(observation.screen, Screen.UNKNOWN, observation.signals)
        self.assertIsNotNone(observation.action)

    def test_the_real_roster_browser_goes_back_instead_of_tapping_portraits(self):
        observation = ScreenVision().read(frame(BROWSERS))
        self.assertEqual(observation.screen, Screen.UNKNOWN, observation.signals)
        self.assertIsNotNone(observation.action)
        actions = FakeActions()
        auto = FullAuto(actions, brawlers=("brock",))
        auto.step(observation, 0)
        self.assertNotIn("choose", actions.calls)
        auto.step(observation, 26)
        auto.step(observation, 28)
        self.assertIn("back", actions.calls)

    def test_the_real_idle_disconnect_is_a_dialog_with_a_recovery_point(self):
        observation = ScreenVision().read(frame(IDLE))
        self.assertEqual(observation.screen, Screen.DISCONNECT, observation.signals)
        self.assertIsNotNone(observation.action)
        actions = FakeActions()
        auto = FullAuto(actions, brawlers=("brock",))
        auto.step(observation, 0)
        self.assertEqual(auto.state, CycleState.STUCK)
        auto.step(observation, 1)
        self.assertIn("dismiss", actions.calls)


if __name__ == "__main__":
    unittest.main()
