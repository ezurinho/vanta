"""The whole visible scene from one frame: floor, walls, bushes, objective.

`BarDetector` answers where the bodies are. A body without a map is a brawler
in an empty room: the brain can chase and shoot, but it cannot use cover, it
cannot tell a wall from open ground, and it cannot see the ball it is supposed
to carry. This module adds the map, and it does it with no model to install:

- the floor is the frame's dominant colour. The map is most of the screen, so
  the most common colour is the ground the camera is flying over;
- a cell is a bush when enough of it is green, and a wall when enough of it is
  brighter than the floor and is not green. The game draws stone, wood and
  crates bright over a darker floor; shadows are darker than the floor and are
  not drawn;
- the four corners where the controls live are masked out, and so is the box
  under every health bar: a bright brawler is not a wall;
- surviving cells are merged into rectangles, so `World.walls` is a handful of
  boxes instead of a pixel mask, and `line_of_sight` stays cheap.

What this does **not** guess: the mode, the score, the clock (see
`hud.HudReader` for the clock), projectiles, or the pets a turret leaves
behind. The objective is read only when the run says which objective the mode
has (`--mode`), because a white round prop on a Showdown map is a sushi roll
and not a ball.
"""
from __future__ import annotations

import math
import time
from collections import deque
from contextlib import nullcontext
from dataclasses import dataclass, field

from .gate import NO_MATCH, OK
from .geometry import Rect
from .screenvision import BarDetector, pick_player
from .vision import BALL, BUSH, GEM, WALL, Detection

# A cell is 1/72 of the frame's width: 27 px at 1080p, the size of the map's
# own tile at that resolution. Classification is done on a subsample of at
# most `SAMPLE_WIDTH` px, so a 4K capture costs the same as a 1080p one.
CELLS = 72
SAMPLE_WIDTH = 960

# Green: this much above both other channels, and bright enough not to be a
# shadow of a bush. Measured on the real captures: the sushi hedge is
# (38, 99, 39) BGR and the graveyard canopy (146, 230, 148), while the floor
# is (97, 59, 131) and (85, 53, 74) - green minus the other channels is 60
# and 82 on the foliage, and negative on the floor.
GREEN_MARGIN = 22
GREEN_FLOOR = 70
# A bush is not always green: the graveyard map draws its coral in teal
# (RGB 12/125/149 and 15/150/172), where blue is above green and the plain
# green rule sees nothing. Both foliage colours share one property the floor
# has not: the red channel is far below the other two.
RED_MARGIN = 60
RED_SHARE = 0.70
TEAL_FLOOR = 90
# A green pitch (Brawl Ball) cannot be told from a bush by colour: the whole
# field is green. When the floor itself is green the foliage rules are off
# and the scene reports no bushes, which is a hole a model has to fill.
FOLIAGE_FLOOR = 70
PITCH_GREEN = 15
# A wall is a solid surface clearly brighter than the floor. Shadows are
# darker, and the floor's own tile seams are within a few levels of it.
LIFT = 18.0
# A cell needs this share of its pixels to count: a thin line, a text glyph
# or the edge of a sprite never fills a cell, a wall or a bush does.
BUSH_SHARE = 0.35
WALL_SHARE = 0.55
# One isolated cell is noise (a leaf, a highlight); a real wall or bush is
# several tiles. Smaller specks are dropped before the rectangles are built.
MIN_CELLS = 2

# The fixed controls, as fractions of the frame. They are drawn over the map
# and are bright, so without this they read as walls: the joystick, the
# attack/super cluster, "Teams left" and the corner buttons. A brawler walking
# behind one is already unreadable, so losing that ground costs nothing.
HUD_ZONES = ((0.00, 0.00, 0.34, 0.12), (0.92, 0.00, 1.00, 0.07),
             (0.00, 0.68, 0.17, 0.97), (0.72, 0.70, 1.00, 1.00))

