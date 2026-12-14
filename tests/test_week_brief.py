"""The Home week brief: seven days, no invented zeros."""
from __future__ import annotations

import time
import unittest
from unittest import mock

from vanta.core.history_week import week_brief


def _at(now, days_ago):
    return time.localtime(now - days_ago * 86400)


def _entry(now, days_ago, result):
    return {"when": _at(now, days_ago), "result": result}


class WeekBriefTest(unittest.TestCase):
    def setUp(self):
        self.now = time.mktime((2026, 12, 14, 12, 0, 0, 0, 0, -1))

    def test_an_empty_week_has_seven_gaps_and_no_rate(self):
        brief = week_brief([], [], now=self.now)
        self.assertEqual(len(brief["days"]), 7)
        self.assertEqual(brief["matches"], 0)
        self.assertIsNone(brief["rate"])
        self.assertIsNone(brief["net"])
        self.assertEqual(brief["known_days"], 0)
        self.assertTrue(all(row["matches"] == 0 for row in brief["days"]))
        self.assertTrue(all(row["rate"] is None for row in brief["days"]))

    def test_it_counts_wins_losses_and_the_rate(self):
        entries = [
            _entry(self.now, 1, "win"),
            _entry(self.now, 1, "win"),
            _entry(self.now, 2, "loss"),
            _entry(self.now, 3, "win"),
            _entry(self.now, 4, "draw"),
            _entry(self.now, 5, "failed"),
        ]
        brief = week_brief(entries, [], now=self.now)
        self.assertEqual((brief["wins"], brief["losses"]), (3, 1))
        self.assertEqual(brief["matches"], 4)
        self.assertAlmostEqual(brief["rate"], 0.75)

    def test_a_quiet_day_is_a_gap_not_a_zero(self):
        entries = [_entry(self.now, 0, "loss")]
        brief = week_brief(entries, [], now=self.now)
        today = brief["days"][-1]
        yesterday = brief["days"][-2]
        self.assertEqual((today["wins"], today["losses"]), (0, 1))
        self.assertEqual(today["rate"], 0.0)
        self.assertEqual(yesterday["matches"], 0)
        self.assertIsNone(yesterday["rate"])

    def test_a_missing_ledger_is_not_a_zero(self):
        brief = week_brief([_entry(self.now, 0, "win")], [], now=self.now)
        self.assertIsNone(brief["net"])
        self.assertEqual(brief["known_days"], 0)

    def test_the_net_sums_only_recorded_days(self):
        trophies = [
            {"label": "01", "known": True, "net": 5},
            {"label": "02", "known": False, "net": 99},
            {"label": "03", "known": True, "net": -8},
            {"label": "04", "known": True, "net": 3},
        ]
        brief = week_brief([], trophies, now=self.now)
        self.assertEqual(brief["net"], 0)
        self.assertEqual(brief["known_days"], 3)

    def test_a_negative_net_stays_negative(self):
        brief = week_brief([], [{"known": True, "net": -12}], now=self.now)
        self.assertEqual(brief["net"], -12)
        self.assertEqual(brief["known_days"], 1)

    def test_the_wrapper_reads_the_cache_and_the_ledger(self):
        with mock.patch("vanta.core.history_week._cached_entries",
                        return_value=[]), \
                mock.patch("vanta.core.history_week._trophy_ledger_path",
                           return_value="ledger.jsonl"), \
                mock.patch("vanta.core.history_week._read_trophy_ledger",
                           return_value=[]) as read:
            brief = week_brief(now=self.now)
        read.assert_called_once_with("ledger.jsonl")
        self.assertEqual(brief["matches"], 0)
        self.assertIsNone(brief["net"])


if __name__ == "__main__":
    unittest.main()
