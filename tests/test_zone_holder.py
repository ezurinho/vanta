"""zone_holder: objective first, keeps shooting distance, backs off at low HP."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.harness import check_env, fuzz_env  # noqa: E402

ZONE = os.path.join(ROOT, "playstyles", "zone_holder.pyla")


def run_zone(**over):
    ctx, _calls = check_env.base_context("no_enemies_no_ball")
    ctx.update({
        "mode": "hot_zone",
        "objective_point": (900.0, 400.0),
        "player_hp": 0.9,
        "is_super_ready": True,
        "is_gadget_ready": True,
    })
    ctx.update(over)
    code, _ = fuzz_env.load_playstyle_code(ZONE)
    g = dict(check_env.SAFE_GLOBALS)
    g.update(ctx)
    g["__builtins__"] = {}
    hits = {"attack": 0, "super": 0, "gadget": 0}
    g["attack"] = lambda *a, **k: hits.__setitem__("attack", hits["attack"] + 1)
    g["use_super"] = lambda *a, **k: hits.__setitem__("super", hits["super"] + 1)
    g["use_gadget"] = lambda *a, **k: hits.__setitem__("gadget", hits["gadget"] + 1)
    # A path helper that declines makes the file use its own stick fallback,
    # so the tests see a real direction instead of a constant fixture vector.
    g["move_towards"] = lambda *a, **k: None
    exec(code, g)
    return g["movement"], hits


class ZoneHolderTest(unittest.TestCase):
    def test_it_walks_to_the_objective_point(self) -> None:
        mv, _ = run_zone()
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "must walk right toward x=900")
        self.assertLess(mv[1], 0.0, "objective is above the body at y=400")

    def test_without_an_objective_point_it_uses_the_map_centre(self) -> None:
        mv, _ = run_zone(objective_point=None)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "map centre (640,360) is above the body")
        self.assertLess(abs(mv[0]), 5.0, "same column as the centre")

    def test_an_enemy_in_reach_gets_shots_and_the_ready_super(self) -> None:
        mv, hits = run_zone(enemy_data=[[660.0, 380.0, 740.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreaterEqual(hits["attack"], 1)
        self.assertGreaterEqual(hits["super"], 1)

    def test_low_health_backs_away_from_the_nearest_enemy(self) -> None:
        mv, _ = run_zone(player_hp=0.2,
                         enemy_data=[[900.0, 360.0, 980.0, 440.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0, "enemy is on the right, retreat goes left")

    def test_a_dropped_health_read_does_not_crash(self) -> None:
        mv, _ = run_zone(player_hp=None,
                         enemy_data=[[700.0, 380.0, 780.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)

    def test_junk_ranges_and_nan_enemy_fall_back_cleanly(self) -> None:
        mv, _ = run_zone(get_brawler_range=lambda name: None,
                         enemy_data=[[float("nan"), 0.0, 10.0, 10.0]])
        self.assertTrue(check_env.valid_move(mv), mv)


if __name__ == "__main__":
    unittest.main()
