"""Saved combat frames through the real projectile and dodge pipeline.

This is the measurement head for the fight: the rule detector reads the
player, enemies and walls, the HSV fallback reads the shells, and the real
`ProjectileTracker`, `dodge_threats` and `dodge_from_config` produce the
numbers. Nothing captures, opens a window or sends input.

    python -m vanta.core.combatframes --frames captures/match --json

A caller may pass `decide(state)` for the target/super brain; the harness
calls it once per frame and counts the supers it proposes.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .classical import ClassicalProjectileDetector
from .combat import combat_decision, load_combat_config
from .combat_report import CombatReportConfig, CombatReporter
from .dodge import dodge_threats
from .hud import HudReader
from .live import build_detector
from .projectiles import ProjectileTracker, load_config
from .shadowfarm import load_frames
from .stage import Stage
from .vision import PROJECTILE, build_world


def _unit(dx: float, dy: float):
    length = (dx * dx + dy * dy) ** 0.5
    if length <= 1e-9:
        return None
    return (dx / length, dy / length)


def _normalized_box(box, width: int, height: int) -> dict:
    return {
        "x": box.center[0] / width,
        "y": box.center[1] / height,
        "w": box.width / width,
        "h": box.height / height,
    }


def frame_state(frame, *, detector=None, projectile_detector=None,
                now: float = 0.0, hud=True) -> dict:
    """One frame's normalized combat state.

    The model detector owns bodies and walls; `ClassicalProjectileDetector`
    owns the shells, because `build_detector` alone does not emit them. A
    read that the HUD cannot make stays `None`; nothing is guessed.
    """
    height, width = int(frame.shape[0]), int(frame.shape[1])
    detector = detector or build_detector(width, height,
                                          on_skip=lambda *_: None)
    world = build_world(detector.detect(frame), width, height)
    origin = None
    if world.player is not None:
        origin = (world.player.center[0] / width,
                  world.player.center[1] / height)
    enemies = []
    hp_list = []
    hp = ammo = super_charge = time_left = None
    if hud and world.player is not None:
        reader = hud if isinstance(hud, HudReader) else HudReader()
        try:
            reading = reader.read(frame, world.player, width, height,
                                  enemies=world.enemies, stage=Stage.MATCH)
        except Exception:
            reading = None
        if reading is not None:
            hp = reading.hp
            ammo = reading.ammo
            super_charge = reading.super_charge
            time_left = reading.time_left
            hp_list = list(reading.enemy_hp or [])
    for index, box in enumerate(world.enemies):
        row = _normalized_box(box, width, height)
        row["hp"] = hp_list[index] if index < len(hp_list) else None
        enemies.append(row)
    walls = []
    for box in world.walls:
        walls.append((box.x1 / width, box.y1 / height,
                      box.x2 / width, box.y2 / height))
    projectile_detector = (projectile_detector
                           or ClassicalProjectileDetector(
                               load_config().classical))
    shots = []
    for detection in projectile_detector.detect(frame, now=now) or []:
        if detection.cls != PROJECTILE:
            continue
        box = detection.box
        shots.append({
            "x": box.center[0] / width,
            "y": box.center[1] / height,
            "radius": max(box.width, box.height) * 0.5 / min(width, height),
        })
    return {
        "width": width,
        "height": height,
        "origin": origin,
        "enemies": enemies,
        "shots": shots,
        "walls": walls,
        "hp": hp,
        "ammo": ammo,
        "super_charge": super_charge,
        "time_left": time_left,
        "now": float(now),
    }


def measure(folder: str, *, fps: float = 2.0, limit: int | None = None,
            decide=None, out: str | None = None,
            verbose: bool = False) -> dict:
    """Run the saved frames through tracker, dodge and report counts."""
    if fps <= 0.0:
        raise ValueError("combatframes: fps must be greater than zero")
    report: dict = {}
    frames = load_frames(folder, limit=limit, report=report)
    summary: dict = {
        "folder": os.path.abspath(folder),
        "fps": float(fps),
        "frames": 0,
        "skipped": list(report.get("skipped") or []),
        "detections": 0,
        "frames_with_shells": 0,
        "tracks": 0,
        "predicted": 0,
        "shots_now": 0,
        "threats": 0,
        "dodges_clear": 0,
        "dodges_blocked": 0,
        "dodges_late": 0,
        "no_decision": 0,
        "decisions": 0,
        "hook_calls": 0,
        "hook_supers": 0,
        "supers_proposed": 0,
        "supers_ready": 0,
        "targets_seen": 0,
        "errors": [],
    }
    if not frames:
        summary["reason"] = report.get("reason") or "no PNG frames"
        if out:
            _write(out, summary)
        return summary
    config = load_config()
    combat_config = load_combat_config()
    reporter = CombatReporter(CombatReportConfig(
        super_min_chance=combat_config.super_min_chance))
    targets = set()
    projector = ClassicalProjectileDetector(config.classical)
    reader = HudReader()
    tracker = ProjectileTracker(config.tracker)
    detectors: dict = {}
    for index, (name, frame) in enumerate(frames):
        now = index / float(fps)
        try:
            height, width = int(frame.shape[0]), int(frame.shape[1])
            detector = detectors.get((width, height))
            if detector is None:
                detector = build_detector(width, height,
                                          on_skip=lambda *_: None)
                detectors[(width, height)] = detector
            state = frame_state(frame, detector=detector,
                                projectile_detector=projector, now=now,
                                hud=reader)
        except Exception as error:
            summary["errors"].append({
                "name": name, "reason": str(error) or type(error).__name__})
            continue
        summary["frames"] += 1
        summary["detections"] += len(state["shots"])
        if state["shots"]:
            summary["frames_with_shells"] += 1
        points = [(shot["x"], shot["y"], shot["radius"])
                  for shot in state["shots"]]
        tracker.update(points, now, walls=state["walls"])
        predicted = tracker.predict(now, walls=state["walls"], fresh=True)
        summary["predicted"] += len(predicted)
        # The tracker's prediction is 180 ms ahead: an aim lead, not a clock.
        # A dodge must judge where the shell is now, or a shell 100 ms away
        # is already "past" the body in the prediction and stops being a
        # threat.  Undo the lead, keeping the track's own velocity.
        lead_s = config.tracker.predict_ms / 1000.0
        shots_now = []
        for item in predicted:
            x = item.x - item.vx * lead_s
            y = item.y - item.vy * lead_s
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                continue
            shots_now.append({"x": x, "y": y, "vx": item.vx,
                              "vy": item.vy, "radius": item.radius,
                              "id": item.track_id})
        summary["shots_now"] += len(shots_now)
        origin = state["origin"]
        walls = list(state["walls"])
        if origin is not None:
            # The HUD bands are out of the play area.  A step that enters
            # them leaves the arena, so they count as walls for the dodge.
            # A body already inside a band is not boxed in by that band.
            arena = config.classical
            if origin[1] - config.dodge.body_radius > arena.arena_top:
                walls.append((0.0, 0.0, 1.0, arena.arena_top))
            if origin[1] + config.dodge.body_radius < arena.arena_bottom:
                walls.append((0.0, arena.arena_bottom, 1.0, 1.0))
        threats = []
        if origin is not None:
            threats = dodge_threats(
                origin, shots_now,
                body_radius=config.dodge.body_radius,
                horizon_ms=min(config.dodge.horizon_ms,
                               config.dodge.reaction_window_ms),
                reaction_ms=config.tracker.reaction_ms,
                clearance=config.dodge.clearance,
                margin=config.dodge.distance_margin,
                priority=config.dodge.threat_priority)
        summary["threats"] += len(threats)
        # The brain decides the step and the super; the dodge above is kept
        # as the raw policy reading.  A dodge is good when the chosen step
        # leaves every predicted shell's line, not because a vector exists.
        brain = None
        if origin is not None:
            brain = combat_decision(
                origin, state["enemies"], shots_now, walls,
                hp=state["hp"] if state["hp"] is not None else 1.0,
                super_ready=bool(state["super_charge"] is not None
                                 and state["super_charge"] >= 0.95),
                config=combat_config)
        move = brain.move if brain is not None else None
        is_dodge = bool(brain is not None and brain.dodge)
        cleared = False
        if is_dodge and move is not None and tuple(move) != (0.0, 0.0):
            step = config.dodge.step
            target_point = (origin[0] + move[0] * step,
                            origin[1] + move[1] * step)
            cleared = not dodge_threats(
                target_point, shots_now,
                body_radius=config.dodge.body_radius,
                horizon_ms=min(config.dodge.horizon_ms,
                               config.dodge.reaction_window_ms),
                reaction_ms=config.tracker.reaction_ms,
                clearance=config.dodge.clearance,
                margin=config.dodge.distance_margin,
                priority=config.dodge.threat_priority)
        late = any(threat.too_late for threat in threats)
        if brain is not None and brain.target is not None:
            targets.add(brain.target.index)
        reporter.begin_frame(now, index)
        reporter.observe_threats(len(threats))
        if brain is not None and brain.target is not None:
            reporter.record_target(brain.target.index, brain.target.score)
        if is_dodge:
            reporter.record_dodge(move, cleared=cleared,
                                  blocked=tuple(move) == (0.0, 0.0),
                                  late=late)
        if brain is not None and brain.super.fire:
            summary["supers_proposed"] += 1
            reporter.record_super(True, brain.super.chance, era="target")
        if state["hp"] is not None:
            reporter.observe_hp(state["hp"])
        if (brain is not None and state["super_charge"] is not None
                and state["super_charge"] >= 0.95):
            summary["supers_ready"] += 1
        if origin is None or not threats:
            summary["no_decision"] += 1
        elif tuple(move or (0.0, 0.0)) == (0.0, 0.0):
            if late:
                summary["dodges_late"] += 1
            elif is_dodge:
                summary["dodges_blocked"] += 1
        elif is_dodge:
            summary["dodges_clear"] += 1
        if decide is not None:
            summary["hook_calls"] += 1
            decision = decide({
                **state,
                "predicted": [item.as_dict() for item in predicted],
                "threat_count": len(threats),
                "dodge": (list(brain.move)
                          if brain is not None and brain.dodge else None),
                "frame": index,
                "name": name,
            })
            if isinstance(decision, dict) and (decision.get("super")
                                               or decision.get("fire_super")):
                summary["hook_supers"] += 1
        if verbose:
            print("frame %3d %-14s shells=%2d tracks=%2d threats=%d dodge=%s"
                  % (index, name[:14], len(state["shots"]),
                     len(tracker.tracks), len(threats),
                     "none" if move is None
                     else "(%.2f, %.2f)" % move))
    summary["tracks"] = max(0, int(getattr(tracker, "_next_id", 1)) - 1)
    summary["targets_seen"] = len(targets)
    reporter.finish(now)
    summary["combat"] = reporter.summary()
    # One truth in the JSON: the per-frame counters above are the raw
    # reading, but the report owns the final dodge and super numbers.
    for key in ("decisions", "dodges_clear", "dodges_blocked",
                "dodges_late", "supers_proposed"):
        summary[key] = summary["combat"].get(key, summary[key])
    if out:
        _write(out, summary)
        _write(out + ".combat.json", reporter.summary())
    return summary


def _write(path: str, data: dict) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta combatframes",
        description="Run saved combat frames through the projectile tracker "
                    "and the dodge. No window and no input.")
    parser.add_argument("--frames", required=True, help="folder of PNG frames")
    parser.add_argument("--out", default=None, help="summary JSON path")
    parser.add_argument("--fps", type=float, default=2.0,
                        help="frame rate for the simulated clock")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--verbose", action="store_true",
                        help="one line per frame")
    parser.add_argument("--json", action="store_true",
                        help="print the summary as one JSON object")
    args = parser.parse_args(argv)
    if args.fps <= 0.0:
        print("combatframes: --fps must be greater than zero")
        return 6
    summary = measure(args.frames, fps=args.fps, limit=args.limit,
                      out=args.out, verbose=args.verbose)
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        if not summary["frames"]:
            print("combatframes: %s" % (summary.get("reason") or "no frames"))
            return 4
        print("frames %d  shells %d  frames with shells %d  tracks %d  "
              "predicted %d  threats %d" % (
                  summary["frames"], summary["detections"],
                  summary["frames_with_shells"], summary["tracks"],
                  summary["predicted"], summary["threats"]))
        print("dodges clear %d  blocked %d  late %d  no decision %d" % (
            summary["dodges_clear"], summary["dodges_blocked"],
            summary["dodges_late"], summary["no_decision"]))
    if not summary["frames"]:
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
