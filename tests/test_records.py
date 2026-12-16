"""All-time records: the pure rules and the History card that shows them."""
import os
import time
import unittest
from unittest import mock

from vanta.core import history_week, records
from vanta.core.records import MIN_RATE_MATCHES, record_stats


def _at(day, hour=12):
    return time.mktime((2026, 12, day, hour, 0, 0, 0, 0, -1))


def _row(day, result="win", seconds=60.0, **extra):
    return {"result": result, "when": _at(day), "seconds": seconds,
            "mode": "gem grab", **extra}


class RecordRulesTest(unittest.TestCase):
    def test_an_empty_history_returns_no_record_not_a_zero(self):
        stats = record_stats([])
        self.assertEqual(stats["matches"], 0)
        for key in ("longest", "fastest_win", "most_kills", "most_damage",
                    "biggest_day", "best_day"):
            self.assertIsNone(stats[key], key)

    def test_damaged_and_undecided_rows_never_become_records(self):
        rows = [None, 3, "x", {"result": "win"},
                {"result": "win", "when": "not a date"},
                {"result": "draw", "when": _at(10)},
                {"result": "failed", "when": _at(10)},
                {"result": "win", "when": True},
                {"result": "loss", "when": _at(11), "seconds": 5.0}]
        stats = record_stats(rows)
        self.assertEqual(stats["matches"], 1)
        self.assertEqual(stats["longest"]["seconds"], 5.0)
        self.assertIsNone(stats["fastest_win"],
                          "a loss is never the fastest win")

    def test_longest_and_fastest_follow_the_clock(self):
        rows = [_row(10, "loss", 400.0), _row(11, "win", 90.0),
                _row(12, "win", 70.0)]
        stats = record_stats(rows)
        self.assertEqual(stats["longest"]["seconds"], 400.0)
        self.assertEqual(stats["longest"]["date"], "2026-12-10")
        self.assertEqual(stats["fastest_win"]["seconds"], 70.0)
        self.assertEqual(stats["fastest_win"]["date"], "2026-12-12")

    def test_a_zero_second_log_is_not_a_record(self):
        stats = record_stats([_row(10, "win", 0.0)])
        self.assertIsNone(stats["longest"])
        self.assertIsNone(stats["fastest_win"])

    def test_kills_and_damage_keep_the_biggest_match(self):
        rows = [_row(10, "win", 80.0, kills=3, damage=12000.0),
                _row(11, "loss", 80.0, kills=9, damage=900.0),
                _row(12, "win", 80.0, kills="x", damage=15000.0)]
        stats = record_stats(rows)
        self.assertEqual(stats["most_kills"]["value"], 9.0)
        self.assertEqual(stats["most_kills"]["date"], "2026-12-11")
        self.assertEqual(stats["most_damage"]["value"], 15000.0)
        self.assertEqual(stats["most_damage"]["date"], "2026-12-12")

    def test_biggest_day_counts_the_decided_matches_of_one_local_day(self):
        rows = [_row(10, "win"), _row(10, "loss"), _row(10, "win"),
                _row(11, "win")]
        stats = record_stats(rows)
        self.assertEqual(stats["biggest_day"]["date"], "2026-12-10")
        self.assertEqual(stats["biggest_day"]["matches"], 3)
        self.assertEqual((stats["biggest_day"]["wins"],
                          stats["biggest_day"]["losses"]), (2, 1))

    def test_best_day_needs_the_minimum_sample(self):
        # Day 11 is 2/2 = 100% and day 10 is 2/3 = 67%: two lucky matches
        # do not take the record a three-match day owns.
        rows = [_row(11, "win"), _row(11, "win"),
                _row(10, "win"), _row(10, "win"), _row(10, "loss")]
        stats = record_stats(rows)
        self.assertEqual(MIN_RATE_MATCHES, 3)
        self.assertEqual(stats["best_day"]["date"], "2026-12-10")
        self.assertEqual(round(stats["best_day"]["rate"] * 100), 67)

    def test_an_even_day_is_not_a_record_when_no_day_reaches_three(self):
        stats = record_stats([_row(11, "win"), _row(11, "win")])
        self.assertIsNone(stats["best_day"])
        self.assertEqual(stats["biggest_day"]["matches"], 2)

    def test_week_records_reads_the_same_indexed_entries(self):
        rows = [_row(10, "win", 80.0)]
        with mock.patch.object(history_week, "_cached_entries",
                               return_value=rows):
            stats = history_week.week_records()
        self.assertEqual(stats, records.record_stats(rows))
        self.assertEqual(stats["matches"], 1)


class RecordsCardTest(unittest.TestCase):
    def test_the_card_renders_records_and_its_empty_state(self):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            self.skipTest("Tk is unavailable")
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("no display for the window test")
        from vanta.ui import app as ui

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            card = app.pages["history"].records_card
            card.set_stats({"matches": 0})
            self.assertEqual(str(card.sub.cget("text")),
                             "No decided matches yet.")
            for value, _detail in card.cells.values():
                self.assertEqual(str(value.cget("text")), "\u2014")
            card.set_stats({
                "matches": 12,
                "longest": {"seconds": 400.0, "mode": "gem grab",
                            "date": "2026-12-10"},
                "fastest_win": {"seconds": 70.0, "mode": "heist",
                                "date": "2026-12-12"},
                "most_kills": {"value": 9.0, "mode": "gem grab",
                               "date": "2026-12-11"},
                "most_damage": {"value": 15000.0, "mode": "gem grab",
                                "date": "2026-12-12"},
                "biggest_day": {"date": "2026-12-10", "matches": 3,
                                "wins": 2, "losses": 1},
                "best_day": {"date": "2026-12-10", "matches": 3, "wins": 2,
                             "losses": 1, "rate": 2 / 3},
            })
            self.assertEqual(str(card.cells["longest"][0].cget("text")),
                             "6 min 40 s")
            self.assertEqual(str(card.cells["fastest_win"][0].cget("text")),
                             "1 min 10 s")
            self.assertEqual(str(card.cells["biggest_day"][0].cget("text")),
                             "3")
            self.assertEqual(str(card.cells["best_day"][0].cget("text")),
                             "67%")
            self.assertIn("2026-12-10",
                          str(card.cells["longest"][1].cget("text")))
            self.assertEqual(str(card.sub.cget("text")),
                             "all-time \u00b7 decided: 12")
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
