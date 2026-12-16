"""The gadget_hp playstyle parameter: validation, options and the brain."""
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
    def __init__(self, gadget_ready=True):
        self.attacks = 0
        self.gadgets = 0
        self.ready = gadget_ready

    def actions(self, mode_id):
        return {
            "brawler": "bull",
            "gadget_ready": self.ready, "super_ready": False,
            "hypercharge_ready": False,
            "attack": lambda *a, **k: setattr(self, "attacks", self.attacks + 1),
            "super": lambda *a, **k: None,
            "gadget": lambda *a, **k: setattr(self, "gadgets",
                                              self.gadgets + 1),
            "hypercharge": lambda *a, **k: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def _header(extra=""):
    return ('{"schema":"vanta.pyla","schema_version":1,"id":"mine",'
            '"name":"Mine"%s}\n\nmovement = (0.0, 0.0)\n' % extra)


class GadgetValidationTest(unittest.TestCase):
    def test_a_header_gadget_is_parsed_and_reaches_the_options(self):
        document = pyla.parse_text(
            _header(',"parameters":{"gadget_hp":0.62}'))
        self.assertEqual(document.parameters["gadget_hp"], 0.62)
        options = pyla.apply_playstyle_options(document)
        self.assertEqual(options["gadget_hp"], 0.62)

    def test_a_caller_option_wins_over_the_header(self):
        document = pyla.parse_text(
            _header(',"parameters":{"gadget_hp":0.62}'))
        options = pyla.apply_playstyle_options(document,
                                               {"gadget_hp": 0.40})
        self.assertEqual(options["gadget_hp"], 0.40)

    def test_a_legacy_file_leaves_the_options_untouched(self):
        document = pyla.parse_text("movement = (0.0, 0.0)\n")
        self.assertEqual(pyla.apply_playstyle_options(document), {})

    def test_out_of_range_and_wrong_types_name_the_field(self):
        for raw in ("0.99", "0.01", "true", '"0.6"', "null"):
            with self.subTest(raw=raw):
                with self.assertRaises(pyla.PylaError) as caught:
                    pyla.parse_text(
                        _header(',"parameters":{"gadget_hp":%s}' % raw))
                self.assertEqual(caught.exception.field,
                                 "parameters.gadget_hp")

    def test_an_unknown_parameter_lists_gadget_hp(self):
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.parse_text(_header(',"parameters":{"nope":1}'))
        self.assertIn("gadget_hp", caught.exception.expected)

    def test_the_editor_sets_it_and_round_trips(self):
        document = pyla.parse_text(_header(""))
        edited = pyla.set_field(document, "gadget_hp", 0.55)
        self.assertEqual(edited.parameters["gadget_hp"], 0.55)
        again = pyla.parse_text(edited.canonical(), "mine.pyla")
        self.assertEqual(again.parameters["gadget_hp"], 0.55)

    def test_an_invalid_edit_is_rejected_before_a_write(self):
        document = pyla.parse_text(_header(""))
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.set_field(document, "gadget_hp", 0.99)
        self.assertEqual(caught.exception.field, "parameters.gadget_hp")

    def test_the_bundled_universal_declares_no_gadget_threshold(self):
        # The header stays free of a fixed threshold, so the gadget keeps the
        # withdraw threshold until someone sets one.
        document = pyla.parse_file(UNIVERSAL)
        self.assertNotIn("gadget_hp", document.parameters)
        self.assertEqual(document.parameters, {})

    def test_export_keeps_a_declared_gadget_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            template = os.path.join(folder, "template.pyla")
            with open(template, "w", encoding="utf-8") as handle:
                handle.write(_header(',"parameters":{"gadget_hp":0.44}'))
            out = os.path.join(folder, "out.pyla")
            code = pyla_cli._export(SimpleNamespace(
                out=out, template=template, id=None, name=None, force=True,
                dir=folder))
            self.assertEqual(code, 0)
            written = pyla.parse_file(out)
        self.assertEqual(written.parameters.get("gadget_hp"), 0.44)
        self.assertEqual(written.parameters.get("aggression"), 1.0)


class GadgetBrainTest(unittest.TestCase):
    def _api(self, options, hp=0.55, ready=True):
        world = World(width=1280, height=720)
        world.player = Rect(600, 600, 680, 680)
        world.enemies = [Rect(620, 500, 700, 580)]
        world.player_hp = hp
        rec = Rec(gadget_ready=ready)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(world, {"bull": dict(BULL)},
                           rec.actions("gem_grab"), options=options,
                           mode="gem_grab")
        return song, rec, world, api

    def test_without_the_parameter_the_gadget_stays_on_the_withdraw_line(self):
        song, rec, _world, api = self._api({})
        song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        # 55% health in Gem Grab with one enemy in reach is above the computed
        # withdraw threshold: the charge is kept.
        self.assertEqual(rec.gadgets, 0)

    def test_a_declared_gadget_threshold_spends_the_charge_earlier(self):
        song, rec, _world, api = self._api({"gadget_hp": 0.85}, hp=0.55)
        song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.gadgets, 1)

    def test_health_above_the_gadget_threshold_keeps_the_charge(self):
        song, rec, _world, api = self._api({"gadget_hp": 0.90}, hp=0.92)
        song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.gadgets, 0)

    def test_an_unready_gadget_is_never_pressed(self):
        song, rec, _world, api = self._api({"gadget_hp": 0.85}, hp=0.55,
                                           ready=False)
        song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.gadgets, 0)

    def test_a_heal_arms_the_charge_again(self):
        song, rec, world, api = self._api({"gadget_hp": 0.60}, hp=0.30)
        song.run(api.globals())
        self.assertEqual(rec.gadgets, 1)
        song.run(api.globals())
        self.assertEqual(rec.gadgets, 1, "one charge is one press")
        world.player_hp = 0.90
        song.run(api.globals())
        world.player_hp = 0.30
        song.run(api.globals())
        self.assertEqual(rec.gadgets, 2, "a heal above the line re-arms it")
        self.assertEqual(song.exceptions, 0, song.last_error)

    def test_a_garbage_option_falls_back_to_the_withdraw_line(self):
        song, rec, _world, api = self._api({"gadget_hp": "nope"}, hp=0.55)
        song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.gadgets, 0)


if __name__ == "__main__":
    unittest.main()
