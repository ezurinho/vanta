"""Full auto without a device: fake frames, fake screens and fake taps.

The screen detector is exercised on drawn frames because no real lobby,
selection, result or disconnect capture ships with the repository. The cycle
is exercised with `ScreenObservation` values because its job is the transition
logic, not pixels.
"""
import json
import os
import tempfile
import unittest

from tests.test_screenvision import drawn_frame, real_frame
from vanta.core.fullauto import (
    CyclePolicy,
    CycleState,
    FullAuto,
    MenuActions,
    MenuLayout,
    NodeHysteresis,
    RotatingEventLog,
    Screen,
    ScreenObservation,
    ScreenThresholds,
    ScreenVision,
)
from vanta.core.geometry import Rect
from vanta.core.live import Check, LiveSession, ready_to_arm
from vanta.core.screenvision import Bar


def _numpy():
    try:
        import numpy as np
    except ImportError:
        return None
    return np


def blank(width=640, height=360, colour=(20, 18, 28)):
    np = _numpy()
    if np is None:
        return None
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = colour
    return frame


def rect(frame, x1, y1, x2, y2, colour):
    height, width = frame.shape[:2]
    frame[int(y1 * height):int(y2 * height),
          int(x1 * width):int(x2 * width)] = colour


def lobby_frame(width=640, height=360):
    frame = blank(width, height)
    if frame is None:
        return None
    rect(frame, 0.40, 0.80, 0.60, 0.90, (20, 200, 230))
    return frame


def select_frame(width=640, height=360, colour=(30, 120, 230)):
    frame = blank(width, height)
    if frame is None:
        return None
    for y in (0.26, 0.54):
        for x in (0.14, 0.40, 0.66):
            rect(frame, x, y, x + 0.17, y + 0.22, colour)
    return frame


def result_frame(width=640, height=360):
    frame = blank(width, height)
    if frame is None:
        return None
    # A result panel is a painted card with text and characters, not a flat
    # rectangle: the screen reader's texture gate is calibrated against the
    # real launcher, which a flat fill would not represent either.
    np = _numpy()
    height, width = frame.shape[:2]
    y1, y2 = int(0.24 * height), int(0.66 * height)
    x1, x2 = int(0.28 * width), int(0.72 * width)
    noise = np.random.default_rng(7).integers(-25, 26, (y2 - y1, x2 - x1, 3))
    frame[y1:y2, x1:x2] = np.clip(
        210 + noise, 0, 255).astype(np.uint8)
    rect(frame, 0.40, 0.80, 0.60, 0.90, (20, 200, 230))
    return frame


def disconnect_frame(width=640, height=360):
    frame = blank(width, height)
    if frame is None:
        return None
    rect(frame, 0.28, 0.24, 0.72, 0.66, (190, 190, 190))
    rect(frame, 0.34, 0.54, 0.66, 0.63, (40, 40, 220))
    return frame


def observation(screen, player=False, confidence=1.0,
                selection_changed=None):
    return ScreenObservation(screen, confidence, player, {},
                             selection_changed)


class FakeActions:
    """Every action is accepted unless a test says otherwise."""

    def __init__(self, choose=None):
        self.calls = []
        self.choose = choose or {}
        self.layout = MenuLayout()
        self.sent = 0

    def _call(self, name, ok=True):
        self.calls.append(name)
        if ok:
            self.sent += 1
        return ok

    def play(self):
        return self._call("play")

    def confirm(self):
        return self._call("confirm")

    def continue_result(self):
        return self._call("continue_result")

    def requeue(self):
        return self._call("requeue")

    def dismiss_dialog(self):
        return self._call("dismiss_dialog")

    def back_to_lobby(self):
        return self._call("back_to_lobby")

    def choose_brawler(self, name, point=None):
        return self._call("choose:" + name,
                          self.choose.get(name, True))


