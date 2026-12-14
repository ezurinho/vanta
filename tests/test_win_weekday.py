from __future__ import annotations

import time
import unittest
from datetime import datetime, timedelta

# history loads history_week at its end; importing it first breaks the cycle.
import vanta.core.history  # noqa: F401
from vanta.core.history_week import week_win_weekday_rows_cached


def stamp(days_ago, hour=12):
    day = datetime.now().replace(hour=hour, minute=0, second=0, microsecond=0)
    return time.mktime((day - timedelta(days=days_ago)).timetuple())


class WinWeekdayTest(unittest.TestCase):
    def test_every_weekday_is_present_and_draws_are_ignored(self):
        rows = week_win_weekday_rows_cached([
            {"result": "win", "when": stamp(1)},
            {"result": "win", "when": stamp(1)},
            {"result": "loss", "when": stamp(1)},
            {"result": "draw", "when": stamp(1)},
            {"result": "loss", "when": stamp(2)},
            {"result": "win", "when": stamp(10)},
        ])
        self.assertEqual([row["label"] for row in rows],
                         ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
        self.assertEqual(sum(row["matches"] for row in rows), 4)
        self.assertNotIn(None, [row["matches"] for row in rows])

    def test_rate_is_wins_over_decided_matches(self):
        rows = week_win_weekday_rows_cached([
            {"result": "win", "when": stamp(1)},
            {"result": "win", "when": stamp(1)},
            {"result": "loss", "when": stamp(1)},
        ])
        day = next(row for row in rows if row["matches"])
        self.assertEqual(day["matches"], 3)
        self.assertEqual(day["rate"], 2 / 3)

    def test_a_week_without_matches_has_no_rate(self):
        rows = week_win_weekday_rows_cached([])
        self.assertTrue(all(row["rate"] is None for row in rows))
        self.assertTrue(all(row["matches"] == 0 for row in rows))


if __name__ == "__main__":
    unittest.main()
