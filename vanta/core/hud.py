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

A field that is unreadable for a moment is the one case in between: an effect
over the bar or a frame tear blanks a bar that is really there, and reporting
None for it reads as a reload that is not happening. The reader holds the last
good number for about a tenth of a second and says so in `Hud.stale`; after
that the field is None again, so the rule above still holds and a wrong number
never reaches the brain.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

from .gate import HELD, NO_MATCH, NO_RING, OK, STAGE_PROBE, UNREADABLE, Reading, is_match
from .geometry import Rect
from .track import close_to, track_like
from .tracking import pair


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


def _layout_number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s must be a number" % name)
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("%s must be finite" % name)
    return number


def _layout_box(item, name: str) -> Zone:
    if not isinstance(item, dict):
        raise ValueError("%s must be an object with x, y, w and h" % name)
    values = []
    for key in ("x", "y", "w", "h"):
        if key not in item:
            raise ValueError("%s is missing %s" % (name, key))
        values.append(_layout_number(item[key], "%s.%s" % (name, key)))
    x, y, w, h = values
    if w <= 0 or h <= 0:
        raise ValueError("%s needs a positive width and height" % name)
    if x < 0 or y < 0 or x + w > 1.0001 or y + h > 1.0001:
        raise ValueError("%s is outside the frame" % name)
    return Zone(x, y, w, h)


def _layout_frame(data: dict) -> tuple[float, float]:
    frame = data.get("frame")
    if frame is None:
        return 1280.0, 720.0
    if not isinstance(frame, (list, tuple)) or len(frame) != 2:
        raise ValueError("frame must be [width, height]")
    width = _layout_number(frame[0], "frame width")
    height = _layout_number(frame[1], "frame height")
    if width <= 0 or height <= 0:
        raise ValueError("frame must be positive")
    return width, height


def _layout_point_zone(item: dict, width: float, height: float,
                       name: str) -> Zone:
    point = item.get("point")
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        raise ValueError("%s point must be [x, y]" % name)
    x = _layout_number(point[0], "%s point x" % name)
    y = _layout_number(point[1], "%s point y" % name)
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        raise ValueError("%s point is outside the frame" % name)
    radius = _layout_number(item.get("radius", 0.06), "%s radius" % name)
    if radius <= 0:
        raise ValueError("%s radius must be positive" % name)
    pixels = radius * max(width, height)
    rw, rh = 2.0 * pixels / width, 2.0 * pixels / height
    x1, y1 = max(0.0, x - rw / 2.0), max(0.0, y - rh / 2.0)
    x2, y2 = min(1.0, x + rw / 2.0), min(1.0, y + rh / 2.0)
    if x2 <= x1 or y2 <= y1:
        raise ValueError("%s zone is empty after clamping to the frame" % name)
    return Zone(x1, y1, x2 - x1, y2 - y1)


@dataclass(frozen=True)
class HudLayout:
    ammo: tuple[Zone, Zone, Zone] | None = None
    super: Zone | None = None
    clock: Zone | None = None

    @classmethod
    def from_dict(cls, data: dict) -> "HudLayout":
        """Read a calibration file or a plain HUD block with plain errors."""
        if not isinstance(data, dict):
            raise ValueError("HUD layout must be a JSON object")
        hud = data.get("hud", data)
        if not isinstance(hud, dict):
            raise ValueError("hud must be a JSON object")
        width, height = _layout_frame(data)
        ammo = None
        raw_ammo = hud.get("ammo")
        if raw_ammo:
            if not isinstance(raw_ammo, list):
                raise ValueError("hud.ammo must be a list of boxes")
            if len(raw_ammo) < 3:
                raise ValueError("hud.ammo needs three boxes")
            zones = tuple(_layout_box(item, "hud.ammo[%d]" % index)
                          for index, item in enumerate(raw_ammo[:3]))
            ammo = (zones[0], zones[1], zones[2])
        super_zone = None
        raw_super = hud.get("super")
        if raw_super:
            if not isinstance(raw_super, dict):
                raise ValueError(
                    "hud.super must be a box or a point with a radius")
            if "point" in raw_super:
                super_zone = _layout_point_zone(raw_super, width, height,
                                                "hud.super")
            elif "x" in raw_super:
                super_zone = _layout_box(raw_super, "hud.super")
            else:
                raise ValueError(
                    "hud.super needs a point and radius, or x, y, w and h")
        clock_zone = None
        raw_clock = hud.get("clock")
        if raw_clock:
            clock_zone = _layout_box(raw_clock, "hud.clock")
        return cls(ammo=ammo, super=super_zone, clock=clock_zone)

    @classmethod
    def load(cls, path: str | None) -> "HudLayout":
        """Read the HUD block a `vanta calibrate` file writes."""
        if not path:
            return DEFAULT_LAYOUT
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except ValueError as error:
            raise ValueError("%s is not readable JSON: %s"
                             % (path, error)) from error
        try:
            return cls.from_dict(data)
        except ValueError as error:
            raise ValueError("%s: %s" % (path, error)) from error

    def summary(self) -> str:
        """Short words for a check line: `3 ammo boxes · super · clock`."""
        parts = []
        if self.ammo:
            parts.append("3 ammo boxes")
        if self.super:
            parts.append("super")
        if self.clock:
            parts.append("clock")
        return " \u00b7 ".join(parts) or "empty"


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
    # Fields that are the last good read instead of a read of this frame,
    # sorted: `("hp", "ammo")` is a held value from at most `HOLD` frames
    # ago. Empty is a normal, fresh frame, which is the usual case.
    stale: tuple = ()
    # Whole-read verdict: `ok`, `no_match` outside a match, `unreadable` when
    # every field was missed, or `stage_probe` for the clock-only probe.
    reason: str = OK
    # Per field: how much of the number is known. 1.0 read from this frame,
    # decays with the age of a hold, 0.0 no value.
    confidence: dict = field(default_factory=dict)
    # Per field: why it has no value (`no_match`, `unreadable`, `no_ring`,
    # `held`) or `ok`.
    reasons: dict = field(default_factory=dict)


