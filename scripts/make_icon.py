"""Draw assets/icon.ico: the same mark as the app rail, no stock icon."""
from __future__ import annotations

import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def draw(size: int = 256) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 256.0
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(56 * s),
                        fill=(11, 12, 14, 255), outline=(35, 39, 46, 255),
                        width=max(1, int(3 * s)))
    pts = [(52, 76), (96, 190), (128, 118), (160, 190), (204, 76)]
    pts = [(x * s, y * s) for x, y in pts]
    d.line(pts, fill=(232, 185, 59, 255), width=int(26 * s), joint="curve")
    r = 13 * s
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - r, y - r, x + r, y + r], fill=(232, 185, 59, 255))
    return img


def main() -> int:
    out = os.path.join(ROOT, "assets")
    os.makedirs(out, exist_ok=True)
    base = draw(256)
    path = os.path.join(out, "icon.ico")
    base.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                           (128, 128), (256, 256)])
    base.save(os.path.join(out, "icon.png"))
    print("OK: %s" % path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
