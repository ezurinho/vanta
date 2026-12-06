"""Shells in the air: track them, read them, step off the line."""
import unittest

from vanta.core.geometry import Rect
from vanta.core.threats import Cadence, dodge, escape_area, incoming, track


class TrackTest(unittest.TestCase):
    def test_two_frames_give_a_velocity(self):
        first = track([], [Rect(100, 100, 120, 120)], 0.1, 1.0)
        self.assertEqual(first[0]["vx"], 0.0)     # one frame is not a velocity
        second = track(first, [Rect(200, 100, 220, 120)], 0.1, 1.1)
        self.assertAlmostEqual(second[0]["vx"], 1000.0, places=3)
        self.assertAlmostEqual(second[0]["vy"], 0.0, places=3)

    def test_a_far_box_is_a_new_shell(self):
        first = track([], [Rect(100, 100, 120, 120)], 0.1, 1.0)
        moved = track(first, [Rect(900, 100, 920, 120)], 0.1, 1.1)
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0]["vx"], 0.0)

    def test_a_flicker_keeps_the_velocity(self):
        first = track([], [Rect(100, 100, 120, 120)], 0.1, 1.0)
        second = track(first, [Rect(200, 100, 220, 120)], 0.1, 1.1)
        frozen = track(second, [Rect(200, 100, 220, 120)], 0.1, 1.2)
        self.assertAlmostEqual(frozen[0]["vx"], 1000.0, places=3)


class IncomingTest(unittest.TestCase):
    def shell(self, x, y, vx, vy):
        return {"x": x, "y": y, "vx": vx, "vy": vy}

    def test_a_shell_on_this_line_is_incoming(self):
        hits = incoming([self.shell(0, 360, 900, 0)], (400, 360), 50)
        self.assertEqual(len(hits), 1)
        self.assertAlmostEqual(hits[0]["ttc"], 400 / 900.0, places=4)

    def test_a_shell_passing_wide_is_not(self):
        self.assertEqual(incoming([self.shell(0, 200, 900, 0)], (400, 360), 50), [])

    def test_a_shell_already_past_is_not(self):
        self.assertEqual(incoming([self.shell(0, 360, -900, 0)], (400, 360), 50), [])

    def test_the_nearest_arrival_comes_first(self):
        near = self.shell(300, 360, 900, 0)
        far = self.shell(0, 360, 900, 0)
        hits = incoming([far, near], (400, 360), 50)
        self.assertLess(hits[0]["ttc"], hits[1]["ttc"])


class DodgeTest(unittest.TestCase):
    def test_steps_perpendicular_to_the_shell(self):
        shot = {"x": 0, "y": 360, "vx": 900, "vy": 0}
        point = dodge((400, 360), [shot], 50, 36.0, walls=(), step_tiles=2.0)
        self.assertIsNotNone(point)
        # A shell flying right is dodged up or down, never further right.
        self.assertAlmostEqual(point[0], 400.0, places=6)
        self.assertGreater(abs(point[1] - 360), 36.0)

    def test_nothing_to_dodge_returns_none(self):
        self.assertIsNone(dodge((400, 360), [], 50, 36.0))
        self.assertIsNone(dodge((400, 360), [{"x": 0, "y": 200, "vx": 900, "vy": 0}],
                                50, 36.0))

    def test_a_short_range_body_steps_through_the_shell(self):
        # Fired from the left, travelling right: closing on the shooter means
        # x has to fall, and the sideways component has to stay.
        shot = {"x": 0, "y": 360, "vx": 900, "vy": 0}
        away = dodge((400, 360), [shot], 50, 36.0, step_tiles=2.0)
        through = dodge((400, 360), [shot], 50, 36.0, step_tiles=2.0,
                        close_in=True)
        self.assertLess(through[0], away[0])
        self.assertGreater(abs(through[1] - 360), 36.0)

    def test_a_wall_on_one_side_sends_it_to_the_other(self):
        shot = {"x": 0, "y": 360, "vx": 900, "vy": 0}
        wall = Rect(300, 400, 500, 460)     # everything below the body
        point = dodge((400, 360), [shot], 50, 36.0, walls=[wall], step_tiles=2.0)
        self.assertLess(point[1], 360.0)

    def test_two_converging_shells_step_off_both_lines(self):
        # The perpendicular to either shell lies on the other one's line: the
        # step that survives both is the diagonal between them.
        right = {"x": 0, "y": 360, "vx": 900, "vy": 0}
        down = {"x": 400, "y": 0, "vx": 0, "vy": 900}
        point = dodge((400, 360), [right, down], 50, 36.0, step_tiles=2.0)
        self.assertIsNotNone(point)
        self.assertGreater(abs(point[0] - 400), 60.0)
        self.assertGreater(abs(point[1] - 360), 60.0)

    def test_a_volley_on_one_line_keeps_the_plain_step(self):
        # Two shells on the same line are one threat, not a crossfire: the
        # step has to be the one a single shell gets, or every volley would
        # walk the bot further than it needs and cost it the fight.
        one = {"x": 0, "y": 360, "vx": 900, "vy": 0}
        two = {"x": 60, "y": 360, "vx": 900, "vy": 0}
        alone = dodge((400, 360), [one], 50, 36.0, step_tiles=2.0)
        volley = dodge((400, 360), [one, two], 50, 36.0, step_tiles=2.0)
        self.assertAlmostEqual(volley[0], alone[0], places=6)
        self.assertAlmostEqual(volley[1], alone[1], places=6)


