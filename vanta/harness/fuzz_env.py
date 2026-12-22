"""Throw thousands of random match states at the bundled playstyle and report breakage.

The playstyle runs inside Pyla with empty __builtins__ and a fixed set of engine
helpers. A single uncaught exception costs the whole frame (the engine reads
movement = None and releases the joystick), so every input shape the game can
produce has to survive.

This fuzzer generates realistic-but-hostile states: 0-3 enemies, 0-2 teammates,
walls, missing ball, declining or raising helpers, brawlers with and without
hold_attack, charge supers, wall-ignoring attacks, both unit systems.

    python fuzz_env.py [iterations]

A failure prints its seed; reproduce it with:

    python fuzz_env.py 1 --seed 12345
"""
import argparse
import json
import math
import os
import random
import sys
import traceback

from ..core.sandbox import (
    FrameBudgetExceeded,
    check_source_detail,
    compile_source,
    run_with_budget,
)
from . import bundled_playstyle, bundled_playstyles, check_env, roster_path

HERE = os.path.dirname(os.path.abspath(__file__))


def load_brawlers():
    """VANTA's roster kits: the same fields the playstyle reads."""
    try:
        with open(roster_path(), encoding="utf-8") as fh:
            kits = json.load(fh).get("kits") or {}
        if kits:
            return kits
    except Exception:
        pass
    # Minimal fallback: enough variety to exercise every archetype branch.
    return {
        "bull": {"safe_range": 210.0, "attack_range": 341.0, "super_type": "charge",
                 "super_range": 704, "speed": 800, "hold_attack": 0,
                 "ignore_walls_for_attacks": False, "ignore_walls_for_supers": True},
        "amber": {"safe_range": 300.0, "attack_range": 420.0, "super_type": "damage",
                  "super_range": 700, "speed": 720, "hold_attack": 1,
                  "ignore_walls_for_attacks": False, "ignore_walls_for_supers": False},
        "8bit": {"safe_range": 250.0, "attack_range": 400.0, "super_type": "spawnable",
                 "super_range": 0, "speed": 600, "hold_attack": 0,
                 "ignore_walls_for_attacks": False, "ignore_walls_for_supers": False},
        "piper": {"safe_range": 400.0, "attack_range": 600.0, "super_type": "escape",
                  "super_range": 900, "speed": 700, "hold_attack": 0,
                  "ignore_walls_for_attacks": False, "ignore_walls_for_supers": True},
        "jacky": {"safe_range": 180.0, "attack_range": 213.0, "super_type": "damage",
                  "super_range": 400, "speed": 770, "hold_attack": 0,
                  "ignore_walls_for_attacks": True, "ignore_walls_for_supers": False},
        "mortis": {"safe_range": 150.0, "attack_range": 170.0, "super_type": "dash",
                   "super_range": 300, "speed": 820, "hold_attack": 0,
                   "ignore_walls_for_attacks": False, "ignore_walls_for_supers": True},
    }


def pick_brawlers(info, rng, count=8):
    keys = sorted(info.keys())
    with_hold = [k for k in keys if (info[k].get("hold_attack") or 0) > 0]
    charge = [k for k in keys if info[k].get("super_type") == "charge"]
    spawn = [k for k in keys if info[k].get("super_type") == "spawnable"]
    walls = [k for k in keys if info[k].get("ignore_walls_for_attacks")]
    chosen = set(rng.sample(keys, min(count, len(keys))))
    for pool in (with_hold, charge, spawn, walls):
        if pool:
            chosen.add(rng.choice(pool))
    chosen.add("bull")
    return sorted(chosen)


def rand_box(rng, w=1280.0, h=720.0):
    size = rng.uniform(28.0, 90.0)
    x = rng.uniform(0.0, w - size)
    y = rng.uniform(0.0, h - size)
    return [round(x, 1), round(y, 1), round(x + size, 1), round(y + size, 1)]


def jitter(rng, box, max_shift):
    """Move a box by up to max_shift px, staying on screen."""
    dx = rng.uniform(-max_shift, max_shift)
    dy = rng.uniform(-max_shift, max_shift)
    x1 = min(max(0.0, box[0] + dx), 1180.0)
    y1 = min(max(0.0, box[1] + dy), 620.0)
    w = box[2] - box[0]
    h = box[3] - box[1]
    return [x1, y1, x1 + w, y1 + h]


