import unittest

from brawl_wraith.sim import SimDetector
from brawl_wraith.vision import BALL, GEM, SAFE, ZONE, build_world


def classes(dets):
    return [d.cls for d in dets]


class SimTest(unittest.TestCase):
    def test_ball_mode_has_a_ball(self):
        dets = SimDetector("brawl_ball").detect()
        self.assertIn(BALL, classes(dets))

    def test_objectives_follow_the_mode(self):
        self.assertEqual(classes(SimDetector("gem_grab").detect()).count(GEM), 3)
        self.assertEqual(classes(SimDetector("heist").detect()).count(SAFE), 2)
        self.assertIn(ZONE, classes(SimDetector("hot_zone").detect()))

    def test_walking_onto_the_ball_picks_it_up(self):
        sim = SimDetector("brawl_ball")
        sim.player = [sim.ball[0], sim.ball[1] + 20]
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.carrying)
        world = build_world(sim.detect(), 1280, 720)
        self.assertIsNotNone(world.ball)
        self.assertIsNotNone(world.player_pos)

    def test_attack_kicks_the_ball_towards_the_goal(self):
        sim = SimDetector("brawl_ball")
        sim.carrying = True
        sim.ball = [640.0, 500.0]
        sim.advance((0.0, -1.0), attacked=True)
        self.assertFalse(sim.carrying)
        self.assertIsNotNone(sim.flight)

    def test_player_stays_inside_the_field(self):
        sim = SimDetector()
        for _ in range(600):
            sim.advance((-75.0, -75.0))
        self.assertGreaterEqual(sim.player[0], 36)
        self.assertGreaterEqual(sim.player[1], 96)


if __name__ == "__main__":
    unittest.main()