class ScreenVisionTest(unittest.TestCase):
    def setUp(self):
        self.vision = ScreenVision()

    def read(self, frame):
        if frame is None:
            self.skipTest("needs numpy")
        return self.vision.read(frame)

    def test_lobby_is_a_bottom_action_button_without_a_grid(self):
        got = self.read(lobby_frame())
        self.assertEqual(got.screen, Screen.LOBBY, got.signals)
        self.assertGreaterEqual(got.signals["bottom_bright"],
                                ScreenThresholds().bottom_button)

    def test_brawler_select_is_a_grid_of_portraits(self):
        got = self.read(select_frame())
        self.assertEqual(got.screen, Screen.BRAWLER_SELECT, got.signals)
        self.assertGreaterEqual(got.signals["tiles"],
                                ScreenThresholds().tile_count)

    def test_result_is_a_large_centre_panel_and_not_a_grid(self):
        got = self.read(result_frame())
        self.assertEqual(got.screen, Screen.RESULT, got.signals)
        self.assertLess(got.signals["tiles"], ScreenThresholds().tile_count)

    def test_a_black_transition_is_loading_not_a_disconnect(self):
        frame = blank(1920, 1080, (0, 0, 0))
        rect(frame, 0.0, 0.0, 1.0, 0.03, (255, 255, 255))
        got = self.read(frame)
        self.assertEqual(got.screen, Screen.LOADING, got.signals)

    def test_a_match_skips_the_menu_signals(self):
        frame = select_frame()
        bar = Bar(Rect(298, 140, 342, 146), True, pips=3)
        got = self.vision.read(frame, bars=[bar])
        self.assertEqual(got.screen, Screen.MATCH, got.signals)
        self.assertTrue(got.player)
        for key in ("bottom_bright", "bottom_colour", "tiles", "tile_cells",
                    "centre_texture", "grid_texture", "bottom_run"):
            self.assertNotIn(key, got.signals)

    def test_a_disconnect_resets_the_select_digest(self):
        self.vision.read(select_frame())
        self.vision.read(disconnect_frame())
        got = self.vision.read(select_frame())
        self.assertEqual(got.screen, Screen.BRAWLER_SELECT, got.signals)
        self.assertIsNone(got.selection_changed)

    def test_disconnect_needs_a_dimmed_border_and_a_warning(self):
        got = self.read(disconnect_frame())
        self.assertEqual(got.screen, Screen.DISCONNECT, got.signals)
        self.assertGreaterEqual(got.signals["border_dark"],
                                ScreenThresholds().dialog_border_dark)
        self.assertGreaterEqual(got.signals["centre_warning"],
                                ScreenThresholds().dialog_warning)

    def test_a_dialog_outranks_a_portrait_grid(self):
        # Green portraits do not trip the red warning rule; the small red
        # strip does. The portrait grid must not outrank the dialog.
        frame = select_frame(colour=(30, 200, 120))
        rect(frame, 0.34, 0.54, 0.66, 0.63, (40, 40, 220))
        got = self.read(frame)
        self.assertEqual(got.screen, Screen.DISCONNECT, got.signals)

    def test_an_empty_frame_is_unknown_not_a_guess(self):
        got = self.read(blank())
        self.assertEqual(got.screen, Screen.UNKNOWN)

    def test_a_real_drawn_match_bar_is_a_match(self):
        got = self.read(drawn_frame(1280, 720))
        self.assertEqual(got.screen, Screen.MATCH, got.signals)
        self.assertTrue(got.player)

    def test_a_real_calibration_capture_is_a_match(self):
        frame = real_frame()
        if frame is None:
            self.skipTest("needs numpy + Pillow and docs/calibration/mumu-default.webp")
        got = self.vision.read(frame)
        self.assertEqual(got.screen, Screen.MATCH, got.signals)
        self.assertTrue(got.player)

    def test_the_match_rule_uses_the_existing_player_bar(self):
        # A green rectangle in the menu is not a player bar. The bar scan and
        # `pick_player` own that decision, not this module.
        frame = lobby_frame()
        rect(frame, 0.0, 0.40, 0.8, 0.44, (20, 200, 30))
        got = self.read(frame)
        self.assertNotEqual(got.screen, Screen.MATCH, got.signals)


