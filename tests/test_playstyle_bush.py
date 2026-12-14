"""The bush camper holds cover, leaves gas and fights only what comes close."""

from __future__ import annotations

import os
import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.sandbox import load
from vanta.core.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYSTYLE = os.path.join(HERE, "..", "playstyles", "bush_camper.pyla")
BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}


class Rec:
    def __init__(self, super_ready=False):
        self.shots = []
        self.super_ready = super_ready

    def actions(self):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": self.super_ready,
            "hypercharge_ready": False,
            "attack": lambda **kw: self.shots.append(kw),
            "super": lambda *args, **kw: None,
            "gadget": lambda *args, **kw: None,
            "hypercharge": lambda *args, **kw: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def world(**kw):
    value = World(width=1280, height=720)
    value.player = Rect(600, 600, 680, 680)
    value.player_hp = 1.0
    value.bushes = [Rect(540, 540, 740, 740)]
    for key, item in kw.items():
        setattr(value, key, item)
    return value


def run(value, rec=None):
    rec = rec or Rec()
    song = load(PLAYSTYLE)
    api = PlaystyleAPI(value, {"bull": dict(BULL)}, rec.actions(),
                       mode="showdown_solo")
    globals_ = api.globals()
    movement = song.run(globals_)
    return song, movement, rec


class BushCamperTest(unittest.TestCase):
    def test_it_holds_the_bush_when_nothing_is_near(self) -> None:
        song, movement, rec = run(world())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(movement, (0.0, 0.0))
        self.assertEqual(rec.shots, [])

    def test_it_shoots_an_enemy_inside_the_attack_range(self) -> None:
        value = world(enemies=[Rect(700, 600, 780, 680)], enemy_hp=[1.0])
        song, _globals, rec = run(value)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(rec.shots, "a close enemy is a shot")
        self.assertAlmostEqual(rec.shots[0]["x"], 100.0, delta=1.0)
        self.assertAlmostEqual(rec.shots[0]["y"], 0.0, delta=1.0)

    def test_it_steps_away_from_the_gas_not_into_it(self) -> None:
        value = world(gas=[Rect(700, 0, 1280, 720)])
        song, movement, _rec = run(value)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(movement[0], 0.0,
                        "the gas is on the right; the step goes left")

    def test_a_far_enemy_does_not_pull_it_out_of_cover(self) -> None:
        value = world(enemies=[Rect(1100, 100, 1180, 180)], enemy_hp=[1.0])
        song, movement, _rec = run(value)
        self.assertEqual(song.exceptions, 0, song.last_error)
        # The body stays on its bush instead of walking at the far enemy.
        self.assertLess(abs(movement[0]), 40.0)


if __name__ == "__main__":
    unittest.main()
