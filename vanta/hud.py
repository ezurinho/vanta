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
from dataclasses import dataclass, field

from .geometry import Rect
from .tracking import pair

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
    # Legacy: Pyla-style HUDs that draw the pips in a corner. The game itself
    # draws health and ammo above the brawler, which read_overhead finds.
    ammo=(Zone(0.760, 0.700, 0.026, 0.034),
          Zone(0.812, 0.686, 0.026, 0.034),
          Zone(0.864, 0.700, 0.026, 0.034)),
    # Measured on a 1297x780 default MuMu capture: the super button sits at
    # (1208, 589) with its charge ring at r=65, so the zone is 155 px wide and
    # 0.42 of it lands on the ring.
    super=Zone(0.872, 0.656, 0.120, 0.199),
    clock=Zone(0.435, 0.022, 0.130, 0.055),
)


@dataclass
class Hud:
    hp: float | None = None
    ammo: float | None = None
    super_charge: float | None = None
    time_left: float | None = None
    enemy_hp: list[float | None] = field(default_factory=list)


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

    def row(self, y: int, x1: int = 0, x2: int | None = None) -> list[tuple[int, int, int]]:
        """One row of pixels, x1..x2.

        The HUD reader scans tens of thousands of pixels per frame; going
        through `at()` for each was 6 ms of the 16 ms budget. A slice per row
        is the same work in Python's own loop.
        """
        if y < 0 or y >= self.height:
            return []
        x2 = self.width if x2 is None else x2
        x1 = max(0, x1)
        x2 = min(self.width, x2)
        if x2 <= x1:
            return []
        d = self.data
        if self._numpy:
            # tolist() converts in C; building a tuple per pixel was 26x
            # slower and dominated a real 1297x780 frame's HUD read.
            return d[y, x1:x2].tolist()
        if self._flat:
            i = (y * self.width + x1) * 3
            chunk = d[i:i + (x2 - x1) * 3]
            return [tuple(chunk[j:j + 3]) for j in range(0, len(chunk) - 2, 3)]
        return [tuple(int(v) for v in px) for px in d[y][x1:x2]]

    def hot_runs(self, y: int, x1: int = 0, x2: int | None = None,
                 min_span: int = 3) -> list[tuple[int, int]]:
        """Runs of saturated, bright pixels in one row, ends inclusive.

        This is the health-bar and ammo-pip scanner. It reads the row in place
        instead of building a tuple per pixel: the old `row()` path allocated
        about 1.5M tuples per sandbox match, and that allocation was the second
        largest cost after the pixel comparisons themselves. `min_span` is the
        same minimum run length the old Python loop filtered for.
        """
        if y < 0 or y >= self.height:
            return []
        x2 = self.width if x2 is None else x2
        x1 = max(0, x1)
        x2 = min(self.width, x2)
        if x2 <= x1:
            return []

        # `x2` is exclusive, like a slice. The old inclusive row helper passed
        # its right edge as x2 + 1 at every health-bar call site.
        runs: list[tuple[int, int]] = []
        start = None
        last = x2 - 1
        d = self.data
        if self._numpy:
            row = d[y, x1:x2]
            top = row.max(axis=1)
            low = row.min(axis=1)
            flags = ((top > 140) & ((top - low) > 55)).tolist()
            for offset, hot in enumerate(flags):
                x = x1 + offset
                if hot:
                    if start is None:
                        start = x
                elif start is not None:
                    if x - 1 - start >= min_span:
                        runs.append((start, x - 1))
                    start = None
        elif self._flat:
            i = (y * self.width + x1) * 3
            x = x1
            while x < x2:
                b = d[i]
                g = d[i + 1]
                r = d[i + 2]
                top = b if b > g else g
                if r > top:
                    top = r
                low = b if b < g else g
                if r < low:
                    low = r
                if top > 140 and top - low > 55:
                    if start is None:
                        start = x
                elif start is not None:
                    if x - 1 - start >= min_span:
                        runs.append((start, x - 1))
                    start = None
                i += 3
                x += 1
        else:
            row = d[y]
            for x in range(x1, x2):
                b, g, r = row[x]
                top = b if b > g else g
                if r > top:
                    top = r
                low = b if b < g else g
                if r < low:
                    low = r
                if top > 140 and top - low > 55:
                    if start is None:
                        start = x
                elif start is not None:
                    if x - 1 - start >= min_span:
                        runs.append((start, x - 1))
                    start = None
        if start is not None and last - start >= min_span:
            runs.append((start, last))
        return runs

    def ink_row(self, y: int, x1: int = 0, x2: int | None = None,
                threshold: int = 130) -> bytearray:
        """One row as 0/1 ink samples, for the blocky clock reader.

        Building the mask once lets the clock's column scan, its vertical span
        and each of its fifteen digit cells share the same pixel reads.
        """
        x2 = self.width if x2 is None else x2
        x1 = max(0, x1)
        x2 = min(self.width, x2)
        if y < 0 or y >= self.height or x2 <= x1:
            return bytearray()
        out = bytearray(x2 - x1)
        d = self.data
        if self._numpy:
            row = d[y, x1:x2]
            out[:] = (row.max(axis=1) > threshold).astype("uint8").tobytes()
        elif self._flat:
            i = (y * self.width + x1) * 3
            for j in range(len(out)):
                b = d[i]
                g = d[i + 1]
                r = d[i + 2]
                top = b if b > g else g
                if r > top:
                    top = r
                out[j] = 1 if top > threshold else 0
                i += 3
        else:
            row = d[y]
            for j, x in enumerate(range(x1, x2)):
                b, g, r = row[x]
                top = b if b > g else g
                if r > top:
                    top = r
                out[j] = 1 if top > threshold else 0
        return out


