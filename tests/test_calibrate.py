"""The shipped calibrate command is tested on drawn match frames."""

import json
import os
import tempfile
import unittest

from vanta.core.calibrate import annotate, calibrate, hud_layout, main
from vanta.core.fullauto import Screen
from vanta.core.menuflow import action_for, evidence, next_screen, node_for


def _cv2():
    try:
        import cv2
    except ImportError:
        return None
    return cv2


def drawn(path, *, player=True, enemy=True, player_y=175, controls=True):
    """A 1280x720 frame with the bars and control discs calibrate measures."""
    cv2 = _cv2()
    if cv2 is None:
        raise unittest.SkipTest("opencv not installed")
    import numpy as np

    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    if player:
        cv2.rectangle(image, (610, player_y), (660, player_y + 8),
                      (0, 210, 0), -1)
        for index in range(3):
            left = 611 + index * 17
            cv2.rectangle(image, (left, player_y + 10), (left + 16, player_y + 16),
                          (40, 180, 235), -1)
    if enemy:
        for left in (280, 940):
            cv2.rectangle(image, (left, 315), (left + 50, 323), (0, 0, 230), -1)
    if controls:
        cv2.circle(image, (150, 500), 35, (255, 255, 0), -1)
        cv2.circle(image, (1080, 500), 35, (0, 220, 0), -1)
        cv2.circle(image, (1200, 500), 35, (0, 165, 255), -1)
    if not cv2.imwrite(path, image):
        raise AssertionError("could not write the test frame")
    return image


class CalibrateCommandTest(unittest.TestCase):
    def setUp(self):
        if _cv2() is None:
            self.skipTest("opencv not installed")
        self.folder = tempfile.TemporaryDirectory()
        self.root = self.folder.name

    def tearDown(self):
        self.folder.cleanup()

    def test_it_writes_the_measurements_and_an_annotated_copy(self):
        first = os.path.join(self.root, "match-1.png")
        second = os.path.join(self.root, "match-2.png")
        out = os.path.join(self.root, "config", "hud-720.json")
        shots = os.path.join(self.root, "shots")
        drawn(first)
        drawn(second)

        code = main(["--frames", first, second, "--out", out, "--annotate", shots])

        self.assertEqual(code, 0)
        with open(out, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["frame"], [1280, 720])
        self.assertEqual(data["samples"], 2)
        self.assertEqual(data["paths"], [first, second])
        self.assertIsNotNone(data["bars"]["player"])
        self.assertEqual(len(data["bars"]["enemies"]), 2)
        self.assertEqual(set(data["controls"]), {"attack", "joystick", "super"})
        self.assertTrue(all(control["source"] in ("colour", "anchor")
                            for control in data["controls"].values()))
        self.assertTrue(os.path.exists(os.path.join(shots, "calibrated-01.png")))
        self.assertTrue(os.path.exists(os.path.join(shots, "calibrated-02.png")))

        layout = hud_layout(data)
        self.assertEqual(len(layout.ammo), 3)
        self.assertIsNotNone(layout.super)
        self.assertIsNotNone(layout.clock)

    def test_a_frame_without_a_player_bar_is_rejected(self):
        path = os.path.join(self.root, "empty.png")
        drawn(path, player=False, enemy=False, controls=False)
        with self.assertRaisesRegex(ValueError, "no player bar"):
            calibrate([path])

    def test_a_frame_without_an_enemy_bar_is_rejected(self):
        path = os.path.join(self.root, "solo.png")
        drawn(path, enemy=False)
        with self.assertRaisesRegex(ValueError, "no enemy bar"):
            calibrate([path])

    def test_a_score_panel_is_not_a_player_hud(self):
        path = os.path.join(self.root, "result.png")
        drawn(path, player_y=650)
        with self.assertRaisesRegex(ValueError, "score panel"):
            calibrate([path])

    def test_a_missing_file_returns_a_short_error(self):
        missing = os.path.join(self.root, "missing.png")
        out = os.path.join(self.root, "hud.json")
        code = main(["--frames", missing, "--out", out])
        self.assertEqual(code, 1)

    def test_a_missing_menu_layout_returns_a_short_error(self):
        path = os.path.join(self.root, "match.png")
        drawn(path)
        out = os.path.join(self.root, "hud.json")
        code = main(["--frames", path, "--menu-layout",
                     os.path.join(self.root, "missing-menu.json"), "--out", out])
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(out))

    def test_annotate_skips_empty_measurements(self):
        path = os.path.join(self.root, "plain.png")
        image = drawn(path, player=False, enemy=False, controls=False)
        target = os.path.join(self.root, "plain-annotated.png")
        annotate(image, {"bars": {"player": None, "enemies": []}, "controls": {}},
                 target)
        self.assertTrue(os.path.exists(target))


class MenuFlowTest(unittest.TestCase):
    def test_every_menu_screen_has_one_safe_answer(self):
        expected = {
            Screen.LOBBY: ("play", Screen.BRAWLER_SELECT),
            Screen.EVENT_SELECT: ("event_continue", Screen.BRAWLER_SELECT),
            Screen.BRAWLER_SELECT: ("pick_confirm", Screen.COUNTDOWN),
            Screen.MATCHMAKING: (None, Screen.COUNTDOWN),
            Screen.COUNTDOWN: (None, Screen.MATCH),
            Screen.MATCH: (None, Screen.RESULT),
            Screen.RESULT: ("continue_result", Screen.LOBBY),
            Screen.OFFER: ("back_to_lobby", Screen.LOBBY),
        }
        for screen, (action, target) in expected.items():
            node = node_for(screen)
            self.assertIsNotNone(node, screen)
            self.assertEqual(action_for(screen), action)
            self.assertEqual(next_screen(screen), target)
            self.assertTrue(evidence(screen))

    def test_an_unlisted_screen_has_no_tap(self):
        self.assertIsNone(node_for(object()))
        self.assertIsNone(action_for(object()))
        self.assertIsNone(next_screen(object()))
        self.assertEqual(evidence(object()), "")


if __name__ == "__main__":
    unittest.main()
