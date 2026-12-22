"""Measure the universal playstyle's shot on saved frames, with the motive.

One command, no device and no window:

    .venv/Scripts/python.exe scripts/fire_bench.py \
        --folders captures/match,captures/match11,captures/states

Each PNG goes through the real pipeline (`build_bot`, `SceneDetector`,
`HudReader`, `ShadowDevice`), so the answer is the bot's own: the playstyle's
attack callback is wrapped, the frame is stepped once with the match stage
open, and the motive is the first condition the shot fails:

    not_evaluable     no player, or no world to read
    no_enemy_visible  no red bar on the frame either
    enemy_not_detected  a red bar is on the frame, but no body reached the
                      world (the mode's scoreboard can also trip the wide
                      pass, so this count is an upper bound)
    out_of_range      a target exists and is beyond the brawler's range
    wall_on_line      in range, but the shot's line crosses a wall
    no_ammo           the magazine is empty
    reloading         the file's own rule (`ammo < 0.5`) holds the shot
    policy            every condition passes and the file still did not fire

A shot is reported as `shot` even when a condition also fails, so the table
shows a disagreement instead of hiding it.  The physical fallback tap is asked
through `vanta.core.live.fight_plan`, the same function the live route sends,
and its own reasons are printed below the main table.

The stage is held open on purpose: the bench asks what the playstyle file would
do on this frame, not whether the live route would route the frame to it.  The
label table is where that difference shows: a shot counted under
`brawler_select` is a shot the stage gate stops in a live run.

No numbers live inside a reason string: distance, range and ammo are sibling
fields and one JSONL row per frame goes to `logs/fire-bench.jsonl`.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import math
import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from vanta.core.fullauto import Screen  # noqa: E402
from vanta.core.hud import match_signals  # noqa: E402
from vanta.core.live import (  # noqa: E402
    Layout,
    ShadowDevice,
    build_bot,
    fight_plan,
    objective_for,
)
from vanta.core.pipeline_bench import StaticSource  # noqa: E402
from vanta.core.scene import SceneDetector  # noqa: E402
from vanta.core.screenvision import Bar, find_enemy_bars  # noqa: E402

REASONS = ("not_evaluable", "no_enemy_visible", "enemy_not_detected",
           "out_of_range", "wall_on_line", "no_ammo", "reloading", "policy")
# `universal.pyla` refuses every shot while its own `_reloading()` is true,
# and that helper reads `ammo < 0.5`.  With three pips, one loaded pip is
# 0.333, so the last shot of the magazine is never used.  The bench names that
# rule instead of hiding it under `policy`; the playstyle is not changed here.
RELOADING_BELOW = 0.5
FIGHT_REASONS = ("not_match", "stale_frame", "not_armed", "cadence",
                 "no_device", "enemy_scan", "no_enemy", "super", "attack")
DEFAULT_FOLDERS = "captures/match,captures/match11,captures/states"


class _Clock:
    """The game clock the brain reads: a fixed, monotonic value per frame."""

    def __init__(self, t: float = 0.0):
        self.t = float(t)

    def __call__(self) -> float:
        return self.t


class _FreshGate:
    """A gate that already saw the frame it is asked about."""

    def fresh(self) -> bool:
        return True


def shot_reasons(*, player: bool, in_range: int, enemy_count: int,
                 hittable: bool, ammo: float | None, shot: bool,
                 frame_bars: int = 0) -> tuple[str, list[str]]:
    """The first condition a shot fails, plus every condition it fails.

    The ladder is fixed: a frame with no player is not judged, a frame with no
    enemy cannot judge range, and range comes before the wall because a shot
    out of range would not reach the wall.  `ammo=None` means the reader had
    no reading, which is not an empty magazine.
    """
    if not player:
        return "not_evaluable", ["no_player"]
    fails: list[str] = []
    if enemy_count <= 0:
        # `find_enemy_bars` is the wide red pass: it sees a body the stricter
        # bar detector dropped, and it also sees a mode's red scoreboard.  The
        # two cases are different leads, so they get different names.
        fails.append("enemy_not_detected" if frame_bars else "no_enemy_visible")
    elif in_range <= 0:
        fails.append("out_of_range")
    elif not hittable:
        fails.append("wall_on_line")
    # The magazine is its own condition, so the full list keeps both a wall
    # and an empty gun when a frame has them.
    if ammo is not None and enemy_count > 0 and in_range > 0:
        if ammo <= 0:
            fails.append("no_ammo")
        elif ammo < RELOADING_BELOW:
            fails.append("reloading")
    if shot:
        return "shot", fails
    if fails:
        return fails[0], fails
    return "policy", fails


def _detector(width: int, height: int, mode: str) -> SceneDetector:
    return SceneDetector(width, height, objective=objective_for(mode))


def bench_frame(path: str, *, song, layout: Layout, brawler: str,
                mode: str, detectors: dict) -> dict:
    """One saved frame through the real brain, as a JSON-serializable row."""
    frame = cv2.imread(path)
    if frame is None:
        return {"file": path, "error": "unreadable"}
    height, width = frame.shape[:2]
    detector = detectors.get((width, height))
    if detector is None:
        detector = detectors[(width, height)] = _detector(width, height, mode)
    else:
        # A saved frame is its own sample: the previous file's bars and
        # cached layout must not change this frame's reading.
        detector.detector.reset()
        detector.reader.reset()
    device = ShadowDevice(layout, width, height)
    clock = _Clock(0.0)
    bot = build_bot(song, StaticSource(frame), detector, layout, width, height,
                    brawler=brawler, mode=mode, device=device, humanize=True,
                    humanize_seed=0, clock=clock, enforce_viewport=False)
    # The bench asks what the file would do on this frame; the stage machine
    # is not the subject and would need a sequence to reach MATCH.
    bot.live_match = True
    # The live route hands the brain the body under the proof's own bar,
    # because `BarDetector`'s stripe scan misses some 720p frames.  A bench
    # that skipped that would call a live frame "no player" and blame the
    # playstyle for a wiring step it never got.
    signals = match_signals(frame, width, height)
    bot.live_player_body = (Bar(rect=signals["bar"], ally=True).body
                            if signals["bar"] is not None else None)
    calls = {"attack": 0, "super": 0}
    for kind in calls:
        original = bot.actions.get(kind)
        if original is None:
            continue

        def wrap(original=original, kind=kind):
            def record(*args, **kwargs):
                calls[kind] += 1
                return original(*args, **kwargs)
            return record

        bot.actions[kind] = wrap()
    taps_before = device.actions
    bot.step(now=clock.t, frame=frame)
    globals_ = bot.api.globals()
    world = bot.last_world
    player = bool(world is not None and world.player_pos is not None)
    enemies = list(world.enemies) if world is not None else []
    ammo = globals_.get("ammo")
    range_tiles = None
    range_px = None
    nearest_px = None
    in_range = 0
    hittable = False
    if world is not None and player and enemies:
        try:
            range_tiles = float(globals_["get_brawler_range"](brawler)[1])
        except Exception:
            range_tiles = None
        if range_tiles is not None:
            range_px = range_tiles * world.tile_px
            distances = [math.hypot(enemy.center[0] - world.player_pos[0],
                                    enemy.center[1] - world.player_pos[1])
                         for enemy in enemies]
            nearest_px = min(distances)
            close = [enemy for enemy, distance in zip(enemies, distances,
                                                      strict=True)
                     if distance <= range_px]
            in_range = len(close)
            for enemy in close:
                try:
                    if globals_["is_enemy_hittable"](
                            world.player_pos, enemy.center, world.walls,
                            "attack"):
                        hittable = True
                        break
                except Exception:
                    pass
    shot = calls["attack"] > 0
    bars = find_enemy_bars(frame)
    primary, fails = shot_reasons(player=player, in_range=in_range,
                                  enemy_count=len(enemies), hittable=hittable,
                                  ammo=ammo, shot=shot, frame_bars=len(bars))
    target = bars[0].rect.center if bars else None
    plan = fight_plan(armed=True, node=Screen.MATCH, gate=_FreshGate(),
                      now=clock.t, last_at=-1.0,
                      super_ready=bool(bot.actions.get("super_ready")),
                      enemy_count=len(bars), player=(world.player_pos
                                                     if world is not None else None),
                      target=target,
                      width=(world.width if world is not None else 0),
                      layout=layout)
    tile_px = world.tile_px if world is not None else 0.0
    return {
        "file": os.path.relpath(path, ROOT).replace("\\", "/"),
        "width": width, "height": height,
        "player": player, "enemies": len(enemies),
        "in_range": in_range,
        "hittable": hittable,
        "distance_tiles": (round(nearest_px / tile_px, 3)
                           if nearest_px is not None and tile_px else None),
        "range_tiles": (round(range_tiles, 3)
                        if range_tiles is not None else None),
        "distance_px": (round(nearest_px, 1)
                        if nearest_px is not None else None),
        "range_px": round(range_px, 1) if range_px is not None else None,
        "ammo": ammo, "hp": globals_.get("player_hp"),
        "proof_bar": signals["bar"] is not None,
        "play_shot": shot, "play_super": calls["super"] > 0,
        "primary_reason": primary, "reasons": fails,
        "device_command": device.last_command,
        "device_actions": device.actions - taps_before,
        "fight_tap": plan["action"], "fight_reason": plan["reason"],
        "fight_enemies": len(bars),
    }


LABELS = {"match", "lobby", "result", "offer", "brawler_select",
          "matchmaking", "loading", "countdown", "disconnect",
          "exit_dialog", "unknown"}


def _label(path: str) -> str:
    """The saved state label in the file name, or `no label`."""
    stem = os.path.splitext(os.path.basename(path))[0]
    tail = stem.rsplit("-", 1)[-1]
    return tail if tail in LABELS else "no label"


def _folders(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _files(folders: list[str], stride: int, limit: int | None) -> list[tuple[str, str]]:
    out = []
    for folder in folders:
        paths = sorted(glob.glob(os.path.join(ROOT, folder, "*.png")))[::stride]
        if limit:
            paths = paths[:limit]
        out.extend((folder, path) for path in paths)
    return out


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return round(ordered[middle], 2)
    return round((ordered[middle - 1] + ordered[middle]) / 2.0, 2)


def _bucket() -> dict:
    return {"frames": 0, "shot": 0, "super": 0,
            **{name: 0 for name in REASONS},
            "distance": [], "range": []}


def _tally(bucket: dict, row: dict) -> None:
    bucket["frames"] += 1
    if row.get("error"):
        bucket["not_evaluable"] += 1
        return
    # A shot is always the primary reason when it happens, so the shot column
    # is that counter and each frame adds exactly one of them.
    bucket["super"] += int(row["play_super"])
    bucket[row["primary_reason"]] += 1
    if row["primary_reason"] == "out_of_range":
        if row["distance_px"] is not None:
            bucket["distance"].append(row["distance_px"])
        if row["range_tiles"] is not None:
            bucket["range"].append(row["range_tiles"])


def _close(table: dict) -> None:
    for bucket in table.values():
        bucket["distance_p50_px"] = _median(bucket.pop("distance"))
        bucket["range_p50_tiles"] = _median(bucket.pop("range"))


def summarise(rows: list[dict]) -> dict:
    """Counters per folder and per saved label; one primary reason each."""
    table: dict[str, dict] = {}
    labels: dict[str, dict] = {}
    for row in rows:
        _tally(table.setdefault(row["folder"], _bucket()), row)
        _tally(labels.setdefault(row.get("label", "no label"), _bucket()), row)
    _close(table)
    _close(labels)
    total = _bucket()
    for bucket in table.values():
        for key in ("frames", "shot", "super", *REASONS):
            total[key] += bucket[key]
    total.pop("distance")
    total.pop("range")
    return {"folders": table, "labels": labels, "total": total}


def _print_group(title: str, table: dict) -> None:
    if not table:
        return
    width = max([len(name) for name in table] + [5])
    head = ("%-*s %6s %5s %5s " % (width, title, "frames", "shot", "super")
            + " ".join("%13s" % name for name in REASONS))
    print(head)
    print("-" * len(head))
    for name, bucket in table.items():
        print("%-*s %6d %5d %5d " % (width, name, bucket["frames"],
                                     bucket["shot"], bucket["super"])
              + " ".join("%13d" % bucket[item] for item in REASONS))


def _print_table(summary: dict, fight: collections.Counter) -> None:
    _print_group("folder", summary["folders"])
    total = summary["total"]
    print("\ntotal %d frames: shot %d, super %d" %
          (total["frames"], total["shot"], total["super"]))
    labels = dict(sorted(summary["labels"].items(),
                         key=lambda item: -item[1]["frames"]))
    print()
    _print_group("label", labels)
    out = [bucket for bucket in summary["folders"].values()
           if bucket["distance_p50_px"] is not None]
    if out:
        distances = [bucket["distance_p50_px"] for bucket in out]
        ranges = [bucket["range_p50_tiles"] for bucket in out]
        print("\nout_of_range: p50 distance %.1f px against a p50 range of %s tiles"
              % (sorted(distances)[len(distances) // 2],
                 sorted(ranges)[len(ranges) // 2]))
    print("fight tap (armed and on MATCH by construction): "
          + ", ".join("%s %d" % (name, fight.get(name, 0))
                      for name in FIGHT_REASONS))
    print("the stage is held open: a shot under a menu label is one the live "
          "stage blocks.  `enemy_not_detected` counts a red bar the world "
          "did not turn into a body; the mode's scoreboard can trip that pass")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folders", default=DEFAULT_FOLDERS)
    parser.add_argument("--out", default="logs/fire-bench.json")
    parser.add_argument("--jsonl", default="logs/fire-bench.jsonl")
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--brawler", default="bull")
    parser.add_argument("--mode", default="brawl_ball")
    parser.add_argument("--layout", default=None)
    args = parser.parse_args(argv)
    from vanta.core.sandbox import load

    song = load(os.path.join(ROOT, "playstyles", "universal.pyla"))
    layout = Layout.load(args.layout)
    detectors: dict = {}
    rows = []
    for folder, path in _files(_folders(args.folders), max(1, args.stride),
                               args.limit):
        try:
            row = bench_frame(path, song=song, layout=layout,
                              brawler=args.brawler, mode=args.mode,
                              detectors=detectors)
        except Exception as error:      # a broken frame is a row, not a stop
            row = {"file": path, "error": "%s: %s" % (type(error).__name__, error)}
        row["folder"] = folder
        row["label"] = _label(path)
        rows.append(row)
        if len(rows) % 200 == 0:
            print("read %d frames" % len(rows), file=sys.stderr, flush=True)
    summary = summarise(rows)
    fight = collections.Counter(row.get("fight_reason", "none")
                                for row in rows if not row.get("error"))
    print("fire bench · %d frames · %s · source %s"
          % (len(rows), args.mode, "saved png"))
    _print_table(summary, fight)
    os.makedirs(os.path.dirname(os.path.join(ROOT, args.out)) or ".", exist_ok=True)
    with open(os.path.join(ROOT, args.out), "w", encoding="utf-8") as handle:
        json.dump({"summary": summary, "fight": dict(fight),
                   "frames": len(rows), "brawler": args.brawler,
                   "mode": args.mode}, handle, indent=2, sort_keys=True)
    with open(os.path.join(ROOT, args.jsonl), "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    print("wrote %s and %s" % (args.out, args.jsonl))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
