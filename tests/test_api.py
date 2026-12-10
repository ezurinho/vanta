import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.world import World

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704}


def api_for(world):
    actions = {"brawler": "bull", "attack": lambda *a, **k: None,
               "super": lambda *a, **k: None, "gadget": lambda *a, **k: None,
               "hypercharge": lambda *a, **k: None,
               "enemy_goal_center": (640.0, 23.0),
               "enemy_goal": (540, 0, 740, 46),
               "gadget_ready": False, "super_ready": False, "hypercharge_ready": False}
    return PlaystyleAPI(world, {"bull": dict(BULL)}, actions, mode="gem_grab")


class EnemyHealthTest(unittest.TestCase):
    def test_enemy_health_is_aligned_with_enemy_data(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)
        w.enemies = [Rect(700, 400, 744, 444), Rect(900, 400, 944, 444)]
        w.enemy_hp = [0.25, None]
        g = api_for(w).globals()
        self.assertEqual(g["enemy_health"], [0.25, None])
        self.assertEqual(len(g["enemy_data"]), 2)


class LiveDodgeLeadTest(unittest.TestCase):
    def test_a_shell_led_by_the_predictor_is_a_threat_at_its_real_point(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)      # centre (640, 540)
        api = api_for(w)
        # 180 ms ahead of a shell 95 px above the body, falling at 648 px/s:
        # at the predicted point it is below the body and moving away, so only
        # an API that undoes the lead sees the threat.
        api.actions["predicted_shots"] = [{"x": 640.0, "y": 561.6,
                                           "vx": 0.0, "vy": 648.0,
                                           "radius": 6.0}]
        move = api._dodge_vector(w)
        self.assertIsNotNone(move)
        self.assertGreater((move[0] ** 2 + move[1] ** 2) ** 0.5, 0.5)


class CombatViewTest(unittest.TestCase):
    def test_best_target_and_super_are_exposed(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)
        w.enemies = [Rect(700, 400, 744, 444), Rect(1000, 400, 1044, 444)]
        w.enemy_hp = [0.3, 0.9]
        api = api_for(w)
        view = api.globals()
        self.assertIsNotNone(view["best_target"])
        self.assertLess(view["best_target"]["distance"], 0.30)
        self.assertFalse(view["super_shot"]["fire"])
        self.assertEqual(view["super_shot"]["reason"], "super not ready")

        api.actions["super_ready"] = True
        view = api.globals()
        self.assertTrue(view["super_shot"]["fire"])
        self.assertGreaterEqual(view["super_shot"]["chance"], 0.6)


class BallVelocityTest(unittest.TestCase):
    def test_velocity_comes_from_two_samples(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)
        w.ball = (110.0, 100.0)
        api = api_for(w)
        api.actions["ball_history"] = [(0.0, (100.0, 100.0)), (0.1, (110.0, 100.0))]
        velocity = api.globals()["ball_velocity"]
        self.assertAlmostEqual(velocity[0], 100.0, delta=0.5)
        self.assertAlmostEqual(velocity[1], 0.0, delta=0.5)

    def test_no_history_is_zero_not_an_error(self):
        w = World(width=1280, height=720)
        api = api_for(w)
        self.assertEqual(api.globals()["ball_velocity"], (0.0, 0.0))


class SlideTest(unittest.TestCase):
    def test_move_towards_does_not_walk_into_a_wall(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 300, 680, 380)      # centre (640, 340)
        w.walls = [Rect(560, 200, 720, 260)]     # a wall directly above
        g = api_for(w).globals()

        move = g["move_towards"]((640, 120))
        self.assertNotEqual((round(move[0], 3), round(move[1], 3)), (0.0, -75.0),
                            "straight up is the wall")
        self.assertFalse(g["is_path_blocked"](g["player_data"], move, g["walls"], 40),
                         "the chosen direction has to be free")

    def test_open_ground_keeps_the_straight_line(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 300, 680, 380)
        g = api_for(w).globals()
        move = g["move_towards"]((640, 100))
        self.assertAlmostEqual(move[0], 0.0, places=6)
        self.assertAlmostEqual(move[1], -75.0, places=0)


class DodgeVectorTest(unittest.TestCase):
    def test_the_api_exposes_the_normalized_dodge(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)
        api = api_for(w)
        api.actions["incoming_shots"] = [
            {"x": 300.0, "y": 540.0, "vx": 1500.0, "vy": 0.0,
             "radius": 8.0}]
        direction = api.globals()["dodge_vector"]()
        self.assertIsNotNone(direction)
        self.assertGreater(abs(direction[1]), 0.5)


