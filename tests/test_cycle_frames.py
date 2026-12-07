"""The cycle on synthetic frames: result -> lobby -> requeue, and its limits.

`test_fullauto` exercises the transition logic with `ScreenObservation`s.
These tests feed pixels through the real `ScreenVision`, so a change in the
screen reader that breaks the cycle is caught here, not only in a live run.
No emulator, no game and no input: the actions are recorded by `FakeActions`.
"""
import unittest

import numpy as np

from tests.test_fullauto import FakeActions, lobby_frame, result_frame
from tests.test_screenvision import drawn_frame
from vanta.core.fullauto import (
    CyclePolicy,
    CycleState,
    FullAuto,
)


class FrameCycleTest(unittest.TestCase):
    def make(self, policy=None):
        actions = FakeActions()
        auto = FullAuto(actions, brawlers=("bull",),
                        policy=policy or CyclePolicy(), clock=lambda: 0.0)
        return auto, actions

    def test_result_lobby_requeue_runs_on_frames(self):
        auto, actions = self.make()
        match, result, lobby = (drawn_frame(640, 360), result_frame(),
                                lobby_frame())
        self.assertEqual(auto.observe(match, now=0.0), CycleState.IN_MATCH)
        self.assertEqual(auto.observe(result, now=1.0), CycleState.RESULT)
        self.assertIn("continue_result", actions.calls)
        self.assertEqual(auto.observe(lobby, now=2.0), CycleState.REQUEUE)
        self.assertEqual(actions.calls, ["continue_result", "requeue"])
        self.assertIsNone(auto.stop_reason)

        states = [event for event in auto.events
                  if event["event"] == "state"]
        self.assertEqual(states[-2]["state"], "result")
        self.assertEqual(states[-2]["reason"], "result panel")
        self.assertEqual(states[-1]["state"], "requeue")
        self.assertEqual(states[-1]["reason"], "result went to the lobby")

    def test_a_result_that_never_changes_times_out_with_its_reason(self):
        policy = CyclePolicy(result_timeout=2.0, stuck_timeout=2.0,
                             max_recoveries=1)
        auto, _actions = self.make(policy)
        auto.observe(drawn_frame(640, 360), now=0.0)
        auto.observe(result_frame(), now=1.0)
        self.assertEqual(auto.state, CycleState.RESULT)
        self.assertEqual(auto.observe(result_frame(), now=4.0),
                         CycleState.STUCK)
        recovery = [event for event in auto.events
                    if event["event"] == "recovery"][-1]
        self.assertIn("result exceeded 2s", recovery["reason"])
        self.assertEqual(auto.observe(result_frame(), now=7.0),
                         CycleState.ERROR)
        self.assertTrue(auto.done)
        self.assertIn("stuck", auto.stop_reason)

    def test_an_unexpected_lobby_inside_a_match_sends_no_input(self):
        auto, actions = self.make()
        auto.observe(drawn_frame(640, 360), now=0.0)
        before = list(actions.calls)
        for now in (1.0, 2.0, 3.0):
            self.assertEqual(auto.observe(lobby_frame(), now=now),
                             CycleState.IN_MATCH)
        self.assertEqual(actions.calls, before,
                         "a stale lobby frame must not tap the menu")

        # Only after the full grace does it recover, and the forced-lobby
        # path must not requeue from a match it never left.
        self.assertEqual(auto.observe(lobby_frame(), now=13.0),
                         CycleState.STUCK)
        self.assertNotIn("requeue", actions.calls)

    def test_a_lobby_that_never_progresses_stops_instead_of_hanging(self):
        policy = CyclePolicy(lobby_timeout=2.0, stuck_timeout=2.0,
                             recover_retry=1.0, max_recoveries=1)
        auto, actions = self.make(policy)
        auto.observe(lobby_frame(), now=0.0)
        self.assertEqual(auto.state, CycleState.LOBBY)
        now = 1.0
        while not auto.done and now < 50.0:
            auto.observe(lobby_frame(), now=now)
            now += 1.0
        self.assertTrue(auto.done, "the cycle must stop at its own deadline")
        self.assertTrue(auto.stop_reason)
        self.assertIn("play", actions.calls)

    def test_an_unknown_frame_never_produces_a_tap(self):
        auto, actions = self.make()
        auto.observe(lobby_frame(), now=0.0)
        before = list(actions.calls)
        layer = np.zeros((360, 640, 3), dtype=np.uint8)
        for now in (1.0, 2.0, 3.0):
            auto.observe(layer, now=now)
        self.assertEqual(actions.calls, before,
                         "no_match builds no tap")


if __name__ == "__main__":
    unittest.main()
