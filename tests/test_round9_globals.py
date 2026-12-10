"""Build the playstyle globals and call the helpers a real file uses."""

import unittest

from vanta.core import api
from vanta.core.geometry import Rect
from vanta.core.world import World


class GlobalsTest(unittest.TestCase):
    def build(self):
        world = World(width=1000, height=1000)
        world.player = Rect(400, 400, 440, 440)
        world.enemies = [Rect(700, 700, 740, 740)]
        world.teammates = [Rect(300, 300, 340, 340)]
        world.walls = [Rect(500, 300, 560, 460)]
        world.bushes = [Rect(100, 100, 200, 200), Rect(300, 300, 400, 400)]
        world.ball = (420.0, 450.0)
        world.gems = [Rect(450, 450, 470, 470)]
        world.power_cubes = [Rect(600, 600, 620, 620)]
        world.spawnables = [Rect(900, 900, 920, 920)]
        world.enemy_spawnables = [Rect(700, 700, 740, 740)]
        world.gas = [Rect(0, 0, 100, 100)]
        world.areas = [Rect(800, 800, 900, 900)]
        world.pets = [Rect(350, 350, 370, 370)]
        world.field = type("Field", (), {"id": "map", "cols": 20, "rows": 20,
            "origin": (0, 0), "tile_px": 50})()
        calls = {"attack": 0, "super": 0, "gadget": 0, "hyper": 0}

        def hit(name):
            def call(*args, **kwargs):
                calls[name] += 1
            return call

        actions = {"brawler": "bull", "attack": hit("attack"),
                   "super": hit("super"), "gadget": hit("gadget"),
                   "hypercharge": hit("hyper"),
                   "enemy_goal": (900, 0, 1000, 100),
                   "ball_history": [(0.0, (1.0, 1.0)), (1.0, (3.0, 5.0))],
                   "enemy_tracks": [((700, 700), [(0.0, (700.0, 700.0)),
                                                  (1.0, (710.0, 705.0))])],
                   "incoming_shots": [{"x": 500, "y": 500, "vx": 1, "vy": 0}],
                   "predicted_shots": [{"x": 500, "y": 500, "vx": 1, "vy": 0}]}
        info = {"bull": {"safe_range": 210, "attack_range": 341,
                         "super_range": 704, "hold_attack": 1}}
        return api.PlaystyleAPI(world, info, actions), calls

    def test_globals_exposes_and_runs_the_helpers(self):
        play, calls = self.build()
        g = play.globals()
        self.assertEqual(g["brawler"], "bull")
        self.assertEqual(g["map_position"]()["map_size"], [20, 20])
        self.assertEqual(g["nearest_bush"]((110, 110))[0], (150, 150))
        self.assertEqual(g["future_position"]((0, 0), 1.0, (75, 0), 10)[0], 10.0)
        self.assertEqual(g["future_position"](None, 1, (1, 1), 1), (0.0, 0.0))
        self.assertEqual(g["get_distance"]((0, 0), (3, 4)), 5.0)
        self.assertEqual(g["constrain_enemy_prediction"]((-5, 2000)), (0.0, 1000))
        self.assertIsNone(g["constrain_enemy_prediction"](None))
        self.assertEqual(g["screen_to_joystick"](None), (0.0, 0.0))
        self.assertTrue(g["is_there_enemy"]([1]))
        self.assertTrue(g["must_brawler_hold_attack"]("bull"))
        self.assertFalse(g["must_brawler_hold_attack"]("eve"))
        self.assertIsInstance(g["time_now"](), float)
        self.assertIsInstance(g["random_int"](1, 2), int)
        self.assertIsInstance(g["get_random_movement"](), tuple)
        self.assertEqual(len(g["rotate_movement"]((1, 0), 0)), 2)
        self.assertEqual(len(g["player_data"]), 4)
        self.assertEqual(g["enemy_data"], [[700, 700, 740, 740]])
        self.assertEqual(g["teammate_data"], [[300, 300, 340, 340]])
        self.assertEqual(g["spawnables"], [[900, 900, 920, 920]])
        self.assertEqual(g["walls"], [[500, 300, 560, 460]])
        self.assertEqual(g["bushes"], [[100, 100, 200, 200], [300, 300, 400, 400]])
        self.assertFalse(g["is_in_bush"]((0, 0)))
        self.assertIsNotNone(g["get_actual_player_box"]([0, 0, 10, 10]))
        self.assertEqual(g["get_brawler_range"]("bull"), [3.5, 5.683333333333334,
                                                          11.733333333333333])
        self.assertIsNotNone(g["playbook"])
        self.assertIsNotNone(g["lane"])
        self.assertIsNotNone(g["retreat_point"])
        self.assertIsNone(g["hold_point"])

    def test_the_motion_paths_run(self):
        play, calls = self.build()
        g = play.globals()
        self.assertEqual(len(g["move_towards"]((900, 0))), 2)
        self.assertIsNotNone(g["find_path"]((900, 0)))
        self.assertEqual(g["find_path"](None), None)
        self.assertEqual(g["walk_tiles"]((500, 500)), g["walk_tiles"]((500, 500)))
        self.assertEqual(g["find_ball"](), (420.0, 450.0))
        self.assertEqual(len(g["ball_velocity"]), 2)
        self.assertEqual(len(g["compute_enemy_movement"]((700, 700))), 2)
        self.assertEqual(len(g["compute_enemy_movement"]((700, 700), (400, 400), 1)), 2)
        self.assertEqual(len(g["predict_attack_launch"]((0, 0), (10, 0), (0, 0))), 2)
        self.assertEqual(len(g["calculate_intercept_point"]((0, 0), (10, 0), (0, 0))), 2)
        self.assertTrue(g["is_enemy_hittable"]((0, 0), (10, 0), []))
        self.assertIsNotNone(g["get_hittable_aim_point"]((0, 0), (10, 0), []))
        # A clear line means the enemy can auto-aim at me; only a wall that
        # crosses the shot's own radius stops it.
        self.assertFalse(g["can_escape_auto_aim"]((700, 700), (0, 0), []))
        self.assertTrue(g["can_escape_auto_aim"](
            (700, 700), (0, 0), [(330, 0, 370, 720)]))
        self.assertEqual(len(g["find_closest_enemy"](
            [(700, 700, 740, 740)], (0, 0), [], "attack")), 2)
        self.assertEqual(g["attack"](), None)
        self.assertEqual(g["attack"](x=1, y=2), None)
        self.assertEqual(g["use_super"](1, 2), None)
        self.assertEqual(g["use_gadget"](1, 2), None)
        self.assertEqual(g["use_hypercharge"](), None)
        self.assertEqual(g["release_hold"](), None)

    def test_the_showdown_helpers_run(self):
        play, calls = self.build()
        g = play.globals()
        self.assertIn("in_gas", g["poison_gas_info"]((100, 100)))
        self.assertEqual(g["is_there_poison_gas"](), {"up": 0, "down": 0,
                                                       "left": 0, "right": 0})
        self.assertEqual(len(g["find_power_cubes"]()), 1)
        self.assertEqual(g["power_cube_to_collect"](), (610, 610))
        self.assertEqual(g["find_closest_enemy_spawnable"](
            [(700, 700, 740, 740)], (0, 0))[0], (720.0, 720.0))
        self.assertTrue(g["is_enemy_spawnable"]((700, 700, 740, 740)))
        self.assertFalse(g["is_enemy_spawnable"](None))
        points = g["entity_points"]()
        self.assertEqual(points["power_cube"], [{"x": 610, "y": 610}])
        self.assertEqual(points["spawnable"], [{"x": 910, "y": 910}])
        self.assertIsNone(g["escape_poison_gas"]())
        self.assertIsNone(g["dodge_point"]())
        self.assertIsNone(g["dodge_vector"]())


if __name__ == "__main__":
    unittest.main()
