"""The gas step must leave the cloud, not walk along an open side."""

from __future__ import annotations

import os
import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYSTYLE = os.path.join(HERE, "..", "playstyles", "bush_camper.pyla")


def api_with(gas):
    value = World(width=1280, height=720)
    value.player = Rect(600, 600, 680, 680)
    value.gas = gas
    actions = {"brawler": "bull", "attack": lambda *a, **k: None,
               "super": lambda *a, **k: None, "gadget": lambda *a, **k: None,
               "hypercharge": lambda *a, **k: None}
    return PlaystyleAPI(value, {"bull": {"safe_range": 210,
                                         "attack_range": 341,
                                         "super_range": 704,
                                         "super_type": "charge"}},
                        actions, mode="showdown_solo")


class EscapeGasTest(unittest.TestCase):
    def test_gas_on_the_right_steps_left_not_up(self) -> None:
        escape = api_with([Rect(700, 0, 1280, 720)]).globals()["escape_poison_gas"]
        move = escape(2.0)
        self.assertIsNotNone(move)
        self.assertLess(move[0], 0.0, "the body walks out to the left")
        self.assertEqual(move[1], 0.0, "an open vertical side is not gas")

    def test_gas_above_steps_down(self) -> None:
        escape = api_with([Rect(0, 0, 1280, 600)]).globals()["escape_poison_gas"]
        move = escape(2.0)
        self.assertIsNotNone(move)
        self.assertGreater(move[1], 0.0)
        self.assertEqual(move[0], 0.0)

    def test_gas_on_the_left_steps_right(self) -> None:
        escape = api_with([Rect(0, 0, 580, 720)]).globals()["escape_poison_gas"]
        move = escape(2.0)
        self.assertIsNotNone(move)
        self.assertGreater(move[0], 0.0)


if __name__ == "__main__":
    unittest.main()
