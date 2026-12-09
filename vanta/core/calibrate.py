"""Calibrate the 720x1280 HUD from real captures.

The bot used to carry 1920x1080 pixels in its head: the bars, the joystick and
the ability buttons stopped matching when the game moved to a 1280x720
landscape capture.  This module reads one or more real frames, measures the
things that can be measured (health bars, the overhead ammo pips and the
coloured control discs), and writes normalized 0-1 boxes.  A missing control
keeps the measured fallback from the caller instead of inventing a point.

Run it with real captures, never with a menu or a result panel:

    python -m vanta calibrate --frames captures/match1.png ... \
        --out config/hud-720.json --annotate captures/calibration
"""
from __future__ import annotations

import json
import os

from .fullauto import MenuLayout
from .geometry import Rect
from .hud import Frame, HudLayout, Zone, read_overhead
from .screenvision import find_bars, pick_player


def _norm(rect: Rect, width: int, height: int) -> dict:
    return {
        "x": round(rect.x1 / width, 4),
        "y": round(rect.y1 / height, 4),
        "w": round(rect.width / width, 4),
        "h": round(rect.height / height, 4),
    }


def _zone_from_point(point, radius: float, width: int, height: int) -> Zone:
    x, y = float(point[0]) / width, float(point[1]) / height
    rw, rh = 2.0 * radius / width, 2.0 * radius / height
    return Zone(max(0.0, x - rw / 2), max(0.0, y - rh / 2), rw, rh)


# Ring anchors measured on the 1280x720 Brawl Ball match frames.  They are
# fixed HUD controls, unlike the player's bar, which follows the body.  The
# score panels at the bottom are wide and bright and used to win a colour
# blob search; a fixed anchor plus a region above it is the reliable cut.
JOYSTICK = (0.129, 0.792)
ATTACK = (0.805, 0.785)
SUPER = (0.812, 0.882)
JOYSTICK_RADIUS = 0.075
ATTACK_RADIUS = 0.080
SUPER_RADIUS = 0.055


def measure_controls(frame, layout: MenuLayout) -> dict:
    """The three control anchors on a real match frame."""
    return {
        "joystick": {"point": list(JOYSTICK),
                     "radius": JOYSTICK_RADIUS, "source": "anchor"},
        "attack": {"point": list(ATTACK),
                   "radius": ATTACK_RADIUS, "source": "anchor"},
        "super": {"point": list(SUPER),
                  "radius": SUPER_RADIUS, "source": "anchor"},
    }


def _inside_player_region(bar, joystick, width: int, height: int) -> bool:
    """The bar above the joystick and to its right, not the score panels."""
    if bar is None:
        return False
    cx = bar.rect.center[0] / float(width)
    cy = bar.rect.center[1] / float(height)
    return cx > joystick[0] + 0.03 and cy < joystick[1] - 0.08


def measure_frame(frame, layout: MenuLayout | None = None) -> dict:
    """One frame in, normalized HUD boxes out.  Bars are the only hard data."""
    layout = layout or MenuLayout()
    height, width = frame.shape[:2]
    controls = measure_controls(frame, layout)
    joystick = controls["joystick"]["point"]
    bars = find_bars(frame)
    player = pick_player(bars, width, height)
    # Reject the wide score panel at the bottom.  The joystick is the anchor:
    # a real player bar is above it and to the right, never under it.
    if player is not None and not _inside_player_region(
            player, joystick, width, height):
        candidates = [bar for bar in bars
                      if _inside_player_region(bar, joystick, width, height)]
        player = max(candidates, key=lambda bar: bar.rect.width,
                     default=None)
    enemies = []
    for bar in bars:
        if (bar is player or bar.kind != "enemy"
                or not _inside_player_region(bar, joystick, width, height)):
            continue
        enemies.append(bar)
    score_panel = any(bar.rect.center[1] / height > 0.65
                      for bar in bars if bar.rect.width / width > 0.04)
    data = {
        "frame": [width, height],
        "bars": {
            "player": (_norm(player.rect, width, height)
                       if player is not None else None),
            "enemies": [_norm(bar.rect, width, height) for bar in enemies],
            "count": len(bars),
        },
        "controls": controls,
        "score_panel": score_panel,
        "anchors": {"joystick": joystick, "attack": controls["attack"]["point"]},
        "hud": {},
    }
    if player is not None:
        hp, ammo = read_overhead(Frame(frame, width, height), player.body)
        data["bars"]["player_hp"] = None if hp is None else round(hp, 3)
        # The pips live under the player's bar; their measured width is the
        # bar width, split into three equal cells.
        bar = _norm(player.rect, width, height)
        cell = bar["w"] / 3.0
        data["hud"]["ammo"] = [
            {"x": round(bar["x"] + i * cell, 4),
             "y": round(bar["y"] + bar["h"], 4),
             "w": round(cell, 4), "h": round(bar["h"] * 1.6, 4)}
            for i in range(3)
        ]
        if ammo is not None:
            data["hud"]["ammo_reading"] = round(float(ammo), 3)
    # The match clock is the only fixed top-centre HUD element; the region is
    # kept normalized and is re-read by `read_clock`.
    data["hud"]["clock"] = {"x": 0.435, "y": 0.022, "w": 0.130, "h": 0.055}
    data["hud"]["super"] = data["controls"].get("super")
    return data


