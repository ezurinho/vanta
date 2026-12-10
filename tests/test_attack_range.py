"""The shot's line of fire uses the projectile, not the body's radius.

A wall sliver a few pixels off the line used to discard a visible enemy
because `is_enemy_hittable` widened every wall by `body_radius * 0.35`.
"""
import os
import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.sandbox import load
from vanta.core.world import World

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "..", "playstyles")
UNIVERSAL = os.path.join(FOLDER, "universal.pyla")

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}


class Rec:
    def __init__(self):
        self.shots = []

    def actions(self):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": False,
            "hypercharge_ready": False,
            "attack": lambda **k: self.shots.append(k),
            "super": lambda *a, **k: None,
            "gadget": lambda *a, **k: None,
            "hypercharge": lambda *a, **k: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def world(walls=(), enemies=()):
    w = World(width=1280, height=720)
    w.player = Rect(600, 600, 680, 680)
    w.player_hp = 1.0
    w.walls = list(walls)
    w.enemies = list(enemies)
    w.enemy_hp = [1.0] * len(w.enemies)
    return w


def api_for(walls, rec=None, enemies=()):
    rec = rec or Rec()
    return PlaystyleAPI(world(walls, enemies), {"bull": dict(BULL)},
                        rec.actions(), mode="brawl_ball"), rec


# The shot runs from (640, 640) to (740, 640) along y = 640.
SLIVER = Rect(690, 648, 692, 680)     # 8 px below the line: grazes, no cover
COVER = Rect(690, 630, 692, 660)      # crosses the line: real cover


class ShotLineTest(unittest.TestCase):
    def test_a_sliver_eight_pixels_off_the_line_does_not_block(self):
        api, _rec = api_for([SLIVER])
        g = api.globals()
        self.assertTrue(g["is_enemy_hittable"]((640, 640), (740, 640),
                                               [SLIVER], "attack"))

    def test_a_wall_on_the_line_still_blocks(self):
        api, _rec = api_for([COVER])
        g = api.globals()
        self.assertFalse(g["is_enemy_hittable"]((640, 640), (740, 640),
                                                [COVER], "attack"))

    def test_the_universal_fires_past_the_sliver(self):
        rec = Rec()
        api, rec = api_for([SLIVER], rec,
                           enemies=[Rect(700, 600, 780, 680)])
        g = api.globals()
        g["best_target"] = {"x": 740.0 / 1280.0, "y": 640.0 / 720.0,
                            "hp": 1.0, "distance": 0.08, "score": 1.0,
                            "in_range": True, "threat": True}
        song = load(UNIVERSAL)
        song.run(g)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(rec.shots, "a visible enemy in range must be shot")


if __name__ == "__main__":
    unittest.main()
