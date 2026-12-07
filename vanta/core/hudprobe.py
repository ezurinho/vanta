"""Read the HUD of a screenshot, to calibrate the zones.

A development tool: it lives outside `hud.py` so the packaged app never pulls
OpenCV in just to read four numbers.

    python -m vanta.core.hudprobe shot.png --box 600,577,680,623
"""
from __future__ import annotations

from .geometry import Rect
from .hud import DEFAULT_LAYOUT, HudReader


def _load(path: str):
    """The screenshot as BGR, with OpenCV when it is there and Pillow when not.

    OpenCV is an optional dependency: the packaged app never needs it, so a
    machine without it still has to be able to check a capture. Pillow is in
    the same Python that runs the tests, and the pixels are identical for an
    8-bit PNG: an RGB array, reversed into the BGR order the reader expects.
    """
    try:
        import cv2
    except Exception:
        cv2 = None
    if cv2 is not None:
        return cv2.imread(path, cv2.IMREAD_COLOR)
    try:
        import numpy as np
        from PIL import Image
    except Exception:
        return None
    with Image.open(path) as handle:
        rgb = np.asarray(handle.convert("RGB"), dtype=np.uint8)
    return rgb[:, :, ::-1].copy()


def probe(path: str, box=None) -> dict:
    """Read a screenshot the way the loop would.

    `box` is the player's detection box. It is also the match evidence: with
    no bar there is no health (the bar sits above the sprite) and no match,
    so the reader is closed and every combat field comes back `None` with
    `no_match` as its reason. Passing a box is the calibration tool saying
    "this frame is a match, here is the player"; it never guesses one.
    """
    image = _load(path)
    if image is None:
        raise SystemExit("cannot read image: %s" % path)
    height, width = image.shape[:2]
    rect = Rect(*box) if box else None
    hud = HudReader().read(image, rect, width, height,
                           assume_match=rect is not None)
    return {"width": width, "height": height, "hp": hud.hp, "ammo": hud.ammo,
            "super": hud.super_charge, "clock": hud.time_left,
            "reason": hud.reason, "reasons": hud.reasons,
            "confidence": hud.confidence}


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
        prog="vanta.hudprobe",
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
            raise SystemExit("--box wants x1,y1,x2,y2") from None

    values = probe(args.image, box)
    print("frame %dx%d" % (values["width"], values["height"]))
    print("stage %s" % ("match" if box else "no_match (no player box)"))
    rows = (("hp", "hp", "pct"), ("ammo", "ammo", "ammo"),
            ("super", "super_charge", "pct"),
            ("clock", "time_left", "clock"))
    for label, field, kind in rows:
        value = values[label]
        if value is None:
            print("%-5s n/a (%s)"
                  % (label, values["reasons"].get(field, "no_evidence")))
            continue
        text = ammo_text(value) if kind == "ammo" else _fmt(value, kind)
        confidence = values["confidence"].get(field)
        if confidence is not None and confidence < 1.0:
            text = "%s (%.2f)" % (text, confidence)
        print("%-5s %s" % (label, text))
    print("zones: ammo %s | super %s | clock %s"
          % (DEFAULT_LAYOUT.ammo, DEFAULT_LAYOUT.super, DEFAULT_LAYOUT.clock))
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