class BallApiTest(unittest.TestCase):
    def test_point_at_tiles_is_that_many_tiles_away(self):
        w = World(width=1280, height=720)
        g = api_for(w).globals()
        self.assertEqual(g["point_at_tiles"]((100.0, 100.0), 0.0, -5.0),
                         (100.0, 100.0 - 5 * w.tile_px))
        self.assertIsNone(g["point_at_tiles"](None, 0.0, -5.0))

    def test_the_kick_aims_past_the_ball_at_the_goal(self):
        # Aiming at the ball itself kicks it nowhere.
        w = World(width=1280, height=720)
        w.player = Rect(600, 600, 680, 680)
        w.ball = (640.0, 660.0)
        kick = api_for(w).globals()["ball_kick_point"]()
        self.assertIsNotNone(kick)
        self.assertAlmostEqual(kick[0], 640.0, places=6)
        self.assertLess(kick[1], 660.0, "the aim has to go towards the goal, up")

    def test_without_a_ball_there_is_no_kick_point(self):
        w = World(width=1280, height=720)
        self.assertIsNone(api_for(w).globals()["ball_kick_point"]())


class GemApiTest(unittest.TestCase):
    def test_find_gem_returns_the_nearest_and_none_when_empty(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 600, 680, 680)
        api = api_for(w)
        self.assertIsNone(api.globals()["find_gem"]())

        w.gems = [Rect(900, 300, 940, 340), Rect(700, 620, 740, 660)]
        gem = api_for(w).globals()["find_gem"]()
        self.assertEqual(gem, (720.0, 640.0))


class EnemyMovementTest(unittest.TestCase):
    def test_the_paid_clients_third_argument_is_accepted(self):
        # The shipped Showdown playstyle calls
        # `enemy_movement(enemy, player, (dx, dy))`: 300 frames of
        # TypeError, no movement and no attack before this test.
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)
        api = api_for(w)
        tracks = [((840.0, 540.0), [(0.0, (800.0, 540.0)),
                                     (0.2, (830.0, 540.0))])]
        api.actions["enemy_tracks"] = tracks
        movement = api.globals()["compute_enemy_movement"]((840.0, 540.0), (640.0, 540.0),
                                                   (75.0, 0.0))
        self.assertAlmostEqual(movement[0], 150.0, delta=1.0)
        self.assertAlmostEqual(movement[1], 0.0, delta=1e-6)


class HoldAtTheBallTest(unittest.TestCase):
    """The engine, not the playstyle, decides there is no hold at a ball."""

    def api(self, mode, ball=(640.0, 380.0)):
        # Three tiles from the body: outside `hold_point`'s at-the-feet rule,
        # so only the mode gate can make this None.
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)
        w.ball = ball
        return PlaystyleAPI(w, {"bull": dict(BULL)}, {"brawler": "bull"},
                             mode=mode)

    def test_a_ball_at_the_carrier_is_not_a_hold(self):
        # Brawl Ball, Basket Brawl, Volley Brawl and Hold the Trophy all win
        # by pushing the same ball: three tiles short of it is its own feet.
        for mode in ("brawl_ball", "basket_brawl", "volley_brawl",
                     "hold_the_trophy"):
            self.assertIsNone(self.api(mode).globals()["hold_point"], mode)

    def test_the_engine_also_refuses_a_loose_ball_at_the_feet(self):
        # The at-the-feet rule is `hold_point`'s, in the engine and not here;
        # the ball modes are the ones whose objective is that ball.
        for mode in ("brawl_ball", "basket_brawl", "volley_brawl",
                     "hold_the_trophy"):
            near = self.api(mode, ball=(640.0, 520.0)).globals()["hold_point"]
            self.assertIsNone(near, mode)

    def test_a_zone_is_still_held_short_of_the_ground(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 500, 680, 580)
        w.zones = [Rect(640, 200, 720, 260)]
        point = PlaystyleAPI(w, {"bull": dict(BULL)}, {"brawler": "bull"},
                              mode="hot_zone").globals()["hold_point"]
        self.assertIsNotNone(point)
        self.assertGreater(point[1], 230.0, "short of the zone, not on it")
        self.assertLess(point[1], 540.0, "on this side of the body")


if __name__ == "__main__":
    unittest.main()
