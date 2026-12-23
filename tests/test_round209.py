"""0.9.8: the printed trophy sign and sharing a farm plan.

- A Showdown rank panel prints "Rank: 4" and a trophy line under it.  The
  sign in front of the number is a plus or a minus, so full auto reads its
  shape with no OCR and gets a real victory or defeat on titleless panels.
- A farm plan now has a plain text form ("bull=500, piper=1000"), a CLI
  (`python -m vanta plan`) and copy / paste buttons on the Brawlers page.
"""
from __future__ import annotations

import contextlib
import gc
import io
import os
import tempfile
import unittest
from unittest import mock

try:
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover - headless text-only Python
    cv2 = None
    np = None

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import farmplan, plan_cli, resources
from vanta.core.brawlers import ROSTER
from vanta.core.fullauto import (
    RESULT_DELTA,
    Screen,
    ScreenVision,
    _result_trophy_sign,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _capture(*parts):
    return os.path.join(ROOT, "captures", *parts)


def _blank(width=640, height=360):
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (24, 22, 30)
    return frame


def _band_box(frame, x, y, w, h):
    """Paint one white box inside the RESULT_DELTA band, in band pixels."""
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = RESULT_DELTA
    left = int(x1 * width)
    top = int(y1 * height)
    frame[top + y:top + y + h, left + x:left + x + w] = (255, 255, 255)


def _sign_frame(kind):
    """A synthetic trophy line: a sign on the left and a digit on the right."""
    frame = _blank()
    height, width = frame.shape[:2]
    band_h = int((RESULT_DELTA[3] - RESULT_DELTA[1]) * height)
    if kind == "plus":
        _band_box(frame, 6, int(band_h * 0.34), 8, 8)
    elif kind == "minus":
        _band_box(frame, 6, int(band_h * 0.45), 13, 3)
    elif kind == "bar":
        _band_box(frame, 6, int(band_h * 0.45), 13, 3)
        return frame
    elif kind == "vertical":
        _band_box(frame, 6, int(band_h * 0.20), 3, 16)
    _band_box(frame, 30, int(band_h * 0.20), 5, 15)
    return frame


class TrophySignTest(unittest.TestCase):
    @unittest.skipIf(cv2 is None, "OpenCV is unavailable")
    def test_a_plus_reads_win_and_a_minus_reads_loss(self):
        self.assertEqual(_result_trophy_sign(_sign_frame("plus")), 1)
        self.assertEqual(_result_trophy_sign(_sign_frame("minus")), -1)

    @unittest.skipIf(cv2 is None, "OpenCV is unavailable")
    def test_a_sign_without_digits_or_with_a_wrong_shape_stays_unclear(self):
        self.assertIsNone(_result_trophy_sign(_sign_frame("bar")))
        self.assertIsNone(_result_trophy_sign(_sign_frame("vertical")))
        self.assertIsNone(_result_trophy_sign(_blank()))

    @unittest.skipIf(cv2 is None, "OpenCV is unavailable")
    def test_real_rank_panels_get_their_outcome_from_the_sign(self):
        vision = ScreenVision()
        for name, outcome, sign in (
                ("result-rank3.png", "victory", 1),
                ("result-rank4.png", "defeat", -1)):
            path = _capture("audit", name)
            if not os.path.isfile(path):
                self.skipTest("capture is missing: " + name)
            frame = cv2.imread(path)
            self.assertEqual(_result_trophy_sign(frame), sign, name)
            read = vision.read(frame)
            self.assertEqual(read.screen, Screen.RESULT, name)
            self.assertEqual(read.signals.get("outcome"), outcome, name)
            self.assertEqual(read.signals.get("outcome_reason"),
                             "trophy_sign", name)
            self.assertEqual(read.signals.get("trophy_sign"), sign, name)

    @unittest.skipIf(cv2 is None, "OpenCV is unavailable")
    def test_a_titleled_panel_keeps_its_title_verdict(self):
        path = _capture("audit", "batch3", "panels", "result-01-final.png")
        if not os.path.isfile(path):
            self.skipTest("capture is missing")
        read = ScreenVision().read(cv2.imread(path))
        self.assertEqual(read.signals.get("outcome"), "defeat")
        self.assertEqual(read.signals.get("outcome_reason"), "title")


class PlanTextTest(unittest.TestCase):
    def test_plan_text_and_parse_round_trip(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 1000}]
        self.assertEqual(farmplan.plan_text(plan), "bull=500, piper=1000")
        self.assertEqual(farmplan.parse_plan_text("bull=500, piper=1000"), plan)
        self.assertEqual(farmplan.plan_text([]), "")
        self.assertEqual(farmplan.parse_plan_text("  "), [])

    def test_separators_and_display_names_are_read(self):
        text = "8-Bit=500; piper: 1000\nbull 250"
        self.assertEqual(farmplan.parse_plan_text(text), [
            {"brawler": "8bit", "target": 500},
            {"brawler": "piper", "target": 1000},
            {"brawler": "bull", "target": 250},
        ])
        again = farmplan.parse_plan_text("bull=500, Bull=750")
        self.assertEqual(again, [{"brawler": "bull", "target": 750}])

    def test_bad_rows_are_errors_not_silent_drops(self):
        cases = ("nope=500", "bull=300", "bull=0", "bull", "bull=x")
        for text in cases:
            with self.assertRaises(ValueError, msg=text):
                farmplan.parse_plan_text(text)
        with self.assertRaises(ValueError):
            farmplan.parse_plan_text(None)
        many = ", ".join("%s=100" % ROSTER[index].id
                         for index in range(farmplan.MAX_PLAN + 1))
        with self.assertRaises(ValueError) as ctx:
            farmplan.parse_plan_text(many)
        self.assertIn("plan is full", str(ctx.exception))


class PlanCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "settings.json")
        self.env = mock.patch.dict(os.environ, {"VANTA_CONFIG": self.config})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.export = os.path.join(self.tmp.name, "plan.txt")

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = plan_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_set_show_export_clear_and_import(self):
        code, out, err = self.run_cli(["--set", "8-Bit=500, piper:1000"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "farm plan: 8bit 500, piper 1000")
        self.assertEqual(resources.load_settings()["farm_plan"], [
            {"brawler": "8bit", "target": 500},
            {"brawler": "piper", "target": 1000},
        ])
        code, out, _err = self.run_cli([])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "farm plan: 8bit 500, piper 1000")
        code, out, _err = self.run_cli(["--export", self.export])
        self.assertEqual(code, 0)
        self.assertIn("exported 2 brawlers", out)
        with open(self.export, encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), "8bit=500, piper=1000")
        code, out, _err = self.run_cli(["--clear"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "farm plan: empty")
        self.assertEqual(resources.load_settings()["farm_plan"], [])
        code, out, _err = self.run_cli(["--import", self.export])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "farm plan: 8bit 500, piper 1000")
        self.assertEqual(resources.load_settings()["farm_plan"], [
            {"brawler": "8bit", "target": 500},
            {"brawler": "piper", "target": 1000},
        ])

    def test_a_bad_plan_keeps_the_old_plan_and_exits_with_a_message(self):
        self.assertEqual(self.run_cli(["--set", "bull=500"])[0], 0)
        code, _out, err = self.run_cli(["--set", "bull=300"])
        self.assertEqual(code, 2)
        self.assertIn("bad plan:", err)
        self.assertIn("bad target", err)
        self.assertEqual(resources.load_settings()["farm_plan"],
                         [{"brawler": "bull", "target": 500}])
        code, _out, err = self.run_cli(["--set", "nobody=500"])
        self.assertEqual(code, 2)
        self.assertIn("unknown brawler", err)
        code, _out, err = self.run_cli(["--set", "bull=500", "--clear"])
        self.assertEqual(code, 2)
        self.assertIn("choose one of", err)

    def test_missing_files_and_a_failed_save_are_reported(self):
        code, _out, err = self.run_cli(
            ["--import", os.path.join(self.tmp.name, "missing.txt")])
        self.assertEqual(code, 1)
        self.assertIn("cannot read", err)
        with mock.patch.object(plan_cli, "save_settings", return_value=False):
            code, _out, err = self.run_cli(["--set", "bull=500"])
        self.assertEqual(code, 1)
        self.assertIn("could not save the settings file", err)

    def test_empty_set_clears_the_plan(self):
        self.assertEqual(self.run_cli(["--set", "bull=500"])[0], 0)
        code, out, _err = self.run_cli(["--set", ""])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "farm plan: empty")
        self.assertEqual(resources.load_settings()["farm_plan"], [])

    def test_the_main_entrypoint_routes_the_plan_command(self):
        from vanta.__main__ import main as entry
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = entry(["plan", "--set", "bull=250"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), "farm plan: bull 250")


class WindowTest(unittest.TestCase):
    def setUp(self):
        if tk is None:
            raise unittest.SkipTest("Tk is unavailable")
        self.addCleanup(gc.collect)
        try:
            probe = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        probe.withdraw()
        probe.destroy()
        del probe
        gc.collect()
        from vanta.ui import app as ui
        self.ui = ui
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _app(self):
        app = self.ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        return app

    def test_brawlers_page_copies_and_pastes_the_farm_plan(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        self.assertEqual(page.copy_btn.text, "copy plan")
        self.assertEqual(page.paste_btn.text, "paste plan")
        page.copy_btn.invoke()
        page.update()
        self.assertEqual(app.settings["farm_plan"], [])
        self.assertIn("no plan to copy",
                      app.pages["logs"].text.get("1.0", "end"))
        app.settings["farm_plan"] = [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 1000},
        ]
        page.refresh_hero()
        page.copy_btn.invoke()
        page.update()
        copied = page.clipboard_get()
        self.assertEqual(copied, "bull=500, piper=1000")
        app.settings["farm_plan"] = []
        page.refresh_hero()
        page.paste_btn.invoke()
        page.update()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 1000},
        ])
        self.assertIn("plan pasted", app.pages["logs"].text.get("1.0", "end"))

    def test_a_bad_clipboard_plan_is_refused(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        app.settings["farm_plan"] = [{"brawler": "bull", "target": 500}]
        page.clipboard_clear()
        page.clipboard_append("nobody=500")
        page.update()
        page.paste_btn.invoke()
        page.update()
        self.assertEqual(app.settings["farm_plan"],
                         [{"brawler": "bull", "target": 500}])
        self.assertIn("bad plan", app.pages["logs"].text.get("1.0", "end"))
        page.clipboard_clear()
        page.update()
        page.paste_btn.invoke()
        page.update()
        self.assertIn("clipboard has no plan",
                      app.pages["logs"].text.get("1.0", "end"))


if __name__ == "__main__":
    unittest.main()
