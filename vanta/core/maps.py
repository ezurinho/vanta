"""What a good player knows about the map before the first shot.

The bot reads a frame; a human reads the mode and the map. That difference is
visible in the way this project used to play: it walked at the objective from
wherever it stood, which is exactly the straight line every enemy aims at, and
it backed away from pressure without knowing which way is home.

This module is the missing half: the three lanes every symmetrical map is
built on, the defensive anchor on this side of the objective, and what each
mode's win condition actually rewards. It is data plus geometry, no pixels, so
the sandbox and the tests exercise it directly.

The notes follow the public mode rules (a gem every 7 s, ten gems held for a
15 s countdown, and so on) and the lane discipline the guides are unanimous
about: lanes protect the middle, they are not a series of 1v1s.
"""
from __future__ import annotations

import math

from .modes import MODES

LANES = ("left", "center", "right")

# The ball is at the body's feet within this many tiles: `holds_ball` and
# `hold_point` must agree, or the bot kicks from across the map.
CARRY_TILES = 1.2

# id -> (win condition, what the lane is for, the mistake to avoid)
PLAYBOOK = {
    "gem_grab": (
        "Hold ten gems through a 15 s countdown.",
        "The two bushes either side of the mine are the ground that decides it: "
        "own them and the enemy has to walk into your fire to collect.",
        "Pushing alone with a full pocket. A carrier that dies drops every gem "
        "on the floor in front of the enemy team.",
    ),
    "brawl_ball": (
        "Two goals, or the lead when the clock ends; overtime drops the walls.",
        "Wide lanes are for carrying the ball; the middle is where the keeper "
        "and the wall play happen.",
        "Kicking the ball away every second instead of dribbling into space.",
    ),
    "heist": (
        "Break the enemy safe before they break yours. It is immune for 3 s "
        "every 25% of its health, so burst beats chip damage.",
        "One lane pressures the safe, the other two stop the counter-push.",
        "Walking to the safe and never shooting it: the mode is on a clock.",
    ),
    "hot_zone": (
        "Fill the zone: 60 s of presence captures it, or the higher percentage "
        "wins at the bell.",
        "The zone itself is the ground: standing on it is worth more than a "
        "trade on its edge.",
        "Leaving the circle to chase a kill that was already running away.",
    ),
    "bounty": (
        "20 stars: kills are points, dying hands yours over.",
        "Lanes are for the star carriers; the middle is the trader's ground.",
        "Dying with a star count that took three kills to build.",
    ),
    "knockout": (
        "Wipe the enemy team, no respawns.",
        "Every lane is a life: a 1v1 lost opens the whole side of the map.",
        "Trading a life for damage when the enemy keeps theirs.",
    ),
    "wipeout": (
        "More kills than the enemy when the clock ends.",
        "Lanes are for farming damage without dying; the middle is the brawl.",
        "Feeding kills to a brawler that outranges you.",
    ),
    "basket_brawl": (
        "Score in the enemy basket.",
        "The middle is the only way in; the lanes are for the pass.",
        "Shooting from range when the basket is two steps away.",
    ),
    "showdown_solo": (
        "Survive; the gas closes the map.",
        "Bushes are the map: the sides are where the ambush lives.",
        "Fighting in the open while the gas is already behind you.",
    ),
}


def lane_of(x: float, width: float) -> int:
    """0 left, 1 centre, 2 right, on thirds of the field."""
    if not width or width <= 0:
        return 1
    share = max(0.0, min(1.0, float(x) / float(width)))
    if share < 1.0 / 3.0:
        return 0
    if share > 2.0 / 3.0:
        return 2
    return 1


def lane_name(index: int) -> str:
    return LANES[index] if 0 <= index < len(LANES) else "center"


def lane_anchor(index: int, y: float, width: float) -> tuple[float, float]:
    """A point in the middle of a lane at the given depth."""
    share = (0.5 / 3.0, 0.5, 1.0 - 0.5 / 3.0)[index if 0 <= index < 3 else 1]
    return (width * share, y)


def own_side(objective, me, height: float) -> bool:
    """Is the objective on this body's half of the field?

    Every symmetrical map spawns the two teams on opposite edges, so the half
    the body is on is its own. The bot needs it to tell "defend" from "attack"
    without a map id.
    """
    if objective is None or me is None or not height:
        return True
    mid = height / 2.0
    return (me[1] < mid) == (objective[1] < mid)


def hold_point(objective, me, tile_px: float, tiles: float = 3.0):
    """Where to stand to *hold* the objective rather than sit on it.

    Three tiles on this side of it: close enough to contest, far enough that a
    body on the point is not the first thing every shell reaches. On the
    enemy half there is nothing to hold, so the objective itself is the point.
    An objective at the body's feet is not held, it is already had: holding
    there would walk a ball carrier into the ball it carries (and a `score`
    mode's ball is the same shape), so the answer is None.
    """
    if objective is None or me is None or not tile_px:
        return objective
    if math.hypot(objective[0] - me[0], objective[1] - me[1]) <= CARRY_TILES * tile_px:
        return None
    gap = objective[1] - me[1]
    if abs(gap) < 1e-6:
        return objective
    direction = 1.0 if gap > 0 else -1.0
    reach = min(abs(gap), tiles * tile_px)
    return (objective[0], objective[1] - direction * reach)


def retreat_anchor(me, objective, tile_px: float, tiles: float = 4.0):
    """The fallback a low body walks to: back towards its own edge.

    Not the spawn corner: the guides are explicit that backing into the spawn
    traps a body with fewer walls. It is a short step home, on this side of
    the objective.
    """
    if me is None or not tile_px:
        return objective
    away = 1.0
    if objective is not None:
        away = 1.0 if me[1] >= objective[1] else -1.0
    return (me[0], me[1] + away * tiles * tile_px)


def playbook(mode_id: str) -> dict:
    """The notes for a mode, with a safe answer for anything unknown."""
    win, lanes, mistake = PLAYBOOK.get(mode_id, (
        "Play the objective the mode layer describes.",
        "Lanes protect the middle; they are not a series of 1v1s.",
        "Chasing a kill that is already running away.",
    ))
    name = mode_id
    try:
        entry = MODES.get(mode_id)
    except AttributeError:
        entry = None
    if entry is not None:
        name = getattr(entry, "name", mode_id)
    return {"mode": mode_id, "name": name, "win": win, "lanes": lanes,
            "mistake": mistake}


def covered_step(origin, target, tile_px: float, walls=(), steps: int = 4):
    """A waypoint towards `target` that keeps a wall between it and the enemy.

    Used when the straight line is under fire: the body still advances, but it
    advances along cover instead of down the middle of the lane.
    """
    if origin is None or target is None or not tile_px:
        return target
    best = target
    best_score = None
    for index in range(steps + 1):
        share = index / float(steps)
        point = (origin[0] + (target[0] - origin[0]) * share,
                 origin[1] + (target[1] - origin[1]) * share)
        blocked = any(_contains(wall, point) for wall in walls or ())
        score = (1000.0 if blocked else 0.0) + abs(share - 1.0)
        if best_score is None or score < best_score:
            best, best_score = point, score
    return best


def _contains(wall, point) -> bool:
    try:
        return wall.contains(point)
    except AttributeError:
        return False
