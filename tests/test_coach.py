"""Own-data coach: playstyle picks, brawler progress and report export."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest

from vanta.core import coach
from vanta.core.learning import Learning


class CoachCoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "learning.json")
        self.coach = Learning(self.path)

    def _win(self, mode, brawler, style, count=1):
        for _ in range(count):
            self.coach.record(mode, brawler, 2, 90.0, finished=True, won=True,
                              playstyle=style)

    def _loss(self, mode, brawler, style, count=1):
        for _ in range(count):
            self.coach.record(mode, brawler, 0, 90.0, finished=True, won=False,
                              playstyle=style)

    def test_playstyles_are_stored_per_mode_and_survive_reload(self):
        self.coach.record("bounty", "piper", 3, 60.0,
                          finished=True, won=True, playstyle="ball_hawk.pyla")
        self.coach.record("bounty", "piper", 4, 60.0,
                          finished=False, playstyle="ball_hawk.pyla")
        rows = self.coach.playstyle_rows("bounty")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["id"], "ball_hawk.pyla")
        self.assertEqual((row["sessions"], row["finished"], row["wins"],
                          row["losses"]), (2, 1, 1, 0))
        self.assertEqual(row["win_rate"], 1.0)
        self.assertEqual(row["goals"], 7)
        again = Learning(self.path)
        self.assertEqual(again.playstyle_rows("bounty")[0]["sessions"], 2)
        self.assertEqual(again.playstyle_rows("hot_zone"), [])

    def test_an_empty_playstyle_does_not_create_a_row(self):
        self.coach.record("bounty", "piper", 3, 60.0,
                          finished=True, won=True)
        self.assertEqual(self.coach.playstyle_rows("bounty"), [])
        with open(self.path, encoding="utf-8") as fh:
            stored = json.load(fh)
        self.assertEqual(stored["version"], 3)
        self.assertIn("playstyles", stored)

    def test_a_version_two_file_loads_without_playstyle_rows(self):
        row = {"sessions": 2, "goals": 4, "seconds": 120.0, "best": 2,
               "frames": 10, "actions": 5, "wins": 2, "losses": 0,
               "finished": 2, "rwins": 2.0, "rfinished": 2.0,
               "rgoals": 4.0, "rsessions": 2.0}
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"version": 2, "modes": {"bounty": {"piper": row}}}, fh)
        coach_two = Learning(self.path)
        self.assertEqual(coach_two.summary()["sessions"], 2)
        self.assertEqual(coach_two.playstyle_rows("bounty"), [])

    def test_open_stops_do_not_count_as_decided_playstyle_results(self):
        for _ in range(3):
            self.coach.record("bounty", "piper", 2, 60.0,
                              playstyle="universal.pyla")
        report = coach.playstyle_report(self.coach, "bounty")
        self.assertEqual(report["basis"], "none")
        self.assertIsNone(report["pick"])
        row = report["rows"][0]
        self.assertEqual((row["sessions"], row["finished"]), (3, 0))
        self.assertIsNone(row["win_rate"])

    def test_two_finished_matches_are_needed_to_recommend(self):
        self._win("bounty", "piper", "hawk.pyla", 1)
        self._loss("bounty", "piper", "base.pyla", 1)
        report = coach.playstyle_report(self.coach, "bounty")
        self.assertIsNone(report["pick"])
        self._win("bounty", "piper", "hawk.pyla", 1)
        report = coach.playstyle_report(self.coach, "bounty")
        self.assertEqual(report["recommended"], "hawk.pyla")
        self.assertFalse(report["confident"])
        self.assertEqual(report["pick"]["wins"], 2)

    def test_the_best_decided_rate_wins_and_becomes_confident(self):
        self._win("bounty", "piper", "hawk.pyla", 4)
        self._loss("bounty", "piper", "base.pyla", 4)
        report = coach.playstyle_report(self.coach, "bounty", current="base.pyla")
        self.assertEqual(report["recommended"], "hawk.pyla")
        self.assertTrue(report["confident"])
        self.assertEqual(report["pick"]["win_rate"], 1.0)
        best = [row for row in report["rows"] if row["best"]]
        self.assertEqual(len(best), 1)
        base = [row for row in report["rows"] if row["id"] == "base.pyla"][0]
        self.assertTrue(base["active"])
        self.assertFalse(base["best"])

    def test_a_missing_file_is_never_recommended(self):
        self._win("bounty", "piper", "gone.pyla", 4)
        self._loss("bounty", "piper", "base.pyla", 1)
        report = coach.playstyle_report(
            self.coach, "bounty", available=["base.pyla"])
        # base.pyla is on disk but has one decided match: no recommendation.
        self.assertEqual(report["recommended"], "")
        self.assertIsNone(report["pick"])
        gone = [row for row in report["rows"]
                if row["id"] == "gone.pyla"][0]
        self.assertFalse(gone["available"])
        self.assertFalse([row for row in report["rows"] if row["best"]])
        # With enough decided matches the available file is picked instead.
        self._loss("bounty", "piper", "base.pyla", 1)
        report = coach.playstyle_report(
            self.coach, "bounty", available=["base.pyla"])
        self.assertEqual(report["recommended"], "base.pyla")

    def test_brawler_progress_counts_blocks_and_sorts_by_rate(self):
        self._win("bounty", "piper", "hawk.pyla", 5)
        self._win("bounty", "piper", "hawk.pyla", 1)
        self._loss("bounty", "bull", "hawk.pyla", 2)
        self.coach.record("bounty", "rosa", 3, 60.0, playstyle="hawk.pyla")
        data = coach.brawler_progress(self.coach)
        self.assertEqual([row["id"] for row in data["rows"]],
                         ["piper", "bull", "rosa"])
        by_id = {row["id"]: row for row in data["rows"]}
        self.assertEqual((by_id["piper"]["done"], by_id["piper"]["tier"],
                          by_id["piper"]["block_size"]), (1, 2, 5))
        self.assertEqual(by_id["piper"]["next_at"], 10)
        self.assertEqual((by_id["bull"]["done"], by_id["bull"]["tier"]),
                         (2, 1))
        self.assertIsNone(by_id["rosa"]["win_rate"])
        self.assertEqual(by_id["rosa"]["finished"], 0)
        self.assertEqual(data["best"]["id"], "piper")
        self.assertEqual(data["total"], 3)
        limited = coach.brawler_progress(self.coach, limit=1)
        self.assertEqual(len(limited["rows"]), 1)
        self.assertEqual(limited["shown"], 1)
        self.assertEqual(limited["total"], 3)

    def test_best_needs_two_finished_matches(self):
        self._win("bounty", "piper", "hawk.pyla", 1)
        self.assertIsNone(coach.brawler_progress(self.coach)["best"])
        self._win("bounty", "piper", "hawk.pyla", 1)
        self.assertEqual(coach.brawler_progress(self.coach)["best"]["id"],
                         "piper")

    def test_empty_learning_reports_nothing_cleanly(self):
        data = coach.brawler_progress(None)
        self.assertEqual(data["rows"], [])
        self.assertEqual(data["total"], 0)
        report = coach.playstyle_report(None, "bounty")
        self.assertEqual(report["rows"], [])
        self.assertEqual(report["basis"], "none")
        text = coach.coach_report_text(None, "bounty")
        self.assertIn("no sessions yet", text)
        self.assertIn("no playstyle sessions", text)

    def test_the_report_exports_markdown_with_the_same_numbers(self):
        self._win("bounty", "piper", "hawk.pyla", 3)
        self._loss("bounty", "bull", "base.pyla", 2)
        result = coach.export_coach_report(
            self.coach, "bounty", self.tmp.name, current_playstyle="base.pyla",
            now=0)
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertTrue(os.path.basename(result["path"]).startswith("coach-"))
        text = result["text"]
        self.assertIn("# VANTA coach report", text)
        self.assertIn("| Piper | 3 | 3-0 | 100% | 2.0 | 3/5 |", text)
        self.assertIn("| Bull | 2 | 0-2 | 0% | 0.0 | 2/5 |", text)
        self.assertIn("| hawk.pyla (best) | 3 | 3-0 | 100% | 2.0 |", text)
        self.assertIn("## recent matches", text)
        self.assertIn("| bounty | Piper | hawk.pyla | win | 2 | 1:30 |", text)
        self.assertIn("| bounty | Bull | base.pyla | loss | 0 | 1:30 |", text)
        with open(result["path"], encoding="utf-8") as fh:
            self.assertEqual(fh.read(), text)

    def test_session_summary_counts_matches_and_time_per_brawler(self):
        rows = [
            {"mode": "bounty", "brawler": "piper", "goals": 3,
             "seconds": 60.0, "result": "win", "playstyle": "hawk.pyla"},
            {"mode": "bounty", "brawler": "bull", "goals": 1,
             "seconds": 30.0, "result": "loss", "playstyle": "base.pyla"},
            {"mode": "bounty", "brawler": "piper", "goals": 0,
             "seconds": 15.0, "result": "open", "playstyle": "hawk.pyla"},
            "not a row",
        ]
        data = coach.session_summary(rows)
        self.assertEqual(data["matches"], 3)
        self.assertEqual((data["wins"], data["losses"]), (1, 1))
        self.assertEqual(data["win_rate"], 0.5)
        self.assertEqual(data["goals"], 4)
        self.assertEqual(data["seconds"], 105.0)
        self.assertEqual([row["id"] for row in data["brawlers"]],
                         ["piper", "bull"])
        piper = data["brawlers"][0]
        self.assertEqual((piper["matches"], piper["goals"], piper["seconds"]),
                         (2, 3, 75.0))
        self.assertEqual(piper["name"], "Piper")
        result = coach.write_session_summary(rows, self.tmp.name, now=0)
        self.assertTrue(os.path.isfile(result["markdown"]))
        self.assertTrue(os.path.isfile(result["json"]))
        self.assertIn("| Piper | 2 | 1-0 | 100% | 3 | 1:15 |", result["text"])
        self.assertIn("| Bull | 1 | 0-1 | 0% | 1 | 0:30 |", result["text"])
        with open(result["json"], encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["matches"], 3)

    def test_win_trend_needs_two_windows_and_reports_the_delta(self):
        empty = coach.win_trend(None)
        self.assertFalse(empty["enough"])
        self.assertEqual(empty["points"], [])
        self.assertEqual(empty["need"], 8)
        for _ in range(4):
            self._win("bounty", "piper", "hawk.pyla")
        for _ in range(4):
            self._loss("bounty", "piper", "hawk.pyla")
        trend = coach.win_trend(self.coach)
        self.assertTrue(trend["enough"])
        self.assertEqual(trend["decided"], 8)
        self.assertEqual([round(p["rate"], 2) for p in trend["points"]],
                         [1.0, 0.0])
        self.assertEqual(trend["delta"], -1.0)
        self.assertEqual(trend["need"], 0)


    def test_training_plan_focuses_the_worst_brawler_with_a_real_sample(self):
        empty = coach.training_plan(None, "bounty")
        self.assertFalse(empty["has_plan"])
        self.assertIsNone(empty["focus"])
        self.assertEqual(empty["need"], 2)
        self._win("bounty", "piper", "hawk.pyla", 1)
        short = coach.training_plan(self.coach, "bounty")
        self.assertFalse(short["has_plan"])
        self.assertEqual(short["need"], 1)
        self.assertIn("need 1 more decided", short["text"])
        self._win("bounty", "piper", "hawk.pyla", 2)
        only_wins = coach.training_plan(self.coach, "bounty")
        self.assertFalse(only_wins["has_plan"])
        self.assertIn("no losing brawler", only_wins["text"])
        self._loss("bounty", "bull", "base.pyla", 2)
        plan = coach.training_plan(self.coach, "bounty")
        self.assertTrue(plan["has_plan"])
        self.assertEqual(plan["focus"]["id"], "bull")
        self.assertEqual(plan["style"]["id"], "hawk.pyla")
        self.assertIn("focus Bull (0-2, 0%)", plan["text"])
        self.assertIn("practice hawk.pyla", plan["text"])
        self.assertEqual(plan["need"], 0)

    def test_form_comparison_compares_two_windows_of_decided_matches(self):
        empty = coach.form_comparison(None)
        self.assertFalse(empty["enough"])
        self.assertEqual(empty["need"], 10)
        for _ in range(5):
            self._loss("bounty", "bull", "base.pyla")
        for _ in range(5):
            self._win("bounty", "piper", "hawk.pyla")
        form = coach.form_comparison(self.coach)
        self.assertTrue(form["enough"])
        self.assertEqual((form["recent"]["wins"], form["recent"]["losses"]),
                         (5, 0))
        self.assertEqual((form["prior"]["wins"], form["prior"]["losses"]),
                         (0, 5))
        self.assertEqual(form["delta_rate"], 1.0)
        self.assertEqual(form["delta_goals"], 2.0)
        self.assertIn("last 5 100% (5-0)", form["text"])
        self.assertIn("previous 5 0% (0-5)", form["text"])
        self.assertIn("win rate +100%", form["text"])

    def test_mode_brawler_report_picks_the_best_record_in_one_mode(self):
        empty = coach.mode_brawler_report(None, "bounty")
        self.assertFalse(empty["has_pick"])
        self.assertIsNone(empty["pick"])
        self.assertIn("need 2 more decided matches in bounty", empty["text"])
        self.coach.record("bounty", "piper", 2, 60.0,
                          finished=False, playstyle="hawk.pyla")
        open_only = coach.mode_brawler_report(self.coach, "bounty")
        self.assertFalse(open_only["has_pick"])
        self.assertIsNone(open_only["rows"][0]["win_rate"])
        self._win("bounty", "piper", "hawk.pyla", 1)
        self._loss("bounty", "bull", "base.pyla", 1)
        short = coach.mode_brawler_report(self.coach, "bounty")
        self.assertFalse(short["has_pick"])
        self.assertIn("need 1 more decided matches in bounty", short["text"])
        self._win("bounty", "piper", "hawk.pyla", 3)
        self._win("hot_zone", "bull", "base.pyla", 4)
        report = coach.mode_brawler_report(self.coach, "bounty")
        self.assertTrue(report["has_pick"])
        self.assertEqual(report["pick"]["id"], "piper")
        self.assertEqual((report["pick"]["wins"], report["pick"]["losses"]),
                         (4, 0))
        self.assertTrue(report["confident"])
        self.assertIn("best in bounty: Piper (4-0, 100%)", report["text"])
        zone = coach.mode_brawler_report(self.coach, "hot_zone")
        self.assertEqual(zone["pick"]["id"], "bull")
        self.assertEqual(coach.mode_brawler_report(None, "")["mode"], "")
        self.assertEqual(self.coach.mode_rows("bounty")[0]["id"], "piper")

    def test_the_report_and_export_include_focus_form_and_matches_csv(self):
        self._win("bounty", "piper", "hawk.pyla", 3)
        self._loss("bounty", "bull", "base.pyla", 2)
        result = coach.export_coach_report(
            self.coach, "bounty", self.tmp.name, current_playstyle="hi.pyla",
            now=0)
        text = result["text"]
        self.assertIn("## mode pick", text)
        self.assertIn("best in bounty: Piper (3-0, 100%)", text)
        self.assertIn("## focus", text)
        self.assertIn("focus Bull (0-2, 0%)", text)
        self.assertIn("form: need 5 more decided matches", text)
        self.assertTrue(os.path.isfile(result["csv"]))
        self.assertEqual(result["matched"], 5)
        with open(result["csv"], encoding="utf-8", newline="") as fh:
            rows = fh.read().splitlines()
        self.assertEqual(rows[0], "when,mode,brawler,brawler_name,playstyle,result,goals,seconds")
        self.assertTrue(any(",bounty,bull,Bull,base.pyla,loss,0,90.0" in r
                            for r in rows[1:]))
        lone = coach.export_matches_csv(self.coach, self.tmp.name, now=0)
        self.assertTrue(os.path.isfile(lone["path"]))
        self.assertEqual(lone["rows"], 5)


    def test_weekly_recap_splits_two_weeks_and_ignores_undated_rows(self):
        now = 1_800_000_000.0
        day = 86400
        self._win("bounty", "piper", "hawk.pyla", 2)
        self._loss("bounty", "bull", "base.pyla", 1)
        self._win("bounty", "piper", "hawk.pyla", 1)
        self._loss("bounty", "bull", "base.pyla", 1)
        # newest first: one undated loss, then 2 wins this week, 1W-1L last week
        stamps = [0, now - 3600, now - 8 * day, now - 9 * day, now - 2 * day]
        for item, stamp in zip(self.coach._recent, stamps, strict=False):
            item["at"] = int(stamp)
        week = coach.weekly_recap(self.coach, now=now)
        self.assertEqual((week["matches"], week["wins"], week["losses"]), (2, 2, 0))
        self.assertEqual(week["win_rate"], 1.0)
        self.assertEqual((week["prior"]["wins"], week["prior"]["losses"]), (1, 1))
        self.assertTrue(week["enough"])
        self.assertEqual(week["delta_rate"], 0.5)
        self.assertIn("this week: 2 matches", week["text"])
        self.assertIn("prev week 50% (1-1)", week["text"])
        empty = coach.weekly_recap(None, now=now)
        self.assertFalse(empty["enough"])
        self.assertEqual(empty["matches"], 0)
        self.assertIn("this week: 0 matches", empty["text"])
        # one week alone has no prior sample, never a zero baseline
        lone = Learning(os.path.join(self.tmp.name, "lone.json"))
        lone.record("bounty", "piper", 2, 90.0, finished=True, won=True)
        lone._recent[0]["at"] = int(now - day)
        part = coach.weekly_recap(lone, now=now)
        self.assertFalse(part["enough"])
        self.assertIn("no decided sample", part["text"])

    def test_mode_breakdown_counts_decided_and_open_rows_per_mode(self):
        self._win("bounty", "piper", "hawk.pyla", 2)
        self._loss("bounty", "piper", "hawk.pyla", 1)
        self._win("brawl_ball", "bull", "base.pyla", 1)
        self.coach.record("brawl_ball", "bull", 1, 80.0, playstyle="base.pyla")
        data = coach.mode_breakdown(self.coach)
        by = {row["mode"]: row for row in data["rows"]}
        self.assertEqual(data["total"], 5)
        self.assertEqual((by["bounty"]["sessions"], by["bounty"]["wins"],
                          by["bounty"]["losses"], by["bounty"]["win_rate"]), (3, 2, 1, 2 / 3))
        self.assertEqual((by["brawl_ball"]["sessions"], by["brawl_ball"]["decided"],
                          by["brawl_ball"]["win_rate"]), (2, 1, 1.0))
        self.assertEqual(coach.mode_breakdown(None)["rows"], [])

    def test_tilt_guard_counts_a_recent_losing_streak(self):
        empty = coach.tilt_guard(self.coach)
        self.assertFalse(empty["tilted"])
        self.assertEqual(empty["text"], "no decided matches yet")
        self._win("bounty", "piper", "hawk.pyla", 2)
        self._loss("bounty", "bull", "base.pyla", 2)
        two = coach.tilt_guard(self.coach)
        self.assertFalse(two["tilted"])
        self.assertEqual(two["losing"], 2)
        self.assertIn("below the 3-loss warning", two["text"])
        self._loss("bounty", "bull", "base.pyla", 1)
        three = coach.tilt_guard(self.coach)
        self.assertTrue(three["tilted"])
        self.assertEqual(three["losing"], 3)
        self.assertEqual(three["text"], "3 losses in a row \u00b7 take a break")
        self.coach.record("bounty", "piper", 0, 80.0, playstyle="hawk.pyla")
        still = coach.tilt_guard(self.coach)
        self.assertTrue(still["tilted"])
        self._win("bounty", "piper", "hawk.pyla", 1)
        reset = coach.tilt_guard(self.coach)
        self.assertFalse(reset["tilted"])
        self.assertEqual(reset["text"], "last result win")

    def test_best_time_report_groups_hours_and_honours_samples(self):
        def stamp(hour, day=16):
            return int(time.mktime((2026, 12, day, hour, 0, 0, 0, 0, -1)))
        # newest first: 4 evening (3W-1L), 2 morning (0W-2L), 1 afternoon (1W)
        plan = [
            ("piper", True, 20), ("piper", True, 19),
            ("piper", True, 18), ("piper", False, 18),
            ("bull", False, 8), ("bull", False, 9),
            ("piper", True, 14),
        ]
        for brawler, won, _hour in plan:
            self.coach.record("bounty", brawler, 1, 90.0, finished=True,
                              won=won, playstyle="hawk.pyla")
        for item, (_, _, hour) in zip(self.coach._recent, reversed(plan), strict=False):
            item["at"] = stamp(hour)
        report = coach.best_time_report(self.coach)
        self.assertTrue(report["enough"])
        self.assertEqual(report["best"]["band"], "evening 18-24")
        self.assertEqual((report["best"]["wins"], report["best"]["losses"]), (3, 1))
        self.assertEqual(report["best"]["win_rate"], 0.75)
        self.assertIn("evening 18-24 (75%, 3-1)", report["text"])
        by = {band["band"]: band for band in report["bands"]}
        self.assertEqual(by["morning 06-12"]["decided"], 2)
        self.assertIsNone(by["night 00-06"]["win_rate"])
        # undated rows stay out; five dated decided matches need one more
        small = Learning(os.path.join(self.tmp.name, "small.json"))
        for _hour in (9, 10, 11, 12, 13):
            small.record("bounty", "piper", 1, 90.0, finished=True,
                         won=True, playstyle="hawk.pyla")
        for item, hour in zip(small._recent, (9, 10, 11, 12, 13), strict=False):
            item["at"] = stamp(hour)
        small._recent[0]["at"] = 0
        part = coach.best_time_report(small)
        self.assertFalse(part["enough"])
        self.assertIsNone(part["best"])
        self.assertEqual(part["need"], 2)
        self.assertEqual(part["dated"], 4)
        self.assertIn("need 2 more decided matches", part["text"])
        empty = coach.best_time_report(None)
        self.assertFalse(empty["enough"])
        self.assertEqual(empty["dated"], 0)

    def test_brawler_streaks_tracks_current_and_best_with_sample_guard(self):
        # oldest to newest: piper W W L W W W, bull L L W W
        for won in (True, True, False, True, True, True):
            self.coach.record("bounty", "piper", 1, 90.0, finished=True,
                              won=won, playstyle="hawk.pyla")
        for won in (False, False, True, True):
            self.coach.record("bounty", "bull", 1, 90.0, finished=True,
                              won=won, playstyle="base.pyla")
        data = coach.brawler_streaks(self.coach)
        by = {row["id"]: row for row in data["rows"]}
        self.assertEqual((by["piper"]["current"], by["piper"]["best"]), (3, 3))
        self.assertEqual((by["bull"]["current"], by["bull"]["best"]), (2, 2))
        self.assertEqual(data["top"]["id"], "piper")
        self.assertEqual(data["top"]["name"], "Piper")
        self.assertEqual(data["text"], "Piper 3 wins \u00b7 6 decided")
        # two wins are not a streak; a short sample is not a pattern
        small = Learning(os.path.join(self.tmp.name, "streak.json"))
        small.record("bounty", "piper", 1, 90.0, finished=True, won=True)
        small.record("bounty", "piper", 1, 90.0, finished=True, won=True)
        none = coach.brawler_streaks(small)
        self.assertIsNone(none["top"])
        self.assertEqual(none["text"], "no 3-win streak yet")
        empty = coach.brawler_streaks(None)
        self.assertEqual(empty["rows"], [])

    def test_html_report_is_dark_self_contained_and_escaped(self):
        self._win("bounty", "piper", "hawk.pyla", 3)
        self._loss("bounty", "bull", "base.pyla", 2)
        self.coach.record("bounty", "piper", 1, 60.0, playstyle="<b>.pyla")
        report = coach.coach_report_html(
            self.coach, "bounty", current_playstyle="hi.pyla", now=0)
        self.assertIn("<!doctype html>", report)
        self.assertIn("color-scheme:dark", report)
        self.assertIn("vanta coach report", report)
        self.assertIn("<h2>by mode</h2>", report)
        self.assertIn("<h2>focus</h2>", report)
        self.assertIn("this week:", report)
        self.assertIn("tilt: ", report)
        self.assertIn("best time: ", report)
        self.assertIn("streak: ", report)
        self.assertIn("focus Bull (0-2, 0%)", report)
        self.assertNotIn("<script", report)
        self.assertNotIn("<b>.pyla", report)
        self.assertIn("&lt;b&gt;.pyla", report)
        lone = coach.export_coach_html(
            self.coach, "bounty", self.tmp.name, now=0)
        self.assertTrue(os.path.isfile(lone["path"]))
        self.assertTrue(lone["path"].endswith(".html"))
        result = coach.export_coach_report(
            self.coach, "bounty", self.tmp.name, now=0)
        self.assertTrue(os.path.isfile(result["html"]))
        self.assertTrue(result["html"].endswith(".html"))
        with open(result["html"], encoding="utf-8") as fh:
            saved = fh.read()
        self.assertIn("focus Bull", saved)


if __name__ == "__main__":
    unittest.main()
