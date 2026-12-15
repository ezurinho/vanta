"""The RGB palette: dark ramp, accent walks the hue wheel, floors hold."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core import resources
from vanta.ui import i18n, rgb_palette, theme


def luminance(color: str) -> float:
    def linear(at):
        channel = int(color[at:at + 2], 16) / 255.0
        return (channel / 12.92 if channel <= 0.04045
                else ((channel + 0.055) / 1.055) ** 2.4)

    return 0.2126 * linear(1) + 0.7152 * linear(3) + 0.0722 * linear(5)


def contrast(fg: str, bg: str) -> float:
    high, low = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class RgbThemeTest(unittest.TestCase):
    def setUp(self):
        self._hue = rgb_palette.RGB_HUE
        theme.use_palette("dark")
        rgb_palette.set_hue(self._hue)

        def restore():
            rgb_palette.set_hue(self._hue)
            theme.use_palette("dark")

        self.addCleanup(restore)

    def test_rgb_keeps_the_dark_ramp_and_moves_only_the_accent(self):
        theme.use_palette("rgb")
        self.assertEqual(theme.PALETTE, "rgb")
        self.assertTrue(theme.is_dark())
        for name in ("BG", "SURFACE", "SURFACE2", "TEXT", "MUTED", "OK", "BAD"):
            self.assertEqual(getattr(theme, name), theme._PALETTE_DARK[name], name)
        self.assertEqual(theme.ACCENT, rgb_palette.accent(rgb_palette.RGB_HUE))

    def test_the_hue_moves_the_accent_for_real(self):
        theme.use_palette("rgb")
        first = rgb_palette.apply(theme, 10.0)
        second = rgb_palette.apply(theme, 140.0)
        self.assertNotEqual(first, second)
        self.assertEqual(theme.ACCENT, second)
        self.assertEqual(theme.FOCUS, second)
        self.assertEqual(theme.ACCENT_TINT,
                         rgb_palette.palette_rgb(theme._PALETTE_DARK, 140.0)["ACCENT_TINT"])
        self.assertNotEqual(theme.ACCENT_TINT, theme._PALETTE_DARK["ACCENT_TINT"])

    def test_the_hue_walks_the_whole_turn(self):
        self.assertAlmostEqual(rgb_palette.hue_at(0.0), 0.0, places=3)
        self.assertAlmostEqual(rgb_palette.hue_at(rgb_palette.RGB_PERIOD), 0.0, places=3)
        self.assertAlmostEqual(rgb_palette.hue_at(rgb_palette.RGB_PERIOD / 4.0),
                               90.0, places=3)
        self.assertAlmostEqual(rgb_palette.hue_at(27.0, 9.0), 0.0, places=3)
        self.assertAlmostEqual(rgb_palette.hue_at(3.0, 0.0), 120.0, places=3)

    def test_junk_hues_and_seconds_do_not_crash(self):
        theme.use_palette("rgb")
        keep = rgb_palette.RGB_HUE
        for junk in (None, "x", float("nan"), object()):
            self.assertTrue(rgb_palette.apply(theme, junk).startswith("#"))
            self.assertEqual(rgb_palette.RGB_HUE, keep)
        self.assertEqual(rgb_palette.set_hue(float("nan"), 12.0), 12.0)
        self.assertEqual(rgb_palette.hue_at(float("nan")), 0.0)
        self.assertEqual(rgb_palette.hue_at("junk"), 0.0)

    def test_every_hue_keeps_the_contrast_floors(self):
        for hue in range(0, 360, 15):
            row = rgb_palette.palette_rgb(theme._PALETTE_DARK, float(hue))
            self.assertGreaterEqual(contrast(row["ACCENT"], row["ACCENT_TINT"]),
                                    4.5, "hue %d accent fades on its tint" % hue)
            self.assertGreaterEqual(contrast(row["ACCENT_INK"], row["ACCENT"]),
                                    3.0, "hue %d ink fades on the accent" % hue)
            self.assertGreaterEqual(contrast(row["FOCUS"], row["SURFACE2"]),
                                    3.0, "hue %d focus ring fades" % hue)

    def test_setting_the_hue_does_not_touch_the_dark_row(self):
        before = theme.ACCENT
        rgb_palette.apply(theme, 200.0)
        self.assertEqual(theme.ACCENT, before)

    def test_pick_keeps_the_dark_default_and_falls_back(self):
        self.assertEqual(rgb_palette.pick("light", theme._PALETTE_DARK,
                                          theme._PALETTE_LIGHT)[0], "light")
        self.assertEqual(rgb_palette.pick("rgb", theme._PALETTE_DARK,
                                          theme._PALETTE_LIGHT)[0], "rgb")
        for junk in ("dark", "neon", "", None):
            self.assertEqual(rgb_palette.pick(junk, theme._PALETTE_DARK,
                                              theme._PALETTE_LIGHT)[0], "dark")

    def test_a_stored_rgb_theme_survives_a_restart(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["theme"], "dark")
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            with open(target, "w", encoding="utf-8") as fh:
                json.dump({"theme": "rgb"}, fh)
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                self.assertEqual(resources.load_settings()["theme"], "rgb")
            with open(target, "w", encoding="utf-8") as fh:
                json.dump({"theme": "neon"}, fh)
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                self.assertEqual(resources.load_settings()["theme"], "dark")

    def test_the_setting_row_has_words_in_every_language(self):
        for lang in ("es", "en", "pt"):
            for key in ("settings.rgb", "settings.rgb_hint", "log.theme_rgb"):
                self.assertTrue(i18n.tr(lang, key).strip(), (lang, key))

    def test_reduced_motion_is_a_boolean(self):
        self.assertIsInstance(rgb_palette.reduced_motion(), bool)

    def test_a_hidden_window_builds_in_rgb_with_the_toggle_on(self):
        from vanta.ui import app as ui

        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            with open(target, "w", encoding="utf-8") as fh:
                json.dump({"theme": "rgb"}, fh)
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                try:
                    app = ui.App(hidden=True, persist=False, auto_update=False,
                                 language="en")
                except tk.TclError as exc:
                    self.skipTest("Tk cannot open a display: %s" % exc)
                try:
                    self.assertEqual(app.theme, "rgb")
                    self.assertTrue(app.rgb_mode)
                    self.assertTrue(app.dark_mode)
                    page = app.pages["settings"]
                    self.assertEqual(len(page.theme_buttons.winfo_children()), 3)
                    self.assertEqual(page._theme_saved, "rgb")
                    page.theme_buttons.winfo_children()[0].invoke()
                    self.assertEqual(app.settings["theme"], "dark")
                    self.assertFalse(app.rgb_mode)
                    page.theme_buttons.winfo_children()[2].invoke()
                    self.assertEqual(app.settings["theme"], "rgb")
                    self.assertTrue(app.rgb_mode)
                finally:
                    app.destroy()


if __name__ == "__main__":
    unittest.main()
