"""The withdraw_hp playstyle parameter: validation, options and the brain."""
import os
import unittest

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


class WithdrawValidationTest(unittest.TestCase):
    def test_a_header_withdraw_is_parsed_and_reaches_the_options(self):
        document = pyla.parse_text(
            _header(',"parameters":{"withdraw_hp":0.62}'))
        self.assertEqual(document.parameters["withdraw_hp"], 0.62)
        options = pyla.apply_playstyle_options(document)
        self.assertEqual(options["withdraw_hp"], 0.62)

    def test_a_caller_option_wins_over_the_header(self):
        document = pyla.parse_text(
            _header(',"parameters":{"withdraw_hp":0.62}'))
        options = pyla.apply_playstyle_options(document,
                                               {"withdraw_hp": 0.40})
        self.assertEqual(options["withdraw_hp"], 0.40)

    def test_a_legacy_file_leaves_the_options_untouched(self):
        document = pyla.parse_text("movement = (0.0, 0.0)\n")
        self.assertEqual(pyla.apply_playstyle_options(document), {})

    def test_out_of_range_and_wrong_types_name_the_field(self):
        for raw in ("0.99", "0.01", "true", '"0.6"', "null"):
            with self.subTest(raw=raw):
                with self.assertRaises(pyla.PylaError) as caught:
                    pyla.parse_text(
                        _header(',"parameters":{"withdraw_hp":%s}' % raw))
                self.assertEqual(caught.exception.field,
                                 "parameters.withdraw_hp")

    def test_an_unknown_parameter_lists_withdraw_hp(self):
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.parse_text(_header(',"parameters":{"nope":1}'))
        self.assertIn("withdraw_hp", caught.exception.expected)

    def test_the_editor_sets_it_and_round_trips(self):
        document = pyla.parse_text(_header(""))
        edited = pyla.set_field(document, "withdraw_hp", 0.55)
        self.assertEqual(edited.parameters["withdraw_hp"], 0.55)
        again = pyla.parse_text(edited.canonical(), "mine.pyla")
        self.assertEqual(again.parameters["withdraw_hp"], 0.55)

    def test_an_invalid_edit_is_rejected_before_a_write(self):
        document = pyla.parse_text(_header(""))
        with self.assertRaises(pyla.PylaError) as caught:
            pyla.set_field(document, "withdraw_hp", 0.99)
        self.assertEqual(caught.exception.field, "parameters.withdraw_hp")

    def test_the_bundled_universal_declares_no_withdraw(self):
        # The header stays free of a fixed threshold, so the brain keeps its
        # computed mode, solo and pressure defaults until someone sets one.
        document = pyla.parse_file(UNIVERSAL)
        self.assertNotIn("withdraw_hp", document.parameters)
        self.assertEqual(document.parameters, {})


class WithdrawBrainTest(unittest.TestCase):
    def _run(self, options, hp=0.55, frames=10):
        world = World(width=1280, height=720)
        world.player = Rect(600, 600, 680, 680)
        world.enemies = [Rect(620, 500, 700, 580)]
        world.player_hp = hp
        rec = Rec()
        song = load(UNIVERSAL)
        api = PlaystyleAPI(world, {"bull": dict(BULL)},
                           rec.actions("gem_grab"), options=options,
                           mode="gem_grab")
        moves = [song.run(api.globals()) for _ in range(frames)]
        return song, rec, moves

    def test_without_the_parameter_the_default_threshold_stays(self):
        song, rec, moves = self._run({})
        self.assertEqual(song.exceptions, 0, song.last_error)
        # Gem Grab at 55% with one enemy in reach is above the computed
        # threshold: the brain fights, it does not disengage.
        self.assertLessEqual(sum(m[1] for m in moves), 0.0)

    def test_a_declared_withdraw_makes_the_brain_back_off_earlier(self):
        song, rec, moves = self._run({"withdraw_hp": 0.85})
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(sum(m[1] for m in moves), 0.0)
        self.assertGreater(rec.attacks, 0, "a retreat still answers with shells")

    def test_health_above_a_declared_threshold_still_fights(self):
        song, rec, moves = self._run({"withdraw_hp": 0.90}, hp=0.92)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLessEqual(sum(m[1] for m in moves), 0.0)

    def test_a_garbage_option_falls_back_to_the_computed_threshold(self):
        song, rec, moves = self._run({"withdraw_hp": "nope"})
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLessEqual(sum(m[1] for m in moves), 0.0)


if __name__ == "__main__":
    unittest.main()
