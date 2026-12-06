"""Build VANTA's real map pool from BrawlAPI's public map renders.

BrawlAPI lists every map with a rendered picture (`cdn.brawlify.com/maps/
regular/<id>.png`) but no tile grid. The render is a flat, top-down ground
with the obstacles and the bushes drawn on it, so the grid is read back with
the same colour rules `vanta/scene.py` uses on a live frame:

- a cell is a bush when it is foliage green (or the teal the graveyard maps
  draw their hedges in), never the field's own checkered grass;
- a cell is a wall when it is brick, wood, stone or a solid bright prop over
  the floor; water is not walkable, so it is a wall too;
- the goal carpets and the spawn pads are ground: they are painted over the
  floor and a body walks on them.

The tool is offline after the first run: renders are cached under
`.tmp-maps/`, and `--offline` rebuilds the data from that cache without a
network request. The pool is every live Showdown map (Trio Showdown is the
user's training mode), a handful of the classic Solo/Duo maps and one map per
3v3 mode. The source renders stay in `assets/maps/`, so the UI can show the
same map the sandbox plays on.

    python scripts/import_maps.py            # refresh the pool
    python scripts/import_maps.py --offline  # rebuild from the cache
    python scripts/import_maps.py --check    # validate, write nothing
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from vanta.ui.map_sizes import MAP_RADII, MAP_SIZES  # noqa: E402

ASSETS = ROOT / "assets"
MAP_DIR = ASSETS / "maps"
DATA = ASSETS / "maps.json"
CACHE = ROOT / ".tmp-maps"
LIST_URL = "https://api.brawlapi.com/v1/maps"
LIST_CACHE = CACHE / "list.json"
MAP_URL = "https://cdn.brawlify.com/maps/regular/%s.png"

# The field the sandbox draws at 1280x720. A map keeps square tiles; the
# whole render is scaled down to fit and centred, so a wide (3v3) map fills
# the width and a square (Showdown) one gets the middle of the field.
FIELD_W, FIELD_H = 1280.0, 720.0
SOURCE_CELL = 30.0

# VANTA's own mode ids. The source mode is what BrawlAPI calls the map.
SHOWDOWN_SOURCE = {
    "Trio Showdown": "showdown_trio",
    "Solo Showdown": "showdown_solo",
    "Duo Showdown": "showdown_duo",
}

# A classic map per mode, so the sandbox is not one generic field. Ids are
# from BrawlAPI; the map keeps its own name and render.
CLASSIC = {
    "Gem Grab": ("15000010", "15000007", "15000011", "15000009"),
    "Gem Grab 5v5": ("15000979", "15000980", "15001045", "15001046"),
    "Brawl Ball": ("15000024", "15000132", "15000051", "15000118"),
    "Heist": ("15000018", "15000019", "15000053", "15000137"),
    "Hot Zone": ("15000300", "15000306", "15000292"),
    "Bounty": ("15000005", "15000022", "15000082"),
    "Knockout": ("15000367", "15000548", "15000440"),
    "Basket Brawl": ("15000384", "15000385", "15000386"),
    "Volley Brawl": ("15000377", "15000378", "15000379"),
    "Spirit Wars": ("15000824", "15000825", "15000826"),
    "Duels": ("15000459", "15000460", "15000461"),
    "Wipeout": ("15001055", "15001056", "15001103"),
    "Boss Fight": ("15001298",),
}

# The classic Solo/Duo maps worth carrying next to every Trio one. The user
# trains on Trio, but a brain that only ever sees one mode's layouts is not
# general.
CLASSIC_SHOWDOWN = (
    "15000013",  # Skull Creek
    "15000014",  # Scorched Stone
    "15000015",  # Rockwall Brawl
    "15000016",  # Feast Or Famine
    "15000032",  # Acid Lakes
    "15000033",  # Cavern Churn
    "15000043",  # Double Trouble
    "15000045",  # Island Invasion
    "15000055",  # Hot Maze
    "15000095",  # Stormy Plains
    "15000034",  # Skull Creek (Duo)
    "15000037",  # Feast Or Famine (Duo)
    "15000044",  # Cavern Churn (Duo)
    "15000046",  # Island Invasion (Duo)
    "15000056",  # Hot Maze (Duo)
    "15000096",  # Stormy Plains (Duo)
)

WALL = "#"
BUSH = "*"
GROUND = "."
# A 62x62 Showdown render is the same map drawn larger; halving it keeps a
# 23 px tile and a body that is one tile wide. Larger cells are dropped, not
# guessed: a wall cell becomes a wall cell, a bush a bush, and the rest floor.
MAX_CELLS = 48
# The UI only needs a face for the map, not the 1860 px source: 128 colours
# keeps the lanes readable and the whole pool under 2 MB.
THUMB_MAX = 200
THUMB_COLOURS = 48
# MAP_SIZES lives in vanta/map_sizes.py: the UI, this importer and the
# asset test share one contract, so a size cannot drift silently.
HEADERS = {"User-Agent": "VANTA/0.3 map importer (+https://github.com/ezurinho/vanta)"}


def fetch(url, timeout=30):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


# ----------------------------------------------------------------- colour
def palette(image, colours=6):
    """The floor colours of a render: its largest flat quantised colours."""
    small = image.resize((max(1, image.width // 3), max(1, image.height // 3)))
    quantised = small.quantize(colors=colours)
    pal = quantised.getpalette()
    counts = quantised.getcolors() or []
    counts.sort(reverse=True)
    total = max(1, sum(count for count, _index in counts))
    floors = []
    for count, index in counts:
        if count < total * 0.04:
            continue
        floors.append(tuple(pal[index * 3:index * 3 + 3]))
    if not floors and counts:
        index = counts[0][1]
        floors.append(tuple(pal[index * 3:index * 3 + 3]))
    return floors


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b, strict=False)))


def classify_pixel(rgb, floors):
    """`#`, `*` or `.` for one pixel of a cell.

    The floor is measured, not assumed: a sand Showdown map, a grass field
    and the teal graveyard all have a different base. A wall is what is far
    enough from every floor colour to be paint, brick, stone or a prop, while
    the checkered floor stays within a few levels of its two shades. The
    mushroom, skull and pad decorations are ground: they are drawn on the
    floor and a body walks over them.
    """
    r, g, b = rgb
    # Leaf-green foliage, never the dull field grass. Teal is not foliage:
    # on these renders the teal waves are water, and water is not walkable.
    if g > r + 45 and b < 65 and g > 110:
        return BUSH
    floor = min(_dist(rgb, colour) for colour in floors)
    if floor < 24:
        return GROUND
    # A bright saturated red is the mushroom / goal carpet, not a dull brick.
    if r > 170 and r - g > 120 and g < 130 and b < 130:
        return GROUND
    if b > 110 and b > g + 20 and b > r + 35:
        return WALL  # water / the blue goal net
    if min(rgb) > 160 and max(rgb) - min(rgb) < 40:
        return GROUND  # white skull, circular teleporter, light pad
    return WALL


def cell_kind(image, x, y, cell, floors):
    """One cell's kind by a pixel vote, so art in a corner is not a wall."""
    margin = max(2, int(cell * 0.16))
    step = max(1, int(cell * 0.07))
    votes = {WALL: 0, BUSH: 0, GROUND: 0}
    count = 0
    for dy in range(margin, cell - margin, step):
        for dx in range(margin, cell - margin, step):
            votes[classify_pixel(image.getpixel((x * cell + dx, y * cell + dy)),
                                 floors)] += 1
            count += 1
    if not count:
        return GROUND
    if votes[BUSH] >= count * 0.42:
        return BUSH
    if votes[WALL] >= count * 0.50:
        return WALL
    return GROUND


