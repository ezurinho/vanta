"""Offline dodge replay over a recorded frame trace.

A live frame is not required to exercise the dodge. A trace stores, per
frame, the player point, the detected shell points and the HP the HUD read;
this module runs the real `ProjectileTracker` and the real pure decision over
those frames, prints every decision and closes the same report the loop uses.

The trace is a local JSON/JSONL file. It is deliberately detector-free: a
still image has no shell velocity, so the image replay route
(`--replay frame.webp --shadow ...`) is the one that runs the detector, while
this route is the one that is deterministic, fast and model-free.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass

from .dodge import dodge_from_config
from .dodge_report import DodgeReporter
from .projectiles import ProjectileTracker, load_config


@dataclass
class ReplayDecision:
    frame: int
    time_ms: float
    origin: tuple[float, float] | None
    direction: tuple[float, float] | None
    threats: int
    events: list[int]


def _finite_pair(value, name: str):
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError):
        raise ValueError("dodge replay: %s must be a pair, got %r"
                         % (name, value)) from None
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("dodge replay: %s must be finite, got %r" % (name, value))
    return (x, y)


def _normalise_shots(value):
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("dodge replay: shots must be a list")
    out = []
    for item in value:
        if isinstance(item, dict):
            out.append(item)
            continue
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            shot = {"x": item[0], "y": item[1]}
            if len(item) >= 3:
                shot["radius"] = item[2]
            out.append(shot)
            continue
        raise ValueError("dodge replay: a shot must be an object or a pair")
    return out


def read_trace(path: str) -> dict:
    """Read a trace object (``frames``) or JSONL; validate what we use."""
    if not os.path.isfile(path):
        raise FileNotFoundError("dodge replay: no trace at %s" % path)
    suffix = os.path.splitext(path)[1].lower()
    if suffix in (".png", ".webp", ".jpg", ".jpeg", ".bmp"):
        raise ValueError(
            "dodge replay: %s is an image, not a frame trace; use "
            "--replay %s --shadow ... to run the detector, or pass a JSON "
            "trace with shot coordinates" % (path, path))
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as error:
        raise OSError("dodge replay: cannot read %s: %s" % (path, error)) from error
    if not text.strip():
        raise ValueError("dodge replay: %s is empty" % path)
    root_walls = []
    fps = 30.0
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        frames = []
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError("dodge replay: %s line %d: %s"
                                 % (path, number, error)) from None
            if not isinstance(item, dict):
                raise ValueError("dodge replay: %s line %d is not an object"
                                 % (path, number)) from None
            frames.append(item)
    else:
        if isinstance(data, list):
            frames = data
        elif isinstance(data, dict):
            frames = data.get("frames")
            root_walls = data.get("walls") or []
            fps = float(data.get("fps", fps) or fps)
        else:
            raise ValueError("dodge replay: %s is not a trace" % path)
        if not isinstance(frames, list):
            raise ValueError("dodge replay: %s has no frames list" % path)
    if not frames:
        raise ValueError("dodge replay: %s has no frames" % path)
    if not math.isfinite(fps) or fps <= 0.0:
        raise ValueError("dodge replay: fps must be positive")
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise ValueError("dodge replay: frame %d is not an object" % index)
    return {"frames": frames, "walls": root_walls, "fps": fps}


def _frame_time(frame, index: int, fps: float) -> float:
    value = frame.get("t_ms", frame.get("now_ms"))
    if value is None:
        value = index * 1000.0 / fps
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError("dodge replay: frame %d has a non-numeric t_ms" % index) from None
    if not math.isfinite(value):
        raise ValueError("dodge replay: frame %d has a non-finite t_ms" % index)
    return value / 1000.0


def run_trace(path: str, config=None, *, write_report: str | None = None,
              output=print) -> tuple[DodgeReporter, list[ReplayDecision]]:
    """Run one trace through tracker + decision + report, without a game."""
    config = config or load_config()
    trace = read_trace(path)
    tracker = ProjectileTracker(config.tracker)
    reporter = DodgeReporter(config.dodge)
    decisions: list[ReplayDecision] = []
    now = 0.0
    for index, frame in enumerate(trace["frames"]):
        now = _frame_time(frame, index, trace["fps"])
        walls = frame.get("walls", trace["walls"]) or []
        shots = _normalise_shots(frame.get("shots", frame.get("projectiles")))
        player = frame.get("player", frame.get("origin"))
        origin = _finite_pair(player, "frame %d player" % index) if player is not None else None
        tracker.update(shots, now, walls=walls)
        predicted = tracker.predict(now, walls=walls, fresh=True)
        normalized = [item.as_dict() for item in predicted]
        reporter.begin_frame(now, index)
        created = reporter.observe_threats(
            normalized, now, origin,
            reaction_ms=config.tracker.reaction_ms)
        if origin is None:
            direction = None
        elif reporter.cooling_down(now):
            reporter.record_decision(None, now, suppressed=True)
            direction = None
        else:
            direction = dodge_from_config(
                origin, predicted, walls, config=config.dodge,
                reaction_ms=config.tracker.reaction_ms)
            reporter.record_decision(direction, now)
        movement = frame.get("movement", direction)
        reporter.observe_request(movement, now)
        reporter.observe_movement(movement, now)
        # Same order as `Bot.step`: the frame's HP reading is attributed to
        # the decision and command that belong to that frame.
        # A frame with no `hp` key is "not read", the same state the live
        # loop passes when the HUD has no player bar. It resets the baseline
        # instead of letting a later drop compare across the gap.
        reporter.observe_hp(frame.get("hp"), now)
        decision = ReplayDecision(
            frame=index, time_ms=now * 1000.0, origin=origin,
            direction=direction, threats=len(predicted),
            events=[event.event_id for event in created])
        decisions.append(decision)
        if created:
            shown = direction if direction is not None else None
            output("frame %d  t=%7.1f ms  threats=%d  dodge=%s  events=%s"
                   % (index, now * 1000.0, len(predicted),
                      "none" if shown is None else "(%.2f, %.2f)" % shown,
                      ",".join(str(event.event_id) for event in created)))
    reporter.finish(now)
    output(reporter.summary_text())
    if write_report:
        target = reporter.write(write_report)
        output("dodge   report written to %s" % target)
    return reporter, decisions
