"""bounty_hunter: keeps the shooting band, fires in reach, backs off on low HP."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.harness import check_env, fuzz_env  # noqa: E402

BOUNTY = os.path.join(ROOT, "playstyles", "bounty_hunter.pyla")


def run_bounty(**over):
    ctx, _calls = check_env.base_context("no_enemies_no_ball")
    ctx.update({
        "mode": "bounty",
        "objective_point": (640.0, 200.0),
        "player_hp": 0.9,
        "is_super_ready": True,
        "is_gadget_ready": True,
    })
    ctx.update(over)
    code, _ = fuzz_env.load_playstyle_code(BOUNTY)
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


class BountyHunterTest(unittest.TestCase):
    def test_without_enemies_it_holds_the_objective(self) -> None:
        mv, _ = run_bounty()
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "objective is above the body at y=400")

    def test_without_objective_it_uses_the_map_centre(self) -> None:
        mv, _ = run_bounty(objective_point=None,
                           map_center_point=lambda: (900.0, 440.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "map centre is right of the body")

    def test_enemy_inside_the_band_makes_it_step_away(self) -> None:
        # me (640,440), enemy at (760,440): gap ~2 tiles, inside the default 4.
        mv, hits = run_bounty(enemy_data=[[720.0, 400.0, 800.0, 480.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0, "enemy on the right, the body steps left")
        self.assertGreaterEqual(hits["attack"], 1, "it still fires inside reach")

    def test_enemy_out_of_range_is_closed_in_but_not_strafed(self) -> None:
        # enemy 12 tiles right: outside attack range (5.68 tiles), so walk in.
        mv, hits = run_bounty(enemy_data=[[1040.0, 400.0, 1120.0, 480.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "enemy on the right, body walks right")
        self.assertEqual(hits["attack"], 0, "no shot out of range")

    def test_an_enemy_in_reach_gets_shots_and_the_ready_super(self) -> None:
        # gap ~4.2 tiles: inside attack range, outside the 4-tile keep band.
        mv, hits = run_bounty(enemy_data=[[750.0, 380.0, 830.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreaterEqual(hits["attack"], 1)
        self.assertGreaterEqual(hits["super"], 1)

    def test_keep_distance_option_widens_the_band(self) -> None:
        box = [[750.0, 380.0, 830.0, 460.0]]
        mv, _ = run_bounty(enemy_data=box)
        self.assertGreaterEqual(mv[0], 0.0, "at 4.2 tiles the body does not back off")
        self.assertLess(mv[1], 0.0, "default band walks to the objective instead")
        mv, _ = run_bounty(enemy_data=box, options={"keep_distance": 8.0})
        self.assertLess(mv[0], 0.0, "wide band backs away from a 4.2-tile enemy")

    def test_low_health_backs_away_even_out_of_the_band(self) -> None:
        mv, _ = run_bounty(player_hp=0.2,
                           enemy_data=[[900.0, 400.0, 980.0, 480.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0, "enemy on the right, retreat goes left")

    def test_gadget_fires_at_mid_health_with_enemy_close(self) -> None:
        _, hits = run_bounty(player_hp=0.45,
                             enemy_data=[[660.0, 380.0, 740.0, 460.0]])
        self.assertGreaterEqual(hits["gadget"], 1)
        _, hits = run_bounty(player_hp=0.9,
                             enemy_data=[[660.0, 380.0, 740.0, 460.0]])
        self.assertEqual(hits["gadget"], 0, "healthy body keeps the gadget")

    def test_a_dropped_health_read_does_not_crash(self) -> None:
        mv, _ = run_bounty(player_hp=None,
                           enemy_data=[[700.0, 380.0, 780.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)

    def test_junk_ranges_nan_enemy_and_raising_helper_are_safe(self) -> None:
        def boom(*a, **k):
            raise RuntimeError("enemy read failed")

        mv, _ = run_bounty(get_brawler_range=lambda name: None,
                           enemy_data=[[float("nan"), 0.0, 10.0, 10.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        mv, _ = run_bounty(find_closest_enemy=boom)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "still walks to the objective point")

    def test_the_stick_never_leaves_the_joystick_circle(self) -> None:
        mv, _ = run_bounty(objective_point=(2000.0, 2000.0),
                           move_towards=lambda *a, **k: (120.0, 120.0))
        self.assertTrue(check_env.valid_move(mv), mv)

    def test_the_brain_survives_hostile_states(self) -> None:
        info = fuzz_env.load_brawlers()
        result = fuzz_env.fuzz_one(BOUNTY, 250, 1000, info)
        self.assertEqual(result["failures"], {})

    def test_a_shell_dodge_overrides_the_band_plan(self) -> None:
        mv, _ = run_bounty(dodge_point=lambda *a, **k: (640.0, 560.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[1], 10.0, "dodge point is below the body")

    def test_a_dodge_vector_is_converted_to_a_step(self) -> None:
        mv, _ = run_bounty(dodge_vector=lambda *a, **k: (-1.0, 0.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], -10.0, "vector left becomes a left walk")

    def test_a_raising_dodge_helper_is_ignored(self) -> None:
        def boom(*a, **k):
            raise RuntimeError("dodge failed")

        mv, _ = run_bounty(dodge_point=boom)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "objective walk survives a broken dodge helper")

    def test_low_health_prefers_cover_the_enemy_cannot_hit(self) -> None:
        def hittable(a, b, walls, skill="attack"):
            return not (b[1] > 500.0)
        mv, _ = run_bounty(player_hp=0.2,
                           enemy_data=[[760.0, 400.0, 840.0, 480.0]],
                           is_enemy_hittable=hittable)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0)


if __name__ == "__main__":
    unittest.main()