class MenuLayoutTest(unittest.TestCase):
    def test_default_points_are_normalized(self):
        layout = MenuLayout()
        layout.validate()
        self.assertGreaterEqual(layout.play[0], 0.0)
        self.assertLessEqual(layout.play[0], 1.0)

    def test_a_json_file_can_move_the_targets(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "menu.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"play": [0.2, 0.8],
                           "brawler_tiles": [[0.2, 0.4], [0.4, 0.4]]}, handle)
            layout = MenuLayout.load(path)
        self.assertEqual(layout.play, (0.2, 0.8))
        self.assertEqual(len(layout.brawler_tiles), 2)

    def test_a_point_outside_the_frame_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "menu.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"play": [1.2, 0.8]}, handle)
            with self.assertRaises(ValueError):
                MenuLayout.load(path)


class MenuActionsTest(unittest.TestCase):
    def test_a_normalized_device_gets_fractions(self):
        class Device:
            def __init__(self):
                self.points = []

            def tap_normalized(self, x, y):
                self.points.append((x, y))

        device = Device()
        actions = MenuActions(device, MenuLayout(play=(0.3, 0.7)), 1000, 500)
        self.assertTrue(actions.play())
        self.assertEqual(device.points, [(0.3, 0.7)])
        self.assertEqual(actions.sent, 1)

    def test_a_pixel_device_gets_scaled_points(self):
        class Device:
            def __init__(self):
                self.points = []

            def tap(self, x, y):
                self.points.append((x, y))

        device = Device()
        actions = MenuActions(device, MenuLayout(play=(0.3, 0.7)), 1000, 500)
        self.assertTrue(actions.play())
        self.assertEqual(device.points, [(300.0, 350.0)])

    def test_result_continue_taps_the_landscape_proceed_point(self):
        class Device:
            def __init__(self):
                self.points = []

            def tap_normalized(self, x, y):
                self.points.append((x, y))

        device = Device()
        actions = MenuActions(device, MenuLayout(), 1280, 720)
        self.assertTrue(actions.continue_result())
        self.assertEqual(device.points, [MenuLayout().result_continue])

    def test_a_match_nudge_holds_the_stick_and_alternates(self):
        class Device:
            def __init__(self):
                self.swipes = []

            def swipe(self, x1, y1, x2, y2, ms=60):
                self.swipes.append((x1, y1, x2, y2, ms))

        device = Device()
        actions = MenuActions(device, MenuLayout(), 1000, 500)
        self.assertTrue(actions.nudge(in_match=True))
        self.assertTrue(actions.nudge(in_match=True))
        self.assertEqual(len(device.swipes), 2)
        self.assertEqual(device.swipes[0][4], 180)
        self.assertGreater(device.swipes[0][2], device.swipes[0][0])
        self.assertLess(device.swipes[1][2], device.swipes[1][0])

    def test_a_dead_device_is_a_refused_action_not_a_traceback(self):
        class Device:
            def tap(self, x, y):
                raise OSError("adb closed")

        actions = MenuActions(Device(), MenuLayout(), 1000, 500)
        self.assertFalse(actions.play())
        self.assertEqual(actions.last_error, "adb closed")
        self.assertEqual(actions.sent, 0)