def as_frame(data, width: int, height: int) -> Frame:
    return data if isinstance(data, Frame) else Frame(data, width, height)


# ---------------------------------------------------------------- health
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
    # `row()` is one slice per row instead of one bounds-checked `at()` per
    # pixel. The offset keeps the original every-other-pixel parity when the
    # bar starts off-screen, where `at()` used to return black.
    first = max(0, x1)
    for y in range(top, bottom + 1):
        hits = reds = 0
        for offset, (b, g, r) in enumerate(frame.row(y, first, x2 + 1)):
            if (first + offset - x1) % 2:
                continue
            if g > 80 and g > r * 1.30 and g > b * 1.15:
                hits += 1
            elif r > 90 and r > g * 1.60 and r > b * 1.40:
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


# ------------------------------------------------------- overhead bar
def _is_dark_slot(px) -> bool:
    """An empty ammo slot: dark grey, not the black around the HUD.

    The game draws the three slots even when the magazine is empty, so they
    are the only way to tell 0/3 from "I cannot see the pips". Requiring
    some light and almost no colour keeps the map behind the bar from
    passing as a slot.
    """
    b, g, r = px
    top = max(b, g, r)
    return 15 <= top < 95 and top - min(b, g, r) < 40


def _dark_slots(frame: Frame, x1: int, x2: int, y1: int, y2: int) -> bool:
    """True when the three empty slots are visible under the health bar.

    Three dark rectangles are not enough: a uniform grey map behind the HUD
    looks exactly like that. The slots are separated by darker gaps, so the
    gaps must be darker than the slots themselves.
    """
    width = x2 - x1
    if width < 12:
        return False
    slot = width / 3.0
    for y in range(y1, y2 + 1):
        pixels = frame.row(y, x1, x2)
        if len(pixels) < width * 0.9:
            continue
        slot_means = []
        gap_means = []
        ok = True
        for i in range(3):
            a = int(i * slot) + 2
            b = int((i + 1) * slot) - 2
            if b <= a:
                ok = False
                break
            chunk = pixels[a:b]
            # Dark only: a hot row is either a lit pip (already handled) or a
            # bush, and a bush must never read as an empty magazine.
            present = sum(1 for px in chunk if _is_dark_slot(px))
            if present < len(chunk) * 0.6:
                ok = False
                break
            slot_means.append(sum(max(px) for px in chunk) / len(chunk))
            if i < 2:
                g1 = int((i + 1) * slot) - 1
                g2 = int((i + 1) * slot) + 2
                gap = pixels[g1:g2]
                if not gap:
                    ok = False
                    break
                gap_means.append(sum(max(px) for px in gap) / len(gap))
        if ok and gap_means and min(slot_means) - max(gap_means) >= 10.0:
            return True
    return False


