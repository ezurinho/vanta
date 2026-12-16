"""The strafe playstyle parameter: validation, options and the brain.

`parameters.strafe` (0.0..1.0 rad) is the weave the universal brain adds to
its fighting walk. Omitted it keeps the 0.45 rad it always used; 0 walks the
line straight; a declared value rides into `options` like the health
thresholds do.
"""
import math
import os
import tempfile
import unittest
from types import SimpleNamespace

from vanta import pyla as pyla_cli
from vanta.core import pyla
from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.sandbox import load
from vanta.core.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSAL = os.path.join(HERE, "..", "playstyles", "universal.pyla")

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}


class Rec:
    def __init__(self):
        self.attacks = 0

    def actions(self, mode_id):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": False,
            "hypercharge_ready": False,
            "attack": lambda *a, **k: setattr(self, "attacks", self.attacks + 1),
            "super": lambda *a, **k: None,
            "gadget": lambda *a, **k: None,
            "hypercharge": lambda *a, **k: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def _header(extra=""):
    return ('{"schema":"vanta.pyla","schema_version":1,"id":"mine",'
            '"name":"Mine"%s}\n\nmovement = (0.0, 0.0)\n' % extra)


class StrafeValidationTest(unittest.TestCase):
    def test_a_header_strafe_is_parsed_and_reaches_the_options(self):
        document = pyla.parse_text(_header(',"parameters":{"strafe":0.2}'))
        self.assertEqual(document.parameters["strafe"], 0.2)
        options = pyla.apply_playstyle_options(document)
        self.assertEqual(options["strafe"], 0.2)

    def test_a_caller_option_wins_over_the_header(self):
        document = pyla.parse_text(
            _header(',"parameters":{"strafe":0.2}'))
        options = pyla.apply_playstyle_options(document, {"strafe": 0.8})
        self.assertEqual(options["strafe"], 0.8)

    def test_a_legacy_file_leaves_the_options_untouched(self):
        document = pyla.parse_text("movement = (0.0, 0.0)\n")
        self.assertEqual(pyla.apply_playstyle_options(document), {})

    def test_both_ends_of_the_range_are_legal(self):
        for value in (0, 0.0, 0.45, 1, 1.0):
            with self.subTest(value=value):
                document = pyla.parse_text(
                    _header(',"parameters":{"strafe":%s}' % value))
                self.assertEqual(document.parameters["strafe"], float(value))

    def test_out_of_range_and_wrong_types_name_the_field(self):
        for raw in ("-0.1", "1.01", "true", '"0.5"', "null"):
            with self.subTest(raw=raw):
                with self.assertRaises(pyla.PylaError) as caught:
                    pyla.parse_text(
                        _header(',"parameters":{"strafe":%s}' % raw))
                self.assertEqual(caught.exception.field,
                                 "parameters.strafe")

    def test_an_unknown_parameter_lists_strafe(self):
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.parse_text(_header(',"parameters":{"nope":1}'))
        self.assertIn("strafe", caught.exception.expected)

    def test_the_editor_sets_it_and_round_trips(self):
        document = pyla.parse_text(_header(""))
        edited = pyla.set_field(document, "strafe", 0.7)
        self.assertEqual(edited.parameters["strafe"], 0.7)
        again = pyla.parse_text(edited.canonical(), "mine.pyla")
        self.assertEqual(again.parameters["strafe"], 0.7)

    def test_an_invalid_edit_is_rejected_before_a_write(self):
        document = pyla.parse_text(_header(""))
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.set_field(document, "strafe", 1.5)
        self.assertEqual(caught.exception.field, "parameters.strafe")

    def test_the_bundled_universal_declares_no_strafe(self):
        # The header stays free of a fixed weave, so the brain keeps its own
        # 0.45 rad until someone sets one.
        document = pyla.parse_file(UNIVERSAL)
        self.assertNotIn("strafe", document.parameters)
        self.assertEqual(document.parameters, {})

    def test_export_keeps_a_declared_strafe(self):
        with tempfile.TemporaryDirectory() as folder:
            template = os.path.join(folder, "template.pyla")
            with open(template, "w", encoding="utf-8") as handle:
                handle.write(_header(',"parameters":{"strafe":0.3}'))
            out = os.path.join(folder, "out.pyla")
            code = pyla_cli._export(SimpleNamespace(
                out=out, template=template, id=None, name=None, force=True,
                dir=folder))
            self.assertEqual(code, 0)
            written = pyla.parse_file(out)
        self.assertEqual(written.parameters.get("strafe"), 0.3)
        self.assertEqual(written.parameters.get("aggression"), 1.0)


class StrafeBrainTest(unittest.TestCase):
    def _run(self, options, frames=1):
        world = World(width=1280, height=720)
        world.player = Rect(600, 600, 680, 680)
        world.enemies = [Rect(620, 500, 700, 580)]
        world.player_hp = 1.0
        rec = Rec()
        song = load(UNIVERSAL)
        api = PlaystyleAPI(world, {"bull": dict(BULL)},
                           rec.actions("gem_grab"), options=options,
                           mode="gem_grab")
        moves = [song.run(api.globals()) for _ in range(frames)]
        return song, rec, moves

    @staticmethod
    def _angle(move, straight=(0.0, -1.0)):
        """The unsigned angle between one walk and the straight line."""
        mx, my = move
        dot = mx * straight[0] + my * straight[1]
        det = mx * straight[1] - my * straight[0]
        return abs(math.atan2(det, dot))

    def test_without_the_parameter_the_brain_keeps_its_weave(self):
        song, _rec, moves = self._run({})
        self.assertEqual(song.exceptions, 0, song.last_error)
        move = moves[0]
        self.assertGreater(math.hypot(*move), 1.0, "the body is walking")
        self.assertAlmostEqual(self._angle(move), 0.45, places=2)

    def test_zero_walks_the_line_straight(self):
        song, _rec, moves = self._run({"strafe": 0.0})
        self.assertEqual(song.exceptions, 0, song.last_error)
        move = moves[0]
        self.assertGreater(math.hypot(*move), 1.0)
        self.assertAlmostEqual(self._angle(move), 0.0, places=3)

    def test_a_wide_strafe_weaves_more_than_the_default(self):
        song, _rec, moves = self._run({"strafe": 1.0})
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertAlmostEqual(self._angle(moves[0]), 1.0, places=2)

    def test_a_garbage_option_keeps_the_default_weave(self):
        song, _rec, moves = self._run({"strafe": "nope"})
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertAlmostEqual(self._angle(moves[0]), 0.45, places=2)

    def test_an_out_of_range_option_keeps_the_default_weave(self):
        song, _rec, moves = self._run({"strafe": 5.0})
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertAlmostEqual(self._angle(moves[0]), 0.45, places=2)

    def test_the_weave_still_fires_while_it_walks(self):
        song, rec, _moves = self._run({"strafe": 0.0})
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0, "a straight walk still answers")


if __name__ == "__main__":
    unittest.main()