# The ball: a white sphere with black pentagons, about 0.03 of the frame's
# width at 1080p. White with no dark patches is sushi rice, a bone or a skull
# (measured on both real captures), and those are the false positives this
# rule exists to reject.
BALL_DIAMETER = (0.020, 0.065)
BALL_MIN_CHANNEL = 150
BALL_SPREAD = 45
BALL_DARK = (0.02, 0.18)
# A gem is a small saturated magenta diamond. Bigger magenta shapes are UI
# (the "play" arrow) or map decoration.
GEM_DIAMETER = (0.006, 0.020)
# A blob touching the frame's edge is cut by the camera, not an object the
# brain can pick up.
EDGE = 0.02


@dataclass
class Scene:
    """One frame's map, in frame pixels."""

    floor: tuple[int, int, int] = (0, 0, 0)
    walls: list[Rect] = field(default_factory=list)
    bushes: list[Rect] = field(default_factory=list)
    ball: tuple[float, float] | None = None
    gems: list[Rect] = field(default_factory=list)

    def is_bush(self, point: tuple[float, float]) -> bool:
        return any(rect.contains(point) for rect in self.bushes)

    def describe(self) -> str:
        """One line for `--shot` and the replay summary."""
        parts = ["walls %d" % len(self.walls), "bushes %d" % len(self.bushes)]
        if self.ball is not None:
            parts.append("ball %d,%d" % (self.ball[0], self.ball[1]))
        if self.gems:
            parts.append("gems %d" % len(self.gems))
        if self.ball is None and not self.gems:
            parts.append("objective none")
        return " · ".join(parts)


def _lap(profile, name: str, started: float) -> float:
    """Add one map phase to `profile`, or do nothing in a live run."""
    now = time.perf_counter()
    if profile is not None:
        spent = (now - started) * 1000.0
        profile[name] = profile.get(name, 0.0) + spent
    return now


def _dominant(frame) -> tuple[int, int, int]:
    """The map's floor colour: the most common quantised colour, then its median.

    Five bits per channel is enough to tell the floor from the walls and the
    bushes while still collecting a whole field of one texture into one bin.
    """
    import numpy as np

    # The sample is a view, and its values are positive: shifting the uint8
    # channels is the same five-bit quantisation as casting to int16 first.
    # Building the packed key once also avoids repeating three shifts and
    # two ORs for the mask below.
    # The floor is the same colour over the whole field; one eighth of the
    # already-subsampled view (1/64 of those pixels, 1/256 of the capture)
    # finds the same mode and median on every calibration map. The short
    # sample is what makes this step cheap, not what makes it correct.
    sample = frame[::8, ::8]
    quantised = (sample >> 3).astype(np.int32)
    keys = ((quantised[:, :, 0] << 10) | (quantised[:, :, 1] << 5)
            | quantised[:, :, 2])
    flat = keys.ravel()
    counts = np.bincount(flat)
    key = int(counts.argmax())
    median = np.median(sample[keys == key].reshape(-1, 3), axis=0)
    return int(median[0]), int(median[1]), int(median[2])


def _counts(mask, rows: int, cols: int, cell: int):
    """Count of a pixel mask over every cell, as a rows x cols integer array.

    Integer counts, not a float mean: `count >= share * cell * cell` is the
    exact form of the old `mean >= share` comparison and skips a division per
    cell. Callers multiply both sides by 100 (or 10) to keep it integral.
    """
    return mask[:rows * cell, :cols * cell].reshape(
        rows, cell, cols, cell).sum(axis=(1, 3), dtype="int32")


def _components(flags, minimum: int):
    """Connected groups of True cells, four-connected, of at least `minimum`.

    Returns lists of (row, col) cells. The grid is at most a few thousand
    cells, so a BFS is cheaper than pulling in a labelling library.
    """
    # A nested list of bools, not an array: `.tolist()` is how the numpy
    # grids enter here, and indexing a list is a third of an array's cost.
    rows = len(flags)
    cols = len(flags[0]) if rows else 0
    seen = [[False] * cols for _ in range(rows)]
    groups = []
    for row in range(rows):
        for col in range(cols):
            if not flags[row][col] or seen[row][col]:
                continue
            queue = deque([(row, col)])
            seen[row][col] = True
            cells = []
            while queue:
                y, x = queue.popleft()
                cells.append((y, x))
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = y + dy, x + dx
                    if (0 <= ny < rows and 0 <= nx < cols
                            and flags[ny][nx] and not seen[ny][nx]):
                        seen[ny][nx] = True
                        queue.append((ny, nx))
            if len(cells) >= minimum:
                groups.append(cells)
    return groups