def read_overhead(frame: Frame, box: Rect) -> tuple[float | None, float | None]:
    """Health and ammo from the bar above the brawler's head.

    The real game puts both there: a thin health bar as wide as the sprite,
    and the three ammo pips right under it, sharing its width. That is a
    distinctive pair, which is what makes it safe to find: a bush or a gem is
    not followed by a row of three segments of the same width.

    Health is the filled part over the bar's full width, which the sprite
    gives: measured 71 px of bar on a 70 px brawler in a 1297x780 MuMu
    capture. Pyla's own HUD draws the pips at fixed zones; this is the other
    layout, and the one a real phone or emulator uses by default.
    """
    width = box.width
    height = box.height
    if width < 14 or height < 14:
        return (None, None)
    cx = box.center[0]
    x1 = int(cx - width * 0.85)
    x2 = int(cx + width * 0.85)
    # The pips span the full bar, which is wider than the filled part of a
    # wounded brawler's bar, so they need their own window.
    bar_x1 = int(cx - width * 0.46)
    bar_x2 = int(cx + width * 0.46)
    top = int(box.y1 - max(12.0, height * 1.45))
    bottom = int(box.y1 - 2)
    if bottom <= top:
        return (None, None)

    # A bar is 5-6 px thick, so every second row is enough to hit it and
    # halves the scan.
    for y in range(top, bottom + 1, 2):
        runs = frame.hot_runs(y, x1, x2 + 1)
        if not runs:
            continue
        run = max(runs, key=lambda r: r[1] - r[0])
        length = run[1] - run[0] + 1
        if length < max(8.0, width * 0.45):
            continue
        # A bar is thick: two rows below must show the same run.
        if not [r for r in frame.hot_runs(y + 3, x1, x2 + 1)
                if abs((r[1] - r[0] + 1) - length) <= length * 0.25]:
            continue

        hp = max(0.0, min(1.0, length / (width * 0.92)))
        # The pips' top edge can merge them into two runs; the widest row is
        # the one that tells the truth.
        best = None
        # The pips are sized to the full bar, not to the filled part: a
        # wounded brawler still shows three slots.
        slot = width * 0.92 / 3.0
        for dy in range(6, 15):
            pips = frame.hot_runs(y + dy, bar_x1, bar_x2 + 1)
            # One lit pip is a real state (1 of 3) and must not read as empty.
            if not 1 <= len(pips) <= 3:
                continue
            # Each pip is about a third of the bar: that rejects a row of
            # unrelated bright pixels without needing all three to be lit.
            if all(0.5 * slot <= (p[1] - p[0] + 1) <= 1.4 * slot for p in pips):
                if best is None or len(pips) > len(best):
                    best = pips
                    if len(best) == 3:
                        break       # a full magazine cannot be beaten

        if best is None:
            # Without pips the only thing telling a bar from a bush is the
            # shape: a bar is a thin strip, a bush is a block.
            thickness = 1
            for step in (-1, 1):
                yy = y + step
                while top <= yy <= bottom:
                    if not any(abs((r[1] - r[0] + 1) - length) <= length * 0.25
                               for r in frame.hot_runs(yy, x1, x2 + 1)):
                        break
                    thickness += 1
                    yy += step
            if thickness > 6:
                continue
            # Only after the bar proved to be a thin strip: a bush with a grey
            # band below must never read as an empty magazine.
            if _dark_slots(frame, bar_x1, bar_x2, y + 6, y + 13):
                # Three dark slots and no lit pip is a real 0/3. Reporting
                # None there made a real-device bot keep tapping with
                # nothing to fire.
                return (hp, 0.0)
        return (hp, len(best) / 3.0 if best else None)
    return (None, None)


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
    if lit == 0:
        # A corner HUD with nothing lit looks exactly like a corner HUD that
        # is not there. Reporting zero made the bot stop firing with a full
        # magazine; unknown is the safer answer.
        return None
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


def _mask_runs(mask: list[bytearray], x1: int) -> list[tuple[int, int]]:
    """Column runs with at least two ink pixels, from a 0/1 row mask."""
    if not mask or not mask[0]:
        return []
    columns = [0] * len(mask[0])
    for row in mask:
        for i, ink in enumerate(row):
            if ink:
                columns[i] += 1
    runs: list[tuple[int, int]] = []
    start = None
    for i, count in enumerate(columns):
        if count >= 2 and start is None:
            start = i
        elif count < 2 and start is not None:
            runs.append((x1 + start, x1 + i))
            start = None
    if start is not None:
        runs.append((x1 + start, x1 + len(columns)))
    return runs


