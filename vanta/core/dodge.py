"""A pure dodge decision over predicted shells in normalized coordinates.

The input is already predicted by `projectiles.ProjectileTracker`: a shell's
current point, its velocity and its radius. The output is a unit direction for
the joystick, not a point on the screen, so it is independent of resolution
and easy to test.

`None` means no shell is on a path to the body inside the horizon.
`(0.0, 0.0)` means no unblocked step improves on standing still: every
sample is blocked by a wall, or the best step overlaps a shell at least as
much as standing does.  A step that clears the body but not the configured
clearance margin is still taken when it is strictly better than standing;
the HP outcome, not the geometry, decides whether it worked.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .geometry import Rect
from .projectiles import DodgeConfig


@dataclass(frozen=True)
class Threat:
    """One shell that can reach the body inside the horizon.

    `id` is the tracker's id when the caller has one. The report uses it to
    keep one event per shell across frames; a plain tuple or dict without an
    id is still a valid decision input and gets `None`.

    `t` is the closest approach and `miss` its distance; both are kept for
    the report. `impact` is the first time the shell disc, widened by the
    body radius, touches the body disc: the urgency the `soonest` priority
    needs. A shell that only enters the clearance margin never touches, so
    its `impact` is infinite and `urgent` is false. `too_late` stays the
    report label for a shell already inside the reaction window.
    """

    id: int | str | None
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    t: float
    miss: float
    too_late: bool
    impact: float = math.inf
    urgent: bool = False

    def as_shot(self) -> tuple[float, float, float, float, float]:
        return (self.x, self.y, self.vx, self.vy, self.radius)


def _shot(item) -> tuple[float, float, float, float, float] | None:
    if hasattr(item, "x") and hasattr(item, "vx"):
        return (float(item.x), float(item.y), float(item.vx), float(item.vy),
                float(getattr(item, "radius", 0.0) or 0.0))
    try:
        return (float(item["x"]), float(item["y"]), float(item["vx"]),
                float(item["vy"]), float(item.get("radius", 0.0) or 0.0))
    except (KeyError, TypeError, ValueError):
        return None


def _shot_id(item):
    """The track id a prediction already carries, when it has one."""
    for name in ("track_id", "id"):
        value = getattr(item, name, None)
        if value is not None:
            return value
    if isinstance(item, dict):
        for name in ("id", "track_id"):
            value = item.get(name)
            if value is not None:
                return value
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


# Time the body needs to reach the sampled step.  The joystick direction is
# the unit vector the caller sends; `step` is only the reach used to judge the
# escape.  A shell that can hit before the body reaches the point must be
# judged during the move, not only at the destination.  0.15 s is a fast but
# human reaction: a 0.45 s shell leaves the body at the point with 0.30 s to
# spare, and a 0.05 s shell still catches it half-way.
MOVE_S = 0.15


def _path_margin(origin, direction, step: float, shot, body_radius: float,
                 horizon_s: float, move_s: float) -> float:
    """Smallest free distance between a moving body and one shell.

    The body goes from `origin` to `origin + unit(direction) * step` over
    `move_s`, then stands there for the rest of the horizon.  The shell moves
    at constant velocity from its current point.  Relative motion is linear
    in each phase, so the minimum distance is exact (a quadratic), not a
    sample.  The return is `miss - shell radius - body radius`: negative is
    a hit, and the caller compares it with its clearance.
    """
    x, y, vx, vy, radius = shot
    ox, oy = origin
    speed = math.hypot(direction[0], direction[1])
    if speed > 1e-9 and move_s > 0.0:
        vbx = direction[0] / speed * step / move_s
        vby = direction[1] / speed * step / move_s
    else:
        vbx = vby = 0.0
    reach = max(0.0, float(body_radius)) + max(0.0, float(radius))
    best = math.inf
    # Phase 1: the body is still moving to the point.
    end = min(max(0.0, move_s), horizon_s)
    if end > 0.0:
        rx, ry = ox - x, oy - y
        wx, wy = vbx - vx, vby - vy
        denom = wx * wx + wy * wy
        if denom > 1e-12:
            t = -(rx * wx + ry * wy) / denom
            t = min(max(t, 0.0), end)
        else:
            t = 0.0
        best = min(best, math.hypot(rx + wx * t, ry + wy * t) - reach)
    # Phase 2: the body stands at the point while the shell keeps moving.
    if horizon_s > move_s:
        rx = ox + vbx * move_s - x
        ry = oy + vby * move_s - y
        denom = vx * vx + vy * vy
        if denom > 1e-12:
            t = (rx * vx + ry * vy) / denom
            t = min(max(t, move_s), horizon_s)
        else:
            t = move_s
        best = min(best, math.hypot(rx - vx * t, ry - vy * t) - reach)
    return best


def _path_clearance(origin, direction, shots, body_radius: float,
                    horizon_s: float, move_s: float, step: float) -> float:
    best = math.inf
    for shot in shots:
        best = min(best, _path_margin(origin, direction, step, shot,
                                      body_radius, horizon_s, move_s))
    return best


def dodge_path_clearance(origin, direction, projectiles, *,
                         body_radius: float = 0.024,
                         step: float = 0.070, move_s: float = MOVE_S,
                         horizon_ms: float = 450.0,
                         reaction_ms: float = 120.0,
                         clearance: float = 0.008, margin: float = 0.0,
                         priority: str = "worst") -> float | None:
    """Free distance along the whole future path, not only at the step.

    `direction` is the unit joystick vector.  The body reaches
    `origin + unit(direction) * step` over `move_s` and stays there; every
    shell in the threat set is checked against the body disc during the move
    and the stand.  A result of `math.inf` means no shell enters the horizon;
    negative means the body and a shell overlap at some point.
    """
    if origin is None or direction is None:
        return None
    try:
        ox, oy = float(origin[0]), float(origin[1])
        dx, dy = float(direction[0]), float(direction[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(value) for value in (ox, oy, dx, dy)):
        return None
    threats = dodge_threats(
        (ox, oy), projectiles, body_radius=body_radius,
        horizon_ms=horizon_ms, reaction_ms=reaction_ms,
        clearance=clearance, margin=margin, priority=priority)
    if not threats:
        return math.inf
    body = max(0.0, float(body_radius)) + max(0.0, float(margin))
    return _path_clearance(
        (ox, oy), (dx, dy), [threat.as_shot() for threat in threats],
        body, max(0.0, float(horizon_ms)) / 1000.0,
        max(0.0, float(move_s)), max(1e-6, float(step)))


def dodge_threats(origin, projectiles, *, body_radius: float = 0.024,
                  horizon_ms: float = 450.0, reaction_ms: float = 120.0,
                  clearance: float = 0.008, margin: float = 0.0,
                  priority: str = "worst") -> list[Threat]:
    """The shells that can reach the body, in the caller's priority order.

    This is the same filter `dodge_direction` uses. Sharing it keeps the
    report from counting a shell the decision never considered, or missing one
    it did. A shell already inside `reaction_ms` is included and flagged: it
    still decides the step, and `too_late` is only the report label.

    Each threat carries its first-contact `impact` and an `urgent` flag
    (`impact <= reaction_ms`). `priority="soonest"` keeps the shells with
    the earliest impact; the other priorities keep their old meaning.
    """
    if origin is None:
        return []
    try:
        ox, oy = float(origin[0]), float(origin[1])
    except (TypeError, ValueError, IndexError):
        return []
    if not (math.isfinite(ox) and math.isfinite(oy)):
        return []
    if priority not in DodgeConfig.PRIORITIES:
        raise ValueError("dodge: threat_priority must be one of %s, got %r"
                         % (", ".join(DodgeConfig.PRIORITIES), priority))
    body = max(0.0, float(body_radius)) + max(0.0, float(margin))
    horizon_s = max(0.0, float(horizon_ms) / 1000.0)
    reaction_s = max(0.0, float(reaction_ms) / 1000.0)
    out = []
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
        if t > horizon_s:
            continue
        miss = math.hypot(dx - vx * t, dy - vy * t)
        if miss > body + radius + clearance:
            continue
        # First contact: solve |(body - shell) - v t| = body + radius for
        # the earliest t >= 0.  `dx, dy` is body minus shell, so the linear
        # term is dot = dx*vx + dy*vy.  A shell already overlapping has
        # impact 0; one that only grazes the clearance margin never touches
        # and gets an infinite impact.
        reach = body + radius
        c = dx * dx + dy * dy - reach * reach
        if c <= 0.0:
            impact = 0.0
        else:
            dot = dx * vx + dy * vy
            disc = dot * dot - speed2 * c
            impact = ((dot - math.sqrt(disc)) / speed2
                      if disc >= 0.0 else math.inf)
            impact = max(0.0, impact)
        out.append(Threat(_shot_id(item), x, y, vx, vy, radius, t, miss,
                          t < reaction_s, impact=impact,
                          urgent=impact <= reaction_s))
    if priority == "worst" or len(out) < 2:
        return out
    if priority == "soonest":
        # Keep the shells that touch the body first, not those whose closest
        # approach comes first: a fast shell far away can pass its closest
        # point before a slow shell that is already about to hit.  When no
        # shell can touch (all only graze the margin), fall back to the old
        # closest-approach cutoff so the set is never empty.
        impacts = [threat.impact for threat in out
                   if math.isfinite(threat.impact)]
        if impacts:
            cutoff = min(impacts) + 0.050
            return [threat for threat in out
                    if math.isfinite(threat.impact)
                    and threat.impact <= cutoff]
        cutoff = min(threat.t for threat in out) + 0.050
        return [threat for threat in out if threat.t <= cutoff]
    distances = [math.hypot(origin[0] - threat.x, origin[1] - threat.y)
                 for threat in out]
    cutoff = min(distances) + 0.100
    return [threat for threat, distance in zip(out, distances, strict=False)
            if distance <= cutoff]


def dodge_direction(origin, projectiles, walls=(), *, body_radius: float = 0.024,
                    step: float = 0.070, samples: int = 16,
                    horizon_ms: float = 450.0, reaction_ms: float = 120.0,
                    clearance: float = 0.008, margin: float = 0.0,
                    priority: str = "worst",
                    bounds: tuple[float, float] = (0.0, 1.0),
                    preferred: tuple[float, float] | None = None,
                    move_s: float = MOVE_S,
                    ) -> tuple[float, float] | None:
    """Choose a unit step that leaves the line of every predicted shell.

    The search is deliberately small: `samples` directions at one `step`
    distance. Each direction is judged over the whole future path: the body
    reaches the point in `move_s` and stays there while every shell moves
    inside the horizon. A direction that clears the destination but crosses
    a shell on the way is rejected. Walls are normalized axis-aligned
    rectangles.

    A shell already inside the reaction window has no guaranteed escape; the
    old point model still gives the best-effort perpendicular step there.
    The HP outcome decides whether that step worked, not the geometry.
    """
    if origin is None:
        return None
    try:
        ox, oy = float(origin[0]), float(origin[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(ox) and math.isfinite(oy)):
        return None
    threats = dodge_threats(
        (ox, oy), projectiles, body_radius=body_radius,
        horizon_ms=horizon_ms, reaction_ms=reaction_ms,
        clearance=clearance, margin=margin, priority=priority)
    # A shell inside the reaction window is still a threat.  It is the worst
    # one, so the search has to judge the step against it too: dropping it
    # from the judge set let a step clear the far shells and stay on the line
    # of the one that was about to hit.  `too_late` stays as a label for the
    # report; only geometry decides the step.
    if not threats:
        return None
    shots = [threat.as_shot() for threat in threats]
    horizon_s = max(0.0, float(horizon_ms) / 1000.0)
    move_s = max(0.0, float(move_s))
    # A hit inside the reaction window cannot be outrun.  The old point model
    # is kept as the best-effort panic step, and the HP outcome still records
    # the truth.  Every normal scene uses the time-parameterized path.
    panic = any(threat.too_late for threat in threats)
    samples = max(4, min(128, int(samples)))
    step = max(1e-6, float(step))
    body_radius = max(0.0, float(body_radius)) + max(0.0, float(margin))
    best = None
    best_key = None
    fallback = None
    preferred_angle = (math.atan2(preferred[1], preferred[0])
                       if preferred and math.hypot(*preferred) > 1e-9 else 0.0)
    for index in range(samples):
        angle = 2.0 * math.pi * index / samples
        direction = (math.cos(angle), math.sin(angle))
        point = (ox + direction[0] * step, oy + direction[1] * step)
        if _blocked_path((ox, oy), point, walls, body_radius, bounds):
            continue
        if panic:
            free = _clearance(point, shots, body_radius, horizon_s) - body_radius
        else:
            free = _path_clearance((ox, oy), direction, shots, body_radius,
                                   horizon_s, move_s, step)
        if fallback is None or free > fallback[0]:
            fallback = (free, direction)
        if free < clearance:
            continue
        # Prefer the step with the most free distance over time, then the one
        # most perpendicular to the soonest shell, then the smallest turn
        # from the caller's current direction, then the first angle.  The
        # clearance is bucketed at 1% of the frame: a 0.0004 difference must
        # not beat a clean perpendicular escape.
        worst = min(threats, key=lambda item: item.t)
        shell_speed = math.hypot(worst.vx, worst.vy)
        perp = (abs(direction[0] * worst.vx + direction[1] * worst.vy)
                / shell_speed) if shell_speed > 1e-9 else 0.0
        turn = abs(math.atan2(math.sin(angle - preferred_angle),
                              math.cos(angle - preferred_angle)))
        key = (-round(free, 2), perp, turn, index)
        if best_key is None or key < best_key:
            best, best_key = direction, key
    if best is None:
        # No sampled step clears the line.  Standing still is only honest if
        # it is no worse than the best step: a partial escape lowers the
        # overlap and can still save the body.  Walls are never entered.
        if fallback is not None:
            standing = _path_clearance(
                (ox, oy), (0.0, 0.0), shots, body_radius, horizon_s, 0.0,
                step)
            if fallback[0] > standing + 1e-6:
                return fallback[1]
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
        horizon_ms=min(config.horizon_ms, config.reaction_window_ms),
        reaction_ms=reaction_ms, clearance=config.clearance,
        margin=config.distance_margin, priority=config.threat_priority,
        preferred=preferred)