class AreaTest(unittest.TestCase):
    def test_inside_a_super_field_steps_out(self):
        area = Rect(300, 300, 500, 420)
        point = escape_area((400, 360), [area], 36.0)
        self.assertIsNotNone(point)
        self.assertFalse(area.contains(point))

    def test_outside_a_super_field_nothing_happens(self):
        self.assertIsNone(escape_area((10, 10), [Rect(300, 300, 500, 420)], 36.0))


class GunsTest(unittest.TestCase):
    """One reload clock per body, attributed from the shells themselves."""

    def setUp(self):
        from vanta.core.threats import Guns

        self.Guns = Guns

    def test_only_the_body_that_fired_is_marked_reloading(self):
        guns = self.Guns()
        a = Rect(100, 100, 160, 160)      # centre (130, 130)
        b = Rect(600, 100, 660, 160)      # centre (630, 130)
        guns.observe(0.0, [], [a, b], 36.0)
        shot = {"x": 170.0, "y": 130.0, "vx": 500.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [shot], [a, b], 36.0)
        guns.observe(2.0, [dict(shot, x=210.0)], [a, b], 36.0)
        self.assertEqual(guns.reloading(2.2), [])
        self.assertEqual(guns.reloading(2.7), [[130.0, 130.0]])

    def test_a_shell_is_attributed_at_birth_without_velocity(self):
        # A new shell has no previous frame to difference, so its velocity is
        # zero: the muzzle is the only evidence that it belongs to a body.
        guns = self.Guns()
        a = Rect(100, 100, 160, 160)
        b = Rect(600, 100, 660, 160)
        guns.observe(0.0, [], [a, b], 36.0)
        born = {"x": 140.0, "y": 130.0, "vx": 0.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [born], [a, b], 36.0)
        self.assertEqual(guns.tracks[0]["last"], 1.0)
        self.assertIsNone(guns.tracks[1]["last"])

    def test_two_bodies_close_together_do_not_share_one_gun(self):
        guns = self.Guns()
        a = Rect(100, 100, 160, 160)      # centre (130, 130)
        b = Rect(600, 100, 660, 160)
        guns.observe(0.0, [], [a, b], 36.0)
        shot = {"x": 170.0, "y": 130.0, "vx": 500.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [shot], [a, b], 36.0)
        # B walks onto A: one body inherits the gun, never both.
        near = Rect(160, 100, 220, 160)   # centre (190, 130)
        guns.observe(1.1, [], [a, near], 36.0)
        armed = [gun for gun in guns.tracks if gun["last"] is not None]
        self.assertEqual(len(armed), 1)

    def test_the_players_own_shell_does_not_arm_an_enemy(self):
        guns = self.Guns()
        a = Rect(300, 300, 360, 360)      # centre (330, 330)
        guns.observe(0.0, [], [a], 36.0)
        born = {"x": 300.0, "y": 330.0, "vx": 0.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [born], [a], 36.0, player=(300, 330))
        self.assertIsNone(guns.tracks[0]["last"])

    def test_a_teammates_shell_does_not_arm_an_enemy(self):
        guns = self.Guns()
        a = Rect(300, 300, 360, 360)      # enemy centre (330, 330)
        mate = Rect(260, 300, 320, 360)   # mate centre (290, 330)
        guns.observe(0.0, [], [a], 36.0)
        born = {"x": 300.0, "y": 330.0, "vx": 0.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [born], [a], 36.0, player=(900, 900), mates=[mate])
        self.assertIsNone(guns.tracks[0]["last"])

    def test_point_blank_at_the_enemy_is_still_its_shot(self):
        guns = self.Guns()
        a = Rect(300, 300, 360, 360)
        guns.observe(0.0, [], [a], 36.0)
        # Closer to the body than to the player: the enemy fired it.
        born = {"x": 340.0, "y": 330.0, "vx": 0.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [born], [a], 36.0, player=(300, 330))
        self.assertEqual(guns.tracks[0]["last"], 1.0)

    def test_a_shell_from_elsewhere_arms_nobody(self):
        guns = self.Guns()
        a = Rect(100, 100, 160, 160)
        b = Rect(600, 100, 660, 160)
        guns.observe(0.0, [], [a, b], 36.0)
        # Far from every body: a flicker, not a shot.
        far = {"x": 900.0, "y": 700.0, "vx": 500.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [far], [a, b], 36.0)
        self.assertEqual(guns.reloading(5.0), [])

    def test_a_shell_flying_at_a_body_is_not_its_shot(self):
        guns = self.Guns()
        a = Rect(100, 100, 160, 160)
        guns.observe(0.0, [], [a], 36.0)
        # Positioned just off the body but travelling towards it.
        at_body = {"x": 175.0, "y": 130.0, "vx": -500.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [at_body], [a], 36.0)
        self.assertIsNone(guns.tracks[0]["last"])

    def test_a_body_that_teleports_does_not_inherit_the_gun(self):
        guns = self.Guns()
        a = Rect(100, 100, 160, 160)
        guns.observe(0.0, [], [a], 36.0)
        shot = {"x": 170.0, "y": 130.0, "vx": 500.0, "vy": 0.0, "frames": 1}
        guns.observe(1.0, [shot], [a], 36.0)
        moved = Rect(900, 500, 960, 560)
        guns.observe(2.0, [], [moved], 36.0)
        self.assertIsNone(guns.tracks[0]["last"])


