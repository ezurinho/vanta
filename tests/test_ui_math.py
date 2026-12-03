"""The pure arithmetic behind the stage and the type ladder.

No Tk and no timer: the wordmark's centring and fit, and the ladder's
order, are settled with numbers here rather than with a screenshot.
"""
import unittest

from vanta import theme as T
from vanta.ui_widgets import wordmark_size, wordmark_span


class WordmarkTest(unittest.TestCase):
    def test_the_span_centres_the_tracked_word(self):
        widths = [22, 21, 24, 19, 22]
        start = wordmark_span(150.0, widths, 1.4)
        end = start + sum(widths) + 1.4 * (len(widths) - 1)
        self.assertAlmostEqual(start, 300.0 - end, places=3)

    def test_no_tracking_is_the_plain_centre(self):
        self.assertAlmostEqual(wordmark_span(100.0, [20, 20], 0.0), 80.0)

    def test_a_full_room_keeps_the_display_size(self):
        self.assertEqual(wordmark_size(48, 48, 30), 30)

    def test_a_larger_scale_shrinks_to_fit(self):
        fitted = wordmark_size(48, 72, 30)
        self.assertLess(fitted, 30)
        self.assertGreaterEqual(fitted, 10)

    def test_a_taller_room_never_grows_past_the_base(self):
        self.assertEqual(wordmark_size(200, 48, 30), 30)

    def test_a_flat_line_keeps_the_base(self):
        self.assertEqual(wordmark_size(48, 0, 30), 30)


class LadderTest(unittest.TestCase):
    def test_the_ladder_rises(self):
        ladder = [T.EYEBROW, T.SMALL, T.BODY, T.LABEL, T.TITLE, T.DISPLAY,
                  T.METRIC, T.HERO]
        self.assertEqual(ladder, sorted(ladder))
        self.assertEqual(len(set(ladder)), len(ladder))

    def test_the_roles_keep_their_place(self):
        self.assertLess(T.EYEBROW, T.BODY)
        self.assertLess(T.BODY, T.LABEL)
        self.assertLess(T.LABEL, T.TITLE)
        self.assertLess(T.TITLE, T.DISPLAY)
        self.assertLess(T.DISPLAY, T.METRIC)
        self.assertLess(T.METRIC, T.HERO)


if __name__ == "__main__":
    unittest.main()