HUD_FIELDS = ("hp", "ammo", "super_charge", "time_left", "enemy_hp")


class Frame:
    """Uniform pixel access over bytearray, numpy rows or list rows."""

    def __init__(self, data, width: int, height: int):
        self.width = int(width)
        self.height = int(height)
        self._numpy = hasattr(data, "shape")
        self._flat = isinstance(data, (bytes, bytearray, memoryview))
        if self._numpy:
            shape = tuple(getattr(data, "shape", ()) or ())
            self.channels = int(shape[2]) if len(shape) >= 3 else 1
            if self.channels >= 4:
                # A capture can carry alpha. Nothing here reads it, and the
                # readers unpack three values, so drop it once at the door.
                data = data[..., :3]
                self.channels = 3
        elif self._flat:
            self.channels = 3
        else:
            try:
                self.channels = len(data[0][0])
            except (IndexError, KeyError, TypeError):
                self.channels = 0
        self.data = data

    @property
    def problem(self) -> str | None:
        """Why this frame cannot be read, or None when it can.

        A capture whose side changed, a truncated packet or a greyscale
        buffer used to reach a numpy reader and raise there, one frame into
        a match. The readers ask this first and report "unreadable".
        """
        if self.width <= 0 or self.height <= 0:
            return "empty frame"
        if self._flat:
            if len(self.data) != self.width * self.height * 3:
                return "unexpected buffer size"
            return None
        if self._numpy:
            shape = tuple(getattr(self.data, "shape", ()) or ())
            if len(shape) < 3 or shape[2] < 3:
                return "missing colour channels"
            return None
        if self.channels < 3:
            return "missing colour channels"
        return None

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
            # numpy finds the flags in one pass and the loop reads the runs:
            # a transition-based extraction measured slower here (2.75 ms
            # against 2.29 ms over one frame's 87 rows) - a row is only a
            # hundred pixels, so array overhead is the whole cost.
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


def white_row(frame: Frame, y: int, x1: int, x2: int,
              min_brightness: int = 150, max_spread: int = 50) -> bytearray:
    """One row as 0/1 samples for near-white ink only.

    The match clock is white on a dark pill.  The map behind it is coloured
    (pink snow, red jerseys), and `ink_row` counts any bright pixel, so its
    column runs merged with the map and `read_clock` returned None on every
    real match frame.  A white pixel has a high floor and a small channel
    spread; coloured art fails both tests.
    """
    x1 = max(0, x1)
    x2 = min(frame.width, x2)
    if y < 0 or y >= frame.height or x2 <= x1:
        return bytearray()
    out = bytearray(x2 - x1)
    data = frame.data
    if frame._numpy:
        row = data[y, x1:x2]
        low = row.min(axis=1)
        spread = row.max(axis=1).astype("int16") - low.astype("int16")
        out[:] = ((low > min_brightness) & (spread < max_spread)).astype(
            "uint8").tobytes()
    elif frame._flat:
        i = (y * frame.width + x1) * 3
        for j in range(len(out)):
            b = data[i]
            g = data[i + 1]
            r = data[i + 2]
            low = min(b, g, r)
            high = max(b, g, r)
            out[j] = 1 if low > min_brightness and high - low < max_spread else 0
            i += 3
    else:
        row = data[y]
        for j, x in enumerate(range(x1, x2)):
            b, g, r = row[x]
            low = min(b, g, r)
            high = max(b, g, r)
            out[j] = 1 if low > min_brightness and high - low < max_spread else 0
    return out


# ---------------------------------------------------------------- health
def read_hp(frame: Frame, box: Rect) -> float | None:
    """Fill of the bar above a brawler, as 0..1.

    The bar is as wide as the brawler, so the player box is the ruler: no
    calibration, no assumptions about resolution.
    """
    if frame.problem is not None:
        return None
    width = box.width
    if width < 16:
        return None
    cx = box.center[0]
    x1 = int(cx - width * 0.55)
    x2 = int(cx + width * 0.55)
    # The overhead bar floats 0.55 bar-widths above the sprite, so the strip
    # has to reach further than the old 0.40: a Pyla-style HUD drawn right on
    # the head is the other layout this fallback exists for.
    top = int(box.y1 - max(8.0, width * 0.72))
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


# The bar's dark track rule lives in `vanta/track.py`: the scan and this
# reader had two copies of the same thresholds and they drift.

# The bar floats over the brawler and is as wide as it, so its fill starts
# at the body's left edge. The trophy counter above the bar and the ammo pips
# below it are centred, which starts them further right.
BAR_LEFT_TOLERANCE = 0.05


def _track_end(frame: Frame, y: int, start: int, limit: int) -> int:
    """Where the dark track that starts at `start` ends, exclusive."""
    if start >= limit:
        return start
    b0, g0, r0 = frame.at(start, y)
    if not track_like(b0, g0, r0):
        return start
    end = start + 1
    for x in range(start + 1, limit):
        b, g, r = frame.at(x, y)
        if not (track_like(b, g, r) and close_to(b, g, r, (b0, g0, r0))):
            break
        end = x + 1
    return end


