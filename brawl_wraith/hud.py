"""HUD reading: pixels in, numbers out. No model.

Health sits above the player sprite, so its position comes from the player
detection and needs no setup. Ammo, super charge and the clock sit at fixed
HUD positions: those come from a `HudLayout`, which is calibrated once per
resolution against a real screenshot.

Frames are BGR, the order mss and OpenCV hand over, and can be a flat
bytearray, a numpy array or a list of rows. `Frame` hides the difference.

Every reader returns None instead of guessing: a playstyle that gets `None`
falls back to its own default, while a wrong number would make it retreat at
full health.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .geometry import Rect

# Channels, in memory order.
B, G, R = 0, 1, 2


@dataclass(frozen=True)
class Zone:
    """A HUD region as fractions of the frame."""

    x: float
    y: float
    w: float
    h: float

    def pixels(self, width: int, height: int) -> tuple[int, int, int, int]:
        return (int(self.x * width), int(self.y * height),
                int((self.x + self.w) * width), int((self.y + self.h) * height))


@dataclass(frozen=True)
class HudLayout:
    ammo: tuple[Zone, Zone, Zone] | None = None
    super: Zone | None = None
    clock: Zone | None = None


# Brawl Stars' HUD at a 16:9 emulator window. Approximate on purpose: the
# health bar needs none of this, and these three are meant to be checked
# against one real screenshot before trusting them.
DEFAULT_LAYOUT = HudLayout(
    ammo=(Zone(0.760, 0.700, 0.026, 0.034),
          Zone(0.812, 0.686, 0.026, 0.034),
          Zone(0.864, 0.700, 0.026, 0.034)),
    super=Zone(0.735, 0.560, 0.090, 0.145),
    clock=Zone(0.435, 0.022, 0.130, 0.055),
)


@dataclass
class Hud:
    hp: float | None = None
    ammo: float | None = None
    super_charge: float | None = None
    time_left: float | None = None


class Frame:
    """Uniform pixel access over bytearray, numpy rows or list rows."""

    def __init__(self, data, width: int, height: int):
        self.data = data
        self.width = int(width)
        self.height = int(height)
        self._numpy = hasattr(data, "shape")
        self._flat = isinstance(data, (bytes, bytearray, memoryview))

    def at(self, x: int, y: int) -> tuple[int, int, int]:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return (0, 0, 0)
        d = self.data
        if self._numpy:
            px = d[y, x]
            return int(px[0]), int(px[1]), int(px[2])
        if self._flat:
            i = (y * self.width + x) * 3
            return d[i], d[i + 1], d[i + 2]
        px = d[y][x]
        return int(px[0]), int(px[1]), int(px[2])


def as_frame(data, width: int, height: int) -> Frame:
    return data if isinstance(data, Frame) else Frame(data, width, height)


# ---------------------------------------------------------------- health
def _is_green(px) -> bool:
    b, g, r = px
    return g > 80 and g > r * 1.30 and g > b * 1.15


def _is_red(px) -> bool:
    b, g, r = px
    return r > 90 and r > g * 1.60 and r > b * 1.40


def read_hp(frame: Frame, box: Rect) -> float | None:
    """Fill of the bar above a brawler, as 0..1.

    The bar is as wide as the brawler, so the player box is the ruler: no
    calibration, no assumptions about resolution.
    """
    width = box.width
    if width < 16:
        return None
    cx = box.center[0]
    x1 = int(cx - width * 0.55)
    x2 = int(cx + width * 0.55)
    top = int(box.y1 - max(8.0, width * 0.40))
    bottom = int(box.y1 - 1)
    if bottom <= top:
        return None

    best = red_best = 0
    rows = red_rows = 0
    for y in range(top, bottom + 1):
        hits = reds = 0
        for x in range(x1, x2 + 1, 2):
            px = frame.at(x, y)
            if _is_green(px):
                hits += 1
            elif _is_red(px):
                reds += 1
        if hits >= 2:
            rows += 1
        if reds >= 2:
            red_rows += 1
        if hits > best:
            best = hits
        if reds > red_best:
            red_best = reds
    if best >= 2 and rows >= 2:
        # One sample every two pixels, so `best * 2` is the run in pixels.
        return max(0.0, min(1.0, (best * 2.0) / (width * 0.92)))
    if red_best >= 2 and red_rows >= 2:
        # The bar turns red when critical: report low rather than unknown, or
        # the brain would read a dying brawler as healthy.
        return max(0.05, min(0.25, (red_best * 2.0) / (width * 0.92)))
    return None


# ---------------------------------------------------------------- ammo
def read_ammo(frame: Frame, zones) -> float | None:
    if not zones:
        return None
    lit = 0
    for x1, y1, x2, y2 in (z.pixels(frame.width, frame.height) for z in zones):
        total = bright = 0
        for y in range(y1, y2):
            for x in range(x1, x2, 2):
                total += 1
                if max(frame.at(x, y)) > 150:
                    bright += 1
        if total == 0:
            return None
        if bright / total > 0.40:
            lit += 1
    return lit / len(zones)


# ---------------------------------------------------------------- super
def read_super(frame: Frame, zone: Zone | None) -> float | None:
    """Fraction of the charge ring that is lit.

    The ring fills clockwise from the top, so sampling the circle in 24
    sectors and counting the lit ones gives the charge directly.
    """
    if zone is None:
        return None
    x1, y1, x2, y2 = zone.pixels(frame.width, frame.height)
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0
    radius = min(x2 - x1, y2 - y1) * 0.42
    if radius < 5:
        return None
    sectors = 24
    lit = 0
    for i in range(sectors):
        a = -math.pi / 2 + 2 * math.pi * (i + 0.5) / sectors
        found = False
        for rr in (radius * 0.88, radius, radius * 1.12):
            b, g, r = frame.at(int(cx + math.cos(a) * rr), int(cy + math.sin(a) * rr))
            if r > 140 and g > 100 and b < 140:
                found = True
                break
        if found:
            lit += 1
    return lit / sectors


# ---------------------------------------------------------------- clock
# 3 x 5 bitmaps, row by row. The HUD digits are blocky enough for this.
_DIGITS = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "001", "001", "001"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
}


def _ink(frame: Frame, x: int, y: int, threshold: int = 130) -> bool:
    return max(frame.at(x, y)) > threshold


def _runs(frame: Frame, x1: int, y1: int, x2: int, y2: int) -> list[tuple[int, int]]:
    columns = []
    for x in range(x1, x2):
        columns.append(sum(1 for y in range(y1, y2) if _ink(frame, x, y)))
    runs: list[tuple[int, int]] = []
    start = None
    for i, count in enumerate(columns):
        if count >= 2 and start is None:
            start = i
        elif count < 2 and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(columns)))
    return [(x1 + a, x1 + b) for a, b in runs]


def _read_digit(frame: Frame, x1: int, x2: int, y1: int, y2: int) -> str | None:
    if x2 - x1 < 3 or y2 - y1 < 5:
        return None
    bits = []
    for row in range(5):
        for col in range(3):
            cx1 = x1 + (x2 - x1) * col // 3
            cx2 = x1 + (x2 - x1) * (col + 1) // 3
            cy1 = y1 + (y2 - y1) * row // 5
            cy2 = y1 + (y2 - y1) * (row + 1) // 5
            n = ink = 0
            for y in range(cy1, max(cy2, cy1 + 1)):
                for x in range(cx1, max(cx2, cx1 + 1)):
                    n += 1
                    if _ink(frame, x, y):
                        ink += 1
            bits.append("1" if n and ink / n > 0.30 else "0")
    pattern = ("".join(bits[0:3]), "".join(bits[3:6]), "".join(bits[6:9]),
               "".join(bits[9:12]), "".join(bits[12:15]))
    best, best_distance = None, 99
    for digit, shape in _DIGITS.items():
        distance = sum(a != b for pa, pb in zip(pattern, shape) for a, b in zip(pa, pb))
        if distance < best_distance:
            best, best_distance = digit, distance
    return best if best_distance <= 2 else None


def read_clock(frame: Frame, zone: Zone | None) -> float | None:
    """Seconds left, from the match clock at the top of the screen."""
    if zone is None:
        return None
    x1, y1, x2, y2 = zone.pixels(frame.width, frame.height)
    if x2 - x1 < 12 or y2 - y1 < 7:
        return None
    runs = _runs(frame, x1, y1, x2, y2)
    if not runs:
        return None
    widths = sorted(b - a for a, b in runs)
    median = widths[len(widths) // 2]
    digits = [(a, b) for a, b in runs if (b - a) >= median * 0.55]
    if not 2 <= len(digits) <= 4:
        return None

    # The zone has padding: the glyphs' own vertical span is the grid.
    left, right = digits[0][0], digits[-1][1]
    top, bottom = y2, y1
    for y in range(y1, y2):
        if any(_ink(frame, x, y) for x in range(left, right)):
            top = min(top, y)
            bottom = max(bottom, y)
    if bottom - top < 5:
        return None

    values = []
    for a, b in digits:
        value = _read_digit(frame, a, b, top, bottom + 1)
        if value is None:
            return None
        values.append(value)
    if len(values) == 2:
        minutes, seconds = 0, int("".join(values))
    elif len(values) == 3:
        minutes, seconds = int(values[0]), int("".join(values[1:]))
    else:
        minutes, seconds = int("".join(values[:2])), int("".join(values[2:]))
    if seconds >= 60 or minutes > 30:
        return None
    return float(minutes * 60 + seconds)


# ---------------------------------------------------------------- reader
class HudReader:
    def __init__(self, layout: HudLayout = DEFAULT_LAYOUT):
        self.layout = layout

    def read(self, data, player_box: Rect | None = None,
             width: int = 1280, height: int = 720) -> Hud:
        frame = as_frame(data, width, height)
        return Hud(
            hp=read_hp(frame, player_box) if player_box is not None else None,
            ammo=read_ammo(frame, self.layout.ammo),
            super_charge=read_super(frame, self.layout.super),
            time_left=read_clock(frame, self.layout.clock),
        )


# ---------------------------------------------------------------- probe
def probe(path: str, box=None) -> dict:
    """Read a screenshot the way the loop would, for calibration.

    `box` is the player's detection box: without it there is no health, since
    the bar sits above the sprite.
    """
    import cv2

    image = cv2.imread(path, cv2.IMREAD_COLOR)
    if image is None:
        raise SystemExit("cannot read image: %s" % path)
    height, width = image.shape[:2]
    rect = Rect(*box) if box else None
    hud = HudReader().read(image, rect, width, height)
    return {"width": width, "height": height, "hp": hud.hp, "ammo": hud.ammo,
            "super": hud.super_charge, "clock": hud.time_left}


def ammo_text(value) -> str:
    """Ammo is a fraction of the magazine; people read pips."""
    if value is None:
        return "n/a"
    slots = len(DEFAULT_LAYOUT.ammo)
    return "%d/%d" % (round(value * slots), slots)


def _fmt(value, kind: str) -> str:
    if value is None:
        return "n/a"
    if kind == "pct":
        return "%d%%" % round(value * 100)
    if kind == "clock":
        seconds = int(value)
        return "%d:%02d" % (seconds // 60, seconds % 60)
    return str(value)


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="brawl_wraith.hud",
        description="Read the HUD of a screenshot, to calibrate the zones.")
    parser.add_argument("image")
    parser.add_argument("--box", default=None,
                        help="player box x1,y1,x2,y2; needed for the health bar")
    args = parser.parse_args(argv)

    box = None
    if args.box:
        try:
            box = [int(part) for part in args.box.split(",")]
            if len(box) != 4:
                raise ValueError
        except ValueError:
            raise SystemExit("--box wants x1,y1,x2,y2")

    values = probe(args.image, box)
    print("frame %dx%d" % (values["width"], values["height"]))
    print("hp    %s" % _fmt(values["hp"], "pct"))
    print("ammo  %s" % ammo_text(values["ammo"]))
    print("super %s" % _fmt(values["super"], "pct"))
    print("clock %s" % _fmt(values["clock"], "clock"))
    print("zones: ammo %s | super %s | clock %s"
          % (DEFAULT_LAYOUT.ammo, DEFAULT_LAYOUT.super, DEFAULT_LAYOUT.clock))
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
