"""The farm overlay: one snapshot, one renderer, no visible window."""
import json
import os
import tempfile
import unittest

from vanta.core import farm
from vanta.core.farmstats import FarmSession
from vanta.core.overlay import CANVAS_H, CANVAS_W, CARD_H, CARD_W, render, render_preview


def stats():
    return {
        "status": "playing",
        "brawler": "Bull",
        "wins": 143,
        "losses": 59,
        "win_rate": 71,
        "trophies": 729,
        "kills": 104,
        "deaths": 22,
        "damage": 2490169,
        "mastery": 483,
        "mastery_start": 116,
        "mastery_target": 1000,
        "elapsed": 20684,
    }


class FarmSessionTest(unittest.TestCase):
    def test_a_session_counts_only_its_own_rows_and_publishes_them(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            ledger.start("old", "old", 0.0)
            ledger.finish(1.0, reason="old")
            session = FarmSession(root, ledger, 100.0)
            session.note_cups(1000)
            session.note_cups(1008)
            session.note_mastery(157)
            session.note_mastery(163)

            first = ledger.start("bull", "Brawl Ball", 100.0,
                                 trophies_before=1000)
            first.result = "victory"
            first.trophies_after = 1008
            first.trophy_delta = 8
            first.kills = 5
            first.deaths = 2
            first.damage = 1200.0
            ledger.finish(130.0, panel=True)

            second = ledger.start("bull", "Brawl Ball", 131.0,
                                  trophies_before=1008)
            second.result = "defeat"
            second.kills = 1
            second.deaths = 3
            second.damage = 400.0
            ledger.finish(160.0, panel=True)

            snapshot = session.snapshot(160.0)
            self.assertEqual(snapshot["matches"], 2)
            self.assertEqual(snapshot["wins"], 1)
            self.assertEqual(snapshot["losses"], 1)
            self.assertEqual(snapshot["win_rate"], 50)
            self.assertEqual(snapshot["trophies"], 8)
            self.assertEqual(snapshot["kills"], 6)
            self.assertEqual(snapshot["deaths"], 5)
            self.assertEqual(snapshot["damage"], 1600)
            self.assertEqual(snapshot["mastery"], 163)
            self.assertEqual(snapshot["mastery_start"], 157)
            self.assertEqual(snapshot["elapsed"], 60)
            self.assertEqual(snapshot["combat_reads"], 2)
            self.assertEqual(snapshot["cup_reads"], 1)

            self.assertTrue(session.write(160.0))
            with open(session.path, encoding="utf-8") as handle:
                saved = json.load(handle)
            self.assertEqual(saved["wins"], 1)
            self.assertEqual(saved["mastery"], 163)

    def test_unknown_combat_stays_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            session = FarmSession(root, ledger, 10.0)
            record = ledger.start("bull", "Brawl Ball", 10.0)
            record.result = "defeat"
            ledger.finish(20.0, panel=True)
            data = session.snapshot(20.0)
            self.assertIsNone(data["kills"])
            self.assertIsNone(data["deaths"])
            self.assertIsNone(data["damage"])
            self.assertIsNone(data["trophies"])

    def test_the_open_result_panel_is_already_on_the_card(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = farm.MatchLedger(root)
            session = FarmSession(root, ledger, 10.0)
            record = ledger.start("bull", "Brawl Ball", 10.0)
            record.panel = True
            record.kills = 2
            record.deaths = 4
            record.damage = 8612.0
            data = session.snapshot(20.0)
            self.assertEqual(data["kills"], 2)
            self.assertEqual(data["deaths"], 4)
            self.assertEqual(data["damage"], 8612)


class RenderTest(unittest.TestCase):
    def test_the_card_keeps_its_design_size_and_its_fields(self):
        image = render(stats(), 2)
        self.assertEqual(image.size, (CANVAS_W, CANVAS_H))
        self.assertEqual(CARD_W, 420)
        self.assertEqual(CARD_H, 404)
        # The card is opaque in its middle, and the canvas corners are not.
        self.assertGreater(image.getpixel((CANVAS_W // 2, CANVAS_H // 2))[3], 200)
        self.assertEqual(image.getpixel((0, 0))[3], 0)

    def test_a_preview_over_a_portrait_frame_keeps_the_frame_size(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            background = os.path.join(folder, "frame.png")
            Image.new("RGB", (720, 1280), (20, 30, 40)).save(background)
            image = render_preview(stats(), background, x=24, y=40)
            self.assertEqual(image.size, (720, 1280))
            # The card covers the point below its top-left corner.
            self.assertNotEqual(image.getpixel((30, 50)), (20, 30, 40, 255))

    def test_missing_numbers_render_as_dashes_without_breaking(self):
        empty = {"status": "stopped", "brawler": "", "wins": 0,
                 "losses": 0, "trophies": None, "kills": None,
                 "damage": None, "mastery": None, "elapsed": None}
        image = render(empty, 1)
        self.assertEqual(image.size, (CANVAS_W, CANVAS_H))


if __name__ == "__main__":
    unittest.main()