def _bar_row(frame: Frame, y: int, x1: int, x2: int, left: float,
              width: float) -> tuple[int, int] | None:
    """The bar's (lit width, full track) on one row, or None if not the bar.

    A bar is one long run that starts at the body's left edge and whose dark
    track carries on to the body's right edge. That is what the two look-alikes
    cannot fake: the trophy counter above the bar is a centred number, so it
    starts several pixels right of the bar's edge, and the three ammo pips
    below it are three short runs over slots that are red-led, not navy.

    The counter is printed over the bar's top rows, so those rows are short.
    The caller keeps the widest row, which is the real fill.
    """
    runs = frame.hot_runs(y, x1, x2 + 1)
    if not runs:
        return None
    # The run that starts at the bar's edge, never the widest one: a HUD
    # button at the right of the window is wider than the bar's covered
    # top row, and the counter is printed over that row.
    start, end = min(runs, key=lambda span: abs(span[0] - left))
    if abs(start - left) > width * BAR_LEFT_TOLERANCE:
        return None
    length = end - start + 1
    # The fill's edge is antialiased for a pixel or three before the dark
    # track starts: the track is looked for right after that fringe.
    track = end + 1
    for x in range(end + 1, min(end + 5, int(x2) + 1)):
        if track_like(*frame.at(x, y)):
            track = _track_end(frame, y, x, int(x2) + 1)
            break
    total = track - start
    if track == end + 1:
        # A full bar has no track left to read. Without one, a short run
        # here is the trophy counter or a name, not a health bar.
        if length < width * 0.85:
            return None
        total = length
    if total < width * 0.85 or total > width * 1.15:
        return None
    # Do not cap by width here: a 96% bar and a full bar both leave a few
    # dark pixels at the rounded end, so a width cap turned 0.96 into 1.0.
    # A full bar is the `track == end + 1` case above; real dark track below
    # that width is health, however few pixels are left.
    return length, total


def _bar_rows_numpy(frame: Frame, top: int, bottom: int, x1: int, x2: int,
                     left: float, width: float) -> tuple[int, int, int] | None:
    """The widest bar row in one numpy pass, with its dark track.

    `read_overhead` used to call `hot_runs` once per sampled row: 1.25M
    Python scans in ten bench matches, and the largest HUD cost by far. The
    same hot threshold, four-pixel minimum run and "first widest row" rule
    are decided from the whole band, then only the winning row is scanned
    for its track.
    """
    import numpy as np

    if frame.problem is not None or not (frame._flat or frame._numpy):
        # Synthetic and test frames are short Python lists; the scalar path
        # is exact there and the bench's frames are a flat bytearray. A bad
        # buffer would make the reshape below raise, so it reads as no bar.
        return None
    y2 = min(frame.height - 1, bottom)
    if y2 < top or x1 < 0 or x2 < x1:
        return None
    if frame._flat:
        # A view, not a copy: the sim's bytearray is already in memory.
        rows = np.frombuffer(frame.data, dtype=np.uint8).reshape(
            frame.height, frame.width, 3)[top:y2 + 1:2, x1:x2 + 1]
    elif frame._numpy:
        rows = frame.data[top:y2 + 1:2, x1:x2 + 1]
    else:
        return None
    if rows.size == 0:
        return None
    high = rows.max(axis=2)
    low = rows.min(axis=2)
    hot = (high > 140) & ((high - low) > 55)
    # One zero border so a run that touches the window still has both ends;
    # transition masks instead of `np.pad` and a diff, which were another
    # 6 s per ten matches.
    padded = np.zeros((hot.shape[0], hot.shape[1] + 2), dtype=bool)
    padded[:, 1:-1] = hot
    rising = padded[:, 1:] & ~padded[:, :-1]
    falling = padded[:, :-1] & ~padded[:, 1:]
    start_rows, start_cols = np.nonzero(rising)
    _end_rows, end_cols = np.nonzero(falling)
    if start_rows.size == 0:
        return None
    starts = x1 + start_cols - 1
    ends = x1 + end_cols - 1
    lengths = ends - starts
    # `hot_runs(min_span=3)` drops a run shorter than four pixels.
    keep = lengths >= 4
    if not keep.any():
        return None
    # Rebuild the scalar order: per row it takes the run nearest the bar's
    # left edge, rejects that row if it is too far, then keeps the widest
    # surviving row. Trying the scalar row for each candidate keeps a tall
    # trophy counter from shadowing a real, narrower bar below it.
    rows_by_index: dict[int, list[tuple[float, int, int]]] = {}
    for row, start, length in zip(start_rows[keep], starts[keep],
                                 lengths[keep], strict=True):
        rows_by_index.setdefault(int(row), []).append(
            (abs(int(start) - left), int(start), int(length)))
    candidates = []
    for row, runs in rows_by_index.items():
        distance, _start, length = min(runs)
        if distance <= width * BAR_LEFT_TOLERANCE:
            candidates.append((length, top + row * 2))
    for _length, y in sorted(candidates, key=lambda item: (-item[0], item[1])):
        span = _bar_row(frame, y, x1, x2, left, width)
        if span is not None:
            return span[0], span[1], y
    return None


def _pips_numpy(frame: Frame, bar_y: int, x1: int, x2: int,
                 slot: float) -> int | None:
    """Pip count in the nine rows under the bar, in one numpy pass.

    The row loop used to call `hot_runs` nine times per body, 270k Python
    row scans in ten matches. The same one-to-three runs and pip width
    test are applied to all nine rows at once.
    """
    import numpy as np

    if frame.problem is not None:
        return None
    top = bar_y + 6
    bottom = min(frame.height, bar_y + 15)
    if bottom <= top or x2 <= x1:
        return None
    if frame._flat:
        base = np.frombuffer(frame.data, dtype=np.uint8).reshape(
            frame.height, frame.width, 3)
    else:
        base = frame.data
    rows = base[top:bottom, x1:x2]
    if rows.size == 0:
        return None
    high = rows.max(axis=2)
    low = rows.min(axis=2)
    hot = (high > 140) & ((high - low) > 55)
    padded = np.zeros((hot.shape[0], hot.shape[1] + 2), dtype=bool)
    padded[:, 1:-1] = hot
    rising = padded[:, 1:] & ~padded[:, :-1]
    falling = padded[:, :-1] & ~padded[:, 1:]
    run_rows, start_cols = np.nonzero(rising)
    _end_rows, end_cols = np.nonzero(falling)
    if run_rows.size == 0:
        return None
    lengths = end_cols - start_cols
    # `hot_runs(min_span=3)` drops runs shorter than four pixels, and a
    # pip is about a third of the bar: both checks are the scalar ones.
    valid = (lengths >= 4) & ((lengths >= 0.5 * slot)
                             & (lengths <= 1.4 * slot))
    row_count = np.bincount(run_rows, minlength=hot.shape[0])
    good_count = np.bincount(run_rows[valid], minlength=hot.shape[0])
    candidates = np.flatnonzero((row_count == good_count)
                                & (row_count >= 1) & (row_count <= 3))
    if candidates.size == 0:
        return None
    counts = row_count[candidates]
    return int(counts[int(np.argmax(counts))])   # ties keep the first row


