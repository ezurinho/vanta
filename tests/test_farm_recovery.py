"""The farm cycle's recovery branches: each one names its case and stops.

The owner asked for five real stalls - a stuck loading screen, a lobby that
never starts, a match that never ends, a result panel that never closes and a
disconnect - plus the existing unknown-screen path.  Every branch must say
what it tried, keep a retry count and stop the run cleanly when the count is
gone; none may sit in a loop that never advances.

These tests feed chosen `ScreenObservation`s through the real `FarmCycle`.
No emulator, no game and no input: `FakeActions` records each tap.
"""
import os
import unittest

import numpy as np

from tests.test_farm_cycle import FakeActions, FakeOCR, FakeVision
from vanta.core.farm import FarmCycle, FarmPhase, FarmPolicy
from vanta.core.fullauto import Screen, ScreenObservation, ScreenVision

FRAME = np.zeros((180, 320, 3), dtype=np.uint8)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATES = os.path.join(ROOT, "captures", "states")
REAL_DISCONNECT = os.path.join(
    STATES, "state-20261209-150207-047-disconnect.png")
REAL_LOADING = os.path.join(
    STATES, "state-20261209-150619-099-loading.png")


def observation(screen, *, outcome=None, score=None, confidence=1.0):
    """One frame's screen, with the lobby score a real template would give."""
    signals = {}
    if score is not None:
        signals["template_score"] = score
    if outcome is not None:
        signals["outcome"] = outcome
    return ScreenObservation(screen, confidence, screen == Screen.MATCH,
                             signals)


def recovery_policy(**fields):
    """The limits this tanda adds, set on the dataclass then overridden.

    Building by attribute keeps the behaviour tests runnable while the fields
    are still being declared; `test_policy_declares_the_recovery_limits`
    pins the declared defaults.
    """
    policy = FarmPolicy()
    for name, value in fields.items():
        setattr(policy, name, value)
    return policy


class RecoveryBase(unittest.TestCase):
    def make(self, **fields):
        self.tmp = __import__("tempfile").TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        actions = FakeActions()
        vision = FakeVision()
        cycle = FarmCycle(actions, brawlers=("hank",),
                          policy=recovery_policy(**fields),
                          vision=vision, root=self.tmp.name,
                          clock=lambda: 0.0, mode="Brawl Ball")
        cycle.ocr = FakeOCR()
        return cycle, actions, vision

    def feed(self, cycle, vision, screen, now, **fields):
        vision.next = observation(screen, **fields)
        return cycle.observe(FRAME, now=now)

    @staticmethod
    def of(cycle, name):
        return [event for event in cycle.events
                if event.get("event") == name]

    @staticmethod
    def phase_events(cycle):
        # A node change and a phase change are both `state` events, and
        # `_emit` adds `phase` to both.  Only the node event carries the
        # screen's `confidence`; the phase event never does.
        return [event for event in cycle.events
                if event.get("event") == "state" and "phase" in event
                and "confidence" not in event]

    def run_until_done(self, cycle, vision, screen, *, limit=15.0,
                       step=1.0, **fields):
        now = 0.0
        while not cycle.done and now <= limit:
            self.feed(cycle, vision, screen, now, **fields)
            now += step
        return now

    def assert_clean_stop(self, cycle, state):
        self.assertTrue(cycle.done, "the branch must stop the run")
        stops = self.of(cycle, "stop")
        self.assertTrue(stops, "a stop must say why")
        self.assertEqual(stops[-1]["failure_state"], state)
        self.assertTrue(cycle.stop_reason)
        self.assertEqual(cycle.phase.value, "error")


class RecoveryPolicyTest(unittest.TestCase):
    def test_policy_declares_the_recovery_limits(self):
        policy = FarmPolicy(
            loading_timeout=45.0, max_loading_restarts=1,
            max_lobby_retries=2, max_match_exits=2,
            max_panel_exits=3, max_disconnect_dismissals=5)
        self.assertEqual(policy.loading_timeout, 45.0)
        self.assertEqual(policy.max_loading_restarts, 1)
        self.assertEqual(policy.max_lobby_retries, 2)
        self.assertEqual(policy.max_match_exits, 2)
        self.assertEqual(policy.max_panel_exits, 3)
        self.assertEqual(policy.max_disconnect_dismissals, 5)


