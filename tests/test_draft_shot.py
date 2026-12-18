"""Draft screen read on a real-size 1920x1080 fixture, and the screen grab.

The fixture under `tests/fixtures/draft/` is a full 1920x1080 draft screen
with twelve named slots (six bans, three allies, three foes), its layout and
a template bank cropped from the screenshot itself. `tools/make_draft_fixture.py`
rebuilds it. The screen grab is tested with the grabber patched to the
fixture, so no test ever touches the real screen.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from vanta.core import draft_cli, draft_ocr, draft_reader, screencap

try:
    import numpy  # noqa: F401  # type: ignore
    from PIL import Image  # type: ignore
    HAVE_PIXELS = True
except ImportError:      # pragma: no cover - live extras are optional
    HAVE_PIXELS = False

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "draft")
SHOT = os.path.join(FIXTURE, "draft-1920.png")
LAYOUT = os.path.join(FIXTURE, "draft-layout.json")
BANK = os.path.join(FIXTURE, "draft-templates")

BANS = ["bull", "piper", "edgar", "colt", "rosa", "frank"]
ALLIES = ["shelly", "nita", "jessie"]
FOES = ["darryl", "bibi", "elprimo"]


class DraftShotFixtureTest(unittest.TestCase):
    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_the_fixture_is_a_full_hd_screen_with_twelve_slots(self):
        with Image.open(SHOT) as image:
            self.assertEqual(image.size, (1920, 1080))
        with open(LAYOUT, encoding="utf-8") as handle:
            layout = json.load(handle)
        self.assertEqual(len(layout["slots"]), 12)
        self.assertEqual(sorted(os.listdir(BANK)),
                         sorted(bid + ".png" for bid in BANS + ALLIES + FOES))

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_read_draft_reads_every_named_slot(self):
        result = draft_ocr.read_draft(SHOT, LAYOUT, BANK)
        self.assertEqual(result["status"], "ok", result.get("detail"))
        self.assertEqual(result["count"], 12)
        self.assertEqual(result["state"]["bans"], BANS)
        self.assertEqual(result["state"]["allies"], ALLIES)
        self.assertEqual(result["state"]["foes"], FOES)
        self.assertEqual(result["state"]["unknown"], [])
        self.assertTrue(all(slot["matched"] for slot in result["slots"]))
        self.assertIn("bans: Bull, Piper, Edgar, Colt, Rosa, Frank", result["text"])
        self.assertIn("allies: Shelly, Nita, Jessie", result["text"])
        self.assertIn("foes: Darryl, Bibi, El Primo", result["text"])

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_whose_turn_and_advice_after_the_bans(self):
        result = draft_ocr.read_draft(SHOT, LAYOUT, BANK)
        state = draft_reader.draft_state(result["text"])
        self.assertEqual(draft_reader.whose_turn(state, "ally"), "ally")
        self.assertEqual(draft_reader.whose_turn(state, "foe"), "foe")
        advice = draft_reader.live_advice(mock.MagicMock(), "gem_grab", None,
                                          result["text"])
        self.assertEqual(advice["turn"], "ally")
        self.assertEqual(advice["bans"][0], "Bull")
        self.assertEqual(advice["foes"], ["Darryl", "Bibi", "El Primo"])
        self.assertIn("live draft", draft_reader.format_live(advice))

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_a_shifted_layout_matches_nothing(self):
        with open(LAYOUT, encoding="utf-8") as handle:
            layout = json.load(handle)
        for slot in layout["slots"]:
            # Move every box clear of its tile (the tiles are 96 px tall).
            slot["rect"][0] = min(0.9, slot["rect"][0] + 0.12)
            slot["rect"][1] = min(0.9, slot["rect"][1] + 0.12)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "shifted.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(layout, handle)
            result = draft_ocr.read_draft(SHOT, path, BANK)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["state"]["bans"], [])
        self.assertEqual(result["state"]["allies"], [])
        self.assertEqual(result["state"]["foes"], [])
        self.assertFalse(any(slot["matched"] for slot in result["slots"]))

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_a_390_wide_rescale_never_names_the_wrong_brawler(self):
        expected = {}
        for side, names in (("bans", BANS), ("allies", ALLIES), ("foes", FOES)):
            for index, bid in enumerate(names):
                expected[(side, index)] = bid
        with tempfile.TemporaryDirectory() as tmp:
            small = os.path.join(tmp, "draft-390.png")
            with Image.open(SHOT) as image:
                image.resize((390, 219), Image.BILINEAR).save(small)
            result = draft_ocr.read_draft(small, LAYOUT, BANK)
        self.assertEqual(result["status"], "ok", result.get("detail"))
        for slot in result["slots"]:
            if slot["matched"]:
                self.assertEqual(slot["id"], expected[(slot["side"], slot["index"])],
                                 "a rescaled slot matched the wrong brawler")
        self.assertLessEqual(result["count"], 12)


class ScreenCapTest(unittest.TestCase):
    def test_parse_rect_accepts_whole_numbers_and_refuses_the_rest(self):
        self.assertEqual(screencap.parse_rect("0,0,1920,1080"), (0, 0, 1920, 1080))
        self.assertEqual(screencap.parse_rect(" 10, 20, 300, 200 "), (10, 20, 300, 200))
        for bad in ("", None, "1,2,3", "a,b,c,d", "-1,0,10,10", "0,0,0,10",
                    "0,0,10,-5", "1,2,3,4,5"):
            self.assertIsNone(screencap.parse_rect(bad), bad)

    def test_grab_region_refuses_a_bad_rectangle_before_any_grab(self):
        with mock.patch("PIL.ImageGrab.grab") as grab:
            path, error = screencap.grab_region((0, 0, 0, 10))
        self.assertEqual(path, "")
        self.assertIn("w > 0", error)
        grab.assert_not_called()

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow")
    def test_grab_region_saves_the_grabbed_image(self):
        with Image.open(SHOT) as image:
            grabbed = image.copy()
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "grab.png")
            with mock.patch("PIL.ImageGrab.grab", return_value=grabbed) as grab:
                path, error = screencap.grab_region((10, 20, 1920, 1080), target)
            self.assertEqual(error, "")
            self.assertEqual(path, target)
            self.assertTrue(os.path.isfile(target))
            grab.assert_called_once_with(bbox=(10, 20, 1930, 1100))
            with Image.open(target) as saved:
                self.assertEqual(saved.size, grabbed.size)

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow")
    def test_grab_region_without_a_rectangle_grabs_the_primary_monitor(self):
        with Image.open(SHOT) as image:
            grabbed = image.copy()
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "monitor.png")
            with mock.patch("PIL.ImageGrab.grab", return_value=grabbed) as grab:
                path, error = screencap.grab_region(None, target)
            self.assertEqual(error, "")
            self.assertTrue(os.path.isfile(path))
            grab.assert_called_once_with(bbox=None)

    def test_grab_region_reports_a_failed_grab(self):
        with mock.patch("PIL.ImageGrab.grab", side_effect=OSError("display locked")):
            path, error = screencap.grab_region(None)
        self.assertEqual(path, "")
        self.assertIn("display locked", error)


class DraftGrabCliTest(unittest.TestCase):
    def _run(self, argv, logs=None):
        out, err = io.StringIO(), io.StringIO()
        logs = logs or tempfile.gettempdir()
        with mock.patch.object(draft_cli, "logs_dir", return_value=logs), \
                mock.patch.object(draft_cli, "Learning", return_value=mock.MagicMock()):
            with redirect_stdout(out), redirect_stderr(err):
                code = draft_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_grab_flag_reads_the_grabbed_screen_like_shot(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(draft_cli.draft.path_in(tmp), "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "brawlers": {"shelly": {"tier": "S", "counters": ["bull"]}}}, handle)
            with mock.patch.object(draft_cli.screencap, "grab_region",
                                   return_value=(SHOT, "")) as grab:
                code, out, err = self._run(
                    ["--mode", "gem_grab", "--grab", "0,0,1920,1080",
                     "--layout", LAYOUT, "--templates", BANK], logs=tmp)
        self.assertEqual(code, 0, err)
        grab.assert_called_once_with((0, 0, 1920, 1080))
        self.assertIn("draft read · ok", out)
        self.assertIn("live draft", out)
        self.assertIn("bans: Bull, Piper, Edgar, Colt, Rosa, Frank", out)

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_grab_without_a_rectangle_grabs_the_primary_monitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(draft_cli.screencap, "grab_region",
                                   return_value=(SHOT, "")) as grab:
                code, out, _err = self._run(
                    ["--mode", "gem_grab", "--grab",
                     "--layout", LAYOUT, "--templates", BANK], logs=tmp)
        self.assertEqual(code, 0, out)
        grab.assert_called_once_with(None)
        self.assertIn("draft read · ok", out)

    def test_grab_flag_refuses_a_bad_rectangle(self):
        code, out, err = self._run(["--mode", "gem_grab", "--grab", "1,2,3"])
        self.assertEqual(code, 2)
        self.assertIn("bad --grab rectangle", err)
        self.assertEqual(out, "")

    def test_grab_flag_reports_a_failed_capture(self):
        with mock.patch.object(draft_cli.screencap, "grab_region",
                               return_value=("", "screen capture failed: display locked")):
            code, out, err = self._run(["--mode", "gem_grab", "--grab"])
        self.assertEqual(code, 1)
        self.assertIn("screen capture failed", err)
        self.assertEqual(out, "")
