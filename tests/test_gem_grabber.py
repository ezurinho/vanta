"""gem_grabber: loose gem first, centre with gems, back off at low HP."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.harness import check_env, fuzz_env  # noqa: E402

GEM = os.path.join(ROOT, "playstyles", "gem_grabber.pyla")


def run_gem(**over):
    ctx, _calls = check_env.base_context("no_enemies_no_ball")
    ctx.update({
        "mode": "gem_grab",
        "objective_point": (640.0, 200.0),
        "player_hp": 0.9,
        "is_super_ready": True,
        "is_gadget_ready": True,
    })
    ctx.update(over)
    code, _ = fuzz_env.load_playstyle_code(GEM)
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


class GemGrabberTest(unittest.TestCase):
    def test_walks_toward_a_loose_gem(self) -> None:
        mv, _ = run_gem(find_gem=lambda: (820.0, 440.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "gem is on the right of the body")

    def test_without_a_gem_helper_it_walks_to_the_objective_point(self) -> None:
        mv, _ = run_gem()
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "objective point is above the body")

    def test_a_raising_or_nan_gem_read_is_ignored(self) -> None:
        def boom():
            raise RuntimeError("gem detector failed")

        for helper in (boom, lambda: None, lambda: (float("nan"), float("nan"))):
            mv, _ = run_gem(find_gem=helper)
            self.assertTrue(check_env.valid_move(mv), mv)
            self.assertLess(mv[1], 0.0, "falls back to the objective point")

    def test_without_objective_point_it_uses_the_map_centre(self) -> None:
        mv, _ = run_gem(objective_point=None,
                        map_center_point=lambda: (900.0, 440.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "map centre is right of the body")

    def test_gem_radius_option_controls_when_a_gem_is_chased(self) -> None:
        # me (640,440), objective (640,200): a gem 8 tiles right is out of the
        # default 6-tile radius, so the body goes up; a 12-tile radius chases.
        far = (1120.0, 440.0)
        mv, _ = run_gem(find_gem=lambda: far)
        self.assertLess(mv[1], 0.0, "default radius ignores a far gem")
        mv, _ = run_gem(find_gem=lambda: far, options={"gem_radius": 12.0})
        self.assertGreater(mv[0], 10.0, "wide radius walks to the gem")

    def test_an_enemy_in_reach_gets_shots_and_the_ready_super(self) -> None:
        mv, hits = run_gem(enemy_data=[[660.0, 380.0, 740.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreaterEqual(hits["attack"], 1)
        self.assertGreaterEqual(hits["super"], 1)

    def test_low_health_backs_away_from_the_nearest_enemy(self) -> None:
        mv, _ = run_gem(player_hp=0.2,
                        enemy_data=[[900.0, 360.0, 980.0, 440.0]],
                        find_gem=lambda: (1000.0, 440.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0, "enemy is on the right, retreat goes left")

    def test_a_dropped_health_read_does_not_crash(self) -> None:
        mv, _ = run_gem(player_hp=None,
                        enemy_data=[[700.0, 380.0, 780.0, 460.0]])
        self.assertTrue(check_env.valid_move(mv), mv)

    def test_junk_ranges_nan_enemy_and_raising_enemy_helper_are_safe(self) -> None:
        def boom(*a, **k):
            raise RuntimeError("enemy read failed")

        mv, _ = run_gem(get_brawler_range=lambda name: None,
                        enemy_data=[[float("nan"), 0.0, 10.0, 10.0]])
        self.assertTrue(check_env.valid_move(mv), mv)
        mv, _ = run_gem(find_closest_enemy=boom)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[1], 0.0, "still walks to the objective point")

    def test_the_stick_never_leaves_the_joystick_circle(self) -> None:
        mv, _ = run_gem(objective_point=(2000.0, 2000.0),
                        move_towards=lambda *a, **k: (120.0, 120.0))
        self.assertTrue(check_env.valid_move(mv), mv)

    def test_a_shell_dodge_overrides_the_gem_walk(self) -> None:
        mv, _ = run_gem(find_gem=lambda: (820.0, 440.0),
                        dodge_point=lambda *a, **k: (640.0, 560.0))
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[1], 10.0, "dodge point is below the body")

    def test_a_raising_dodge_helper_is_ignored(self) -> None:
        def boom(*a, **k):
            raise RuntimeError("dodge failed")

        mv, _ = run_gem(find_gem=lambda: (820.0, 440.0), dodge_point=boom)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertGreater(mv[0], 10.0, "gem walk survives a broken dodge helper")

    def test_low_health_prefers_cover_the_enemy_cannot_hit(self) -> None:
        def hittable(a, b, walls, skill="attack"):
            return not (b[1] > 500.0)
        mv, _ = run_gem(player_hp=0.2,
                        enemy_data=[[900.0, 360.0, 980.0, 440.0]],
                        find_gem=lambda: (1000.0, 440.0),
                        is_enemy_hittable=hittable)
        self.assertTrue(check_env.valid_move(mv), mv)
        self.assertLess(mv[0], 0.0)


if __name__ == "__main__":
    unittest.main()
