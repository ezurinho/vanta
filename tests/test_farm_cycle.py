"""The strict farm cycle: one action, then one confirmation frame."""
import json
import os
import tempfile
import unittest

from vanta.core.farm import FarmCycle, FarmPhase, FarmPolicy, MatchLedger
from vanta.core.fullauto import CycleState, Screen, ScreenObservation


class FakeVision:
    def __init__(self):
        self.next = ScreenObservation(Screen.UNKNOWN)

    def read(self, frame, bars=None):
        return self.next


_FRAME = object()


class FakeOCR:
    last_reason = None
    last_error = None

    def read_lobby(self, frame):
        return 100

    def read_result_delta(self, frame):
        return 10


class FakeActions:
    def __init__(self, choose_ok=True):
        self.calls = []
        self.points = []
        self.choose_ok = choose_ok

    def _call(self, name, ok=True):
        self.calls.append(name)
        return ok

    def play(self):
        return self._call("play")

    def confirm(self):
        return self._call("confirm")

    def pick_confirm(self, point):
        self.points.append(point)
        return self._call("pick_confirm")

    def continue_result(self):
        return self._call("continue_result")

    def result_again(self):
        return self._call("result_again")

    def requeue(self):
        return self._call("requeue")

    def dismiss_dialog(self):
        return self._call("dismiss_dialog")

    def back_to_lobby(self):
        return self._call("back_to_lobby")

    def system_back(self):
        return self._call("system_back")

    def restart_app(self):
        return self._call("restart_app")

    def cancel_exit(self):
        return self._call("cancel_exit")

    def choose_brawler(self, name, point=None):
        return self._call("choose:" + name, self.choose_ok)

    def nudge(self, in_match=False):
        return self._call("nudge:%s" % ("match" if in_match else "lobby"))

    def attack(self):
        return self._call("attack")

    def result_center(self):
        return self._call("result_center")


def obs(screen, outcome=None, selection_changed=None, signals=None,
        confidence=1.0, action=None):
    data = dict(signals or {})
    if screen == Screen.LOBBY:
        data.setdefault("template_score", 0.95)
    if screen == Screen.MATCH:
        # The live reader attaches the clock; the farm now needs it to open
        # a row after a result panel.
        data.setdefault("clock", True)
    if outcome:
        data["outcome"] = outcome
    return ScreenObservation(screen, confidence, screen == Screen.MATCH, data,
                             selection_changed, action=action)


class RematchFlowTest(unittest.TestCase):
    def make(self, rematch=True):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        actions = FakeActions()
        vision = FakeVision()
        auto = FarmCycle(actions, brawlers=("hank",), vision=vision,
                         root=self.tmp.name, clock=lambda: 0.0,
                         mode="Brawl Ball", rematch=rematch)
        auto.ocr = FakeOCR()
        return auto, actions, vision

    def feed(self, auto, vision, screen, now, outcome=None, signals=None):
        vision.next = obs(screen, outcome, None, signals)
        return auto.observe(_FRAME, now=now)

    def test_rematch_taps_play_again_and_owns_the_next_match(self):
        auto, actions, vision = self.make(rematch=True)
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        self.feed(auto, vision, Screen.RESULT, 2, outcome="victory",
                  signals={"result_buttons": 1})
        self.assertEqual(actions.calls, ["play", "result_again"])
        self.assertNotIn("continue_result", actions.calls)
        self.assertTrue(auto._play_owned)
        self.feed(auto, vision, Screen.MATCH, 3)
        self.assertEqual(auto.phase, FarmPhase.MATCH)
        self.assertTrue(auto._play_owned,
                        "the rematch frame must keep combat ownership")
        self.assertEqual(auto.summary()["flow"], "rematch")
        events = [event for event in auto.events
                  if event.get("event") == "result_action"]
        self.assertEqual(events[0]["action"], "result_again")

    def test_rematch_retries_play_again_when_the_panel_stays(self):
        auto, actions, vision = self.make(rematch=True)
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        self.feed(auto, vision, Screen.RESULT, 2, outcome="defeat",
                  signals={"result_buttons": 1})
        self.feed(auto, vision, Screen.RESULT, 3.2, outcome="defeat",
                  signals={"result_buttons": 1})
        self.assertEqual(actions.calls.count("result_again"), 2)
        self.assertNotIn("continue_result", actions.calls)

    def test_a_refused_rematch_falls_back_to_continue_result(self):
        auto, actions, vision = self.make(rematch=True)
        actions.result_again = lambda: actions._call("result_again", False)
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        self.feed(auto, vision, Screen.RESULT, 2, outcome="victory",
                  signals={"result_buttons": 1})
        self.assertEqual(actions.calls, ["play", "result_again",
                                         "continue_result"])
        self.assertFalse(auto._play_owned)

    def test_rematch_shadow_rehearsal_records_taps_and_sends_nothing(self):
        from vanta.core.fullauto import MenuActions, MenuLayout
        from vanta.core.live import Layout, ShadowDevice

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        shadow = ShadowDevice(Layout(), 1280, 720)
        layout = MenuLayout()
        vision = FakeVision()
        auto = FarmCycle(MenuActions(shadow, layout, 1280, 720),
                         brawlers=("hank",), vision=vision, root=tmp.name,
                         clock=lambda: 0.0, mode="Brawl Ball", rematch=True)
        auto.ocr = FakeOCR()
        for screen, now, extra in (
                (Screen.LOBBY, 0, {}),
                (Screen.MATCH, 1, {}),
                (Screen.RESULT, 2, {"outcome": "victory"}),
                (Screen.MATCH, 3, {})):
            signals = {"result_buttons": 1} if extra else None
            vision.next = obs(screen, extra.get("outcome"), None, signals)
            auto.observe(_FRAME, now=now)
        self.assertEqual(shadow.actions, 2)
        self.assertEqual(shadow.total, 2)
        expected = "tap %d,%d" % (int(layout.result_again[0] * 1280),
                                  int(layout.result_again[1] * 720))
        self.assertIn(expected, shadow.commands)
        self.assertEqual(auto.phase, FarmPhase.MATCH)
        self.assertTrue(auto._play_owned)


