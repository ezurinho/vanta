"""showdown_survivor: out of the gas first, cubes when safe, finish the weak."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.harness import check_env, fuzz_env  # noqa: E402

SURVIVOR = os.path.join(ROOT, "playstyles", "showdown_survivor.pyla")


def run_survivor(**over):
    ctx, _calls = check_env.base_context("no_enemies_no_ball")
    ctx.update({
        "mode": "showdown_solo",
        "player_hp": 0.9,
        "is_super_ready": True,
        "is_gadget_ready": True,
        "map_center_point": lambda: (640.0, 360.0),
    })
    ctx.update(over)
    code, _ = fuzz_env.load_playstyle_code(SURVIVOR)
    g = dict(check_env.SAFE_GLOBALS)
    g.update(ctx)
    g["__builtins__"] = {}
    hits = {"attack": 0, "super": 0, "gadget": 0}
    g["attack"] = lambda *a, **k: hits.__setitem__("attack", hits["attack"] + 1)
    g["use_super"] = lambda *a, **k: hits.__setitem__("super", hits["super"] + 1)
    g["use_gadget"] = lambda *a, **k: hits.__setitem__("gadget", hits["gadget"] + 1)
    g["move_towards"] = lambda *a, **k: None
    exec(code, g)
    return g["movement"], hits


class ShowdownSurvivorTest(unittest.TestCase):
    def test_without_threats_it_holds_the_map_centre(self) -> None:
        mv, _ = run_survivor()
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "centre (640,360) is above the body at y=440")

    def test_gas_escape_beats_every_other_plan(self) -> None:
        mv, hits = run_survivor(
            escape_poison_gas=lambda *a, **k: (-75.0, 0.0),
            enemy_data=[[700.0, 400.0, 780.0, 480.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertAlmostEqual(mv[0], -75.0, places=3)
        self.assertAlmostEqual(mv[1], 0.0, places=3)
        self.assertGreaterEqual(hits["attack"], 1, "it still fires while leaving the gas")

    def test_a_safe_gas_helper_does_not_stop_the_plan(self) -> None:
        mv, _ = run_survivor(escape_poison_gas=lambda *a, **k: None)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "walks towards the centre")

    def test_a_safe_cube_is_collected_when_no_enemy_is_close(self) -> None:
        mv, _ = run_survivor(power_cube_to_collect=lambda *a, **k: (820.0, 440.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "cube is on the right")

    def test_collect_cubes_off_sends_it_to_the_centre(self) -> None:
        mv, _ = run_survivor(power_cube_to_collect=lambda *a, **k: (820.0, 440.0),
                             options={"collect_cubes": False})
        self.assertLess(abs(mv[0]), 5.0, "same column as the centre")

    def test_an_enemy_in_reach_gets_shots_and_the_ready_super(self) -> None:
        # gap ~4.1 tiles: inside attack range, outside the 4-tile keep band.
        mv, hits = run_survivor(enemy_data=[[750.0, 380.0, 830.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreaterEqual(hits["attack"], 1)
        self.assertGreaterEqual(hits["super"], 1)

    def test_enemy_inside_the_band_makes_it_step_away(self) -> None:
        mv, hits = run_survivor(enemy_data=[[700.0, 400.0, 780.0, 480.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0, "enemy on the right, the body steps left")
        self.assertGreaterEqual(hits["attack"], 1)

    def test_low_health_backs_away_even_against_a_weak_enemy(self) -> None:
        mv, _ = run_survivor(player_hp=0.2,
                             enemy_data=[[700.0, 400.0, 780.0, 480.0]],
                             enemy_health=[0.1])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0, "low health wins over the finish")

    def test_two_nearby_bodies_make_it_withdraw_above_half_health(self) -> None:
        mv, _ = run_survivor(player_hp=0.6, enemy_data=[
            [700.0, 400.0, 780.0, 480.0], [760.0, 380.0, 840.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0)

    def test_a_weak_close_enemy_is_finished(self) -> None:
        # 5 tiles right: outside the keep band is false (band 4) but inside
        # attack range; the weak bar turns the step into a push.
        mv, hits = run_survivor(enemy_data=[[740.0, 400.0, 820.0, 480.0]],
                                enemy_health=[0.25])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "steps in to finish")
        self.assertGreaterEqual(hits["attack"], 1)

    def test_shell_dodge_overrides_the_walk(self) -> None:
        mv, _ = run_survivor(dodge_point=lambda *a, **k: (640.0, 560.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[1], 10.0, "dodge point is below the body")

    def test_a_raising_gas_or_cube_helper_is_ignored(self) -> None:
        def boom(*a, **k):
            raise RuntimeError("helper failed")

        mv, _ = run_survivor(escape_poison_gas=boom,
                             power_cube_to_collect=boom,
                             find_power_cubes=boom)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0)

    def test_a_fuzz_seed_run_survives_hostile_states(self) -> None:
        result = fuzz_env.fuzz_one(SURVIVOR, 60, 1000, fuzz_env.load_brawlers())
        self.assertTrue(result["ok"], result.get("failures"))
        self.assertEqual(result["failures"], {})


if __name__ == "__main__":
    unittest.main()
