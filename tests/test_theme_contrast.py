"""The palette's contrast floors, checked without opening a window.

These tests live outside `test_ui_app` on purpose: importing that module
creates a Tk root, and the user asked not to open VANTA while playing.
A palette edit must not be able to flatten the app without a pure check.
"""
from __future__ import annotations

import inspect
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core.brawlers import ROLE_COLOR
from vanta.ui import theme


def luminance(color: str) -> float:
    """WCAG relative luminance of a `#rrggbb` colour."""

    def linear(at):
        channel = int(color[at:at + 2], 16) / 255.0
        return (channel / 12.92 if channel <= 0.04045
                else ((channel + 0.055) / 1.055) ** 2.4)

    return 0.2126 * linear(1) + 0.7152 * linear(3) + 0.0722 * linear(5)


def contrast(fg: str, bg: str) -> float:
    """The WCAG contrast ratio of two colours, from 1:1 to 21:1."""
    high, low = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class ContrastTest(unittest.TestCase):
    """Every label and control keeps the floor the palette promises."""

    def test_labels_clear_their_reading_floor(self):
        for fg, name in ((theme.DIM, "small label"),
                         (theme.MUTED, "secondary label"),
                         (theme.TEXT, "primary label")):
            for surface, surface_name in (
                    (theme.SURFACE, "card"),
                    (theme.SURFACE2, "raised"),
                    (theme.SURFACE3, "inset")):
                ratio = contrast(fg, surface)
                self.assertGreaterEqual(
                    ratio, 7.0,
                    "%s is %.2f:1 on the %s" % (name, ratio, surface_name))

    def test_structure_clear_their_edges(self):
        for bg, name in ((theme.BG, "page"), (theme.SURFACE, "card")):
            self.assertGreaterEqual(
                contrast(theme.EDGE, bg), 1.8,
                "the card contour disappears on the %s" % name)
        self.assertGreater(
            contrast(theme.EDGE, theme.SURFACE),
            contrast(theme.LINE_SOFT, theme.SURFACE),
            "the card edge is not stronger than the row edge")
        for bg, name in ((theme.SURFACE, "card"), (theme.RAIL, "rail")):
            self.assertGreaterEqual(
                contrast(theme.RAISED, bg), 1.2,
                "the raised inset disappears on the %s" % name)

    def test_controls_clear_three_to_one(self):
        for surface, name in ((theme.SURFACE, "card"),
                              (theme.SURFACE2, "raised"),
                              (theme.SURFACE3, "inset")):
            self.assertGreaterEqual(
                contrast(theme.CONTROL, surface), 3.0,
                "the control contour fades on the %s" % name)
            self.assertGreaterEqual(
                contrast(theme.FOCUS, surface), 3.0,
                "the focus ring fades on the %s" % name)
        self.assertGreaterEqual(
            contrast(theme.ACCENT_INK, theme.ACCENT), 3.0,
            "the primary focus ring fades on copper")

    def test_state_tones_clear_their_tinted_fills(self):
        for tone, fill in (
                (theme.ACCENT, theme.ACCENT_TINT),
                (theme.OK, theme.mix(theme.SURFACE, theme.OK, 0.10)),
                (theme.BAD, theme.mix(theme.SURFACE, theme.BAD, 0.10)),
                (theme.INFO, theme.mix(theme.SURFACE, theme.INFO, 0.10))):
            self.assertGreaterEqual(
                contrast(tone, fill), 4.5,
                "a state tone fades on its own fill")

    def test_toggle_knob_has_a_contrast_in_both_states(self):
        for on, track in (
                (True, theme.mix(theme.SURFACE3, theme.ACCENT, 0.9)),
                (False, theme.SURFACE3)):
            knob = theme.Toggle.knob_tone(on)
            self.assertGreaterEqual(
                contrast(knob, track), 3.0,
                "the toggle knob disappears in the state %r" % on)

    def test_role_colours_share_the_same_floor(self):
        for role, color in ROLE_COLOR.items():
            self.assertGreaterEqual(
                contrast(color, theme.SURFACE3), 7.0,
                "the %s role fades on a raised surface" % role)

    def test_a_state_fade_starts_old_and_lands_exactly(self):
        fade = theme.ColorFade(theme.TEXT, theme.SURFACE, theme.LINE)
        self.assertFalse(fade.to(theme.TEXT, theme.SURFACE, theme.LINE),
                         "the first state would fade from itself")
        self.assertTrue(fade.to(theme.ACCENT, theme.ACCENT_TINT,
                              theme.CONTROL))
        self.assertEqual(fade.shown[0], theme.TEXT,
                         "the first frame jumped to the new state")
        self.assertTrue(fade.step())
        self.assertNotIn(fade.shown[0], (theme.TEXT, theme.ACCENT),
                         "no frame landed between the old and new state")
        for _ in range(theme.ColorFade.STEPS - 1):
            self.assertTrue(fade.step())
        self.assertFalse(fade.step(), "the fade never came to rest")
        self.assertEqual(fade.shown,
                         (theme.ACCENT, theme.ACCENT_TINT, theme.CONTROL),
                         "the fade stopped short of the state's colours")

    def test_a_keycap_keeps_tks_private_widget_path(self):
        """`_w` is Tkinter's Tcl path; a width there breaks every page."""
        source = inspect.getsource(theme.Keycap.__init__)
        self.assertNotIn("self._w", source,
                         "the keycap overwrote Tk's widget path")
        self.assertNotIn("self._h", source,
                         "the keycap overwrote Tk's widget height path")

    def test_every_section_heading_shares_one_foot(self):
        heading = inspect.signature(theme.card_heading).parameters
        self.assertEqual(heading["fg"].default, theme.MUTED,
                         "a card heading sits on the quieter ink again")
        self.assertEqual(heading["size"].default, theme.SMALL,
                         "a section heading went back below the type floor")
        self.assertEqual(heading["bottom"].default, 1,
                         "a section heading grew back into its first row")
