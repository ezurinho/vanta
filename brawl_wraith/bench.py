"""Seeded match bench: the same brain, many runs, one number per mode.

It drives the real pipeline (sim HUD -> HudReader -> Bot -> playstyle) and
stops when the simulation says the match is over. No emulator, no model and
no ADB: every run costs about a minute of CPU for three minutes of game.

The numbers are a regression signal, not a promise: the sim's combat is a
proximity model, so a change that helps here still has to survive the real
game.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass

from .hud import HudReader
from .loop import Bot
from .sandbox import load
from .sim import HEIST_SAFE_HP, SimDetector, SimHud
from .stage import StageManager

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}
ARENA = {"enemy_goal": (540, 0, 740, 46), "own_goal": (540, 674, 740, 720),
         "enemy_goal_center": (640.0, 23.0)}
BENCH_MODES = ("brawl_ball", "gem_grab", "heist", "hot_zone")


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


def _vary(sim: SimDetector, seed: int) -> None:
    """Small repeatable differences, so one lucky run is not the metric."""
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


def run_match(mode_id: str, playstyle_path: str, seed: int = 0,
              brawler: str = "bull", max_seconds: float | None = None) -> MatchResult:
    song = load(playstyle_path)
    sim = SimDetector(mode_id)
    _vary(sim, seed)
    bot = Bot(song, SimHud(sim), sim, device=None,
              brawlers_info={brawler: dict(BULL)}, humanize=False, mode=mode_id,
              stage=StageManager(lobby_after=30), hud_reader=HudReader(),
              arena=dict(ARENA))
    last_actions = last_supers = 0
    limit = sim.duration if max_seconds is None else max_seconds
    frames = 0
    while not sim.finished and sim.t < limit:
        movement = bot.step(now=frames / 60.0)
        attacked = bot.stats.actions > last_actions
        last_actions = bot.stats.actions
        super_used = bot.stats.supers > last_supers
        last_supers = bot.stats.supers
        sim.advance(movement, attacked, super_used)
        frames += 1
    return MatchResult(mode_id, seed, sim.won, min(sim.t, sim.duration),
                       sim.goals, sim.collected, sim.safe_hp,
                       sim.zone_pct, sim.kills, sim.deaths, sim.damage_taken)


def _progress(result: MatchResult) -> float:
    """How far the objective got, even on a loss: 0..1."""
    if result.mode == "heist":
        return 1.0 - (result.safe_hp or 0.0) / HEIST_SAFE_HP
    if result.mode == "hot_zone":
        return result.zone
    if result.mode == "gem_grab":
        return min(1.0, result.gems / 10.0)
    return min(1.0, result.goals / 2.0)


def run_bench(playstyle_path: str, modes=BENCH_MODES, matches: int = 5,
              seed: int = 1) -> int:
    name = load(playstyle_path).name
    print("playstyle: %s" % name)
    print("%-10s %5s %5s %9s %8s %8s %7s %6s" %
          ("mode", "runs", "wins", "median s", "deaths", "damage", "kills", "obj"))
    for mode_id in modes:
        runs = [run_match(mode_id, playstyle_path, seed=seed + i)
                for i in range(max(1, matches))]
        wins = [r for r in runs if r.won]
        median = statistics.median(r.seconds for r in wins) if wins else float("nan")
        print("%-10s %5d %5d %9.1f %8.1f %8.2f %7.1f %5.0f%%" %
              (mode_id, len(runs), len(wins), median,
               statistics.mean(r.deaths for r in runs),
               statistics.mean(r.damage for r in runs),
               statistics.mean(r.kills for r in runs),
               100.0 * statistics.mean(_progress(r) for r in runs)))
    return 0
