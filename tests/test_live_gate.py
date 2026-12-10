"""The live input gate and the physical fight tap.

A frame owns the decision.  A menu frame, a stale frame and a frame without a
match node must never send combat input, and a tap the gate refuses must not
count as a fight action.
"""
import os
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import cv2

from vanta.core.fullauto import MenuLayout, Screen, ScreenVision
from vanta.core.live import InputPolicy, Layout, LiveSession


class FakeDevice:
    def __init__(self):
        self.moves = 0
        self.taps = 0
        self.abilities = 0

    def move(self, origin, movement, radius=100.0):
        self.moves += 1

    def tap(self, x, y):
        self.taps += 1

    def ability(self, center, angle=None, rng=None, reach=120.0):
        self.abilities += 1


class InputFreshnessTest(unittest.TestCase):
    def make(self):
        device = FakeDevice()
        policy = InputPolicy(device, Layout(), 1000, 500)
        return policy, device

    def test_a_menu_frame_blocks_every_combat_input(self):
        policy, device = self.make()
        policy.see(object(), Screen.UNKNOWN)
        policy.move((85, 390), (10.0, 0.0))
        policy.tap(889, 373)
        policy.ability((848, 447))
        self.assertEqual((device.moves, device.taps, device.abilities),
                         (0, 0, 0))
        self.assertEqual(policy.blocked, 3)
        self.assertFalse(policy.fresh())

    def test_a_misnamed_frame_with_the_hud_proof_opens_the_gate(self):
        policy, device = self.make()
        policy.see(object(), Screen.BRAWLER_SELECT, live=True)
        self.assertTrue(policy.fresh())
        policy.tap(889, 373)
        self.assertEqual(device.taps, 1)

    def test_a_misnamed_frame_without_the_proof_stays_a_menu(self):
        policy, device = self.make()
        policy.see(object(), Screen.BRAWLER_SELECT, live=False)
        self.assertFalse(policy.fresh())
        policy.tap(889, 373)
        self.assertEqual(device.taps, 0)

    def test_a_warmup_keepalive_pushes_but_is_not_a_playstyle_move(self):
        policy, device = self.make()
        self.assertTrue(policy.keepalive_move((85, 390), (12.0, 0.0)))
        self.assertEqual(device.moves, 1)
        self.assertEqual(policy.keepalives, 1)
        self.assertEqual(policy.moves, 0)
        self.assertEqual(policy.kinds, {})

    def test_a_sent_move_counts_its_kind(self):
        policy, device = self.make()
        policy.see(object(), Screen.MATCH)
        policy.move((85, 390), (10.0, 0.0))
        self.assertEqual(device.moves, 1)
        self.assertEqual(policy.kinds.get("move"), 1)

    def test_a_match_frame_older_than_two_hundred_milliseconds_is_stale(self):
        policy, device = self.make()
        policy.see(object(), Screen.MATCH)
        policy.frame_at = time.monotonic() - 0.500
        policy.tap(889, 373)
        self.assertEqual(device.taps, 0)
        self.assertEqual(policy.blocked, 1)

    def test_a_fresh_match_frame_counts_the_tap_kind(self):
        policy, device = self.make()
        policy.see(object(), Screen.MATCH)
        policy.tap(889, 373)
        self.assertEqual(device.taps, 1)
        self.assertEqual(policy.kinds, {"attack": 1})
        summary = policy.summary()
        self.assertEqual(summary["node"], "match")
        self.assertEqual(summary["frame_id"], 1)
        self.assertEqual(summary["kinds"], {"attack": 1})

    def test_see_accepts_the_screen_value_or_its_name(self):
        policy, _ = self.make()
        policy.see(object(), Screen.MATCH)
        self.assertEqual(policy.node, "match")
        policy.see(object(), "lobby")
        self.assertEqual(policy.node, "lobby")


class FightTapTest(unittest.TestCase):
    class Gate:
        def __init__(self):
            self.actions = 0
            self.taps = []
            self.abilities = []

        def fresh(self):
            return True

        def tap_normalized(self, x, y):
            self.taps.append((x, y))
            self.actions += 1

        def ability_normalized(self, point):
            self.abilities.append(point)
            self.actions += 1

    def make(self, super_ready=False):
        session = LiveSession.__new__(LiveSession)
        gate = self.Gate()
        session.bot = mock.Mock()
        session.bot.device = gate
        session.bot.actions = {"super_ready": super_ready}
        session.bot.last_world = SimpleNamespace(player_pos=(100, 100),
                                                 width=1000)
        session.layout = Layout()
        session.armed = True
        session._last_fight_at = 0.0
        session.fight_taps = 0
        session.super_taps = 0
        return session, gate

    def test_a_menu_node_never_taps(self):
        session, gate = self.make()
        session._fight_tap(object(), Screen.LOBBY)
        self.assertEqual(gate.taps, [])
        self.assertEqual(session.fight_taps, 0)

    def test_a_fresh_match_with_an_enemy_taps_attack(self):
        session, gate = self.make()
        enemy = SimpleNamespace(rect=SimpleNamespace(center=(500, 300)))
        with mock.patch("vanta.core.live.find_enemy_bars", return_value=[enemy]):
            session._fight_tap(object(), Screen.MATCH)
        self.assertEqual(len(gate.taps), 1)
        self.assertEqual(session.fight_taps, 1)
        self.assertEqual(session.super_taps, 0)

    def test_a_charged_super_with_a_close_enemy_uses_the_super(self):
        session, gate = self.make(super_ready=True)
        enemy = SimpleNamespace(rect=SimpleNamespace(center=(500, 300)))
        with mock.patch("vanta.core.live.find_enemy_bars", return_value=[enemy]):
            session._fight_tap(object(), Screen.MATCH)
        self.assertEqual(len(gate.abilities), 1)
        self.assertEqual(session.super_taps, 1)
        self.assertEqual(session.fight_taps, 0)