def read_grid(image):
    """The render's cell grid in its own orientation, as list[str]."""
    width, height = image.size
    cols, rows = int(width // SOURCE_CELL), int(height // SOURCE_CELL)
    if cols < 4 or rows < 4:
        raise ValueError("render is %dx%d, too small for a map" % (width, height))
    floors = palette(image)
    grid = []
    for y in range(rows):
        row = "".join(cell_kind(image, x, y, int(SOURCE_CELL), floors)
                      for x in range(cols))
        grid.append(row)
    return specks_off(grid)


def specks_off(grid):
    """Ground one-cell wall/bush specks: a mushroom is not cover.

    A wall or a bush is a block of the map, and the renders draw the small
    decorations (mushrooms, worms, a round pad) as one cell of their own. A
    single cell of cover is worse than none: the brain walks around a mushroom
    and never reaches the objective. The specks are four-connected, so a real
    fence, a 2x2 box and a bush clump all stay.
    """
    rows, cols = len(grid), len(grid[0])
    out = [list(row) for row in grid]
    for kind in (WALL, BUSH):
        seen = [[False] * cols for _ in range(rows)]
        for y in range(rows):
            for x in range(cols):
                if out[y][x] != kind or seen[y][x]:
                    continue
                stack = [(y, x)]
                seen[y][x] = True
                group = []
                while stack:
                    cy, cx = stack.pop()
                    group.append((cy, cx))
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = cy + dy, cx + dx
                        if (0 <= ny < rows and 0 <= nx < cols
                                and out[ny][nx] == kind and not seen[ny][nx]):
                            seen[ny][nx] = True
                            stack.append((ny, nx))
                if len(group) < 2:
                    for cy, cx in group:
                        out[cy][cx] = GROUND
    return ["".join(row) for row in out]


def shrink(grid):
    """Halve a 62x62 map to a playable 31x31 one.

    A wall or a bush in any of the four cells wins: the map keeps the cover
    it had, and a body that was blocked is still blocked. The alternative,
    leaving the map at 62 cells, puts a whole brawler inside two tiles.
    """
    rows, cols = len(grid), len(grid[0])
    if rows <= MAX_CELLS and cols <= MAX_CELLS:
        return grid
    out = []
    for y in range(0, rows - 1, 2):
        row = []
        for x in range(0, cols - 1, 2):
            cells = (grid[y][x], grid[y][x + 1], grid[y + 1][x], grid[y + 1][x + 1])
            row.append(WALL if WALL in cells else (BUSH if BUSH in cells else GROUND))
        out.append("".join(row))
    if rows % 2:
        out.append("".join(grid[-1][::2]))
    return out


def rotate_cw(grid):
    """The portrait render turned into the landscape field.

    Brawl Stars is portrait, and a Brawl Ball goal is at the top and bottom
    of the picture. VANTA's field is wide with the goals at the sides, which
    is the same map turned one quarter clockwise. A square Showdown map is
    left as it is: turning it would gain nothing and its spawn ring would
    move for no reason.
    """
    rows, cols = len(grid), len(grid[0])
    if rows <= cols:
        return [str(row) for row in grid]
    return ["".join(grid[rows - 1 - c][r] for c in range(rows))
            for r in range(cols)]


# ------------------------------------------------------------------ pool
def load_list(offline=False):
    if LIST_CACHE.is_file():
        return json.loads(LIST_CACHE.read_text(encoding="utf-8"))
    if offline:
        raise SystemExit("no %s: run the importer once with a network" % LIST_CACHE)
    CACHE.mkdir(parents=True, exist_ok=True)
    payload = json.loads(fetch(LIST_URL).decode("utf-8"))
    LIST_CACHE.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def choose(listing):
    """The pool: every live Showdown map, the classics and one per 3v3 mode."""
    by_id = {}
    chosen = []
    classic = {str(i) for ids in CLASSIC.values() for i in ids}
    for entry in listing:
        map_id = str(entry.get("id"))
        if entry.get("disabled"):
            continue
        mode = (entry.get("gameMode") or {}).get("name") or ""
        if mode in SHOWDOWN_SOURCE:
            chosen.append(entry)
        elif map_id in classic:
            chosen.append(entry)
        elif map_id in CLASSIC_SHOWDOWN:
            chosen.append(entry)
        by_id[map_id] = entry
    # A listed classic id that the API has retired is still a real map: keep
    # it out rather than crash the build.
    seen = set()
    out = []
    for entry in chosen:
        map_id = str(entry["id"])
        if map_id in seen:
            continue
        seen.add(map_id)
        out.append(entry)
    missing = []
    for ids in CLASSIC.values():
        for map_id in ids:
            if map_id not in seen:
                missing.append(map_id)
    return out, missing


def write_thumbnail(source, target):
    """A small palette PNG of the render, plus the UI's exact sizes."""
    from PIL import Image

    full = Image.open(source).convert("RGB")
    image = full.copy()
    image.thumbnail((THUMB_MAX, THUMB_MAX), Image.LANCZOS)
    image = image.quantize(colors=THUMB_COLOURS)
    image.save(target, optimize=True)
    from PIL import ImageDraw

    for height, radius in zip(MAP_SIZES, MAP_RADII, strict=True):
        width = max(1, int(round(full.width * height / float(full.height))))
        face = full.resize((width, height), Image.LANCZOS).convert("RGBA")
        # A square map fills the tile, so its corners would paint over the
        # card's rounded edge without an alpha mask. The radius comes from
        # the same contract as the tile, never from a guessed colour.
        mask = Image.new("L", face.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, face.width - 1, face.height - 1),
            radius=radius, fill=255)
        face.putalpha(mask)
        folder = target.parent / str(height)
        folder.mkdir(parents=True, exist_ok=True)
        face.save(folder / target.name, optimize=True)


