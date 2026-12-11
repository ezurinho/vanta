"""The dashboard's live strip: readings at a glance, no clipped rows."""
from __future__ import annotations

import gc
import os
import tempfile
import time
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core import resources
from vanta.ui import app as ui
from vanta.ui import i18n
from vanta.ui import theme as T

if os.environ.get("VANTA_TK") != "1":
    raise unittest.SkipTest("set VANTA_TK=1 to run the Tk window tests")


def rect(widget):
    return (widget.winfo_rootx(), widget.winfo_rooty(),
            widget.winfo_width(), widget.winfo_height())


def inside(child, parent, tolerance=1):
    cx, cy, cw, ch = rect(child)
    px, py, pw, ph = rect(parent)
    return (cx >= px - tolerance and cy >= py - tolerance
            and cx + cw <= px + pw + tolerance
            and cy + ch <= py + ph + tolerance)


def overlaps(first, second):
    ax, ay, aw, ah = rect(first)
    bx, by, bw, bh = rect(second)
    if min(aw, ah, bw, bh) <= 0:
        return False
    return not (ax + aw <= bx or bx + bw <= ax
                or ay + ah <= by or by + bh <= ay)


class LivePanelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = mock.patch.dict(os.environ,
                                    {"LOCALAPPDATA": self.tmp.name})
        self._old.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS))

    def tearDown(self):
        self._old.stop()
        self.tmp.cleanup()
        gc.collect()

    @staticmethod
    def _window(size):
        app = ui.App(None, persist=False, hidden=True, language="en")
        app.minsize(1, 1)
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("%dx%d+-16000+-16000" % size)
        app.deiconify()
        app.show_page("dashboard")
        app.pages["dashboard"].set_live_strip(True)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            app.update_idletasks()
            app.update()
            time.sleep(0.02)
        return app

    @staticmethod
    def _sample():
        return {
            "fps": 29.4, "match_s": 134.0, "objective": "ball",
            "outcome": None,
            "actions": [{"kind": "shot"}, {"kind": "dodge"},
                        {"kind": "super"}],
        }

    def test_the_readings_show_the_child_values(self):
        app = self._window((1280, 720))
        try:
            card = app.live_stats
            card.set_telemetry(self._sample())
            app.update_idletasks()
            self.assertEqual(card._values["fps"].cget("text"), "29.4")
            self.assertEqual(card._values["time"].cget("text"), "02:14")
            self.assertEqual(card._values["objective"].cget("text"), "ball")
            self.assertEqual(card._values["result"].cget("text"), "\u2014")
            self.assertEqual([pill.text for pill in card._pills],
                             ["shot", "dodge", "super", "\u2014"])
            self.assertEqual(card._pills[3].winfo_manager(), "",
                             "an empty action slot was still drawn")
        finally:
            app.destroy()

    def test_a_finished_match_keeps_its_outcome_and_reason(self):
        app = self._window((1280, 720))
        try:
            card = app.live_stats
            card.set_finished({"fps": 30.0, "match_s": 90.0,
                               "outcome": "victory", "reason": "result screen",
                               "actions": []})
            app.update_idletasks()
            self.assertEqual(card._values["result"].cget("text"), "victory")
            self.assertEqual(card._values["result"].cget("fg"), T.OK)
            self.assertEqual(card._reason.cget("text"),
                             "reason \u00b7 result screen")
            self.assertTrue(card._reason.winfo_ismapped())
            card.set_finished({"fps": 0.0, "match_s": 2.0, "outcome": None,
                               "actions": []}, stopped=True)
            app.update_idletasks()
            self.assertEqual(card._values["result"].cget("text"), "stopped")
            self.assertFalse(card._reason.winfo_ismapped(),
                             "a reason appeared without the child writing one")
            card.set_finished({"fps": 0.0, "match_s": 90.0, "outcome": None,
                               "reason": "time", "actions": []})
            app.update_idletasks()
            self.assertEqual(card._values["result"].cget("text"), "ended")
            self.assertEqual(card._reason.cget("text"), "reason \u00b7 time up")
            card.set_idle()
            self.assertEqual(card._values["result"].cget("fg"), T.TEXT,
                             "the next run inherited the old result colour")
            self.assertFalse(card._reason.winfo_ismapped())
            self.assertEqual(card._reason.cget("text"), "")
        finally:
            app.destroy()

    def test_an_unknown_reason_is_short_lowercase_and_not_invented(self):
        app = self._window((1280, 720))
        try:
            card = app.live_stats
            card.set_telemetry({"reason": "Mystery Fault"})
            app.update_idletasks()
            self.assertEqual(card._reason.cget("text"),
                             "reason \u00b7 mystery fault")
            card.set_telemetry({"reason": "x" * 40})
            app.update_idletasks()
            text = card._reason.cget("text").split(" \u00b7 ")[1]
            self.assertEqual(len(text), card.REASON_LIMIT)
            self.assertTrue(text.endswith("\u2026"))
            card.set_telemetry({"reason": "failed at C:\\Users\\Administrator\\x"})
            app.update_idletasks()
            text = card._reason.cget("text")
            self.assertNotIn("administrator", text.lower())
            self.assertIn("c:\\users\\\u2026", text.lower())
            card.set_telemetry({"reason": "capture: C:\\Users\\Administrator\\adb.exe timed out"})
            app.update_idletasks()
            self.assertEqual(card._reason.cget("text"),
                             "reason \u00b7 connection error")
            card.set_telemetry({"reason": ""})
            app.update_idletasks()
            self.assertEqual(card._reason.cget("text"), "")
            self.assertFalse(card._reason.winfo_ismapped())
        finally:
            app.destroy()

    def test_the_strip_stays_inside_its_card_at_three_sizes(self):
        for size in ((900, 600), (1120, 700), (1280, 720)):
            app = self._window(size)
            try:
                card = app.live_stats
                live = app.live_card
                sample = self._sample()
                sample.update({"outcome": "ended", "reason": "time"})
                card.set_telemetry(sample)
                app.update_idletasks()
                app.update()
                self.assertTrue(inside(card, app), size)
                self.assertTrue(inside(card._reason, card), size)
                self.assertFalse(overlaps(card, live), size)
                for value in card._values.values():
                    self.assertTrue(inside(value, card), size)
                for pill in card._pills:
                    self.assertTrue(inside(pill, card), size)
                self.assertGreater(card.winfo_height(), 40, size)
            finally:
                app.destroy()

    def test_a_narrow_strip_keeps_the_values_and_hides_the_action_row(self):
        app = self._window((760, 600))
        try:
            card = app.live_stats
            self.assertFalse(card._actions.winfo_ismapped())
            self.assertTrue(card._values["fps"].winfo_ismapped())
        finally:
            app.destroy()

    def test_a_wide_strip_shows_the_action_row(self):
        app = self._window((1280, 720))
        try:
            card = app.live_stats
            self.assertTrue(card._actions.winfo_ismapped())
            # Leaving and returning with no session gives the farm row back.
            app.pages["dashboard"].on_show()
            app.update_idletasks()
            self.assertFalse(card.winfo_manager())
            self.assertTrue(app.pages["dashboard"].farm.winfo_manager())
        finally:
            app.destroy()

    def test_the_labels_are_lowercase_and_one_font(self):
        keys = ("live.stats.fps", "live.stats.time", "live.stats.objective",
                "live.stats.result", "live.stats.reason",
                "live.action.shot", "live.action.dodge",
                "live.action.super", "live.action.objective",
                "live.result.victory", "live.result.defeat",
                "live.result.draw", "live.result.ended", "live.result.stopped",
                "live.reason.time", "live.reason.stopped",
                "live.reason.result", "live.reason.lost",
                "live.reason.frame")
        for key in keys:
            text = i18n.tr("en", key)
            self.assertEqual(text, text.lower(), key)
        app = self._window((1280, 720))
        try:
            card = app.live_stats
            self.assertEqual(str(card._values["fps"].cget("font")),
                             str(T.font(T.TITLE, "bold")))
            self.assertEqual(T.font(T.TITLE, "bold").actual("family"),
                             T.family())
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
