"""Pure geometry: rectangles, segments, line of sight.

Nothing here knows about the game. Everything is in screen pixels unless the
name says `tiles`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) * 0.5, (self.y1 + self.y2) * 0.5)

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    def inflated(self, margin: float) -> "Rect":
        return Rect(self.x1 - margin, self.y1 - margin, self.x2 + margin, self.y2 + margin)

    def contains(self, pt: tuple[float, float]) -> bool:
        return self.x1 <= pt[0] <= self.x2 and self.y1 <= pt[1] <= self.y2

    def as_list(self) -> list[float]:
        return [self.x1, self.y1, self.x2, self.y2]

    @staticmethod
    def from_list(values) -> "Rect | None":
        if values is None or len(values) < 4:
            return None
        return Rect(float(values[0]), float(values[1]), float(values[2]), float(values[3]))


def clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def normalize(x: float, y: float) -> tuple[float, float, float]:
    """Unit vector plus its magnitude. Zero stays zero instead of raising."""
    mag = math.hypot(x, y)
    if mag < 1e-9:
        return 0.0, 0.0, 0.0
    return x / mag, y / mag, mag


def segment_rect_hit(p1, p2, rect: Rect, margin: float = 0.0) -> bool:
    """Liang-Barsky: does the segment cross the rectangle?

    Exact, no sampling: a shot that grazes a corner counts, one that passes a
    pixel outside does not. `margin` widens the rectangle by the projectile
    radius.
    """
    x1, y1, x2, y2 = rect.x1 - margin, rect.y1 - margin, rect.x2 + margin, rect.y2 + margin
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    lo, hi = 0.0, 1.0
    for p, q in ((-dx, p1[0] - x1), (dx, x2 - p1[0]), (-dy, p1[1] - y1), (dy, y2 - p1[1])):
        if p == 0:
            if q < 0:
                return False
            continue
        r = q / p
        if p < 0:
            if r > hi:
                return False
            lo = max(lo, r)
        else:
            if r < lo:
                return False
            hi = min(hi, r)
    return True


def seg_point_dist(p1, p2, pt) -> float:
    """Distance from a point to a segment, clamped to the endpoints."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    total2 = dx * dx + dy * dy
    if total2 < 1e-9:
        return math.hypot(pt[0] - p1[0], pt[1] - p1[1])
    t = clamp(((pt[0] - p1[0]) * dx + (pt[1] - p1[1]) * dy) / total2, 0.0, 1.0)
    px = p1[0] + dx * t
    py = p1[1] + dy * t
    return math.hypot(pt[0] - px, pt[1] - py)


def line_of_sight(p1, p2, walls, radius: float = 0.0) -> bool:
    """True when no wall sits on the segment, widened by `radius`."""
    for wall in walls:
        rect = wall if isinstance(wall, Rect) else Rect.from_list(wall)
        if rect is not None and segment_rect_hit(p1, p2, rect, radius):
            return False
    return True


def first_hit_distance(p1, p2, walls, radius: float = 0.0) -> float | None:
    """Distance in pixels to the nearest wall on the segment, or None."""
    best = None
    for wall in walls:
        rect = wall if isinstance(wall, Rect) else Rect.from_list(wall)
        if rect is None:
            continue
        # Walk the segment in small steps only until the first hit: cheap and
        # accurate enough for aiming decisions.
        steps = max(2, int(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / 4.0))
        for i in range(steps + 1):
            t = i / float(steps)
            x = lerp(p1[0], p2[0], t)
            y = lerp(p1[1], p2[1], t)
            if rect.inflated(radius).contains((x, y)):
                dist = math.hypot(x - p1[0], y - p1[1])
                if best is None or dist < best:
                    best = dist
                break
    return best