class RecoveryTest(RecoveryBase):
    def test_a_stuck_loading_screen_restarts_once_then_stops(self):
        cycle, actions, vision = self.make(
            loading_timeout=2.0, max_loading_restarts=1)
        for now in (0.0, 1.0):
            self.feed(cycle, vision, Screen.LOADING, now)
        self.assertFalse(cycle.done, "a short load is not a stall")

        for now in (3.0, 4.0, 5.0):
            self.feed(cycle, vision, Screen.LOADING, now)
            if cycle.done:
                break

        self.assertIn("restart_app", actions.calls)
        recover = self.of(cycle, "recover")
        self.assertTrue(recover)
        self.assertEqual(recover[0]["case"], "loading")
        self.assertEqual(recover[0]["attempt"], 1)
        self.assertEqual(recover[0]["limit"], 1)
        self.assertTrue(recover[0]["reason"])
        self.assertEqual(cycle.recovery_cases.get("loading"), 1)
        self.assert_clean_stop(cycle, "loading")
        self.assertIn("loading", cycle.stop_reason)

    def test_a_weak_lobby_stops_within_the_budget_and_never_restarts(self):
        # The 120 s probe from the audit: a lobby that never earns PLAY used
        # to restart the app every 24 s and never stop.
        cycle, actions, vision = self.make()
        now = 0.0
        while not cycle.done and now <= 120.0:
            self.feed(cycle, vision, Screen.LOBBY, now, score=0.55)
            now += 1.0
        self.assertTrue(cycle.done, "a weak lobby must stop, not restart")
        self.assert_clean_stop(cycle, "lobby")
        self.assertNotIn("restart_app", actions.calls)
        self.assertLessEqual(cycle.recovery_cases.get("lobby", 0), 2)

    def test_a_lobby_that_never_starts_backs_out_then_stops(self):
        cycle, actions, vision = self.make(
            lobby_timeout=2.0, max_lobby_retries=2, confirm_timeout=1.0)
        self.run_until_done(cycle, vision, Screen.LOBBY, score=0.60)

        recover = self.of(cycle, "recover")
        self.assertEqual([event["attempt"] for event in recover], [1, 2])
        self.assertEqual({event["case"] for event in recover}, {"lobby"})
        self.assertEqual({event["action"] for event in recover},
                         {"back_to_lobby"})
        self.assertEqual(cycle.recovery_cases.get("lobby"), 2)
        self.assertEqual(actions.calls.count("back_to_lobby"), 2)
        self.assert_clean_stop(cycle, "lobby")

    def test_a_match_that_never_ends_exits_then_stops(self):
        cycle, actions, vision = self.make(
            match_timeout=2.0, max_match_exits=2, confirm_timeout=1.0)
        self.feed(cycle, vision, Screen.MATCH, 0.0)
        self.assertIsNotNone(cycle.ledger.current,
                             "a match frame must open a row")
        self.run_until_done(cycle, vision, Screen.MATCH)

        recover = self.of(cycle, "recover")
        self.assertEqual([event["attempt"] for event in recover], [1, 2])
        self.assertEqual({event["case"] for event in recover}, {"match"})
        self.assertIsNone(cycle.ledger.current,
                          "the stop must close the open match row")
        self.assertEqual(cycle.ledger.rows[-1].failure_state, "match")
        self.assert_clean_stop(cycle, "match")

    def test_a_result_panel_that_never_closes_exits_then_stops(self):
        cycle, actions, vision = self.make(
            result_timeout=3.0, max_panel_exits=2, confirm_timeout=1.0,
            result_primary_delay=1.0, result_center_after=10.0,
            result_back_after=10.0, result_probe_frames=0)
        self.run_until_done(cycle, vision, Screen.RESULT, outcome="victory")

        recover = self.of(cycle, "recover")
        self.assertEqual([event["attempt"] for event in recover], [1, 2])
        self.assertEqual({event["case"] for event in recover}, {"panel"})
        self.assert_clean_stop(cycle, "panel")

    def test_disconnect_stops_after_the_dismissal_limit(self):
        cycle, actions, vision = self.make(
            max_disconnect_dismissals=2, confirm_timeout=1.0)
        self.run_until_done(cycle, vision, Screen.DISCONNECT, step=4.0)

        recover = self.of(cycle, "recover")
        self.assertEqual([event["attempt"] for event in recover], [1, 2])
        self.assertEqual({event["case"] for event in recover}, {"disconnect"})
        self.assertEqual(cycle.recovery_cases.get("disconnect"), 2)
        self.assertEqual(actions.calls.count("dismiss_dialog"), 2)
        self.assert_clean_stop(cycle, "disconnect")

    def test_one_doubtful_frame_does_not_spend_the_unknown_budget(self):
        cycle, actions, vision = self.make(
            unknown_grace=0.0, unknown_confirm_frames=3)
        for now in (0.0, 1.0):
            self.feed(cycle, vision, Screen.UNKNOWN, now)
        self.assertFalse(self.of(cycle, "recover"),
                         "two UNKNOWN frames are not proof")
        self.feed(cycle, vision, Screen.UNKNOWN, 2.0)
        self.assertTrue(self.of(cycle, "recover"))
        self.assertTrue(self.of(cycle, "recover")[-1].get("frames") >= 3)

    def test_an_unknown_lobby_spends_the_lobby_budget_not_the_unknown_one(self):
        # The live run stopped with "screen unknown for 25s" while its auto
        # state was lobby.  A menu re-render in the lobby is a lobby stall;
        # its own timeout and retry budget decide, not the unknown branch.
        cycle, actions, vision = self.make(
            lobby_timeout=2.0, max_lobby_retries=1, confirm_timeout=1.0)
        cycle.phase = FarmPhase.LOBBY
        cycle._phase_since = 0.0
        for now in (0.0, 1.0, 2.0, 3.0, 4.0):
            self.feed(cycle, vision, Screen.UNKNOWN, now)
            if cycle.done:
                break
        cases = {event["case"] for event in self.of(cycle, "recover")}
        self.assertNotIn("unknown", cases)
        self.assertIn("lobby", cases)

    def test_an_unknown_screen_still_stops_with_its_reason(self):
        cycle, actions, vision = self.make(
            unknown_grace=1.0, confirm_timeout=1.0)
        self.run_until_done(cycle, vision, Screen.UNKNOWN)

        recover = self.of(cycle, "recover")
        self.assertGreaterEqual(len(recover), 2)
        self.assertEqual({event["case"] for event in recover}, {"unknown"})
        # FakeActions records the method name; the named step lives on the
        # event.  Both BACK attempts share one method, so the event is what
        # proves the first step was `back_once` and not a retry of itself.
        self.assertEqual([event["action"] for event in recover],
                         ["back_once", "exit_to_lobby"])
        self.assertIn("back_to_lobby", actions.calls)
        self.assert_clean_stop(cycle, "unknown")


