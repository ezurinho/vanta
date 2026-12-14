"""The engine runs a real playstyle end to end, with no game and no model."""
import os
import tempfile
import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.sandbox import PlaystyleError, check_source, load, validate_movement
from vanta.core.world import World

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


class BundledPlaystylesTest(unittest.TestCase):
    """Every bundled .pyla loads and runs one frame on the real engine."""

    def test_every_bundled_style_runs_without_exceptions(self):
        from vanta.core.sandbox import read_meta

        folder = os.path.join(HERE, "..", "playstyles")
        paths = sorted(name for name in os.listdir(folder)
                       if name.endswith(".pyla"))
        self.assertIn("ball_hawk.pyla", paths)
        for name in paths:
            with self.subTest(playstyle=name):
                path = os.path.join(folder, name)
                meta, _code = read_meta(path)
                modes = meta.get("gamemodes") or ["brawl_ball"]
                mode = str(modes[0]).replace(" ", "_")
                w = make_world(ball=(930.0, 540.0))
                rec, acts = as_recorder()
                song = load(path)
                api = PlaystyleAPI(w, {"bull": dict(BULL)}, acts, mode=mode)
                api.last_movement = (0.0, 0.0)
                song.run(api.globals())
                self.assertEqual(song.exceptions, 0, "%s: %s" % (name, song.last_error))

    def test_upstream_ball_hawk_survives_helpers_that_fail(self):
        # The v2.33 upstream guards: a helper that raises or returns a short
        # range must not kill the frame before the first decision.
        w = make_world(ball=(930.0, 540.0))
        rec, acts = as_recorder()
        song = load(PLAYSTYLE)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, acts, mode="brawl_ball")
        globals_ = api.globals()

        def boom(*_a, **_k):
            raise RuntimeError("engine read failed")

        globals_["get_brawler_range"] = lambda _name: (None,)
        globals_["must_brawler_hold_attack"] = boom
        globals_["is_path_blocked"] = boom
        globals_["find_closest_teammate"] = boom
        for _ in range(3):
            move = song.run(globals_)
            self.assertEqual(validate_movement(move), move)
        self.assertEqual(song.exceptions, 0, song.last_error)


class GuardTest(unittest.TestCase):
    """An unsafe playstyle is refused before one frame of it runs."""

    def write(self, source):
        handle = tempfile.NamedTemporaryFile("w", suffix=".pyla", delete=False,
                                             encoding="utf-8")
        handle.write(source)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_a_plain_playstyle_loads(self):
        song = load(self.write("movement = (1.0, 0.0)\n"))
        self.assertEqual(song.name, "unnamed")

    def test_an_import_is_refused(self):
        with self.assertRaises(PlaystyleError) as caught:
            load(self.write("import os\nmovement = (0.0, 0.0)\n"))
        self.assertIn("imports are not allowed", str(caught.exception))

    def test_a_dunder_attribute_is_refused(self):
        # `(1).__class__.__mro__` reaches `object` with `__builtins__ = {}`.
        with self.assertRaises(PlaystyleError) as caught:
            load(self.write("x = (1).__class__\nmovement = (0.0, 0.0)\n"))
        self.assertIn("'__class__' is private", str(caught.exception))

    def test_open_is_refused(self):
        with self.assertRaises(PlaystyleError) as caught:
            load(self.write("x = open\nmovement = (0.0, 0.0)\n"))
        self.assertIn("'open' is not allowed", str(caught.exception))

    def test_a_syntax_error_names_the_file(self):
        with self.assertRaises(PlaystyleError) as caught:
            load(self.write("movement = (0.0, 0.0\n"))
        self.assertIn("syntax error", str(caught.exception))

    def test_str_format_is_refused(self):
        # `"{0.__class__}".format(())` reads a real class without an
        # attribute node that starts with an underscore.
        ok, why = check_source('x = "{0.__class__}".format(())\n')
        self.assertFalse(ok)
        self.assertIn("format", why)

    def test_a_while_with_no_break_is_refused(self):
        ok, why = check_source("while True:\n    a = 1\n")
        self.assertFalse(ok)
        self.assertIn("frame budget", why)
        self.assertEqual(check_source("while True:\n    break\n"), (True, ""))

    def test_check_source_answers_both_ways(self):
        self.assertEqual(check_source("movement = (1.0, 0.0)\n"), (True, ""))
        ok, why = check_source("getattr(object, 'x')\n")
        self.assertFalse(ok)
        self.assertIn("getattr", why)


class ContractTest(unittest.TestCase):
    def test_bad_movement_is_replaced(self):
        self.assertEqual(validate_movement(None), (0.0, 0.0))
        self.assertEqual(validate_movement((1, 2, 3)), (0.0, 0.0))
        self.assertEqual(validate_movement((300, -300)), (75.0, -75.0))
        self.assertEqual(validate_movement((float("nan"), 0.0)), (0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
