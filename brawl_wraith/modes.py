"""Game modes and their objective.

The paid client ships one brain per mode (a Brawl Ball file and three Showdown
files). That does not scale: there are dozens of modes and they keep adding
more. Here a mode is *data*: what you win with, and how much the brain should
care about the objective, the fight, defending and surviving. One brain reads
that data and plays every mode.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .world import World


@dataclass(frozen=True)
class Mode:
    id: str
    name: str
    team: str
    objective: str          # ball | gems | safe | zone | stars | survive | score | boss
    win: str
    # How much each drive matters, 0..1. The brain multiplies its decisions by
    # these instead of hard-coding one game.
    weights: dict = field(default_factory=dict)

    @property
    def is_team_mode(self) -> bool:
        return self.team not in ("solo", "duo")


def _w(objective=1.0, fight=0.6, defend=0.4, survive=0.3):
    return {"objective": objective, "fight": fight, "defend": defend, "survive": survive}


# Every mode the game currently rotates. Rules from Supercell's own mode list:
# the win condition is what the brain has to optimise, not the kills.
MODES = {
    "gem_grab": Mode("gem_grab", "Gem Grab", "3v3", "gems",
                     "Hold 10 gems through the countdown; dying drops them",
                     _w(objective=1.0, fight=0.7, defend=0.6, survive=0.7)),
    "gem_grab_5v5": Mode("gem_grab_5v5", "Gem Grab 5v5", "5v5", "gems",
                         "Two mines, hold 20 gems", _w(1.0, 0.7, 0.6, 0.7)),
    "brawl_ball": Mode("brawl_ball", "Brawl Ball", "3v3", "ball",
                       "Score two goals; overtime breaks walls",
                       _w(objective=1.0, fight=0.55, defend=0.5, survive=0.35)),
    "heist": Mode("heist", "Heist", "3v3", "safe",
                  "Destroy the enemy safe, or out-damage it before time",
                  _w(objective=0.9, fight=0.6, defend=0.8, survive=0.4)),
    "bounty": Mode("bounty", "Bounty", "3v3", "stars",
                   "Most stars at the end; streaks are worth more, so not dying matters",
                   _w(objective=0.2, fight=0.8, defend=0.2, survive=1.0)),
    "knockout": Mode("knockout", "Knockout", "3v3", "stars",
                     "Wipe the enemy team, no respawns; a single death loses the round",
                     _w(objective=0.2, fight=0.7, defend=0.3, survive=1.0)),
    "hot_zone": Mode("hot_zone", "Hot Zone", "3v3", "zone",
                     "Hold the zone until the percentage fills",
                     _w(objective=1.0, fight=0.7, defend=0.7, survive=0.6)),
    "wipeout": Mode("wipeout", "Wipeout", "3v3", "stars",
                    "Reach the kill target first", _w(0.2, 1.0, 0.2, 0.6)),
    "showdown_solo": Mode("showdown_solo", "Solo Showdown", "solo", "survive",
                          "Be the last one alive; cubes and poison decide it",
                          _w(objective=0.7, fight=0.45, defend=0.0, survive=1.0)),
    "showdown_duo": Mode("showdown_duo", "Duo Showdown", "duo", "survive",
                         "Last team alive", _w(0.7, 0.5, 0.0, 1.0)),
    "showdown_trio": Mode("showdown_trio", "Trio Showdown", "3v3", "survive",
                          "Last team alive", _w(0.7, 0.55, 0.0, 1.0)),
    "duels": Mode("duels", "Duels", "solo", "stars",
                  "Best of three 1v1s", _w(0.2, 0.8, 0.2, 1.0)),
    "basket_brawl": Mode("basket_brawl", "Basket Brawl", "3v3", "score",
                         "Shoot the ball into the basket: 2 close, 3 from behind the line",
                         _w(objective=1.0, fight=0.5, defend=0.4, survive=0.3)),
    "volley_brawl": Mode("volley_brawl", "Volley Brawl", "3v3", "score",
                         "Put the ball over the net; no walking into the other half",
                         _w(objective=1.0, fight=0.4, defend=0.4, survive=0.3)),
    "hold_the_trophy": Mode("hold_the_trophy", "Hold the Trophy", "3v3", "score",
                            "Carry the trophy longer than the enemy",
                            _w(objective=1.0, fight=0.6, defend=0.5, survive=0.5)),
    "spirit_wars": Mode("spirit_wars", "Spirit Wars", "3v3", "boss",
                        "Destroy the enemy base", _w(1.0, 0.5, 0.6, 0.4)),
    "robo_rumble": Mode("robo_rumble", "Robo Rumble", "3v3", "survive",
                        "Survive the waves and defend the safe", _w(0.6, 0.8, 0.8, 1.0)),
    "boss_fight": Mode("boss_fight", "Boss Fight", "3v3", "boss",
                       "Kill the boss before the timer", _w(1.0, 0.7, 0.0, 0.6)),
    "big_game": Mode("big_game", "Big Game", "5v1", "boss",
                     "Five players hunt one boss", _w(1.0, 0.6, 0.0, 0.7)),
    "takedown": Mode("takedown", "Takedown", "solo", "stars",
                     "Deal the most damage to the boss", _w(0.8, 0.5, 0.0, 0.8)),
}

DEFAULT_MODE = "brawl_ball"


def get(mode_id: str) -> Mode:
    return MODES.get((mode_id or "").lower(), MODES[DEFAULT_MODE])


def detect_from_id(mode_id: str) -> Mode:
    """Map the game's own mode identifiers to ours."""
    key = (mode_id or "").lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "gemgrab": "gem_grab", "brawlball": "brawl_ball", "hotzone": "hot_zone",
        "solo_showdown": "showdown_solo", "duo_showdown": "showdown_duo",
        "trio_showdown": "showdown_trio", "basketbrawl": "basket_brawl",
        "volleybrawl": "volley_brawl", "holdthetrophy": "hold_the_trophy",
        "roborumble": "robo_rumble", "bossfight": "boss_fight",
        "biggame": "big_game", "spiritwars": "spirit_wars",
    }
    return MODES.get(aliases.get(key, key), MODES[DEFAULT_MODE])


