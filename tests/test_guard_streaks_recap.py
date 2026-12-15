"""Tilt guard, streaks, weekly recap and session summary: pure logic and hidden UI."""
from __future__ import annotations

import gc
import json
import os
import tempfile
import time
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

if os.name != "nt" and not os.environ.get("DISPLAY"):
    raise unittest.SkipTest("no display for the window test")

from vanta.core import recap, report, resources, streaks
from vanta.core.guard import next_tilt, normalise_tilt, tilt_state
from vanta.core.history import week_streaks
from vanta.core.history_week import week_brief
from vanta.ui import app as ui
from vanta.ui.pages import history as history_page


def _rows(start, pattern, step=60):
    """Decided rows newest first: pattern is a list of results, index 0 newest."""
    return [{"result": result, "when": start - index * step}
            for index, result in enumerate(pattern)]


class GuardTest(unittest.TestCase):
    def test_thresholds_and_cycle(self):
        self.assertEqual(normalise_tilt(0), 0)
        self.assertEqual(normalise_tilt("3"), 3)
        self.assertEqual(normalise_tilt(7), 0)
        self.assertEqual(normalise_tilt(None), 0)
        self.assertEqual(normalise_tilt(True), 0)
        self.assertEqual([next_tilt(v) for v in (0, 2, 3, 5)], [2, 3, 5, 0])

    def test_off_is_off_even_with_rows(self):
        state = tilt_state(_rows(1_000_000, ["loss", "loss", "loss"]), 0)
        self.assertEqual((state["state"], state["losses"]), ("off", 0))

    def test_empty_or_damaged_rows_are_unknown_not_a_loss(self):
        self.assertEqual(tilt_state([], 3)["state"], "unknown")
        self.assertEqual(tilt_state(None, 3)["state"], "unknown")
        damaged = [None, 3, {"result": "loss", "when": "nope"},
                   {"result": "loss", "when": True},
                   {"result": "draw", "when": 1_000_000}]
        self.assertEqual(tilt_state(damaged, 3)["state"], "unknown")

    def test_a_losing_run_counts_inside_one_sitting(self):
        now = 1_700_000_000.0
        clear = tilt_state(_rows(now, ["loss", "loss", "win", "loss"]), 3)
        self.assertEqual((clear["state"], clear["losses"]), ("clear", 2))
        edge = tilt_state(_rows(now, ["loss"] * 3 + ["win"]), 3)
        self.assertEqual((edge["state"], edge["losses"], edge["minutes"]),
                         ("break", 3, 10))
        over = tilt_state(_rows(now, ["loss"] * 6), 5)
        self.assertEqual((over["state"], over["losses"]), ("break", 6))
        one = tilt_state(_rows(now, ["loss", "win"]), 2)
        self.assertEqual((one["state"], one["losses"]), ("clear", 1))

    def test_a_win_or_a_long_gap_resets_the_run(self):
        now = 1_700_000_000.0
        after_win = tilt_state(_rows(now, ["loss", "win", "loss", "loss"]), 3)
        self.assertEqual((after_win["state"], after_win["losses"]), ("clear", 1))
        old = [{"result": "loss", "when": now - 3600},
               {"result": "loss", "when": now - 3540}]
        fresh = [{"result": "loss", "when": now - 40},
                 {"result": "loss", "when": now}]
        gapped = tilt_state(old + fresh, 3)
        self.assertEqual((gapped["state"], gapped["losses"]), ("clear", 2))
        struct = [{"result": "loss", "when": time.localtime(now - 10)},
                  {"result": "loss", "when": time.localtime(now - 20)}]
        self.assertEqual(tilt_state(struct, 2)["state"], "break")


