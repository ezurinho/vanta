import math
import unittest

from vanta.core.sim import STANDOFF, SimDetector
from vanta.core.vision import BALL, ENEMY, GEM, SAFE, TEAMMATE, ZONE, build_world


def classes(dets):
    return [d.cls for d in dets]


class SimTest(unittest.TestCase):
    def test_a_body_does_not_walk_into_a_wall(self):
        # The wall above the Heist safe: a body below it, pushing straight
        # up for a second, stops at its face instead of standing inside.
        sim = SimDetector("heist")
        sim.player = [640.0, 340.0]
        for _ in range(60):
            sim.advance((0.0, -75.0))
        self.assertLess(sim.player[1], 340.0)
        # The bottom face of the wall above the safe, a hair clear: the body
        # rests on it and does not enter the wall.
        rest = 280.0 + sim.body_radius + SimDetector.HAIR
        self.assertAlmostEqual(sim.player[1], rest, delta=0.2)
        sim.advance((0.0, -75.0))
        self.assertAlmostEqual(sim.player[1], rest, delta=0.2)
        self.assertFalse(sim._in_wall(sim.player))

    def test_a_body_slides_along_the_wall_face(self):
        # One axis blocked must not freeze the other: a body walking up and
        # right into the wall's bottom face still moves right. It starts
        # below the face, because a body inside the inflated box is a bug of
        # its own (the strict test in the case above).
        sim = SimDetector("heist")
        sim.player = [630.0, 330.0]
        start = sim.player[0]
        for _ in range(40):
            sim.advance((60.0, -50.0))
        # It slides to the wall's end: the free walk is ~128 px, so 20 would
        # pass for a body that barely moved.
        self.assertGreater(sim.player[0], start + 60.0)
        self.assertFalse(sim._in_wall(sim.player))

    def test_a_body_inside_a_wall_leaves_by_the_nearest_face(self):
        # A bad PLAYER read can hand the sandbox a centre inside a wall:
        # it must leave by the nearest face, never be pushed through it.
        # A still step on purpose: a downward step would make the old
        # slide/clamp pick the bottom face by itself, so only a body that is
        # not moving exercises `_push_out`.
        sim = SimDetector("heist")
        sim.player = [640.0, 260.0]
        for _ in range(60):
            sim.advance((0.0, 0.0))
        self.assertFalse(sim._in_wall(sim.player))
        self.assertGreater(sim.player[1], 280.0)
        self.assertLess(abs(sim.player[1] - (280.0 + sim.body_radius + sim.HAIR)), 0.2)

    def test_showdown_has_no_respawn_and_no_teammate(self):
        # The same two bodies used to respawn forever, so three 150 s runs read
        # 149 kills, and the "teammate" was a body Solo Showdown cannot have.
        sim = SimDetector("showdown_solo")
        self.assertGreaterEqual(sim.mate_dead, 1e9)
        self.assertLessEqual(sim.mate_hp, 0.0)
        sim.enemy_dead = [3.0, 3.0]
        sim.enemy_hp = [0.0, 0.0]
        for _ in range(600):
            sim.advance((0.0, 0.0))
        self.assertTrue(sim.finished)
        self.assertTrue(sim.won)

    def test_a_dead_player_is_out_of_showdown(self):
        sim = SimDetector("showdown_solo")
        sim.hp = -1.0     # hurt past zero: the heal must not revive it first
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.finished)
        self.assertFalse(sim.won)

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

    def test_walking_onto_a_gem_collects_it(self):
        sim = SimDetector("gem_grab")
        sim.player = list(sim.gems[0])
        sim.advance((0.0, 0.0))
        self.assertEqual(len(sim.gems), 2)
        self.assertEqual(sim.collected, 1)
        self.assertEqual(classes(sim.detect()).count(GEM), 2)

    def test_gems_come_back(self):
        sim = SimDetector("gem_grab")
        sim.player = list(sim.gems[0])
        sim.advance((0.0, 0.0))
        sim.player = [100.0, 600.0]
        for _ in range(200):
            sim.advance((0.0, 0.0))
        self.assertEqual(len(sim.gems), 3)

    def test_an_attack_kills_the_nearest_enemy_and_it_respawns(self):
        sim = SimDetector("gem_grab")
        # Knife range: three shots travel 40 px and land before the walk
        # takes the body out of the way.
        sim.player = [sim.enemies[0][0] - 20.0, sim.enemies[0][1] + 35.0]
        for _ in range(3):
            sim.advance((0.0, 0.0), attacked=True)
        for _ in range(30):
            sim.advance((0.0, 0.0))
        self.assertEqual(sim.enemy_hp[0], 0.0)
        self.assertGreater(sim.enemy_dead[0], 0.0)
        self.assertAlmostEqual(sim.damage_dealt, 1.02)
        self.assertEqual(classes(sim.detect()).count(ENEMY), 1,
                         "a dead enemy must leave the frame")
        for _ in range(200):                      # more than three seconds
            sim.advance((0.0, 0.0))
        self.assertEqual(sim.enemy_hp[0], 1.0)
        self.assertEqual(classes(sim.detect()).count(ENEMY), 2)

    def test_an_attack_does_not_hit_through_a_wall(self):
        sim = SimDetector("gem_grab")
        sim.enemy_base[0] = [480.0, 380.0]
        sim.enemies[0] = [480.0, 380.0]
        sim.player = [400.0, 380.0]          # the 430..474 wall is between them
        for _ in range(3):
            sim.advance((0.0, 0.0), attacked=True)
        for _ in range(30):
            sim.advance((0.0, 0.0))
        self.assertEqual(sim.enemy_hp[0], 1.0)

    def test_an_enemy_leads_a_walking_body(self):
        # The shell is aimed where the walk will be, not where the body is:
        # aiming at the body is what made every straight line safe, so the
        # bench could not score a dodge at all.
        sim = SimDetector("gem_grab")
        sim.enemy_chase = False
        sim.player = [400.0, 500.0]
        for _ in range(40):
            # Left, away from the 430..474 wall: walking right puts the wall
            # on the line and the enemy never gets to fire at all.
            sim.advance((-75.0, 0.0))
        self.assertTrue(sim.enemy_shots, "the enemy fires at the body below")
        shot = sim.enemy_shots[0]
        body = (sim.player[0], sim.player[1])
        at_body = math.atan2(body[1] - shot[1], body[0] - shot[0])
        aimed = math.atan2(shot[3], shot[2])
        # Walking left puts the lead to the left of the body: the angle to it
        # is wider, because the shell leaves ahead of the walk.
        self.assertGreater(aimed, at_body + 0.05)

    def test_a_dead_enemy_cannot_shoot(self):
        sim = SimDetector("gem_grab")
        sim.player = [sim.enemies[0][0] - 30.0, sim.enemies[0][1] + 80.0]
        sim.enemy_hp[0] = 0.0
        sim.enemy_dead[0] = 3.0
        for _ in range(120):
            sim.advance((0.0, 0.0))
        self.assertGreater(sim.hp, 0.99)
        self.assertEqual(sim.damage_taken, 0.0)

    def test_a_nearby_enemy_closes_in_and_holds_a_standoff(self):
        sim = SimDetector("gem_grab")
        sim.player = [300.0, 600.0]
        sim.enemy_base = [[700.0, 600.0]]
        sim.enemies = [[700.0, 600.0]]
        sim.enemy_hp = [1.0]
        sim.enemy_dead = [0.0]
        for _ in range(120):
            sim.advance((0.0, 0.0))
        gap = math.hypot(sim.enemies[0][0] - 300.0, sim.enemies[0][1] - 600.0)
        self.assertLess(gap, 400.0)
        self.assertGreaterEqual(gap, STANDOFF - 30.0)

    def test_there_is_a_teammate_on_screen(self):
        sim = SimDetector("gem_grab")
        self.assertIn(TEAMMATE, classes(sim.detect()))
        world = build_world(sim.detect(), 1280, 720)
        self.assertEqual(len(world.teammates), 1)

    def test_a_teammate_shoots_the_enemy_it_can_see(self):
        sim = SimDetector("gem_grab")
        sim.enemy_base = [[640.0, 360.0]]
        sim.enemies = [[640.0, 360.0]]
        sim.enemy_hp = [1.0]
        sim.enemy_dead = [0.0]
        sim.mate = [640.0, 500.0]
        sim.player = [200.0, 600.0]
        for _ in range(120):
            sim.advance((0.0, 0.0))
        self.assertLess(sim.enemy_hp[0], 1.0)

    def test_an_enemy_can_shoot_the_teammate(self):
        sim = SimDetector("gem_grab")
        sim.player = [1200.0, 100.0]
        sim.mate = [460.0, 600.0]
        sim.enemy_base = [[600.0, 600.0]]
        sim.enemies = [[600.0, 600.0]]
        sim.enemy_hp = [1.0]
        sim.enemy_dead = [0.0]
        for _ in range(150):
            sim.advance((0.0, 0.0))
        self.assertLess(sim.mate_hp, 1.0)
        self.assertEqual(sim.damage_taken, 0.0)

    def test_a_dead_player_is_not_worth_shooting(self):
        # The corpse stayed a threat: enemies walked to it and their bullets
        # were discarded on arrival, so standing beside a dead body was safe.
        sim = SimDetector("gem_grab")
        sim.player = [300.0, 600.0]
        sim.hp = 0.0
        sim.mate = [1100.0, 120.0]
        sim.enemy_base = [[340.0, 600.0]]
        sim.enemies = [[340.0, 600.0]]
        sim.enemy_hp = [1.0]
        sim.enemy_dead = [0.0]
        for _ in range(180):
            sim.advance((0.0, 0.0))
        self.assertEqual(sim.damage_taken, 0.0)
        self.assertGreaterEqual(sim.hp, 0.0)

    def test_an_enemy_shoots_a_still_player(self):
        # Damage has to come from a bullet that arrives: the old proximity
        # drain could not be dodged and made every fight a timer.
        sim = SimDetector("gem_grab")
        sim.mate = [1200.0, 100.0]      # the fight is the player's, not the mate's
        sim.player = [300.0, 600.0]
        sim.enemy_base = [[460.0, 600.0]]
        sim.enemies = [[460.0, 600.0]]
        sim.enemy_hp = [1.0]
        sim.enemy_dead = [0.0]
        for _ in range(150):
            sim.advance((0.0, 0.0))
        self.assertLess(sim.hp, 1.0)
        self.assertGreater(sim.damage_taken, 0.0)

    def test_player_stays_inside_the_field(self):
        sim = SimDetector()
        for _ in range(600):
            sim.advance((-75.0, -75.0))
        self.assertGreaterEqual(sim.player[0], 36)
        self.assertGreaterEqual(sim.player[1], 96)