class CycleTest(unittest.TestCase):
    def make(self, actions=None, **kwargs):
        actions = actions or FakeActions()
        kwargs.setdefault("brawlers", ("bull",))
        kwargs.setdefault("clock", lambda: 0.0)
        return FullAuto(actions, **kwargs), actions

    def test_happy_cycle_walks_every_screen_and_requeues(self):
        auto, actions = self.make()
        self.assertEqual(auto.step(observation(Screen.LOBBY), 0),
                         CycleState.LOBBY)
        self.assertEqual(auto.step(observation(Screen.BRAWLER_SELECT), 1),
                         CycleState.BRAWLER_SELECT)
        self.assertEqual(auto.step(observation(Screen.BRAWLER_SELECT), 2),
                         CycleState.BRAWLER_SELECT)
        self.assertEqual(auto.step(observation(Screen.MATCH), 3),
                         CycleState.IN_MATCH)
        self.assertEqual(auto.step(observation(Screen.RESULT), 4),
                         CycleState.RESULT)
        self.assertEqual(auto.step(observation(Screen.LOBBY), 5),
                         CycleState.REQUEUE)
        self.assertEqual(auto.step(observation(Screen.BRAWLER_SELECT), 6),
                         CycleState.BRAWLER_SELECT)
        self.assertEqual(actions.calls, [
            "play", "choose:bull", "confirm", "continue_result", "requeue",
            "choose:bull",
        ])

    def test_a_lobby_label_inside_a_live_match_sends_no_tap(self):
        """The map shares the lobby's painted background; the stage is proof."""
        auto, actions = self.make()
        auto.step(observation(Screen.MATCH), 0)
        before = list(actions.calls)
        auto.observe(lobby_frame(), now=1.0, stage="match")
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertEqual(actions.calls, before,
                         "a live match must not receive a menu tap")

    def test_matchmaking_waits_without_a_tap(self):
        """The queue is a transition: a tap would cancel the search."""
        auto, actions = self.make()
        auto.step(observation(Screen.LOBBY), 0)
        auto.step(observation(Screen.MATCHMAKING), 1)
        auto.step(observation(Screen.MATCHMAKING), 2)
        self.assertEqual(auto.state, CycleState.MATCHMAKING)
        self.assertEqual(actions.calls, ["play"])

    def test_one_connected_card_is_not_a_selection_grid(self):
        """A wide card is a panel, not a select screen, however many cells.

        The launcher frame that first reported `brawler_select` at 100% had
        12 bright cells in one connected block. The saved fixture has 10. The
        rule is structural, so it does not depend on the count: one block is
        a card, and a selection needs at least two separated portrait blocks.
        """
        frame = blank(640, 360)
        if frame is None:
            self.skipTest("needs numpy")
        rect(frame, 0.10, 0.18, 0.90, 0.80, (30, 120, 230))
        observation = ScreenVision().read(frame)
        self.assertGreaterEqual(observation.signals["tile_cells"], 12)
        self.assertEqual(observation.signals["tiles"], 1)
        self.assertNotEqual(observation.screen, Screen.BRAWLER_SELECT)
        self.assertEqual(observation.screen, Screen.UNKNOWN)

    def test_a_launcher_frame_is_not_a_menu_to_tap(self):
        """The real launcher capture must not produce a single menu tap.

        It used to read `brawler_select` at 100% and send a `choose` tap into
        the emulator's home screen. The reader now says `below_threshold`,
        and the cycle holds still because it has no screen it trusts.
        """
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "docs", "calibration", "real",
            "mumu-home-1920x1080.webp")
        if not os.path.exists(path):
            self.skipTest("missing the real launcher capture")
        import cv2

        frame = cv2.imread(path, cv2.IMREAD_COLOR)
        if frame is None:
            self.skipTest("opencv cannot read the launcher capture")
        auto, actions = self.make()
        auto.observe(frame, now=0.0)
        self.assertEqual(auto.last_screen, Screen.UNKNOWN)
        self.assertEqual(actions.calls, [], "no tap may be built on no_match")

    def test_a_tile_tap_that_changes_nothing_is_retried(self):
        policy = CyclePolicy(confirm_delay=1, max_action_retries=1)
        auto, actions = self.make(policy=policy)
        auto.step(observation(Screen.BRAWLER_SELECT), 0)
        auto.step(observation(Screen.BRAWLER_SELECT,
                              selection_changed=False), 1.1)
        self.assertEqual(actions.calls.count("choose:bull"), 2)
        self.assertNotIn("confirm", actions.calls)

    def test_a_lobby_that_never_changes_gets_stuck_then_stops(self):
        auto, actions = self.make()
        auto.step(observation(Screen.LOBBY), 0)
        # A real queue needs a loading transition. The second PLAY only
        # happens after the grace, never two seconds later.
        auto.step(observation(Screen.LOBBY), 12)     # play retry 1
        auto.step(observation(Screen.LOBBY), 16)     # no effect: recovery
        self.assertEqual(auto.state, CycleState.STUCK)
        self.assertEqual(auto.recoveries, 1)
        now = 10
        while not auto.done and now < 100:
            auto.step(observation(Screen.LOBBY), now)
            now += 3
        self.assertTrue(auto.done, "a lobby loop must end, not run all night")
        self.assertIn("recovery limit reached", auto.stop_reason)
        self.assertGreaterEqual(actions.calls.count("play"), 1)

    def test_a_disconnect_closes_the_dialog_and_requeues(self):
        auto, actions = self.make()
        auto.step(observation(Screen.MATCH), 0)
        auto.step(observation(Screen.DISCONNECT), 1)
        self.assertEqual(auto.state, CycleState.STUCK)
        auto.step(observation(Screen.DISCONNECT), 2)
        self.assertIn("dismiss_dialog", actions.calls)
        # The real RELOAD label gets three tries; the old code sent Back after
        # one tap and closed nothing. Back is still the bounded fallback.
        auto.step(observation(Screen.DISCONNECT), 4)
        auto.step(observation(Screen.DISCONNECT), 6)
        auto.step(observation(Screen.DISCONNECT), 8)
        self.assertIn("back_to_lobby", actions.calls)
        auto.step(observation(Screen.LOBBY), 9)
        self.assertEqual(auto.state, CycleState.REQUEUE)
        self.assertIn("requeue", actions.calls)

    def test_an_unavailable_brawler_falls_through_to_the_next(self):
        actions = FakeActions({"bull": False, "shelly": True})
        chosen = []
        auto, actions = self.make(actions, brawlers=("bull", "shelly"),
                                  on_brawler=chosen.append)
        auto.step(observation(Screen.LOBBY), 0)
        auto.step(observation(Screen.BRAWLER_SELECT), 1)
        self.assertEqual(auto.state, CycleState.BRAWLER_SELECT)
        self.assertIn("brawler_unavailable", [e["event"] for e in auto.events])
        auto.step(observation(Screen.BRAWLER_SELECT), 1.1)
        auto.step(observation(Screen.BRAWLER_SELECT), 2)
        auto.step(observation(Screen.MATCH), 3)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertIn("choose:shelly", actions.calls)
        self.assertEqual(chosen, ["shelly"])

    def test_a_selection_that_never_confirms_goes_to_recovery(self):
        auto, actions = self.make()
        auto.step(observation(Screen.LOBBY), 0)
        auto.step(observation(Screen.BRAWLER_SELECT), 1)
        auto.step(observation(Screen.BRAWLER_SELECT), 2)
        auto.step(observation(Screen.BRAWLER_SELECT), 4)
        auto.step(observation(Screen.BRAWLER_SELECT), 6)
        auto.step(observation(Screen.BRAWLER_SELECT), 8)
        self.assertEqual(auto.state, CycleState.STUCK)
        self.assertIn("selection never confirmed",
                      [event.get("reason") for event in auto.events])
        self.assertEqual(actions.calls.count("confirm"), 3)

    def test_a_requeue_that_never_enters_a_match_goes_to_recovery(self):
        auto, actions = self.make()
        auto.step(observation(Screen.MATCH), 0)
        auto.step(observation(Screen.RESULT), 1)
        auto.step(observation(Screen.LOBBY), 2)
        self.assertEqual(auto.state, CycleState.REQUEUE)
        for now in (12, 17):
            auto.step(observation(Screen.LOBBY), now)
        self.assertEqual(auto.state, CycleState.STUCK)
        self.assertGreaterEqual(actions.calls.count("requeue"), 1)

    def test_an_unknown_match_outlives_a_respawn_but_not_a_hang(self):
        policy = CyclePolicy(match_timeout=30, unknown_grace=10)
        auto, _actions = self.make(policy=policy)
        auto.step(observation(Screen.MATCH), 0)
        # A respawn hides the bar for a few seconds. It is not a menu yet.
        auto.step(observation(Screen.UNKNOWN), 2)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        auto.step(observation(Screen.UNKNOWN), 13)
        self.assertEqual(auto.state, CycleState.STUCK)

    def test_a_match_timeout_goes_back_instead_of_reentering_it(self):
        policy = CyclePolicy(match_timeout=1, stuck_timeout=30)
        auto, actions = self.make(policy=policy)
        auto.step(observation(Screen.MATCH), 0)
        auto.step(observation(Screen.MATCH), 2)
        self.assertEqual(auto.state, CycleState.STUCK)
        self.assertEqual(auto.recoveries, 1)
        # The same player bar is still visible. It is the frozen frame that
        # caused the recovery, not proof that the match came back.
        auto.step(observation(Screen.MATCH), 2.1)
        self.assertEqual(auto.state, CycleState.STUCK)
        self.assertIn("back_to_lobby", actions.calls)
        self.assertNotEqual(auto.state, CycleState.IN_MATCH)

    def test_a_match_lost_through_unknown_also_leaves_the_match(self):
        policy = CyclePolicy(match_timeout=30, unknown_grace=10,
                             stuck_timeout=30)
        auto, actions = self.make(policy=policy)
        auto.step(observation(Screen.MATCH), 0)
        auto.step(observation(Screen.UNKNOWN), 2)
        auto.step(observation(Screen.UNKNOWN), 13)
        self.assertEqual(auto.state, CycleState.STUCK)
        auto.step(observation(Screen.MATCH), 13.1)
        self.assertIn("back_to_lobby", actions.calls)
        self.assertNotEqual(auto.state, CycleState.IN_MATCH)

    def test_a_select_shaped_match_frame_is_not_tapped_as_a_menu(self):
        auto, actions = self.make()
        auto.step(observation(Screen.MATCH), 0)
        # A respawn can hide the player bar and leave enough map blocks for
        # the pixel rule to call this select. Context still wins.
        auto.step(observation(Screen.BRAWLER_SELECT), 1)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertNotIn("choose:bull", actions.calls)
        self.assertNotIn("confirm", actions.calls)

    def test_a_disconnect_does_not_reenter_the_match(self):
        auto, actions = self.make()
        auto.step(observation(Screen.MATCH), 0)
        auto.step(observation(Screen.DISCONNECT), 1)
        self.assertEqual(auto.state, CycleState.STUCK)
        auto.step(observation(Screen.MATCH), 1.1)
        self.assertIn("back_to_lobby", actions.calls)
        self.assertNotEqual(auto.state, CycleState.IN_MATCH)

    def test_a_match_that_looks_like_the_lobby_does_not_press_play(self):
        auto, actions = self.make()
        auto.step(observation(Screen.MATCH), 0)
        auto.step(observation(Screen.LOBBY), 1)
        self.assertEqual(auto.state, CycleState.IN_MATCH)
        self.assertNotIn("play", actions.calls)
        auto.step(observation(Screen.LOBBY), 26)
        self.assertEqual(auto.state, CycleState.STUCK)
        auto.step(observation(Screen.LOBBY), 26.1)
        self.assertEqual(auto.state, CycleState.REQUEUE)
        self.assertIn("requeue", actions.calls)

    def test_a_result_from_a_previous_match_is_not_reused(self):
        auto, actions = self.make()
        auto.step(observation(Screen.MATCH), 0)
        auto.step(observation(Screen.RESULT), 1)
        auto.step(observation(Screen.LOBBY), 2)
        auto.step(observation(Screen.RESULT), 3)
        self.assertNotEqual(auto.state, CycleState.RESULT)
        self.assertEqual(actions.calls.count("continue_result"), 1)

    def test_a_new_match_resets_the_candidate_list(self):
        auto, _actions = self.make(brawlers=("bull", "shelly"))
        auto.step(observation(Screen.LOBBY), 0)
        auto.step(observation(Screen.BRAWLER_SELECT), 1)
        self.assertEqual(auto._candidate, 0)
        auto.step(observation(Screen.MATCH), 2)
        self.assertEqual(auto._candidate, 0)
        auto.step(observation(Screen.RESULT), 3)
        auto.step(observation(Screen.LOBBY), 4)
        auto.step(observation(Screen.BRAWLER_SELECT), 5)
        self.assertEqual(auto.last_screen, Screen.BRAWLER_SELECT)


