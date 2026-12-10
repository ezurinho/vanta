"""Projectile tracks, predictions and their TOML settings.

The model predicts boxes, not lines. A shell is a line: two boxes one frame
apart are a position and a direction, and the direction is what the brain has
to step off. This module keeps that state in normalized frame coordinates:

* `ProjectileTracker.update` associates detections by distance and heading,
  keeps a shell through a duplicate frame, and drops it after `max_track_ms`;
* `ProjectileTracker.predict` advances a track by `predict_ms`, reflecting it
  off axis-aligned walls when the caller supplies them.

`assets/projectiles.toml` owns the thresholds. The tracker is pure state plus
plain tuples; no capture, input or window is involved.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Any

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 with tomli
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:  # pragma: no cover - dependency is declared
        tomllib = None  # type: ignore[assignment]

from .geometry import Rect
from .resources import asset_path


def _number(value, default: float, name: str) -> float:
    if value is None:
        value = default
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("projectiles: %s must be a number, got %r"
                         % (name, value)) from None
    if not math.isfinite(number):
        raise ValueError("projectiles: %s must be finite, got %r" % (name, value))
    return number


def _positive(value, default: float, name: str) -> float:
    number = _number(value, default, name)
    if number <= 0.0:
        raise ValueError("projectiles: %s must be positive, got %r"
                         % (name, value))
    return number


def _fraction(value, default: float, name: str) -> float:
    number = _number(value, default, name)
    if not 0.0 <= number <= 1.0:
        raise ValueError("projectiles: %s must be 0..1, got %r"
                         % (name, value))
    return number


def _priority(value, default: str, name: str) -> str:
    chosen = str(default if value is None else value).strip().lower()
    if chosen not in DodgeConfig.PRIORITIES:
        raise ValueError("projectiles: %s must be one of %s, got %r"
                         % (name, ", ".join(DodgeConfig.PRIORITIES), value))
    return chosen


@dataclass(frozen=True)
class TrackerConfig:
    match_distance: float = 0.18
    direction_tolerance_deg: float = 55.0
    movement_threshold: float = 0.010
    min_speed: float = 0.020
    reaction_ms: float = 120.0
    max_track_ms: float = 900.0
    predict_ms: float = 180.0
    max_speed: float = 6.0

    @classmethod
    def from_table(cls, table: dict | None) -> "TrackerConfig":
        table = table or {}
        return cls(
            match_distance=_positive(
                table.get("match_distance", cls.match_distance),
                cls.match_distance, "tracker.match_distance"),
            direction_tolerance_deg=_positive(
                table.get("direction_tolerance_deg",
                          cls.direction_tolerance_deg),
                cls.direction_tolerance_deg, "tracker.direction_tolerance_deg"),
            movement_threshold=_positive(
                table.get("movement_threshold", cls.movement_threshold),
                cls.movement_threshold, "tracker.movement_threshold"),
            min_speed=_positive(table.get("min_speed", cls.min_speed),
                                cls.min_speed, "tracker.min_speed"),
            reaction_ms=_positive(table.get("reaction_ms", cls.reaction_ms),
                                  cls.reaction_ms, "tracker.reaction_ms"),
            max_track_ms=_positive(
                table.get("max_track_ms", cls.max_track_ms),
                cls.max_track_ms, "tracker.max_track_ms"),
            predict_ms=_positive(table.get("predict_ms", cls.predict_ms),
                                 cls.predict_ms, "tracker.predict_ms"),
            max_speed=_positive(table.get("max_speed", cls.max_speed),
                                cls.max_speed, "tracker.max_speed"),
        )


@dataclass(frozen=True)
class ClassicalConfig:
    min_radius: float = 0.004
    max_radius: float = 0.035
    min_speed: float = 0.020
    min_saturation: int = 110
    min_value: int = 120
    circularity: float = 0.55
    # A shell is a filled disc; a ring or an arc fills little of its own
    # disc.  Measured on the saved match: a fill gate of 0.55 removes the
    # player ring, the zone circles and most damage effects.
    min_fill: float = 0.55
    # A blob with no partner is either a shell's first frame or a one-frame
    # effect.  Only a clean disc is trusted on one sighting; a ragged blob
    # must be seen again and at shell speed.
    first_fill: float = 0.70
    max_speed: float = 4.0
    # A shell changes the pixels at its new position; a barrel top does not.
    # Motion is the fraction of the disc with a change above the intensity
    # threshold, against the previous frame.
    min_motion: float = 0.20
    motion_threshold: int = 18
    hue_ranges: tuple[tuple[int, int], ...] = ((0, 12), (168, 180), (80, 100))
    ball_min_value: int = 170
    ball_max_saturation: int = 40
    ball_dark_min: float = 0.02
    ball_dark_max: float = 0.25
    # A shell in one frame must be near its point in the previous frame for
    # the speed gate to mean anything.  One global "last point" made the
    # detector keep a single shell per frame; the match is per contour now.
    match_radius: float = 0.120
    history_ms: float = 500.0
    # The arena, in frame fractions.  The top bar and the bottom joystick
    # are saturated UI, not shells; a blob there is not a projectile.
    arena_top: float = 0.0
    arena_bottom: float = 1.0

    @classmethod
    def from_table(cls, table: dict | None) -> "ClassicalConfig":
        table = table or {}
        ranges = table.get("hue_ranges", cls.hue_ranges)
        parsed = []
        try:
            for pair in ranges:
                low, high = int(pair[0]), int(pair[1])
                if not 0 <= low <= high <= 180:
                    raise ValueError
                parsed.append((low, high))
        except (TypeError, ValueError, IndexError):
            raise ValueError(
                "projectiles: classical.hue_ranges must be [[low, high], ...] "
                "in 0..180") from None
        if not parsed:
            raise ValueError("projectiles: classical.hue_ranges is empty")
        return cls(
            min_radius=_positive(table.get("min_radius", cls.min_radius),
                                 cls.min_radius, "classical.min_radius"),
            max_radius=_positive(table.get("max_radius", cls.max_radius),
                                 cls.max_radius, "classical.max_radius"),
            min_speed=_positive(table.get("min_speed", cls.min_speed),
                                cls.min_speed, "classical.min_speed"),
            min_saturation=int(_number(
                table.get("min_saturation", cls.min_saturation),
                cls.min_saturation, "classical.min_saturation")),
            min_value=int(_number(table.get("min_value", cls.min_value),
                                  cls.min_value, "classical.min_value")),
            circularity=min(1.0, max(0.0, _number(
                table.get("circularity", cls.circularity), cls.circularity,
                "classical.circularity"))),
            min_fill=_fraction(table.get("min_fill", cls.min_fill),
                               cls.min_fill, "classical.min_fill"),
            first_fill=_fraction(table.get("first_fill", cls.first_fill),
                                 cls.first_fill, "classical.first_fill"),
            max_speed=_positive(table.get("max_speed", cls.max_speed),
                                cls.max_speed, "classical.max_speed"),
            min_motion=_fraction(table.get("min_motion", cls.min_motion),
                                 cls.min_motion, "classical.min_motion"),
            motion_threshold=max(0, min(255, int(_number(
                table.get("motion_threshold", cls.motion_threshold),
                cls.motion_threshold, "classical.motion_threshold")))),
            hue_ranges=tuple(parsed),
            ball_min_value=int(_number(
                table.get("ball_min_value", cls.ball_min_value),
                cls.ball_min_value, "classical.ball_min_value")),
            ball_max_saturation=int(_number(
                table.get("ball_max_saturation", cls.ball_max_saturation),
                cls.ball_max_saturation, "classical.ball_max_saturation")),
            ball_dark_min=_number(
                table.get("ball_dark_min", cls.ball_dark_min),
                cls.ball_dark_min, "classical.ball_dark_min"),
            ball_dark_max=_number(
                table.get("ball_dark_max", cls.ball_dark_max),
                cls.ball_dark_max, "classical.ball_dark_max"),
            match_radius=_positive(
                table.get("match_radius", cls.match_radius),
                cls.match_radius, "classical.match_radius"),
            history_ms=_positive(
                table.get("history_ms", cls.history_ms),
                cls.history_ms, "classical.history_ms"),
            arena_top=_fraction(
                table.get("arena_top", cls.arena_top),
                cls.arena_top, "classical.arena_top"),
            arena_bottom=_fraction(
                table.get("arena_bottom", cls.arena_bottom),
                cls.arena_bottom, "classical.arena_bottom"),
        )


@dataclass(frozen=True)
class DodgeConfig:
    body_radius: float = 0.024
    step: float = 0.070
    samples: int = 16
    horizon_ms: float = 450.0
    clearance: float = 0.008
    # The report's clock for "too late": a decision slower than this is a
    # failure even when the shell happened to miss. Keeping it separate from
    # `horizon_ms` lets a session describe the same decision it made before
    # the report existed; `dodge_from_config` uses the smaller of the two.
    # Zero means "use horizon_ms", so an older TOML with a longer horizon
    # keeps exactly the horizon it had. A positive value is an explicit cap.
    max_reaction_ms: float = 0.0
    # Extra distance the body wants from a shell line. Zero is the current
    # geometry: `clearance` already owns the existing margin.
    distance_margin: float = 0.0
    # "worst" is the current rule: every shell inside the horizon vetoes a
    # direction. The other values narrow the decision to the most urgent
    # group, which is a deliberate tuning change, not a new default.
    threat_priority: str = "worst"
    # Milliseconds during which a new threat is recorded but not dodged.
    # Zero preserves the old behaviour: no dodge is ever suppressed.
    cooldown_ms: float = 0.0

    PRIORITIES = ("worst", "soonest", "closest")

    @property
    def reaction_window_ms(self) -> float:
        """The effective decision window, with 0 following `horizon_ms`."""
        return self.max_reaction_ms if self.max_reaction_ms > 0.0 else self.horizon_ms

    @classmethod
    def from_table(cls, table: dict | None) -> "DodgeConfig":
        table = table or {}
        samples = int(_number(table.get("samples", cls.samples), cls.samples,
                              "dodge.samples"))
        if samples < 4 or samples > 128:
            raise ValueError("projectiles: dodge.samples must be 4..128")
        return cls(
            body_radius=_positive(table.get("body_radius", cls.body_radius),
                                  cls.body_radius, "dodge.body_radius"),
            step=_positive(table.get("step", cls.step), cls.step, "dodge.step"),
            samples=samples,
            horizon_ms=_positive(table.get("horizon_ms", cls.horizon_ms),
                                 cls.horizon_ms, "dodge.horizon_ms"),
            clearance=max(0.0, _number(
                table.get("clearance", cls.clearance), cls.clearance,
                "dodge.clearance")),
            max_reaction_ms=max(0.0, _number(
                table.get("max_reaction_ms", cls.max_reaction_ms),
                cls.max_reaction_ms, "dodge.max_reaction_ms")),
            distance_margin=max(0.0, _number(
                table.get("distance_margin", cls.distance_margin),
                cls.distance_margin, "dodge.distance_margin")),
            threat_priority=_priority(
                table.get("threat_priority", cls.threat_priority),
                cls.threat_priority, "dodge.threat_priority"),
            cooldown_ms=max(0.0, _number(
                table.get("cooldown_ms", cls.cooldown_ms), cls.cooldown_ms,
                "dodge.cooldown_ms")),
        )


@dataclass(frozen=True)
class ProjectileConfig:
    tracker: TrackerConfig = field(default_factory=TrackerConfig)
    classical: ClassicalConfig = field(default_factory=ClassicalConfig)
    dodge: DodgeConfig = field(default_factory=DodgeConfig)


DEFAULT_CONFIG_PATH = ("assets", "projectiles.toml")


def load_config(path: str | None = None) -> ProjectileConfig:
    """Read the TOML settings, or the defaults when the bundled file is absent.

    An explicit path must exist and parse: a typo in a tuning file is a setup
    error, not a reason to silently play with other numbers.
    """
    explicit = path or os.environ.get("VANTA_PROJECTILES")
    target = explicit or asset_path(*DEFAULT_CONFIG_PATH)
    if not os.path.isfile(target):
        if explicit:
            raise FileNotFoundError("projectiles: no TOML at %r" % (target,))
        return ProjectileConfig()
    if tomllib is None:  # pragma: no cover - conditional dependency
        raise RuntimeError(
            "projectiles: Python 3.10 needs tomli to read %s" % target)
    try:
        with open(target, "rb") as handle:
            data = tomllib.load(handle)
    except (OSError, ValueError) as error:
        raise ValueError("projectiles: cannot read %s: %s"
                         % (target, error)) from error
    if not isinstance(data, dict):
        raise ValueError("projectiles: %s is not a TOML table" % target)
    return ProjectileConfig(
        tracker=TrackerConfig.from_table(_table(data, "tracker")),
        classical=ClassicalConfig.from_table(_table(data, "classical")),
        dodge=DodgeConfig.from_table(_table(data, "dodge")),
    )


def _table(data: dict, name: str) -> dict:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ValueError("projectiles: [%s] must be a TOML table" % name)
    return value


@dataclass
class Track:
    """One shell's state in normalized frame coordinates."""

    track_id: int
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    radius: float = 0.0
    confidence: float = 1.0
    hits: int = 1
    first_seen: float = 0.0
    last_seen: float = 0.0
    missed: int = 0
    duplicate: bool = False

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    @property
    def age_ms(self) -> float:
        return max(0.0, (self.last_seen - self.first_seen) * 1000.0)

    def as_dict(self, width: float | None = None,
                height: float | None = None) -> dict:
        scale_x = float(width or 1.0)
        scale_y = float(height or 1.0)
        return {
            "id": self.track_id,
            "x": self.x * scale_x,
            "y": self.y * scale_y,
            "vx": self.vx * scale_x,
            "vy": self.vy * scale_y,
            "radius": self.radius * min(scale_x, scale_y),
            "confidence": self.confidence,
            "frames": self.hits,
            "age_ms": self.age_ms,
        }