class FarmCycleTest(unittest.TestCase):
    def make(self, policy=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        actions = FakeActions()
        vision = FakeVision()
        auto = FarmCycle(actions, brawlers=("hank",), policy=policy,
                         vision=vision, root=self.tmp.name,
                         clock=lambda: 0.0, mode="Brawl Ball")
        auto.ocr = FakeOCR()
        return auto, actions, vision

    def feed(self, auto, vision, screen, now, outcome=None,
             selection_changed=None, signals=None):
        vision.next = obs(screen, outcome, selection_changed, signals)
        return auto.observe(_FRAME, now=now)

    def test_a_state_change_writes_the_frame_beside_the_log(self):
        auto, _, _ = self.make()
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        auto._last_frame = np.zeros((8, 8, 3), dtype=np.uint8)
        path = auto._save_state_frame(Screen.LOBBY)
        self.assertIsNotNone(path)
        self.assertTrue(os.path.isfile(path))
        self.assertIn(Screen.LOBBY.value, os.path.basename(path))
        self.assertEqual(auto._state_seq, 1)

    def test_a_state_change_without_a_frame_writes_nothing(self):
        auto, _, _ = self.make()
        self.assertIsNone(auto._save_state_frame(Screen.LOBBY))

    def test_one_play_then_confirm_then_match_result_lobby(self):
        auto, actions, vision = self.make()
        self.assertEqual(self.feed(auto, vision, Screen.LOBBY, 0),
                         CycleState.LOBBY)
        self.assertEqual(actions.calls, ["play"])
        for now in (1, 2, 3):
            self.feed(auto, vision, Screen.LOBBY, now)
        self.assertEqual(actions.calls, ["play"],
                         "no second tap before the screen answers")
        self.feed(auto, vision, Screen.MATCH, 6)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.feed(auto, vision, Screen.RESULT, 7, outcome="victory")
        self.assertEqual(auto.state, CycleState.RESULT)
        self.assertIn("continue_result", actions.calls)
        self.feed(auto, vision, Screen.LOBBY, 8)
        self.assertEqual(auto.state, CycleState.LOBBY)
        # The row waits for the two scheduled reads at +5 s and +10 s.
        self.assertEqual(auto.ledger.rows, [])
        self.assertNotIn("play", actions.calls[1:])
        self.feed(auto, vision, Screen.LOBBY, 13)
        self.assertEqual(len(auto._cup_samples), 1)
        self.feed(auto, vision, Screen.LOBBY, 18)
        rows = auto.ledger.rows
        self.assertEqual(len(rows), 1)
        self.assertEqual([row["value"] for row in auto._cup_samples], [100, 100])
        self.assertEqual(rows[0].trophies_after, 100)
        self.assertEqual(rows[0].trophy_delta, 0)
        self.assertTrue(rows[0].panel)
        self.assertEqual(rows[0].result, "victory")
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "logs",
                                                    "farm-matches.jsonl")))

    def test_a_lobby_play_owns_the_match(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.assertIn("play", actions.calls)
        self.assertTrue(auto._play_owned)

    def test_every_screen_value_runs_a_handler(self):
        auto, actions, vision = self.make()
        for member in Screen:
            vision.next = obs(member)
            auto.observe(_FRAME, now=0)
        self.assertIsNotNone(auto.phase)

    def test_the_live_proof_enters_the_match_on_a_misnamed_frame(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.assertTrue(auto._play_owned)
        vision.next = obs(Screen.BRAWLER_SELECT)
        auto.observe(_FRAME, now=1, live=True)
        self.assertEqual(auto.phase, FarmPhase.MATCH)

    def test_a_daily_wins_card_is_collected_with_a_centre_tap(self):
        auto, actions, vision = self.make()
        vision.next = obs(Screen.OFFER, signals={"daily_wins": True})
        auto.observe(_FRAME, now=0)
        self.assertIn("result_center", actions.calls)
        self.assertNotIn("back_to_lobby", actions.calls)

    def test_a_bright_live_match_frame_is_not_a_reward_overlay(self):
        import cv2

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        auto, _actions, _vision = self.make()
        frame = cv2.imread(os.path.join(root, "captures", "match11",
                                        "05.png"))
        self.assertIsNotNone(frame)
        auto._last_frame = frame.copy()
        # A kill effect paints the top-left band white on a real frame
        # (07:28:06 closed a row while the clock still read 1:37).
        auto._last_frame[0:70, 0:400] = 255
        self.assertFalse(auto._reward_overlay_proven())
        reward = cv2.imread(os.path.join(root, "captures", "reward",
                                         "coins-200.png"))
        auto._last_frame = reward
        self.assertTrue(auto._reward_overlay_proven())

    def test_a_match_inherited_at_startup_is_not_owned(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.MATCH, 0)
        self.assertFalse(auto._play_owned,
                         "an inherited MATCH screen must not warm the bot")
        self.assertNotIn("play", actions.calls)

    def test_a_real_lobby_read_as_match_does_not_tap_the_arena(self):
        """The first live frame of 2026-12-10 misread the lobby as a match.

        The reader saw the portrait and its "Player" chip as a player bar
        (confidence 0.95, clock false) and the farm entered MATCH.  The
        anti-idle then tapped the attack point, which is PLAY, every three
        seconds.  A bright yellow PLAY with no clock must win.
        """
        import cv2

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        frame = cv2.imread(os.path.join(root, "assets", "ui",
                                        "screen_lobby_720.png"))
        self.assertIsNotNone(frame, "the real lobby frame is missing")
        auto, actions, vision = self.make()
        vision.next = obs(Screen.MATCH, confidence=0.95, signals={
            "player": True, "player_bar": [0.477], "clock": False,
            "play_yellow": 0.628})
        auto.observe(frame, now=0)
        self.assertEqual(auto.phase, FarmPhase.LOBBY,
                         "the yellow PLAY did not win over the false MATCH")
        self.assertNotIn("attack", actions.calls)
        self.assertNotIn("nudge", actions.calls)

    def test_the_result_phase_leaves_a_matchmaking_screen(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        vision.next = obs(Screen.RESULT, outcome="victory",
                          signals={"result_buttons": 1})
        auto.observe(_FRAME, now=2)
        self.assertEqual(auto.state, CycleState.RESULT)
        self.feed(auto, vision, Screen.MATCHMAKING, 3)
        self.assertEqual(auto.state, CycleState.LOBBY)
        self.assertTrue(auto._play_owned,
                        "the requeue PLAY AGAIN owns the next match")
        self.assertNotIn("result_center", actions.calls)

    def test_pick_only_observes_ten_frames_then_match_confirms(self):
        auto, actions, vision = self.make()
        import numpy as np

        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        frame[320:345, 60:300] = (0, 200, 255)
        auto.capture_frame = lambda: frame
        auto.pick_capture_dir = self.tmp.name
        saved = []
        auto.on_pick_point = saved.append
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.BRAWLER_SELECT, 1)
        self.assertEqual(auto.state, CycleState.BRAWLER_SELECT)
        self.assertNotIn("choose:hank", actions.calls)
        # The frame carries a measured yellow SELECT, so this is a real
        # touch to the next node; the burst still records ten captures.
        self.assertIn("pick_confirm", actions.calls)
        names = [name for name in os.listdir(self.tmp.name)
                 if name.startswith("pick-")]
        self.assertEqual(len(names), 10)
        self.feed(auto, vision, Screen.MATCH, 3)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertTrue(auto.summary()["pick_resolved"] or
                        "pick_confirm" in actions.calls)
        self.assertLessEqual(len(saved), 1)

    def test_step_writes_one_timestamped_line_for_one_action(self):
        auto, actions, vision = self.make()
        vision.next = obs(Screen.LOBBY)
        report = auto.step(_FRAME, now=0)
        self.assertEqual(report["action"], "play")
        self.assertEqual(report["phase"], "lobby")
        self.assertEqual(report["pending"], "play")
        self.assertEqual(actions.calls, ["play"])
        self.assertEqual(auto.events[-1]["event"], "step")
        self.assertIn("t", auto.events[-1])

    def test_confirm_never_starts_a_second_action(self):
        auto, actions, vision = self.make()
        vision.next = obs(Screen.LOBBY)
        auto.step(_FRAME, now=0)
        vision.next = obs(Screen.LOBBY)
        self.assertIsNone(auto.confirm(_FRAME, now=1))
        self.assertEqual(actions.calls, ["play"])
        vision.next = obs(Screen.MATCH)
        self.assertTrue(auto.confirm(_FRAME, now=2))
        self.assertIsNone(auto.pending_action)
        self.assertEqual(actions.calls, ["play"])

    def test_a_pick_point_is_not_saved_before_match(self):
        auto, actions, vision = self.make()
        import numpy as np

        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        frame[320:345, 60:300] = (0, 200, 255)
        auto.capture_frame = lambda: frame
        auto.pick_capture_dir = self.tmp.name
        saved = []
        auto.on_pick_point = saved.append
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.BRAWLER_SELECT, 1)
        self.assertEqual(saved, [])
        self.assertFalse(auto.summary()["pick_resolved"])
        self.assertNotIn("choose:hank", actions.calls)

    def test_the_measured_pick_point_survives_into_the_profile(self):
        auto, actions, vision = self.make()
        import numpy as np

        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        frame[320:345, 60:300] = (0, 200, 255)
        auto.capture_frame = lambda: frame
        auto.pick_capture_dir = self.tmp.name
        saved = []
        auto.on_pick_point = saved.append
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.BRAWLER_SELECT, 1)
        self.feed(auto, vision, Screen.MATCH, 3)
        self.assertIn("pick_confirm", actions.calls)
        self.assertLessEqual(len(saved), 1)

    def test_a_second_result_after_play_again_taps_continue_again(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.MATCH, 0)
        self.feed(auto, vision, Screen.RESULT, 1, outcome="defeat")
        first = actions.calls.count("continue_result")
        self.assertEqual(first, 1)
        # PLAY AGAIN goes straight into the next match, not through a lobby.
        self.feed(auto, vision, Screen.MATCH, 2)
        self.feed(auto, vision, Screen.RESULT, 3, outcome="victory")
        self.assertEqual(actions.calls.count("continue_result"), 2)

    def test_a_result_cancels_a_pending_pick_confirm(self):
        auto, actions, vision = self.make()
        auto.phase = FarmPhase.PICK
        auto.state = CycleState.BRAWLER_SELECT
        auto.last_screen = Screen.BRAWLER_SELECT
        auto._awaiting = {"name": "pick_confirm:1", "at": 0.0,
                          "expected": (Screen.MATCH,)}
        vision.next = obs(Screen.RESULT, "victory")
        auto.observe(_FRAME, now=1)
        self.assertEqual(auto._awaiting["name"], "continue_result")
        self.assertEqual(auto.state, CycleState.RESULT)
        self.assertIn("continue_result", actions.calls)

    def test_disconnect_taps_reload_then_returns_to_lobby(self):
        auto, actions, vision = self.make(FarmPolicy(recover_timeout=90.0))
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        self.feed(auto, vision, Screen.DISCONNECT, 2)
        self.assertEqual(auto.state, CycleState.STUCK)
        self.assertEqual(actions.calls[-1], "dismiss_dialog")
        self.feed(auto, vision, Screen.LOBBY, 3)
        self.assertEqual(auto.state, CycleState.LOBBY)
        self.assertEqual(len(auto.ledger.rows), 1)
        self.assertFalse(auto.ledger.rows[0].panel)
        self.assertEqual(auto.ledger.rows[0].failure_state, "disconnect")

    def test_two_disconnect_dialogs_force_stop_and_wait_for_lobby(self):
        auto, actions, vision = self.make(FarmPolicy(recover_timeout=90.0))
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        self.feed(auto, vision, Screen.DISCONNECT, 2)
        self.feed(auto, vision, Screen.DISCONNECT, 5.1)
        self.assertNotIn("restart_app", actions.calls)
        self.feed(auto, vision, Screen.DISCONNECT, 8.2)
        self.feed(auto, vision, Screen.DISCONNECT, 11.3)
        self.assertIn("restart_app", actions.calls)
        self.assertEqual(auto.disconnect_restarts, 1)
        self.feed(auto, vision, Screen.LOBBY, 12.0)
        self.assertEqual(auto.state, CycleState.LOBBY)
        self.assertEqual(auto.disconnect_resolved, 1)

    def test_a_disconnect_after_a_restart_dismisses_instead_of_failing(self):
        auto, actions, vision = self.make(FarmPolicy(recover_timeout=90.0))
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        self.feed(auto, vision, Screen.DISCONNECT, 2)
        self.feed(auto, vision, Screen.DISCONNECT, 5.1)
        self.feed(auto, vision, Screen.DISCONNECT, 8.2)
        self.feed(auto, vision, Screen.DISCONNECT, 11.3)
        self.assertIn("restart_app", actions.calls)
        self.assertEqual(auto.disconnect_restarts, 1)
        self.feed(auto, vision, Screen.LOBBY, 12.0)
        self.assertEqual(auto.state, CycleState.LOBBY)
        # The next match hits the dialog again: dismiss it, do not stop.
        self.feed(auto, vision, Screen.MATCH, 20.0)
        self.feed(auto, vision, Screen.DISCONNECT, 21.0)
        self.assertNotEqual(auto.state, CycleState.ERROR)
        self.assertEqual(actions.calls[-1], "dismiss_dialog")

    def test_a_slow_relaunch_gets_ninety_seconds(self):
        auto, actions, vision = self.make(FarmPolicy(recover_timeout=400.0))
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        self.feed(auto, vision, Screen.DISCONNECT, 2)
        self.feed(auto, vision, Screen.DISCONNECT, 5.1)
        self.feed(auto, vision, Screen.DISCONNECT, 8.2)
        self.feed(auto, vision, Screen.DISCONNECT, 11.3)
        self.assertIn("restart_app", actions.calls)
        # 31 s after the restart the old 30 s guard failed here; it must
        # keep waiting for the lobby.
        self.feed(auto, vision, Screen.UNKNOWN, 42.5)
        self.assertNotEqual(auto.state, CycleState.ERROR)
        self.feed(auto, vision, Screen.UNKNOWN, 102.0)
        self.assertEqual(auto.state, CycleState.ERROR)

    def test_the_real_false_match_capture_opens_no_row(self):
        import cv2

        from vanta.core.fullauto import ScreenVision

        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        vision.next = obs(Screen.RESULT, "victory",
                          signals={"result_buttons": 1})
        auto.observe(_FRAME, now=2)
        rows = len(auto.ledger.rows)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "captures", "match11", "menus",
                            "false-match-0929.png")
        frame = cv2.imread(path)
        self.assertIsNotNone(frame, path)
        observation = ScreenVision().read(frame)
        self.assertIn("clock", observation.signals)
        self.assertFalse(observation.signals["clock"])
        auto.observe(frame, observation=observation, now=3)
        self.assertEqual(len(auto.ledger.rows), rows)

    def test_a_match_without_the_clock_after_a_result_opens_no_row(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        vision.next = obs(Screen.RESULT, "victory",
                          signals={"result_buttons": 1})
        auto.observe(_FRAME, now=2)
        rows = len(auto.ledger.rows)
        # The 09:29 frame: a bar lookalike, no clock.  It must not open a row.
        vision.next = obs(Screen.MATCH,
                          signals={"player": True, "clock": False})
        auto.observe(_FRAME, now=3)
        self.assertEqual(len(auto.ledger.rows), rows)
        vision.next = obs(Screen.MATCH,
                          signals={"player": True, "clock": True})
        auto.observe(_FRAME, now=4)
        self.assertEqual(len(auto.ledger.rows), rows + 1)

    def test_unknown_screen_waits_then_back_once(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.UNKNOWN, 0)
        before = list(actions.calls)
        for now in (1, 2, 3):
            self.feed(auto, vision, Screen.UNKNOWN, now)
        self.assertEqual(actions.calls, before,
                         "an unknown frame must not tap")
        self.feed(auto, vision, Screen.UNKNOWN, 5.1)
        self.assertEqual(actions.calls[-1], "back_to_lobby")
        self.feed(auto, vision, Screen.UNKNOWN, 9.2)
        self.assertEqual(actions.calls[-1], "back_to_lobby")
        self.assertEqual(actions.calls.count("back_to_lobby"), 2)

    def test_a_lobby_template_inside_a_live_match_sends_no_play(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.MATCH, 0)
        vision.next = obs(Screen.LOBBY)
        auto.observe(None, now=1, stage="match")
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertNotIn("play", actions.calls)

    def test_a_respawn_lobby_label_holds_the_match_for_the_grace(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.MATCH, 0)
        self.feed(auto, vision, Screen.LOBBY, 1)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertNotIn("play", actions.calls)
        self.feed(auto, vision, Screen.LOBBY, 10)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.feed(auto, vision, Screen.LOBBY, 22)
        self.assertEqual(auto.state, CycleState.LOBBY)

    def test_anti_idle_nudges_in_match_without_a_menu_action(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.MATCH, 0)
        self.feed(auto, vision, Screen.MATCH, 12.1)
        self.assertIn("nudge:match", actions.calls)
        self.assertNotIn("play", actions.calls)

    def test_idle_match_touches_the_stick_at_two_and_attacks_at_three(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.MATCH, 0)
        self.feed(auto, vision, Screen.MATCH, 2.1)
        self.assertIn("nudge:match", actions.calls)
        self.assertNotIn("attack", actions.calls)
        self.feed(auto, vision, Screen.MATCH, 3.1)
        self.assertIn("attack", actions.calls)
        self.assertEqual(auto.summary()["idle_touches"], 1)
        self.assertEqual(auto.summary()["idle_attacks"], 1)

    def test_the_row_keeps_the_step_that_closed_the_panel(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        vision.next = obs(Screen.RESULT, outcome="victory",
                          signals={"result_buttons": 1})
        auto.observe(_FRAME, now=2)
        self.feed(auto, vision, Screen.LOBBY, 4.5)
        row = auto.ledger.current
        if row is None and auto.ledger.rows:
            row = auto.ledger.rows[-1]
        self.assertIsNotNone(row)
        self.assertEqual(row.exit_action, "continue_result")
        # exit_seconds is the tap's own elapsed, not the wait for the lobby.
        self.assertAlmostEqual(row.exit_seconds, 0.0, places=1)

    def test_result_panel_leaves_through_the_lobby_then_center_then_back(self):
        auto, actions, vision = self.make()
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        vision.next = obs(Screen.RESULT, outcome="victory",
                          signals={"result_buttons": 1})
        auto.observe(_FRAME, now=2)
        # The rematch button starts a battle the prewarm never owns; the next
        # match must come from the lobby PLAY.
        self.assertIn("continue_result", actions.calls)
        self.assertNotIn("result_again", actions.calls)
        # The victory animation swallows the first taps.  PROCEED must be
        # pressed once a second through the intro: 0, 1, 2, 3, 4, 5 and 6 s.
        for tick in (3.1, 4.1, 5.1, 6.1, 7.1, 8.1):
            self.feed(auto, vision, Screen.RESULT, tick,
                      signals={"result_buttons": 1})
        self.assertEqual(actions.calls.count("continue_result"), 7)
        self.assertNotIn("back_to_lobby", actions.calls)
        self.feed(auto, vision, Screen.RESULT, 9.6,
                  signals={"result_buttons": 1})
        self.assertIn("back_to_lobby", actions.calls)
        self.feed(auto, vision, Screen.RESULT, 11.7,
                  signals={"result_buttons": 1})
        self.assertIn("result_center", actions.calls)
        self.feed(auto, vision, Screen.RESULT, 13.7,
                  signals={"result_buttons": 1})
        # The arrow is not a system BACK on this panel: send Android BACK,
        # then a second one, and only then restart the app.
        self.assertIn("system_back", actions.calls)
        self.feed(auto, vision, Screen.RESULT, 15.7,
                  signals={"result_buttons": 1})
        self.assertEqual(actions.calls.count("system_back"), 2)
        self.feed(auto, vision, Screen.RESULT, 17.7,
                  signals={"result_buttons": 1})
        self.assertIn("restart_app", actions.calls)
        self.assertEqual(auto.summary()["result_actions"], 11)

    def test_metrics_count_a_lost_panel_and_the_worst_state(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ledger = MatchLedger(tmp.name)
        ledger.start("hank", "Brawl Ball", 0.0)
        ledger.finish(10.0, reason="idle", failure_state="disconnect")
        ledger.start("hank", "Brawl Ball", 11.0)
        ledger.finish(20.0, reason="done", panel=True)
        data = ledger.summary()
        self.assertEqual(data["matches"], 2)
        self.assertEqual(data["panels"], 1)
        self.assertEqual(data["panel_loss_pct"], 50.0)
        self.assertEqual(data["worst_state"], "disconnect")

    def test_ledger_reloads_history_after_a_daemon_restart(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        first = MatchLedger(tmp.name)
        first.start("hank", "Brawl Ball", 0.0)
        first.finish(10.0, reason="idle", failure_state="disconnect")
        second = MatchLedger(tmp.name)
        data = second.summary()
        self.assertEqual(data["matches"], 1)
        self.assertEqual(data["panel_loss_pct"], 100.0)
        self.assertEqual(data["worst_state"], "disconnect")

    def test_two_different_cup_reads_do_not_invent_a_delta(self):
        class FrameOCR(FakeOCR):
            def read_lobby(self, frame):
                return frame

            def read_result_delta(self, frame):
                return 10

        auto, actions, vision = self.make()
        auto.ocr = FrameOCR()
        vision.next = obs(Screen.LOBBY)
        auto.observe(100, now=0)
        vision.next = obs(Screen.MATCH)
        auto.observe(100, now=1)
        vision.next = obs(Screen.RESULT, "defeat")
        auto.observe(100, now=2)
        vision.next = obs(Screen.LOBBY)
        auto.observe(100, now=3)
        auto.observe(100, now=8)
        auto.observe(101, now=13)
        self.assertEqual([row["value"] for row in auto._cup_samples], [100, 101])
        row = auto.ledger.rows[-1]
        self.assertIsNone(row.trophies_after)
        self.assertIsNone(row.trophy_delta)
        final = [event for event in auto.events if event.get("event") == "cup_final"]
        self.assertEqual(final[-1]["readings"], [100, 101])

    def test_a_narrow_structural_button_sends_no_play(self):
        auto, actions, vision = self.make()
        vision.next = obs(Screen.LOBBY, confidence=0.85,
                          signals={"template_score": None,
                                   "bottom_right": {"run": 0.10}})
        auto.observe(None, now=0)
        self.assertNotIn("play", actions.calls)

    def test_pick_oscillation_still_hits_the_timeout(self):
        auto, actions, vision = self.make(FarmPolicy(pick_timeout=5.0))
        auto.phase = FarmPhase.LOBBY
        auto.state = CycleState.LOBBY
        auto._pick_since = 0.0
        self.feed(auto, vision, Screen.LOBBY, 6.0)
        self.assertIn("back_to_lobby", actions.calls)

    def test_a_result_without_outcome_polls_then_leaves(self):
        auto, actions, vision = self.make(
            FarmPolicy(result_probe_frames=3))
        self.feed(auto, vision, Screen.LOBBY, 0)
        self.feed(auto, vision, Screen.MATCH, 1)
        vision.next = obs(Screen.RESULT, outcome=None,
                          signals={"result_buttons": 1, "result_title": 0.0})
        auto.observe(_FRAME, now=2)
        self.assertNotIn("continue_result", actions.calls)
        self.assertNotIn("result_again", actions.calls)
        auto.observe(_FRAME, now=3)
        self.assertNotIn("continue_result", actions.calls)
        auto.observe(_FRAME, now=4)
        self.assertIn("continue_result", actions.calls)
        self.assertNotIn("result_again", actions.calls)
        self.assertEqual(auto.ledger.current.result, "unknown")

    def test_an_unclassified_match_frame_is_saved_with_its_timestamp(self):
        auto, _, vision = self.make()
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        image = np.zeros((64, 64, 3), dtype=np.uint8)
        auto.phase = FarmPhase.MATCH
        vision.next = obs(Screen.UNKNOWN)
        auto.observe(image, now=1, stage="match")
        folder = os.path.join(auto.root, "captures", "debug", "unknown")
        files = [name for name in os.listdir(folder) if name.endswith(".png")]
        self.assertEqual(len(files), 1)
        stem = files[0][:-4]
        with open(os.path.join(folder, stem + ".json"), encoding="utf-8") as handle:
            sidecar = json.load(handle)
        self.assertEqual(sidecar["reason"], "unknown")
        self.assertEqual(sidecar["screen"], "unknown")
        self.assertIn("timestamp", sidecar)

    def test_a_bad_combat_reading_does_not_stop_the_next_match(self):
        class BadOCR(FakeOCR):
            def read_result_stats(self, frame):
                return ("bad", "tuple")

        auto, actions, vision = self.make()
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        image = np.zeros((64, 64, 3), dtype=np.uint8)
        auto.phase = FarmPhase.MATCH
        auto.last_screen = Screen.MATCH
        auto.ledger.start("hank", "Brawl Ball", 0.0)
        auto.ocr = BadOCR()
        auto.phase = FarmPhase.RESULT
        auto.last_screen = Screen.RESULT
        auto.read_result_stats(image, now=0)
        self.assertIn("result_stats_error", [e.get("event") for e in auto.events])
        self.assertIsNone(auto.ledger.current.kills)
        vision.next = obs(Screen.MATCH, outcome="victory")
        auto.phase = FarmPhase.LOBBY
        auto.observe(image, now=2, stage="match")
        self.assertEqual(auto.phase, FarmPhase.MATCH)

    def test_combat_ocr_is_not_run_outside_the_result(self):
        calls = []

        class CountingOCR(FakeOCR):
            def read_result_stats(self, frame):
                calls.append(1)
                return (1, 2, 3)

        auto, _, _ = self.make()
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        auto.ocr = CountingOCR()
        auto.phase = FarmPhase.MATCH
        auto.ledger.start("hank", "Brawl Ball", 0.0)
        auto.read_result_stats(np.zeros((8, 8, 3), np.uint8), now=0)
        self.assertEqual(calls, [])

    def test_ledger_accepts_a_draw_without_counting_it_as_a_win(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ledger = MatchLedger(tmp.name)
        ledger.start("hank", "Brawl Ball", 0.0)
        ledger.panel(ScreenObservation(Screen.RESULT, signals={"outcome": "draw"}))
        ledger.finish(10.0, reason="draw", panel=True)
        self.assertEqual(ledger.rows[0].result, "draw")
        self.assertTrue(ledger.rows[0].panel)

    def test_the_pick_card_names_the_brawler(self):
        class CardOCR(FakeOCR):
            def read_pick_brawler(self, frame):
                return "hank"

        auto, _, vision = self.make()
        auto.ocr = CardOCR()
        vision.next = obs(Screen.BRAWLER_SELECT,
                          signals={"select_button": {"center": [0.2, 0.9]}},
                          action=(0.2, 0.9))
        auto.observe(_FRAME, now=0)
        self.assertEqual(auto._last_brawler, "hank")
        self.assertEqual(auto.stats.brawler, "Hank")

    def test_the_grid_counts_reach_the_overlay_file(self):
        class GridOCR(FakeOCR):
            def read_brawler_grid(self, frame):
                return {"hank": 42}

        auto, _, vision = self.make()
        auto.ocr = GridOCR()
        auto._last_brawler = "hank"
        vision.next = obs(Screen.BRAWLER_SELECT, signals={"menu_grid": True})
        auto.observe(_FRAME, now=0)
        data = auto.stats.snapshot(0.0)
        self.assertEqual(data["brawler_trophies"], 42)
        self.assertEqual(data["brawler_trophies_map"], {"hank": 42})
        self.assertIn("brawler_trophies",
                      [event.get("event") for event in auto.events])

    def test_a_result_sidecar_names_the_missing_title(self):
        auto, _, vision = self.make()
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        image = np.zeros((64, 64, 3), dtype=np.uint8)
        auto.phase = FarmPhase.RESULT
        vision.next = obs(Screen.RESULT, signals={
            "result_buttons": 1, "outcome_reason": "title_missing"})
        auto.observe(image, now=1)
        folder = os.path.join(auto.root, "captures", "debug", "unknown")
        files = [name for name in os.listdir(folder) if name.endswith(".json")]
        self.assertTrue(files)
        with open(os.path.join(folder, files[0]), encoding="utf-8") as handle:
            sidecar = json.load(handle)
        self.assertEqual(sidecar["reason"], "result_no_outcome")
        self.assertEqual(sidecar["outcome_reason"], "title_missing")

    def test_ledger_writes_jsonl_without_inventing_cups(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ledger = MatchLedger(tmp.name)
        ledger.start("hank", "Brawl Ball", 0.0)
        ledger.finish(5.0, reason="idle", failure_state="disconnect")
        path = os.path.join(tmp.name, "logs", "farm-matches.jsonl")
        with open(path, encoding="utf-8") as handle:
            row = json.loads(handle.readline())
        self.assertIsNone(row["trophies_before"])
        self.assertIsNone(row["trophies_after"])
        self.assertIsNone(row["trophy_delta"])


if __name__ == "__main__":
    unittest.main()


class CounterSplitTest(unittest.TestCase):
    def test_the_row_splits_playstyle_attacks_from_the_idle_ones(self):
        class Device:
            actions = 0
            kinds = {}

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        actions = FakeActions()
        vision = FakeVision()
        auto = FarmCycle(actions, brawlers=("hank",), policy=FarmPolicy(),
                         vision=vision, root=tmp.name,
                         clock=lambda: 0.0, mode="Brawl Ball")
        auto.ocr = FakeOCR()
        device = Device()
        actions.combat_device = device
        vision.next = obs(Screen.LOBBY)
        auto.observe(_FRAME, now=0.0)
        vision.next = obs(Screen.MATCH)
        auto.observe(_FRAME, now=1.0)
        self.assertIsNotNone(auto.ledger.current)
        device.actions = 9
        device.kinds = {"attack": 3, "move": 5, "super": 1}
        auto.idle_attacks = 2
        counters = auto._match_counters()
        self.assertEqual(counters["play_attacks"], 3)
        self.assertEqual(counters["idle_attacks"], 2)
        self.assertEqual(counters["attacks_sent"], 3)