class MatchStageTest(unittest.TestCase):
    def test_a_match_screen_upgrades_an_unknown_stage(self):
        # The HUD stage stays UNKNOWN for whole matches at ~6 fps; a MATCH
        # from the screen reader must open the warmup, and nothing else may.
        from vanta.core.live import match_stage
        from vanta.core.stage import Stage
        self.assertEqual(match_stage(Stage.UNKNOWN, Screen.MATCH), Stage.MATCH)
        self.assertEqual(match_stage(Stage.LOBBY, Screen.LOBBY), Stage.LOBBY)
        self.assertEqual(match_stage(Stage.UNKNOWN, Screen.UNKNOWN),
                         Stage.UNKNOWN)
        self.assertEqual(match_stage(Stage.MATCH, Screen.LOBBY), Stage.MATCH)


class ClockWindowTest(unittest.TestCase):
    def test_the_clock_names_every_match_frame_and_no_menu(self):
        # The prewarm's gate window: the clock pill is match-only.  All 11
        # real match frames carry it; the lobby, the result panel and the
        # false match frame do not, so the window cannot arm on a menu.
        from vanta.core.hud import match_signals
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        frames = [name for name in sorted(os.listdir(
            os.path.join(root, "captures", "match11"))) if name.endswith(".png")]
        self.assertEqual(len(frames), 11)
        for name in frames:
            frame = cv2.imread(os.path.join(root, "captures", "match11", name))
            signals = match_signals(frame, frame.shape[1], frame.shape[0])
            self.assertTrue(signals.get("match"), name)
        menus = os.path.join(root, "captures", "match11", "menus")
        for name in ("lobby-0820.png", "result.png", "false-match-0929.png"):
            frame = cv2.imread(os.path.join(menus, name))
            signals = match_signals(frame, frame.shape[1], frame.shape[0])
            self.assertFalse(signals.get("match"), name)


class ResultExitTest(unittest.TestCase):
    def test_the_real_victory_capture_has_a_blue_proceed(self):
        # The exit must tap the PROCEED button, not the panel or PLAY AGAIN.
        # The real victory capture proves the layout point sits on the blue
        # button: BGR 255,115,35.  The centre pixel is the white word's dark
        # outline, so sample the button's top-left face.
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "assets", "ui",
                            "result_proceed_720.png")
        frame = cv2.imread(path)
        self.assertIsNotNone(frame, path)
        observation = ScreenVision().read(frame)
        self.assertEqual(observation.screen, Screen.RESULT)
        self.assertTrue(observation.signals.get("result_buttons"))
        point = MenuLayout().result_continue
        self.assertTrue(0.80 <= point[0] <= 0.95, point)
        self.assertTrue(0.86 <= point[1] <= 0.96, point)
        blue = frame[int(640), int(1120)]
        self.assertGreater(int(blue[0]), 200, blue)
        self.assertLess(int(blue[2]), 80, blue)


class WarmupDisconnectTest(unittest.TestCase):
    def test_the_real_idle_disconnect_capture_is_named(self):
        # The warmup samples frames with a bar+clock+attack pattern; this
        # dialog hides all three.  The real image must name the dialog so
        # the loop hands control back to the farm instead of halting.
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "captures", "match11", "menus",
                            "disconnect-0929.png")
        frame = cv2.imread(path)
        self.assertIsNotNone(frame, path)
        self.assertEqual(ScreenVision().read(frame).screen, Screen.DISCONNECT)


if __name__ == "__main__":
    unittest.main()


class IdleReloadPointTest(unittest.TestCase):
    """The Idle Disconnect card's only control is its white RELOAD label.

    The fixed point (0.35, 0.600) sat right of and below the text on both
    real 1280x720 frames, and three taps left the dialog open on 2026-12-10.
    The reader now returns the label's own centre.
    """

    def check(self, name):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "assets", "ui", name)
        frame = cv2.imread(path)
        self.assertIsNotNone(frame, path)
        observation = ScreenVision().read(frame)
        self.assertEqual(observation.screen, Screen.DISCONNECT)
        self.assertIsNotNone(observation.action)
        x, y = observation.action
        height, width = frame.shape[:2]
        x0, y0 = int(width * 0.24), int(height * 0.55)
        band = frame[y0:int(height * 0.64), x0:int(width * 0.42)]
        gray = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
        ys, xs = (gray >= 150).nonzero()
        self.assertGreater(xs.size, 30, name)
        left = (x0 + xs.min()) / width
        right = (x0 + xs.max()) / width
        top = (y0 + ys.min()) / height
        bottom = (y0 + ys.max()) / height
        self.assertTrue(left <= x <= right, (name, x, left, right))
        self.assertTrue(top <= y <= bottom, (name, y, top, bottom))
        return x

    def test_both_real_720_frames_target_the_reload_label(self):
        self.assertLess(self.check("screen_idle_720.png"), 0.34)
        self.assertLess(self.check("screen_idle_1256.png"), 0.34)