@dataclass(frozen=True)
class PredictedProjectile:
    """Where a track will be after `t_ms`, with its current heading."""

    track_id: int
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    confidence: float
    t_ms: float
    bounces: int = 0
    age_ms: float = 0.0

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    def as_dict(self, width: float | None = None,
                height: float | None = None) -> dict:
        scale_x = float(width or 1.0)
        scale_y = float(height or 1.0)
        return {
            "id": self.track_id,
            "x": self.x * scale_x,
            "y": self.y * scale_y,
            "vx": self.vx * scale_x,
            "vy": self.vy * scale_y,
            "radius": self.radius * min(scale_x, scale_y),
            "confidence": self.confidence,
            "t_ms": self.t_ms,
            "bounces": self.bounces,
            "age_ms": self.age_ms,
        }


def _point(item: Any) -> tuple[float, float, float, float] | None:
    """(x, y, radius, confidence) from a typed detection, dict or pair."""
    if hasattr(item, "center"):
        center = item.center
        box = item.box
        radius = max(box.width, box.height) * 0.5
        confidence = float(getattr(item, "confidence", getattr(item, "score", 1.0)))
        return float(center[0]), float(center[1]), float(radius), confidence
    if isinstance(item, dict):
        x, y = item.get("x"), item.get("y")
        if x is None or y is None:
            return None
        radius = float(item.get("radius", 0.0) or 0.0)
        confidence = float(item.get("confidence", 1.0) or 1.0)
        return float(x), float(y), max(0.0, radius), confidence
    try:
        x, y = float(item[0]), float(item[1])
        radius = float(item[2]) if len(item) > 2 else 0.0
        confidence = float(item[3]) if len(item) > 3 else 1.0
        return x, y, max(0.0, radius), confidence
    except (TypeError, ValueError, IndexError):
        return None


