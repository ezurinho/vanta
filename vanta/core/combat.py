"""Target choice, super gating and one combat step in frame fractions.

The dodge answers "where do I step". This module answers the other two
questions of a fight: whom to shoot, and whether the super is worth spending.
Everything is pure state over normalized coordinates; the thresholds live in
the `[combat]` table of `assets/projectiles.toml`.

A target is ranked by four measured facts: whether it is in range, how much
health it has left, how close it is, and whether one of its shells is on a
path to the body. A wall removes the line of sight and the score. Unknown
health is neutral, never an invented number.

The super fires only when the chosen target is in range, the line is clear,
and the target's sampled future position stays inside the shell radius for at
least `super_min_chance` of the samples. A moving target is led by `lead_ms`;
a target that strafes across the line is hard to hit and the gate says so.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from functools import lru_cache

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 with tomli
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:  # pragma: no cover - dependency is declared
        tomllib = None  # type: ignore[assignment]

from .dodge import dodge_from_config
from .projectiles import load_config as load_projectile_config
from .resources import asset_path

DEFAULT_CONFIG_PATH = ("assets", "projectiles.toml")


def _number(value, default: float, name: str) -> float:
    if value is None:
        value = default
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("combat: %s must be a number, got %r"
                         % (name, value)) from None
    if not math.isfinite(number):
        raise ValueError("combat: %s must be finite, got %r" % (name, value))
    return number


def _positive(value, default: float, name: str) -> float:
    number = _number(value, default, name)
    if number <= 0.0:
        raise ValueError("combat: %s must be positive, got %r"
                         % (name, value))
    return number


def _fraction(value, default: float, name: str) -> float:
    number = _number(value, default, name)
    if not 0.0 <= number <= 1.0:
        raise ValueError("combat: %s must be 0..1, got %r" % (name, value))
    return number


def _weight(value, default: float, name: str) -> float:
    number = _number(value, default, name)
    if number < 0.0:
        raise ValueError("combat: %s cannot be negative, got %r"
                         % (name, value))
    return number


@dataclass(frozen=True)
class TargetWeights:
    """How much each measured fact moves the ranking."""

    range: float = 1.0
    hp: float = 1.0
    distance: float = 1.0
    threat: float = 1.2
    line_of_sight: float = 1.0

    @classmethod
    def from_table(cls, table: dict | None) -> "TargetWeights":
        table = table or {}
        return cls(
            range=_weight(table.get("range", cls.range), cls.range,
                          "weights.range"),
            hp=_weight(table.get("hp", cls.hp), cls.hp, "weights.hp"),
            distance=_weight(table.get("distance", cls.distance),
                             cls.distance, "weights.distance"),
            threat=_weight(table.get("threat", cls.threat), cls.threat,
                           "weights.threat"),
            line_of_sight=_weight(
                table.get("line_of_sight", cls.line_of_sight),
                cls.line_of_sight, "weights.line_of_sight"),
        )


@dataclass(frozen=True)
class CombatConfig:
    """Every threshold the combat step reads, in frame fractions."""

    max_range: float = 0.45
    low_hp: float = 0.40
    close_range: float = 0.20
    retreat_hp: float = 0.25
    super_range: float = 0.40
    super_min_chance: float = 0.60
    lead_ms: float = 180.0
    shell_radius: float = 0.020
    samples: int = 8
    threat_owner_radius: float = 0.12
    threat_margin: float = 0.05
    weights: TargetWeights = field(default_factory=TargetWeights)

    @classmethod
    def from_table(cls, table: dict | None) -> "CombatConfig":
        table = table or {}
        if not isinstance(table, dict):
            raise ValueError("combat: [combat] must be a TOML table")
        samples = int(_number(table.get("samples", cls.samples),
                              cls.samples, "samples"))
        if not 2 <= samples <= 32:
            raise ValueError("combat: samples must be 2..32")
        weights = table.get("weights", {})
        if not isinstance(weights, dict):
            raise ValueError("combat: [combat.weights] must be a TOML table")
        return cls(
            max_range=_positive(table.get("max_range", cls.max_range),
                                cls.max_range, "max_range"),
            low_hp=_fraction(table.get("low_hp", cls.low_hp), cls.low_hp,
                             "low_hp"),
            close_range=_positive(table.get("close_range", cls.close_range),
                                  cls.close_range, "close_range"),
            retreat_hp=_fraction(table.get("retreat_hp", cls.retreat_hp),
                                 cls.retreat_hp, "retreat_hp"),
            super_range=_positive(table.get("super_range", cls.super_range),
                                  cls.super_range, "super_range"),
            super_min_chance=_fraction(
                table.get("super_min_chance", cls.super_min_chance),
                cls.super_min_chance, "super_min_chance"),
            lead_ms=_positive(table.get("lead_ms", cls.lead_ms),
                              cls.lead_ms, "lead_ms"),
            shell_radius=_positive(table.get("shell_radius", cls.shell_radius),
                                   cls.shell_radius, "shell_radius"),
            samples=samples,
            threat_owner_radius=_positive(
                table.get("threat_owner_radius", cls.threat_owner_radius),
                cls.threat_owner_radius, "threat_owner_radius"),
            threat_margin=_positive(
                table.get("threat_margin", cls.threat_margin),
                cls.threat_margin, "threat_margin"),
            weights=TargetWeights.from_table(weights),
        )


def load_combat_config(path: str | None = None) -> CombatConfig:
    """Read `[combat]`, or the defaults when the bundled file is absent."""
    explicit = path or os.environ.get("VANTA_COMBAT")
    target = explicit or asset_path(*DEFAULT_CONFIG_PATH)
    if not os.path.isfile(target):
        if explicit:
            raise FileNotFoundError("combat: no TOML at %r" % (target,))
        return CombatConfig()
    if tomllib is None:  # pragma: no cover - conditional dependency
        raise RuntimeError(
            "combat: Python 3.10 needs tomli to read %s" % target)
    try:
        with open(target, "rb") as handle:
            data = tomllib.load(handle)
    except (OSError, ValueError) as error:
        raise ValueError("combat: cannot read %s: %s"
                         % (target, error)) from error
    if not isinstance(data, dict):
        raise ValueError("combat: %s is not a TOML table" % target)
    return CombatConfig.from_table(data.get("combat", {}))


@dataclass(frozen=True)
class Target:
    """One enemy and the facts the ranking used."""

    index: int
    x: float
    y: float
    distance: float
    hp: float | None
    in_range: bool
    line_of_sight: bool
    threat: bool
    score: float
    reasons: tuple[str, ...]
    vx: float = 0.0
    vy: float = 0.0
    # Closest-approach time of the soonest shell this enemy has in flight;
    # None when the enemy has no shell on a path to the body.  It is a
    # tie-break, not a score term: two enemies with the same score are not
    # equally urgent when one shell lands in 0.1 s and the other in 0.4 s.
    threat_time: float | None = None


@dataclass(frozen=True)
class SuperDecision:
    """Whether to spend the super now, where to aim, and why."""

    fire: bool
    aim: tuple[float, float] | None
    chance: float
    reason: str


@dataclass(frozen=True)
class Decision:
    """One combat step: the joystick, the target and the super."""

    move: tuple[float, float]
    target: Target | None
    super: SuperDecision
    reasons: tuple[str, ...]
    dodge: bool


def _unit(dx: float, dy: float) -> tuple[float, float]:
    magnitude = math.hypot(dx, dy)
    if magnitude <= 1e-9:
        return (0.0, 0.0)
    return (dx / magnitude, dy / magnitude)


def _wall(item) -> tuple[float, float, float, float] | None:
    if hasattr(item, "x1") and hasattr(item, "x2"):
        return (float(item.x1), float(item.y1),
                float(item.x2), float(item.y2))
    try:
        x1, y1, x2, y2 = item
    except (TypeError, ValueError):
        return None
    return min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)


def _segment_clear(start, end, walls) -> bool:
    """True when no wall crosses the segment (Liang-Barsky clip).

    Sampling a fixed number of points missed walls thinner than the step: a
    16 px wall sat between two samples and a shot went through it.  The clip
    test is exact for any width.
    """
    if not walls:
        return True
    x0, y0 = start
    x1, y1 = end
    dx, dy = x1 - x0, y1 - y0
    for item in walls or ():
        wall = _wall(item)
        if wall is None:
            continue
        wx1, wy1, wx2, wy2 = wall
        t0, t1 = 0.0, 1.0
        clear = True
        for p, q in ((-dx, x0 - wx1), (dx, wx2 - x0),
                     (-dy, y0 - wy1), (dy, wy2 - y0)):
            if abs(p) < 1e-12:
                if q < 0.0:
                    clear = False
                    break
                continue
            ratio = q / p
            if p < 0.0:
                if ratio > t1:
                    clear = False
                    break
                t0 = max(t0, ratio)
            else:
                if ratio < t0:
                    clear = False
                    break
                t1 = min(t1, ratio)
        if clear and t0 < t1:
            # A graze at the first or last 2% is a body at an end, not a
            # wall between the two.
            if t1 > 0.02 and t0 < 0.98:
                return False
    return True


def _shot(item):
    """(x, y, vx, vy, radius) from a prediction, dict or tuple."""
    if hasattr(item, "x") and hasattr(item, "vx"):
        try:
            return (float(item.x), float(item.y), float(item.vx),
                    float(item.vy), float(getattr(item, "radius", 0.0) or 0.0))
        except (TypeError, ValueError):
            return None
    if isinstance(item, dict):
        try:
            return (float(item["x"]), float(item["y"]), float(item["vx"]),
                    float(item["vy"]), float(item.get("radius", 0.0) or 0.0))
        except (KeyError, TypeError, ValueError):
            return None
    try:
        return (float(item[0]), float(item[1]), float(item[2]),
                float(item[3]), float(item[4]) if len(item) > 4 else 0.0)
    except (TypeError, ValueError, IndexError):
        return None


def _enemy(item, index: int):
    """(x, y, hp, vx, vy) from a dict or tuple, or None if unusable."""
    if isinstance(item, dict):
        values = [item.get("x"), item.get("y"), item.get("hp"),
                  item.get("vx", 0.0), item.get("vy", 0.0)]
    else:
        try:
            values = list(item)
        except TypeError:
            return None
        while len(values) < 5:
            values.append(0.0 if len(values) >= 3 else None)
        values = values[:5]
        if len(values) == 3:
            values = [values[0], values[1], values[2], 0.0, 0.0]
        elif len(values) == 4:
            values = values + [0.0]
    try:
        x, y = float(values[0]), float(values[1])
        vx = float(values[3] or 0.0)
        vy = float(values[4] or 0.0)
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(value) for value in (x, y, vx, vy)):
        return None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        return None
    hp = values[2]
    if hp is None:
        hp_value = None
    else:
        try:
            hp_value = float(hp)
        except (TypeError, ValueError):
            hp_value = None
        else:
            if not math.isfinite(hp_value):
                hp_value = None
            else:
                if hp_value > 1.0:
                    hp_value /= 100.0
                hp_value = max(0.0, min(1.0, hp_value))
    return x, y, hp_value, vx, vy


def _threat_in_flight(origin, enemy, shots, config: CombatConfig) -> bool:
    """A shell that started near this enemy and passes near the body."""
    ex, ey = enemy[0], enemy[1]
    for item in shots or ():
        shot = _shot(item)
        if shot is None:
            continue
        sx, sy, vx, vy, radius = shot
        if math.hypot(sx - ex, sy - ey) > config.threat_owner_radius:
            continue
        speed2 = vx * vx + vy * vy
        if speed2 <= 1e-12:
            continue
        dx, dy = origin[0] - sx, origin[1] - sy
        t = (dx * vx + dy * vy) / speed2
        if t < 0.0:
            continue
        miss = math.hypot(dx - vx * t, dy - vy * t)
        if miss <= config.threat_margin + radius:
            return True
    return False


@lru_cache(maxsize=1)
def _default_combat_config() -> CombatConfig:
    """The TOML is read once per process, not once per combat frame."""
    return load_combat_config()


def _origin_pair(origin):
    try:
        x, y = float(origin[0]), float(origin[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def _threat_times(point, shots, config: CombatConfig) -> list[tuple[float, float]]:
    """(start x, start y, closest-approach time) for shells aimed at us.

    `dodge_threats` is the same filter the dodge uses, so a shell that makes
    the body step is also the shell that makes its owner urgent.  The body
    radius is the ownership margin, wide enough to include every shell
    `_threat_in_flight` counts for the boolean flag.
    """
    if not shots:
        return []
    try:
        from .dodge import dodge_threats
        threats = dodge_threats(
            point, shots, body_radius=config.threat_margin,
            horizon_ms=450.0, reaction_ms=0.0, clearance=0.0)
    except Exception:
        return []
    return [(threat.x, threat.y, threat.t) for threat in threats]


def rank_targets(origin, enemies, *, shots=(), walls=(),
                 config: CombatConfig | None = None) -> list[Target]:
    """Every usable enemy, best first, with the facts behind its score."""
    config = config or _default_combat_config()
    point = _origin_pair(origin)
    if point is None:
        return []
    ox, oy = point
    in_flight = _threat_times(point, shots, config)
    ranked = []
    for index, item in enumerate(enemies or []):
        enemy = _enemy(item, index)
        if enemy is None:
            continue
        x, y, hp, vx, vy = enemy
        distance = math.hypot(x - ox, y - oy)
        in_range = distance <= config.max_range
        line_of_sight = _segment_clear(point, (x, y), walls)
        threat = _threat_in_flight(point, enemy, shots, config)
        threat_time = None
        for sx, sy, when in in_flight:
            if math.hypot(sx - x, sy - y) > config.threat_owner_radius:
                continue
            if threat_time is None or when < threat_time:
                threat_time = when
        hp_term = 0.5 if hp is None else max(0.0, 1.0 - hp)
        range_term = 1.0 if in_range else 0.0
        distance_term = (max(0.0, 1.0 - distance / config.max_range)
                         if config.max_range > 0.0 else 0.0)
        los_term = 1.0 if line_of_sight else 0.0
        score = (config.weights.range * range_term
                 + config.weights.hp * hp_term
                 + config.weights.distance * distance_term
                 + config.weights.threat * (1.0 if threat else 0.0)
                 + config.weights.line_of_sight * los_term)
        reasons = ["in range" if in_range else "out of range"]
        if hp is not None and hp <= config.low_hp:
            reasons.append("low hp")
        if threat:
            reasons.append("threat in flight")
        if not line_of_sight:
            reasons.append("wall blocks")
        ranked.append(Target(
            index=index, x=x, y=y, distance=distance, hp=hp,
            in_range=in_range, line_of_sight=line_of_sight,
            threat=threat, score=round(score, 6),
            reasons=tuple(reasons), vx=vx, vy=vy,
            threat_time=(None if threat_time is None else round(threat_time, 6))))
    ranked.sort(key=lambda target: (
        -target.score,
        math.inf if target.threat_time is None else target.threat_time,
        target.distance, target.index))
    return ranked


# A brawler's body is wider than the shell.  The sample test counted only
# the shell radius, so a target drifting 0.045 across the line at the
# intercept scored 0.5 and held the super.  The default stays at 0.02: the
# 0.03 body also turned a hard 2.0 strafe into a fire (0.625), and that
# strafe must stay a hold.  Callers that know the brawler can pass more.
TARGET_RADIUS = 0.02


def super_shot(origin, target: Target | None, *, target_velocity=None,
               walls=(), config: CombatConfig | None = None,
               target_radius: float = TARGET_RADIUS) -> SuperDecision:
    """Fire the super only where the target is predicted to be and can be hit."""
    config = config or _default_combat_config()
    point = _origin_pair(origin)
    if point is None:
        return SuperDecision(False, None, 0.0, "no origin")
    if target is None:
        return SuperDecision(False, None, 0.0, "no target")
    if target.hp is not None and target.hp <= 0.0:
        return SuperDecision(False, None, 0.0, "target down")
    if target.distance > config.super_range:
        return SuperDecision(False, None, 0.0, "out of super range")
    if not _segment_clear(point, (target.x, target.y), walls):
        return SuperDecision(False, None, 0.0, "wall blocks the line")
    if target_velocity is None:
        vx, vy = target.vx, target.vy
    else:
        try:
            vx, vy = float(target_velocity[0]), float(target_velocity[1])
        except (TypeError, ValueError, IndexError):
            return SuperDecision(False, None, 0.0, "invalid velocity")
    lead_s = config.lead_ms / 1000.0
    aim = (target.x + vx * lead_s, target.y + vy * lead_s)
    # A target walking at the player can make the fixed lead land behind the
    # shooter; firing backwards is never right.  Aim at the body instead, so
    # the closing target is hit on its way in.
    if ((aim[0] - point[0]) * (target.x - point[0])
            + (aim[1] - point[1]) * (target.y - point[1])) <= 0.0:
        aim = (target.x, target.y)
    if not (0.0 <= aim[0] <= 1.0 and 0.0 <= aim[1] <= 1.0):
        return SuperDecision(False, None, 0.0, "aim outside the frame")
    reach = config.shell_radius + max(0.0, float(target_radius))
    # Sample the path the aim actually describes: when the fixed lead was
    # clamped to the body, the old target velocity would still sample a
    # point behind the shooter and score a sure hit as a miss.
    if lead_s > 1e-9:
        aim_vx = (aim[0] - target.x) / lead_s
        aim_vy = (aim[1] - target.y) / lead_s
    else:
        aim_vx, aim_vy = 0.0, 0.0
    hits = 0
    for index in range(1, config.samples + 1):
        fraction = index / config.samples
        sample = (target.x + aim_vx * lead_s * fraction,
                  target.y + aim_vy * lead_s * fraction)
        if _distance_to_segment(sample, point, aim) <= reach:
            hits += 1
    chance = hits / config.samples
    if chance + 1e-9 < config.super_min_chance:
        return SuperDecision(
            False, aim, chance,
            "hit chance %.2f < %.2f" % (chance, config.super_min_chance))
    return SuperDecision(
        True, aim, chance,
        "hit chance %.2f >= %.2f" % (chance, config.super_min_chance))


def _distance_to_segment(point, start, end) -> float:
    sx, sy = start
    ex, ey = end
    dx, dy = ex - sx, ey - sy
    length2 = dx * dx + dy * dy
    if length2 <= 1e-12:
        return math.hypot(point[0] - sx, point[1] - sy)
    t = ((point[0] - sx) * dx + (point[1] - sy) * dy) / length2
    t = max(0.0, min(1.0, t))
    return math.hypot(point[0] - (sx + dx * t), point[1] - (sy + dy * t))


@lru_cache(maxsize=1)
def _default_projectiles():
    return load_projectile_config()


def combat_decision(origin, enemies, shots, walls=(), *, hp: float = 1.0,
                    super_ready: bool = False,
                    config: CombatConfig | None = None) -> Decision:
    """One deterministic combat step: target, super and joystick."""
    config = config or _default_combat_config()
    point = _origin_pair(origin)
    if point is None:
        return Decision((0.0, 0.0), None,
                        SuperDecision(False, None, 0.0, "no origin"),
                        ("no origin",), False)
    targets = rank_targets(point, enemies, shots=shots, walls=walls,
                           config=config)
    target = targets[0] if targets else None
    super_decision = SuperDecision(False, None, 0.0, "super not ready")
    if super_ready:
        super_decision = super_shot(point, target, walls=walls, config=config)
    preferred = None
    if target is not None:
        preferred = _unit(target.x - point[0], target.y - point[1])
    projectile_config = _default_projectiles()
    direction = dodge_from_config(
        point, shots, walls, config=projectile_config.dodge,
        reaction_ms=projectile_config.tracker.reaction_ms,
        preferred=preferred)
    if direction is not None:
        safe = math.hypot(*direction) > 1e-9
        return Decision(
            direction, target, super_decision,
            ("dodge: clear step" if safe else "dodge: no safe step",),
            True)
    try:
        health = float(hp)
    except (TypeError, ValueError):
        health = 1.0
    if not math.isfinite(health):
        health = 1.0
    if target is None:
        return Decision((0.0, 0.0), None, super_decision,
                        ("no target",), False)
    toward = _unit(target.x - point[0], target.y - point[1])
    if health <= config.retreat_hp and target.distance <= config.close_range:
        move = (-toward[0], -toward[1])
        return Decision(move, target, super_decision,
                        ("retreat: low hp and close target",), False)
    if target.in_range:
        return Decision(toward, target, super_decision,
                        ("approach: target in range",), False)
    return Decision(toward, target, super_decision,
                    ("chase: target out of range",), False)