def _rects(kinds, kind: int, cell: int, step: int) -> list[Rect]:
    """Merge cells of one kind into rectangles, in frame pixels.

    A row's runs are merged downward when the next row has the same span, so
    a wall block becomes one rectangle and a diagonal edge becomes a staircase
    of them. That is what keeps `line_of_sight` exact: it tests boxes, and an
    L-shaped bounding box would block open ground around the corner.
    """
    rects: list[Rect] = []
    open_runs: dict[tuple[int, int], int] = {}
    # A Python list of ints indexes faster than a NumPy row of uint8; the
    # grid is only a few thousand cells and this walk dominates the phase.
    grid = kinds.tolist()
    width = len(grid[0]) if grid else 0
    for row, values in enumerate(grid):
        spans = []
        col = 0
        while col < width:
            if values[col] == kind:
                start = col
                while col < width and values[col] == kind:
                    col += 1
                spans.append((start, col - 1))
            else:
                col += 1
        spans_set = set(spans)
        for span in list(open_runs):
            if span not in spans_set:
                top = open_runs.pop(span)
                rects.append(Rect(span[0] * cell * step, top * cell * step,
                                  (span[1] + 1) * cell * step, row * cell * step))
        for span in spans:
            open_runs.setdefault(span, row)
    for span, top in open_runs.items():
        rects.append(Rect(span[0] * cell * step, top * cell * step,
                          (span[1] + 1) * cell * step,
                          len(grid) * cell * step))
    return rects


def _blobs(mask, cell: int, minimum: int = 1):
    """Connected blobs of a pixel mask on a coarse grid: [(x1, y1, x2, y2)]."""
    rows, cols = mask.shape[0] // cell, mask.shape[1] // cell
    flags = _counts(mask, rows, cols, cell) * 10 >= 4 * cell * cell
    out = []
    for group in _components(flags.tolist(), minimum):
        ys = [y for y, _x in group]
        xs = [x for _y, x in group]
        out.append((min(xs) * cell, min(ys) * cell,
                    (max(xs) + 1) * cell, (max(ys) + 1) * cell))
    return out


def _in_hud(x: float, y: float, width: int, height: int) -> bool:
    fx, fy = x / width, y / height
    return any(x1 <= fx <= x2 and y1 <= fy <= y2
               for x1, y1, x2, y2 in HUD_ZONES)