class NodeHysteresisTest(unittest.TestCase):
    def test_the_quick_reader_uses_only_the_bar_regions(self):
        np = _numpy()
        if np is None:
            self.skipTest("needs numpy")
        vision = ScreenVision()
        frame = np.zeros((720, 1280, 3), np.uint8)
        own = Bar(Rect(520, 8, 240, 16), True)
        enemy = Bar(Rect(320, 8, 200, 16), False)
        quick = vision.read_quick(frame, [own, enemy], 1280, 720)
        self.assertIsNotNone(quick)
        self.assertEqual(quick.screen, Screen.MATCH)
        self.assertTrue(quick.player)
        self.assertTrue(quick.signals["quick"])
        self.assertEqual(quick.signals["enemy_bars"], 1)
        self.assertIsNone(vision.read_quick(frame, [], 1280, 720))

    def test_a_single_frame_cannot_change_the_node(self):
        h = NodeHysteresis(frames=3)
        lobby = observation(Screen.LOBBY)
        self.assertEqual(h.update(lobby, 0).screen, Screen.LOBBY)
        self.assertEqual(h.update(observation(Screen.MATCH, player=True),
                                  1).screen, Screen.LOBBY)
        self.assertEqual(h.update(observation(Screen.MATCH, player=True),
                                  2).screen, Screen.LOBBY)
        self.assertEqual(h.update(observation(Screen.MATCH, player=True),
                                  3).screen, Screen.MATCH)
        self.assertEqual(h.changes, 1)
        self.assertEqual([item[1] for item in h.sequence],
                         ["lobby", "match"])
        self.assertEqual(len(h.history), 4)
        self.assertEqual(h.history[-1]["node"], "match")

    def test_match_needs_five_result_frames_without_the_own_bar(self):
        h = NodeHysteresis(frames=3)
        h.update(observation(Screen.LOBBY), 0)
        for now in (1, 2, 3):
            h.update(observation(Screen.MATCH, player=True), now)
        self.assertEqual(h.stable, Screen.MATCH)
        result = ScreenObservation(Screen.RESULT, 0.95, False,
                                   {"result_title": 0.8,
                                    "outcome": "victory"})
        for now in (4, 5, 6, 7):
            self.assertEqual(h.update(result, now).screen, Screen.MATCH)
        self.assertEqual(h.stable, Screen.MATCH)
        self.assertEqual(h.update(result, 8).screen, Screen.RESULT)
        self.assertEqual(h.changes, 2)
        self.assertEqual([item[1] for item in h.sequence],
                         ["lobby", "match", "result"])

    def test_a_result_frame_with_the_own_bar_never_leaves_match(self):
        h = NodeHysteresis(frames=3)
        h.update(observation(Screen.MATCH, player=True), 0)
        for now in range(1, 4):
            h.update(observation(Screen.MATCH, player=True), now)
        result = ScreenObservation(Screen.RESULT, 0.99, True,
                                   {"result_title": 0.9,
                                    "outcome": "defeat"})
        for now in range(4, 12):
            self.assertEqual(h.update(result, now).screen, Screen.MATCH)
        self.assertEqual(h.stable, Screen.MATCH)
        self.assertEqual(h.changes, 0)

    def test_a_low_result_head_never_leaves_match(self):
        h = NodeHysteresis(frames=3)
        h.update(observation(Screen.MATCH, player=True), 0)
        weak = ScreenObservation(Screen.RESULT, 0.90, False,
                                 {"result_head": 0.288,
                                  "outcome": "defeat"})
        for now in range(1, 10):
            self.assertEqual(h.update(weak, now).screen, Screen.MATCH)
        self.assertEqual(h.stable, Screen.MATCH)
        self.assertEqual(h.changes, 0)

    def test_three_frames_without_clear_evidence_keep_the_old_node(self):
        h = NodeHysteresis(frames=3)
        h.update(observation(Screen.LOBBY), 0)
        weak = ScreenObservation(Screen.OFFER, 0.55, False, {})
        for now in (1, 2, 3):
            self.assertEqual(h.update(weak, now).screen, Screen.LOBBY)
        self.assertEqual(h.changes, 0)
        strong = ScreenObservation(Screen.RESULT, 0.90, False,
                                   {"result_title": 0.8})
        for now in (4, 5, 6):
            h.update(strong, now)
        self.assertEqual(h.stable, Screen.RESULT)
        self.assertEqual(h.changes, 1)


