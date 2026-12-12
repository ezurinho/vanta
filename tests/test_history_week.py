"""The History page weekly average uses the recorded sessions only."""
from __future__ import annotations

import time
import unittest

from vanta.core.history import week_average_seconds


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


if __name__ == "__main__":
    unittest.main()
