"""Seeded match bench: the same brain, many runs, one number per mode.

It drives the real pipeline (sim HUD -> HudReader -> Bot -> playstyle) and
stops when the simulation says the match is over. No emulator, no model and
no ADB: a run costs about 10-30 s of CPU for up to three and a half minutes
of game. The bot's clock is the simulated one, so a seed plays the same on a
fast machine and on a slow one.

The numbers are a regression signal, not a promise: the sim's combat is a
model with flight time, standoffs and a leash, so a change that helps here
still has to survive the real game.

The sandbox's walls are solid for the body as well as for the shells, with the
radius the planner blocks a walk with. Before that they were solid only for
line of sight: the body walked into the wall above the Heist safe, the safe
was un-hittable from inside it, and Heist read 33-67% of the objectives. Now
it finished 29 of 29 Heist runs, one on each seed from 1-3, 11-13, 21-23 and
31-50; the other modes keep their numbers.
"""
from __future__ import annotations

import json
import math
import os
import random
import statistics
from dataclasses import dataclass

from . import brawlers
from .api import _intercept
from .geometry import line_of_sight
from .sandbox import load
from .session import build
from .sim import ENEMY_RATE, ENEMY_SWAY, HEIST_SAFE_HP, SimDetector

# The four modes every run reports, plus the one the user is about to play.
# Showdown is survival: it has no objective to complete in the sandbox, so it
# is measured on request instead of turning every default bench into a 0% row.
BENCH_MODES = ("brawl_ball", "gem_grab", "heist", "hot_zone")
BENCH_EXTRA = ("showdown_solo",)


@dataclass
class MatchResult:
    mode: str
    seed: int
    won: bool
    seconds: float
    goals: int
    gems: int
    safe_hp: float | None
    zone: float
    kills: int
    deaths: int
    damage: float
    shots: int = 0
    hits: int = 0
    dealt: float = 0.0
    finished: bool = False
    map_id: str = ""
    map_name: str = ""


def _vary(sim: SimDetector, seed: int) -> None:
    """Small repeatable differences, so one lucky run is not the metric."""
    if getattr(sim, "field", None) is not None:
        # Real maps spawn both teams where the map says. Moving them for a
        # seed put a brawler inside a wall on half of the pool, which is not
        # variety, it is a broken spawn.
        return
    rng = random.Random(seed)
    for base in sim.enemy_base:
        base[0] += rng.uniform(-30.0, 30.0)
        base[1] += rng.uniform(-30.0, 30.0)
    for i, enemy in enumerate(sim.enemies):
        enemy[0], enemy[1] = sim.enemy_base[i]
    if sim.kind in ("ball", "score"):
        sim.ball = [sim.ball[0] + rng.uniform(-50.0, 50.0),
                    sim.ball[1] + rng.uniform(-50.0, 50.0)]
    if sim.kind == "gems":
        sim.gems = [[g[0] + rng.uniform(-12.0, 12.0),
                     g[1] + rng.uniform(-12.0, 12.0)] for g in sim.gems]
    # The spawn is the same for every mode, so even Heist and Hot Zone get a
    # different route per seed.
    sim.player = [sim.player[0] + rng.uniform(-40.0, 40.0),
                  sim.player[1] + rng.uniform(-30.0, 30.0)]


