"""Projectile tracker and its TOML settings, without a capture or a window."""
import os
import tempfile
import unittest

from vanta.core.projectiles import ProjectileTracker, TrackerConfig, load_config


class ConfigTest(unittest.TestCase):
    def test_bundled_toml_loads(self):
        config = load_config()
        self.assertEqual(config.tracker.max_track_ms, 900.0)
        self.assertEqual(config.dodge.samples, 16)
        self.assertEqual(config.dodge.max_reaction_ms, 0.0)
        self.assertEqual(config.dodge.reaction_window_ms, 450.0)
        self.assertEqual(config.dodge.distance_margin, 0.0)
        self.assertEqual(config.dodge.threat_priority, "worst")
        self.assertEqual(config.dodge.cooldown_ms, 0.0)
        self.assertEqual(config.classical.hue_ranges[0], (0, 12))
        self.assertEqual(config.classical.min_fill, 0.46)
        self.assertEqual(config.classical.first_fill, 0.58)
        self.assertEqual(config.classical.max_speed, 4.0)
        self.assertEqual(config.classical.min_motion, 0.10)

    def test_an_explicit_toml_is_read(self):
        text = """
[tracker]
match_distance = 0.22
max_track_ms = 400

[dodge]
samples = 8
"""
        handle = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False,
                                             encoding="utf-8")
        try:
            handle.write(text)
            handle.close()
            config = load_config(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(config.tracker.match_distance, 0.22)
        self.assertEqual(config.tracker.max_track_ms, 400.0)
        self.assertEqual(config.dodge.samples, 8)

    def test_a_missing_explicit_toml_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            load_config("/no/such/projectiles.toml")

    def test_an_unknown_threat_priority_is_rejected(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False,
                                             encoding="utf-8")
        try:
            handle.write("[dodge]\nthreat_priority = 'nearest'\n")
            handle.close()
            with self.assertRaises(ValueError):
                load_config(handle.name)
        finally:
            os.unlink(handle.name)


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.tracker = ProjectileTracker(TrackerConfig(), clock=lambda: 0.0)

    def test_two_frames_give_velocity(self):
        self.tracker.update([{"x": 0.20, "y": 0.50}], now=0.0)
        tracks = self.tracker.update([{"x": 0.30, "y": 0.50}], now=0.1)
        self.assertEqual(len(tracks), 1)
        self.assertAlmostEqual(tracks[0].vx, 1.0, places=6)
        self.assertAlmostEqual(tracks[0].vy, 0.0, places=6)

    def test_a_duplicate_frame_does_not_add_a_track(self):
        self.tracker.update([(0.20, 0.50)], now=0.0)
        first = self.tracker.update([(0.20, 0.50)], now=0.1)
        second = self.tracker.update([(0.20, 0.50)], now=0.2)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertTrue(second[0].duplicate)
        self.assertEqual(second[0].vx, 0.0)
        self.assertEqual(second[0].hits, 3)

    def test_an_opposite_detection_is_a_new_shell(self):
        self.tracker.update([(0.20, 0.50)], now=0.0)
        self.tracker.update([(0.30, 0.50)], now=0.1)
        tracks = self.tracker.update([(0.25, 0.50)], now=0.2)
        self.assertEqual(len(tracks), 2)

    def test_a_track_disappears_after_its_lifetime(self):
        tracker = ProjectileTracker(TrackerConfig(max_track_ms=200.0),
                                    clock=lambda: 0.0)
        tracker.update([(0.20, 0.50)], now=0.0)
        self.assertEqual(len(tracker.update([], now=0.1)), 1)
        self.assertEqual(len(tracker.predict(now=0.1)), 0)
        self.assertEqual(tracker.update([], now=0.3), [])

    def test_prediction_advances_by_the_configured_ms(self):
        self.tracker.update([(0.20, 0.50)], now=0.0)
        self.tracker.update([(0.30, 0.50)], now=0.1)
        predicted = self.tracker.predict(now=0.1)
        self.assertEqual(len(predicted), 1)
        self.assertAlmostEqual(predicted[0].x, 0.48, places=3)
        self.assertAlmostEqual(predicted[0].t_ms, 180.0, places=3)

    def test_prediction_reflects_off_a_wall(self):
        tracker = ProjectileTracker(TrackerConfig(min_speed=0.0),
                                    clock=lambda: 0.0)
        tracker.update([(0.60, 0.50)], now=0.0)
        tracker.update([(0.66, 0.50)], now=0.1)
        predicted = tracker.predict(now=0.1, walls=[(0.70, 0.0, 1.0, 1.0)])
        self.assertEqual(len(predicted), 1)
        self.assertGreaterEqual(predicted[0].bounces, 1)
        self.assertLess(predicted[0].x, 0.70)
        self.assertLess(predicted[0].vx, 0.0)

    def test_a_bounce_is_still_one_shell(self):
        tracker = ProjectileTracker(TrackerConfig(), clock=lambda: 0.0)
        tracker.update([(0.60, 0.50)], now=0.0)
        tracker.update([(0.69, 0.50)], now=0.15)
        tracks = tracker.update([(0.68, 0.50)], now=0.20,
                                walls=[(0.70, 0.0, 1.0, 1.0)])
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].hits, 3)
        self.assertLess(tracks[0].vx, 0.0)

    def test_prediction_can_ask_for_a_different_horizon(self):
        self.tracker.update([(0.20, 0.50)], now=0.0)
        self.tracker.update([(0.30, 0.50)], now=0.1)
        short = self.tracker.predict(now=0.1, horizon_ms=50.0)
        long = self.tracker.predict(now=0.1, horizon_ms=200.0)
        self.assertLess(short[0].x, long[0].x)

    def test_the_frame_edge_is_not_a_wall(self):
        self.tracker.update([(0.90, 0.50)], now=0.0)
        self.tracker.update([(0.95, 0.50)], now=0.1)
        predicted = self.tracker.predict(now=0.1)
        self.assertEqual(predicted[0].bounces, 0)
        self.assertGreater(predicted[0].x, 1.0)
        self.assertGreater(predicted[0].vx, 0.0)

    def test_a_stale_track_is_not_a_fresh_prediction(self):
        self.tracker.update([(0.20, 0.50)], now=0.0)
        self.tracker.update([(0.30, 0.50)], now=0.1)
        self.tracker.update([], now=0.2)
        self.assertEqual(self.tracker.predict(now=0.2, fresh=True), [])
        self.assertEqual(len(self.tracker.predict(now=0.2)), 1)


if __name__ == "__main__":
    unittest.main()