class StreaksTest(unittest.TestCase):
    def test_streaks_skip_draws_and_unreadable_rows(self):
        entries = [
            {"result": "loss", "when": 50},
            {"result": "win", "when": 10},
            {"result": "draw", "when": 15},
            {"result": "win", "when": 5000},
            {"result": "win", "when": 20},
            {"result": "loss", "when": 30},
            {"result": "loss", "when": 40},
            {"result": "loss", "when": "bad"},
            None,
            {"result": "loss", "when": 6000},
            {"result": "win", "when": 7000},
        ]
        stats = streaks.streak_stats(entries)
        self.assertEqual(stats["matches"], 8)
        self.assertEqual(stats["best_win"], 2)
        self.assertEqual(stats["worst_loss"], 3)
        self.assertEqual((stats["current_kind"], stats["current_len"], stats["current"]),
                         ("win", 1, "W1"))

    def test_empty_and_damaged_entries_have_no_streak(self):
        stats = streaks.streak_stats([None, {"result": "loss", "when": "x"}])
        self.assertEqual(stats["matches"], 0)
        self.assertEqual(stats["current"], "")
        self.assertEqual((stats["best_win"], stats["worst_loss"]), (0, 0))
        stats = streaks.streak_stats([{"result": "loss", "when": 1},
                                      {"result": "loss", "when": 2}])
        self.assertEqual(stats["current"], "L2")

    def test_week_streaks_reexport_is_callable(self):
        self.assertTrue(callable(week_streaks))


class RecapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = time.mktime((2026, 12, 10, 12, 0, 0, 0, 0, -1))

    def _entries(self):
        now = self.now
        rows = [
            {"result": "win", "when": now - 400, "mode": "brawl ball",
             "brawler": "shelly", "trophies": 8, "seconds": 70.0},
            {"result": "win", "when": now - 800, "mode": "brawl ball",
             "brawler": "shelly", "trophies": 7, "seconds": 80.0},
            {"result": "loss", "when": now - 1200, "mode": "heist",
             "brawler": "colt", "trophies": -5, "seconds": 60.0},
            {"result": "loss", "when": now - 86400 + 100, "mode": "heist",
             "brawler": "colt", "trophies": -4, "seconds": 65.0},
            {"result": "win", "when": now - 9 * 86400, "mode": "gem grab",
             "brawler": "poco", "trophies": 30, "seconds": 50.0},
        ]
        return rows

    def test_empty_week_prints_dashes_not_false_zero(self):
        data = recap.week_recap([], now=self.now, goal=10)
        self.assertEqual(data["matches"], 0)
        self.assertIsNone(data["rate"])
        self.assertIsNone(data["net"])
        self.assertFalse(data["streak_known"])
        text = recap.format_week_recap(data)
        self.assertIn("no decided matches this week", text)
        self.assertIn("net trophies \u2014", text)
        self.assertIn("best brawler \u2014", text)
        self.assertIn("best mode \u2014", text)
        self.assertIn("best win streak \u2014", text)
        self.assertIn("goal 10: 0 of 7 days", text)

    def test_damaged_input_still_formats(self):
        self.assertEqual(recap.format_week_recap(None).splitlines()[0],
                         "vanta \u00b7 last 7 days")
        self.assertIn("no decided matches this week",
                      recap.format_week_recap("bad"))

    def test_the_recap_reads_the_same_numbers_as_the_pages(self):
        entries = self._entries()
        brief = week_brief(entries=entries, now=self.now)
        data = recap.week_recap(entries=entries, now=self.now, goal=10)
        self.assertEqual((data["wins"], data["losses"], data["matches"]),
                         (2, 2, 4))
        self.assertEqual(brief["wins"] + brief["losses"], data["matches"])
        self.assertEqual(data["rate"], 0.5)
        self.assertIsNone(data["net"])
        self.assertEqual(data["best_brawler"]["brawler"], "shelly")
        self.assertEqual(data["best_mode"]["mode"], "brawl ball")
        self.assertEqual(data["best_streak"], 2)
        self.assertTrue(data["streak_known"])
        self.assertEqual(data["goal_met"], 0)
        self.assertEqual(data["goal_days"], 7)
        text = recap.format_week_recap(data)
        self.assertIn("record 2W 2L \u00b7 50%", text)
        self.assertIn("net trophies —", text)
        self.assertIn("best brawler shelly (2 matches, 100%)", text)
        self.assertIn("best mode brawl ball (2 matches, 100%)", text)
        self.assertIn("best win streak 2", text)
        self.assertNotIn("goal off", text)

    def test_goal_off_line_and_file_write(self):
        data = recap.week_recap(entries=[], now=self.now, goal=0)
        self.assertIn("goal off", recap.format_week_recap(data))
        result = recap.write_week_recap(entries=self._entries(), goal=10,
                                        directory=self.tmp.name, now=self.now)
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertTrue(result["known"])
        saved = open(result["path"], encoding="utf-8").read()
        self.assertEqual(saved.strip(), result["text"])
        self.assertIn("record 2W 2L", saved)


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _rows(self):
        return [
            {"result": "win", "mode": "Gem Grab", "brawler": "Shelly",
             "seconds": 70.5, "failed": False},
            {"result": "loss", "mode": "gem grab", "brawler": "shelly",
             "seconds": 62.0, "failed": False},
            {"result": "draw", "mode": "Heist", "brawler": "Colt",
             "seconds": 80.0},
            {"result": "loss", "mode": "Heist", "brawler": "Colt",
             "seconds": 55.0, "failed": True},
            {"result": "win", "mode": "", "brawler": "", "seconds": 40.0},
            {"result": "win", "mode": "Heist", "seconds": "bad"},
            "broken",
            {"result": None, "seconds": 10.0},
        ]

    def test_summary_counts_only_readable_decided_rows(self):
        data = report.session_summary(self._rows(), totals={"damaged": 2})
        self.assertEqual(data["sessions"], 8)
        self.assertEqual((data["wins"], data["losses"], data["decided"]),
                         (3, 2, 5))
        self.assertEqual(data["win_rate"], 0.6)
        self.assertEqual(data["failed"], 1)
        self.assertEqual(data["unreadable"], 4)
        self.assertEqual(data["truncated"], 0)
        self.assertAlmostEqual(data["seconds"], 70.5 + 62.0 + 80.0 + 55.0 + 40.0 + 10.0)
        self.assertAlmostEqual(data["avg_seconds"], (70.5 + 62.0 + 55.0 + 40.0) / 5)
        self.assertEqual(data["modes"], [("Heist", 2), ("Gem Grab", 1), ("gem grab", 1)])
        self.assertEqual(data["brawlers"], [("shelly", 2), ("colt", 1)])
        text = report.summary_markdown(data)
        self.assertIn("decided: 5 (3W 2L, 60%)", text)
        self.assertIn("failed sessions: 1", text)
        self.assertIn("unreadable rows: 4", text)
        self.assertNotIn("older rows skipped", text)
        self.assertIn("- Heist: 2", text)
        self.assertIn("- shelly: 2", text)

    def test_empty_summary_is_honest(self):
        data = report.session_summary([], totals=None)
        self.assertEqual(data["sessions"], 0)
        self.assertIsNone(data["win_rate"])
        self.assertIsNone(data["avg_seconds"])
        text = report.summary_markdown(data)
        self.assertIn("decided: 0 (0W 0L, \u2014)", text)
        self.assertIn("average decided match: \u2014", text)
        self.assertEqual(report.session_summary(None)["sessions"], 0)

    def test_long_history_is_capped_at_the_newest_rows(self):
        rows = [{"result": "loss", "seconds": 1.0}
                for _ in range(report.SUMMARY_CAP)]
        rows.append({"result": "win", "seconds": 2.0})
        data = report.session_summary(rows)
        self.assertEqual(data["sessions"], report.SUMMARY_CAP)
        self.assertEqual(data["truncated"], 1)
        self.assertEqual(data["wins"], 1)
        self.assertEqual(data["losses"], report.SUMMARY_CAP - 1)
        self.assertIn("older rows skipped: 1", report.summary_markdown(data))

    def test_write_summary_makes_markdown_and_json(self):
        now = time.mktime((2026, 12, 10, 12, 0, 0, 0, 0, -1))
        result = report.write_session_summary(self._rows(), self.tmp.name,
                                              now=now)
        self.assertTrue(os.path.isfile(result["markdown"]))
        self.assertTrue(os.path.isfile(result["json"]))
        self.assertIn("summary-20261210-120000.md",
                      os.path.basename(result["markdown"]))
        loaded = json.load(open(result["json"], encoding="utf-8"))
        self.assertEqual(loaded["decided"], 5)
        self.assertIn("# vanta session summary",
                      open(result["markdown"], encoding="utf-8").read())


class HiddenUiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self._old.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, tilt_guard=3))

    def tearDown(self):
        self._old.stop()
        self.tmp.cleanup()
        gc.collect()

    def test_home_tilt_line_states(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            home = app.pages["home"]
            home.jobs.stop()
            goal = home.goal
            now = 1_700_000_000.0
            app.settings["tilt_guard"] = 3
            goal.set_recent(_rows(now, ["loss"] * 3))
            self.assertEqual(str(goal.tilt.cget("text")),
                             "break suggested \u00b7 10 min")
            goal.set_recent(_rows(now, ["loss"] * 2))
            self.assertEqual(str(goal.tilt.cget("text")),
                             "2 losses in a row \u00b7 break at 3")
            goal.set_recent(_rows(now, ["loss", "win"]))
            self.assertEqual(str(goal.tilt.cget("text")),
                             "1 loss in a row \u00b7 break at 3")
            goal.set_recent(_rows(now, ["win", "loss"]))
            self.assertEqual(str(goal.tilt.cget("text")), "")
            app.settings["tilt_guard"] = 0
            goal.set_recent(_rows(now, ["loss"] * 5))
            self.assertEqual(str(goal.tilt.cget("text")), "")
        finally:
            app.destroy()

    def test_settings_tilt_row_cycles_and_saves(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            page = app.pages["settings"]
            self.assertEqual(app.settings["tilt_guard"], 3)
            self.assertEqual(page.tilt_button.text, "break at 3")
            page.tilt_button.invoke()
            self.assertEqual(app.settings["tilt_guard"], 5)
            self.assertEqual(page.tilt_button.text, "break at 5")
            page._cycle_tilt()
            self.assertEqual(app.settings["tilt_guard"], 0)
            self.assertEqual(page.tilt_button.text, "guard off")
            page._cycle_tilt()
            self.assertEqual(app.settings["tilt_guard"], 2)
            self.assertIn(page.tilt_row, page._all_rows)
        finally:
            app.destroy()

    def test_history_streaks_card_and_actions(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            page = app.pages["history"]
            page.streaks_card.set_stats({"matches": 0})
            for cell in page.streaks_card.cells.values():
                self.assertEqual(str(cell.cget("text")), "\u2014")
            page.streaks_card.set_stats({"matches": 9, "best_win": 4,
                                         "worst_loss": 2, "current": "L2"})
            self.assertEqual(str(page.streaks_card.cells["best_win"].cget("text")), "4")
            self.assertEqual(str(page.streaks_card.cells["worst_loss"].cget("text")), "2")
            self.assertEqual(str(page.streaks_card.cells["current"].cget("text")), "L2")
            self.assertEqual(str(page.streaks_card.sub.cget("text")), "decided: 9")

            rows = [{"result": "win", "mode": "gem grab", "brawler": "shelly",
                     "seconds": 70.0, "when": time.time() - 60}]
            totals = {"sessions": 1, "seconds": 70.0, "frames": 2, "size": 10,
                      "damaged": 0}
            with mock.patch.object(history_page, "scan_history",
                                   return_value=(rows, totals)), \
                    mock.patch.object(history_page, "week_streaks",
                                      return_value={"matches": 1, "best_win": 1,
                                                    "worst_loss": 0, "current": "W1"}):
                page.reload()
            self.assertEqual(str(page.streaks_card.cells["current"].cget("text")), "W1")
            self.assertEqual(page.entries, rows)

            log = resources.logs_dir()
            os.makedirs(log, exist_ok=True)
            before = set(os.listdir(log))
            page._recap()
            after = set(os.listdir(log))
            recap_files = [name for name in after - before if name.startswith("recap-")]
            self.assertEqual(len(recap_files), 1)
            before = after
            page._summary()
            after = set(os.listdir(log))
            new = after - before
            self.assertEqual(len([n for n in new if n.endswith(".md")]), 1)
            self.assertEqual(len([n for n in new if n.endswith(".json")]), 1)
            page.entries = []
            before = after
            page._summary()
            self.assertEqual(set(os.listdir(log)), before)
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
