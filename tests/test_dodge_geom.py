"""Analytic cases for the time-parameterized dodge geometry.

The old planner judged one destination point.  These cases pin the path
behaviour: a step may be clear where it ends and still cross a shell on the
way, a pinch with no step at the configured margin still has a least-bad
step, and a shell already inside the reaction window stays a panic step
whose clearance is honestly negative.
"""
import math
import unittest

from vanta.core.dodge import (
    dodge_direction,
    dodge_from_config,
    dodge_path_clearance,
    dodge_threats,
)


def shot(x, y, vx, vy, radius=0.01):
    return {"x": x, "y": y, "vx": vx, "vy": vy, "radius": radius}


class PathGeometryTest(unittest.TestCase):
    def test_the_path_matches_the_analytic_destination_margin(self):
        # A head-on shell and a perpendicular step: after the body arrives,
        # the shell is still 0.07 from the destination.  The free distance is
        # 0.07 - body 0.024 - radius 0.01, and the path must report it.
        origin = (0.5, 0.5)
        shells = [shot(0.1, 0.5, 1.0, 0.0)]
        free = dodge_path_clearance(origin, (0.0, 1.0), shells)
        self.assertIsNotNone(free)
        self.assertAlmostEqual(free, 0.036, places=6)

    def test_every_normal_decision_is_safe_in_the_public_checker(self):
        for degrees in range(0, 360, 45):
            angle = math.radians(degrees)
            ux, uy = math.cos(angle), math.sin(angle)
            for distance in (0.18, 0.24, 0.32, 0.40):
                origin = (0.5, 0.5)
                shells = [shot(0.5 - ux * distance,
                               0.5 - uy * distance, ux, uy)]
                direction = dodge_direction(origin, shells)
                self.assertIsNotNone(direction, (degrees, distance))
                free = dodge_path_clearance(origin, direction, shells)
                self.assertIsNotNone(free)
                self.assertGreaterEqual(free, 0.008, (degrees, distance))

    def test_a_pinch_without_the_margin_still_takes_the_least_bad_step(self):
        # Two wide shells at right angles.  The best diagonal clears the body
        # by ~0.0055, less than the configured 0.008 clearance.  Standing
        # still is a guaranteed hit; the planner must take the diagonal.
        origin = (0.5, 0.5)
        shells = [shot(0.24, 0.5, 1.0, 0.0, 0.020),
                  shot(0.5, 0.24, 0.0, 1.0, 0.020)]
        direction = dodge_direction(origin, shells)
        self.assertIsNotNone(direction)
        self.assertNotEqual(direction, (0.0, 0.0),
                            "the planner stood still in a reachable pinch")
        free = dodge_path_clearance(origin, direction, shells)
        self.assertIsNotNone(free)
        self.assertGreaterEqual(free, 0.0, "the step still touches a shell")
        self.assertLess(free, 0.008, "this scene must be inside the margin")

    def test_a_panic_step_is_a_direction_but_the_clearance_is_negative(self):
        # 0.01 s away: no reachable step can clear the body.  The planner
        # still sends a best-effort perpendicular step so the game may save
        # it; the geometry does not pretend that step is clear.
        origin = (0.5, 0.5)
        shells = [shot(0.49, 0.5, 1.0, 0.0)]
        direction = dodge_direction(origin, shells)
        self.assertIsNotNone(direction)
        self.assertNotEqual(direction, (0.0, 0.0))
        self.assertGreater(abs(direction[1]), 0.7)
        free = dodge_path_clearance(origin, direction, shells)
        self.assertIsNotNone(free)
        self.assertLess(free, 0.0, "the panic step was called clear")

    def test_a_head_on_shell_is_met_with_a_perpendicular_path(self):
        for distance in (0.18, 0.24, 0.32, 0.40):
            origin = (0.5, 0.5)
            shells = [shot(0.5 - distance, 0.5, 1.0, 0.0)]
            direction = dodge_direction(origin, shells)
            self.assertIsNotNone(direction, distance)
            self.assertLess(abs(direction[0]), 0.2, distance)
            self.assertGreater(abs(direction[1]), 0.7, distance)
            free = dodge_path_clearance(origin, direction, shells)
            self.assertGreaterEqual(free, 0.008, distance)

    def test_a_wider_shell_leaves_less_free_distance(self):
        origin = (0.5, 0.5)
        free = []
        for radius in (0.006, 0.012, 0.018):
            shells = [shot(0.3, 0.5, 1.0, 0.0, radius)]
            value = dodge_path_clearance(origin, (0.0, 1.0), shells)
            self.assertIsNotNone(value)
            free.append(value)
        self.assertGreater(free[0], free[1])
        self.assertGreater(free[1], free[2])

    def test_no_shell_in_the_horizon_is_an_open_path(self):
        self.assertEqual(
            dodge_path_clearance((0.5, 0.5), (0.0, 1.0),
                                 [shot(0.9, 0.1, 0.0, 1.0)]),
            math.inf)

    def test_an_invalid_origin_or_direction_is_none(self):
        shells = [shot(0.1, 0.5, 1.0, 0.0)]
        self.assertIsNone(dodge_path_clearance(None, (0.0, 1.0), shells))
        self.assertIsNone(dodge_path_clearance((0.5, 0.5), None, shells))
        self.assertIsNone(dodge_path_clearance(
            (float("nan"), 0.5), (0.0, 1.0), shells))

    def test_a_wall_still_leaves_no_direction(self):
        self.assertEqual(
            dodge_direction((0.5, 0.5), [shot(0.1, 0.5, 1.0, 0.0)],
                            walls=[(0.4, 0.4, 0.6, 0.6)]),
            (0.0, 0.0))

    def test_the_configured_entry_point_returns_a_unit_step(self):
        shells = [shot(0.1, 0.5, 1.0, 0.0)]
        direction = dodge_from_config((0.5, 0.5), shells)
        self.assertIsNotNone(direction)
        self.assertAlmostEqual(math.hypot(*direction), 1.0, places=6)

    def test_the_same_scene_is_deterministic(self):
        origin = (0.5, 0.5)
        shells = [shot(0.24, 0.5, 1.0, 0.0, 0.020),
                  shot(0.5, 0.24, 0.0, 1.0, 0.020)]
        self.assertEqual(dodge_direction(origin, shells),
                         dodge_direction(origin, shells))


