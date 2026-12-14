from __future__ import annotations

import unittest

from vanta.core.goal import (
    goal_forecast,
    goal_minutes_text,
    goal_pace,
    goal_state,
    goal_streak,
    goal_week,
    next_goal,
    normalise_goal,
)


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

    def test_the_streak_counts_the_recent_days_at_the_goal(self):
        days = [{"matches": 12}, {"matches": 4}, {"matches": 10},
                {"matches": 11}]
        state = goal_streak(days, 10)
        self.assertEqual(state["days"], 2)
        self.assertTrue(state["known"])

    def test_a_gap_or_a_day_under_the_goal_stops_the_streak(self):
        self.assertEqual(goal_streak([{"matches": 10}, {"matches": 0}], 10)["days"], 0)
        self.assertEqual(goal_streak([{"matches": 10}, {"matches": None}], 10)["days"], 0)
        self.assertEqual(goal_streak([{"matches": 10}, {"matches": 20}], 10)["days"], 2)

    def test_an_off_goal_has_no_streak_and_an_empty_list_is_unknown(self):
        self.assertEqual(goal_streak([{"matches": 10}], 0)["days"], 0)
        self.assertTrue(goal_streak([{"matches": 10}], 0)["known"])
        self.assertFalse(goal_streak([], 10)["known"])
        self.assertEqual(goal_streak([], 10)["days"], 0)

    def test_the_pace_is_the_rate_still_needed_before_the_day_ends(self):
        pace = goal_pace(3, 10, 300)
        self.assertEqual(pace["state"], "open")
        self.assertEqual(pace["left"], 7)
        self.assertAlmostEqual(pace["per_hour"], 1.4)

    def test_a_met_goal_has_no_pace_and_an_off_goal_has_none_either(self):
        self.assertEqual(goal_pace(10, 10, 300)["state"], "done")
        self.assertEqual(goal_pace(0, 0, 300)["state"], "off")

    def test_a_missing_read_is_unknown_not_a_rate(self):
        pace = goal_pace(None, 10, 300)
        self.assertEqual(pace["state"], "unknown")
        self.assertEqual(pace["per_hour"], 0.0)

    def test_a_closed_day_says_late_and_never_divides_by_zero(self):
        pace = goal_pace(3, 10, 0)
        self.assertEqual(pace["state"], "late")
        self.assertEqual(pace["left"], 7)
        self.assertEqual(pace["per_hour"], 0.0)

    def test_a_goal_off_keeps_today_count_without_a_bar(self):
        state = goal_state(4, 0)
        self.assertEqual(state["goal"], 0)
        self.assertEqual(state["count"], 4)
        self.assertEqual(state["ratio"], 0.0)
        self.assertFalse(state["reached"])


if __name__ == "__main__":
    unittest.main()


class GoalWeekTest(unittest.TestCase):
    def test_week_marks_met_under_and_gap_days(self):
        days = [{"matches": 4}, {"matches": 10}, {"matches": None},
                {"matches": 11}, {"matches": 0}, {"matches": 10}]
        week = goal_week(days, 10)
        self.assertEqual(week["met"], 3)
        self.assertEqual(len(week["cells"]), 6)
        self.assertEqual([c["state"] for c in week["cells"]],
                         ["under", "met", "gap", "met", "under", "met"])
        self.assertEqual(week["label"], "3 of 6 at goal")

    def test_week_keeps_seven_days_and_named_states(self):
        days = [{"matches": i} for i in range(1, 10)]
        week = goal_week(days, 5)
        self.assertEqual(len(week["cells"]), 7)
        self.assertEqual(week["cells"][0]["count"], 3)
        self.assertEqual(week["cells"][-1]["count"], 9)
        self.assertEqual(goal_week([], 5)["known"], False)
        self.assertEqual(goal_week([{"matches": 1}], 0)["cells"], [])


class GoalForecastTest(unittest.TestCase):
    def test_the_forecast_divides_todays_matches_by_the_elapsed_day(self):
        self.assertEqual(goal_forecast(9, 10, 300, 1140),
                         {"state": "eta", "minutes": 127})
        # The same pace cannot finish before midnight: no promise is printed.
        self.assertEqual(goal_forecast(3, 10, 300, 1140),
                         {"state": "out", "minutes": 2660})

    def test_off_missing_done_and_empty_days_have_named_states(self):
        self.assertEqual(goal_forecast(9, 0, 300, 1140)["state"], "off")
        self.assertEqual(goal_forecast(None, 10, 300, 1140)["state"], "unknown")
        self.assertEqual(goal_forecast("bad", 10, 300, 1140)["state"], "unknown")
        self.assertEqual(goal_forecast(10, 10, 300, 1140)["state"], "done")
        self.assertEqual(goal_forecast(0, 10, 300, 1140)["state"], "none")
        self.assertEqual(goal_forecast(9, 10, 300, 0)["state"], "none")
        self.assertEqual(goal_forecast(9, 10, 300, "bad")["state"], "unknown")

    def test_a_duration_is_short_and_never_negative(self):
        self.assertEqual(goal_minutes_text(5), "5m")
        self.assertEqual(goal_minutes_text(60), "1h")
        self.assertEqual(goal_minutes_text(127), "2h 7m")
        self.assertEqual(goal_minutes_text(-4), "0m")
        self.assertEqual(goal_minutes_text(None), "0m")
