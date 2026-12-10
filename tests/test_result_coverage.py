"""Real saved result frames: outcome, no-title panels and combat cards."""
import os
import tempfile
import unittest

from vanta.core.fullauto import (
    NodeHysteresis,
    Screen,
    ScreenObservation,
    ScreenVision,
    result_outcome_from_text,
)
from vanta.core.ocr import NumberOCR, ocr_available

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def frame(path):
    try:
        import cv2
    except ImportError:
        return None
    full = os.path.join(ROOT, path)
    if not os.path.isfile(full):
        return None
    return cv2.imread(full)


class RealResultFrameTest(unittest.TestCase):
    def test_real_1080_panels_keep_their_outcome(self):
        cases = {
            "captures/audit/tanda23/results/result-match2.png": "victory",
            "captures/audit/tanda23/results/result-match3.png": "victory",
            "captures/audit/tanda25/results/result-match0.png": "victory",
            "captures/audit/tanda36/results/result-match0.png": "defeat",
            "captures/audit/tanda37/results/result-match1.png": "victory",
            "captures/audit/tanda38/results/result-match2.png": "victory",
            "captures/audit/panel-01-victory.png": "victory",
            "captures/audit/panel-02-defeat.png": "defeat",
        }
        vision = ScreenVision()
        for path, expected in cases.items():
            image = frame(path)
            if image is None:
                self.skipTest("needs OpenCV and the saved capture")
            observation = vision.read(image, bars=[])
            self.assertEqual(observation.screen, Screen.RESULT, path)
            self.assertEqual(observation.signals.get("outcome"), expected, path)
            self.assertGreaterEqual(observation.signals.get("result_title", 0),
                                    0.45, path)

    def test_a_titleless_720_panel_is_result_but_not_a_guessed_win(self):
        image = frame("captures/audit/result-live-20261209-150436-02.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        observation = ScreenVision().read(image, bars=[])
        self.assertEqual(observation.screen, Screen.RESULT)
        self.assertIsNone(observation.signals.get("outcome"))
        self.assertEqual(observation.signals.get("result_buttons"), 1)

    def test_result_buttons_are_enough_to_leave_a_live_match(self):
        image = frame("captures/audit/result-live-20261209-150436-02.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        observation = ScreenVision().read(image, bars=[])
        result = ScreenObservation(
            Screen.RESULT, 0.90, False,
            {"result_buttons": 1,
             "result_title": observation.signals.get("result_title")})
        hold = NodeHysteresis(frames=3, result_frames=5)
        hold.update(ScreenObservation(Screen.MATCH, 0.95, True,
                                      {"stage": "match"}), 0)
        for now in range(1, 5):
            self.assertEqual(hold.update(result, now).screen, Screen.MATCH)
        self.assertEqual(hold.update(result, 5).screen, Screen.RESULT)

    def test_a_draw_word_is_the_only_draw_evidence(self):
        self.assertEqual(result_outcome_from_text("DRAW"), "draw")
        self.assertEqual(result_outcome_from_text("VICTORY!"), "victory")
        self.assertEqual(result_outcome_from_text("DEFEAT"), "defeat")
        self.assertIsNone(result_outcome_from_text("Most Damage"))
        self.assertIsNone(result_outcome_from_text("WITHDRAW"))
        self.assertIsNone(result_outcome_from_text("DRAWN"))
        self.assertIsNone(result_outcome_from_text(""))


class RealResultCardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ocr_available(ROOT):
            raise unittest.SkipTest("needs RapidOCR")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ocr = NumberOCR(ROOT, folder=os.path.join(cls.tmp.name, "ocr"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_real_cards_read_kills_deaths_damage(self):
        cases = {
            "captures/audit/panel-01-victory.png": (6, 1, 53156),
            "captures/audit/panel-02-defeat.png": (2, 1, 31017),
            "captures/audit/tanda25/results/result-match0.png": (4, 1, 20470),
            "captures/audit/tanda36/results/result-match0.png": (5, 3, 39875),
            "captures/audit/tanda37/results/result-match1.png": (1, 3, 13125),
            "captures/audit/result-live-20261209-150436-02.png": (2, 4, 8612),
        }
        for path, expected in cases.items():
            image = frame(path)
            if image is None:
                self.skipTest("needs OpenCV and the saved capture")
            self.assertEqual(self.ocr.read_result_stats(image), expected, path)

    def test_a_missed_zero_stays_unread(self):
        image = frame("captures/audit/tanda38/results/result-match2.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        self.assertIsNone(self.ocr.read_result_stats(image))


if __name__ == "__main__":
    unittest.main()
