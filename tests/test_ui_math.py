"""The pure arithmetic behind the stage and the type ladder.

No Tk and no timer: the wordmark's centring and fit, and the ladder's
order, are settled with numbers here rather than with a screenshot.
"""
import pathlib
import re
import unittest

from vanta import theme as T
from vanta.ui_widgets import wordmark_size, wordmark_span


def linear(pixels_per_point):
    """A font whose line grows exactly with its points."""
    return lambda size: size * pixels_per_point


class WordmarkTest(unittest.TestCase):
    def test_the_span_centres_the_tracked_word(self):
        widths = [22, 21, 24, 19, 22]
        start = wordmark_span(150.0, widths, 1.4)
        end = start + sum(widths) + 1.4 * (len(widths) - 1)
        self.assertAlmostEqual(start, 300.0 - end, places=3)

    def test_no_tracking_is_the_plain_centre(self):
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

    def test_a_taller_room_never_grows_past_the_base(self):
        self.assertEqual(wordmark_size(200, linear(1.6), 30), 30)


class LadderTest(unittest.TestCase):
    def test_the_ladder_rises(self):
        ladder = [T.EYEBROW, T.SMALL, T.BODY, T.LABEL, T.TITLE, T.DISPLAY,
                  T.METRIC, T.HERO]
        self.assertEqual(ladder, sorted(ladder))
        self.assertEqual(len(set(ladder)), len(ladder))


class RawSizeTest(unittest.TestCase):
    def test_no_raw_type_size_outside_the_ladder(self):
        root = pathlib.Path(__file__).resolve().parent.parent / "vanta"
        pattern = re.compile(r"font=\((?:UI|MONO|FONT), \d|font_size=\d")
        for path in sorted(root.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            hit = pattern.search(source)
            self.assertIsNone(hit, "%s: %s" % (path.name,
                                             hit and hit.group(0)))


if __name__ == "__main__":
    unittest.main()
