"""Draft screen read: template matching on a synthetic draft screenshot."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from vanta.core import draft_cli, draft_ocr

try:
    import numpy  # noqa: F401  # type: ignore
    from PIL import Image, ImageDraw  # type: ignore
    HAVE_PIXELS = True
except ImportError:      # pragma: no cover - live extras are optional
    HAVE_PIXELS = False

LAYOUT = {
    "schema": 1,
    "slots": [
        {"side": "bans", "index": 0, "rect": [0.05, 0.10, 0.10, 0.10]},
        {"side": "allies", "index": 0, "rect": [0.05, 0.80, 0.10, 0.10]},
        {"side": "foes", "index": 0, "rect": [0.85, 0.80, 0.10, 0.10]},
    ],
}


def _pattern(seed: int, size=(120, 120)):
    """A distinct two-tone tile per 'name' so matching is decidable."""
    image = Image.new("L", size, 20 + seed * 40)
    draw = ImageDraw.Draw(image)
    for i in range(0, size[0], 15 + seed):
        draw.rectangle([i, 0, i + 8, size[1] // 2 + (i * seed) % 50], fill=200 - seed * 20)
    draw.ellipse([size[0] // 4, size[1] // 3, size[0] // 2, size[1] - 10], outline=230, width=4 + seed)
    return image


def _build(tmp, layout=LAYOUT):
    """Write a synthetic 1000x600 screenshot, a layout and a 2-name bank."""
    shot = os.path.join(tmp, "shot.png")
    frame = Image.new("L", (1000, 600), 10)
    names = {0: "shelly", 1: "piper"}
    for slot, seed in ((layout["slots"][0], 0), (layout["slots"][2], 1)):
        x, y, w, h = slot["rect"]
        tile = _pattern(seed, (100, 60)).resize((int(w * 1000), int(h * 600)))
        frame.paste(tile, (int(x * 1000), int(y * 600)))
    frame.save(shot)
    bank = os.path.join(tmp, "draft-templates")
    os.makedirs(bank, exist_ok=True)
    for seed, bid in names.items():
        tile = _pattern(seed, (100, 60)).resize((int(0.10 * 1000), int(0.10 * 600)))
        tile.save(os.path.join(bank, bid + ".png"))
    layout_path = os.path.join(tmp, "draft-layout.json")
    with open(layout_path, "w", encoding="utf-8") as handle:
        json.dump(layout, handle)
    return shot, layout_path, bank


class DraftOcrTest(unittest.TestCase):
    def test_normalise_layout_keeps_known_sides_and_rects(self):
        raw = {"slots": [
            {"side": "bans", "index": 0, "rect": [0.05, 0.10, 0.10, 0.10]},
            {"side": "old", "rect": [0.1, 0.1, 0.1, 0.1]},
            {"side": "foes", "rect": [0.9, 0.1]},
            {"side": "allies", "rect": ["x", 0, 1, 1]},
        ]}
        layout = draft_ocr.normalise_layout(raw)
        self.assertEqual(len(layout["slots"]), 1)
        self.assertEqual(layout["slots"][0]["side"], "bans")
        self.assertEqual(draft_ocr.empty_layout()["slots"], [])

    def test_load_layout_reports_why_there_is_none(self):
        layout, error = draft_ocr.load_layout(None, None)
        self.assertEqual(layout["slots"], [])
        self.assertTrue(error)
        with tempfile.TemporaryDirectory() as tmp:
            layout, error = draft_ocr.load_layout(os.path.join(tmp, "missing.json"))
            self.assertTrue(error)
            with open(os.path.join(tmp, "bad.json"), "w", encoding="utf-8") as handle:
                handle.write("{not json")
            layout, error = draft_ocr.load_layout(os.path.join(tmp, "bad.json"))
            self.assertIn("unreadable", error)

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_read_draft_finds_the_two_planted_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            shot, layout_path, bank = _build(tmp)
            result = draft_ocr.read_draft(shot, layout_path, bank)
        self.assertEqual(result["status"], "ok", result.get("detail"))
        self.assertEqual(result["state"]["bans"], ["shelly"])
        self.assertEqual(result["state"]["foes"], ["piper"])
        self.assertEqual(result["state"]["allies"], [])
        self.assertEqual(result["count"], 2)
        self.assertIn("bans: Shelly", result["text"])
        self.assertIn("foes: Piper", result["text"])
        matched = [slot["matched"] for slot in result["slots"]]
        self.assertEqual(matched, [True, False, True])

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_read_draft_does_not_match_a_shifted_or_empty_slot(self):
        with tempfile.TemporaryDirectory() as tmp:
            shot, _layout, bank = _build(tmp)
            layout = {"slots": [
                {"side": "allies", "index": 0, "rect": [0.30, 0.30, 0.10, 0.10]},
                {"side": "foes", "index": 0, "rect": [0.85, 0.80, 0.10, 0.10]},
            ]}
            path = os.path.join(tmp, "l.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(layout, handle)
            result = draft_ocr.read_draft(shot, path, bank)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["state"]["allies"], [])
        self.assertEqual(result["state"]["foes"], ["piper"])
        self.assertFalse(result["slots"][0]["matched"])

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_read_draft_without_a_bank_says_so_and_returns_no_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            shot, layout_path, _bank = _build(tmp)
            empty = os.path.join(tmp, "empty-bank")
            os.makedirs(empty, exist_ok=True)
            result = draft_ocr.read_draft(shot, layout_path, empty)
        self.assertEqual(result["status"], "no-templates")
        self.assertEqual(result["state"]["foes"], [])
        self.assertIn("make_draft_templates", result["detail"])

    def test_read_draft_without_a_layout_says_so(self):
        result = draft_ocr.read_draft("/nowhere/shot.png", None, None)
        self.assertEqual(result["status"], "no-layout")
        self.assertTrue(result["detail"])
        self.assertEqual(result["count"], 0)

    def test_format_read_prints_status_and_slots(self):
        text = draft_ocr.format_read({
            "status": "ok", "detail": "",
            "slots": [{"side": "bans", "index": 0, "id": "shelly"},
                      {"side": "foes", "index": 1, "id": ""}],
            "text": "bans: Shelly\nfoes: Piper"})
        self.assertIn("draft read · ok", text)
        self.assertIn("bans 1: Shelly", text)
        self.assertIn("foes 2: not matched", text)
        self.assertIn("bans: Shelly · foes: Piper", text)
        blocked = draft_ocr.format_read({"status": "no-layout", "detail": "no layout file", "slots": []})
        self.assertIn("no layout file", blocked)
        self.assertNotIn("bans", blocked)


class DraftShotCliTest(unittest.TestCase):
    def _run(self, argv, logs=None):
        out, err = io.StringIO(), io.StringIO()
        logs = logs or tempfile.gettempdir()
        with mock.patch.object(draft_cli, "logs_dir", return_value=logs), \
                mock.patch.object(draft_cli, "Learning", return_value=mock.MagicMock()):
            with redirect_stdout(out), redirect_stderr(err):
                code = draft_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    @unittest.skipUnless(HAVE_PIXELS, "needs Pillow and numpy (live extras)")
    def test_shot_flag_prints_the_read_and_the_live_pick(self):
        with tempfile.TemporaryDirectory() as tmp:
            shot, _layout_path, _bank = _build(tmp)
            with open(draft_cli.draft.path_in(tmp), "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "brawlers": {"shelly": {"tier": "S", "counters": ["bull"]}}}, handle)
            code, out, _err = self._run(["--mode", "gem_grab", "--shot", shot], logs=tmp)
        self.assertEqual(code, 0, out)
        self.assertIn("draft read · ok", out)
        self.assertIn("live draft", out)
        self.assertIn("foes: Piper", out)

    def test_shot_flag_json_round_trips_a_missing_layout(self):
        code, out, _err = self._run(["--mode", "gem_grab", "--shot", "/nowhere/x.png", "--json"])
        self.assertEqual(code, 0, out)
        data = json.loads(out)
        self.assertEqual(data["status"], "no-layout")
        self.assertEqual(data["slots"], [])