def _dedupe(points, distance: float):
    kept = []
    for point in points:
        if any(math.hypot(point[0] - old[0], point[1] - old[1]) <= distance
               for old in kept):
            continue
        kept.append(point)
    return kept


def shells_now(shots, predict_ms: float) -> list[dict]:
    """Undo the tracker's aim lead: each shell at its current point.

    `predicted_shots` are `predict_ms` ahead of the real body. A dodge does
    its own future projection, so a second lead marks a live shell as already
    past and it stops being a threat. Shots that leave the frame after the
    undo are gone, not a threat.
    """
    lead_s = max(0.0, float(predict_ms)) / 1000.0
    out = []
    for shot in shots or ():
        try:
            x = float(shot["x"])
            y = float(shot["y"])
            vx = float(shot.get("vx", 0.0))
            vy = float(shot.get("vy", 0.0))
        except (KeyError, TypeError, ValueError):
            continue
        x -= vx * lead_s
        y -= vy * lead_s
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            continue
        item = dict(shot)
        item.update({"x": x, "y": y, "vx": vx, "vy": vy})
        out.append(item)
    return out


class ProjectileTracker:
    """Distance-and-heading association with a finite track lifetime."""

    def __init__(self, config: TrackerConfig | None = None, clock=None):
        self.config = config or TrackerConfig()
        self.clock = clock
        self.tracks: list[Track] = []
        self._next_id = 1

    def _now(self, now: float | None) -> float:
        if now is not None:
            return float(now)
        if self.clock is not None:
            return float(self.clock())
        import time
        return time.monotonic()

    def update(self, detections, now: float | None = None,
               walls=()) -> list[Track]:
        """Advance tracks with this frame's projectile centres.

        A detection within `movement_threshold` of a track is a duplicate
        frame, not a new shell: the old velocity is kept. A shell that vanishes
        stays in the list until `max_track_ms`, so a one-frame dropout does not
        reset its heading.
        """
        moment = self._now(now)
        points = []
        for item in detections or []:
            point = _point(item)
            if point is None:
                continue
            x, y, radius, confidence = point
            if not (math.isfinite(x) and math.isfinite(y)
                    and math.isfinite(radius) and math.isfinite(confidence)):
                continue
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                continue
            points.append((x, y, radius, max(0.0, min(1.0, confidence))))
        points = _dedupe(points, max(self.config.movement_threshold, 1e-6))

        max_age = self.config.max_track_ms / 1000.0
        self.tracks = [track for track in self.tracks
                       if moment - track.last_seen <= max_age]
        used = set()
        for x, y, radius, confidence in points:
            best = None
            best_score = None
            bounce_match = False
            for index, track in enumerate(self.tracks):
                if index in used:
                    continue
                candidate_bounce = False
                gap = math.hypot(x - track.x, y - track.y)
                if gap > self.config.match_distance:
                    continue
                # A shell does not turn around between two frames. The
                # tolerance exists for a fast diagonal, not for a second
                # shooter standing near the first one.
                if track.speed >= self.config.movement_threshold and gap > 1e-9:
                    dot = ((x - track.x) * track.vx
                           + (y - track.y) * track.vy) / (gap * track.speed)
                    angle = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
                    if angle > self.config.direction_tolerance_deg:
                        # A shell that just hit a wall has a new heading. If
                        # the point is near a known wall and matches one of
                        # its reflected headings, this is that shell, not a
                        # second one born beside it.
                        if not _matches_bounce(
                                track, x - track.x, y - track.y, walls,
                                self.config.direction_tolerance_deg,
                                self.config.match_distance):
                            continue
                        candidate_bounce = True
                score = gap - (confidence - 0.5) * 1e-6
                if best_score is None or score < best_score:
                    best, best_score, bounce_match = index, score, candidate_bounce
            dt = None if best is None else moment - self.tracks[best].last_seen
            if best is None:
                self.tracks.append(Track(
                    track_id=self._next_id, x=x, y=y, radius=radius,
                    confidence=confidence, first_seen=moment, last_seen=moment))
                used.add(len(self.tracks) - 1)
                self._next_id += 1
                continue
            track = self.tracks[best]
            used.add(best)
            movement = math.hypot(x - track.x, y - track.y)
            duplicate = (dt is None or dt <= 1e-6
                         or (movement <= self.config.movement_threshold
                             and not bounce_match))
            if dt is not None and dt > 1e-6:
                speed = movement / dt
                if ((not duplicate or bounce_match)
                        and speed <= self.config.max_speed
                        and speed >= self.config.movement_threshold):
                    track.vx, track.vy = (x - track.x) / dt, (y - track.y) / dt
                elif speed > self.config.max_speed:
                    # A matching distance is not a licence for a teleport:
                    # keep the last believable heading.
                    duplicate = True
            track.x, track.y = x, y
            track.radius = radius
            track.confidence = confidence
            track.last_seen = moment
            track.hits += 1
            track.missed = 0
            track.duplicate = duplicate
        for index, track in enumerate(self.tracks):
            if index not in used:
                track.missed += 1
                track.duplicate = False
        return list(self.tracks)

    def predict(self, now: float | None = None, walls=(),
                horizon_ms: float | None = None,
                fresh: bool = False) -> list[PredictedProjectile]:
        """Where each live shell will be after the prediction horizon.

        Walls are normalized axis-aligned rectangles. A shell that enters one
        reflects off the nearest face, which is the cheap model a bouncing
        projectile needs; it is not a physics engine.
        """
        moment = self._now(now)
        horizon = self.config.predict_ms if horizon_ms is None else horizon_ms
        horizon = max(0.0, float(horizon))
        out = []
        for track in self.tracks:
            # A retained track is useful for one short dropout, but a
            # prediction exposed as a live threat must come from a shell seen
            # this frame. Otherwise a vanished shell keeps steering the body.
            if fresh and track.last_seen != moment:
                continue
            if track.speed < self.config.min_speed or track.hits < 2:
                continue
            age_ms = (moment - track.last_seen) * 1000.0
            if age_ms > self.config.max_track_ms:
                continue
            x, y = track.x, track.y
            vx, vy = track.vx, track.vy
            remaining = (min(horizon, max(0.0, self.config.max_track_ms - age_ms))
                         / 1000.0)
            elapsed = 0.0
            bounces = 0
            while remaining > 1e-9:
                step = min(0.016, remaining)
                previous = (x, y)
                x += vx * step
                y += vy * step
                if walls:
                    x, y, vx, vy, bounced = _reflect(
                        previous, x, y, vx, vy, walls, track.radius)
                    bounces += int(bounced)
                remaining -= step
                elapsed += step
            out.append(PredictedProjectile(
                track_id=track.track_id, x=x, y=y, vx=vx, vy=vy,
                radius=track.radius, confidence=track.confidence,
                t_ms=elapsed * 1000.0, bounces=bounces, age_ms=age_ms))
        out.sort(key=lambda item: (item.t_ms, item.track_id))
        return out


