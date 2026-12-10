"""The bundled playstyles read the engine's combat view, not their own rules."""
import json
import os
import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.sandbox import load
from vanta.core.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(HERE, "..", "playstyles")
UNIVERSAL = os.path.join(FOLDER, "universal.pyla")
BALL = os.path.join(FOLDER, "ball_hawk.pyla")
TRIO = os.path.join(FOLDER, "trio_showdown_v4.pyla")

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}

# The player sits at (640, 640); an engine target at (0.47, 0.62) is the pixel
# point (601.6, 446.4), so the relative aim is (-38.4, -193.6). It is 197 px
# away, inside Bull's ~204 px reach.
ENGINE_AIM = (-38.4, -193.6)


class Rec:
    def __init__(self, super_ready=False):
        self.shots = []
        self.supers = []
        self.super_ready = super_ready

    def actions(self):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": self.super_ready,
            "hypercharge_ready": False,
            "attack": lambda **k: self.shots.append(k),
            "super": lambda *a, **k: self.supers.append((a, k)),
            "gadget": lambda *a, **k: None,
            "hypercharge": lambda *a, **k: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def world(**kw):
    w = World(width=1280, height=720)
    w.player = Rect(600, 600, 680, 680)
    w.player_hp = 1.0
    for key, value in kw.items():
        setattr(w, key, value)
    return w


def view(api, best=None, super_shot=None):
    """The engine frame, with the combat answer replaced for the test."""
    globals_ = api.globals()
    globals_["best_target"] = best
    if super_shot is not None:
        globals_["super_shot"] = super_shot
    return globals_


def close_enemy():
    return Rect(700, 600, 780, 680)   # centre (740, 640), 100 px away


class EngineTargetTest(unittest.TestCase):
    def test_universal_aims_at_the_engine_target(self):
        w = world(enemies=[close_enemy(),
                           Rect(900, 600, 980, 680)], enemy_hp=[1.0, 1.0])
        rec = Rec()
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(),
                           mode="gem_grab")
        globals_ = view(api, best={"x": 0.47, "y": 0.62, "hp": 0.25,
                                   "distance": 0.20, "score": 1.0,
                                   "in_range": True, "threat": True})
        song.run(globals_)

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(rec.shots, "the engine target is in reach")
        for shot in rec.shots:
            self.assertAlmostEqual(shot["x"], ENGINE_AIM[0], delta=0.5)
            self.assertAlmostEqual(shot["y"], ENGINE_AIM[1], delta=0.5)

    def test_no_engine_target_means_no_shot(self):
        # The engine says there is no target: the playstyle must not pick the
        # nearest body on its own and fire anyway.
        w = world(enemies=[close_enemy()], enemy_hp=[1.0])
        rec = Rec()
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(),
                           mode="gem_grab")
        globals_ = view(api, best=None)
        song.run(globals_)

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.shots, [], "one source of truth")

    def test_without_the_key_the_old_target_rule_still_runs(self):
        w = world(enemies=[close_enemy()], enemy_hp=[1.0])
        rec = Rec()
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(),
                           mode="gem_grab")
        globals_ = api.globals()
        globals_.pop("best_target")
        song.run(globals_)

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(rec.shots, "the Pyla 1.1 fallback still fires")


class EngineSuperTest(unittest.TestCase):
    def test_no_super_when_the_engine_says_no_even_at_full_charge(self):
        w = world(enemies=[close_enemy()], enemy_hp=[1.0])
        rec = Rec(super_ready=True)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(),
                           mode="gem_grab")
        globals_ = view(api, best={"x": 0.47, "y": 0.62, "hp": 1.0,
                                   "distance": 0.20, "score": 1.0,
                                   "in_range": True, "threat": False},
                        super_shot={"fire": False, "aim": None,
                                    "chance": 0.0, "reason": "no hit"})
        song.run(globals_)

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, [], "the engine owns the gate")

    def test_super_fires_at_the_engine_aim_and_keeps_the_reason(self):
        w = world(enemies=[close_enemy()], enemy_hp=[1.0])
        rec = Rec(super_ready=True)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(),
                           mode="gem_grab")
        globals_ = view(api, best={"x": 0.47, "y": 0.62, "hp": 1.0,
                                   "distance": 0.20, "score": 1.0,
                                   "in_range": True, "threat": False},
                        super_shot={"fire": True, "aim": [0.47, 0.62],
                                    "chance": 0.8, "reason": "clean line"})
        song.run(globals_)

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(len(rec.supers), 1)
        args = rec.supers[0][0]
        self.assertAlmostEqual(args[0], ENGINE_AIM[0], delta=0.5)
        self.assertAlmostEqual(args[1], ENGINE_AIM[1], delta=0.5)
        self.assertTrue(args[2], "the aim is a relative delta")
        self.assertEqual(api.persistent.get("super_reason"), "clean line")

    def test_without_the_key_the_old_super_gate_still_fires(self):
        w = world(enemies=[Rect(600, 460, 680, 540)], enemy_hp=[1.0])
        rec = Rec(super_ready=True)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(),
                           mode="gem_grab")
        globals_ = api.globals()
        globals_.pop("super_shot")
        song.run(globals_)

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(len(rec.supers), 1, "the Pyla 1.1 gate still fires")


