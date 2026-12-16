"""The engage playstyle parameter: validation, options and the brain.

`parameters.engage` (0.25..1.0) is the share of the brawler's own attack
range the universal brain holds while it fights. Omitted it keeps the 0.85
line and the per-pressure share the brain always used; 1.0 stands at the
edge of the range and 0.5 half way in. A declared value rides into `options`
like the health thresholds and the weave angle do.
"""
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
# One attack range of Bull in pixels at 720p: 341 px at the 60 px reference
# tile is 5.68 tiles, and the captured tile here is 36 px.
FULL_RANGE_PX = (341.0 / 60.0) * 36.0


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


class EngageValidationTest(unittest.TestCase):
    def test_a_header_engage_is_parsed_and_reaches_the_options(self):
        document = pyla.parse_text(_header(',"parameters":{"engage":0.5}'))
        self.assertEqual(document.parameters["engage"], 0.5)
        options = pyla.apply_playstyle_options(document)
        self.assertEqual(options["engage"], 0.5)

    def test_a_caller_option_wins_over_the_header(self):
        document = pyla.parse_text(
            _header(',"parameters":{"engage":0.5}'))
        options = pyla.apply_playstyle_options(document, {"engage": 0.9})
        self.assertEqual(options["engage"], 0.9)

    def test_a_legacy_file_leaves_the_options_untouched(self):
        document = pyla.parse_text("movement = (0.0, 0.0)\n")
        self.assertEqual(pyla.apply_playstyle_options(document), {})

    def test_both_ends_of_the_range_are_legal(self):
        for value in (0.25, 0.5, 0.85, 1, 1.0):
            with self.subTest(value=value):
                document = pyla.parse_text(
                    _header(',"parameters":{"engage":%s}' % value))
                self.assertEqual(document.parameters["engage"], float(value))

    def test_out_of_range_and_wrong_types_name_the_field(self):
        for raw in ("0.24", "1.01", "true", '"0.5"', "null"):
            with self.subTest(raw=raw):
                with self.assertRaises(pyla.PylaError) as caught:
                    pyla.parse_text(
                        _header(',"parameters":{"engage":%s}' % raw))
                self.assertEqual(caught.exception.field,
                                 "parameters.engage")

    def test_an_unknown_parameter_lists_engage(self):
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.parse_text(_header(',"parameters":{"nope":1}'))
        self.assertIn("engage", caught.exception.expected)

    def test_the_editor_sets_it_and_round_trips(self):
        document = pyla.parse_text(_header(""))
        edited = pyla.set_field(document, "engage", 0.6)
        self.assertEqual(edited.parameters["engage"], 0.6)
        again = pyla.parse_text(edited.canonical(), "mine.pyla")
        self.assertEqual(again.parameters["engage"], 0.6)

    def test_an_invalid_edit_is_rejected_before_a_write(self):
        document = pyla.parse_text(_header(""))
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.set_field(document, "engage", 1.2)
        self.assertEqual(caught.exception.field, "parameters.engage")

    def test_the_bundled_universal_declares_no_engage(self):
        # The header stays free of a fixed hold line, so the brain keeps its
        # own 0.85 line until someone sets one.
        document = pyla.parse_file(UNIVERSAL)
        self.assertNotIn("engage", document.parameters)
        self.assertEqual(document.parameters, {})

    def test_export_keeps_a_declared_engage(self):
        with tempfile.TemporaryDirectory() as folder:
            template = os.path.join(folder, "template.pyla")
            with open(template, "w", encoding="utf-8") as handle:
                handle.write(_header(',"parameters":{"engage":0.6}'))
            out = os.path.join(folder, "out.pyla")
            code = pyla_cli._export(SimpleNamespace(
                out=out, template=template, id=None, name=None, force=True,
                dir=folder))
            self.assertEqual(code, 0)
            written = pyla.parse_file(out)
        self.assertEqual(written.parameters.get("engage"), 0.6)
        self.assertEqual(written.parameters.get("aggression"), 1.0)


class EngageBrainTest(unittest.TestCase):
    def _run(self, options, gap_fraction):
        """One frame with the enemy straight above at a share of the range.

        The sign of the walk says which side of the hold line the body is
        on: a negative y moves toward the enemy (closing in), a positive y
        holds off. The weave is turned off so the direction is the decision
        and not the rotation.
        """
        world = World(width=1280, height=720)
        world.player = Rect(600, 600, 680, 680)
        gap = gap_fraction * FULL_RANGE_PX
        top = 640.0 - gap
        world.enemies = [Rect(600, top - 40, 680, top + 40)]
        world.player_hp = 1.0
        rec = Rec()
        merged = dict(options or {})
        merged["strafe"] = 0.0
        song = load(UNIVERSAL)
        api = PlaystyleAPI(world, {"bull": dict(BULL)},
                           rec.actions("showdown_solo"), options=merged,
                           mode="showdown_solo")
        move = song.run(api.globals())
        return song, move

    def test_without_the_parameter_the_line_stays_at_85_percent(self):
        song, inside = self._run({}, 0.80)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(inside[1], 0.0, "inside the line the body holds off")
        song, outside = self._run({}, 0.90)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(outside[1], 0.0, "outside the line the body closes in")

    def test_a_smaller_engage_holds_the_body_short(self):
        # 60% of the range is inside the default 0.85 line: the default body
        # holds off, while a 0.5 line is still outside and closing in.
        song, default = self._run({}, 0.60)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(default[1], 0.0)
        song, short = self._run({"engage": 0.5}, 0.60)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(short[1], 0.0, "outside a 0.5 line the body closes")
        song, held = self._run({"engage": 0.5}, 0.40)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(held[1], 0.0, "inside a 0.5 line the body holds")

    def test_a_wider_engage_closes_in_further(self):
        # 90% of the range is outside the default 0.85 line: the default
        # closes in there, while a full-range line already holds its ground.
        song, default = self._run({}, 0.90)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(default[1], 0.0)
        song, wide = self._run({"engage": 1.0}, 0.90)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(wide[1], 0.0, "a 1.0 line holds at 0.9")

    def test_the_declared_line_splits_hold_from_close(self):
        # Either side of the declared line the walk points a different way:
        # inside it holds off, outside it closes in.
        song, inside = self._run({"engage": 0.5}, 0.45)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(inside[1], 0.0)
        song, outside = self._run({"engage": 0.5}, 0.55)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(outside[1], 0.0)

    def test_a_garbage_option_keeps_the_default_line(self):
        song, move = self._run({"engage": "nope"}, 0.80)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(move[1], 0.0)
        song, move = self._run({"engage": "nope"}, 0.90)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(move[1], 0.0)

    def test_an_out_of_range_option_keeps_the_default_line(self):
        song, move = self._run({"engage": 0.05}, 0.80)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(move[1], 0.0)
        song, move = self._run({"engage": 5.0}, 0.90)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(move[1], 0.0)


if __name__ == "__main__":
    unittest.main()
