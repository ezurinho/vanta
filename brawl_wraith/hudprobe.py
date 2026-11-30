"""Read the HUD of a screenshot, to calibrate the zones.

A development tool: it lives outside `hud.py` so the packaged app never pulls
OpenCV in just to read four numbers.

    python -m brawl_wraith.hudprobe shot.png --box 600,577,680,623
"""
from __future__ import annotations

from .geometry import Rect
from .hud import DEFAULT_LAYOUT, HudReader


def probe(path: str, box=None) -> dict:
    """Read a screenshot the way the loop would.

    `box` is the player's detection box: without it there is no health, since
    the bar sits above the sprite.
    """
    import cv2

    image = cv2.imread(path, cv2.IMREAD_COLOR)
    if image is None:
        raise SystemExit("cannot read image: %s" % path)
    height, width = image.shape[:2]
    rect = Rect(*box) if box else None
    hud = HudReader().read(image, rect, width, height)
    return {"width": width, "height": height, "hp": hud.hp, "ammo": hud.ammo,
            "super": hud.super_charge, "clock": hud.time_left}


def ammo_text(value) -> str:
    """Ammo is a fraction of the magazine; people read pips."""
    if value is None:
        return "n/a"
    slots = len(DEFAULT_LAYOUT.ammo)
    return "%d/%d" % (round(value * slots), slots)


def _fmt(value, kind: str) -> str:
    if value is None:
        return "n/a"
    if kind == "pct":
        return "%d%%" % round(value * 100)
    if kind == "clock":
        seconds = int(value)
        return "%d:%02d" % (seconds // 60, seconds % 60)
    return str(value)


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="brawl_wraith.hudprobe",
        description="Read the HUD of a screenshot, to calibrate the zones.")
    parser.add_argument("image")
    parser.add_argument("--box", default=None,
                        help="player box x1,y1,x2,y2; needed for the health bar")
    args = parser.parse_args(argv)

    box = None
    if args.box:
        try:
            box = [int(part) for part in args.box.split(",")]
            if len(box) != 4:
                raise ValueError
        except ValueError:
            raise SystemExit("--box wants x1,y1,x2,y2")

    values = probe(args.image, box)
    print("frame %dx%d" % (values["width"], values["height"]))
    print("hp    %s" % _fmt(values["hp"], "pct"))
    print("ammo  %s" % ammo_text(values["ammo"]))
    print("super %s" % _fmt(values["super"], "pct"))
    print("clock %s" % _fmt(values["clock"], "clock"))
    print("zones: ammo %s | super %s | clock %s"
          % (DEFAULT_LAYOUT.ammo, DEFAULT_LAYOUT.super, DEFAULT_LAYOUT.clock))
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