BUNDLED = ((BALL, "brawl_ball"), (TRIO, "showdown"))
BEST = {"x": 0.47, "y": 0.62, "hp": 1.0, "distance": 0.20,
        "score": 1.0, "in_range": True, "threat": False}
NO_SUPER = {"fire": False, "aim": None, "chance": 0.0, "reason": "no hit"}
YES_SUPER = {"fire": True, "aim": [0.47, 0.62], "chance": 0.8,
             "reason": "clean line"}


class BundledEngineTargetTest(unittest.TestCase):
    def frame(self, path, mode, best, super_shot):
        w = world(enemies=[close_enemy()], enemy_hp=[1.0])
        w.ammo = 3
        w.super_charge = 1.0
        rec = Rec(super_ready=True)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(), mode=mode)
        song = load(path)
        song.run(view(api, best=best, super_shot=super_shot))
        return song, rec

    def test_ball_and_trio_aim_at_the_engine_target(self):
        for path, mode in BUNDLED:
            with self.subTest(path=os.path.basename(path)):
                song, rec = self.frame(path, mode, BEST, NO_SUPER)
                self.assertEqual(song.exceptions, 0, song.last_error)
                self.assertTrue(rec.shots, "the engine target is in reach")
                for shot in rec.shots:
                    self.assertAlmostEqual(shot["x"], ENGINE_AIM[0], delta=0.5)
                    self.assertAlmostEqual(shot["y"], ENGINE_AIM[1], delta=0.5)

    def test_no_engine_target_means_no_shot(self):
        for path, mode in BUNDLED:
            with self.subTest(path=os.path.basename(path)):
                song, rec = self.frame(path, mode, None, NO_SUPER)
                self.assertEqual(song.exceptions, 0, song.last_error)
                self.assertEqual(rec.shots, [], "one source of truth")


class BundledEngineSuperTest(unittest.TestCase):
    def frame(self, path, mode, best, super_shot):
        w = world(enemies=[close_enemy()], enemy_hp=[1.0])
        w.ammo = 3
        w.super_charge = 1.0
        rec = Rec(super_ready=True)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(), mode=mode)
        song = load(path)
        song.run(view(api, best=best, super_shot=super_shot))
        return song, rec

    def test_ball_and_trio_never_super_on_a_no(self):
        for path, mode in BUNDLED:
            with self.subTest(path=os.path.basename(path)):
                song, rec = self.frame(path, mode, BEST, NO_SUPER)
                self.assertEqual(song.exceptions, 0, song.last_error)
                self.assertEqual(rec.supers, [], "full charge is not a gate")

    def test_ball_and_trio_super_at_the_engine_aim(self):
        for path, mode in BUNDLED:
            with self.subTest(path=os.path.basename(path)):
                song, rec = self.frame(path, mode, BEST, YES_SUPER)
                self.assertEqual(song.exceptions, 0, song.last_error)
                self.assertEqual(len(rec.supers), 1)
                args = rec.supers[0][0]
                self.assertAlmostEqual(args[0], ENGINE_AIM[0], delta=0.5)
                self.assertAlmostEqual(args[1], ENGINE_AIM[1], delta=0.5)
                self.assertTrue(args[2], "the aim is a relative delta")

    def test_without_the_keys_the_old_rules_still_run(self):
        # A Pyla 1.1 engine has neither name: both files must still attack and
        # super on their own rules. The old path calls attack() positionally,
        # so this recorder accepts any signature.
        for path, mode in BUNDLED:
            with self.subTest(path=os.path.basename(path)):
                w = world(enemies=[close_enemy()], enemy_hp=[1.0])
                w.ammo = 3
                w.super_charge = 1.0
                shots, supers = [], []
                actions = Rec(super_ready=True).actions()
                actions["attack"] = lambda *a, _s=shots, **k: _s.append((a, k))
                actions["super"] = lambda *a, _s=supers, **k: _s.append((a, k))
                api = PlaystyleAPI(w, {"bull": dict(BULL)}, actions,
                                   mode=mode)
                globals_ = api.globals()
                globals_.pop("best_target")
                globals_.pop("super_shot")
                song = load(path)
                song.run(globals_)

                self.assertEqual(song.exceptions, 0, song.last_error)
                self.assertTrue(shots, "the legacy target rule still fires")
                self.assertTrue(supers, "the legacy super gate still fires")


class BundledHeaderTest(unittest.TestCase):
    def header(self, path):
        with open(path, encoding="utf-8") as handle:
            return json.loads(handle.readline())

    def test_the_three_bundled_files_compile(self):
        for path in (UNIVERSAL, BALL, TRIO):
            with self.subTest(path=path):
                song = load(path)
                self.assertIsNotNone(song.code)

    def test_author_is_neutral_and_universal_is_v13(self):
        for path in (UNIVERSAL, BALL, TRIO):
            with self.subTest(path=path):
                self.assertTrue(self.header(path)["author"].startswith("VANTA"))
        self.assertIn("v1.3", self.header(UNIVERSAL)["name"])


if __name__ == "__main__":
    unittest.main()