class OutcomeTest(unittest.TestCase):
    def test_two_goals_finish_a_win(self):
        sim = SimDetector("brawl_ball")
        sim.goals = 2
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.finished)
        self.assertTrue(sim.won)
        self.assertEqual(sim.result, "win")

    def test_a_scoreless_clock_timeout_is_open_not_a_loss(self):
        sim = SimDetector("brawl_ball")
        sim.duration = 0.0
        sim.advance((0.0, 0.0))
        self.assertTrue(sim.finished)
        self.assertFalse(sim.won)
        self.assertEqual(sim.result, "open")

    def test_a_one_goal_clock_timeout_is_a_win(self):
        sim = SimDetector("brawl_ball")
        sim.goals = 1
        sim.duration = 0.0
        sim.advance((0.0, 0.0))
        self.assertEqual(sim.result, "win")

    def test_a_bounty_timeout_uses_kills_and_deaths(self):
        lead = SimDetector("bounty")
        lead.kills, lead.deaths, lead.duration = 2, 0, 0.0
        lead.advance((0.0, 0.0))
        self.assertEqual(lead.result, "win")

        behind = SimDetector("bounty")
        behind.kills, behind.deaths, behind.duration = 0, 2, 0.0
        behind.advance((0.0, 0.0))
        self.assertEqual(behind.result, "loss")

        tied = SimDetector("bounty")
        tied.kills, tied.deaths, tied.duration = 1, 1, 0.0
        tied.advance((0.0, 0.0))
        self.assertEqual(tied.result, "open")


if __name__ == "__main__":
    unittest.main()
