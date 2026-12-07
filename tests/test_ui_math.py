"""The pure arithmetic behind the stage and the type ladder.

No Tk and no timer: the wordmark's centring and fit, and the ladder's
order, are settled with numbers here rather than with a screenshot.
"""
import ast
import math
import pathlib
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui import mark as markart
from vanta.ui import theme as T
from vanta.ui.theme import (
    family,
    glow_steps,
    lit_corner_points,
    mono,
    rounded_points,
    stroke_for,
    text_family,
)
from vanta.ui.ui_hero import (
    GLINT_INSET,
    GLINT_SIZES,
    crest_point,
    inward,
    wordmark_size,
    wordmark_span,
)


def linear(pixels_per_point):
    """A font whose line grows exactly with its points."""
    return lambda size: size * pixels_per_point


class WordmarkTest(unittest.TestCase):
    def test_the_span_centres_the_tracked_word(self):
        widths = [22, 21, 24, 19, 22]
        start = wordmark_span(150.0, widths, 1.4)
        end = start + sum(widths) + 1.4 * (len(widths) - 1)
        self.assertAlmostEqual(start, 300.0 - end, places=3)
        self.assertAlmostEqual(wordmark_span(100.0, [20, 20], 0.0), 80.0)

    def test_a_full_room_keeps_the_display_size(self):
        self.assertEqual(wordmark_size(48, linear(1.6), 30), 30)

    def test_a_larger_scale_shrinks_to_fit(self):
        for scale in (2.0, 2.4, 3.0, 4.0, 5.0):
            lines = linear(scale)
            size = wordmark_size(48, lines, 30)
            self.assertLessEqual(lines(size), 48, scale)

    def test_rounding_is_checked_at_the_size(self):
        def stepped(size):
            return int(size * 1.6) + (1 if size % 2 else 0)
        size = wordmark_size(48, stepped, 30)
        self.assertLessEqual(stepped(size), 48)

    def test_no_room_keeps_the_floor(self):
        self.assertEqual(wordmark_size(0, linear(1.6), 30), 6)

    def test_the_floor_stops_an_impossible_scale(self):
        # 800% of a 30 pt line is 120 px in a 48 px room: the floor is the
        # physical limit of the stage, not a size that fits.
        self.assertEqual(wordmark_size(48, linear(20), 30), 6)

    def test_a_base_below_the_floor_stays_the_base(self):
        self.assertEqual(wordmark_size(48, linear(1.6), 5), 5)

    def test_a_taller_room_never_grows_past_the_base(self):
        self.assertEqual(wordmark_size(200, linear(1.6), 30), 30)


class LadderTest(unittest.TestCase):
    def test_the_ladder_has_six_steps(self):
        """Eight sizes were eight pages choosing their own near-misses."""
        # The 12/14/16/20/28/40 ladder was 50% larger than the old one and
        # no page fit the 1120x700 minimum at 150%; the six steps stay, the
        # sizes return to the ladder the layout contracts were measured on.
        self.assertEqual(T.TYPE_STEPS, (8, 9, 10, 12, 18, 34))
        ladder = [T.EYEBROW, T.SMALL, T.BODY, T.LABEL, T.TITLE, T.DISPLAY,
                  T.METRIC, T.HERO, T.GREETING]
        self.assertEqual(ladder, sorted(ladder))
        self.assertEqual(set(ladder), set(T.TYPE_STEPS))
        # Tk's 1.667 scaling is 120 dpi, not 150%; the folds are 150%.
        class Screen:
            def __init__(self, pixels):
                self.pixels = pixels

            def winfo_fpixels(self, _spec):
                return self.pixels

        self.assertFalse(T.is_scaled(Screen(96)))
        self.assertFalse(T.is_scaled(Screen(120)))
        self.assertTrue(T.is_scaled(Screen(144)))