def run_match(mode_id: str, playstyle_path: str, seed: int = 0,
              brawler: str = "bull", max_seconds: float | None = None,
              lead: bool = True, ally: bool = True,
              map_id: str | None = None, learning=None,
              train: bool = False) -> MatchResult:
    sim = SimDetector(mode_id, map_id=map_id)
    if train and sim.field is not None:
        # A training match puts the first two enemies in clear sight of the
        # spawn. The real spawn is the other side of a 31-tile map, so a
        # ten-second session measured nothing but a walk; this is still the
        # real geometry, only the encounter starts now.
        base = sim.player
        spots = []
        for angle in (0.0, 0.7, -0.7, 1.4, -1.4, 2.1, -2.1, 3.14):
            # Inside the sandbox's 210 px shot reach: a practice target at
            # 330 px is a walk, and the shell dies short of it.
            px = base[0] + math.cos(angle) * 170.0
            py = base[1] + math.sin(angle) * 170.0
            spot = sim.field.open_point((px, py))
            if (line_of_sight(base, spot, sim.walls, 2.0)
                    and 120.0 < math.hypot(spot[0] - base[0],
                                            spot[1] - base[1]) < 200.0):
                spots.append(spot)
            if len(spots) == 2:
                break
        if len(spots) < 2:
            # A spawn can be boxed in by walls on every ray; walk the open
            # cells and take the first two that are in clear sight, so the
            # practice starts with a fight on every map, not on most.
            cells = sorted(sim.field.walkable_cells(),
                           key=lambda cell: math.hypot(
                               sim.field.cell_center(*cell)[0] - base[0],
                               sim.field.cell_center(*cell)[1] - base[1]))
            for cell in cells:
                spot = sim.field.cell_center(*cell)
                gap = math.hypot(spot[0] - base[0], spot[1] - base[1])
                if (gap > 200.0 or gap < 120.0
                        or not line_of_sight(base, spot, sim.walls, 2.0)):
                    continue
                if spot not in spots:
                    spots.append(spot)
                if len(spots) == 2:
                    break
        if len(spots) < 2:
            # A spawn can be inside a pocket with no line out at all. The
            # practice still starts on the map: two enemies stand just
            # outside the pocket, where the first frame can see them.
            for angle in (0.0, 1.57, 3.14, -1.57, 0.8, -0.8):
                spot = sim.field.open_point((base[0] + math.cos(angle) * 70.0,
                                               base[1] + math.sin(angle) * 70.0))
                if spot not in spots:
                    spots.append(spot)
                if len(spots) == 2:
                    break
        for i, spot in enumerate(spots):
            sim.enemy_base[i] = list(spot)
            sim.enemies[i] = list(spot)
            sim.enemy_hp[i] = 1.0
            sim.enemy_dead[i] = 0.0
    _vary(sim, seed)
    if not ally:
        # The ally never respawns: the same seed, the same bot, one body.
        # Without this a win says nothing about the bot's own contribution.
        sim.mate_dead = 1e9
        sim.mate_hp = 0.0
    frames = 0
    # The queue must run on game time, not wall time: otherwise a slower CPU
    # fires fewer attacks and the same seed plays differently.
    song, sim, bot = build(mode_id, playstyle_path, detector=sim, brawler=brawler,
                           map_id=map_id,
                           clock=lambda: frames / 60.0)
    last_actions = last_supers = 0
    limit = sim.duration if max_seconds is None else max_seconds
    while not sim.finished and sim.t < limit:
        movement = bot.step(now=frames / 60.0)
        attacked = bot.stats.actions > last_actions
        last_actions = bot.stats.actions
        super_used = bot.stats.supers > last_supers
        last_supers = bot.stats.supers
        # `lead=False` throws the brain's aim point away and lets the sim aim
        # at the body, the baseline the lead has to beat.
        sim.advance(movement, attacked, super_used, bot.last_aim if lead else None)
        frames += 1
    if learning is not None:
        learning.record(mode_id, brawler, sim.goals, min(sim.t, sim.duration),
                        bot.stats.frames, bot.stats.actions,
                        finished=sim.finished, won=sim.won,
                        playstyle=os.path.basename(playstyle_path or ""))
    field = getattr(sim, "field", None)
    return MatchResult(mode_id, seed, sim.won, min(sim.t, sim.duration),
                       sim.goals, sim.collected, sim.safe_hp,
                       sim.zone_pct, sim.kills, sim.deaths, sim.damage_taken,
                       sim.shots_fired, sim.shots_hit, sim.damage_dealt,
                       finished=sim.finished,
                       map_id=field.id if field is not None else "",
                       map_name=field.name if field is not None else "")


AIM_GAPS = (90.0, 130.0, 170.0)   # px: inside Bull's ~205 px reach


def duel(gap: float, lead: bool, shots: int = 40) -> tuple[int, int]:
    """Fire real projectiles at a crossing enemy `gap` px away.

    The lead is the same calculation the playstyle gets through
    `calculate_intercept_point`, with the target's measured velocity; the
    body case aims where the enemy is at the trigger. The match bench rarely
    sees an enemy in range, so this is where the aim is actually scored.
    """
    sim = SimDetector("gem_grab")
    sim.player = [300.0, 600.0]
    sim.enemy_base = [[300.0 + gap, 560.0]]
    sim.enemies = [list(sim.enemy_base[0])]
    sim.enemy_hp = [1.0]
    sim.enemy_dead = [0.0]
    sim.enemy_chase = False      # the target crosses, it does not close in
    sim.enemy_cool = [1e9]
    fired = 0
    hits = 0
    for _ in range(shots):
        sim.enemy_hp[0] = 1.0          # every shot faces a live enemy
        sim.enemy_dead[0] = 0.0
        target = tuple(sim.enemies[0])
        vy = ENEMY_SWAY * ENEMY_RATE * math.cos(ENEMY_RATE * sim.t)
        aim = (_intercept(tuple(sim.player), target, (0.0, vy), sim.shot_speed)
               if lead else target)
        before = sim.shots_hit
        sim.advance((0.0, 0.0), attacked=True, aim=aim)
        fired += 1
        for _ in range(70):
            sim.advance((0.0, 0.0))
            sim.hp = 1.0                # aim is the question, not survival
            if not sim.shots:
                break
        hits += sim.shots_hit - before
    return fired, hits


