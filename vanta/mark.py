"""The VANTA mark.

One geometry, two renderers: Pillow for the .ico and the window icon, Tk for
the app rail. A pointed hood with two slanted eye slits; nothing else, so it
still reads at 16 px.
"""
from __future__ import annotations

from .theme import ACCENT

GOLD = ACCENT          # the app's own copper: one gold, not two
INK = "#0B0C0E"
BORDER = "#23272E"

# Normalised to a 256 x 256 box.
BODY = [
    (54, 170), (58, 126), (72, 94), (94, 70), (116, 56), (128, 50),
    (140, 56), (162, 70), (184, 94), (198, 126), (202, 170),
    (200, 208), (185, 199), (169, 223), (145, 204), (128, 221),
    (111, 204), (87, 223), (71, 199), (56, 208),
]
EYES = [
    [(92, 114), (116, 121), (117, 133), (93, 126)],
    [(164, 114), (140, 121), (139, 133), (163, 126)],
]

# The hood's top edge, from the left shoulder to the right one: the crown a
# highlight rides. Sliced from the body, so it cannot drift away from it.
CREST = BODY[3:8]


def crest(size: int) -> list:
    """The crown's points in a `size` box, the one the mark is drawn in."""
    s = size / 256.0
    return [(px * s, py * s) for px, py in CREST]


def rgb(color: str) -> tuple[int, int, int]:
    """A `#rrggbb` colour as the three bytes Pillow paints with."""
    return (int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))


def render(size: int = 256):
    """RGBA image: rounded dark tile, soft gold glow, hooded body, eye slits."""
    from PIL import Image, ImageDraw, ImageFilter

    # One gold, not two: the tile, the glow and the hood all paint from the
    # constants above, so changing the mark's colour changes the .ico too.
    s = size / 256.0
    ink, gold = rgb(INK), rgb(GOLD)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(56 * s),
                        fill=ink + (255,), outline=rgb(BORDER) + (255,),
                        width=max(1, int(3 * s)))

    body = [(x * s, y * s) for x, y in BODY]
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(glow).polygon(body, fill=gold + (95,))
    glow = glow.filter(ImageFilter.GaussianBlur(max(1, size // 24)))
    img = Image.alpha_composite(img, glow)

    d = ImageDraw.Draw(img)
    d.polygon(body, fill=gold + (255,))
    for eye in EYES:
        d.polygon([(x * s, y * s) for x, y in eye], fill=ink + (255,))
    return img


def draw(canvas, size: int, x: int = 0, y: int = 0, color: str = GOLD) -> None:
    """Draw the mark on a Tk canvas at (x, y) in a `size` box."""
    s = size / 256.0
    pts = []
    for px, py in BODY:
        pts.extend((x + px * s, y + py * s))
    canvas.create_polygon(pts, fill=color, outline="")
    for eye in EYES:
        flat = []
        for px, py in eye:
            flat.extend((x + px * s, y + py * s))
        canvas.create_polygon(flat, fill=INK, outline="")
