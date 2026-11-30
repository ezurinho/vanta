"""The engine runs a real playstyle end to end, with no game and no model."""
import math
import os
import unittest

from brawl_wraith.api import PlaystyleAPI
from brawl_wraith.geometry import Rect
from brawl_wraith.sandbox import load, validate_movement
from brawl_wraith.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYSTYLE = os.path.join(HERE, "..", "playstyles", "ball_hawk.pyla")

BULL = {
    "safe_range": 210, "attack_range": 341, "super_range": 704, "speed": 800,
    "super_type": "charge", "attack_projectile_radius": 0,
    "ignore_walls_for_attacks": False, "hold_attack": 0,
}


def make_world(ball=None, enemies=(), walls=()):
    w = World(width=1280, height=720)
    w.player = Rect(600, 500, 680, 580)
    w.ball = ball
    w.enemies = [Rect(*e) for e in enemies]
    w.walls = [Rect(*x) for x in walls]
    return w


def run(world, frames, recorder):
    song = load(PLAYSTYLE)
    api = PlaystyleAPI(world, {"bull": dict(BULL)}, recorder, options={})
    out = []
    for _ in range(frames):
        api.last_movement = out[-1] if out else (0.0, 0.0)
        out.append(song.run(api.globals()))
    return song, out


class Recorder:
    def __init__(self):
        self.attacks = 0
        self.supers = 0
        self.gadgets = 0
        self.aims = []

    def globals(self):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": False, "hypercharge_ready": False,
            "attack": self._attack, "super": self._noop, "gadget": self._noop,
            "hypercharge": self._noop,
        }

    def _attack(self, touch_up=True, touch_down=True):
        self.attacks += 1

    def _noop(self, *a, **k):
        return None


def as_recorder():
    r = Recorder()
    return r, r.globals()


class PlaystyleRunsTest(unittest.TestCase):
    def test_runs_without_exceptions(self):
        w = make_world(ball=(1100.0, 300.0), enemies=[(1000.0, 200.0, 1080.0, 280.0)])
        rec, acts = as_recorder()
        song, moves = run(w, 120, acts)
        self.assertEqual(song.exceptions, 0, song.last_error)
        for mv in moves:
            self.assertEqual(validate_movement(mv), mv)

    def test_chases_a_free_ball(self):
        # Ball 8 tiles to the right, nobody else on the map.
        w = make_world(ball=(930.0, 540.0))
        rec, acts = as_recorder()
        song, moves = run(w, 90, acts)
        self.assertEqual(song.exceptions, 0, song.last_error)
        dx = sum(m[0] for m in moves)
        self.assertGreater(dx, 0.0, "the bot should walk towards the ball")

    def test_fires_at_a_close_enemy(self):
        # Enemy 2.5 tiles to the right: inside Bull's effective range.
        w = make_world(enemies=[(760.0, 500.0, 840.0, 580.0)])
        rec, acts = as_recorder()
        song, moves = run(w, 60, acts)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0)

    def test_does_not_fire_through_a_wall(self):
        # Enemy straight ahead with a wall between them.
        w = make_world(enemies=[(760.0, 500.0, 840.0, 580.0)],
                       walls=[(700.0, 480.0, 740.0, 600.0)])
        rec, acts = as_recorder()
        song, moves = run(w, 60, acts)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.attacks, 0)


class ContractTest(unittest.TestCase):
    def test_bad_movement_is_replaced(self):
        self.assertEqual(validate_movement(None), (0.0, 0.0))
        self.assertEqual(validate_movement((1, 2, 3)), (0.0, 0.0))
        self.assertEqual(validate_movement((300, -300)), (75.0, -75.0))
        self.assertEqual(validate_movement((float("nan"), 0.0)), (0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
