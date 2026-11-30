import unittest

from brawl_wraith.geometry import Rect
from brawl_wraith.modes import MODES, ObjectiveTracker, detect_from_id, get
from brawl_wraith.world import World


def world_with(**kw):
    w = World(width=1280, height=720)
    w.player = Rect(600, 600, 680, 680)
    for key, value in kw.items():
        setattr(w, key, value)
    return w


class RegistryTest(unittest.TestCase):
    def test_every_mode_has_a_win_condition_and_weights(self):
        for mode_id, mode in MODES.items():
            self.assertEqual(mode.id, mode_id)
            self.assertTrue(mode.win, mode_id)
            self.assertIn("objective", mode.weights, mode_id)
            self.assertGreaterEqual(mode.weights["objective"], 0.0)

    def test_unknown_mode_falls_back(self):
        self.assertEqual(get("not_a_mode").id, "brawl_ball")

    def test_aliases(self):
        self.assertEqual(detect_from_id("gemgrab").id, "gem_grab")
        self.assertEqual(detect_from_id("HOT ZONE").id, "hot_zone")
        self.assertEqual(detect_from_id("trio_showdown").id, "showdown_trio")

    def test_showdown_does_not_care_about_defending(self):
        self.assertEqual(MODES["showdown_solo"].weights["defend"], 0.0)

    def test_bounty_weights_survival_over_the_objective(self):
        bounty = MODES["bounty"]
        self.assertGreater(bounty.weights["survive"], bounty.weights["objective"])


class ObjectiveTest(unittest.TestCase):
    def test_gem_grab_goes_to_the_mine(self):
        w = world_with()
        point, urgency = ObjectiveTracker(get("gem_grab")).target(w)
        self.assertEqual(point, (640.0, 360.0))
        self.assertGreater(urgency, 0.0)

    def test_heist_goes_to_the_enemy_safe(self):
        # Your safe sits at the bottom (camera), the enemy's at the top.
        w = world_with(safes=[Rect(100, 520, 200, 620), Rect(1000, 100, 1100, 200)])
        point, _ = ObjectiveTracker(get("heist")).target(w)
        self.assertEqual(point, (1050.0, 150.0))

    def test_hot_zone_goes_to_the_zone(self):
        w = world_with(zones=[Rect(600, 300, 680, 380)])
        point, _ = ObjectiveTracker(get("hot_zone")).target(w)
        self.assertEqual(point, (640.0, 340.0))

    def test_brawl_ball_follows_the_ball(self):
        w = world_with(ball=(900.0, 400.0))
        point, _ = ObjectiveTracker(get("brawl_ball")).target(w)
        self.assertEqual(point, (900.0, 400.0))

    def test_showdown_runs_away_from_the_enemy(self):
        w = world_with(enemies=[Rect(620, 500, 700, 580)])
        point, _ = ObjectiveTracker(get("showdown_solo")).target(w)
        # The property is "further from the enemy", not "a specific side".
        before = ((640 - 660) ** 2 + (640 - 540) ** 2) ** 0.5
        after = ((point[0] - 660) ** 2 + (point[1] - 540) ** 2) ** 0.5
        self.assertGreater(after, before)

    def test_bounty_targets_the_nearest_enemy(self):
        w = world_with(enemies=[Rect(900, 200, 980, 280), Rect(300, 500, 380, 580)])
        point, _ = ObjectiveTracker(get("bounty")).target(w)
        self.assertEqual(point, (340.0, 540.0))


if __name__ == "__main__":
    unittest.main()