def build(seed, info, brawler_pool):
    rng = random.Random(seed)
    brawler = rng.choice(brawler_pool)
    info_b = info.get(brawler) or {}

    ctx, calls = check_env.base_context("no_enemies_no_ball")
    ctx["brawler"] = brawler
    ctx["current_brawler"] = brawler
    ctx["brawlers_info"] = {brawler: info_b}

    player = rand_box(rng)
    ctx["player_data"] = player

    enemies = [rand_box(rng) for _ in range(rng.choice([0, 0, 1, 1, 2, 2, 3]))]
    mates = [rand_box(rng) for _ in range(rng.choice([0, 1, 1, 2]))]
    ctx["enemy_data"] = enemies
    ctx["teammate_data"] = mates
    ctx["walls"] = [rand_box(rng, 400.0, 300.0) for _ in range(rng.choice([0, 0, 2, 4, 6]))]
    ctx["bushes"] = [rand_box(rng) for _ in range(rng.choice([0, 2, 4]))]

    # Engine-reported ranges: tiles on 1.1, pixels on older builds.
    px_build = rng.random() < 0.3
    # A freshly released brawler, or a helper that fails, can leave the range
    # list empty or None. The playstyle has defaults for that case; unpacking
    # the dead answer skipped those defaults and lost the whole frame.
    dead_ranges = rng.random()
    if dead_ranges < 0.1:
        ctx["get_brawler_range"] = lambda name: None
    elif dead_ranges < 0.2:
        ctx["get_brawler_range"] = lambda name: []
    elif px_build:
        ctx["get_brawler_range"] = lambda name, _i=info_b: [
            float(_i.get("safe_range") or 200.0),
            float(_i.get("attack_range") or 340.0),
            float(_i.get("super_range") or 500.0),
        ]
        ctx["tiles_between"] = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
    else:
        ctx["get_brawler_range"] = lambda name, _i=info_b: [
            float(_i.get("safe_range") or 200.0) / 60.0,
            float(_i.get("attack_range") or 340.0) / 60.0,
            float(_i.get("super_range") or 500.0) / 60.0,
        ]

    # Ball scenarios: none, free, carried by a mate, carried by an enemy, held.
    mode = rng.choice(["none", "free", "free", "free", "mate", "enemy", "held"])
    if mode == "none":
        ctx["find_ball"] = lambda: None
        ctx["ball_kick_point"] = lambda: None
    elif mode == "free":
        ball = (rng.uniform(100.0, 1180.0), rng.uniform(80.0, 640.0))
        ctx["find_ball"] = lambda _b=ball: _b
        ctx["ball_kick_point"] = lambda: None
    elif mode == "mate":
        if mates:
            mb = rng.choice(mates)
            ball = ((mb[0] + mb[2]) / 2.0, (mb[1] + mb[3]) / 2.0)
        else:
            ball = (640.0, 360.0)
        ctx["find_ball"] = lambda _b=ball: _b
        ctx["ball_kick_point"] = lambda: None
    elif mode == "enemy":
        if enemies:
            eb = rng.choice(enemies)
            ball = ((eb[0] + eb[2]) / 2.0, (eb[1] + eb[3]) / 2.0)
        else:
            ball = (640.0, 360.0)
        ctx["find_ball"] = lambda _b=ball: _b
        ctx["ball_kick_point"] = lambda: None
    else:
        pcx = (player[0] + player[2]) / 2.0
        pcy = (player[1] + player[3]) / 2.0
        ctx["find_ball"] = lambda _p=(pcx, pcy + 20.0): _p
        ctx["ball_kick_point"] = lambda _p=(pcx, pcy - 200.0): _p

    # Abilities and map: present, absent, or raising.
    ctx["is_super_ready"] = rng.random() < 0.5
    ctx["is_gadget_ready"] = rng.random() < 0.5
    ctx["is_hypercharge_ready"] = rng.random() < 0.2
    map_mode = rng.choice(["none", "dict", "list", "raise"])
    if map_mode == "dict":
        ctx["map_position"] = lambda: {"col": rng.randint(0, 20), "row": rng.randint(0, 30),
                                       "map_size": [21, 33]}
    elif map_mode == "list":
        ctx["map_position"] = lambda: [rng.choice([None, 7]), rng.choice([None, 12]), None]
    elif map_mode == "raise":
        def _boom():
            raise RuntimeError("map unavailable")
        ctx["map_position"] = _boom
    else:
        ctx["map_position"] = lambda: None

    # Helpers that sometimes decline to answer, like a real detection drop.
    if rng.random() < 0.2:
        ctx["move_towards"] = lambda *a, **k: None
    if rng.random() < 0.2:
        ctx["screen_to_joystick"] = lambda *a, **k: None
    if rng.random() < 0.2:
        ctx["find_closest_teammate"] = lambda *a, **k: (None, None)
    if rng.random() < 0.15:
        ctx["is_path_blocked"] = lambda *a, **k: True
    if rng.random() < 0.10:
        # The wall helper can fail before it answers: the frame must still move.
        def _walls_boom(*a, **k):
            raise RuntimeError("wall read failed")
        ctx["is_path_blocked"] = _walls_boom
    if rng.random() < 0.10:
        def _hold_boom(*a, **k):
            raise RuntimeError("hold helper failed")
        ctx["must_brawler_hold_attack"] = _hold_boom
    if rng.random() < 0.10:
        # Same rule for the teammate read: a raise is a missing answer.
        def _mate_boom(*a, **k):
            raise RuntimeError("teammate read failed")
        ctx["find_closest_teammate"] = _mate_boom
    if rng.random() < 0.15:
        ctx["is_in_brawlball_goal"] = lambda *a, **k: "player"
    if rng.random() < 0.10:
        # Helpers that answer with the wrong shape instead of declining.
        ctx["move_towards"] = lambda *a, **k: [0.0, -75.0]
    if rng.random() < 0.10:
        ctx["find_ball"] = lambda: (float("nan"), float("nan"))
    if rng.random() < 0.10:
        ctx["map_center_point"] = lambda: None
    if rng.random() < 0.10:
        # A brawler whose info is missing the numbers the playstyle expects.
        ctx["brawlers_info"] = {ctx["brawler"]: {}}

    return ctx, calls, mode, px_build


