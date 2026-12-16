"""The super_hp playstyle parameter: validation, options and the brain."""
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
ENGINE_SUPER = {"fire": True, "aim": [0.47, 0.62], "chance": 0.8,
                "reason": "clean line"}


class Rec:
    def __init__(self, super_ready=True):
        self.supers = 0
        self.ready = super_ready

    def actions(self, mode_id):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": self.ready,
            "hypercharge_ready": False,
            "attack": lambda *a, **k: None,
            "super": lambda *a, **k: setattr(self, "supers",
                                             self.supers + 1),
            "gadget": lambda *a, **k: None,
            "hypercharge": lambda *a, **k: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def _header(extra=""):
    return ('{"schema":"vanta.pyla","schema_version":1,"id":"mine",'
            '"name":"Mine"%s}\n\nmovement = (0.0, 0.0)\n' % extra)


class SuperValidationTest(unittest.TestCase):
    def test_a_header_super_is_parsed_and_reaches_the_options(self):
        document = pyla.parse_text(
            _header(',"parameters":{"super_hp":0.45}'))
        self.assertEqual(document.parameters["super_hp"], 0.45)
        options = pyla.apply_playstyle_options(document)
        self.assertEqual(options["super_hp"], 0.45)

    def test_a_caller_option_wins_over_the_header(self):
        document = pyla.parse_text(
            _header(',"parameters":{"super_hp":0.45}'))
        options = pyla.apply_playstyle_options(document,
                                               {"super_hp": 0.30})
        self.assertEqual(options["super_hp"], 0.30)

    def test_a_legacy_file_leaves_the_options_untouched(self):
        document = pyla.parse_text("movement = (0.0, 0.0)\n")
        self.assertEqual(pyla.apply_playstyle_options(document), {})

    def test_out_of_range_and_wrong_types_name_the_field(self):
        for raw in ("0.99", "0.01", "true", '"0.5"', "null"):
            with self.subTest(raw=raw):
                with self.assertRaises(pyla.PylaError) as caught:
                    pyla.parse_text(
                        _header(',"parameters":{"super_hp":%s}' % raw))
                self.assertEqual(caught.exception.field,
                                 "parameters.super_hp")

    def test_an_unknown_parameter_lists_super_hp(self):
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.parse_text(_header(',"parameters":{"nope":1}'))
        self.assertIn("super_hp", caught.exception.expected)

    def test_the_editor_sets_it_and_round_trips(self):
        document = pyla.parse_text(_header(""))
        edited = pyla.set_field(document, "super_hp", 0.42)
        self.assertEqual(edited.parameters["super_hp"], 0.42)
        again = pyla.parse_text(edited.canonical(), "mine.pyla")
        self.assertEqual(again.parameters["super_hp"], 0.42)

    def test_an_invalid_edit_is_rejected_before_a_write(self):
        document = pyla.parse_text(_header(""))
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.set_field(document, "super_hp", 0.99)
        self.assertEqual(caught.exception.field, "parameters.super_hp")

    def test_the_bundled_universal_declares_no_super_threshold(self):
        # The header stays free of a fixed threshold, so the engine's chance
        # gate decides the super until someone sets one.
        document = pyla.parse_file(UNIVERSAL)
        self.assertNotIn("super_hp", document.parameters)
        self.assertEqual(document.parameters, {})

    def test_export_keeps_a_declared_super_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            template = os.path.join(folder, "template.pyla")
            with open(template, "w", encoding="utf-8") as handle:
                handle.write(_header(',"parameters":{"super_hp":0.38}'))
            out = os.path.join(folder, "out.pyla")
            code = pyla_cli._export(SimpleNamespace(
                out=out, template=template, id=None, name=None, force=True,
                dir=folder))
            self.assertEqual(code, 0)
            written = pyla.parse_file(out)
        self.assertEqual(written.parameters.get("super_hp"), 0.38)
        self.assertEqual(written.parameters.get("aggression"), 1.0)


class SuperBrainTest(unittest.TestCase):
    def _api(self, options, hp=0.55, super_shot=None, super_ready=True,
             enemy=None):
        world = World(width=1280, height=720)
        world.player = Rect(600, 600, 680, 680)
        world.enemies = [enemy or Rect(620, 500, 700, 580)]
        world.player_hp = hp
        rec = Rec(super_ready=super_ready)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(world, {"bull": dict(BULL)},
                           rec.actions("gem_grab"), options=options,
                           mode="gem_grab")
        globals_ = api.globals()
        if super_shot is not None:
            globals_["super_shot"] = super_shot
        return song, rec, world, globals_

    def test_without_the_parameter_the_engine_gate_fires_the_super(self):
        song, rec, _world, globals_ = self._api({},
                                                super_shot=ENGINE_SUPER)
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 1, "the engine chance gate still decides")

    def test_above_the_super_threshold_the_super_is_held(self):
        song, rec, _world, globals_ = self._api(
            {"super_hp": 0.45}, hp=0.55, super_shot=ENGINE_SUPER)
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 0, "a panic-button super waits for the bar")
        self.assertEqual(globals_["persistent_data"].get("super_reason"),
                         "held: hp above super_hp")

    def test_at_the_super_threshold_the_super_fires(self):
        song, rec, _world, globals_ = self._api(
            {"super_hp": 0.55}, hp=0.55, super_shot=ENGINE_SUPER)
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 1)

    def test_below_the_super_threshold_the_super_fires(self):
        song, rec, _world, globals_ = self._api(
            {"super_hp": 0.60}, hp=0.50, super_shot=ENGINE_SUPER)
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 1)

    def test_an_unknown_health_never_vetoes_the_super(self):
        # A frame with no health reading is not a low bar: the header's
        # threshold cannot hold a super it cannot measure.
        song, rec, _world, globals_ = self._api(
            {"super_hp": 0.45}, hp=None, super_shot=ENGINE_SUPER)
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 1)

    def test_the_fallback_super_path_holds_above_the_threshold_too(self):
        # No engine super answer: the playstyle's own gate. A declared
        # super_hp holds it there as well.
        close = Rect(600, 460, 680, 540)
        song, rec, _world, globals_ = self._api(
            {"super_hp": 0.45}, hp=0.80, enemy=close)
        globals_.pop("super_shot")
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 0)

    def test_the_fallback_super_path_fires_below_the_threshold(self):
        close = Rect(600, 460, 680, 540)
        song, rec, _world, globals_ = self._api(
            {"super_hp": 0.70}, hp=0.50, enemy=close)
        globals_.pop("super_shot")
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 1)

    def test_the_fallback_super_path_fires_without_the_parameter(self):
        close = Rect(600, 460, 680, 540)
        song, rec, _world, globals_ = self._api({}, hp=1.0, enemy=close)
        globals_.pop("super_shot")
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 1, "the old gate still fires")

    def test_a_garbage_option_falls_back_to_the_engine_gate(self):
        song, rec, _world, globals_ = self._api(
            {"super_hp": "nope"}, hp=0.55, super_shot=ENGINE_SUPER)
        song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 1)


if __name__ == "__main__":
    unittest.main()