class FamilyTest(unittest.TestCase):
    """Without Tk the faces fall back to the ones Windows 10 has."""

    def test_the_headless_has_no_display_face(self):
        self.assertEqual(family(), "Segoe UI")
        self.assertEqual(text_family(), "Segoe UI")
        self.assertEqual(mono(), "Consolas")
        # The split is a size rule, not only a pair of names: headless
        # Windows answers the same family for both, so this is what pins it.
        self.assertFalse(T.display_size(T.BODY))
        self.assertFalse(T.display_size(T.LABEL))
        self.assertTrue(T.display_size(T.TITLE))
        self.assertTrue(T.display_size(T.HERO))


class CrispTest(unittest.TestCase):
    """The two rules a probe of the drawn rows settled: stroke and ramp."""

    def test_an_icon_stroke_is_a_whole_row_at_its_size(self):
        self.assertEqual(stroke_for(13), 1)     # a 1.6 px stroke read two
        self.assertEqual(stroke_for(18), 1)
        self.assertEqual(stroke_for(23), 2)
        self.assertEqual(stroke_for(48), 3)

    def test_a_lit_corner_walks_the_corners_own_arc(self):
        points = lit_corner_points(0, 0, 14, 1.0)
        xs, ys = points[0::2], points[1::2]
        self.assertEqual(len(points), 14)        # six segments, seven points
        for x, y in zip(xs, ys, strict=True):
            self.assertAlmostEqual(math.hypot(x - 14, y - 14), 13.0)
        self.assertAlmostEqual(xs[0], 1.0)       # the left end, one in
        self.assertAlmostEqual(ys[0], 14.0)
        self.assertAlmostEqual(xs[-1], 14.0)     # the top end, one in
        self.assertAlmostEqual(ys[-1], 1.0)

    def test_the_light_clears_the_border_it_runs_over(self):
        corner, spans = T.lit_edge_points(464, 14)
        for x, y in zip(corner[0::2], corner[1::2], strict=True):
            self.assertAlmostEqual(math.hypot(x - 14, y - 14), 12.0)
        self.assertAlmostEqual(spans[0][0], 14.0)          # the tangent point
        self.assertAlmostEqual(spans[-1][1], 464 - 14 + 0.6)

    def test_the_light_ends_as_the_border(self):
        end = T.lit_mix(T.EDGE, T.TEXT, T.ACCENT, 1.0)
        self.assertEqual(end, T.EDGE.lower())
        self.assertNotEqual(T.lit_mix(T.EDGE, T.TEXT, T.ACCENT, 0.0), end)

    def test_a_card_takes_a_step_every_sixteen_pixels(self):
        self.assertEqual(glow_steps(900), 57)
        self.assertEqual(glow_steps(40), 14)    # a small card's floor
        self.assertEqual(glow_steps(4000), 64)  # a big card's ceiling


class CrestTest(unittest.TestCase):
    """The mark's glint rides the crown, from one shoulder to the other."""

    def test_a_glint_walks_the_crest_from_shoulder_to_shoulder(self):
        crest = [(10.0, 20.0), (20.0, 10.0), (30.0, 20.0)]
        self.assertEqual(crest_point(crest, 0.0), (10.0, 20.0))
        self.assertEqual(crest_point(crest, 1.0), (30.0, 20.0))
        peak = crest_point(crest, 0.5)          # halfway along, at the peak
        self.assertAlmostEqual(peak[0], 20.0)
        self.assertAlmostEqual(peak[1], 10.0)
        # A pass never leaves the crest: u is clamped to its two shoulders.
        self.assertEqual(crest_point(crest, -1.0), crest_point(crest, 0.0))
        self.assertEqual(crest_point(crest, 2.0), crest_point(crest, 1.0))

    def test_the_glint_pushes_into_the_hood_not_below_it(self):
        """A vertical push left the halo's gold 2 px outside the shoulders.

        The halo is inside the hood when its centre is further from every
        edge than its radius, on the inward side: a crossings test is not
        enough, because at the peak the halo's top point sits on a vertex
        and its ray is counted by neither of the two edges that meet.
        """
        crest = markart.crest(52)
        body = [(px * 52.0 / 256.0, py * 52.0 / 256.0)
                for px, py in markart.BODY]
        radius = GLINT_SIZES[0] / 2.0
        for u in (0.0, 0.25, 0.5, 0.75, 1.0):
            x, y = crest_point(crest, u, GLINT_INSET)
            for i, a in enumerate(body):
                nx, ny = inward(a, body[(i + 1) % len(body)])
                self.assertGreaterEqual(
                    (x - a[0]) * nx + (y - a[1]) * ny, radius,
                    "a pass spills the halo at u=%.2f" % u)


