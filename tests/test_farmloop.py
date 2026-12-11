"""The named farm loop: lobby -> pick -> match -> result -> requeue.

The cycle's phase events are the source of truth; the loop names the chain,
adds the requeue step out of the result panel and counts the recovery cases.
No emulator, no game and no input: `FakeVision` chooses the screens.
"""
import json
import os
import tempfile
import unittest

from tests.test_farm_cycle import FakeActions, FakeOCR, FakeVision, obs
from vanta.core.farm import FarmCycle, FarmPhase
from vanta.core.farmloop import FarmLoop
from vanta.core.fullauto import Screen, ScreenVision
from vanta.core.shadowfarm import ShadowActions

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATES = os.path.join(ROOT, "captures", "states")


class FakeCycle:
    """A cycle that only stores the events a test hands it."""

    def __init__(self):
        self.events = []
        self.pending = None
        self.frame_count = 0
        self.phase = FarmPhase.IDLE
        self.recoveries = 0
        self.recovery_cases = {}
        self.bad_frames = 0

    def observe(self, frame, now=None):
        # The real cycle appends its events during observe.  A queued event
        # lands the same way, so the loop's `before` slice sees it.
        if self.pending is not None:
            self.events.append(self.pending)
            self.pending = None
        return None

    def phase_event(self, previous, phase, reason, now=0.0):
        self.phase = FarmPhase(phase)
        self.pending = {"event": "state", "phase": phase,
                        "previous": previous, "reason": reason,
                        "frame": self.frame_count, "t": now}

    def node_event(self, screen, now=0.0):
        self.frame_count += 1
        self.pending = {"event": "state", "node": screen,
                        "previous": "lobby", "confidence": 0.9,
                        "reason": "ok", "frame": self.frame_count}

    def recover_event(self, case, now=0.0):
        self.recovery_cases[case] = self.recovery_cases.get(case, 0) + 1
        self.pending = {"event": "recover", "case": case,
                        "attempt": self.recovery_cases[case],
                        "limit": 2, "action": "back_to_lobby",
                        "reason": "stuck", "t": now}

    def stop_event(self, reason, now=0.0):
        self.phase = FarmPhase.ERROR
        self.pending = {"event": "stop", "reason": reason, "t": now}


class NamedLoopTest(unittest.TestCase):
    def make(self):
        cycle = FakeCycle()
        loop = FarmLoop(cycle)
        return cycle, loop

    def test_the_chain_names_result_and_requeue(self):
        cycle, loop = self.make()
        for previous, phase, reason in (
                ("idle", "lobby", "lobby screen"),
                ("lobby", "pick", "brawler grid"),
                ("pick", "match", "match screen"),
                ("match", "result", "result panel"),
                ("result", "lobby", "lobby screen")):
            cycle.phase_event(previous, phase, reason)
            loop.observe(None, now=0.0)

        self.assertEqual([record["to"] for record in loop.transitions],
                         ["lobby", "pick", "match", "result",
                          "requeue", "lobby"])
        self.assertEqual(loop.requeues, 1)
        self.assertEqual(loop.state, "lobby")
        self.assertFalse([record for record in loop.transitions
                          if not record["reason"]])

    def test_play_again_requeues_into_a_new_match(self):
        cycle, loop = self.make()
        cycle.phase_event("match", "result", "result panel")
        loop.observe(None, now=1.0)
        cycle.phase_event("result", "match", "match screen")
        loop.observe(None, now=2.0)

        self.assertEqual([record["to"] for record in loop.transitions],
                         ["result", "requeue", "match"])
        self.assertEqual(loop.requeues, 1)
        self.assertEqual(loop.summary()["matches"], 1)

    def test_a_node_change_is_not_a_loop_transition(self):
        cycle, loop = self.make()
        cycle.node_event("lobby")
        loop.observe(None, now=0.0)
        self.assertEqual(loop.transitions, [])

    def test_recovery_events_are_counted_and_stop_ends_the_loop(self):
        cycle, loop = self.make()
        cycle.phase_event("idle", "lobby", "lobby screen")
        loop.observe(None, now=0.0)
        cycle.recover_event("lobby", now=1.0)
        loop.observe(None, now=1.0)
        cycle.recover_event("lobby", now=2.0)
        loop.observe(None, now=2.0)
        cycle.stop_event("farm: lobby did not recover", now=3.0)
        loop.observe(None, now=3.0)

        self.assertEqual(loop.recovery, {"lobby": 2})
        self.assertEqual(loop.state, "stopped")
        self.assertEqual(loop.stop_reason, "farm: lobby did not recover")
        self.assertEqual(loop.transitions[-1]["to"], "stopped")

    def test_the_transition_log_writes_one_line_per_change(self):
        cycle, loop = self.make()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "transitions.jsonl")
            loop = FarmLoop(cycle, log_path=path)
            cycle.phase_event("idle", "lobby", "lobby screen")
            loop.observe(None, now=0.0)
            cycle.phase_event("lobby", "pick", "brawler grid")
            loop.observe(None, now=1.0)
            loop.close()
            with open(path, encoding="utf-8") as handle:
                lines = [json.loads(line) for line in handle]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["from"], "idle")
        self.assertEqual(lines[1]["to"], "pick")
        self.assertTrue(all(line["reason"] for line in lines))


class RealCycleLoopTest(unittest.TestCase):
    def test_a_clean_run_names_every_step_once(self):
        with tempfile.TemporaryDirectory() as folder:
            actions = FakeActions()
            vision = FakeVision()
            cycle = FarmCycle(actions, brawlers=("hank",), vision=vision,
                              root=folder, clock=lambda: 0.0,
                              mode="Brawl Ball")
            cycle.ocr = FakeOCR()
            loop = FarmLoop(cycle)

            for now, screen in enumerate((Screen.LOBBY, Screen.BRAWLER_SELECT,
                                          Screen.MATCH, Screen.RESULT,
                                          Screen.LOBBY)):
                vision.next = obs(screen, "victory",
                                  signals={"template_score": 0.95})
                loop.observe(object(), now=float(now))

            self.assertEqual([record["to"] for record in loop.transitions],
                             ["lobby", "pick", "match", "result",
                              "requeue", "lobby"])
            self.assertEqual(loop.state, "lobby")
            self.assertIsNone(loop.stop_reason)
            self.assertEqual(loop.recovery, {})
            self.assertEqual(loop.requeues, 1)


class RealFrameLoopTest(unittest.TestCase):
    def test_the_real_result_then_lobby_names_the_requeue(self):
        if not os.path.exists(os.path.join(STATES, "state-20261209-150436-078-result.png")):
            self.skipTest("missing the real result frame")
        import cv2

        result = cv2.imread(os.path.join(
            STATES, "state-20261209-150436-078-result.png"))
        lobby = cv2.imread(os.path.join(
            STATES, "state-20261209-150953-003-lobby.png"))
        self.assertIsNotNone(result)
        self.assertIsNotNone(lobby)
        with tempfile.TemporaryDirectory() as folder:
            cycle = FarmCycle(ShadowActions(), brawlers=("bull",),
                              vision=ScreenVision(), root=folder,
                              clock=lambda: 0.0, mode="Brawl Ball")
            cycle.ocr = FakeOCR()
            loop = FarmLoop(cycle)
            loop.observe(result, now=0.0)
            loop.observe(lobby, now=1.0)

        self.assertEqual([record["to"] for record in loop.transitions],
                         ["result", "requeue", "lobby"])
        self.assertEqual(loop.requeues, 1)
        self.assertEqual(loop.state, "lobby")


if __name__ == "__main__":
    unittest.main()