def _read_digit_mask(mask: list[bytearray], x1: int, x2: int,
                     y1: int, y2: int) -> str | None:
    """Read one digit from a 0/1 ink mask, in mask-local coordinates."""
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
                line = mask[y]
                for x in range(cx1, max(cx2, cx1 + 1)):
                    n += 1
                    ink += line[x]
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
    # One ink mask per zone: the column scan, the vertical span and all fifteen
    # digit cells then share the same pixel reads instead of rescanning.
    mask = [frame.ink_row(y, x1, x2) for y in range(y1, y2)]
    runs = _mask_runs(mask, x1)
    if not runs:
        return None
    widths = sorted(b - a for a, b in runs)
    median = widths[len(widths) // 2]
    digits = [(a, b) for a, b in runs if (b - a) >= median * 0.55]
    if not 2 <= len(digits) <= 4:
        return None

    # The zone has padding: the glyphs' own vertical span is the grid.
    left, right = digits[0][0], digits[-1][1]
    lx, rx = left - x1, right - x1
    top, bottom = y2, y1
    for offset, row in enumerate(mask):
        if any(row[lx:rx]):
            y = y1 + offset
            top = min(top, y)
            bottom = max(bottom, y)
    if bottom - top < 5:
        return None

    values = []
    for a, b in digits:
        value = _read_digit_mask(mask, a - x1, b - x1, top - y1, bottom + 1 - y1)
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
    def __init__(self, layout: HudLayout = DEFAULT_LAYOUT, clock_every: int = 15,
                 enemy_every: int = 6):
        self.layout = layout
        # Enemy bars change once per hit, not per frame. Reading three of them
        # at 60 Hz doubled the loop; 10 Hz is the same decision, 6x cheaper.
        self.enemy_every = max(1, int(enemy_every))
        # Tracked by position, not by list index: the detector sorts by score,
        # so the same two enemies swap places between frames. [x, y, hp, age]
        self._enemy_track: list = []
        # The clock shows seconds. Scanning its digits every frame was 4.5 ms
        # of a 16 ms budget for a number that changes once a second.
        self.clock_every = max(1, int(clock_every))
        self._frames = 0
        self._clock: float | None = None

    def _enemy_health(self, frame: Frame, enemies: list) -> list:
        """Health for up to three enemies, refreshed at `enemy_every` frames.

        Position is the identity: NMS reorders detections, so caching by
        index would hand one enemy's bar to another.
        """
        for entry in self._enemy_track:
            entry[3] += 1
        enemies = list(enemies or [])[:3]
        if not enemies:
            # Nobody on screen: an empty frame must drop the cached bars, or
            # the next enemy to walk through that spot inherits a dead one's
            # health until its own bar happens to be re-read.
            self._enemy_track = []
            return []
        centres = [box.center for box in enemies]
        matches, _unmatched = pair([(e[0], e[1]) for e in self._enemy_track], centres)
        held = {ni: oi for oi, ni in matches}
        values = []
        track = []
        for ni, box in enumerate(enemies):
            cx, cy = centres[ni]
            found = self._enemy_track[held[ni]] if ni in held else None
            if found is not None and found[3] < self.enemy_every:
                hp, age = found[2], found[3]
            else:
                hp = read_overhead(frame, box)[0] if box.width >= 14 else None
                age = 0
            track.append([cx, cy, hp, age])
            values.append(hp)
        self._enemy_track = track
        return values

    def read(self, data, player_box: Rect | None = None,
             width: int = 1280, height: int = 720,
             enemies: list | None = None) -> Hud:
        frame = as_frame(data, width, height)
        self._frames += 1
        if self._clock is None or self._frames % self.clock_every == 0:
            self._clock = read_clock(frame, self.layout.clock)
        hp = ammo = None
        if player_box is None:
            ammo = read_ammo(frame, self.layout.ammo)
        else:
            hp, ammo = read_overhead(frame, player_box)
            if hp is None:
                # HUDs that draw the bar right over the sprite, as Pyla does.
                hp = read_hp(frame, player_box)
            if ammo is None:
                # Pyla keeps the pips in a corner; the game puts them above
                # the head. If neither shows a lit pip, it stays unknown.
                ammo = read_ammo(frame, self.layout.ammo)
        # Enemy bars are the same shape as the player's, so the same reader
        # works. Three is the cap: at ~1 ms each this must not own the frame.
        enemy_hp = self._enemy_health(frame, enemies)
        return Hud(
            hp=hp,
            ammo=ammo,
            super_charge=read_super(frame, self.layout.super),
            time_left=self._clock,
            enemy_hp=enemy_hp,
        )