def _clear(kinds, box: Rect, cell: int, step: int) -> None:
    """Take an objective's cells out of the map.

    The ball is the brightest thing on a Brawl Ball pitch and would otherwise
    also be a wall: the brain would path around the thing it must pick up.
    """
    rows, cols = kinds.shape
    x1 = max(0, int(box.x1 / step) // cell)
    y1 = max(0, int(box.y1 / step) // cell)
    x2 = min(cols, int(box.x2 / step) // cell + 1)
    y2 = min(rows, int(box.y2 / step) // cell + 1)
    if x2 > x1 and y2 > y1:
        kinds[y1:y2, x1:x2] = 0


def _touches_wall(kinds, box: Rect, cell: int, step: int) -> bool:
    """True when a blob sits against a bright prop instead of on the floor.

    A gem is picked up from open ground. The pink skull fences of the
    graveyard map share the gem colour, and this is what tells them apart:
    the fence is drawn over a wall, a gem is drawn over the floor.
    """
    rows, cols = kinds.shape
    x1 = max(0, int(box.x1 / step) // cell - 1)
    y1 = max(0, int(box.y1 / step) // cell - 1)
    x2 = min(cols, int(box.x2 / step) // cell + 2)
    y2 = min(rows, int(box.y2 / step) // cell + 2)
    return bool((kinds[y1:y2, x1:x2] == 2).any())


class _Geometry:
    """Per-canvas masks and scratch buffers, reused for every map frame.

    The HUD mask and the array shapes depend on the canvas, not on the pixels:
    a rotation or a resize invalidates them, a new frame does not. The buffers
    are written in place so a frame does not allocate half a dozen 960x540
    arrays just to throw them away.
    """

    __slots__ = ("hud", "not_hud", "lum", "maxrb", "diff", "foliage",
                 "teal", "tmp", "bright", "not_foliage", "green_share")

    def __init__(self, np, h: int, w: int):
        self.hud = np.zeros((h, w), dtype=bool)
        for x1, y1, x2, y2 in HUD_ZONES:
            self.hud[int(y1 * h):int(y2 * h), int(x1 * w):int(x2 * w)] = True
        self.not_hud = ~self.hud
        self.lum = np.empty((h, w), dtype=np.float64)
        self.maxrb = np.empty((h, w), dtype=np.int16)
        self.diff = np.empty((h, w), dtype=np.int16)
        self.foliage = np.empty((h, w), dtype=bool)
        self.teal = np.empty((h, w), dtype=bool)
        self.tmp = np.empty((h, w), dtype=bool)
        self.bright = np.empty((h, w), dtype=bool)
        self.not_foliage = np.empty((h, w), dtype=bool)
        self.green_share = np.empty((h, w), dtype=np.float64)

    @classmethod
    def get(cls, reader, np, h: int, w: int):
        cache = getattr(reader, "_geometries", None)
        if cache is None:
            cache = reader._geometries = {}
        key = (h, w)
        geometry = cache.get(key)
        if geometry is None:
            if len(cache) >= 4:
                cache.clear()
            geometry = cls(np, h, w)
            cache[key] = geometry
        return geometry


class SceneReader:
    """Detects the map and the mode's objective from one frame.

    `bars` is optional and only used to clear the bodies: a health bar already
    says where a brawler is, and the brawler's own sprite is brighter than the
    floor. Without it the bodies are read as small walls, which is honest for
    a still frame and wrong for a run.
    """

    def forget_floor(self) -> None:
        """Drop the cached floor colour; the next frame re-reads the map.

        `SceneDetector` calls this when the player bar disappears (a menu or
        a result) so the next match cannot inherit the previous map's floor.
        """
        self._floor = None
        self._floor_key = None

    def reset(self) -> None:
        """Forget the floor and every per-canvas buffer (rotation/resize)."""
        self.forget_floor()
        self._geometries = {}

    def read(self, frame, bars=(), objective: str | None = None,
             profile: dict | None = None,
             reuse_floor: bool = False) -> Scene:
        """Read one frame.

        A caller that reuses a reader across frames gets a fresh floor by
        default: a label helper walking a video may cross maps of the same
        size. `SceneDetector` opts into `reuse_floor=True` because its own
        match/menu signal is the one that knows when the floor may be kept.
        """
        import numpy as np

        started = time.perf_counter()
        width = int(frame.shape[1])
        # ceil, not round: `round(1280/960)` is 1, so a 1280 or 1297 capture
        # ran at full resolution while the docstring promised <= 960 px.
        step = max(1, math.ceil(width / float(SAMPLE_WIDTH)))
        small = frame[::step, ::step]
        h, w = int(small.shape[0]), int(small.shape[1])
        cell = max(8, int(round(w / float(CELLS))))
        geometry = _Geometry.get(self, np, h, w)
        if not reuse_floor:
            self.forget_floor()
            floor = _dominant(small)
        else:
            key = (h, w)
            if getattr(self, "_floor_key", None) != key:
                self.forget_floor()
                self._floor_key = key
            floor = self._floor
            if floor is None:
                floor = self._floor = _dominant(small)
        started = _lap(profile, "map_floor", started)
        image = small.astype(np.int16)
        blue, green, red = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        floor_lum = 0.299 * floor[2] + 0.587 * floor[1] + 0.114 * floor[0]
        # float64, not a float32 approximation: the LIFT comparison decides
        # wall cells, and a one-ULP change is still a different reading. The
        # multiply/add sequence is the same as before; only the destination
        # is reused, which leaves every bit of `lum` unchanged.
        lum = geometry.lum
        np.multiply(red, 0.299, out=lum)
        np.multiply(green, 0.587, out=geometry.green_share)
        np.add(lum, geometry.green_share, out=lum)
        np.multiply(blue, 0.114, out=geometry.green_share)
        np.add(lum, geometry.green_share, out=lum)
        started = _lap(profile, "map_lum", started)
        # Same masks as the one-expression rule, written into reusable bool
        # buffers. `red < RED_SHARE * green` keeps its float64 multiplication
        # and comparison: only the allocation is avoided.
        foliage, tmp, teal = (geometry.foliage, geometry.tmp, geometry.teal)
        np.maximum(red, blue, out=geometry.maxrb)
        np.subtract(green, geometry.maxrb, out=geometry.diff)
        np.greater(geometry.diff, GREEN_MARGIN, out=foliage)
        np.greater(green, FOLIAGE_FLOOR, out=tmp)
        foliage &= tmp
        np.greater(blue, TEAL_FLOOR, out=teal)
        np.greater(green, TEAL_FLOOR, out=tmp)
        teal &= tmp
        np.multiply(green, RED_SHARE, out=geometry.green_share)
        np.less(red, geometry.green_share, out=tmp)
        teal &= tmp
        np.subtract(blue, red, out=geometry.diff)
        np.greater(geometry.diff, RED_MARGIN, out=tmp)
        teal &= tmp
        np.subtract(green, red, out=geometry.diff)
        np.greater(geometry.diff, RED_MARGIN, out=tmp)
        teal &= tmp
        foliage |= teal
        # The floor's own colour, not a pixel: a green pitch would make every
        # cell foliage.
        if floor[1] - max(floor[0], floor[2]) > PITCH_GREEN:
            # The floor is green: everything above would be foliage.
            foliage[:] = False
        bright = geometry.bright
        np.greater(lum, floor_lum + LIFT, out=bright)
        np.logical_not(foliage, out=geometry.not_foliage)
        bright &= geometry.not_foliage
        started = _lap(profile, "map_thresholds", started)

        # The fixed controls are over the map, and so is each brawler.
        foliage &= geometry.not_hud
        bright &= geometry.not_hud
        for bar in bars:
            # The bar itself is HUD, not cover: the cyan teammate bar is
            # exactly the colour the teal rule looks for.
            bar_rect = bar.rect
            x1 = max(0, int(bar_rect.x1 / step) - 1)
            y1 = max(0, int(bar_rect.y1 / step) - 1)
            x2 = min(w, int(bar_rect.x2 / step) + 1)
            y2 = min(h, int(bar_rect.y2 / step) + 1)
            if x2 > x1 and y2 > y1:
                foliage[y1:y2, x1:x2] = False
                bright[y1:y2, x1:x2] = False
            body = bar.body
            # The team ring is drawn at the brawler's feet and is exactly the
            # green and cyan the foliage rule looks for. It is always there,
            # so leaving it would tell the brain it is standing in a bush the
            # whole match; clear the feet, not the ground around them.
            feet = Rect(body.x1 - body.width * 0.25, body.y2 - body.height * 0.15,
                        body.x2 + body.width * 0.25, body.y2 + body.height * 0.65)
            x1 = max(0, int(feet.x1 / step))
            y1 = max(0, int(feet.y1 / step))
            x2 = min(w, int(feet.x2 / step))
            y2 = min(h, int(feet.y2 / step))
            if x2 > x1 and y2 > y1:
                foliage[y1:y2, x1:x2] = False
            # The sprite is a bit taller than the bar is wide; half a bar of
            # margin covers the outline and the shadow without eating a wall
            # the brawler is standing next to.
            margin = body.width * 0.45
            x1 = int((body.x1 - margin) / step)
            y1 = int((body.y1 - margin) / step)
            x2 = int((body.x2 + margin) / step)
            y2 = int((body.y2 + margin) / step)
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if x2 > x1 and y2 > y1:
                foliage[y1:y2, x1:x2] = False
                bright[y1:y2, x1:x2] = False

        started = _lap(profile, "map_hud", started)
        rows, cols = h // cell, w // cell
        cell_pixels = cell * cell
        bush = (_counts(foliage, rows, cols, cell) * 100
                >= int(round(BUSH_SHARE * 100)) * cell_pixels)
        wall = ((_counts(bright, rows, cols, cell) * 100
                 >= int(round(WALL_SHARE * 100)) * cell_pixels) & (~bush))
        kinds = np.zeros((rows, cols), dtype=np.uint8)
        kinds[wall] = 2
        kinds[bush] = 1

        # A single cell is a leaf or a highlight, not cover.
        for kind in (1, 2):
            keep = np.zeros((rows, cols), dtype=bool)
            for group in _components((kinds == kind).tolist(), MIN_CELLS):
                for y, x in group:
                    keep[y, x] = True
            kinds[(kinds == kind) & (~keep)] = 0
        started = _lap(profile, "map_cells", started)

        scene = Scene(floor=floor)
        if objective == "ball":
            box = self._ball(small, h, w, cell, step)
            if box is not None:
                scene.ball = box.center
                _clear(kinds, box, cell, step)
        elif objective == "gems":
            scene.gems = self._gems(small, h, w, cell, step)
            # A gem is on the floor; the pink fence that shares its colour is
            # a wall. Drop anything the map classified as a bright prop.
            scene.gems = [box for box in scene.gems
                          if not _touches_wall(kinds, box, cell, step)]
            for box in scene.gems:
                _clear(kinds, box, cell, step)
        started = _lap(profile, "map_objective", started)
        scene.bushes = _rects(kinds, 1, cell, step)
        scene.walls = _rects(kinds, 2, cell, step)
        _lap(profile, "map_rects", started)
        return scene

    # ------------------------------------------------------------ objectives
    def _ball(self, small, h: int, w: int, cell: int, step: int):
        """A white sphere with dark patches on it, or None.

        The dark share is what separates the ball from every white prop the
        maps use (rice, bones, skulls): those were measured at 0.23 dark or
        more on the real captures, while the ball's pentagons cover 2-18% of
        its disc.
        """
        import numpy as np

        image = small.astype(np.int16)
        low = np.minimum(np.minimum(image[:, :, 0], image[:, :, 1]), image[:, :, 2])
        high = np.maximum(np.maximum(image[:, :, 0], image[:, :, 1]), image[:, :, 2])
        white = (low > BALL_MIN_CHANNEL) & ((high - low) < BALL_SPREAD)
        dark = high < 80
        lo, hi = BALL_DIAMETER
        best = None
        for blob in _blobs(white, max(4, cell // 3), minimum=2):
            x1, y1, x2, y2 = blob
            width, height = x2 - x1, y2 - y1
            if width < lo * w or width > hi * w:
                continue
            # Both axes against the frame's width: the ball is a sphere, and
            # a fraction of the height in a 16:9 frame is a different pixel
            # count than the same fraction of the width.
            if height < lo * w or height > hi * w:
                continue
            aspect = width / float(max(1, height))
            if not 0.78 <= aspect <= 1.28:
                continue
            if x1 <= EDGE * w or y1 <= EDGE * h or x2 >= w - EDGE * w or y2 >= h - EDGE * h:
                continue
            if _in_hud((x1 + x2) / 2, (y1 + y2) / 2, w, h):
                continue
            fill = white[y1:y2, x1:x2].mean()
            dark_share = dark[y1:y2, x1:x2].mean()
            if fill < 0.55 or not BALL_DARK[0] <= dark_share <= BALL_DARK[1]:
                continue
            score = fill * (1.0 - abs(aspect - 1.0)) + dark_share
            if best is None or score > best[0]:
                best = (score, ((x1 + x2) / 2, (y1 + y2) / 2),
                        max(width, height) / 2.0)
        if best is None:
            return None
        x, y = best[1]
        radius = best[2]
        return Rect((x - radius) * step, (y - radius) * step,
                    (x + radius) * step, (y + radius) * step)

    def _gems(self, small, h: int, w: int, cell: int, step: int):
        """Small saturated magenta diamonds, the colour gems are drawn in."""
        import numpy as np

        image = small.astype(np.int16)
        red, green, blue = image[:, :, 2], image[:, :, 1], image[:, :, 0]
        magenta = (red > 110) & (blue > 110) & (green < 0.65 * np.minimum(red, blue))
        lo, hi = GEM_DIAMETER
        gems = []
        # Two cells, not one: a single blob cell is a pink decoration pixel
        # cluster on the graveyard map, not a gem. A real gem is ~1.2% of the
        # width, which is two cells at this grid's coarsest step.
        blob_cell = max(4, cell // 3)
        for blob in _blobs(magenta, blob_cell, minimum=2):
            x1, y1, x2, y2 = blob
            width, height = x2 - x1, y2 - y1
            if width < 2 * blob_cell or height < 2 * blob_cell:
                continue
            if not lo * w <= width <= hi * w or not lo * w <= height <= hi * w:
                continue
            if not 0.55 <= width / float(max(1, height)) <= 1.8:
                continue
            if (x1 <= EDGE * w or y1 <= EDGE * h
                    or x2 >= w - EDGE * w or y2 >= h - EDGE * h):
                continue
            if _in_hud((x1 + x2) / 2, (y1 + y2) / 2, w, h):
                continue
            if magenta[y1:y2, x1:x2].mean() < 0.35:
                continue
            gems.append(Rect(x1 * step, y1 * step, x2 * step, y2 * step))
        gems.sort(key=lambda rect: rect.x1)
        return gems


class SceneDetector:
    """The bars plus the scene, as one detection list for `build_world`.

    It answers the same contract `BarDetector` does (`detect`, `bars`, `ids`,
    `hold`), so the live runner and every report keep working; the world it
    produces now has walls, bushes and the mode's objective in it.
    """

    def __init__(self, width: int = 1280, height: int = 720,
                 objective: str | None = None):
        self.objective = objective
        # `bars` is the list the rest of the runner reads, so the bar
        # detector itself lives one level down.
        self.detector = BarDetector(width, height)
        self.reader = SceneReader()
        self.scene: Scene | None = None
        # Why the last frame has (or has no) map: `ok` or `no_match`. A
        # launcher wallpaper has bright shapes everywhere and used to come
        # back as ~100 walls; the map is only read when the player's own bar
        # says this is a match.
        self.scene_reason: str = OK
        # Optional pipeline timer: `bars` for the bar scan and `map` for the
        # scene reader. A live run leaves it None and pays one `if`.
        self.profile = None

    def _profile(self, stage: str):
        profile = getattr(self, "profile", None)
        if profile is None:
            return nullcontext()
        return profile(stage)

    @property
    def bars(self) -> list:
        return self.detector.bars

    @property
    def ids(self) -> int:
        return self.detector.ids

    def rescale(self, width: int, height: int) -> None:
        """Move the bar detector's viewport after a rotation or a resize.

        `BarDetector.detect` reads the frame's shape, but `pick_player` is
        given these two numbers; keeping them stale would place the player
        with the previous frame's geometry.
        """
        self.detector.width = int(width)
        self.detector.height = int(height)
        self.reader.reset()

    @property
    def hold(self) -> list:
        return self.detector.hold

    @property
    def frames(self) -> int:
        return self.detector.frames

    def detect(self, frame) -> list[Detection]:
        with self._profile("bars"):
            out = self.detector.detect(frame)
        # The player's bar is the match evidence the rest of the pipeline
        # already trusts (`StageManager`, `--check`, `--arm`). No bar, no
        # match, no map: the floor/wall reader on a menu is pure noise.
        if pick_player(self.detector.bars, self.detector.width,
                       self.detector.height) is None:
            self.scene = None
            self.scene_reason = NO_MATCH
            # A menu/result frame ends the map; the next match must not
            # inherit this floor colour (a new map usually arrives without a
            # size change). A direct match-to-match cut with the player bar
            # still present is not distinguishable here. Geometry buffers
            # stay; they only depend on size.
            self.reader.forget_floor()
            return out
        # `SceneReader` can itemise a map read when the pipeline bench is
        # attached; a live run passes None and pays one branch per phase.
        profile = getattr(self.profile, "_current", None)
        with self._profile("map"):
            scene = self.reader.read(frame, bars=self.detector.bars,
                                     objective=self.objective,
                                     profile=profile, reuse_floor=True)
        self.scene = scene
        self.scene_reason = OK
        for rect in scene.walls:
            out.append(Detection(WALL, rect, 0.85))
        for rect in scene.bushes:
            out.append(Detection(BUSH, rect, 0.85))
        if scene.ball is not None:
            x, y = scene.ball
            out.append(Detection(BALL, Rect(x - 1.0, y - 1.0, x + 1.0, y + 1.0), 0.95))
        for rect in scene.gems:
            out.append(Detection(GEM, rect, 0.95))
        return out
