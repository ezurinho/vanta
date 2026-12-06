"""The pitch's enemy marks, without a Tk window.

Geometry and pairing are pure functions, so they can be checked here instead
of only through the headless selftest.
"""
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui.app import bar_boxes, ease_enemies, normalise_snap
from vanta.ui.ui_tokens import mark


class BarGeometryTest(unittest.TestCase):
    def test_the_bar_clears_the_halo_and_keeps_a_readable_size(self):
        for s in (0.39, 0.47, 1.2):
            track, fill = bar_boxes(100.0, 200.0, s, 0.5)
            self.assertLessEqual(track[3], 200.0 - 11.0)
            self.assertGreaterEqual(track[2] - track[0], 20.0)
            self.assertGreaterEqual(track[3] - track[1], 3.5)
            self.assertAlmostEqual(fill[2] - fill[0], (track[2] - track[0]) * 0.5)

    def test_the_fill_is_clamped(self):
        track, fill = bar_boxes(0.0, 0.0, 1.0, 3.0)
        self.assertAlmostEqual(fill[2] - fill[0], track[2] - track[0])
        _track, empty = bar_boxes(0.0, 0.0, 1.0, -1.0)
        self.assertEqual(empty[2], empty[0])

    def test_the_track_stays_centred_on_the_enemy(self):
        track, _fill = bar_boxes(120.0, 80.0, 1.0, 0.4)
        self.assertAlmostEqual((track[0] + track[2]) / 2.0, 120.0)


class EaseTest(unittest.TestCase):
    def test_a_reorder_keeps_health_on_its_enemy(self):
        out = ease_enemies([(400, 300, 0.25), (700, 350, 0.75)],
                           [(700, 350, 0.75), (400, 300, 0.25)])
        self.assertEqual([m[2] for m in out], [0.25, 0.75])

    def test_one_count_change_does_not_teleport_the_rest(self):
        out = ease_enemies([(400, 300, 0.25), (700, 350, 0.75)],
                           [(404, 300, 0.25)])
        self.assertEqual(len(out), 1)
        self.assertLess(abs(out[0][0] - 404.0), 10.0)
        self.assertEqual(out[0][2], 0.25)

    def test_a_new_enemy_appears_where_it_is(self):
        out = ease_enemies([(400, 300, 0.25)],
                           [(400, 300, 0.25), (900, 500, 1.0)])
        self.assertEqual(len(out), 2)
        self.assertEqual(out[1], (900.0, 500.0, 1.0))

    def test_a_mark_without_health_does_not_crash(self):
        out = ease_enemies([(400, 300, 0.25)], [(500, 300)])
        self.assertEqual(len(out), 1)
        self.assertIsNone(out[0][2])
        self.assertEqual(normalise_snap({"enemies": [(1, 2)]})["enemies"],
                         [(1.0, 2.0, None)])
        self.assertIsNone(mark((1, 2))[2])


if __name__ == "__main__":
    unittest.main()