def _wall_parts(wall) -> tuple[float, float, float, float] | None:
    if isinstance(wall, Rect):
        return wall.x1, wall.y1, wall.x2, wall.y2
    try:
        x1, y1, x2, y2 = wall
    except (TypeError, ValueError):
        return None
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1
    return float(x1), float(y1), float(x2), float(y2)


def _matches_bounce(track: Track, dx: float, dy: float, walls,
                    tolerance_deg: float, margin: float) -> bool:
    """Whether the displacement follows a reflected heading at a near wall."""
    if not walls or math.hypot(dx, dy) <= 1e-9:
        return False
    for wall in walls:
        parts = _wall_parts(wall)
        if parts is None:
            continue
        x1, y1, x2, y2 = parts
        if not (x1 - margin <= track.x <= x2 + margin
                and y1 - margin <= track.y <= y2 + margin):
            continue
        for vx, vy in ((-track.vx, track.vy), (track.vx, -track.vy),
                       (-track.vx, -track.vy)):
            speed = math.hypot(vx, vy)
            if speed <= 1e-9:
                continue
            dot = (dx * vx + dy * vy) / (math.hypot(dx, dy) * speed)
            if math.degrees(math.acos(max(-1.0, min(1.0, dot)))) <= tolerance_deg:
                return True
    return False


