"""One playstyle, many modes: the point of the mode layer."""
import os
import unittest

from brawl_wraith.api import PlaystyleAPI
from brawl_wraith.geometry import Rect
from brawl_wraith.sandbox import load
from brawl_wraith.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSAL = os.path.join(HERE, "..", "playstyles", "universal.pyla")
BALL = os.path.join(HERE, "..", "playstyles", "ball_hawk.pyla")

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}


class Rec:
    def __init__(self):
        self.attacks = 0
        self.supers = 0

    def actions(self, mode_id):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": False, "hypercharge_ready": False,
            "attack": lambda *a, **k: setattr(self, "attacks", self.attacks + 1),
            "super": lambda *a, **k: setattr(self, "supers", self.supers + 1),
            "gadget": lambda *a, **k: None,
            "hypercharge": lambda *a, **k: None,
            "enemy_goal_center": (640.0, 60.0),
        }


def world(**kw):
    w = World(width=1280, height=720)
    w.player = Rect(600, 600, 680, 680)
    for key, value in kw.items():
        setattr(w, key, value)
    return w


def play(w, mode_id, frames=1):
    rec = Rec()
    song = load(UNIVERSAL)
    api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(mode_id), mode=mode_id)
    moves = []
    for _ in range(frames):
        moves.append(song.run(api.globals()))
    return song, rec, moves


class EveryModeRunsTest(unittest.TestCase):
    def test_no_exceptions_in_any_mode(self):
        modes = ["gem_grab", "brawl_ball", "heist", "hot_zone", "bounty",
                 "knockout", "showdown_solo", "wipeout", "basket_brawl"]
        for mode_id in modes:
            with self.subTest(mode=mode_id):
                w = world(ball=(900.0, 400.0), enemies=[Rect(900, 200, 980, 280)])
                song, rec, moves = play(w, mode_id, 40)
                self.assertEqual(song.exceptions, 0, "%s: %s" % (mode_id, song.last_error))
                for mv in moves:
                    self.assertEqual(len(mv), 2)


class PerModeDecisionsTest(unittest.TestCase):
    def test_gem_grab_walks_to_the_mine(self):
        w = world()  # no enemies, no ball: the mine is the map centre
        song, rec, moves = play(w, "gem_grab", 30)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(sum(m[1] for m in moves), 0.0, "should walk up to the mine")

    def test_heist_walks_to_the_enemy_safe(self):
        w = world(safes=[Rect(100, 520, 200, 620), Rect(1000, 100, 1100, 200)])
        song, rec, moves = play(w, "heist", 30)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(sum(m[1] for m in moves), 0.0)
        self.assertGreater(sum(m[0] for m in moves), 0.0, "safe is up and to the right")

    def test_showdown_does_not_walk_into_the_enemy(self):
        w = world(enemies=[Rect(620, 420, 700, 500)])
        song, rec, moves = play(w, "showdown_solo", 30)
        self.assertEqual(song.exceptions, 0, song.last_error)
        # Enemy is straight up: survival means walking down, not up.
        self.assertGreater(sum(m[1] for m in moves), 0.0)

    def test_low_health_disengages(self):
        w = world(enemies=[Rect(620, 500, 700, 580)], player_hp=0.12)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(sum(m[1] for m in moves), 0.0, "should back off, not push up")
        self.assertEqual(rec.attacks, 0, "a nearly dead bot should not start a fight")

    def test_healthy_bot_fights(self):
        # 3.2 tiles away: inside Bull's effective range (5.68 * 0.85).
        w = world(enemies=[Rect(700, 540, 780, 620)], player_hp=0.95)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0)


class CompatibilityTest(unittest.TestCase):
    def test_universal_runs_without_the_mode_layer(self):
        # Pyla has no mode layer: the bare excepts must fall back to Brawl Ball.
        w = world(ball=(930.0, 600.0))
        rec = Rec()
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions("brawl_ball"))
        globals_ = api.globals()
        for key in ("mode", "mode_weights", "objective_point", "player_hp"):
            globals_.pop(key)
        for _ in range(20):
            song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)

    def test_ball_hawk_still_runs(self):
        w = world(ball=(930.0, 600.0))
        rec = Rec()
        song = load(BALL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions("brawl_ball"))
        for _ in range(20):
            song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)


if __name__ == "__main__":
    unittest.main()
