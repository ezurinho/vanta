"""Build the 1920x1080 draft fixture used by the draft screen tests.

Writes `tests/fixtures/draft/`:
  draft-1920.png            the screenshot: a dark draft screen with six ban
                            slots, three ally pick slots and three foe pick
                            slots, each holding a brawler name
  draft-layout.json         normalized rectangles for every slot
  draft-templates/<id>.png  one crop per brawler, taken from the screenshot
                            itself (the same thing tools/make_draft_templates.py
                            does with a real screenshot)

Run from the repo root: `python tools/make_draft_fixture.py [OUT_DIR]`.
"""
from __future__ import annotations

import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1920, 1080
BG = (13, 15, 21)
PANEL = (22, 26, 36)
INK = (236, 240, 248)
MUTED = (130, 140, 160)
ACCENT = (255, 106, 61)

BANS = ["bull", "piper", "edgar", "colt", "rosa", "frank"]
ALLIES = ["shelly", "nita", "jessie"]
FOES = ["darryl", "bibi", "elprimo"]

# (side, index, x, y, w, h) in pixels on the 1920x1080 screen.
SLOTS = []
for _i, _bid in enumerate(BANS):
    SLOTS.append(("bans", _i, 120 + _i * 280, 190, 220, 96, _bid))
for _i, _bid in enumerate(ALLIES):
    SLOTS.append(("allies", _i, 120 + _i * 280, 760, 220, 96, _bid))
for _i, _bid in enumerate(FOES):
    SLOTS.append(("foes", _i, 1120 + _i * 260, 760, 220, 96, _bid))

TILE_COLOURS = [
    (46, 92, 120), (120, 70, 46), (60, 110, 70), (110, 60, 110),
    (70, 70, 130), (120, 100, 50), (50, 110, 110), (100, 50, 70),
    (80, 100, 50), (60, 80, 120), (110, 80, 60), (70, 110, 90),
]


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1 has no sized default font
        return ImageFont.load_default()


def build(out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    bank_dir = os.path.join(out_dir, "draft-templates")
    os.makedirs(bank_dir, exist_ok=True)
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, WIDTH, 96], fill=PANEL)
    draw.rectangle([0, 96, WIDTH, 98], fill=ACCENT)
    draw.text((60, 26), "RANKED DRAFT", font=_font(40), fill=INK)
    draw.text((60, 140), "BANS", font=_font(28), fill=MUTED)
    draw.text((60, 700), "ALLIES", font=_font(28), fill=MUTED)
    draw.text((1120, 700), "FOES", font=_font(28), fill=MUTED)
    layout = {"schema": 1, "slots": []}
    for order, (side, index, x, y, w, h, bid) in enumerate(SLOTS):
        colour = TILE_COLOURS[order % len(TILE_COLOURS)]
        draw.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=colour,
                               outline=(200, 210, 225), width=2)
        name = bid.capitalize()
        font = _font(40)
        box = draw.textbbox((0, 0), name, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        draw.text((x + (w - tw) // 2 - box[0], y + (h - th) // 2 - box[1]),
                  name, font=font, fill=INK)
        layout["slots"].append({
            "side": side, "index": index,
            "rect": [round(x / WIDTH, 6), round(y / HEIGHT, 6),
                     round(w / WIDTH, 6), round(h / HEIGHT, 6)],
        })
        crop = image.crop((x, y, x + w, y + h)).convert("L")
        crop.save(os.path.join(bank_dir, bid + ".png"))
    image.save(os.path.join(out_dir, "draft-1920.png"))
    with open(os.path.join(out_dir, "draft-layout.json"), "w",
              encoding="utf-8") as handle:
        json.dump(layout, handle, indent=2)
        handle.write("\n")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = argv[0] if argv else os.path.join(root, "tests", "fixtures", "draft")
    build(out_dir)
    print("draft fixture written to %s" % out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