def fetch_render(map_id, offline=False):
    path = CACHE / ("%s.png" % map_id)
    if path.is_file():
        return path
    if offline:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    url = MAP_URL % map_id
    try:
        data = fetch(url)
    except OSError as error:
        print("  skip %s: %s" % (map_id, error))
        return None
    if not data.startswith(b"\x89PNG"):
        print("  skip %s: not a PNG" % map_id)
        return None
    path.write_bytes(data)
    return path


def vanta_mode(source_mode):
    return SHOWDOWN_SOURCE.get(source_mode) or {
        "Gem Grab": "gem_grab",
        "Gem Grab 5v5": "gem_grab_5v5",
        "Brawl Ball": "brawl_ball",
        "Heist": "heist",
        "Hot Zone": "hot_zone",
        "Bounty": "bounty",
        "Knockout": "knockout",
        "Basket Brawl": "basket_brawl",
        "Volley Brawl": "volley_brawl",
        "Spirit Wars": "spirit_wars",
        "Duels": "duels",
        "Wipeout": "wipeout",
        "Boss Fight": "boss_fight",
    }.get(source_mode)


def pixel_grid(grid):
    """Grid cells -> pixel boxes in the 1280x720 field.

    A square tile is kept square: the render is scaled until it fits the
    field, then centred. The 3 px art margin around every tile is not part of
    the box, so a body can stand next to a wall without touching it.
    """
    rows, cols = len(grid), len(grid[0])
    tile = min(FIELD_W / cols, FIELD_H / rows)
    width, height = cols * tile, rows * tile
    x0, y0 = (FIELD_W - width) / 2.0, (FIELD_H - height) / 2.0
    return tile, x0, y0


