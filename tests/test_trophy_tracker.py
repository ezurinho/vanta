"""Real trophy frames: the account total, the grid and the tracker fields."""
import os
import tempfile
import unittest

from vanta.core import farm
from vanta.core.farmstats import FarmSession
from vanta.core.ocr import NumberOCR, ocr_available
from vanta.core.overlay import stat_rows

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


class RealTrophyFrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ocr_available(ROOT):
            raise unittest.SkipTest("needs RapidOCR")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ocr = NumberOCR(ROOT, folder=os.path.join(cls.tmp.name, "ocr"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_lobby_pill_is_the_account_total(self):
        cases = {
            "captures/audit/profile3.png": 15710,
            "captures/audit/_lobby2.jpg": 15661,
            "captures/audit/tanda38/trophies/trophy-before-manual.png": 15661,
        }
        for path, expected in cases.items():
            image = frame(path)
            if image is None:
                self.skipTest("needs OpenCV and the saved capture")
            self.assertEqual(self.ocr.read_total(image), expected, path)

    def test_a_result_panel_is_not_a_trophy_total(self):
        image = frame("captures/audit/result-live-20261209-150436-02.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        self.assertIsNone(self.ocr.read_total(image))

    def test_the_grid_reads_the_card_beside_each_name(self):
        image = frame("captures/audit/brawler_grid.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        found = self.ocr.read_brawler_grid(image)
        # BEA's cup touches its first digit: the fixed crop read `i5`, and
        # the column split is what makes 115 readable.  A name with no
        # confirmed count (ALLI) stays out: the map is exact, not filled in.
        self.assertEqual(found, {"bull": 163, "8bit": 201, "bolt": 334,
                                 "barley": 273, "berry": 203, "bo": 95,
                                 "brock": 72, "bea": 115})
        self.assertNotIn("alli", found)

    def test_a_pick_grid_keeps_the_picked_brawler(self):
        image = frame(
            "captures/states/state-20261209-092726-001-brawler_select.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        found = self.ocr.read_brawler_grid(image)
        self.assertEqual(found.get("bull"), 119)
        self.assertEqual(found.get("carl"), 170)

    def test_a_brawler_detail_card_yields_no_grid_map(self):
        image = frame(
            "captures/states/state-20261209-093519-010-brawler_select.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        self.assertEqual(self.ocr.read_brawler_grid(image), {})

    def test_the_detail_card_names_the_picked_brawler(self):
        image = frame(
            "captures/states/state-20261209-093519-010-brawler_select.png")
        if image is None:
            self.skipTest("needs OpenCV and the saved capture")
        self.assertEqual(self.ocr.read_pick_brawler(image), "bull")


class SessionTrophyTest(unittest.TestCase):
    def test_the_session_count_is_one_subtraction(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            session = FarmSession(root, ledger, 100.0)
            session.note_cups(1000)
            self.assertEqual(session.snapshot(101.0)["trophies"], 0)
            session.note_cups(1010)
            self.assertEqual(session.snapshot(102.0)["trophies"], 10)
            session.note_cups(998)
            self.assertEqual(session.snapshot(103.0)["trophies"], -2)

    def test_a_row_delta_never_replaces_the_total_difference(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            session = FarmSession(root, ledger, 100.0)
            session.note_cups(1000)
            record = ledger.start("bull", "Brawl Ball", 100.0,
                                  trophies_before=1000)
            record.result = "victory"
            record.trophies_after = 1050
            record.trophy_delta = 50
            ledger.finish(130.0, panel=True)
            session.note_cups(1004)
            self.assertEqual(session.snapshot(130.0)["trophies"], 4)

    def test_an_unread_total_stays_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            session = FarmSession(root, ledger, 10.0)
            record = ledger.start("bull", "Brawl Ball", 10.0)
            record.result = "victory"
            record.trophies_after = 1008
            record.trophy_delta = 8
            ledger.finish(20.0, panel=True)
            self.assertIsNone(session.snapshot(20.0)["trophies"])

    def test_the_brawler_count_and_the_mastery_stay_apart(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            session = FarmSession(root, ledger, 10.0)
            session.note_brawler("bull")
            session.note_mastery(157)
            session.note_grid_trophies({"bull": 163, "carl": 170})
            data = session.snapshot(20.0)
            self.assertEqual(data["brawler"], "Bull")
            self.assertEqual(data["brawler_trophies"], 163)
            self.assertEqual(data["mastery"], 157)
            self.assertEqual(data["brawler_trophies_map"]["carl"], 170)

    def test_another_brawler_does_not_borrow_a_count(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            session = FarmSession(root, ledger, 10.0)
            session.note_brawler("bull")
            session.note_grid_trophies({"carl": 170})
            data = session.snapshot(20.0)
            self.assertIsNone(data["brawler_trophies"])
            self.assertEqual(data["brawler_trophies_map"], {"carl": 170})


class OverlayLabelTest(unittest.TestCase):
    def test_a_real_trophy_count_replaces_the_mastery_pair(self):
        rows = stat_rows({"brawler_trophies": 163, "mastery": 157,
                          "mastery_start": 150})
        labels = [cell for row in rows for cell in row if isinstance(cell, str)]
        self.assertIn("Brawler Trophies", labels)
        self.assertNotIn("Mastery", labels)
        self.assertNotIn("Starting Mastery", labels)

    def test_without_a_trophy_count_the_mastery_pair_returns(self):
        rows = stat_rows({"brawler_trophies": None, "mastery": 157,
                          "mastery_start": 150})
        labels = [cell for row in rows for cell in row if isinstance(cell, str)]
        self.assertIn("Starting Mastery", labels)
        self.assertIn("Mastery", labels)
        self.assertNotIn("Brawler Trophies", labels)


if __name__ == "__main__":
    unittest.main()
