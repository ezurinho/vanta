"""The two palettes and the saved choice, checked without opening a window.

VANTA shipped dark only. The light row is opt-in, and a fresh install must
stay dark: these checks fail if a default flips or if a light label loses the
contrast floor the dark one keeps.
"""
from __future__ import annotations

import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core import resources
from vanta.ui import theme


def luminance(color: str) -> float:
    def linear(at):
        channel = int(color[at:at + 2], 16) / 255.0
        return (channel / 12.92 if channel <= 0.04045
                else ((channel + 0.055) / 1.055) ** 2.4)

    return 0.2126 * linear(1) + 0.7152 * linear(3) + 0.0722 * linear(5)


def contrast(fg: str, bg: str) -> float:
    high, low = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class PaletteTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(theme.use_palette, theme.PALETTE)

    def test_a_fresh_install_starts_dark(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["theme"], "dark")
        self.assertEqual(theme.PALETTE, "dark")
        self.assertTrue(theme.is_dark())

    def test_both_rows_define_the_same_names(self):
        self.assertEqual(set(theme._PALETTE_DARK), set(theme._PALETTE_LIGHT))
        self.assertEqual(set(theme._PALETTE_DARK), set(theme._COLOR_NAMES))

    def test_the_light_row_changes_the_page_and_the_ink(self):
        theme.use_palette("light")
        self.assertFalse(theme.is_dark())
        self.assertEqual(theme.SURFACE, "#FFFFFF")
        self.assertNotEqual(theme.TEXT, theme._PALETTE_DARK["TEXT"])
        self.assertEqual(theme.RAISED, theme.SURFACE3)

    def test_the_light_row_keeps_the_reading_floor(self):
        theme.use_palette("light")
        for fg, name in ((theme.DIM, "small label"),
                         (theme.MUTED, "secondary label"),
                         (theme.TEXT, "primary label")):
            for surface, surface_name in ((theme.SURFACE, "card"),
                                          (theme.SURFACE2, "raised"),
                                          (theme.BG, "page")):
                self.assertGreaterEqual(
                    contrast(fg, surface), 4.5,
                    f"{name} on {surface_name}: {fg} on {surface}")

    def test_an_unknown_name_falls_back_to_dark(self):
        theme.use_palette("light")
        self.assertEqual(theme.use_palette("neon"), "dark")
        self.assertEqual(theme.PALETTE, "dark")
        self.assertEqual(theme.BG, theme._PALETTE_DARK["BG"])


if __name__ == "__main__":
    unittest.main()
