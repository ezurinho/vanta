from __future__ import annotations

import time
import unittest
from datetime import datetime, timedelta

# history loads history_week at its end; importing it first breaks the cycle.
import vanta.core.history  # noqa: F401
from vanta.core.history_week import win_trend


def stamp(days_ago, hour=12, now=None):
    day = (now or datetime.now()).replace(hour=hour, minute=0, second=0,
                                          microsecond=0)
    return time.mktime((day - timedelta(days=days_ago)).timetuple())


def fixed_now():
    return datetime(2026, 12, 13, 20, 0, 0)


class WinTrendTest(unittest.TestCase):
    def test_every_day_is_present_and_the_last_day_is_today(self):
        now = fixed_now()
        data = win_trend([], now=time.mktime(now.timetuple()), days=14)
        self.assertEqual(len(data["rows"]), 14)
        self.assertEqual(data["rows"][-1]["date"], "2026-12-13")
        self.assertEqual(data["rows"][0]["date"], "2026-11-30")
        self.assertTrue(all(row["rate"] is None for row in data["rows"]))
        self.assertIsNone(data["rate_delta"])

    def test_this_week_is_compared_with_the_seven_days_before(self):
        now = fixed_now()
        entries = [
            {"result": "win", "when": stamp(1, now=now)},
            {"result": "win", "when": stamp(2, now=now)},
            {"result": "loss", "when": stamp(8, now=now)},
            {"result": "win", "when": stamp(9, now=now)},
        ]
        data = win_trend(entries, now=time.mktime(now.timetuple()), days=14)
        self.assertEqual(data["this_week"]["wins"], 2)
        self.assertEqual(data["this_week"]["matches"], 2)
        self.assertEqual(data["this_week"]["rate"], 1.0)
        self.assertEqual(data["last_week"]["wins"], 1)
        self.assertEqual(data["last_week"]["losses"], 1)
        self.assertEqual(data["last_week"]["rate"], 0.5)
        self.assertEqual(data["rate_delta"], 0.5)
        self.assertEqual(data["matches_delta"], 0)
        self.assertEqual(data["known_days"], 4)

    def test_a_quiet_day_is_a_gap_not_a_zero(self):
        now = fixed_now()
        data = win_trend([
            {"result": "win", "when": stamp(13, now=now)},
            {"result": "loss", "when": stamp(0, now=now)},
        ], now=time.mktime(now.timetuple()), days=14)
        self.assertIsNone(data["rows"][1]["rate"])
        self.assertEqual(data["rows"][1]["matches"], 0)
        self.assertEqual(data["rows"][0]["rate"], 1.0)
        self.assertEqual(data["rows"][-1]["rate"], 0.0)

    def test_draw_failed_and_unreadable_rows_are_not_matches(self):
        now = fixed_now()
        data = win_trend([
            {"result": "draw", "when": stamp(1, now=now)},
            {"result": "failed", "when": stamp(1, now=now)},
            {"result": "win", "when": "not a date"},
            {"result": "win"},
            {"result": "win", "when": stamp(1, now=now)},
        ], now=time.mktime(now.timetuple()), days=14)
        self.assertEqual(data["this_week"]["matches"], 1)
        self.assertEqual(data["known_days"], 1)

    def test_the_window_crosses_a_month_and_keeps_unique_days(self):
        now = datetime(2027, 1, 3, 9, 0, 0)
        data = win_trend([], now=time.mktime(now.timetuple()), days=14)
        dates = [row["date"] for row in data["rows"]]
        self.assertEqual(len(dates), len(set(dates)))
        self.assertEqual(dates[0], "2026-12-21")
        self.assertEqual(dates[-1], "2027-01-03")

    def test_a_long_log_is_read_in_one_pass(self):
        now = fixed_now()
        entries = [{"result": "win" if index % 2 else "loss",
                    "when": stamp(index % 14, now=now)}
                   for index in range(20000)]
        started = time.perf_counter()
        data = win_trend(entries, now=time.mktime(now.timetuple()), days=14)
        elapsed = time.perf_counter() - started
        self.assertGreater(data["this_week"]["matches"], 9000)
        self.assertLess(elapsed, 2.0)


if __name__ == "__main__":
    unittest.main()