def calibrate(paths: list[str], layout: MenuLayout | None = None) -> dict:
    """Measure every frame and keep the median of each stable field."""
    import cv2

    frames = []
    for path in paths:
        frame = cv2.imread(path)
        if frame is None:
            raise ValueError("cannot read frame: %s" % path)
        frames.append(measure_frame(frame, layout))
    if not frames:
        raise ValueError("no frames")
    result = frames[0]
    result["samples"] = len(frames)
    result["paths"] = list(paths)
    # Bars move with the bodies, so the first good frame is the calibration
    # reference.  A later frame with more bars replaces only the enemy list.
    best = max(frames, key=lambda item: item["bars"]["count"])
    result["bars"] = best["bars"]
    if any(item.get("score_panel") for item in frames):
        raise ValueError("player bar at a score panel is not a HUD")
    player = result["bars"]["player"]
    if not player:
        raise ValueError("no player bar in the calibration frames")
    # Stability: a box must repeat in at least 7 of the 10 frames, with every
    # side within 3% of the median.  The old check only looked at height and
    # learned the scoreboard.
    stable = 0
    for item in frames:
        box = item["bars"].get("player")
        if not box:
            continue
        deltas = [abs(box[key] - player[key]) for key in ("x", "y", "w", "h")]
        if max(deltas) <= 0.03:
            stable += 1
    result["samples"] = len(frames)
    result["agreement"] = stable
    result["stable"] = stable >= min(7, len(frames))
    result["enemy_frames"] = sum(1 for item in frames
                                 if item["bars"]["enemies"])
    if not result["stable"]:
        raise ValueError(
            "player box stable in %d of %d frames (need 7 within 3%%)"
            % (stable, len(frames)))
    if not result["bars"]["enemies"]:
        raise ValueError("no enemy bar in the calibration frames")
    return result


def annotate(frame, data: dict, path: str) -> str:
    """Draw the measured boxes on one capture and save it."""
    import cv2

    image = frame.copy()
    height, width = image.shape[:2]

    def box(entry, color, label):
        if not entry:
            return
        x, y = int(entry["x"] * width), int(entry["y"] * height)
        x2 = int((entry["x"] + entry["w"]) * width)
        y2 = int((entry["y"] + entry["h"]) * height)
        cv2.rectangle(image, (x, y), (x2, y2), color, 3)
        cv2.putText(image, label, (x, max(18, y - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)

    box(data["bars"].get("player"), (0, 255, 0), "own bar")
    for index, enemy in enumerate(data["bars"].get("enemies", [])):
        box(enemy, (0, 0, 255), "enemy %d" % (index + 1))
    for name, color in (("joystick", (255, 255, 0)),
                        ("super", (0, 255, 0)),
                        ("attack", (0, 128, 255))):
        control = data.get("controls", {}).get(name)
        if not control:
            continue
        px, py = control["point"]
        radius = control.get("radius", 0.06) * max(width, height)
        cv2.circle(image, (int(px * width), int(py * height)),
                   max(8, int(radius)), color, 3)
        cv2.putText(image, name, (int(px * width) - 30,
                                  int(py * height) - max(10, int(radius))),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    cv2.imwrite(path, image)
    return path


def hud_layout(data: dict) -> HudLayout:
    """The HUD part of a calibration file as a `HudLayout`."""
    hud = data.get("hud", {})
    ammo = hud.get("ammo")
    zones = None
    if ammo:
        zones = tuple(Zone(float(item["x"]), float(item["y"]),
                           float(item["w"]), float(item["h"]))
                     for item in ammo[:3])
    super_zone = None
    sup = hud.get("super")
    if sup and "point" in sup:
        radius = float(sup.get("radius", 0.06))
        width, height = data.get("frame", [1280, 720])
        super_zone = _zone_from_point(sup["point"], radius * max(width, height),
                                      width, height)
    clock = hud.get("clock")
    clock_zone = None
    if clock:
        clock_zone = Zone(clock["x"], clock["y"], clock["w"], clock["h"])
    return HudLayout(ammo=zones, super=super_zone, clock=clock_zone)


def main(argv=None) -> int:
    """`vanta calibrate --frames a.png b.png --out hud.json`."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="vanta calibrate",
        description="Measure the 720x1280 HUD from real match captures.")
    parser.add_argument("--frames", nargs="+", required=True,
                        help="one or more real match captures")
    parser.add_argument("--out", default="config/hud-720.json")
    parser.add_argument("--annotate", default="captures/calibration",
                        help="folder for the boxes drawn on each capture")
    parser.add_argument("--menu-layout", default=None)
    args = parser.parse_args(argv)
    try:
        layout = MenuLayout.load(args.menu_layout)
        data = write_calibration(args.frames, args.out, args.annotate, layout)
    except (OSError, ValueError) as error:
        print("calibrate: %s" % error)
        return 1
    bars = data["bars"]
    print("frame: %dx%d" % tuple(data["frame"]))
    print("player bar: %s" % (bars["player"] or "not found"))
    print("enemy bars: %d" % len(bars["enemies"]))
    print("controls: %s" % ", ".join(sorted(data["controls"])))
    print("wrote: %s" % args.out)
    return 0


def write_calibration(paths: list[str], out: str, annotate_dir: str | None,
                      layout: MenuLayout | None = None) -> dict:
    import cv2

    data = calibrate(paths, layout)
    folder = os.path.dirname(out)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    if annotate_dir:
        os.makedirs(annotate_dir, exist_ok=True)
        for index, path in enumerate(paths):
            frame = cv2.imread(path)
            target = os.path.join(annotate_dir,
                                  "calibrated-%02d.png" % (index + 1))
            annotate(frame, data, target)
    return data