class CadenceTest(unittest.TestCase):
    def test_learns_the_gap_between_volleys(self):
        cadence = Cadence()
        cadence.observe(0.0, 0)
        cadence.observe(1.0, 1)
        cadence.observe(2.0, 2)
        cadence.observe(3.0, 3)
        self.assertAlmostEqual(cadence.interval, 1.0, places=6)

    def test_a_volley_of_three_is_not_three_reloads(self):
        cadence = Cadence()
        cadence.observe(0.0, 0)
        cadence.observe(1.0, 1)
        cadence.observe(1.05, 2)
        cadence.observe(1.10, 3)
        cadence.observe(1.50, 0)     # that volley is gone...
        cadence.observe(2.00, 1)     # ...and the next one opens
        self.assertAlmostEqual(cadence.interval, 1.0, places=6)

    def test_the_window_opens_before_the_next_volley(self):
        cadence = Cadence()
        cadence.observe(0.0, 0)
        cadence.observe(1.0, 1)
        cadence.observe(2.0, 2)      # two volleys: an interval exists now
        self.assertFalse(cadence.punish_window(2.3))
        self.assertTrue(cadence.punish_window(2.8))

    def test_no_interval_means_no_window(self):
        self.assertFalse(Cadence().punish_window(5.0))

    def test_a_prior_starts_the_match_knowing_the_rhythm(self):
        cadence = Cadence(prior=1.4)
        self.assertAlmostEqual(cadence.interval, 1.4, places=6)
        self.assertIsNone(cadence.since(3.0))     # nothing fired yet
        cadence.observe(3.0, 0)
        cadence.observe(4.0, 1)
        # The first volley only starts the clock: the prior stays until a
        # second one can actually measure a reload.
        self.assertAlmostEqual(cadence.interval, 1.4, places=6)
        cadence.observe(4.6, 0)
        cadence.observe(5.0, 1)
        self.assertLess(cadence.interval, 1.4)


if __name__ == "__main__":
    unittest.main()
