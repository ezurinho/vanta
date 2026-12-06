"""Aim: lead with the real projectile speed, and a sim that honours it.

The old constants made every lead a few pixels, so "predicting" was the same
as aiming at the enemy's feet. The sim now gives the shot real flight time,
which is what lets the bench score the lead instead of a wide cone.
"""
import math
import unittest

from vanta.core.api import PROJECTILE_SPEED, PlaystyleAPI, _intercept
from vanta.core.sim import ENEMY_RATE, ENEMY_SWAY, SHOT_SPEED, SimDetector
from vanta.core.world import World


def landing_point(sim, index):
    """Where the sim's own patrol will be when a shot from here arrives.

    Solved numerically against the patrol formula, so the test measures the
    lead the engine would need rather than a hand-tuned number.
    """
    origin = tuple(sim.player)
    base = sim.enemy_base[index]

    def pos(t):
        y = base[1] + math.sin((sim.t + t) * ENEMY_RATE + index) * ENEMY_SWAY
        return (base[0], max(120.0, min(sim.height - 80.0, y)))

    lo, hi = 0.0, 1.0
    for _ in range(50):
        mid = (lo + hi) / 2.0
        p = pos(mid)
        if math.hypot(p[0] - origin[0], p[1] - origin[1]) > SHOT_SPEED * mid:
            lo = mid
        else:
            hi = mid
    return pos((lo + hi) / 2.0)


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

    def test_the_shot_speed_scales_with_the_capture(self):
        # The roster stores the game's 4000 stat, not 4000 px/s: that is
        # 480 px/s at 720p and 720 at 1080p. The old 4000 lead was ~8x
        # too short, and 420 on the 1080p frame fell a third short.
        api = PlaystyleAPI(World(width=1280, height=720),
                           {"cosmo": {"attack_projectile_speed": 4000.0}},
                           {"brawler": "cosmo"})
        self.assertAlmostEqual(api.globals()["ATTACK_PROJ_SPEED"], 480.0)
        api = PlaystyleAPI(World(width=1920, height=1080),
                           {"cosmo": {"attack_projectile_speed": 4000.0}},
                           {"brawler": "cosmo"})
        self.assertAlmostEqual(api.globals()["ATTACK_PROJ_SPEED"], 720.0)
        api = PlaystyleAPI(World(width=1920, height=1080), {"bull": {}},
                           {"brawler": "bull"})
        self.assertAlmostEqual(api.globals()["ATTACK_PROJ_SPEED"],
                               PROJECTILE_SPEED * 1.5)


class SimAimTest(unittest.TestCase):
    def _sim(self):
        sim = SimDetector("gem_grab")
        sim.player = [640.0, 600.0]
        sim.enemy_base = [[810.0, 520.0], [300.0, 200.0]]
        sim.enemies = [list(p) for p in sim.enemy_base]
        sim.enemy_chase = False     # a crossing target, not an incoming one
        return sim

    def _settle(self, sim, frames=50):
        for _ in range(frames):
            sim.advance((0.0, 0.0))

    def test_a_shot_takes_time_to_land(self):
        # 188 px at 479 px/s is 0.4 s: nothing is damaged on the frame the
        # trigger is pulled.
        sim = self._sim()
        sim.advance((0.0, 0.0), attacked=True, aim=tuple(sim.enemies[0]))
        self.assertEqual(sim.shots_fired, 1)
        self.assertEqual(sim.shots_hit, 0)
        self.assertEqual(sim.enemy_hp, [1.0, 1.0])

    def test_the_lead_reaches_a_walking_target(self):
        sim = self._sim()
        sim.advance((0.0, 0.0), attacked=True, aim=landing_point(sim, 0))
        self._settle(sim)
        self.assertEqual(sim.shots_hit, 1)
        self.assertAlmostEqual(sim.enemy_hp[0], 0.66)
        self.assertAlmostEqual(sim.enemy_hp[1], 1.0)

    def test_aiming_at_the_body_misses_the_walk(self):
        # The same shot without the lead arrives where the enemy was, which
        # is the whole point of the bench column.
        sim = self._sim()
        sim.advance((0.0, 0.0), attacked=True, aim=tuple(sim.enemies[0]))
        self._settle(sim)
        self.assertEqual(sim.shots_hit, 0)
        self.assertEqual(sim.enemy_hp[0], 1.0)

    def test_a_shot_at_empty_ground_hits_nobody(self):
        sim = self._sim()
        sim.advance((0.0, 0.0), attacked=True, aim=(760.0, 480.0))
        self._settle(sim)
        self.assertEqual(sim.enemy_hp, [1.0, 1.0])
        self.assertEqual(sim.shots_hit, 0)

    def test_without_an_aim_point_it_still_hits_the_nearest(self):
        # Auto-aim at the body lands only at knife range, where the walk over
        # the flight time is shorter than a body.
        sim = self._sim()
        sim.player = [810.0, 575.0]
        sim.advance((0.0, 0.0), attacked=True)
        self._settle(sim, 25)
        self.assertLess(sim.enemy_hp[0], 1.0)


if __name__ == "__main__":
    unittest.main()
