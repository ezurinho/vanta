"""The shapes the app draws: the rounded outline and the card's shadow.

Every card, button and ring is a rounded rectangle, and the outline here is
the exact one: a corner is walked as the quarter circle it is, so an edge is
a straight line and a corner keeps the radius it asked for.
"""
import math

ARC_STEPS = 8      # the segments a corner's quarter circle is walked in


def rounded_points(x1, y1, x2, y2, r) -> list:
    """The exact outline of a rounded rectangle, corner by corner.

    Each corner is a quarter of a circle of radius `r`, walked in eight
    segments from one straight side to the next, so an edge stays a
    straight line and a corner keeps the radius it asked for. A radius
    larger than a side is clamped to half of it, and no radius at all is
    a plain rectangle.
    """
    r = max(0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    if r <= 0:
        return [x1, y1, x2, y1, x2, y2, x1, y2]
    # The walk starts at the top edge, on the top-left corner's end, and
    # goes round counter-clockwise, so the first point is the corner under
    # the top edge and the first straight edge is the top one.
    corners = ((x1 + r, y1 + r, 270.0), (x1 + r, y2 - r, 180.0),
               (x2 - r, y2 - r, 90.0), (x2 - r, y1 + r, 0.0))
    points = []
    for cx, cy, start in corners:
        for step in range(ARC_STEPS + 1):
            angle = math.radians(start - 90.0 * step / ARC_STEPS)
            points.append(cx + r * math.cos(angle))
            points.append(cy + r * math.sin(angle))
    return points


LIT_STEPS = 6       # the segments a lit corner is wrapped in
LIGHT_INSET = 2.0   # how far inside its outline a lit edge sits


def lit_corner_points(x1, y1, radius: float, inset: float,
                      start: float = 180.0, steps: int = LIT_STEPS) -> list:
    """A lit corner: the shape's own arc, drawn `inset` inside the outline.

    A light that begins at the corner's tangent point leaves the corner's
    own radius dark, which reads as a notch between the corner and the
    edge. This walks the corner's quarter from `start`, on the line the
    inset makes: an inset rounded rectangle keeps the centres of its
    corners and loses the inset from their radii.
    """
    cx, cy = x1 + radius, y1 + radius
    inner = radius - inset
    points = []
    for step in range(steps + 1):
        angle = math.radians(start + 90.0 * step / steps)
        points.append(cx + inner * math.cos(angle))
        points.append(cy + inner * math.sin(angle))
    return points


def lit_edge_points(w: float, radius: float, inset: float = LIGHT_INSET,
                    steps: int | None = None):
    """The points of a lit top edge: its corner's quarter and its spans.

    The corner is walked on the line its inset makes, so the light clears
    the one pixel border underneath it, and the spans run from the corner's
    tangent point to the other's, overlapping a little so the hairline has
    no gap.
    """
    r = float(radius)
    x0, x1 = r, w - r
    steps = steps or glow_steps(x1 - x0)
    corner = lit_corner_points(0.5, 0.5, r, inset)
    spans = [(x0 + (x1 - x0) * i / steps,
              x0 + (x1 - x0) * (i + 1) / steps + 0.6) for i in range(steps)]
    return corner, spans


def stroke_for(size: float, width: float = 1.6) -> int:
    """An icon's stroke at this size: the 24 box's width, on a whole pixel.

    A canvas draws a fractional width in two rows, so a 13 px icon read
    two rows wide over thirteen of geometry where a 48 px one read thin.
    """
    return max(1, int(round(width * size / 24.0)))


def glow_steps(span: float) -> int:
    """The steps of a card's lit edge: one every 16 px, so no band shows.

    Fourteen steps banded a 1120 px card in eleven grey levels, which the
    eye separates on a dark ramp; at 16 px a step it is about three.
    """
    return max(14, min(64, int(span / 16.0) + 1))


DEPTH = 1.5        # the card's shadow step: two pixels, one inset
DEPTH_INK = 0.55   # how far the shadow drops into the page's own colour
VIGNETTE = 0.40     # how dark the stage's frame goes at the edge
VIGNETTE_EDGE = 0.035  # the frame's share of the smaller side
VIGNETTE_MIN = 9    # its floor: a small window still gets a visible edge


def elevation_points(w: int, h: int, r: int, drop: float = DEPTH) -> list:
    """The points of a card's shadow: the card's own shape, pushed down.

    The shadow ends inside the card's own box, so it never bleeds past the
    card on any side, and it keeps the same step at every size: a big card
    does not get a thicker one than a small card.
    """
    return rounded_points(drop, drop + 0.5, max(2.0, w - 1.0),
                          max(2.0, h - 1.0), r)


def rounded(cv, x1, y1, x2, y2, r, **kw):
    # Not smooth: a smooth polygon is a B-spline through the points, and
    # these points are the arc itself, so it is drawn as it is.
    return cv.create_polygon(rounded_points(x1, y1, x2, y2, r), **kw)