class ObjectiveTracker:
    """Where the brain should go, given a mode and a frame.

    Returns (point, urgency). Urgency 0..1 tells the brain how much this
    matters right now: a free ball at the feet is 1.0, a ball the enemy holds
    across the map is low.
    """

    def __init__(self, mode: Mode):
        self.mode = mode

    def target(self, world: World, actions: dict | None = None) -> tuple[tuple[float, float] | None, float]:
        actions = actions or {}
        point = self._score_point(world, actions)
        if point is None:
            point = (world.width * 0.5, world.height * 0.35)
        urgency = self._urgency(world, point)
        return point, urgency

    # ---------- per objective ----------
    def _score_point(self, world: World, actions):
        kind = self.mode.objective
        if kind == "ball":
            return world.ball or actions.get("enemy_goal_center")
        if kind == "gems":
            gems = getattr(world, "gems", None) or []
            if gems:
                return min(gems, key=lambda g: _dist(world.player_pos, g.center)).center
            return (world.width * 0.5, world.height * 0.5)
        if kind == "safe":
            # The camera keeps your team at the bottom, so the enemy safe is the
            # one nearer the top. The engine can override it with
            # enemy_safe_center when it knows better.
            if actions.get("enemy_safe_center"):
                return actions["enemy_safe_center"]
            if world.safes:
                return min(world.safes, key=lambda b: b.center[1]).center
            return None
        if kind == "zone":
            return _nearest(world, world.zones) or (world.width * 0.5, world.height * 0.5)
        if kind == "stars":
            enemies = world.enemies
            if enemies:
                return min(enemies, key=lambda e: _dist(world.player_pos, e.center)).center
            return (world.width * 0.5, world.height * 0.5)
        if kind == "score":
            return world.ball or actions.get("enemy_goal_center")
        if kind == "survive":
            return _safe_spot(world)
        if kind == "boss":
            return actions.get("boss_center") or _nearest(world, world.enemies)
        return None

    def _urgency(self, world: World, point) -> float:
        if world.player_pos is None or point is None:
            return 0.0
        gap = world.to_tiles(_dist(world.player_pos, point))
        # Close objectives matter more, but never below 0.25: the brain should
        # always drift towards the thing that wins the game.
        return max(0.25, min(1.0, 1.0 - gap / 30.0))


def _dist(a, b) -> float:
    if a is None or b is None:
        return 1e9
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _nearest(world: World, boxes):
    if not boxes:
        return None
    best = min(boxes, key=lambda b: _dist(world.player_pos, b.center))
    return best.center


def _farthest(world: World, boxes):
    if not boxes:
        return None
    worst = max(boxes, key=lambda b: _dist(world.player_pos, b.center))
    return worst.center


def _safe_spot(world: World):
    """Showdown survival: away from the nearest enemy, towards open space."""
    if world.player_pos is None:
        return (world.width * 0.5, world.height * 0.5)
    if not world.enemies:
        return (world.width * 0.5, world.height * 0.5)
    enemy = min(world.enemies, key=lambda e: _dist(world.player_pos, e.center)).center
    dx = world.player_pos[0] - enemy[0]
    dy = world.player_pos[1] - enemy[1]
    mag = math.hypot(dx, dy) or 1.0
    step = world.tile_px * 6.0
    return (world.player_pos[0] + dx / mag * step, world.player_pos[1] + dy / mag * step)
