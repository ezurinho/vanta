"""VANTA's real map pool: the maps the brain actually plays on.

The sandbox used one synthetic field (five walls and three bushes) for every
mode. A brain trained there learns a room, not Brawl Stars: it never sees a
lane, the side bushes either side of the Gem Grab mine, a Showdown rim or a
Brawl Ball goal. This module is the pool the app and the bench pick from.

The data lives in ``assets/maps.json`` and is built by
``scripts/import_maps.py`` from BrawlAPI's public map renders. Every map keeps
its real name and mode, and its walls and bushes were read back from the
render (see the importer for the colour rules). The geometry is stored as a
grid of ``#`` wall, ``*`` bush and ``.`` ground cells; this module turns it
into pixel boxes in the same 1280x720 frame the sandbox draws, with square
tiles and the whole map centred.

The module is deliberately data plus geometry: no numpy, no Pillow, no image
decoding at run time. A map's render is a face for the UI, never the source
of the geometry the brain uses.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .resources import asset_path

WALL = "#"
BUSH = "*"
GROUND = "."
CELLS = (WALL, BUSH, GROUND)
FIELD_W, FIELD_H = 1280.0, 720.0

# The codes the rest of the engine speaks. A map only exists for a mode it
# was really played in, so asking for another mode is `None`, never the first
# map: a Brawl Ball map with a Showdown objective is worse than no map.
MODES = (
    "showdown_trio",
    "showdown_solo",
    "showdown_duo",
    "gem_grab",
    "gem_grab_5v5",
    "brawl_ball",
    "heist",
    "hot_zone",
    "bounty",
    "knockout",
    "wipeout",
    "duels",
    "basket_brawl",
    "volley_brawl",
    "spirit_wars",
    "boss_fight",
)

# The names the app and old settings use for the same mode.
ALIASES = {
    "trio": "showdown_trio",
    "trio_showdown": "showdown_trio",
    "showdown": "showdown_trio",
    "solo": "showdown_solo",
    "solo_showdown": "showdown_solo",
    "duo": "showdown_duo",
    "duo_showdown": "showdown_duo",
    "gemgrab": "gem_grab",
    "gemgrab5v5": "gem_grab_5v5",
    "brawlball": "brawl_ball",
    "hotzone": "hot_zone",
    "basketbrawl": "basket_brawl",
    "volleybrawl": "volley_brawl",
    "spiritwars": "spirit_wars",
    "bossfight": "boss_fight",
}

# One real map per mode is the default: the first map of the mode a player
# recognises. The fallback is the pool's first id, so a new map in the data
# still has a deterministic default.
DEFAULT_IDS = {
    "showdown_trio": "15000751",   # Skull Creek
    "showdown_solo": "15000944",   # Skull Creek
    "showdown_duo": "15000945",    # Skull Creek
    "gem_grab": "15000010",        # Gem Fort
    "gem_grab_5v5": "15000979",    # Arctic Ambush
    "brawl_ball": "15000024",      # Backyard Bowl
    "heist": "15000018",           # Kaboom Canyon
    "hot_zone": "15000300",        # Ring Of Fire
    "bounty": "15000005",          # Shooting Star
    "knockout": "15000367",        # Goldarm Gulch
    "wipeout": "15001055",         # Twentyfive To Two
    "duels": "15000459",           # Flaring Phoenix
    "basket_brawl": "15000384",    # Ball Hog
    "volley_brawl": "15000377",    # Tiger Leap
    "spirit_wars": "15000824",     # Divine Descent
    "boss_fight": "15001298",      # Mega Boss Duo
}

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "assets" / "maps.json"


# ------------------------------------------------------------------ parse
def parse_boxes(grid, kind: str, tile_px: float = 36.0, origin=(0.0, 0.0)):
    """Merge the `kind` cells of a grid into rectangles, in frame pixels.

    A row's run is merged downward while the next row has the same span, the
    way `scene._rects` reads a live frame. One bounding box around an L would
    block the open ground around the corner, and the brain would path around
    nothing.

    The boxes are full cells: the bodies have their own radius, so shrinking
    a wall here would let a body clip its corner.
    """
    if kind not in (WALL, BUSH):
        raise ValueError("kind must be %r or %r" % (WALL, BUSH))
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    ox, oy = float(origin[0]), float(origin[1])
    step = float(tile_px)
    if step <= 0:
        raise ValueError("tile_px must be positive")
    boxes = []
    open_runs: dict = {}
    for row in range(rows):
        spans = []
        col = 0
        while col < cols:
            line = grid[row]
            if col < len(line) and line[col] == kind:
                start = col
                while col < len(line) and line[col] == kind:
                    col += 1
                spans.append((start, col - 1))
            else:
                col += 1
        for span in list(open_runs):
            if span not in spans:
                top = open_runs.pop(span)
                boxes.append(_box(span, top, row, step, ox, oy))
        for span in spans:
            open_runs.setdefault(span, row)
    for span, top in open_runs.items():
        boxes.append(_box(span, top, rows, step, ox, oy))
    boxes.sort(key=lambda b: (round(b[1], 3), round(b[0], 3)))
    return tuple(boxes)


def _box(span, top: int, bottom: int, step: float, ox: float, oy: float):
    # The rounding can land 0.1 px outside the field; a wall beyond the
    # frame is not a wall the sim can test, so the frame is the clamp.
    x1 = max(0.0, min(FIELD_W, round(ox + span[0] * step, 1)))
    y1 = max(0.0, min(FIELD_H, round(oy + top * step, 1)))
    x2 = max(0.0, min(FIELD_W, round(ox + (span[1] + 1) * step, 1)))
    y2 = max(0.0, min(FIELD_H, round(oy + bottom * step, 1)))
    return (x1, y1, x2, y2)


@dataclass(frozen=True)
class MapDef:
    """One real map, already in the sandbox's 1280x720 frame."""

    id: str
    name: str
    mode: str
    grid: tuple
    tile_px: float
    origin: tuple
    cols: int
    rows: int
    spawn: tuple
    enemy_spawns: tuple
    center: tuple
    objective: tuple
    own_goal: tuple | None
    enemy_goal: tuple | None
    image: str
    source: str
    credit: str
    walls: tuple = ()
    bushes: tuple = ()
    source_mode: str = ""

    @property
    def cells(self) -> tuple:
        return self.grid

    def cell_at(self, point):
        """The cell under a frame point, clipped to the grid.

        A point outside the map is the map's border, so it answers `#`: the
        brain must not walk out of the world and call it open ground.
        """
        if point is None or self.tile_px <= 0:
            return WALL
        col = int((float(point[0]) - self.origin[0]) // self.tile_px)
        row = int((float(point[1]) - self.origin[1]) // self.tile_px)
        if row < 0 or row >= self.rows or col < 0 or col >= self.cols:
            return WALL
        return self.grid[row][col]

    def is_open(self, point) -> bool:
        return self.cell_at(point) == GROUND

    def open_point(self, point):
        """The nearest walkable point to `point`, or the real centre.

        A map's centre can be a wall (Skull Creek's is): walking at it made
        the bot grind against the obstacle for the whole match.
        """
        cell = self.cell_at(point)
        if cell != WALL:
            return (float(point[0]), float(point[1]))
        col = int((float(point[0]) - self.origin[0]) // self.tile_px)
        row = int((float(point[1]) - self.origin[1]) // self.tile_px)
        for radius in range(1, max(self.cols, self.rows)):
            best = None
            for drow in range(-radius, radius + 1):
                for dcol in range(-radius, radius + 1):
                    if max(abs(drow), abs(dcol)) != radius:
                        continue
                    c, r = col + dcol, row + drow
                    if 0 <= c < self.cols and 0 <= r < self.rows:
                        if self.grid[r][c] != WALL:
                            gap = abs(dcol) + abs(drow)
                            if best is None or gap < best[0]:
                                best = (gap, c, r)
            if best is not None:
                return self.cell_center(best[1], best[2])
        return (float(point[0]), float(point[1]))

    def is_bush(self, point) -> bool:
        return self.cell_at(point) == BUSH

    def cell_center(self, col: int, row: int):
        return (round(self.origin[0] + (col + 0.5) * self.tile_px, 1),
                round(self.origin[1] + (row + 0.5) * self.tile_px, 1))

    def walkable_cells(self):
        """Ground and bushes: a body can stand in both, and a bush hides."""
        return [(col, row) for row in range(self.rows)
                for col in range(self.cols) if self.grid[row][col] != WALL]

    def describe(self) -> str:
        return "%s · %s · %dx%d" % (self.name, self.mode, self.cols, self.rows)

    def __str__(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return "MapDef(%r, %r, %r)" % (self.id, self.name, self.mode)


def _load():
    path = Path(DATA)
    if not path.is_file():
        path = Path(asset_path("assets", "maps.json"))
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeError("map pool is missing or unreadable: %s" % error) from error
    rows = payload.get("maps")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("map pool has no maps: %s" % path)
    maps = []
    for raw in rows:
        grid = tuple(str(row) for row in raw.get("grid") or ())
        if not grid or not grid[0]:
            raise RuntimeError("map %s has no grid" % raw.get("id"))
        width = len(grid[0])
        if any(len(row) != width for row in grid):
            raise RuntimeError("map %s has rows of different widths" % raw.get("id"))
        if any(ch not in CELLS for row in grid for ch in row):
            raise RuntimeError("map %s has an unknown cell" % raw.get("id"))
        tile = float(raw.get("tile_px") or 36.0)
        origin = tuple(float(v) for v in raw.get("origin") or (0.0, 0.0))
        entry = MapDef(
            id=str(raw["id"]),
            name=str(raw.get("name") or raw["id"]),
            mode=str(raw.get("mode") or ""),
            grid=grid,
            tile_px=tile,
            origin=origin,
            cols=width,
            rows=len(grid),
            spawn=tuple(raw.get("spawn") or (640.0, 600.0)),
            enemy_spawns=tuple(tuple(point) for point in raw.get("enemy_spawns") or ()),
            center=tuple(raw.get("center") or (640.0, 360.0)),
            objective=tuple(raw.get("objective") or (640.0, 240.0)),
            own_goal=(tuple(raw["own_goal"]) if raw.get("own_goal") else None),
            enemy_goal=(tuple(raw["enemy_goal"]) if raw.get("enemy_goal") else None),
            image=str(raw.get("image") or ""),
            source=str(raw.get("source") or ""),
            credit=str(raw.get("credit") or ""),
            walls=parse_boxes(grid, WALL, tile, origin),
            bushes=parse_boxes(grid, BUSH, tile, origin),
            source_mode=str(raw.get("source_mode") or ""),
        )
        maps.append(entry)
    return payload, tuple(maps)


def slug(entry: MapDef, full: bool = False) -> str:
    """A stable, readable key: the mode and the map's name.

    Two modes really do share a map name (Skull Creek is in all three
    Showdown queues), so a name alone is ambiguous. `full` adds the id when
    the short slug is already taken.
    """
    def clean(text):
        return "".join(ch if ch.isalnum() else "-" for ch in text.lower()).strip("-")
    base = "%s-%s" % (clean(entry.mode), clean(entry.name))
    return "%s-%s" % (base, entry.id) if full else base


PAYLOAD, ALL_MAPS = _load()
MAPS = {}
SLUGS = {}
for _entry in ALL_MAPS:
    MAPS[_entry.id] = _entry
    _base = slug(_entry)
    _full = slug(_entry, full=True)
    if _base in MAPS:
        MAPS[_base] = SLUGS[_base] = _entry if _base not in SLUGS else SLUGS[_base]
    else:
        MAPS[_base] = _entry
        SLUGS[_base] = _entry
    MAPS[_full] = _entry
    SLUGS[_full] = _entry
MODE_MAPS = {}
for _entry in ALL_MAPS:
    MODE_MAPS.setdefault(_entry.mode, []).append(_entry)
for _mode in MODE_MAPS:
    MODE_MAPS[_mode].sort(key=lambda entry: entry.id)
MODE_MAPS = {mode: tuple(rows) for mode, rows in MODE_MAPS.items()}


# ------------------------------------------------------------------ query
def normalise(mode_id) -> str:
    key = str(mode_id or "").strip().lower().replace(" ", "_").replace("-", "_")
    return ALIASES.get(key, key)


def modes() -> tuple:
    """Every mode that really has at least one map, in the pool."""
    return tuple(mode for mode in MODES if MODE_MAPS.get(mode))


def all_maps() -> tuple:
    return ALL_MAPS


def by_id(map_id) -> MapDef | None:
    return MAPS.get(str(map_id))


def by_slug(map_slug) -> MapDef | None:
    """A map by `mode-name` slug, or its full `mode-name-id` form."""
    entry = SLUGS.get(str(map_slug or "").strip().lower())
    if entry is not None:
        return entry
    for candidate in ALL_MAPS:
        if slug(candidate, full=True) == str(map_slug or "").strip().lower():
            return candidate
    return None


def by_name(name) -> tuple:
    key = str(name or "").strip().lower()
    return tuple(entry for entry in ALL_MAPS if entry.name.lower() == key)


def for_mode(mode_id) -> tuple:
    return MODE_MAPS.get(normalise(mode_id), ())


def default(mode_id) -> MapDef | None:
    """The mode's named default, or its first map, or None.

    `None` is the honest answer for a mode the pool has no map for: the
    sandbox must keep its generic field rather than play a Gem Grab map as a
    Showdown one.
    """
    pool = for_mode(mode_id)
    if not pool:
        return None
    wanted = DEFAULT_IDS.get(normalise(mode_id))
    if wanted and wanted in MAPS:
        for entry in pool:
            if entry.id == wanted:
                return entry
    return pool[0]


def pick(mode_id, seed=None) -> MapDef | None:
    """A map of this mode, the same map for the same seed, every run.

    The index is a SHA-256 of `mode:seed`, not `hash()` or `random()`: they
    are seeded differently on every process, and a bench seed has to replay
    the same match on any machine and after any restart.
    """
    pool = for_mode(mode_id)
    if not pool:
        return None
    if seed is None:
        return default(mode_id)
    digest = hashlib.sha256(("%s:%s" % (normalise(mode_id), seed)).encode("utf-8")).digest()
    index = int.from_bytes(digest[:8], "big") % len(pool)
    return pool[index]


def pick_id(mode_id, seed=None) -> str | None:
    entry = pick(mode_id, seed)
    return entry.id if entry else None


def summary() -> dict:
    return {
        "maps": len(ALL_MAPS),
        "modes": {mode: len(rows) for mode, rows in MODE_MAPS.items()},
        "field": tuple(PAYLOAD.get("field") or (1280.0, 720.0)),
        "source": PAYLOAD.get("source"),
        "credit": PAYLOAD.get("credit"),
    }
