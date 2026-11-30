import math
import unittest

from brawl_wraith.humanize import ReactionBuffer, Tremor, curved_swipe


class ReactionTest(unittest.TestCase):
    def test_delay_is_within_bounds(self):
        buf = ReactionBuffer(120, 220, seed=1)
        emitted_at = None
        for ms in range(0, 600):
            out = buf.push((10.0, 0.0), float(ms))
            if out == (10.0, 0.0):
                emitted_at = ms
                break
        self.assertIsNotNone(emitted_at)
        self.assertGreaterEqual(emitted_at, 120)
        self.assertLessEqual(emitted_at, 220)

    def test_holds_last_command(self):
        buf = ReactionBuffer(100, 100, seed=2)
        self.assertEqual(buf.push((0.0, 0.0), 0.0), (0.0, 0.0))
        self.assertEqual(buf.push((75.0, 0.0), 10.0), (0.0, 0.0))
        self.assertEqual(buf.push((75.0, 0.0), 120.0), (75.0, 0.0))


class TremorTest(unittest.TestCase):
    def test_bounded_by_the_command(self):
        t = Tremor(amplitude=1.6, seed=3)
        for _ in range(500):
            x, y = t.apply((40.0, 0.0))
            self.assertLessEqual(math.hypot(x, y), 40.0 + 1e-6)

    def test_not_identical_frames(self):
        t = Tremor(2.0, seed=4)
        a = t.apply((50.0, 50.0))
        b = t.apply((50.0, 50.0))
        self.assertNotEqual(a, b)


class SwipeTest(unittest.TestCase):
    def test_endpoints_and_curve(self):
        pts = curved_swipe((0, 0), (100, 0), steps=10, seed=5)
        self.assertEqual(len(pts), 11)
        self.assertAlmostEqual(pts[0][0], 0, places=6)
        self.assertAlmostEqual(pts[-1][0], 100, places=6)
        # A bow means the midpoint is not exactly on the straight line.
        self.assertGreater(abs(pts[5][1]), 0.5)


if __name__ == "__main__":
    unittest.main()