def _reflect(previous, x, y, vx, vy, walls, radius: float):
    """Reflect one step off the nearest wall face, if it entered a wall."""
    px, py = previous
    for wall in walls:
        parts = _wall_parts(wall)
        if parts is None:
            continue
        x1, y1, x2, y2 = parts
        if not (x1 - radius <= x <= x2 + radius
                and y1 - radius <= y <= y2 + radius):
            continue
        # Choose the face the point came through, not the deepest one: a
        # diagonal graze then reflects the axis it actually crossed.
        if px <= x1 - radius:
            return x1 - radius, y, -abs(vx), vy, True
        if px >= x2 + radius:
            return x2 + radius, y, abs(vx), vy, True
        if py <= y1 - radius:
            return x, y1 - radius, vx, -abs(vy), True
        if py >= y2 + radius:
            return x, y2 + radius, vx, abs(vy), True
        # The point was already inside: push it out on the nearest face.
        distances = ((abs(x - x1), 0), (abs(x2 - x), 1),
                     (abs(y - y1), 2), (abs(y2 - y), 3))
        _distance, face = min(distances)
        if face == 0:
            return x1 - radius, y, -abs(vx), vy, True
        if face == 1:
            return x2 + radius, y, abs(vx), vy, True
        if face == 2:
            return x, y1 - radius, vx, -abs(vy), True
        return x, y2 + radius, vx, abs(vy), True
    return x, y, vx, vy, False


