"""Crop a draft template bank from a screenshot the player supplies.

Usage:
    python tools/make_draft_templates.py SHOT.png --out draft-templates \
        --crop bull=0.05,0.10,0.08,0.06 --crop piper=0.15,0.10,0.08,0.06

Each `--crop id=x,y,w,h` is a normalized rectangle in the screenshot where
that brawler's name is shown (the same numbers a layout slot uses). The
crop is saved as `draft-templates/<id>.png` in grayscale, ready for
`python -m vanta draft --shot`. The bank ships empty: vanta never guesses a
brawler from a screenshot without templates.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core.brawlers import BY_ID  # noqa: E402


def parse_crop(text: str):
    name, _, rest = str(text or "").partition("=")
    bid = name.strip().lower()
    parts = [part.strip() for part in rest.split(",")]
    if bid not in BY_ID or len(parts) != 4:
        return "", None
    try:
        x, y, w, h = [float(part) for part in parts]
    except ValueError:
        return "", None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and w > 0 and h > 0):
        return "", None
    return bid, (x, y, w, h)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="make_draft_templates",
                                     description="Crop a draft template bank from a screenshot.",
                                     epilog="made by ezur")
    parser.add_argument("shot", help="screenshot path (PNG/JPG) of the draft screen")
    parser.add_argument("--out", default="draft-templates", help="output folder")
    parser.add_argument("--crop", action="append", default=[],
                        help="id=x,y,w,h normalized rectangle where that brawler is shown")
    args = parser.parse_args(argv)
    if not os.path.isfile(args.shot):
        print("screenshot not found: %s" % args.shot, file=sys.stderr)
        return 2
    crops = []
    for item in args.crop or []:
        bid, rect = parse_crop(item)
        if not bid:
            print("bad --crop (want id=x,y,w,h with a roster id): %s" % item, file=sys.stderr)
            return 2
        crops.append((bid, rect))
    if not crops:
        print("no --crop given: nothing to save", file=sys.stderr)
        return 2
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        print("Pillow is needed to crop templates", file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)
    with Image.open(args.shot) as handle:
        gray = handle.convert("L")
        width, height = gray.size
        for bid, (x, y, w, h) in crops:
            box = (int(round(x * width)), int(round(y * height)),
                   int(round((x + w) * width)), int(round((y + h) * height)))
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                print("crop too small for %s: %s" % (bid, box), file=sys.stderr)
                return 2
            crop = gray.crop(box)
            if crop.size != (draft_slot_thumb()[0], draft_slot_thumb()[1]):
                crop = crop.resize(draft_slot_thumb())
            crop.save(os.path.join(args.out, bid + ".png"))
            print("wrote %s" % os.path.join(args.out, bid + ".png"))
    print("%d templates in %s" % (len(crops), args.out))
    return 0


def draft_slot_thumb():
    from vanta.core import draft_ocr
    return draft_ocr.THUMB


if __name__ == "__main__":
    raise SystemExit(main())
