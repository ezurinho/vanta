"""Navigation: grid A* over the walls, in tiles, with a per-frame cache."""
from __future__ import annotations

import heapq
import math

from .geometry import first_hit_distance, normalize
from .world import World

DIAGONAL_COST = math.sqrt(2.0)


def _blocked_grid(world: World) -> list[list[bool]]:
    """Rasterise the walls once. A tile is blocked when the body circle would
    clip a wall, so paths leave room to walk."""
    cols, rows = world.grid_size()
    pad = world.body_radius * 0.55
    grid = [[False] * cols for _ in range(rows)]
    for wall in world.walls:
        r = wall.inflated(pad)
        c0 = max(0, int(r.x1 // world.tile_px))
        c1 = min(cols - 1, int(r.x2 // world.tile_px))
        r0 = max(0, int(r.y1 // world.tile_px))
        r1 = min(rows - 1, int(r.y2 // world.tile_px))
        for y in range(r0, r1 + 1):
            for x in range(c0, c1 + 1):
                grid[y][x] = True
    return grid


def astar(world: World, start, goal, cache=None) -> list[tuple[int, int]] | None:
    """Tile path from start to goal. None when there is no way through."""
    cols, rows = world.grid_size()
    grid = cache if cache is not None else _blocked_grid(world)
    s = world.tile_of(start)
    g = world.tile_of(goal)
    if not (0 <= s[0] < cols and 0 <= s[1] < rows and 0 <= g[0] < cols and 0 <= g[1] < rows):
        return None
    if s == g:
        return [s]
    if grid[g[1]][g[0]]:
        # The goal itself is inside a wall (or inside the inflated body ring):
        # snap to the nearest free tile, ring by ring.
        snapped = None
        for radius in range(1, 5):
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    nx, ny = g[0] + dx, g[1] + dy
                    if 0 <= nx < cols and 0 <= ny < rows and not grid[ny][nx]:
                        if snapped is None or (abs(dx) + abs(dy)) < snapped[0]:
                            snapped = (abs(dx) + abs(dy), (nx, ny))
            if snapped:
                break
        if not snapped:
            return None
        g = snapped[1]

    def h(node):
        return math.hypot(node[0] - g[0], node[1] - g[1])

    open_heap = [(h(s), 0.0, s)]
    came: dict[tuple[int, int], tuple[int, int]] = {}
    cost = {s: 0.0}
    while open_heap:
        _, gscore, node = heapq.heappop(open_heap)
        if node == g:
            path = [node]
            while node in came:
                node = came[node]
                path.append(node)
            path.reverse()
            return path
        if gscore > cost.get(node, 1e18):
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            nx, ny = node[0] + dx, node[1] + dy
            if not (0 <= nx < cols and 0 <= ny < rows) or grid[ny][nx]:
                continue
            if dx and dy and (grid[node[1]][nx] or grid[ny][node[0]]):
                continue  # no corner cutting
            step = DIAGONAL_COST if dx and dy else 1.0
            ng = gscore + step
            if ng < cost.get((nx, ny), 1e18):
                cost[(nx, ny)] = ng
                came[(nx, ny)] = node
                heapq.heappush(open_heap, (ng + h((nx, ny)), ng, (nx, ny)))
    return None


def path_length_tiles(world: World, start, goal, cache=None) -> float | None:
    """How far you have to WALK, in tiles. A ball three tiles away can be
    twelve on foot, and that decides whether the race is worth running."""
    path = astar(world, start, goal, cache)
    if not path:
        return None
    return _path_px(world, path) / world.tile_px


def _path_px(world: World, path) -> float:
    total = 0.0
    for (ax, ay), (bx, by) in zip(path, path[1:], strict=False):
        total += math.hypot(bx - ax, by - ay) * world.tile_px
    return total


def is_path_blocked(world: World, box, direction, walls=None, distance=None) -> bool:
    """Would the body circle hit a wall while moving `direction`?

    `direction` is a joystick vector (any magnitude) or one of the cardinal
    strings Pyla accepts.
    """
    if box is None:
        return True
    rect = box if hasattr(box, "center") else None
    centre = rect.center if rect else ((box[0] + box[2]) * 0.5, (box[1] + box[3]) * 0.5)
    if isinstance(direction, str):
        table = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
        dx, dy = table.get(direction.lower(), (0, 0))
    else:
        dx, dy = direction[0], direction[1]
    ux, uy, mag = normalize(dx, dy)
    if mag < 1e-6:
        return False
    reach = distance if distance is not None else world.tile_px * 0.9
    end = (centre[0] + ux * reach, centre[1] + uy * reach)
    radius = world.walk_radius
    walls = walls if walls is not None else world.walls
    # The exact entry distance, not a sampled walk: a diagonal corner is
    # rejected where it really begins, not up to 2.8 px late.
    return first_hit_distance(centre, end, walls, radius) is not None
