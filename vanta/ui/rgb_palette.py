"""The RGB palette: the dark ramp with an accent that walks the hue wheel.

Kept out of theme.py so the palette module stays under the panel contract's
size limit. The hue state lives here; `apply(theme, hue)` writes the accent
names into the theme module (or any module that holds the palette globals).
"""
from __future__ import annotations

import colorsys
import math
import sys

RGB_HUE = 18.0
RGB_PERIOD = 9.0

_RGB_KEYS = ("ACCENT", "ACCENT_HI", "ACCENT_INK", "ACCENT_TINT", "FOCUS")


def _mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def hsl_hex(hue: float, sat: float = 0.78, light: float = 0.68) -> str:
    r, g, b = colorsys.hls_to_rgb(float(hue) / 360.0, float(light), float(sat))
    return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))


def accent(hue: float) -> str:
    """The accent for a hue, bright enough for ink and tint contrast."""
    h = float(hue) % 360.0
    cool = max(0.0, math.cos(math.radians(h - 240.0)))
    return hsl_hex(h, 0.78, 0.68 + 0.14 * cool * cool)


def hue_at(seconds: float, period: float | None = None) -> float:
    """The hue at a point in time: one full turn every `period` seconds."""
    span = RGB_PERIOD if period is None else float(period)
    if span <= 0.0:
        span = RGB_PERIOD
    try:
        step = float(seconds)
    except (TypeError, ValueError):
        step = 0.0
    if step != step:
        step = 0.0
    return (step / span * 360.0) % 360.0


def _clean(hue, fallback: float) -> float:
    try:
        value = float(hue) % 360.0
    except (TypeError, ValueError):
        return fallback
    return fallback if value != value else value


def palette_rgb(base: dict, hue: float) -> dict:
    """A copy of the dark palette with the accent names moved to `hue`."""
    row = dict(base)
    colour = accent(hue)
    row["ACCENT"] = colour
    row["ACCENT_HI"] = _mix(colour, "#FFFFFF", 0.22)
    row["ACCENT_INK"] = "#0B0B0D"
    row["ACCENT_TINT"] = _mix(row["SURFACE"], colour, 0.18)
    row["FOCUS"] = colour
    return row


def pick(name, dark: dict, light: dict) -> tuple[str, dict]:
    """The chosen palette name and its colour row for `use_palette`."""
    raw = str(name).strip().lower()
    if raw == "light":
        return "light", light
    if raw == "rgb":
        return "rgb", palette_rgb(dark, RGB_HUE)
    return "dark", dark


def set_hue(hue, current: float | None = None) -> float:
    """Remember a new hue; junk keeps the current one."""
    global RGB_HUE
    base = RGB_HUE if current is None else current
    RGB_HUE = _clean(hue, base)
    return RGB_HUE


def apply(theme_module, hue) -> str:
    """Move the RGB palette to `hue`; returns the accent colour."""
    value = set_hue(hue)
    row = palette_rgb(theme_module._PALETTE_DARK, value)
    if getattr(theme_module, "PALETTE", "dark") == "rgb":
        for key in _RGB_KEYS:
            setattr(theme_module, key, row[key])
        theme_module.SCROLL_THUMB = _mix(row["SURFACE3"], row["ACCENT"], 0.52)
    return row["ACCENT"]


def reduced_motion() -> bool:
    """True when Windows asks apps to turn animations off."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return not bool(ctypes.windll.user32.SystemParametersInfoW(
            0x1042, 0, None, 0))  # SPI_GETCLIENTAREAANIMATION
    except Exception:
        return False