def bar_pips(frame: Frame, bar: Rect | None) -> str:
    """The three-slot ammo strip under the player's bar: `lit`, `empty` or ``.

    The strip is shape first: three runs of near-equal width, centred on the
    bar and a few pixels under it, are the pips.  Colour only separates the
    game's orange ammo from a collection card's green bar.  A card can carry
    a bar, but not that attached strip.  A four-pixel pip is the reason the
    scan is full resolution, as with the bar itself.
    """
    if bar is None:
        return ""
    width = frame.width
    cx = (bar.x1 + bar.x2) / 2.0
    half = min(width * 0.09, max(20.0, (bar.x2 - bar.x1) * 0.80))
    x1 = max(0, int(cx - half))
    x2 = min(frame.width, int(cx + half))
    if x2 - x1 < 12:
        return ""
    slot_min = max(4, int(width * 0.004))
    slot_max = max(slot_min + 1, int(width * 0.045))
    span_min = int(width * 0.025)
    span_max = int(width * 0.115)
    top = int(bar.y2) + 2
    streak = 0
    for y in range(top, min(frame.height, top + 18)):
        pixels = frame.row(y, x1, x2)
        runs: list[tuple[int, int]] = []
        start = None
        for index, px in enumerate(pixels):
            if max(px) > 140:
                if start is None:
                    start = index
            elif start is not None:
                runs.append((start, index))
                start = None
        if start is not None:
            runs.append((start, len(pixels)))
        # A pip's dark border can split it in two: join runs one pixel apart.
        merged: list[tuple[int, int]] = []
        for a, b in runs:
            if merged and a - merged[-1][1] <= 1:
                merged[-1] = (merged[-1][0], b)
            else:
                merged.append((a, b))
        # Map art can share the row with the strip: keep the three wide runs.
        widths = sorted(b - a for a, b in merged)
        if not widths:
            streak = 0
            continue
        median = widths[len(widths) // 2]
        merged = [(a, b) for a, b in merged
                  if b - a >= max(4, median * 0.45)]
        if len(merged) != 3:
            streak = 0
            continue
        widths = [b - a for a, b in merged]
        span = merged[-1][1] - merged[0][0]
        mid = x1 + (merged[0][0] + merged[-1][1]) / 2.0
        # The pips are the game's orange ammo colour.  Brightness alone also
        # matches a green card bar and the map's yellow bricks.
        orange = 0
        for a, b in merged:
            chunk = pixels[a:b]
            if not len(chunk):
                continue
            mean = [sum(px[i] for px in chunk) / len(chunk) for i in range(3)]
            if (mean[2] > 140 and mean[2] - mean[0] > 55
                    and 40 < mean[1] < 185):
                orange += 1
        if (min(widths) >= slot_min and max(widths) <= slot_max
                and max(widths) <= min(widths) * 1.8
                and span_min <= span <= span_max
                and orange == 3
                and abs(mid - cx) <= max(4.0, width * 0.012)):
            streak += 1
            if streak >= 3:
                return "lit"
        else:
            streak = 0
    # An empty magazine keeps the three dark slots: the strip is still there.
    if _dark_slots(frame, int(cx - half), int(cx + half), top + 2, top + 12):
        return "empty"
    return ""


def locate_player_bar(frame, width: int, height: int) -> Rect | None:
    """The player's bar from the frame alone, or None.

    The live world normally hands over the player box. When it does not (a
    bush, a respawn, a model that skipped one frame) the bar is still on
    screen, and "no box" was being read as "no match". The scan is the scene
    reader's, not a second copy, and the camera anchor stops a menu bar (the
    lobby's power strip) from passing as the player.
    """
    try:
        from .screenvision import find_bars, find_player_bar, pick_player
    except Exception:
        return None
    # The dedicated full-resolution pass first: the generic scan samples
    # every second pixel and drops a 4-6 px Showdown bar below its row floor.
    try:
        thin = find_player_bar(frame, int(width), int(height))
    except Exception:
        thin = None
    if thin is not None:
        return thin.rect
    try:
        bar = pick_player(find_bars(frame), int(width), int(height))
    except Exception:
        return None
    if bar is None:
        return None
    cx, cy = bar.rect.center
    if abs(cx - width / 2.0) > width * 0.10:
        return None
    # The camera keeps the player near the middle, but a player at the bottom
    # of the arena has the bar at 0.56 of the frame height; the old 0.12 band
    # rejected a real bar and the live route armed with HP unknown. The lobby
    # power strip sits at the very bottom, outside this wider band.
    if abs(cy - height * 0.41) > height * 0.22:
        return None
    return bar.rect


def match_signals(frame, width: int, height: int) -> dict:
    """The live proof that the game is in a match, from the frame alone.

    Two positive anchors, both shape, and either one proves: the dark clock
    pill with its white glyphs at the top centre, or the player's own bar
    with its three-slot ammo strip under it.  A bar alone is not enough (a
    card can carry one), and the attack ring is a report field only: the
    lobby's PLAY button is bright too.  The exact seconds are not decoded;
    see `clock_visible` and `bar_pips`.

    Measured on a hand-checked 96-frame sample of `captures/states` (43 live
    matches, 53 menus): this proof finds 40 of the 43 (93.0%) and none of the
    53 menus.  The old bar+clock+ring rule found 27 of 43 (62.8%) because a
    death screen hides the bar and the ring, and the mode's own banner can
    cover the clock.  The labels in that folder are not ground truth: a
    third of the frames named `result` and `brawler_select` are live matches.
    """
    from .match_gate import ATTACK_LIT, attack_brightness

    wrapped = as_frame(frame, width, height)
    raw = wrapped.data
    bar = locate_player_bar(raw, width, height)
    clock = clock_visible(wrapped, DEFAULT_LAYOUT.clock)
    score = score_visible(raw)
    attack = attack_brightness(raw) >= ATTACK_LIT
    pips = bar_pips(wrapped, bar)
    # The ammo strip is the second proof: a player bar with its three-slot
    # magazine under it is a live arena even when the clock is covered (a
    # respawn, a kill effect, the mode's banner, the top of a map).  `attack`
    # stays a report field: the lobby's PLAY button is bright too, so it
    # cannot prove alone.  Neither anchor requires the other: a death screen
    # keeps the clock and loses the bar.
    proven = bool(clock or pips)
    if clock:
        gate_reason = "clock"
    elif pips:
        gate_reason = "pips"
    elif bar is not None:
        gate_reason = "bar_only"
    else:
        gate_reason = "no_hud"
    return {
        "bar": bar,
        "clock": bool(clock),
        "clock_value": read_clock(wrapped, DEFAULT_LAYOUT.clock),
        "score": bool(score),
        "attack": bool(attack),
        "pips": pips,
        "gate_reason": gate_reason,
        "proven": proven,
        # The clock pill is the match-only HUD: no menu, result panel or
        # collection card carries it.  A dead player shows neither the bar
        # nor the joystick (four of the eleven real frames are death
        # screens), so a control requirement would drop real matches.  The
        # 08:20 brawler lobby that armed the prewarm has no clock and fails
        # here.
        "match": bool(clock),
    }


def read_overhead(frame: Frame, box: Rect) -> tuple[float | None, float | None]:
    """Health and ammo from the bar above the brawler's head.

    The real game puts both there: a thin health bar as wide as the sprite,
    and the three ammo pips right under it, sharing its width. Health is the
    filled part over the bar's full track, so a wounded brawler's short fill
    is still measured against the bar and not against itself: measured on a
    real 1080p frame, an 86 px fill on a 111 px bar is 77% and used to read
    100%. Pyla's own HUD draws the pips at fixed zones; this is the other
    layout, and the one a real phone or emulator uses by default.

    The bar is found by its track, not by the first bright strip in a tall
    window. A real damaged frame has the trophy counter printed over the bar
    in white and three orange pips under it: scanning down from 160 px above
    the body found the counter's outline first and read 13% health, and a
    whole brawler's width above the body is also where the HUD buttons are.
    """
    width = box.width
    height = box.height
    if width < 14 or height < 14:
        return (None, None)
    cx = box.center[0]
    left = cx - width * 0.5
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

    # Every second row is enough to hit a 5-6 px bar and halves the scan.
    # The widest row wins, because the counter covers the bar's top rows.
    best = 0
    track = 0
    bar_y = -1
    if frame._flat or frame._numpy:
        row_span = _bar_rows_numpy(frame, top, bottom, x1, x2, left, width)
        if row_span is not None:
            best, track, bar_y = row_span
    else:
        for y in range(top, bottom + 1, 2):
            span = _bar_row(frame, y, x1, x2, left, width)
            if span is not None and span[0] > best:
                best, track, bar_y = span[0], span[1], y
    # The track is the ruler, not the body box: a brawler's sprite is about
    # the bar wide, but a wounded bar is mostly track, and dividing by the box
    # read the enemy at 0.43 when its own bar says 0.40. A tenth of the bar is
    # still a fill (the floor is 5%, not the old 12%).
    if bar_y < 0 or best < max(5.0, width * 0.05):
        return (None, None)

    hp = max(0.0, min(1.0, best / float(max(1, track))))
    # A full bar's right cap is rounded: its dark edge is 2-5 px and changes
    # width from row to row, while real health track is the same width on
    # every row (4 px on a 96% bar, 1 px on a 99% one). Without this the
    # MuMu full capture read 94.7%, but a width-only cap turned 96% into
    # 100%, which is the wrong direction for health.
    if (0 < track - best < width * 0.12 and hp < 0.98
            and (frame._numpy or frame._flat)):
        import numpy as np

        if frame._flat:
            base = np.frombuffer(frame.data, dtype=np.uint8).reshape(
                frame.height, frame.width, 3)
        else:
            base = frame.data
        cap_top = max(0, bar_y - 2)
        cap_bottom = min(frame.height, bar_y + 6)
        block = base[cap_top:cap_bottom, x1:x2 + 1].astype(np.int16)
        if block.size:
            dark = track_like(block[:, :, 0], block[:, :, 1], block[:, :, 2])
            dark[:, :max(0, best)] = False
            counts = dark.sum(axis=1)
            counts = counts[counts > 0]
            if (counts.size >= 2 and counts.max() <= max(6, width * 0.12)
                    and counts.max() - counts.min() >= 1):
                hp = 1.0
    # The pips' top edge can merge them into two runs; the widest row is
    # the one that tells the truth.
    pips_count = None
    # The pips are sized to the full bar, not to the filled part: a
    # wounded brawler still shows three slots.
    slot = width * 0.92 / 3.0
    if frame._numpy or frame._flat:
        pips_count = _pips_numpy(frame, bar_y, bar_x1, bar_x2 + 1, slot)
    else:
        for dy in range(6, 15):
            pips = frame.hot_runs(bar_y + dy, bar_x1, bar_x2 + 1)
            # One lit pip is a real state (1 of 3) and must not read as empty.
            if not 1 <= len(pips) <= 3:
                continue
            # Each pip is about a third of the bar: that rejects a row of
            # unrelated bright pixels without needing all three to be lit.
            if all(0.5 * slot <= (p[1] - p[0] + 1) <= 1.4 * slot
                   for p in pips):
                if pips_count is None or len(pips) > pips_count:
                    pips_count = len(pips)
                    if pips_count == 3:
                        break       # a full magazine cannot be beaten

    if pips_count is None:
        # Without pips the only thing telling a bar from a bush is the
        # shape: a bar is a thin strip, a bush is a block.
        thickness = 1
        for step in (-1, 1):
            yy = bar_y + step
            while top <= yy <= bottom:
                if not any(abs((r[1] - r[0] + 1) - best) <= best * 0.25
                           for r in frame.hot_runs(yy, x1, x2 + 1)):
                    break
                thickness += 1
                yy += step
        # The thickest real bar measured 12 rows; a bush or a HUD block is
        # tens of rows tall. Six was a bar's own height inside its border.
        if thickness > 20:
            return (None, None)
        # Only after the bar proved to be a thin strip: a bush with a grey
        # band below must never read as an empty magazine.
        if _dark_slots(frame, bar_x1, bar_x2, bar_y + 6, bar_y + 13):
            # Three dark slots and no lit pip is a real 0/3. Reporting
            # None there made a real-device bot keep tapping with
            # nothing to fire.
            return (hp, 0.0)
    return (hp, pips_count / 3.0 if pips_count else None)


# ---------------------------------------------------------------- ammo
def read_ammo(frame: Frame, zones) -> float | None:
    if frame.problem is not None or not zones:
        return None
    if frame._numpy or frame._flat:
        if frame._flat:
            import numpy as np

            base = np.frombuffer(frame.data, dtype=np.uint8).reshape(
                frame.height, frame.width, 3)
        else:
            base = frame.data
        lit = 0
        for zone in zones:
            x1, y1, x2, y2 = zone.pixels(frame.width, frame.height)
            if x2 <= x1 or y2 <= y1:
                continue
            # One max per sampled pixel, not one tuple per pixel: this
            # reader runs every frame on three zones.
            cells = base[y1:y2, x1:x2:2].max(axis=2)
            total = int(cells.size)
            if total == 0:
                return None
            if int((cells > 150).sum()) / total > 0.40:
                lit += 1
        if lit == 0:
            return None
        return lit / len(zones)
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
def super_reading(frame: Frame, zone: Zone | None) -> Reading:
    """Fraction of the charge ring that is lit, with the ring's own evidence.

    The ring fills clockwise from the top, so sampling the circle in 24
    sectors and counting the lit ones gives the charge directly. A launcher
    corner has no ring at all: without a sharp edge between the ring radius
    and the button's inside, the reader returns `no_ring` instead of 0.0,
    because "empty" and "not there" are different facts.
    """
    if zone is None or frame.problem is not None:
        return Reading(None, 0.0, UNREADABLE)
    x1, y1, x2, y2 = zone.pixels(frame.width, frame.height)
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0
    radius = min(x2 - x1, y2 - y1) * 0.42
    if radius < 5:
        return Reading(None, 0.0, UNREADABLE)
    sectors = 24
    lit = 0
    contrast = 0
    for i in range(sectors):
        a = -math.pi / 2 + 2 * math.pi * (i + 0.5) / sectors
        outer = None
        found = False
        for rr in (radius * 0.88, radius, radius * 1.12):
            b, g, r = frame.at(int(cx + math.cos(a) * rr), int(cy + math.sin(a) * rr))
            outer = (b, g, r)
            if r > 140 and g > 100 and b < 140:
                found = True
                break
        if found:
            lit += 1
        inner = frame.at(int(cx + math.cos(a) * radius * 0.5),
                         int(cy + math.sin(a) * radius * 0.5))
        if outer is not None and max(abs(o - i) for o, i in zip(outer, inner, strict=True)) >= 25:
            contrast += 1
    if contrast < 2:
        return Reading(None, 0.0, NO_RING)
    return Reading(lit / sectors, min(1.0, contrast / 8.0), OK)


def read_super(frame: Frame, zone: Zone | None) -> float | None:
    """The charge fraction, or None when the ring is absent/unreadable."""
    return super_reading(frame, zone).value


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
        distance = sum(a != b for pa, pb in zip(pattern, shape, strict=True)
                       for a, b in zip(pa, pb, strict=True))
        if distance < best_distance:
            best, best_distance = digit, distance
    return best if best_distance <= 2 else None


def _clock_pill(frame: Frame, x1: int, y1: int,
                x2: int, y2: int) -> tuple[int, int, int, int] | None:
    """The dark rounded box behind the clock, inside the layout zone.

    The zone also holds map art: a white oval sat above the digits and merged
    every white run, so the reader returned None on all 11 real match frames.
    The clock is the only dark block there; its box clips the digits away from
    the art.
    """
    rows = []
    for y in range(y1, y2):
        pixels = frame.row(y, x1, x2)
        rows.append([1 if max(px) < 95 else 0 for px in pixels])
    if not rows:
        return None
    need_row = max(6, (x2 - x1) // 8)
    best = (0, 0)
    start = None
    for index, count in enumerate([sum(row) for row in rows] + [0]):
        if count >= need_row:
            if start is None:
                start = index
        elif start is not None:
            if index - start > best[1] - best[0]:
                best = (start, index)
            start = None
    top, bottom = best
    if bottom - top < 8:
        return None
    band = rows[top:bottom]
    columns = [sum(row[x] for row in band) for x in range(x2 - x1)]
    need_col = max(3, (bottom - top) // 3)
    dark = [x for x, count in enumerate(columns) if count >= need_col]
    if len(dark) < 10:
        return None
    left, right = dark[0], dark[-1] + 1
    if right - left < 24 or (right - left) > (x2 - x1):
        return None
    return (x1 + left, y1 + top, x1 + right, y1 + bottom)


def clock_visible(frame: Frame, zone: Zone | None) -> bool:
    """True when the match clock is on screen.

    The exact digits are not needed for the match proof, and this font is not
    the blocky 3x5 one the digit table was built for: the real `2` sampled as
    a rounded eight.  The clock *is* the dark pill at the top centre with two
    to four white glyphs and a colon inside it, and no menu has that shape.
    """
    if zone is None:
        return False
    x1, y1, x2, y2 = zone.pixels(frame.width, frame.height)
    pill = _clock_pill(frame, x1, y1, x2, y2)
    if pill is None:
        return False
    x1, y1, x2, y2 = pill
    mask = [white_row(frame, y, x1, x2) for y in range(y1, y2)]
    runs = _mask_runs(mask, x1)
    glyphs = [b - a for a, b in runs if b - a >= 6]
    small = [b - a for a, b in runs if 2 <= b - a < 6]
    if not 2 <= len(glyphs) <= 4 or not small:
        return False
    left, right = runs[0][0], runs[-1][1]
    top, bottom = y2, y1
    for offset, row in enumerate(mask):
        if any(row[left - x1:right - x1]):
            top = min(top, y1 + offset)
            bottom = max(bottom, y1 + offset)
    return bottom - top >= 10


def score_visible(frame) -> bool:
    """A Hot Zone score strip: a red and a blue run at the top left.

    Kept as evidence for the report, not as a required signal: on the 11 real
    Hot Zone frames the strips are drawn in the mode's own palette and did not
    match these thresholds.  The proof uses the clock and the attack ring.
    """
    try:
        import numpy as np
    except Exception:
        return False
    img = np.asarray(frame)
    if img.ndim != 3 or img.shape[2] < 3:
        return False
    height, width = img.shape[:2]
    band = img[int(0.02 * height):int(0.16 * height),
               int(0.01 * width):int(0.20 * width)]
    blue = band[..., 0].astype(int)
    green = band[..., 1].astype(int)
    red = band[..., 2].astype(int)
    red_mask = (red > 140) & (green < 80) & (blue < 100)
    blue_mask = (blue > 130) & (red < 110)

    def strip(mask) -> bool:
        rows = 0
        for row in mask:
            run = best = 0
            for value in row:
                run = run + 1 if value else 0
                best = max(best, run)
            if best >= 18:
                rows += 1
        return 3 <= rows <= 14

    return bool(strip(red_mask) and strip(blue_mask))


def read_clock(frame: Frame, zone: Zone | None) -> float | None:
    """Seconds left, from the match clock at the top of the screen."""
    if zone is None or frame.problem is not None:
        return None
    x1, y1, x2, y2 = zone.pixels(frame.width, frame.height)
    if x2 - x1 < 12 or y2 - y1 < 7:
        return None
    pill = _clock_pill(frame, x1, y1, x2, y2)
    if pill is None:
        return None
    x1, y1, x2, y2 = pill
    # White-only ink inside the pill: the digits are white, the pill is dark,
    # and the coloured map is outside the box.
    mask = [white_row(frame, y, x1, x2) for y in range(y1, y2)]
    runs = _mask_runs(mask, x1)
    if not runs:
        return None
    widths = sorted(b - a for a, b in runs)
    median = widths[len(widths) // 2]
    digits = [(a, b) for a, b in runs if (b - a) >= median * 0.55]
    if not 2 <= len(digits) <= 4:
        return None

    # The pill has padding: the glyphs' own vertical span is the grid.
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
                 enemy_every: int = 6, hold: int = 12):
        if layout is DEFAULT_LAYOUT:
            path = os.environ.get("VANTA_HUD_LAYOUT", "").strip()
            if path:
                layout = HudLayout.load(path)
        self.layout = layout
        # How long a field may be served from the last good read, in frames:
        # 12 is about 0.4 s at 30 fps and 0.2 s at 60. Long enough for an
        # effect over a bar, short enough that a dead player is not reported
        # alive for the rest of the fight.
        self.hold = max(0, int(hold))
        # The last good value per field and how many frames it has been held:
        # {"hp": [value, missed]}. `stale` is built from this.
        self._held: dict = {}
        self.held_frames = 0        # field reads served from the hold, total
        # Enemy bars change once per hit, not per frame. Reading three of them
        # at 60 Hz doubled the loop; 10 Hz is the same decision, 6x cheaper.
        self.enemy_every = max(1, int(enemy_every))
        # Tracked by position, not by list index: the detector sorts by score,
        # so the same two enemies swap places between frames. [x, y, hp, age]
        self._enemy_track: list = []
        # The clock shows seconds. Scanning its digits every frame was 1.8 ms
        # of a 16 ms budget for a number that changes once a second.
        self.clock_every = max(1, int(clock_every))
        self._frames = 0
        self._clock: float | None = None
        self._clock_wait = 0      # frames until the clock is scanned again

    @property
    def stale(self) -> tuple:
        """Fields served from the hold this frame, sorted.

        It is read after `read()`, so it describes the `Hud` that call
        returned: a caller that logs or reports a frame can say "hp is 0.4 s
        old" instead of treating a held number as a fresh one.
        """
        return tuple(sorted(name for name, entry in self._held.items()
                            if entry[1] > 0))

    def _settle(self, field_name: str, value):
        """A value, or the last good one for `hold` frames, marked stale.

        An unreadable field is not the same as an empty one: no bar over the
        player is not 0 hp, and no pip is not a reload. Holding the last
        good read for a few frames is what a player does through a flash,
        and after `hold` frames the field is unknown again -- the same rule
        that keeps a wrong number out of the brain, now with a way to say
        which numbers are old.
        """
        if value is not None:
            self._held[field_name] = [value, 0]
            return value
        entry = self._held.get(field_name)
        if entry is None:
            return None
        entry[1] += 1
        if entry[1] > self.hold:
            del self._held[field_name]
            return None
        self.held_frames += 1
        return entry[0]

    def reset(self) -> None:
        """Forget every hold: a new session must not inherit a stale number."""
        self._held = {}
        self._enemy_track = []
        self._clock = None
        self._clock_wait = 0
        self._frames = 0
        self.held_frames = 0

    def _enemy_health(self, frame: Frame, enemies: list) -> list:
        """Health for up to three enemies, refreshed at `enemy_every` frames.

        Position is the identity: NMS reorders detections, so caching by
        index would hand one enemy's bar to another.

        When the detector already measured the bar, its `fill` wins: that is
        the same pixels, read once, so `Bar.fill` and `enemy_health` cannot
        disagree about how hurt an enemy is (they did, by 1.2 pp on the same
        body, and a playstyle comparing one against a threshold while the
        detector aimed by the other is a bug waiting for a fight).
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
        # The loop hands over detections when the detector measured the bar
        # (they carry `fill`), and plain boxes from any other pipeline.
        boxes = [getattr(item, "box", item) for item in enemies]
        fills = [getattr(item, "fill", None) for item in enemies]
        centres = [box.center for box in boxes]
        matches, _unmatched = pair([(e[0], e[1]) for e in self._enemy_track], centres)
        held = {ni: oi for oi, ni in matches}
        values = []
        track = []
        for ni, box in enumerate(boxes):
            cx, cy = centres[ni]
            found = self._enemy_track[held[ni]] if ni in held else None
            known = fills[ni]
            if known is not None:
                hp, age = max(0.0, min(1.0, float(known))), 0
            elif found is not None and found[3] < self.enemy_every:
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
             enemies: list | None = None, stage=None,
             clock_only: bool = False, assume_match: bool = False) -> Hud:
        # Closed by default: `stage=None` is not a match. A bench or a
        # calibration shot, which has no stage machine, has to say
        # `assume_match=True`; every live and capture path passes the real
        # stage and anything but MATCH returns no values at all.
        if stage is None and assume_match:
            stage = "match"
        frame = as_frame(data, width, height)
        if frame.problem is not None:
            # A truncated or greyscale frame is a reading that says so, not
            # an exception one frame into a match. The fields stay empty.
            self.reset()
            return Hud(
                reason=UNREADABLE,
                confidence={name: 0.0 for name in HUD_FIELDS},
                reasons={name: UNREADABLE for name in HUD_FIELDS},
            )
        if clock_only:
            # The stage machine's own probe: a respawn keeps the clock
            # running, a result freezes it. Only the clock is read; no
            # health, ammo, super or enemy bar is touched outside a match.
            if not is_match(stage):
                return Hud(
                    reason=NO_MATCH,
                    confidence={name: 0.0 for name in HUD_FIELDS},
                    reasons={name: NO_MATCH for name in HUD_FIELDS},
                )
            if self._clock_wait <= 0:
                self._clock_wait = self.clock_every
                self._clock = read_clock(frame, self.layout.clock)
            self._clock_wait -= 1
            return Hud(
                time_left=self._clock,
                reason=STAGE_PROBE,
                confidence={"time_left": 1.0 if self._clock is not None else 0.0},
                reasons={"time_left": OK if self._clock is not None else UNREADABLE},
            )
        if not is_match(stage):
            # No match, no combat read: reset the holds so a number from the
            # last match cannot survive into the next menu.
            self.reset()
            return Hud(
                reason=NO_MATCH,
                confidence={name: 0.0 for name in HUD_FIELDS},
                reasons={name: NO_MATCH for name in HUD_FIELDS},
            )
        self._frames += 1
        # An unreadable clock stays unreadable: `_clock is None` used to
        # retry it every frame, 1.8 ms a frame on the 1080p capture (no match
        # clock in that layout). The wait retries on the same cadence, so a
        # clock that appears mid-match shows up within 0.5 s at 30 fps.
        if self._clock_wait <= 0:
            self._clock_wait = self.clock_every
            self._clock = read_clock(frame, self.layout.clock)
        self._clock_wait -= 1
        hp = ammo = None
        if player_box is None and is_match(stage):
            # The bar can be on screen while the player sprite is not. A
            # match frame with a visible bar must not read as "no hp"; a
            # menu bar is rejected by the anchor inside the helper.
            player_box = locate_player_bar(data, int(width), int(height))
        if player_box is None:
            # No bar over a brawler is not a stale bar: the stage manager
            # decides the match is over from the player box, not from hp, so
            # a held number here would outlive the body it belongs to.
            self._held.pop("hp", None)
            ammo = self._settle("ammo", read_ammo(frame, self.layout.ammo))
        else:
            hp, ammo = read_overhead(frame, player_box)
            if hp is None:
                # HUDs that draw the bar right over the sprite, as Pyla does.
                hp = read_hp(frame, player_box)
            if ammo is None:
                # Pyla keeps the pips in a corner; the game puts them above
                # the head. If neither shows a lit pip, it stays unknown.
                ammo = read_ammo(frame, self.layout.ammo)
            hp = self._settle("hp", hp)
            ammo = self._settle("ammo", ammo)
        # The clock already has its own cache (`clock_every` frames) and a
        # value that changes once a second, so it is not settled here: two
        # holds for one number would be two ways to be wrong.
        super_read = super_reading(frame, self.layout.super)
        charged = self._settle("super", super_read.value)
        # Enemy bars are the same shape as the player's, so the same reader
        # works. Three is the cap: at ~1 ms each this must not own the frame.
        # They are never held: their own `enemy_every` refresh already keeps
        # a hit's bar for a few frames, and a hold here would show a dead
        # enemy's health for the rest of the fight.
        enemy_hp = self._enemy_health(frame, enemies)
        values = {"hp": hp, "ammo": ammo, "super_charge": charged,
                  "time_left": self._clock, "enemy_hp": enemy_hp}
        stale = set(self.stale)
        confidence, reasons = {}, {}
        for name, value in values.items():
            key = "super" if name == "super_charge" else name
            if key in stale:
                age = self._held.get(key, [None, 1])[1]
                confidence[name] = max(0.1, 1.0 - age / (self.hold + 1.0))
                reasons[name] = HELD
            elif value is None:
                confidence[name] = 0.0
                reasons[name] = (super_read.reason
                                 if name == "super_charge" else UNREADABLE)
            elif name == "super_charge":
                confidence[name], reasons[name] = super_read.confidence, OK
            else:
                confidence[name], reasons[name] = 1.0, OK
        # An empty enemy list is not a reading: a frame with no health, no
        # ammo, no ring and no clock is `unreadable`, not `ok`.
        reason = (OK if any(values[name] is not None for name in
                            ("hp", "ammo", "super_charge", "time_left"))
                  else UNREADABLE)
        return Hud(
            hp=hp,
            ammo=ammo,
            super_charge=charged,
            time_left=self._clock,
            enemy_hp=enemy_hp,
            stale=self.stale,
            reason=reason,
            confidence=confidence,
            reasons=reasons,
        )
