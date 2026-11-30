"""Per-enemy tracking: every enemy keeps its own velocity.

A single shared history meant the brain led whichever enemy happened to be
closest, even when it was shooting at another one.
"""
import unittest

from brawl_wraith.api import PlaystyleAPI
from brawl_wraith.geometry import Rect
from brawl_wraith.loop import track_enemies
from brawl_wraith.world import World


def world(centres):
    w = World(width=1280, height=720)
    w.player = Rect(600, 600, 680, 680)
    w.enemies = [Rect(cx - 20, cy - 20, cx + 20, cy + 20) for cx, cy in centres]
    return w


def velocity(history):
    (t0, p0), (t1, p1) = history[0], history[-1]
    return ((p1[0] - p0[0]) / (t1 - t0), (p1[1] - p0[1]) / (t1 - t0))


class TrackTest(unittest.TestCase):
    def test_each_enemy_keeps_its_own_velocity(self):
        tracks, out = track_enemies([], world([(400, 300), (900, 300)]), 0.0)
        self.assertEqual(len(out), 2)
        tracks, out = track_enemies(tracks, world([(400, 300), (940, 300)]), 0.1)
        self.assertAlmostEqual(velocity(out[0][1])[0], 0.0, places=3)
        self.assertAlmostEqual(velocity(out[1][1])[0], 400.0, places=3)

    def test_a_vanished_enemy_is_dropped(self):
        tracks, _ = track_enemies([], world([(400, 300), (900, 300)]), 0.0)
        _tracks, out = track_enemies(tracks, world([(900, 300)]), 0.1)
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(out[0][0][0], 900.0)

    def test_a_reorder_does_not_swap_histories(self):
        tracks, _ = track_enemies([], world([(400, 300), (900, 300)]), 0.0)
        # The list comes back reversed and the enemy that moved is first.
        _tracks, out = track_enemies(tracks, world([(940, 300), (400, 300)]), 0.1)
        self.assertAlmostEqual(velocity(out[0][1])[0], 400.0, places=3)
        self.assertAlmostEqual(velocity(out[1][1])[0], 0.0, places=3)

    def test_a_respawn_starts_a_new_history(self):
        tracks, _ = track_enemies([], world([(400, 300)]), 0.0)
        _tracks, out = track_enemies(tracks, world([(900, 300)]), 0.1)
        self.assertEqual(len(out[0][1]), 1, "220 px in 0.1 s is not a step")


class ApiVelocityTest(unittest.TestCase):
    def test_the_api_reports_the_enemy_you_ask_about(self):
        w = world([(400, 300), (900, 300)])
        tracks, _ = track_enemies([], w, 0.0)
        _tracks, published = track_enemies(tracks, world([(400, 300), (940, 300)]), 0.1)
        api = PlaystyleAPI(w, {}, {"brawler": "bull", "enemy_tracks": published})
        globals_ = api.globals()

        still = globals_["compute_enemy_movement"]((400.0, 300.0), (640.0, 600.0))
        moving = globals_["compute_enemy_movement"]((940.0, 300.0), (640.0, 600.0))
        self.assertAlmostEqual(still[0], 0.0, places=3)
        self.assertAlmostEqual(moving[0], 400.0, places=3)


if __name__ == "__main__":
    unittest.main()
