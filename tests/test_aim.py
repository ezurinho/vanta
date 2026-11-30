"""Aim: lead with the real projectile speed, and a sim that honours it.

The old constants made every lead a few pixels, so "predicting" was the same
as aiming at the enemy's feet. The simulator ignored the aim point entirely,
which is why no bench could tell the difference.
"""
import unittest

from brawl_wraith.api import PROJECTILE_SPEED, PlaystyleAPI
from brawl_wraith.api import _intercept
from brawl_wraith.sim import SimDetector
from brawl_wraith.world import World


class LeadTest(unittest.TestCase):
    def test_a_crossing_target_is_led_by_its_travel_time(self):
        # 300 px away, crossing at 80 px/s, 479 px/s projectile: 0.63 s of
        # flight and about 50 px of lead, which is the physical answer.
        aim = _intercept((0.0, 0.0), (300.0, 0.0), (0.0, 80.0), PROJECTILE_SPEED)
        self.assertAlmostEqual(aim[0], 300.0, places=6)
        self.assertGreater(aim[1], 45.0)
        self.assertLess(aim[1], 56.0)

    def test_a_faster_shot_leads_less(self):
        slow = _intercept((0.0, 0.0), (300.0, 0.0), (0.0, 80.0), PROJECTILE_SPEED)
        fast = _intercept((0.0, 0.0), (300.0, 0.0), (0.0, 80.0), PROJECTILE_SPEED * 2)
        self.assertLess(fast[1], slow[1])

    def test_a_still_target_is_not_led(self):
        aim = _intercept((0.0, 0.0), (300.0, 0.0), (0.0, 0.0), PROJECTILE_SPEED)
        self.assertEqual(aim, (300.0, 0.0))


class ProjectileInfoTest(unittest.TestCase):
    def test_the_brawler_speed_reaches_the_api(self):
        api = PlaystyleAPI(World(width=1280, height=720),
                           {"bull": {"attack_projectile_speed": 420.0}},
                           {"brawler": "bull"})
        self.assertAlmostEqual(api.globals()["ATTACK_PROJ_SPEED"], 420.0)

    def test_without_a_brawler_value_the_default_holds(self):
        api = PlaystyleAPI(World(width=1280, height=720), {"bull": {}},
                           {"brawler": "bull"})
        self.assertAlmostEqual(api.globals()["ATTACK_PROJ_SPEED"], PROJECTILE_SPEED)


class SimAimTest(unittest.TestCase):
    def _sim(self):
        sim = SimDetector("gem_grab")
        sim.player = [640.0, 420.0]
        sim.enemy_base = [[700.0, 420.0], [640.0, 320.0]]
        sim.enemies = [list(p) for p in sim.enemy_base]
        return sim

    def test_a_shot_hits_the_enemy_it_is_aimed_at(self):
        sim = self._sim()
        sim.advance((0.0, 0.0), attacked=True, aim=(640.0, 320.0))
        self.assertAlmostEqual(sim.enemy_hp[1], 0.66)
        self.assertAlmostEqual(sim.enemy_hp[0], 1.0)

    def test_a_shot_at_empty_ground_hits_nobody(self):
        sim = self._sim()
        sim.advance((0.0, 0.0), attacked=True, aim=(900.0, 200.0))
        self.assertEqual(sim.enemy_hp, [1.0, 1.0])

    def test_without_an_aim_point_it_still_hits_the_nearest(self):
        sim = self._sim()
        sim.advance((0.0, 0.0), attacked=True)
        self.assertLess(sim.enemy_hp[0], 1.0)


if __name__ == "__main__":
    unittest.main()