def boxes(grid, kind, tile, x0, y0):
    """Merge runs of one cell kind into rectangles, in frame pixels.

    A row's run of walls is merged downward while the next row has the same
    span, exactly as `scene._rects` does. One L-shaped box would block open
    ground around the corner, and the brain would path around nothing.
    """
    rows, cols = len(grid), len(grid[0])
    open_runs = {}
    out = []
    for row in range(rows):
        spans = []
        col = 0
        while col < cols:
            if grid[row][col] == kind:
                start = col
                while col < cols and grid[row][col] == kind:
                    col += 1
                spans.append((start, col - 1))
            else:
                col += 1
        for span in list(open_runs):
            if span not in spans:
                top = open_runs.pop(span)
                out.append(pixel_box(span, top, row, tile, x0, y0))
        for span in spans:
            open_runs.setdefault(span, row)
    for span, top in open_runs.items():
        out.append(pixel_box(span, top, rows, tile, x0, y0))
    return out


def pixel_box(span, top, bottom, tile, x0, y0):
    inset = max(1.0, tile * 0.10)
    return (round(x0 + span[0] * tile + inset, 1),
            round(y0 + top * tile + inset, 1),
            round(x0 + (span[1] + 1) * tile - inset, 1),
            round(y0 + bottom * tile - inset, 1))


def is_open(grid, x, y):
    return 0 <= y < len(grid) and 0 <= x < len(grid[0]) and grid[y][x] == GROUND


def nearest_open(grid, x, y):
    """Closest open cell to (x, y), searched in a small spiral."""
    rows, cols = len(grid), len(grid[0])
    if is_open(grid, x, y):
        return x, y
    for radius in range(1, max(rows, cols)):
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if max(abs(dx), abs(dy)) != radius:
                    continue
                nx, ny = x + dx, y + dy
                if 0 <= nx < cols and 0 <= ny < rows and is_open(grid, nx, ny):
                    return nx, ny
    return x, y