class RealFrameRecoveryTest(RecoveryBase):
    """The same branches over saved pixels, not a chosen observation."""

    def real(self, path):
        import cv2

        frame = cv2.imread(path)
        self.assertIsNotNone(frame, "missing capture %s" % path)
        return frame

    def test_the_real_disconnect_frame_hits_its_limit(self):
        if not os.path.exists(REAL_DISCONNECT):
            self.skipTest("missing the real capture")
        frame = self.real(REAL_DISCONNECT)
        cycle, actions, _vision = self.make(max_disconnect_dismissals=2)
        cycle.vision = ScreenVision()
        self.assertEqual(cycle.vision.read(frame).screen, Screen.DISCONNECT)
        for now in (0.0, 4.0, 8.0):
            cycle.observe(frame, now=now)
        self.assert_clean_stop(cycle, "disconnect")
        self.assertEqual(actions.calls.count("dismiss_dialog"), 2)

    def test_the_real_loading_frame_restarts_then_stops(self):
        if not os.path.exists(REAL_LOADING):
            self.skipTest("missing the real capture")
        frame = self.real(REAL_LOADING)
        cycle, actions, _vision = self.make(loading_timeout=1.0)
        cycle.vision = ScreenVision()
        self.assertEqual(cycle.vision.read(frame).screen, Screen.LOADING)
        for now in (0.0, 2.0, 4.0):
            cycle.observe(frame, now=now)
        self.assertIn("restart_app", actions.calls)
        self.assert_clean_stop(cycle, "loading")


class DisconnectPreemptionTest(RecoveryBase):
    def test_a_disconnect_cancels_a_pending_play_action(self):
        cycle, actions, vision = self.make()
        self.feed(cycle, vision, Screen.LOBBY, 0.0, score=0.95)
        self.assertIn("play", actions.calls,
                      "the strong lobby must tap PLAY first")
        self.feed(cycle, vision, Screen.DISCONNECT, 1.0)

        cancelled = self.of(cycle, "confirm_cancelled")
        self.assertEqual(cancelled[-1]["screen"], "disconnect")
        self.assertIn("dismiss_dialog", actions.calls)
        self.assertEqual(cycle.phase.value, "recover")


class NormalLoopTest(RecoveryBase):
    def test_one_clean_cycle_logs_one_reason_per_phase(self):
        cycle, actions, vision = self.make(confirm_timeout=3.0)
        for now, screen in enumerate((Screen.LOBBY, Screen.BRAWLER_SELECT,
                                      Screen.MATCH, Screen.RESULT,
                                      Screen.LOBBY)):
            self.feed(cycle, vision, screen, float(now),
                      score=0.95, outcome="victory")

        self.assertFalse(cycle.done)
        self.assertEqual(self.of(cycle, "recover"), [])
        phases = self.phase_events(cycle)
        chain = [(event["previous"], event["phase"]) for event in phases]
        self.assertEqual(chain, [("idle", "lobby"), ("lobby", "pick"),
                                 ("pick", "match"), ("match", "result"),
                                 ("result", "lobby")])
        for event in phases:
            self.assertTrue(event["reason"], "a transition must say why")


if __name__ == "__main__":
    unittest.main()
