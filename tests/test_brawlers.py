"""Every live brawler, under the name the playstyle actually receives."""
from __future__ import annotations

import json
import os
import unittest

from vanta.core import brawlers
from vanta.core.defaults import BULL


class FullRosterTest(unittest.TestCase):
    def test_every_live_brawler_is_in_the_roster(self):
        self.assertEqual(len(brawlers.ROSTER), 109)
        ids = [brawler.id for brawler in brawlers.ROSTER]
        self.assertEqual(len(set(ids)), 109)
        self.assertEqual(len(brawlers.BY_ID), 109)
        self.assertEqual(set(brawlers.KITS), set(ids))
        self.assertEqual(set(brawlers.RARITY), set(ids))

    def test_every_brawler_has_a_valid_role_reach_and_traits(self):
        for brawler in brawlers.ROSTER:
            with self.subTest(brawler=brawler.id):
                self.assertIn(brawler.role, brawlers.ROLE_LABEL)
                self.assertIn(brawler.reach, brawlers.REACH_LABEL)
                self.assertTrue(brawler.name)
                for trait, value in brawler.traits.items():
                    self.assertIn(trait, brawlers.TRAIT_LABEL)
                    self.assertGreaterEqual(float(value), 0.0)
                    self.assertLessEqual(float(value), 1.0)

    def test_the_roster_file_is_the_same_data(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "assets", "roster.json")
        with open(path, encoding="utf-8") as fh:
            stored = json.load(fh)
        self.assertEqual([entry["id"] for entry in stored["brawlers"]],
                         [brawler.id for brawler in brawlers.ROSTER])
        self.assertEqual(len(stored["face_ids"]), 109)

    def test_the_old_underscore_ids_and_pyla_names_resolve(self):
        for old, slug in (("el_primo", "elprimo"), ("mr_p", "mrp"),
                          ("8_bit", "8bit"), ("larry_lawrie", "larrylawrie"),
                          ("r_t", "rt"), ("thunder_frogs", "thunderfrogs")):
            with self.subTest(old=old):
                self.assertIs(brawlers.resolve(old), brawlers.BY_ID[slug])
                self.assertTrue(brawlers.known(old))
                self.assertEqual(brawlers.kit_for(old), brawlers.kit_for(slug))
        self.assertIsNone(brawlers.resolve("not-a-real-brawler"))
        self.assertFalse(brawlers.known("not-a-real-brawler"))

    def test_the_new_brawlers_keep_their_display_names(self):
        self.assertEqual(brawlers.BY_ID["8bit"].name, "8-Bit")
        self.assertEqual(brawlers.BY_ID["elprimo"].name, "El Primo")
        self.assertEqual(brawlers.BY_ID["mrp"].name, "Mr. P")
        self.assertEqual(brawlers.BY_ID["thunderfrogs"].name, "Thunder Frogs")
        self.assertEqual(brawlers.BY_ID["8bit"].initials, "8B")


class RealKitTest(unittest.TestCase):
    def test_every_brawler_carries_a_complete_real_kit(self):
        for brawler in brawlers.ROSTER:
            with self.subTest(brawler=brawler.id):
                kit = brawlers.kit_for(brawler.id)
                self.assertEqual(set(kit), set(brawlers.KIT_KEYS))
                # A speed boost or a body-check has no throwing range: the
                # game's own 0 is real there, not a missing read. Every
                # brawler still has an attack and a walk speed.
                self.assertGreaterEqual(kit["safe_range"], 0)
                self.assertGreater(kit["attack_range"], 0)
                self.assertGreaterEqual(kit["super_range"], 0)
                self.assertGreater(kit["speed"], 0)

    def test_the_range_comes_from_the_brawler_not_from_its_reach(self):
        # Bull and Piper share no reach, but two long-range brawlers with
        # different kits must not share a range either.
        piper = brawlers.kit_for("piper")
        brock = brawlers.kit_for("brock")
        self.assertEqual(piper["attack_range"], 640.0)
        self.assertEqual(brock["attack_range"], 576.0)
        self.assertNotEqual(piper["attack_range"], brock["attack_range"])
        self.assertGreater(piper["attack_range"],
                           brawlers.kit_for("bull")["attack_range"])

    def test_the_kit_publishes_the_real_flags_and_super_type(self):
        thunder = brawlers.kit_for("thunderfrogs")
        self.assertEqual(thunder["super_type"], "charge")
        self.assertTrue(thunder["ignore_walls_for_attacks"])
        self.assertEqual(thunder["attack_projectile_speed"], 3500)
        shelly = brawlers.kit_for("shelly")
        self.assertEqual(shelly["super_type"], "damage")
        self.assertFalse(shelly["ignore_walls_for_attacks"])

    def test_an_unknown_id_falls_back_to_bull(self):
        self.assertEqual(brawlers.kit_for("not-a-real-brawler"), dict(BULL))


if __name__ == "__main__":
    unittest.main()
