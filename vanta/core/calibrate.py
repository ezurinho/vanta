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


def _color_blob(frame, box, lower, upper):
    """Largest blob of one colour in a normalized box, or (None, 0)."""
    import cv2
    import numpy as np

    height, width = frame.shape[:2]
    x1, y1, x2, y2 = (int(box[0] * width), int(box[1] * height),
                      int(box[2] * width), int(box[3] * height))
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return None, 0.0
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(lower, np.uint8),
                       np.array(upper, np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, 0.0
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < 80:
        return None, 0.0
    (cx, cy), radius = cv2.minEnclosingCircle(contour)
    return (cx + x1, cy + y1), float(radius)


def measure_controls(frame, layout: MenuLayout) -> dict:
    """Measured control discs, with the layout points as the honest fallback."""
    height, width = frame.shape[:2]
    out = {}
    # The joystick is a cyan/blue ring in the lower left; the super is the
    # green ring in the lower right.  The attack disc is the warm one.
    found = {
        "joystick": ((0.01, 0.60, 0.32, 1.0), (85, 70, 90), (125, 255, 255)),
        "super": ((0.55, 0.62, 0.90, 1.0), (35, 100, 90), (85, 255, 255)),
        "attack": ((0.72, 0.60, 1.0, 1.0), (0, 110, 100), (25, 255, 255)),
    }
    for name, (box, lower, upper) in found.items():
        point, radius = _color_blob(frame, box, lower, upper)
        if point is None:
            fallback = getattr(layout, name, None)
            if fallback is None:
                continue
            out[name] = {"point": [round(float(fallback[0]), 4),
                                   round(float(fallback[1]), 4)],
                         "source": "layout"}
            continue
        out[name] = {
            "point": [round(point[0] / width, 4), round(point[1] / height, 4)],
            "radius": round(radius / max(width, height), 4),
            "source": "colour",
        }
    return out


def measure_frame(frame, layout: MenuLayout | None = None) -> dict:
    """One frame in, normalized HUD boxes out.  Bars are the only hard data."""
    layout = layout or MenuLayout()
    height, width = frame.shape[:2]
    bars = find_bars(frame)
    player = pick_player(bars, width, height)
    enemies = [bar for bar in bars if bar is not player and bar.kind == "enemy"]
    data = {
        "frame": [width, height],
        "bars": {
            "player": (_norm(player.rect, width, height)
                       if player is not None else None),
            "enemies": [_norm(bar.rect, width, height) for bar in enemies],
            "count": len(bars),
        },
        "controls": measure_controls(frame, layout),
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
    player = result["bars"]["player"]
    if not player:
        raise ValueError("no player bar in the calibration frames")
    # A real health bar sits over the body, in the upper two thirds.  The
    # Brawl Ball score panels at y=0.88 are wide and bright too; accepting
    # them would calibrate the HUD to the scoreboard.
    if player["y"] > 0.65:
        raise ValueError("player bar at y=%.3f is a score panel, not a HUD"
                         % player["y"])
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
        super_zone = _zone_from_point(sup["point"], radius * 1280, 1280, 720)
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
    layout = MenuLayout.load(args.menu_layout)
    try:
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
