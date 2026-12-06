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


def normalize(x: float, y: float) -> tuple[float, float, float]:
    """Unit vector plus its magnitude. Zero stays zero instead of raising."""
    mag = math.hypot(x, y)
    if mag < 1e-9:
        return 0.0, 0.0, 0.0
    return x / mag, y / mag, mag


def segment_rect_entry(p1, p2, rect: Rect, margin: float = 0.0) -> float | None:
    """Liang-Barsky: the fraction of the segment that first enters the rect.

    Exact, no sampling: a shot that grazes a corner counts, one that passes a
    pixel outside does not. `margin` widens the rectangle by the projectile
    radius. None means the segment never enters; a segment that starts inside
    returns 0.0.
    """
    x1, y1 = rect.x1 - margin, rect.y1 - margin
    x2, y2 = rect.x2 + margin, rect.y2 + margin
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    lo, hi = 0.0, 1.0
    for p, q in ((-dx, p1[0] - x1), (dx, x2 - p1[0]),
                 (-dy, p1[1] - y1), (dy, y2 - p1[1])):
        if p == 0:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            if r > hi:
                return None
            lo = max(lo, r)
        else:
            if r < lo:
                return None
            hi = min(hi, r)
    return lo


def segment_rect_hit(p1, p2, rect: Rect, margin: float = 0.0) -> bool:
    """Liang-Barsky: does the segment cross the rectangle?"""
    return segment_rect_entry(p1, p2, rect, margin) is not None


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
    """Distance in pixels to the nearest wall on the segment, or None.

    The entry fraction is solved exactly with Liang-Barsky, not sampled every
    four pixels: a diagonal shot used to hit a corner up to 2.8 px late, which
    is a wall the aim thought it could shoot past.
    """
    length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    best = None
    for wall in walls:
        rect = wall if isinstance(wall, Rect) else Rect.from_list(wall)
        if rect is None:
            continue
        entry = segment_rect_entry(p1, p2, rect, radius)
        if entry is None:
            continue
        dist = entry * length
        if best is None or dist < best:
            best = dist
    return best