class SessionHookTest(unittest.TestCase):
    def test_the_session_runs_the_cycle_after_each_frame(self):
        class Stats:
            actions = 0
            last_device_error = None

        class Stage:
            stage = None

        class World:
            width = 640
            height = 360
            player = None
            player_hp = 1.0

        class Bot:
            def __init__(self, frame):
                self.last_frame = frame
                self.api = type("Api", (), {"world": World()})()
                self.stats = Stats()
                self.stage = Stage()
                self.steps = 0

            def step(self):
                self.steps += 1

        frame = lobby_frame()
        if frame is None:
            self.skipTest("needs numpy")
        actions = FakeActions()
        auto = FullAuto(actions, brawlers=("bull",), clock=lambda: 0.0)
        summary = LiveSession(None, None, Bot(frame), seconds=0.05, fps=200,
                              full_auto=auto).run()
        self.assertEqual(actions.calls[:1], ["play"])
        self.assertEqual(summary["full_auto"]["state"], "lobby")

    def test_a_full_auto_preflight_can_start_in_the_lobby(self):
        hud = Check("hud", "fail", "not in a match")
        self.assertFalse(ready_to_arm([hud])[0])
        self.assertTrue(ready_to_arm([hud], require_match=False)[0])

    def test_full_auto_never_replaces_the_arming_gate(self):
        from vanta.core import live

        self.assertEqual(live.main(["--live", "1", "--full-auto"]), 6)
        self.assertEqual(live.main(["--replay", "x.png", "--full-auto"]), 6)


class RotatingLogTest(unittest.TestCase):
    def test_the_log_rotates_at_the_size_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "auto.jsonl")
            log = RotatingEventLog(path, max_bytes=1024, backups=2)
            log.write({"event": "one", "text": "x" * 700})
            log.write({"event": "two", "text": "x" * 700})
            log.close()
            self.assertTrue(os.path.exists(path))
            self.assertTrue(os.path.exists(path + ".1"))
            self.assertLessEqual(os.path.getsize(path), 1024)

    def test_the_cycle_writes_transitions_and_actions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "auto.jsonl")
            log = RotatingEventLog(path, max_bytes=10_000)
            auto = FullAuto(FakeActions(), brawlers=("bull",), log=log,
                            clock=lambda: 0.0)
            auto.step(observation(Screen.LOBBY), 0)
            auto.step(observation(Screen.BRAWLER_SELECT), 1)
            log.close()
            with open(path, encoding="utf-8") as handle:
                events = [json.loads(line) for line in handle]
        self.assertIn("state", [event["event"] for event in events])
        self.assertIn("action", [event["event"] for event in events])


if __name__ == "__main__":
    unittest.main()
