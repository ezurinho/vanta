"""The light and RGB palettes reach the widgets, not only the theme module.

`ui_controls` and `ui_charts` used to copy the dark colours at import time
and freeze them in default arguments: Settings could switch to light and the
cards, buttons, headings and pills stayed dark. These checks build the real
widgets after a palette switch and read their colours.
"""
from __future__ import annotations

import os
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the widgets need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

if os.name != "nt" and not os.environ.get("DISPLAY"):
    raise unittest.SkipTest("no display for the window test")

from vanta.ui import rgb_palette, theme, ui_charts, ui_controls


class LightPaletteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except tk.TclError:
            pass

    def setUp(self):
        self._hue = rgb_palette.RGB_HUE
        theme.use_palette("dark")
        self.addCleanup(self._restore)

    def _restore(self):
        rgb_palette.set_hue(self._hue)
        theme.use_palette("dark")

    def test_panel_heading_and_label_follow_the_light_palette(self):
        theme.use_palette("light")
        light = theme._PALETTE_LIGHT
        panel = ui_controls.Panel(self.root)
        self.assertEqual(panel.fill, light["SURFACE"])
        self.assertEqual(str(panel.body.cget("bg")), light["SURFACE"])
        heading = theme.card_heading(panel.body, "session")
        self.assertEqual(str(heading.cget("bg")), light["SURFACE"])
        self.assertEqual(str(heading.cget("fg")), light["MUTED"])
        label = theme.label(panel.body, "record every session")
        self.assertEqual(str(label.cget("fg")), light["TEXT"])

    def test_controls_use_the_light_fill_and_accent(self):
        theme.use_palette("light")
        light = theme._PALETTE_LIGHT
        button = ui_controls.Button(self.root, "start", variant="primary",
                                    width=120)
        fill, ink = button._colors()
        self.assertEqual(fill.lower(), light["ACCENT"].lower())
        self.assertEqual(ink.lower(), light["ACCENT_INK"].lower())
        pill = ui_controls.Pill(self.root, "ready")
        self.assertEqual(pill.fill, light["SURFACE2"])
        self.assertEqual(pill.border, light["CONTROL"])
        toggle = ui_charts.Toggle(self.root, value=True)
        self.assertEqual(str(toggle.cget("bg")), light["SURFACE"])
        card = ui_charts.StatCard(self.root, "sessions", "0")
        self.assertEqual(card.fill, light["SURFACE"])

    def test_icon_default_uses_the_live_muted_tone(self):
        theme.use_palette("light")
        canvas = tk.Canvas(self.root, width=24, height=24)
        theme.icon(canvas, "check", 12, 12)
        fills = {canvas.itemcget(item, "fill") for item in canvas.find_all()}
        self.assertIn(theme._PALETTE_LIGHT["MUTED"], fills)

    def test_rgb_hue_moves_the_scroll_thumb_too(self):
        theme.use_palette("rgb")
        first = theme.SCROLL_THUMB
        rgb_palette.apply(theme, 140.0)
        self.assertNotEqual(theme.SCROLL_THUMB, first)
        self.assertEqual(
            theme.SCROLL_THUMB,
            rgb_palette._mix(theme._PALETTE_DARK["SURFACE3"],
                             theme.ACCENT, 0.52))

    def test_dark_palette_returns_after_light(self):
        theme.use_palette("light")
        self.assertEqual(ui_controls.Panel(self.root).fill,
                         theme._PALETTE_LIGHT["SURFACE"])
        theme.use_palette("dark")
        panel = ui_controls.Panel(self.root)
        self.assertEqual(panel.fill, theme._PALETTE_DARK["SURFACE"])
        heading = theme.card_heading(panel.body, "session")
        self.assertEqual(str(heading.cget("fg")), theme._PALETTE_DARK["MUTED"])


if __name__ == "__main__":
    unittest.main()
