"""A loaded playstyle keeps its header targeting, and doctor names a typo."""
from __future__ import annotations

import os
import tempfile
import unittest

from vanta.core import doctor
from vanta.core.sandbox import load

HEADER = ('{"schema":"vanta.pyla","schema_version":1,"id":"mine",'
          '"name":"Mine","brawlers":["shelly","elprimo"],'
          '"gamemodes":["brawl ball"]}\n')


class PlaystyleTargetTest(unittest.TestCase):
    def test_the_loaded_playstyle_carries_its_brawlers_and_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mine.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(HEADER + "movement = (0.0, 0.0)\n")
            song = load(path)
        self.assertEqual(song.brawlers, ["shelly", "elprimo"])
        self.assertEqual(song.gamemodes, ["brawl ball"])

    def test_a_file_without_a_header_targets_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plain.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("movement = (0.0, 0.0)\n")
            song = load(path)
        self.assertEqual(song.brawlers, ["all"])
        self.assertEqual(song.gamemodes, ["all"])


class RosterCheckTest(unittest.TestCase):
    def test_a_known_roster_and_all_pass_quietly(self):
        self.assertIsNone(doctor.roster_check(["all"]))
        self.assertIsNone(doctor.roster_check(["Shelly", "El Primo"]))
        self.assertIsNone(doctor.roster_check([]))

    def test_a_name_the_roster_lacks_is_named(self):
        check = doctor.roster_check(["shelly", "shellyy"])
        self.assertIsNotNone(check)
        self.assertEqual(check.state, "warn")
        self.assertIn("shellyy", check.detail)
        self.assertNotIn("shelly,", check.detail)


if __name__ == "__main__":
    unittest.main()