def run_aim_bench(shots: int = 40) -> int:
    print("%d shots per row at an enemy crossing at ~%.0f px/s; no walls, no "
          "playstyle" % (shots, ENEMY_SWAY * ENEMY_RATE))
    print("%6s %6s %8s %8s" % ("px", "shots", "lead", "body"))
    for gap in AIM_GAPS:
        fired, lead_hits = duel(gap, True, shots)
        _fired, body_hits = duel(gap, False, shots)
        print("%6.0f %6d %7.0f%% %7.0f%%" % (
            gap, fired, 100.0 * lead_hits / fired, 100.0 * body_hits / fired))
    return 0


def _progress(result: MatchResult) -> float:
    """How far the objective got, even on a loss: 0..1."""
    if result.mode == "heist":
        return 1.0 - (result.safe_hp or 0.0) / HEIST_SAFE_HP
    if result.mode == "hot_zone":
        return result.zone
    if result.mode == "gem_grab":
        return min(1.0, result.gems / 10.0)
    return min(1.0, result.goals / 2.0)


def _bench_row(mode_id: str, runs: list) -> dict:
    done = [r for r in runs if r.won]
    times = sorted(r.seconds for r in done)
    shots = sum(r.shots for r in runs)
    hits = sum(r.hits for r in runs)
    return {
        "mode": mode_id,
        "runs": len(runs),
        "done": len(done),
        "done_pct": 100.0 * len(done) / len(runs) if runs else 0.0,
        "min_s": times[0] if times else None,
        "median_s": statistics.median(times) if times else None,
        "max_s": times[-1] if times else None,
        "deaths": statistics.mean(r.deaths for r in runs) if runs else 0.0,
        "dealt": statistics.mean(r.dealt for r in runs) if runs else 0.0,
        "taken": statistics.mean(r.damage for r in runs) if runs else 0.0,
        "kills": statistics.mean(r.kills for r in runs) if runs else 0.0,
        "hit_pct": 100.0 * hits / shots if shots else 0.0,
        "obj_pct": (100.0 * statistics.mean(_progress(r) for r in runs)
                    if runs else 0.0),
    }


def run_bench(playstyle_path: str, modes=BENCH_MODES, matches: int = 5,
              seed: int = 1, lead: bool = True, ally: bool = True,
              brawler: str = "bull", json_output: bool = False) -> int:
    """The same bench on any brawler, not only Bull: a playstyle that reads
    `speed`, range or `super_type` from the kit has to keep working when that
    kit is not the one it was written against."""
    known = BENCH_MODES + BENCH_EXTRA
    unknown = [mode for mode in modes if mode not in known]
    if unknown:
        print("unknown mode: %s (choose from %s)" %
              (", ".join(unknown), ", ".join(known)))
        return 2
    if not brawlers.known(brawler):
        print("unknown brawler: %s (choose from %s)" %
              (brawler, ", ".join(sorted(brawlers.BY_ID)[:8]) + ", ..."))
        return 2
    song = load(playstyle_path)
    rows = []
    for mode_id in modes:
        runs = [run_match(mode_id, playstyle_path, seed=seed + i, lead=lead,
                          ally=ally, brawler=brawler)
                for i in range(max(1, matches))]
        rows.append(_bench_row(mode_id, runs))
    if json_output:
        print(json.dumps({
            "schema": 1,
            "playstyle": song.name,
            "brawler": brawler,
            "seed": seed,
            "matches": max(1, matches),
            "lead": lead,
            "ally": ally,
            "modes": rows,
        }, indent=2))
        return 0
    print("playstyle: %s" % song.name)
    print("brawler: %s" % brawler)
    print("seeds %d-%d" % (seed, seed + max(1, matches) - 1))
    print("done = objective completed before the bell; obj = progress at the end")
    print("brawl_ball is a smoke test: the ball resets at the centre")
    print("aim: %s" % ("the brain's lead point" if lead else "the enemy body (no lead)"))
    print("ally: %s" % ("one teammate, as in the game" if ally
                        else "solo (no teammate: this is the bot's own work)"))
    print("%-10s %4s %5s %5s %7s %7s %7s %6s %6s %6s %5s %5s %5s" %
          ("mode", "runs", "done", "done%", "min s", "med s", "max s",
           "deaths", "dealt", "taken", "kills", "hit%", "obj"))
    for row in rows:
        if row["min_s"] is not None:
            time_cols = ("%7.1f" % row["min_s"],
                         "%7.1f" % row["median_s"],
                         "%7.1f" % row["max_s"])
        else:
            time_cols = ("      -", "      -", "      -")
        # One argument per column: the row used to pass the three time cells
        # as a single string, which left the format two arguments short and
        # crashed on the first mode.
        print("%-10s %4d %5d %4.0f%% %s %s %s %6.1f %6.2f %6.2f %5.1f %5.0f%% %5.0f%%" %
              (row["mode"], row["runs"], row["done"], row["done_pct"],
               time_cols[0], time_cols[1], time_cols[2],
               row["deaths"], row["dealt"], row["taken"], row["kills"],
               row["hit_pct"], row["obj_pct"]))
    return 0
