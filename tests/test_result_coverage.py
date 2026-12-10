"""Real saved result frames: outcome, no-title panels and combat cards."""
import glob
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
        self.assertEqual(observation.signals.get("outcome_reason"),
                         "title_missing")

    def test_a_highlight_panel_is_result_by_its_buttons(self):
        image = frame("captures/audit/result-live-20261209-150056-01.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        observation = ScreenVision().read(image, bars=[])
        self.assertEqual(observation.screen, Screen.RESULT)
        self.assertIsNone(observation.signals.get("outcome"))
        self.assertEqual(observation.signals.get("outcome_reason"),
                         "title_missing")

    def test_a_live_respawn_frame_never_leaves_the_match(self):
        image = frame("captures/audit/result-live-20261209-010245-01.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        observation = ScreenVision().read(image, bars=[])
        hold = NodeHysteresis(frames=3, result_frames=5)
        hold.update(ScreenObservation(Screen.MATCH, 0.95, True,
                                      {"stage": "match"}), 0)
        for now in range(1, 8):
            self.assertEqual(hold.update(observation, now).screen, Screen.MATCH)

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

    def test_the_saved_debug_frames_never_invent_a_winner(self):
        folder = os.path.join(ROOT, "captures", "debug", "unknown")
        names = sorted(glob.glob(os.path.join(folder, "*.png")))
        if not names:
            self.skipTest("needs the saved debug frames")
        vision = ScreenVision()
        for name in names:
            image = frame(os.path.join("captures", "debug", "unknown",
                                       os.path.basename(name)))
            if image is None:
                self.skipTest("needs OpenCV and the saved capture")
            observation = vision.read(image, bars=[])
            outcome = observation.signals.get("outcome")
            if outcome is not None:
                # A winner is allowed only when the panel itself carries the
                # evidence; a title template alone is not enough.
                self.assertIn(observation.signals.get("outcome_reason"),
                              ("rank_only", "rank_delta"), name)

    def test_the_saved_no_outcome_frames_still_have_no_winner(self):
        folder = os.path.join(ROOT, "captures", "debug", "unknown")
        names = sorted(glob.glob(os.path.join(
            folder, "*-result_no_outcome.png")))
        if not names:
            self.skipTest("needs the saved debug frames")
        for name in names:
            image = frame(os.path.join("captures", "debug", "unknown",
                                       os.path.basename(name)))
            if image is None:
                self.skipTest("needs OpenCV and the saved capture")
            observation = ScreenVision().read(image, bars=[])
            if observation.screen != Screen.RESULT:
                # The farm's debug label is the phase that wrote the file, not
                # a promise: this session saved the "Players found 6/10"
                # matchmaking screen as result_no_outcome.  Only real result
                # panels are this test's data.
                continue
            outcome = observation.signals.get("outcome")
            if outcome is not None:
                self.assertIn(observation.signals.get("outcome_reason"),
                              ("rank_only", "rank_delta"), name)

    def test_a_draw_word_is_the_only_draw_evidence(self):
        self.assertEqual(result_outcome_from_text("DRAW"), "draw")
        self.assertEqual(result_outcome_from_text("VICTORY!"), "victory")
        self.assertEqual(result_outcome_from_text("DEFEAT"), "defeat")
        # A friend-request card cuts the title after VICTO on the saved
        # 1080p panels; the five letters are the word, not a substring guess.
        self.assertEqual(result_outcome_from_text("VICTO YsoRich request"),
                         "victory")
        self.assertEqual(result_outcome_from_text("DEFEA"), "defeat")
        self.assertIsNone(result_outcome_from_text("VICTOI"))
        self.assertIsNone(result_outcome_from_text("Most Damage"))
        self.assertIsNone(result_outcome_from_text("WITHDRAW"))
        self.assertIsNone(result_outcome_from_text("DRAWN"))
        self.assertIsNone(result_outcome_from_text(""))


class RealPopupPanelTest(unittest.TestCase):
    """The saved 1080p panels the plain edge match missed."""

    def test_a_friend_request_card_does_not_hide_a_victory(self):
        cases = ("captures/audit/tanda45/panels/result-03-early.png",
                 "captures/audit/tanda46/panels/result-01-early.png")
        for path in cases:
            image = frame(path)
            if image is None:
                self.skipTest("needs OpenCV and the saved capture")
            import cv2
            for resized in (False, True):
                sample = image
                if resized:
                    sample = cv2.resize(image, (1280, 720),
                                        interpolation=cv2.INTER_AREA)
                observation = ScreenVision().read(sample, bars=[])
                label = "%s at %s" % (path,
                                      "1280x720" if resized else "1920x1080")
                self.assertEqual(observation.screen, Screen.RESULT, label)
                self.assertEqual(observation.signals.get("outcome"),
                                 "victory", label)

    def test_a_showdown_rank_panel_reads_its_trophy_change(self):
        if not ocr_available(ROOT):
            self.skipTest("needs RapidOCR")
        image = frame("captures/audit/tanda_bb/panels/result-01-final.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        observation = ScreenVision().read(image, bars=[])
        self.assertEqual(observation.screen, Screen.RESULT)
        self.assertEqual(observation.signals.get("result_rank"), 4)
        self.assertEqual(observation.signals.get("result_trophy_delta"), -8)
        self.assertEqual(observation.signals.get("outcome"), "defeat")
        self.assertEqual(observation.signals.get("outcome_reason"),
                         "rank_delta")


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

    def test_a_zero_death_is_read_as_a_zero(self):
        image = frame("captures/audit/tanda38/results/result-match2.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        self.assertEqual(self.ocr.read_result_stats(image), (4, 0, 12573))

    def test_a_ring_glyph_is_the_zero_the_card_printed(self):
        self.assertEqual(NumberOCR._cell_value("。"), 0)
        self.assertEqual(NumberOCR._cell_value("o"), 0)
        self.assertEqual(NumberOCR._cell_value("0"), 0)
        self.assertEqual(NumberOCR._cell_value("12573"), 12573)
        self.assertIsNone(NumberOCR._cell_value("Unbeafable"))
        self.assertIsNone(NumberOCR._cell_value(""))

    def test_an_empty_card_stays_unread(self):
        image = frame("captures/audit/tanda23/results/result-match2.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        self.assertIsNone(self.ocr.read_result_stats(image))

    def test_a_showdown_rank_panel_without_delta_reads_defeat(self):
        # A live 1280 rank panel: "Rank: 4" is printed, the trophy change is
        # not readable.  Rank 1 is the only win; rank 4 is a defeat.
        image = frame("captures/session-20261210/"
                      "state-20261210-045249-018-result.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        observation = ScreenVision().read(image, bars=[])
        self.assertEqual(observation.screen, Screen.RESULT)
        self.assertEqual(observation.signals.get("outcome"), "defeat")
        self.assertEqual(observation.signals.get("result_rank"), 4)


if __name__ == "__main__":
    unittest.main()
