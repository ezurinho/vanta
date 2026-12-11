"""Behaviour tests for the OCR fallbacks and the overlay renderer.

The real readers need captured frames and optional engines.  These tests use
small synthetic frames and stubbed recognizer text to exercise the agreement,
fallback and formatting paths that must not guess.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

from vanta.core import overlay
from vanta.core.ocr import NumberOCR, brawler_key


def frame(height=1080, width=1920):
    return np.full((height, width, 3), 80, dtype=np.uint8)


class NumberOCRHelpersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ocr = NumberOCR(self.tmp.name, runner=lambda _path: "",
                             folder=os.path.join(self.tmp.name, "ocr"))

    def test_brawler_names_keep_letters_and_digits(self):
        self.assertEqual(brawler_key("  Mr. P "), "mrp")
        self.assertEqual(self.ocr.read_pick_brawler(None), None)
        with mock.patch.object(self.ocr, "_frame_items", return_value=[
                (0.1, 0.20, 0.25, 0.30, "Bull"),
                (0.1, 0.40, 0.25, 0.50, "Bull")]):
            self.assertEqual(self.ocr.read_pick_brawler(frame()), "bull")
        with mock.patch.object(self.ocr, "_frame_items", return_value=[
                (0.1, 0.20, 0.25, 0.30, "Bull"),
                (0.1, 0.40, 0.25, 0.50, "Bibi")]):
            self.assertIsNone(self.ocr.read_pick_brawler(frame()))

    def test_number_parsers_reject_noise_and_keep_signs(self):
        parse_total = NumberOCR._parse_total
        self.assertEqual(parse_total(" 1,234 "), 1234)
        self.assertIsNone(parse_total("0"))
        self.assertIsNone(parse_total("100001"))
        self.assertIsNone(parse_total("1.2k"))
        cell = NumberOCR._cell_value
        self.assertEqual(cell("1,234"), 1234)
        self.assertEqual(cell("oO。"), 0)
        self.assertIsNone(cell("12a"))
        self.assertIsNone(cell(""))
        self.assertIsNone(cell("x"))
        self.assertEqual(self.ocr._parse("+12", signed=True), 12)
        self.assertEqual(self.ocr._parse("-12", signed=True), -12)
        self.assertIsNone(self.ocr._parse("-12", signed=False))
        self.assertIsNone(self.ocr._parse("", signed=False))
        self.assertIsNone(self.ocr._parse("abc", signed=False))

    def test_card_tuple_orders_by_rows_and_checks_limits(self):
        order = NumberOCR._result_card_tuple
        self.assertEqual(order([(2, 40, 10), (5, 10, 10), (900, 5, 50)]),
                         (5, 2, 900))
        self.assertIsNone(order([(1, 0, 0), (2, 0, 0)]))
        self.assertIsNone(order([(100, 0, 0), (2, 0, 0), (3, 0, 1)]))
        self.assertIsNone(order([(1, 0, 0), (2, 0, 0), (3_000_000, 0, 1)]))

    def test_rapid_text_and_values_skip_malformed_items(self):
        result = [([[10, 2], [20, 2], [20, 8], [10, 8]], "12"),
                  ([[40, 2], [50, 2], [50, 8], [40, 8]], "34"),
                  (None, "99"), None]
        self.assertEqual(self.ocr._rapid_text(result), "1234")
        with mock.patch.object(self.ocr, "_rapid", return_value=result):
            values = self.ocr._rapid_card_values("card.png")
        self.assertEqual([(12, 10.0, 2.0), (34, 40.0, 2.0)], values)
        self.assertEqual(self.ocr._rapid_text(None), "")

    def test_empty_and_tight_crops_do_not_crash(self):
        self.assertIsNone(self.ocr._crop(None, (0, 0, 1, 1)))
        tiny = np.zeros((1, 1, 3), dtype=np.uint8)
        self.assertIsNotNone(self.ocr._crop(tiny, (0.9, 0.9, 1.0, 1.0)))
        with mock.patch("os.makedirs", side_effect=OSError("denied")):
            self.assertIsNone(self.ocr._save(
                mock.Mock(), "lobby", 0))
        self.assertIn("denied", self.ocr.last_error)

    def test_total_agreement_cache_and_disagreement(self):
        values = [1234, 1234]
        with mock.patch.object(self.ocr, "_total_value",
                               side_effect=lambda _path: values.pop(0)):
            self.assertEqual(self.ocr.read_total(frame()), 1234)
        self.assertEqual(len(self.ocr.last_crops), 2)
        self.assertEqual(self.ocr.read_total(frame()), 1234)  # cached
        other = NumberOCR(self.tmp.name, runner=lambda _path: "")
        answers = iter((1, 2))
        with mock.patch.object(other, "_total_value",
                               side_effect=lambda _path: next(answers)):
            self.assertIsNone(other.read_total(frame()))
        self.assertIn("no total agreement", other.last_reason)

    def test_total_value_prefers_rapid_and_falls_back_to_windows(self):
        path = os.path.join(self.tmp.name, "crop.png")
        with mock.patch.object(self.ocr, "_rapid",
                               return_value=[[[0, 0], "1,234"]]), \
                mock.patch.object(self.ocr, "_windows_ocr") as windows:
            self.assertEqual(self.ocr._total_value(path), 1234)
        windows.assert_not_called()
        with mock.patch.object(self.ocr, "_rapid", return_value=None), \
                mock.patch.object(self.ocr, "_windows_ocr", return_value="9 999"):
            self.assertEqual(self.ocr._total_value(path), 9999)
        with mock.patch.object(self.ocr, "_rapid", return_value=[
                [[[0, 0], "1"]], [[[0, 0], "2"]]]):
            self.assertIsNone(self.ocr._total_value(path))

    def test_brawler_grid_needs_one_plate_and_a_confirmation(self):
        items = [(0.50, 0.20, 0.60, 0.24, "Bull"),
                 (0.42, 0.20, 0.46, 0.24, "123"),
                 (0.30, 0.20, 0.40, 0.24, "999")]
        with mock.patch.object(self.ocr, "_frame_items", return_value=items), \
                mock.patch.object(self.ocr, "_grid_confirm", return_value=True):
            self.assertEqual(self.ocr.read_brawler_grid(frame()), {"bull": 123})
        with mock.patch.object(self.ocr, "_frame_items", return_value=items), \
                mock.patch.object(self.ocr, "_grid_confirm", return_value=False):
            self.assertEqual(self.ocr.read_brawler_grid(frame()), {})
        self.assertEqual(self.ocr.read_brawler_grid(None), {})
        with mock.patch.object(self.ocr, "_frame_items", return_value=[
                (0.50, 0.20, 0.60, 0.24, "Bull"),
                (0.30, 0.20, 0.40, 0.24, "123")]):
            self.assertEqual(self.ocr.read_brawler_grid(frame()), {})

    def test_grid_confirm_matches_digits_and_reports_a_miss(self):
        with mock.patch.object(self.ocr, "_rapid_line", return_value=["123"]):
            self.assertTrue(self.ocr._grid_confirm(
                frame(200, 200), (0.4, 0.4, 0.6, 0.5), 123))
        with mock.patch.object(self.ocr, "_rapid_line", return_value=["999"]), \
                mock.patch.object(self.ocr, "_grid_split_confirm",
                                  return_value=False):
            self.assertFalse(self.ocr._grid_confirm(
                frame(200, 200), (0.4, 0.4, 0.6, 0.5), 123))
        self.assertIn("did not confirm", self.ocr.last_reason)

    def test_mastery_needs_the_slash_and_the_range(self):
        self.assertEqual(self.ocr.read_mastery(None), None)
        text = ["157 / 1000", "158 / 1000"]
        with mock.patch.object(self.ocr, "_recognize",
                               side_effect=lambda _p, _k: text.pop(0)):
            self.assertEqual(self.ocr.read_mastery(frame()), 157)
        text = ["1500 / 1000", "2000 / 1000"]
        with mock.patch.object(self.ocr, "_recognize",
                               side_effect=lambda _p, _k: text.pop(0)):
            self.assertIsNone(self.ocr.read_mastery(frame()))

    def test_result_card_agreement_cache_and_cell_fallback(self):
        self.ocr.runner = lambda _p: "5 2 1200"
        self.assertEqual(self.ocr.read_result_stats(frame()), (5, 2, 1200))
        self.assertEqual(self.ocr.read_result_stats(frame()), (5, 2, 1200))
        other = NumberOCR(self.tmp.name, runner=lambda _p: "5 2 1200")
        other._recognize = mock.Mock(side_effect=["5 2 1200", "5 2 1199"])
        other.runner = mock.Mock(side_effect=["5 2 1200", "5 2 1199"])
        other._result_stats_cells = mock.Mock(return_value=(1, 2, 3))
        self.assertEqual(other.read_result_stats(frame()), (1, 2, 3))
        other2 = NumberOCR(self.tmp.name, runner=lambda _p: "5 2")
        other2._result_stats_cells = mock.Mock(return_value=None)
        self.assertIsNone(other2.read_result_stats(frame()))
        self.assertIn("did not agree", other2.last_reason)

    def test_legacy_result_regions_run_on_a_small_frame(self):
        with mock.patch.object(NumberOCR, "_rapid_available",
                               staticmethod(lambda: False)), \
                mock.patch.object(self.ocr, "_read",
                                  side_effect=[5, 2, 1200]):
            self.ocr.runner = None
            self.assertEqual(self.ocr.read_result_stats(frame(720, 1280)),
                             (5, 2, 1200))
        with mock.patch.object(self.ocr, "_read",
                               side_effect=[5, -1, 1200]):
            self.assertIsNone(self.ocr._result_stats_regions(frame(720, 1280)))

    def test_result_cells_and_delta_use_the_real_crop(self):
        with mock.patch.object(self.ocr, "_recognize",
                               side_effect=lambda _p, _k: "3"), \
                mock.patch.object(self.ocr, "_cell_value",
                                  side_effect=lambda text: int(text)):
            self.assertEqual(self.ocr._result_stats_cells(
                frame(), (0.0, 0.0, 0.2, 0.2)), (3, 3, 3))
        with mock.patch.object(self.ocr, "_recognize",
                               side_effect=["+10", "+10"]):
            self.assertEqual(self.ocr.read_result_delta(frame()), 10)

    def test_encoder_helpers_cover_both_image_shapes(self):
        crop = self.ocr._crop(frame(), (0.1, 0.1, 0.2, 0.2))
        self.assertGreater(len(self.ocr._images(crop, "lobby")), 1)
        self.assertGreater(len(self.ocr._images(crop, "mastery")), 1)
        self.assertGreater(len(self.ocr._images(crop, "result_kills")), 1)
        self.assertGreater(len(self.ocr._images(crop, "result_deaths")), 1)
        self.assertGreater(len(self.ocr._images(crop, "result_damage")), 1)
        self.assertGreater(len(self.ocr._images(crop, "other")), 1)
        self.assertEqual(self.ocr._windows_ocr("absent.png"), "")

    def test_bad_brawler_name_input_is_empty(self):
        self.assertEqual(brawler_key(None), "")
        self.assertEqual(self.ocr._rapid_text([]), "")


class OverlayHelpersTest(unittest.TestCase):
    def test_formatters_name_the_unknown(self):
        self.assertEqual(overlay.fmt_int(None), "—")
        self.assertEqual(overlay.fmt_int("bad"), "—")
        self.assertEqual(overlay.fmt_int(1234567), "1,234,567")
        self.assertEqual(overlay.fmt_signed(None), "—")
        self.assertEqual(overlay.fmt_signed(0), "0")
        self.assertEqual(overlay.fmt_signed(12), "+12")
        self.assertEqual(overlay.fmt_signed(-12), "-12")
        self.assertEqual(overlay.fmt_elapsed(None), "0:00:00")
        self.assertEqual(overlay.fmt_elapsed(3661), "1:01:01")
        self.assertEqual(overlay.fmt_elapsed(-5), "0:00:00")

    def test_status_and_stat_rows_take_every_branch(self):
        self.assertEqual(overlay._status({"status": "playing"}),
                         ("Playing", overlay.LIME))
        self.assertEqual(overlay._status({"status": "paused"}),
                         ("Paused", overlay.AMBER))
        self.assertEqual(overlay._status({}), ("Stopped", overlay.DIM))
        rows = overlay.stat_rows(None)
        self.assertEqual(rows[0][2], "0")
        self.assertEqual(rows[1][2], "—")
        full = overlay.stat_rows({
            "wins": 2, "losses": 1, "trophies": -3, "kills": 4,
            "deaths": 1, "damage": 900, "mastery": 400,
            "mastery_start": 100, "elapsed": 61,
            "brawler_trophies": 25})
        self.assertEqual(full[1][7], overlay.RED)
        self.assertEqual(full[3][2], "25")
        self.assertIsNone(full[3][4])
        trophy = overlay.stat_rows({"wins": 1, "losses": 0,
                                    "trophies": 2, "mastery": None})
        self.assertEqual(trophy[1][7], overlay.AMBER)
        self.assertEqual(trophy[2][6], "—")
        self.assertEqual(trophy[3][6], "—")
        self.assertEqual(trophy[4][2], "0:00:00")

    def test_render_accepts_missing_values_and_every_status(self):
        with tempfile.TemporaryDirectory() as folder:
            for status in ("playing", "paused", "stopped"):
                image = overlay.render({"status": status, "matches": 3,
                                        "decided": 1, "combat_reads": 1,
                                        "cup_reads": 0, "brawler": "Bull",
                                        "wins": 0, "losses": 0})
                self.assertEqual(image.size, (overlay.CANVAS_W, overlay.CANVAS_H))
            empty = overlay.render(None, 1)
            self.assertEqual(empty.size, (overlay.CANVAS_W, overlay.CANVAS_H))
            self.assertFalse(os.path.exists(os.path.join(folder, "x")))
            card = overlay.render_preview({"status": "playing"}, None)
            self.assertEqual(card.size, (overlay.CANVAS_W, overlay.CANVAS_H))

    def test_preview_over_a_frame_and_cli_output(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            background = os.path.join(folder, "frame.png")
            Image.new("RGB", (640, 480), (10, 20, 30)).save(background)
            image = overlay.render_preview({"status": "playing"}, background,
                                           x=30, y=40)
            self.assertEqual(image.size, (640, 480))
            stats = os.path.join(folder, "stats.json")
            with open(stats, "w", encoding="utf-8") as handle:
                json.dump({"status": "paused", "brawler": "Bibi"}, handle)
            out = os.path.join(folder, "card.png")
            self.assertEqual(overlay.main(["--root", folder, "--stats", stats,
                                           "--out", out, "--background",
                                           background]), 0)
            self.assertTrue(os.path.isfile(out))
            self.assertEqual(Image.open(out).size, (640, 480))

    def test_load_stats_refuses_other_json_and_reports_ledger(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "stats.json")
            self.assertEqual(overlay.load_stats(path), {})
            with open(path, "w", encoding="utf-8") as handle:
                json.dump([1, 2], handle)
            self.assertEqual(overlay.load_stats(path), {})
            data = overlay.stats_from_ledger(folder)
            self.assertEqual(data["status"], "stopped")
            self.assertEqual(data["source"], "vanta-farm-preview")

    @unittest.skipIf(os.name == "nt", "user32 exists on Windows")
    def test_windows_guards_are_safe_off_windows(self):
        self.assertIsNone(overlay._win32())
        self.assertTrue(overlay._foreground_is(1))
        self.assertTrue(overlay._parent_alive(0))
        self.assertTrue(overlay._parent_alive(os.getpid()))
        item = overlay.LayeredOverlay("x.json")
        item._show()
        item._hide()
        item._place(1, 2)
        with self.assertRaises(RuntimeError):
            overlay.LayeredOverlay("x.json")._style()

    def test_overlay_log_and_ticks_do_not_need_a_window(self):
        with tempfile.TemporaryDirectory() as folder:
            stats = os.path.join(folder, "stats.json")
            item = overlay.LayeredOverlay(stats)
            item._log("hello")
            with open(item._log_path, encoding="utf-8") as handle:
                self.assertIn("hello", handle.read())
            root = mock.Mock()
            item.root = root
            with mock.patch.object(overlay, "_parent_alive",
                                   return_value=False):
                item._tick()
            root.quit.assert_called_once()
            root.reset_mock()
            item._parent_alive = None
            item._deadline = time.monotonic() - 1
            with mock.patch.object(overlay, "_parent_alive",
                                   return_value=True):
                item._tick()
            root.quit.assert_called_once()
            root.reset_mock()
            item._deadline = 0
            item._last_stats = {}
            item._game_window = None
            with mock.patch.object(overlay, "_parent_alive",
                                   return_value=True), \
                    mock.patch.object(overlay, "_game_window",
                                      return_value=None):
                item._tick()
            item._hide()
            root.after.assert_called()

    def test_overlay_tick_places_and_hides_over_a_game(self):
        with tempfile.TemporaryDirectory() as folder:
            item = overlay.LayeredOverlay(os.path.join(folder, "stats.json"),
                                          x=5, y=6)
            root = mock.Mock()
            item.root = root
            item._last_stats = {}
            game = (123, (10, 20, 800, 700))
            with mock.patch.object(overlay, "_parent_alive",
                                   return_value=True), \
                    mock.patch.object(overlay, "_game_window",
                                      return_value=game), \
                    mock.patch.object(overlay, "_foreground_is",
                                      return_value=True), \
                    mock.patch.object(item, "_place") as place:
                item._tick()
            place.assert_called_once_with(5, 6)
            with mock.patch.object(overlay, "_parent_alive",
                                   return_value=True), \
                    mock.patch.object(overlay, "_game_window",
                                      return_value=game), \
                    mock.patch.object(overlay, "_foreground_is",
                                      return_value=False), \
                    mock.patch.object(item, "_hide") as hide:
                item._tick()
            hide.assert_called_once()
            small = (123, (0, 0, 100, 100))
            with mock.patch.object(overlay, "_parent_alive",
                                   return_value=True), \
                    mock.patch.object(overlay, "_game_window",
                                      return_value=small), \
                    mock.patch.object(overlay, "_foreground_is",
                                      return_value=True), \
                    mock.patch.object(item, "_place") as place:
                item._tick()
            place.assert_called_once_with(22, 40)

    def test_spawn_overlay_is_off_by_env_and_platform(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"VANTA_OVERLAY": "0"}):
                self.assertIsNone(overlay.spawn_overlay(folder))
            if os.name != "nt":
                self.assertIsNone(overlay.spawn_overlay(folder))


if __name__ == "__main__":
    unittest.main()
