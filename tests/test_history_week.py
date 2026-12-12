"""The History page weekly average uses the recorded sessions only."""
from __future__ import annotations

import time
import unittest

from vanta.core.history import summarize_brawlers, summarize_hours, week_average_seconds


class WeekAverageTest(unittest.TestCase):
    def test_it_keeps_the_last_seven_days_and_ignores_old_rows(self):
        now = 1_800_000_000.0
        entries = [
            {"when": time.localtime(now - 86400), "seconds": 60.0},
            {"when": time.localtime(now - 3 * 86400), "seconds": 120.0},
            {"when": time.localtime(now - 8 * 86400), "seconds": 999.0},
            {"when": time.localtime(now - 2 * 86400), "seconds": 0.0},
        ]
        self.assertAlmostEqual(week_average_seconds(entries, now=now), 90.0)

    def test_an_empty_week_has_no_average(self):
        self.assertIsNone(week_average_seconds([], now=1_800_000_000.0))


class HourWeekTest(unittest.TestCase):
    def test_it_groups_decided_matches_into_local_bands(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        stamps = [time.mktime((2026, 12, day, hour, 0, 0, 0, 0, -1))
                  for day, hour in ((7, 3), (7, 9), (7, 14),
                                    (7, 14), (7, 20), (7, 2))]
        entries = [
            {"when": time.localtime(stamp), "result": result}
            for stamp, result in zip(stamps,
                                     ("win", "loss", "win", "loss",
                                      "win", "draw"), strict=True)
        ]
        entries.append({"when": time.localtime(now - 8 * 86400),
                        "result": "win"})
        entries.append({"when": None, "result": "win"})
        rows = summarize_hours(entries, now=now)
        self.assertEqual([row["band"] for row in rows],
                         ["00-05", "06-11", "12-17", "18-23"])
        self.assertEqual(rows[0], {"band": "00-05", "wins": 1,
                                   "losses": 0, "matches": 1, "rate": 1.0})
        self.assertEqual(rows[1]["matches"], 1)
        self.assertEqual(rows[2], {"band": "12-17", "wins": 1,
                                   "losses": 1, "matches": 2, "rate": 0.5})
        self.assertEqual(rows[3]["wins"], 1)

    def test_an_empty_week_keeps_four_empty_bands(self):
        rows = summarize_hours([], now=1_800_000_000.0)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(row["matches"] == 0 and row["rate"] is None
                            for row in rows))


class BrawlerWeekTest(unittest.TestCase):
    def test_it_counts_decided_matches_by_brawler(self):
        now = 1_800_000_000.0
        entries = [
            {"when": time.localtime(now - 86400), "brawler": "Bull", "result": "win"},
            {"when": time.localtime(now - 2 * 86400), "brawler": "bull", "result": "win"},
            {"when": time.localtime(now - 3 * 86400), "brawler": "Bull", "result": "loss"},
            {"when": time.localtime(now - 86400), "brawler": "Shelly", "result": "win"},
            {"when": time.localtime(now - 8 * 86400), "brawler": "Bull", "result": "win"},
            {"when": time.localtime(now - 86400), "brawler": "Bull", "result": "draw"},
            {"when": time.localtime(now - 86400), "brawler": None, "result": "win"},
        ]
        rows = summarize_brawlers(entries, now=now)
        self.assertEqual(rows[0], {"brawler": "bull", "wins": 2, "losses": 1,
                                   "matches": 3, "rate": 2 / 3})
        self.assertEqual(rows[1]["brawler"], "shelly")

    def test_an_empty_week_is_empty(self):
        self.assertEqual(summarize_brawlers([], now=1_800_000_000.0), [])


if __name__ == "__main__":
    unittest.main()