class ImpactTimeTest(unittest.TestCase):
    """First contact, not closest approach, is the urgency the step needs."""

    def test_head_on_impact_is_the_gap_over_speed(self):
        # Body 0.024 + shell 0.01 = 0.034 of reach; the shell starts 0.4
        # away and closes at 1.0/s, so it touches at 0.366 s, not at the
        # 0.4 s closest approach.
        threats = dodge_threats((0.5, 0.5), [shot(0.1, 0.5, 1.0, 0.0)])
        self.assertEqual(len(threats), 1)
        self.assertAlmostEqual(threats[0].impact, 0.366, places=6)
        self.assertAlmostEqual(threats[0].t, 0.4, places=6)
        self.assertFalse(threats[0].urgent)

    def test_a_shell_already_touching_is_urgent_at_zero(self):
        threats = dodge_threats((0.5, 0.5), [shot(0.48, 0.5, 1.0, 0.0)])
        self.assertEqual(len(threats), 1)
        self.assertEqual(threats[0].impact, 0.0)
        self.assertTrue(threats[0].urgent)

    def test_soonest_keeps_the_earlier_impact_not_the_earlier_closest(self):
        # A is far but fast: closest approach 0.10 s, impact 0.0915 s.
        # B is close but slow: closest approach 0.40 s, impact 0.022 s.
        # B hits first; the old cutoff (min t + 0.05 = 0.15) kept A only,
        # and the new cutoff (min impact + 0.05 = 0.072) keeps B only.
        shells = [shot(0.1, 0.5, 4.0, 0.0),
                  shot(0.464, 0.5, 0.09, 0.0)]
        all_threats = dodge_threats(
            (0.5, 0.5), shells, reaction_ms=0.0, priority="worst")
        soonest = dodge_threats(
            (0.5, 0.5), shells, reaction_ms=0.0, priority="soonest")
        self.assertEqual(len(all_threats), 2)
        self.assertEqual(len(soonest), 1)
        self.assertEqual(soonest[0].x, 0.464)
        self.assertGreater(soonest[0].t, all_threats[0].t)
        self.assertLess(soonest[0].impact, all_threats[0].impact)

    def test_a_shell_past_the_body_is_not_a_threat(self):
        # Moving away: the closest approach is behind the body (t < 0).
        self.assertEqual(
            dodge_threats((0.5, 0.5), [shot(0.6, 0.5, 1.0, 0.0)]), [])

    def test_a_shell_that_only_grazes_the_margin_never_touches(self):
        # Miss 0.038 is inside the 0.034 reach + 0.008 clearance, so the
        # shell is still a threat, but it never touches the body.
        threats = dodge_threats(
            (0.5, 0.5), [shot(0.1, 0.538, 1.0, 0.0)])
        self.assertEqual(len(threats), 1)
        self.assertTrue(math.isinf(threats[0].impact))
        self.assertFalse(threats[0].urgent)


if __name__ == "__main__":
    unittest.main()