def centre_of(grid, cell, tile, x0, y0):
    return (round(x0 + (cell[0] + 0.5) * tile, 1),
            round(y0 + (cell[1] + 0.5) * tile, 1))


def spawn_and_goals(grid, mode, tile, x0, y0):
    """Spawn point, goal boxes and the objective for a landscape map.

    The render is already turned so a Brawl Ball goal is on the left and the
    right. The red goal is the enemy's, the blue one is the player's (the
    game keeps the player's own basket blue). A missing goal is `None`, not
    a guess: a Gem Grab map has no goal and the brain must not kick a ball
    into a wall.
    """
    rows, cols = len(grid), len(grid[0])
    own_goal = enemy_goal = None
    if mode == "brawl_ball":
        own_goal = (x0 + 0.0, y0 + rows * tile * 0.32,
                    x0 + tile * 1.2, y0 + rows * tile * 0.68)
        enemy_goal = (x0 + (cols - 1.2) * tile, y0 + rows * tile * 0.32,
                      x0 + cols * tile, y0 + rows * tile * 0.68)
        own_cell = nearest_open(grid, 2, rows // 2)
        spawn = centre_of(grid, own_cell, tile, x0, y0)
        enemy_cell = nearest_open(grid, cols - 3, rows // 2)
        enemies = [centre_of(grid, enemy_cell, tile, x0, y0)]
    elif mode in ("showdown_trio", "showdown_solo", "showdown_duo"):
        # A ring of spawns: each corner, then the middle of each edge. A
        # Showdown brain starts at the rim and the gas pushes it inward.
        candidates = [(3, rows - 4), (cols - 4, rows - 4), (3, 3),
                      (cols - 4, 3), (cols // 2, rows - 4),
                      (cols // 2, 3), (3, rows // 2), (cols - 4, rows // 2)]
        spawn = centre_of(grid, nearest_open(grid, *candidates[0]), tile, x0, y0)
        enemies = [centre_of(grid, nearest_open(grid, *cell), tile, x0, y0)
                   for cell in candidates[1:]]
    else:
        own_cell = nearest_open(grid, 3, rows // 2)
        spawn = centre_of(grid, own_cell, tile, x0, y0)
        enemy_cell = nearest_open(grid, cols - 4, rows // 2)
        enemies = [centre_of(grid, enemy_cell, tile, x0, y0)]
    if mode in ("gem_grab", "showdown_trio", "showdown_solo", "showdown_duo"):
        # The mine/centre. `objective` is pixels, like every other field.
        cell = nearest_open(grid, cols // 2, rows // 2)
        objective = centre_of(grid, cell, tile, x0, y0)
    elif mode == "hot_zone":
        cell = nearest_open(grid, cols // 2, rows // 2)
        objective = centre_of(grid, cell, tile, x0, y0)
    elif mode in ("heist", "bounty", "knockout"):
        cell = nearest_open(grid, cols // 2, rows // 2)
        objective = centre_of(grid, cell, tile, x0, y0)
    elif mode == "brawl_ball":
        cell = nearest_open(grid, cols // 2, rows // 2)
        objective = centre_of(grid, cell, tile, x0, y0)
    else:
        cell = nearest_open(grid, cols // 2, rows // 2)
        objective = centre_of(grid, cell, tile, x0, y0)
    return {
        "spawn": spawn,
        "enemy_spawns": enemies,
        "center": (round(FIELD_W / 2.0, 1), round(FIELD_H / 2.0, 1)),
        "objective": objective,
        "own_goal": None if own_goal is None else tuple(round(v, 1) for v in own_goal),
        "enemy_goal": None if enemy_goal is None else tuple(round(v, 1) for v in enemy_goal),
    }


def build(offline=False, check=False):
    try:
        from PIL import Image  # noqa: F401  (the importer's only dependency)
    except ImportError:
        raise SystemExit("Pillow is needed to read the renders: pip install pillow") from None
    from PIL import Image

    listing = load_list(offline=offline).get("list") or []
    chosen, missing = choose(listing)
    if missing:
        print("classic ids missing from BrawlAPI: %s" % ", ".join(missing))
    maps = []
    skipped = []
    for entry in chosen:
        mode = vanta_mode((entry.get("gameMode") or {}).get("name") or "")
        if mode is None:
            continue
        path = fetch_render(entry["id"], offline=offline)
        if path is None:
            skipped.append(entry["id"])
            continue
        try:
            image = Image.open(path).convert("RGB")
        except Exception as error:
            print("  skip %s: %s" % (entry["id"], error))
            skipped.append(entry["id"])
            continue
        portrait = read_grid(image)
        grid = rotate_cw(portrait)
        grid = shrink(grid)
        if len(grid) >= len(grid[0]) * 1.6:
            # A 690x1050 Brawl Ball render is portrait; a square Showdown
            # one is not. If this is still tall after the turn, the map is a
            # special one and the pool would play it sideways.
            print("  skip %s: unexpected %dx%d cells" % (entry["id"],
                  len(grid[0]), len(grid)))
            skipped.append(entry["id"])
            continue
        tile, x0, y0 = pixel_grid(grid)
        geometry = spawn_and_goals(grid, mode, tile, x0, y0)
        wall_cells = sum(row.count(WALL) for row in grid)
        bush_cells = sum(row.count(BUSH) for row in grid)
        if wall_cells == 0:
            print("  skip %s: no wall found" % entry["id"])
            skipped.append(entry["id"])
            continue
        map_id = str(entry["id"])
        maps.append({
            "id": map_id,
            "name": entry["name"],
            "mode": mode,
            "source_mode": (entry.get("gameMode") or {}).get("name"),
            "grid": grid,
            "tile_px": round(tile, 2),
            "origin": [round(x0, 1), round(y0, 1)],
            "cols": len(grid[0]),
            "rows": len(grid),
            "walls": wall_cells,
            "bushes": bush_cells,
            "image": "assets/maps/%s.png" % map_id,
            "source": "https://brawlify.com/maps/%s" % map_id,
            "credit": "Brawlify CDN (MIT), art from Brawl Stars",
        })
        maps[-1].update(geometry)
        if not check:
            (MAP_DIR / ("%s.png" % map_id)).parent.mkdir(parents=True, exist_ok=True)
            write_thumbnail(path, MAP_DIR / ("%s.png" % map_id))
        print("  %-7s %-10s %2dx%-2d walls %3d bushes %3d  %s"
              % (entry["id"], mode, len(grid[0]), len(grid), wall_cells,
                 bush_cells, entry["name"]))
    if skipped:
        print("skipped: %s" % ", ".join(skipped))
    modes = sorted({m["mode"] for m in maps})
    if check:
        print("%d maps, %d modes: %s" % (len(maps), len(modes), ", ".join(modes)))
        return maps
    DATA.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "source": LIST_URL,
        "render": "https://cdn.brawlify.com/maps/regular/<id>.png",
        "credit": "Map renders from the Brawlify CDN (MIT); Brawl Stars is "
                  "Supercell's. Ids, names and modes from BrawlAPI.",
        "field": [FIELD_W, FIELD_H],
        "cell": SOURCE_CELL,
        "built": "scripts/import_maps.py",
        "maps": maps,
    }
    DATA.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    size = DATA.stat().st_size
    print("%d maps, %d modes, %d KB -> %s" % (len(maps), len(modes),
                                              size // 1024, DATA))
    return maps


def preview(maps, count=6):
    """Print a few grids, so a human can see the lanes before the bot does."""
    for entry in maps[:count]:
        print("\n%s — %s (%s) %dx%d"
              % (entry["name"], entry["id"], entry["mode"],
                 entry["cols"], entry["rows"]))
        for row in entry["grid"]:
            print("  " + "".join(row))
        print("  spawn %s goal %s / %s"
              % (entry["spawn"], entry["own_goal"], entry["enemy_goal"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true",
                        help="rebuild from the cached renders, no network")
    parser.add_argument("--check", action="store_true",
                        help="read and report, write no files")
    parser.add_argument("--preview", type=int, default=0,
                        help="print this many map grids")
    args = parser.parse_args(argv)
    maps = build(offline=args.offline, check=args.check)
    if args.preview:
        preview(maps, args.preview)
    return 0 if maps else 1


if __name__ == "__main__":
    sys.exit(main())