class ElevationTest(unittest.TestCase):
    """The card's outline keeps its corners and its radius at every size."""

    def test_a_rounded_outline_is_the_outline_it_asks_for(self):
        x1, y1, x2, y2, r = 3, 4, 203, 124, 14
        points = rounded_points(x1, y1, x2, y2, r)
        xs, ys = points[0::2], points[1::2]
        self.assertEqual(len(points), 72)             # eight segments a corner
        # Every point is the radius from its own corner's centre, by index:
        # the walk starts on the top edge and goes round counter-clockwise.
        centres = ((x1 + r, y1 + r), (x1 + r, y2 - r),
                   (x2 - r, y2 - r), (x2 - r, y1 + r))
        for index, (x, y) in enumerate(zip(xs, ys, strict=True)):
            cx, cy = centres[index // 9]
            self.assertAlmostEqual(math.hypot(x - cx, y - cy), r, places=9)
        # The top edge is straight from one tangent point to the other.
        top = [x for x, y in zip(xs, ys, strict=True) if y == y1]
        self.assertAlmostEqual(min(top), x1 + r)
        self.assertAlmostEqual(max(top), x2 - r)
        # It is one simple loop round the box, with the area it should be.
        area = sum(xs[i] * ys[(i + 1) % 36] - xs[(i + 1) % 36] * ys[i]
                   for i in range(36)) / 2.0
        exact = (x2 - x1) * (y2 - y1) - (4 - math.pi) * r * r
        self.assertAlmostEqual(abs(area), exact, delta=exact * 1e-3)

    def test_a_rounded_outline_clamps_its_radius(self):
        points = rounded_points(0, 0, 40, 20, 99)
        self.assertAlmostEqual(points[0], 10.0)      # half the short side
        self.assertAlmostEqual(points[1], 0.0)
        self.assertEqual(rounded_points(0, 0, 10, 10, 0),
                         [0, 0, 10, 0, 10, 10, 0, 10])   # a plain rectangle

class RawSizeTest(unittest.TestCase):
    """A raw type size outside the ladder fails the build, not a review.

    The check parses the code, so it sees a size on a continuation line
    too, and it only looks at the calls that set type: the icons' own
    `size=` and the radar's geometry are not type and stay free.
    """

    TYPED = ("label", "fit", "Label", "Pill", "Button", "create_text")
    POSITIONAL = ("label", "fit")

    def test_no_raw_type_size_outside_the_ladder(self):
        root = pathlib.Path(__file__).resolve().parent.parent / "vanta"
        for path in sorted(root.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "attr", None)
                if name not in self.TYPED:
                    continue
                if name in self.POSITIONAL and len(node.args) > 2:
                    self.assertNotIsInstance(
                        node.args[2], ast.Constant,
                        "%s: a raw %s size" % (path.name, name))
                for keyword in node.keywords:
                    where = "%s: a raw %s" % (path.name, keyword.arg)
                    if keyword.arg in ("size", "font_size"):
                        self.assertNotIsInstance(keyword.value,
                                                 ast.Constant, where)
                    elif keyword.arg == "font":
                        value = keyword.value
                        if isinstance(value, ast.Tuple) and len(value.elts) > 1:
                            self.assertNotIsInstance(value.elts[1],
                                                     ast.Constant, where)


if __name__ == "__main__":
    unittest.main()
