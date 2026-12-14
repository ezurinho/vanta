"""The History page weekly average uses the recorded sessions only."""
from __future__ import annotations

import os
import subprocess
import sys
import time
import unittest
from unittest import mock

import vanta.core.history_week as history_week
from vanta.core.history import (
    best_brawler,
    best_trophy_weekday,
    recent_form,
    summarize_brawlers,
    summarize_hours,
    summarize_modes,
    summarize_trophies,
    summarize_trophy_drawdown,
    summarize_trophy_underwater,
    today_week_seconds,
    trophy_hour_rows,
    trophy_weekday_rows,
    worst_trophy_weekday,
)


class ImportTest(unittest.TestCase):
    def test_history_week_imports_without_loading_history_first(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        run = subprocess.run(
            [sys.executable, "-c", "import vanta.core.history_week; print('ok')"],
            cwd=root, capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), "ok")


class TodayWeekTest(unittest.TestCase):
    def test_it_compares_today_with_active_days_this_week(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        entries = [
            {"when": time.localtime(now - 2 * 3600), "seconds": 60.0},
            {"when": time.localtime(now - 86400), "seconds": 120.0},
            {"when": time.localtime(now - 2 * 86400), "seconds": 90.0},
            {"when": time.localtime(now - 9 * 86400), "seconds": 999.0},
        ]
        today, average = today_week_seconds(entries, now=now)
        self.assertAlmostEqual(today, 60.0)
        self.assertAlmostEqual(average, 90.0)

    def test_an_empty_week_has_no_average_and_zero_today(self):
        self.assertEqual(today_week_seconds([], now=1_800_000_000.0), (0.0, None))


class ModeSummaryTest(unittest.TestCase):
    def test_it_groups_by_mode_and_sorts_by_matches(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))

        def row(mode, result, ago):
            return {"mode": mode, "result": result, "when": now - ago}

        rows = summarize_modes([
            row("Brawl Ball", "win", 3600),
            row("Brawl Ball", "loss", 7200),
            row("Brawl Ball", "win", 10800),
            row("Gem Grab", "win", 14400),
            row("Brawl Ball", "draw", 18000),
            row("Heist", "win", 9 * 86400),
            row("", "win", 5000),
            row("Gem Grab", "loss", 6000),
        ], now=now)
        self.assertEqual([entry["mode"] for entry in rows],
                         ["Brawl Ball", "Gem Grab"])
        self.assertEqual(rows[0]["matches"], 3)
        self.assertEqual(rows[0]["wins"], 2)
        self.assertEqual(rows[0]["losses"], 1)
        self.assertAlmostEqual(rows[0]["rate"], 2 / 3)
        self.assertEqual(rows[1]["matches"], 2)
        self.assertAlmostEqual(rows[1]["rate"], 0.5)

    def test_the_same_mode_in_two_cases_is_one_row(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        rows = summarize_modes([
            {"mode": "Brawl Ball", "result": "win", "when": now - 10},
            {"mode": "brawl ball", "result": "loss", "when": now - 20},
        ], now=now)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["mode"], "Brawl Ball")
        self.assertEqual(rows[0]["matches"], 2)

    def test_it_keeps_the_limit_and_an_empty_week_is_empty(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        rows = summarize_modes([
            {"mode": name, "result": "win", "when": now - 60 * index}
            for index, name in enumerate(("A", "B", "C", "D", "E", "F"))
        ], now=now, limit=5)
        self.assertEqual(len(rows), 5)
        self.assertEqual(summarize_modes([], now=now), [])


class WeekdayAverageTest(unittest.TestCase):
    def test_it_averages_net_trophies_per_match_by_weekday(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        monday = now - 86400
        tuesday = now - 3600
        old = now - 40 * 86400

        def row(stamp, delta):
            return {"started": time.strftime("%Y-%m-%d %H:%M:%S",
                                             time.localtime(stamp)),
                    "trophy_delta": delta}

        rows = trophy_weekday_rows([
            row(monday, 10), row(monday, 20), row(tuesday, -6),
            row(old, 99),
        ], now=now)
        by_label = {entry["label"]: entry for entry in rows}
        self.assertEqual(len(rows), 7)
        self.assertEqual(by_label["Mon"]["trophies"], 15)
        self.assertEqual(by_label["Mon"]["matches"], 2)
        self.assertEqual(by_label["Tue"]["trophies"], -6)
        self.assertFalse(by_label["Wed"]["known"])

    def test_it_names_the_best_brawler_once_the_sample_is_large_enough(self):
        rows = [
            {"brawler": "shelly", "matches": 5, "rate": 0.8},
            {"brawler": "colt", "matches": 3, "rate": 0.67},
            {"brawler": "rookie", "matches": 2, "rate": 1.0},
        ]
        best = best_brawler(rows)
        self.assertIsNotNone(best)
        self.assertEqual(best["brawler"], "shelly")
        self.assertIsNone(best_brawler(rows[2:]))

    def test_it_names_the_best_weekday_by_average(self):
        rows = [
            {"label": "mon", "trophies": 5, "net": 10, "matches": 4,
             "known": True},
            {"label": "tue", "trophies": 2, "net": 4, "matches": 3,
             "known": True},
            {"label": "wed", "trophies": 0, "net": 0, "matches": 0,
             "known": False},
        ]
        best = best_trophy_weekday(rows)
        self.assertIsNotNone(best)
        self.assertEqual(best["label"], "mon")
        self.assertEqual(best["trophies"], 5)

    def test_one_lucky_match_does_not_name_the_weekday(self):
        rows = [
            {"label": "mon", "trophies": 40, "net": 40, "matches": 1,
             "known": True},
            {"label": "tue", "trophies": 3, "net": 9, "matches": 3,
             "known": True},
            {"label": "wed", "trophies": 1, "net": 1, "matches": 1,
             "known": True},
        ]

        self.assertEqual(best_trophy_weekday(rows)["label"], "tue")
        self.assertIsNone(best_trophy_weekday(rows[:1]))

    def test_it_names_the_weakest_weekday_only_with_a_real_sample(self):
        rows = [
            {"label": "Mon", "trophies": 5, "net": 10, "matches": 4,
             "known": True},
            {"label": "Tue", "trophies": -3, "net": -9, "matches": 3,
             "known": True},
            {"label": "Wed", "trophies": -8, "net": -8, "matches": 1,
             "known": True},
        ]

        self.assertEqual(worst_trophy_weekday(rows)["label"], "Tue")
        self.assertIsNone(worst_trophy_weekday(rows[2:]))
        self.assertIsNone(worst_trophy_weekday([]))

    def test_an_empty_window_has_no_weekday_bars(self):
        rows = trophy_weekday_rows([], now=1_800_000_000.0)
        self.assertEqual(len(rows), 7)
        self.assertTrue(all(not entry["known"] for entry in rows))


class CachedEntriesTest(unittest.TestCase):
    def test_the_page_reuses_one_snapshot_until_the_index_changes(self):
        with mock.patch.object(history_week, "_load_index"), \
                mock.patch.object(history_week, "index_state", return_value=("a",)), \
                mock.patch.object(history_week, "_CACHE", {"one": (None, {})}), \
                mock.patch.object(history_week, "_entry",
                                  return_value={"result": "win"}) as entry:
            history_week._ENTRY_CACHE = None
            history_week._ENTRY_CACHE_KEY = None
            self.assertEqual(history_week._cached_entries(), [{"result": "win"}])
            self.assertEqual(history_week._cached_entries(), [{"result": "win"}])
            self.assertEqual(entry.call_count, 1)
            with mock.patch.object(history_week, "index_state",
                                   return_value=("b",)):
                history_week._cached_entries()
            self.assertEqual(entry.call_count, 2)
            history_week._ENTRY_CACHE = None
            history_week._ENTRY_CACHE_KEY = None


class RecentFormTest(unittest.TestCase):
    def test_it_keeps_the_last_decided_matches_in_time_order(self):
        start = 1_800_000_000.0
        entries = [
            {"when": time.localtime(start + index * 60), "result": result}
            for index, result in enumerate(
                ("loss", "win", "draw", "win", "loss", "win"))
        ]
        entries.append({"when": time.localtime(start + 999), "result": "failed"})
        entries.append({"when": None, "result": "win"})
        form = recent_form(entries, limit=3)
        self.assertEqual(form["matches"], 3)
        self.assertEqual(form["wins"], 2)
        self.assertEqual(form["losses"], 1)
        self.assertEqual(form["rows"][0]["result"], "win")
        self.assertEqual(form["rows"][-1]["result"], "win")
        self.assertEqual(form["streak"], "W1")
        self.assertAlmostEqual(form["rate"], 2 / 3)

    def test_a_win_streak_is_counted_from_the_newest_match(self):
        start = 1_800_000_000.0
        form = recent_form([
            {"when": time.localtime(start + index * 60), "result": result}
            for index, result in enumerate(("win", "loss", "win", "win"))
        ], limit=10)
        self.assertEqual(form["streak"], "W2")
        self.assertEqual(form["matches"], 4)

    def test_an_empty_form_is_not_a_fake_zero(self):
        form = recent_form([], limit=10)
        self.assertEqual(form, {"rows": [], "wins": 0, "losses": 0,
                                "matches": 0, "rate": None, "streak": None})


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


class TrophyWeekTest(unittest.TestCase):
    def test_it_sums_trophy_changes_for_each_of_the_last_seven_days(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        rows = [
            {"started": "2026-12-08 09:00:00", "trophy_delta": 5},
            {"started": "2026-12-08 10:00:00", "trophy_delta": -2},
            {"started": "2026-12-06 18:00:00", "trophy_delta": 8},
            {"started": "2026-12-02 18:00:00", "trophy_delta": -4},
            {"started": "2026-12-01 18:00:00", "trophy_delta": 99},
            {"started": "2026-12-08 11:00:00", "trophy_delta": None},
            {"started": "bad date", "trophy_delta": 10},
        ]
        result = summarize_trophies(rows, now=now)
        self.assertEqual(len(result), 7)
        self.assertEqual([row["date"] for row in result],
                         ["%s" % day for day in (
                             "2026-12-02", "2026-12-03", "2026-12-04",
                             "2026-12-05", "2026-12-06", "2026-12-07",
                             "2026-12-08")])
        by_date = {row["date"]: row for row in result}
        self.assertEqual(by_date["2026-12-08"]["trophies"], 3)
        self.assertEqual(by_date["2026-12-08"]["matches"], 2)
        self.assertEqual(by_date["2026-12-06"]["trophies"], 8)
        self.assertEqual(by_date["2026-12-02"]["trophies"], -4)
        self.assertFalse(by_date["2026-12-07"]["known"])
        self.assertNotIn("2026-12-01", by_date)

    def test_an_infinite_delta_is_unreadable_not_a_crash(self):
        # json.loads accepts Infinity, so a hand-edited ledger can carry it.
        # int(inf) raises OverflowError, which is not a ValueError.
        now = 1_800_000_000.0
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - 3600))
        rows = [
            {"started": stamp, "trophy_delta": float("inf")},
            {"started": stamp, "trophy_delta": float("-inf")},
            {"started": stamp, "trophy_delta": 7},
        ]
        week = summarize_trophies(rows, now=now)
        self.assertEqual(sum(row["trophies"] for row in week), 7)
        self.assertEqual(sum(row["matches"] for row in week), 1)
        hours = trophy_hour_rows(rows, now=now)
        self.assertEqual(sum(row["trophies"] for row in hours), 7)
        self.assertEqual(sum(cell["matches"] for row in hours
                             for cell in row["hours"]), 1)
        weekday = trophy_weekday_rows(rows, now=now)
        self.assertEqual(sum(row["matches"] for row in weekday), 1)

    def test_an_empty_ledger_keeps_seven_unknown_days(self):
        rows = summarize_trophies([], now=1_800_000_000.0)
        self.assertEqual(len(rows), 7)
        self.assertTrue(all(row["known"] is False and row["trophies"] == 0
                            for row in rows))


class TrophyDrawdownTest(unittest.TestCase):
    def test_it_measures_the_fall_from_the_running_peak(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        rows = [
            {"started": "2026-12-05 09:00:00", "trophy_delta": 10},
            {"started": "2026-12-06 09:00:00", "trophy_delta": -4},
            {"started": "2026-12-07 09:00:00", "trophy_delta": -8},
            {"started": "2026-12-08 09:00:00", "trophy_delta": 3},
        ]
        data = summarize_trophy_drawdown(rows, now=now, days=4)
        self.assertEqual(data["known_days"], 4)
        self.assertEqual(data["net"], 1)
        self.assertEqual(data["peak"], 10)
        self.assertEqual(data["max_drawdown"], -12)
        self.assertEqual(data["current_drawdown"], -9)
        self.assertEqual([point["cumulative"] for point in data["points"]],
                         [10, 6, -2, 1])

    def test_a_missing_day_is_a_gap_not_a_zero(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        rows = [
            {"started": "2026-12-05 09:00:00", "trophy_delta": 10},
            {"started": "2026-12-07 09:00:00", "trophy_delta": -8},
        ]
        data = summarize_trophy_drawdown(rows, now=now, days=4)
        self.assertIsNone(data["points"][1]["cumulative"])
        self.assertIsNone(data["points"][1]["drawdown"])
        self.assertEqual(data["known_days"], 2)
        self.assertEqual(data["current_drawdown"], -8)

    def test_an_empty_ledger_has_no_fake_zero_line(self):
        data = summarize_trophy_drawdown([], now=1_800_000_000.0)
        self.assertEqual(len(data["points"]), 28)
        self.assertEqual(data["known_days"], 0)
        self.assertIsNone(data["current_drawdown"])
        self.assertEqual(data["max_drawdown"], 0)


class TrophyUnderwaterTest(unittest.TestCase):
    def test_it_counts_depth_runs_and_the_open_run(self):
        data = {"points": [
            {"label": "01", "known": True, "drawdown": 0},
            {"label": "02", "known": True, "drawdown": -5},
            {"label": "03", "known": True, "drawdown": -15},
            {"label": "04", "known": False, "drawdown": None},
            {"label": "05", "known": True, "drawdown": -4},
            {"label": "06", "known": True, "drawdown": 0},
            {"label": "07", "known": True, "drawdown": -2},
        ]}
        summary = summarize_trophy_underwater(data)
        self.assertEqual(summary["known_days"], 6)
        self.assertEqual(summary["underwater_days"], 4)
        self.assertEqual(summary["longest_days"], 2)
        self.assertEqual(summary["current_days"], 1)
        self.assertEqual(summary["deepest"], -15)
        self.assertEqual(summary["deepest_label"], "03")
        self.assertEqual(len(summary["bars"]), 7)
        self.assertIsNone(summary["bars"][3]["drawdown"])

    def test_a_day_at_the_peak_is_recovered_and_breaks_the_run(self):
        summary = summarize_trophy_underwater({"points": [
            {"label": "01", "known": True, "drawdown": -3},
            {"label": "02", "known": True, "drawdown": 0},
            {"label": "03", "known": True, "drawdown": -1},
        ]})
        self.assertEqual(summary["underwater_days"], 2)
        self.assertEqual(summary["longest_days"], 1)
        self.assertEqual(summary["current_days"], 1)
        self.assertEqual(summary["deepest"], -3)

    def test_an_empty_ledger_has_no_depth_or_run(self):
        summary = summarize_trophy_underwater({"points": []})
        self.assertEqual(summary["bars"], [])
        self.assertEqual(summary["known_days"], 0)
        self.assertEqual(summary["longest_days"], 0)
        self.assertEqual(summary["current_days"], 0)
        self.assertEqual(summary["deepest"], 0)


class TrophyHourTest(unittest.TestCase):
    def test_it_puts_each_delta_in_its_local_hour(self):
        now = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
        rows = [
            {"started": "2026-12-08 09:00:00", "trophy_delta": 5},
            {"started": "2026-12-08 09:30:00", "trophy_delta": -2},
            {"started": "2026-12-08 21:00:00", "trophy_delta": 7},
            {"started": "2026-12-07 09:00:00", "trophy_delta": -4},
            {"started": "2026-12-08 10:00:00", "trophy_delta": None},
            {"started": "bad date", "trophy_delta": 50},
            {"started": "2026-12-01 09:00:00", "trophy_delta": 99},
        ]
        result = trophy_hour_rows(rows, now=now)
        self.assertEqual(len(result), 7)
        by_date = {row["date"]: row for row in result}
        today = by_date["2026-12-08"]
        self.assertEqual(today["trophies"], 10)
        self.assertEqual(today["hours"][9]["trophies"], 3)
        self.assertEqual(today["hours"][9]["matches"], 2)
        self.assertEqual(today["hours"][21]["trophies"], 7)
        self.assertTrue(today["hours"][21]["known"])
        self.assertFalse(today["hours"][10]["known"])
        self.assertEqual(by_date["2026-12-07"]["hours"][9]["trophies"], -4)
        self.assertNotIn("2026-12-01", by_date)

    def test_an_empty_ledger_keeps_seven_days_of_24_empty_hours(self):
        rows = trophy_hour_rows([], now=1_800_000_000.0)
        self.assertEqual(len(rows), 7)
        self.assertTrue(all(len(row["hours"]) == 24 for row in rows))
        self.assertTrue(all(not cell["known"] for row in rows
                            for cell in row["hours"]))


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
