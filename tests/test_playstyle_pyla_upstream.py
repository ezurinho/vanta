"""The upstream pyla-playstyles bundle loads and plays a brawl ball frame."""

from __future__ import annotations

import json
import os
import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.sandbox import load, read_meta
from vanta.core.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYSTYLE = os.path.join(HERE, "..", "playstyles", "pyla_ball_hawk.pyla")
INDEX = os.path.join(HERE, "..", "playstyles", "index.json")
BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}


class Rec:
    def __init__(self):
        self.shots = []

    def actions(self):
        return {
            "brawler": "bull",
            "gadget_ready": False, "super_ready": False,
            "hypercharge_ready": False,
            "attack": lambda **kw: self.shots.append(kw),
            "super": lambda *args, **kw: None,
            "gadget": lambda *args, **kw: None,
            "hypercharge": lambda *args, **kw: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def world():
    value = World(width=1280, height=720)
    value.player = Rect(600, 600, 680, 680)
    value.player_hp = 1.0
    value.ball = (630.0, 590.0)
    return value


class PylaUpstreamTest(unittest.TestCase):
    def test_the_index_names_the_upstream_file(self) -> None:
        rows = json.load(open(INDEX, encoding="utf-8"))["playstyles"]
        row = next(item for item in rows if item["file"] == "pyla_ball_hawk.pyla")
        self.assertFalse(row["active"], "the VANTA build stays the active style")
        self.assertEqual(row["mode"], "brawl ball")

    def test_the_header_matches_the_bundled_row(self) -> None:
        meta, _code = read_meta(PLAYSTYLE)
        rows = json.load(open(INDEX, encoding="utf-8"))["playstyles"]
        row = next(item for item in rows if item["file"] == "pyla_ball_hawk.pyla")
        self.assertEqual(meta["name"], row["name"])
        self.assertEqual(meta["author"], "ezur (pyla-playstyles)")

    def test_it_plays_a_brawl_ball_frame(self) -> None:
        rec = Rec()
        song = load(PLAYSTYLE)
        api = PlaystyleAPI(world(), {"bull": dict(BULL)}, rec.actions(),
                           mode="brawl_ball")
        movement = song.run(api.globals())
        self.assertIsNotNone(movement, "the style returned no movement")
        if isinstance(movement, dict):
            self.assertIn("x", movement)
            self.assertIn("y", movement)
        else:
            self.assertEqual(len(movement), 2, movement)
            self.assertTrue(all(isinstance(value, (int, float)) for value in movement))


if __name__ == "__main__":
    unittest.main()
