from __future__ import annotations

import unittest

from vanta.core.goal import goal_state, next_goal, normalise_goal


class GoalRulesTest(unittest.TestCase):
    def test_a_damaged_setting_is_off_not_a_crash(self):
        for value in (None, "", "ten", 7, -5, True):
            self.assertEqual(normalise_goal(value), 0)

    def test_the_button_cycles_off_5_10_20_50_and_back(self):
        self.assertEqual(next_goal(0), 5)
        self.assertEqual(next_goal(5), 10)
        self.assertEqual(next_goal(10), 20)
        self.assertEqual(next_goal(20), 50)
        self.assertEqual(next_goal(50), 0)
        self.assertEqual(next_goal("bad"), 5)

    def test_progress_has_a_count_left_and_ratio(self):
        state = goal_state(3, 10)
        self.assertEqual(state["count"], 3)
        self.assertEqual(state["left"], 7)
        self.assertAlmostEqual(state["ratio"], 0.3)
        self.assertFalse(state["reached"])
        self.assertFalse(state["missing"])

    def test_reached_clamps_the_bar_and_left(self):
        state = goal_state(14, 10)
        self.assertTrue(state["reached"])
        self.assertEqual(state["left"], 0)
        self.assertEqual(state["ratio"], 1.0)

    def test_a_missing_read_is_not_zero(self):
        state = goal_state(None, 10)
        self.assertTrue(state["missing"])
        self.assertEqual(state["count"], 0)
        self.assertEqual(state["ratio"], 0.0)

    def test_a_goal_off_keeps_today_count_without_a_bar(self):
        state = goal_state(4, 0)
        self.assertEqual(state["goal"], 0)
        self.assertEqual(state["count"], 4)
        self.assertEqual(state["ratio"], 0.0)
        self.assertFalse(state["reached"])


if __name__ == "__main__":
    unittest.main()
