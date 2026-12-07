"""A pure dodge decision over predicted shells in normalized coordinates.

The input is already predicted by `projectiles.ProjectileTracker`: a shell's
current point, its velocity and its radius. The output is a unit direction for
the joystick, not a point on the screen, so it is independent of resolution
and easy to test.

`None` means no shell is on a path to the body inside the horizon.
`(0.0, 0.0)` means a shell reaches the body but every sampled step is blocked
by a wall or stays on a shell's line, or the shell is already inside the
reaction window: standing still is then the honest answer, not a silent
pretend-dodge.
"""
from __future__ import annotations

import math

from .geometry import Rect
from .projectiles import DodgeConfig


def _shot(item) -> tuple[float, float, float, float, float] | None:
    if hasattr(item, "x") and hasattr(item, "vx"):
        return (float(item.x), float(item.y), float(item.vx), float(item.vy),
                float(getattr(item, "radius", 0.0) or 0.0))
    try:
        return (float(item["x"]), float(item["y"]), float(item["vx"]),
                float(item["vy"]), float(item.get("radius", 0.0) or 0.0))
    except (KeyError, TypeError, ValueError):
        return None


def _wall(item) -> tuple[float, float, float, float] | None:
    if isinstance(item, Rect):
        return item.x1, item.y1, item.x2, item.y2
    try:
        x1, y1, x2, y2 = item
    except (TypeError, ValueError):
        return None
    return min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)


def _blocked(point, walls, radius: float, bounds) -> bool:
    low, high = bounds
    if not (low <= point[0] <= high and low <= point[1] <= high):
        return True
    for item in walls or ():
        wall = _wall(item)
        if wall is None:
            continue
        x1, y1, x2, y2 = wall
        if (x1 - radius <= point[0] <= x2 + radius
                and y1 - radius <= point[1] <= y2 + radius):
            return True
    return False


def _blocked_path(origin, point, walls, radius: float, bounds) -> bool:
    """Whether the whole body step crosses a wall, not just its endpoint."""
    if not walls:
        return _blocked(point, walls, radius, bounds)
    for index in range(9):
        fraction = index / 8.0
        sample = (origin[0] + (point[0] - origin[0]) * fraction,
                  origin[1] + (point[1] - origin[1]) * fraction)
        if _blocked(sample, walls, radius, bounds):
            return True
    return False


def _clearance(point, shots, body_radius: float, horizon_s: float):
    """Smallest miss distance from `point` to any future shell path.

    A shell already past the point cannot hit it, so a negative time of
    closest approach is ignored. When no shell can still reach the point the
    clearance is the frame diagonal, which keeps the caller from treating an
    empty path as a zero-clearance wall.
    """
    best = math.hypot(1.0, 1.0)
    for shot in shots:
        x, y, vx, vy, radius = shot
        speed2 = vx * vx + vy * vy
        if speed2 <= 1e-12:
            continue
        dx, dy = point[0] - x, point[1] - y
        t = (dx * vx + dy * vy) / speed2
        if t < 0.0:
            continue
        # Past the horizon the shell is still on the board. Judge its end
        # position, not a future the caller did not ask about, so standing in
        # the lane just beyond the prediction window is still unsafe.
        t = min(t, horizon_s)
        miss = math.hypot(dx - vx * t, dy - vy * t)
        best = min(best, miss - radius)
    return max(0.0, best)


def dodge_direction(origin, projectiles, walls=(), *, body_radius: float = 0.024,
                    step: float = 0.070, samples: int = 16,
                    horizon_ms: float = 450.0, reaction_ms: float = 120.0,
                    clearance: float = 0.008,
                    bounds: tuple[float, float] = (0.0, 1.0),
                    preferred: tuple[float, float] | None = None,
                    ) -> tuple[float, float] | None:
    """Choose a unit step that leaves the line of every predicted shell.

    The search is deliberately small: `samples` directions at one `step`
    distance. The worst shell decides whether a direction is safe, so a
    direction that clears the nearest shell but sits on another's path is
    rejected. Walls are normalized axis-aligned rectangles.
    """
    if origin is None:
        return None
    try:
        ox, oy = float(origin[0]), float(origin[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(ox) and math.isfinite(oy)):
        return None
    shots = []
    too_late = False
    for item in projectiles or []:
        parsed = _shot(item)
        if parsed is None:
            continue
        x, y, vx, vy, radius = parsed
        if not all(math.isfinite(value) for value in (x, y, vx, vy, radius)):
            continue
        speed2 = vx * vx + vy * vy
        if speed2 <= 1e-12:
            continue
        dx, dy = ox - x, oy - y
        t = (dx * vx + dy * vy) / speed2
        if t < 0.0:
            continue
        if t > horizon_ms / 1000.0:
            continue
        miss = math.hypot(dx - vx * t, dy - vy * t)
        if miss > body_radius + radius + clearance:
            continue
        if t < reaction_ms / 1000.0:
            # A shell already inside the reaction window cannot be outrun by
            # a step this frame. It is still a threat, not an empty sky: the
            # caller gets `(0, 0)` below rather than `None`. This check comes
            # after the miss test so a shell passing wide is still ignored.
            too_late = True
            continue
        shots.append((x, y, vx, vy, radius))
    if not shots:
        return (0.0, 0.0) if too_late else None
    horizon_s = max(0.0, float(horizon_ms) / 1000.0)
    samples = max(4, min(128, int(samples)))
    step = max(1e-6, float(step))
    safe_limit = body_radius + clearance
    best = None
    best_key = None
    preferred_angle = (math.atan2(preferred[1], preferred[0])
                       if preferred and math.hypot(*preferred) > 1e-9 else 0.0)
    for index in range(samples):
        angle = 2.0 * math.pi * index / samples
        direction = (math.cos(angle), math.sin(angle))
        point = (ox + direction[0] * step, oy + direction[1] * step)
        if _blocked_path((ox, oy), point, walls, body_radius, bounds):
            continue
        margin = _clearance(point, shots, body_radius, horizon_s)
        if margin < safe_limit:
            continue
        # Prefer the clearest step; between equal ones, the smallest turn
        # from the caller's current direction, then the first angle.
        turn = abs(math.atan2(math.sin(angle - preferred_angle),
                              math.cos(angle - preferred_angle)))
        key = (-margin, turn, index)
        if best_key is None or key < best_key:
            best, best_key = direction, key
    if best is None:
        return (0.0, 0.0)
    return best


def dodge_from_config(origin, projectiles, walls=(), *,
                      config: DodgeConfig | None = None,
                      reaction_ms: float = 120.0,
                      preferred: tuple[float, float] | None = None,
                      ) -> tuple[float, float] | None:
    """`dodge_direction` with the values from `assets/projectiles.toml`."""
    config = config or DodgeConfig()
    return dodge_direction(
        origin, projectiles, walls,
        body_radius=config.body_radius, step=config.step, samples=config.samples,
        horizon_ms=config.horizon_ms, reaction_ms=reaction_ms,
        clearance=config.clearance, preferred=preferred)