def playstyle_title(path, header_name=None):
    """Short name shown above one fuzz run."""
    if header_name:
        return str(header_name)
    return os.path.splitext(os.path.basename(path))[0]


def load_playstyle_code(path):
    """Read a .pyla file and compile its body, skipping the JSON header line."""
    try:
        with open(path, encoding="utf-8") as fh:
            header_line = fh.readline()
            body = fh.read()
    except OSError as exc:
        raise ValueError("cannot read %s: %s" % (path, exc)) from exc
    try:
        header = json.loads(header_line)
        name = header.get("name") if isinstance(header, dict) else None
    except Exception:
        name = None
    safe, why, line = check_source_detail(body, path)
    if not safe:
        if why.startswith("syntax error"):
            raise ValueError("cannot read %s: %s" % (path, why))
        raise ValueError("unsafe playstyle %s: line %d: %s"
                         % (path, line + 1, why))
    try:
        code = compile_source(body, os.path.basename(path))
    except SyntaxError as exc:
        raise ValueError("cannot read %s: %s" % (path, exc)) from exc
    return code, name


def fuzz_one(path, iterations, seed_base, info):
    """Run every seed against one playstyle. Returns a result dict."""
    try:
        code, header_name = load_playstyle_code(path)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "failures": {}}
    rng = random.Random(seed_base)
    pool = pick_brawlers(info, rng, 8)
    failures = {}
    still = total = 0
    for i in range(iterations):
        seed = seed_base + i
        persistent = {}
        for frame in range(3):
            total += 1
            ctx, calls, mode, px_build = build(seed + frame, info, pool)
            ctx["persistent_data"] = persistent
            g = dict(check_env.SAFE_GLOBALS)
            g.update(ctx)
            g["__builtins__"] = {}
            try:
                run_with_budget(code, g)
            except FrameBudgetExceeded as exc:
                key = "FrameBudgetExceeded: %s" % exc
                failures.setdefault(key, (seed, mode, px_build, ctx["brawler"]))
                break
            except Exception:
                key = traceback.format_exc().strip().splitlines()[-1]
                failures.setdefault(key, (seed, mode, px_build, ctx["brawler"]))
                break
            mv = g.get("movement")
            ok = check_env.valid_move(mv)
            if not ok:
                failures.setdefault("invalid movement: %r" % (mv,), (seed, mode, px_build, ctx["brawler"]))
            elif abs(mv[0]) < 1.0 and abs(mv[1]) < 1.0:
                still += 1
    return {
        "ok": not failures,
        "name": playstyle_title(path, header_name),
        "path": path,
        "failures": failures,
        "total": total,
        "still": still,
        "moving": total - still,
        "brawlers": len(pool),
    }


