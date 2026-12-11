"""The post-match reward overlays must not trap the farm.

COINS x200 is read as MATCHMAKING and DAILY WINS as UNKNOWN by the scene
reader.  Before this pass the farm stayed in MATCH on both: the MATCHMAKING
handler was a `pass` and the UNKNOWN budget was spent waiting.  These tests use
the two real captures from that run and pin the close sequence, its timeout
and its reason.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

import cv2

from vanta.core.farm import FarmCycle, FarmPhase
from vanta.core.fullauto import CycleState, Screen, ScreenObservation, ScreenVision

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REWARD = os.path.join(ROOT, "captures", "reward")
MATCH_FRAME = os.path.join(ROOT, "captures", "match",
                           "042-live-low-player.png")
LOBBY_FRAME = os.path.join(ROOT, "captures", "states",
                           "state-20261209-092726-002-lobby.png")


class FakeVision:
    def __init__(self):
        self.next = ScreenObservation(Screen.UNKNOWN)

    def read(self, frame, bars=None):
        return self.next


class FakeOCR:
    last_reason = None
    last_error = None

    def read_lobby(self, frame):
        return 100

    def read_result_delta(self, frame):
        return 10


class FakeActions:
    def __init__(self):
        self.calls = []

    def _call(self, name, ok=True):
        self.calls.append(name)
        return ok

    def play(self):
        return self._call("play")

    def confirm(self):
        return self._call("confirm")

    def pick_confirm(self, point):
        return self._call("pick_confirm")

    def continue_result(self):
        return self._call("continue_result")

    def result_again(self):
        return self._call("result_again")

    def result_center(self):
        return self._call("result_center")

    def requeue(self):
        return self._call("requeue")

    def dismiss_dialog(self):
        return self._call("dismiss_dialog")

    def back_to_lobby(self):
        return self._call("back_to_lobby")

    def restart_app(self):
        return self._call("restart_app")

    def cancel_exit(self):
        return self._call("cancel_exit")

    def choose_brawler(self, name, point=None):
        return self._call("choose:" + name)

    def nudge(self, in_match=False):
        return self._call("nudge:%s" % ("match" if in_match else "lobby"))

    def attack(self):
        return self._call("attack")


def observation(screen, player=False, signals=None):
    return ScreenObservation(screen, 1.0, player, dict(signals or {}))


def real_observation(path):
    """The real scene reader on a real capture, not a hand-made label."""
    frame = cv2.imread(path)
    return frame, ScreenVision().read(frame)


class RewardOverlayTest(unittest.TestCase):
    def make(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        actions = FakeActions()
        auto = FarmCycle(actions, brawlers=("hank",), vision=FakeVision(),
                         root=self.tmp.name, clock=lambda: 0.0,
                         mode="Brawl Ball")
        auto.ocr = FakeOCR()
        return auto, actions

    def start_match(self, auto, now=0.0):
        frame = cv2.imread(MATCH_FRAME)
        auto.observe(frame, observation=observation(Screen.MATCH, True),
                     now=now)
        self.assertIs(auto.phase, FarmPhase.MATCH)

    def rows(self, auto):
        path = os.path.join(auto.root, "logs", "farm-matches.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def test_the_real_reward_captures_are_overlay_screens(self):
        if not os.path.exists(LOBBY_FRAME):
            self.skipTest("missing the real lobby frame")
        if not os.path.exists(os.path.join(REWARD, "coins-200.png")):
            self.skipTest("missing the real reward captures")
        _frame, coins = real_observation(
            os.path.join(REWARD, "coins-200.png"))
        _frame, daily = real_observation(
            os.path.join(REWARD, "daily-wins.png"))
        # The two labels the stuck run produced; neither is a result panel.
        self.assertEqual(coins.screen, Screen.MATCHMAKING, coins.signals)
        # The DAILY WINS card is now named OFFER by its top-left ribbon; it
        # must never be a match, and the farm collects it with a centre tap.
        self.assertEqual(daily.screen, Screen.OFFER, daily.signals)
        self.assertTrue(daily.signals.get("daily_wins"), daily.signals)
        _frame, lobby = real_observation(LOBBY_FRAME)
        self.assertNotIn(lobby.screen,
                         (Screen.MATCHMAKING, Screen.OFFER,
                          Screen.EVENT_SELECT, Screen.UNKNOWN))

    def test_the_real_coins_capture_enters_the_reward_and_backs_out(self):
        if not os.path.exists(LOBBY_FRAME):
            self.skipTest("missing the real lobby frame")
        coins_path = os.path.join(REWARD, "coins-200.png")
        if not os.path.exists(coins_path):
            self.skipTest("missing the real coins capture")
        auto, actions = self.make()
        self.start_match(auto)
        coins, coins_obs = real_observation(coins_path)
        self.assertEqual(coins_obs.screen, Screen.MATCHMAKING)
        auto.observe(coins, observation=coins_obs, now=1.0)
        self.assertIs(auto.phase, FarmPhase.MATCH)
        auto.observe(coins, observation=coins_obs, now=7.5)
        self.assertIs(auto.phase, FarmPhase.REWARD)
        self.assertIn("back_to_lobby", actions.calls)
        # The row stays open: the real result panel often follows the
        # reward sequence, and the old close here lost it.
        self.assertFalse(self.rows(auto))
        lobby, lobby_obs = real_observation(LOBBY_FRAME)
        auto.observe(lobby, observation=lobby_obs, now=8.5)
        self.assertIs(auto.phase, FarmPhase.LOBBY)
        rows = self.rows(auto)
        self.assertTrue(rows)
        self.assertFalse(rows[-1]["panel"])
        self.assertIn("reward", rows[-1]["reason"])
        self.assertTrue(any(event.get("event") == "reward_exit"
                            for event in auto.events))

    def test_the_real_daily_wins_capture_runs_the_close_sequence(self):
        if not os.path.exists(LOBBY_FRAME):
            self.skipTest("missing the real lobby frame")
        daily_path = os.path.join(REWARD, "daily-wins.png")
        if not os.path.exists(daily_path):
            self.skipTest("missing the real daily-wins capture")
        auto, actions = self.make()
        self.start_match(auto)
        daily, daily_obs = real_observation(daily_path)
        self.assertEqual(daily_obs.screen, Screen.OFFER)
        self.assertTrue(daily_obs.signals.get("daily_wins"))
        auto.observe(daily, observation=daily_obs, now=1.0)
        auto.observe(daily, observation=daily_obs, now=7.5)   # BACK
        auto.observe(daily, observation=daily_obs, now=10.5)  # centre
        auto.observe(daily, observation=daily_obs, now=13.5)  # continue
        auto.observe(daily, observation=daily_obs, now=16.0)  # BACK
        auto.observe(daily, observation=daily_obs, now=21.0)  # centre
        self.assertIs(auto.phase, FarmPhase.REWARD)
        self.assertIn("result_center", actions.calls)
        self.assertIn("continue_result", actions.calls)
        self.assertGreaterEqual(actions.calls.count("back_to_lobby"), 1)
        lobby, lobby_obs = real_observation(LOBBY_FRAME)
        auto.observe(lobby, observation=lobby_obs, now=22.0)
        self.assertIs(auto.phase, FarmPhase.LOBBY)

    def test_the_reward_timeout_has_a_reason_and_recovers(self):
        coins_path = os.path.join(REWARD, "coins-200.png")
        if not os.path.exists(coins_path):
            self.skipTest("missing the real coins capture")
        auto, _actions = self.make()
        self.start_match(auto)
        coins, coins_obs = real_observation(coins_path)
        auto.observe(coins, observation=coins_obs, now=1.0)
        auto.observe(coins, observation=coins_obs, now=7.5)
        self.assertIs(auto.phase, FarmPhase.REWARD)
        auto.observe(coins, observation=coins_obs, now=13.0)
        auto.observe(coins, observation=coins_obs, now=17.0)
        auto.observe(coins, observation=coins_obs, now=24.0)
        self.assertIs(auto.phase, FarmPhase.RECOVER)
        stuck = [event for event in auto.events
                 if event.get("event") == "reward_stuck"]
        self.assertTrue(stuck)
        self.assertEqual(stuck[-1]["screen"], "matchmaking")

    def test_a_lobby_and_a_live_match_are_not_rewards(self):
        if not os.path.exists(LOBBY_FRAME):
            self.skipTest("missing the real lobby frame")
        auto, _actions = self.make()
        self.start_match(auto)
        lobby, lobby_obs = real_observation(LOBBY_FRAME)
        auto.observe(lobby, observation=lobby_obs, now=1.0)
        # The blind grace holds a lobby label as MATCH; it must never be a
        # reward, and after the grace it is a normal lobby.
        self.assertNotEqual(auto.phase, FarmPhase.REWARD)
        auto.observe(lobby, observation=lobby_obs, now=25.0)
        self.assertIs(auto.phase, FarmPhase.LOBBY)
        auto2, _actions2 = self.make()
        match = cv2.imread(MATCH_FRAME)
        auto2.observe(match, observation=observation(Screen.MATCH, True),
                      now=0.0)
        auto2.observe(match, observation=observation(Screen.MATCH, True),
                      now=30.0)
        self.assertIs(auto2.phase, FarmPhase.MATCH)
        self.assertEqual(auto2.state, CycleState.IN_MATCH)


if __name__ == "__main__":
    unittest.main()