def print_one(result, iterations, label="BALL HAWK"):
    print("%s / fuzz" % label.upper())
    if result.get("error"):
        print(result["error"])
        print("-" * 72)
        print("RESULT: FAIL / not a playable file")
        return
    total = result["total"]
    moving = result["moving"]
    still = result["still"]
    print("%-12s %d" % ("iterations", iterations))
    print("%-12s %d" % ("frames", total))
    print("%-12s %d" % ("brawlers", result["brawlers"]))
    print("-" * 72)
    print("%-12s %d (%d%%)  %s" % ("moving", moving, round(100.0 * moving / max(1, total)),
                                    "#" * round(28.0 * moving / max(1, total))))
    print("%-12s %d (%d%%)  %s" % ("still", still, round(100.0 * still / max(1, total)),
                                    "#" * round(28.0 * still / max(1, total))))
    print("-" * 72)
    failures = result["failures"]
    if not failures:
        print("RESULT: PASS / %d frames, no exceptions and no invalid movements" % total)
        return
    print("RESULT: FAIL / %d unique" % len(failures))
    for msg, where in failures.items():
        seed, mode, px_build, brawler = where
        print("  %-60s seed=%d ball=%s px=%s brawler=%s" % (msg[:60], seed, mode, px_build, brawler))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Throw random match states at a playstyle and report breakage.",
    )
    parser.add_argument(
        "iterations",
        nargs="?",
        type=int,
        default=400,
        help="Number of random seeds to run (default: 400).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=1000,
        help="First seed (default: 1000).",
    )
    parser.add_argument(
        "--playstyle",
        metavar="PATH",
        default=None,
        help="Playstyle file to fuzz; defaults to the bundled pyla_ball_hawk.pyla.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Fuzz every bundled .pyla file and print one summary line per file.",
    )
    args = parser.parse_args(argv)
    if args.iterations < 1:
        parser.error("iterations must be at least 1")
    if args.playstyle and args.all:
        parser.error("choose --playstyle or --all, not both")
    iterations = args.iterations
    seed_base = args.seed
    info = load_brawlers()

    if args.all:
        paths = bundled_playstyles()
        if not paths:
            print("no bundled playstyles found", file=sys.stderr)
            return 2
        results = []
        for path in paths:
            result = fuzz_one(path, iterations, seed_base, info)
            results.append(result)
            print_one(result, iterations, label=os.path.basename(path))
            print("")
        failed = [r for r in results if not r["ok"]]
        print("SUMMARY: %d files, %d passed, %d failed" % (len(results), len(results) - len(failed), len(failed)))
        for result in results:
            mark = "PASS" if result["ok"] else "FAIL"
            print("  %-4s %s" % (mark, os.path.basename(result.get("path", "?"))))
        return 0 if not failed else 1

    path = args.playstyle or bundled_playstyle()
    if not os.path.isfile(path):
        print("cannot read %s: file not found" % path, file=sys.stderr)
        return 2
    result = fuzz_one(path, iterations, seed_base, info)
    if result.get("error"):
        print(result["error"], file=sys.stderr)
        return 2
    label = "BALL HAWK" if args.playstyle is None else os.path.splitext(os.path.basename(path))[0]
    print_one(result, iterations, label=label)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
