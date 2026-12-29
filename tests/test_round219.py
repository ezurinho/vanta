"""0.9.18: daily brief, the week brief trophy fix and the trophy goal week.

* `week_brief` reads `trophies` from real `summarize_trophies` rows (and
  keeps the old `net` key), so the Home net cups, today's trophies, the
  trophy goal label and the recap stop reading zero.
* `trophygoal.goal_week` and `goal_streak` show the last seven days against
  the goal; the Home brief adds the streak and History gains a `trophy goal`
  card.
* `python -m vanta brief [--json]` prints the week, today, the trophy goal
  and the plan from the saved data.
"""
from __future__ import annotations

import contextlib
import gc
import io
import json
import os
import tempfile
import time
import unittest
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.__main__ import main as root_main
from vanta.core import brief, brief_cli, trophygoal
from vanta.core.history_week import summarize_trophies, week_brief
from vanta.ui import i18n, theme


def _now():
    return time.mktime((2026, 12, 28, 12, 0, 0, 0, 0, -1))


def _ledger(now, days_ago, delta, brawler="bull"):
    return {"started": time.strftime("%Y-%m-%d %H:%M:%S",
                                     time.localtime(now - days_ago * 86400)),
            "trophy_delta": delta, "brawler": brawler}


def _entry(now, days_ago, result):
    return {"when": time.localtime(now - days_ago * 86400), "result": result}


class WeekBriefTrophyTest(unittest.TestCase):
    def test_week_brief_reads_the_real_summarize_trophies_rows(self):
        now = _now()
        rows = [_ledger(now, 0, 12), _ledger(now, 1, 8), _ledger(now, 2, -3)]
        trophies = summarize_trophies(rows, now=now, days=7)
        result = week_brief([], trophies, now=now)
        self.assertEqual(result["net"], 17)
        self.assertEqual(result["today_trophies"], 12)
        self.assertEqual(result["known_days"], 3)
        self.assertEqual(len(result["trophy_days"]), 7)
        self.assertEqual(result["trophy_days"][-1]["trophies"], 12)
        self.assertTrue(result["trophy_days"][-1]["known"])

    def test_week_brief_keeps_the_old_net_key_and_skips_damaged_rows(self):
        now = _now()
        rows = [
            {"known": True, "net": 5},
            {"known": True, "net": -8},
            {"known": False, "net": 99},
            {"known": True, "net": None},
            {"known": True, "net": True},
            {"known": True, "net": "bad"},
            {"known": True, "net": float("inf")},
            "not a row",
            {"known": True, "net": 7},
        ]
        result = week_brief([], rows, now=now)
        self.assertEqual(result["net"], 4)
        self.assertEqual(result["known_days"], 3)
        self.assertEqual(result["today_trophies"], 7)

    def test_week_brief_trophy_days_marks_gaps_and_zero(self):
        now = _now()
        rows = [
            {"known": True, "trophies": 0},
            {"known": False, "trophies": 0},
            {"known": True, "trophies": None},
            {"known": True, "trophies": 5},
        ]
        result = week_brief([], rows, now=now)
        days = result["trophy_days"]
        self.assertEqual(days[0], {"date": "", "label": "", "known": True,
                                   "trophies": 0})
        self.assertEqual(days[1], {"date": "", "label": "", "known": False,
                                   "trophies": None})
        self.assertEqual(days[2], {"date": "", "label": "", "known": False,
                                   "trophies": None})
        self.assertEqual(days[3]["trophies"], 5)
        self.assertEqual(result["net"], 5)
        self.assertEqual(result["known_days"], 2)

    def test_week_brief_reads_the_ledger_when_trophies_is_none(self):
        now = _now()
        rows = [_ledger(now, 0, 9), _ledger(now, 1, 4)]
        with mock.patch("vanta.core.history_week._cached_entries",
                        return_value=[]), \
                mock.patch("vanta.core.history_week._trophy_ledger_path",
                           return_value="ledger.jsonl"), \
                mock.patch("vanta.core.history_week._read_trophy_ledger",
                           return_value=rows) as read:
            result = week_brief(now=now)
        read.assert_called_once_with("ledger.jsonl")
        self.assertEqual(result["net"], 13)
        self.assertEqual(result["today_trophies"], 9)


class TrophyGoalWeekTest(unittest.TestCase):
    def test_goal_week_marks_met_under_and_gap(self):
        days = [
            {"known": True, "trophies": 60},
            {"known": True, "trophies": 50},
            {"known": True, "trophies": 49},
            {"known": False, "trophies": 0},
            {"known": True, "trophies": 70},
        ]
        week = trophygoal.goal_week(days, 50)
        self.assertEqual(week["goal"], 50)
        self.assertEqual([cell["state"] for cell in week["cells"]],
                         ["met", "met", "under", "gap", "met"])
        self.assertEqual([cell["net"] for cell in week["cells"]],
                         [60, 50, 49, None, 70])
        self.assertEqual(week["met"], 3)
        self.assertEqual(week["known_days"], 4)
        self.assertEqual(week["label"], "3 of 5 at goal")

    def test_goal_week_off_empty_and_last_seven(self):
        off = trophygoal.goal_week([{"known": True, "trophies": 60}], 0)
        self.assertEqual(off["cells"], [])
        self.assertEqual(off["label"], "goal off")
        self.assertEqual(off["known_days"], 0)
        empty = trophygoal.goal_week([], 50)
        self.assertFalse(empty["known"])
        self.assertEqual(empty["cells"], [])
        self.assertEqual(empty["label"], "not read yet")
        rows = [{"known": True, "trophies": 10}] * 9 + [
            {"known": True, "trophies": 60}]
        week = trophygoal.goal_week(rows, 50)
        self.assertEqual(len(week["cells"]), 7)
        self.assertEqual(week["cells"][0]["state"], "under")
        self.assertEqual(week["cells"][-1]["state"], "met")

    def test_goal_week_damaged_rows_are_gaps(self):
        days = [
            {"known": True, "trophies": None},
            {"known": True, "trophies": True},
            {"known": True, "trophies": "bad"},
            {"known": True, "trophies": float("inf")},
            "not a row",
            {"known": True, "net": 55},
        ]
        week = trophygoal.goal_week(days, 50)
        self.assertEqual([cell["state"] for cell in week["cells"]],
                         ["gap", "gap", "gap", "gap", "gap", "met"])
        self.assertEqual(week["known_days"], 1)

    def test_goal_streak_counts_recent_met_days(self):
        days = [
            {"known": True, "trophies": 49},
            {"known": True, "trophies": 60},
            {"known": True, "trophies": 50},
        ]
        streak = trophygoal.goal_streak(days, 50)
        self.assertEqual(streak["days"], 2)
        self.assertTrue(streak["known"])
        self.assertEqual(trophygoal.goal_streak(
            days + [{"known": False, "trophies": 0}], 50)["days"], 0)
        self.assertEqual(trophygoal.goal_streak(
            [{"known": True, "trophies": 50}], 50)["days"], 1)
        self.assertEqual(trophygoal.goal_streak(
            [{"known": True, "trophies": 0}], 50)["days"], 0)
        self.assertEqual(trophygoal.goal_streak(days, 0)["days"], 0)
        self.assertFalse(trophygoal.goal_streak([], 50)["known"])
        self.assertEqual(trophygoal.goal_streak(None, 50)["days"], 0)

    def test_day_net_reads_trophies_and_net(self):
        self.assertEqual(trophygoal.day_net(
            {"known": True, "trophies": 12}), 12)
        self.assertEqual(trophygoal.day_net(
            {"known": True, "net": -4}), -4)
        self.assertEqual(trophygoal.day_net(
            {"known": True, "trophies": 0}), 0)
        self.assertIsNone(trophygoal.day_net(
            {"known": False, "trophies": 12}))
        self.assertIsNone(trophygoal.day_net(
            {"known": True, "trophies": True}))
        self.assertIsNone(trophygoal.day_net(
            {"known": True, "trophies": float("nan")}))
        self.assertIsNone(trophygoal.day_net(None))


class BriefTest(unittest.TestCase):
    def test_build_brief_packs_week_today_goal_and_plan(self):
        now = _now()
        entries = [_entry(now, 0, "win"), _entry(now, 0, "loss"),
                   _entry(now, 1, "win")]
        rows = [_ledger(now, 0, 60), _ledger(now, 1, 55),
                _ledger(now, 2, 20)]
        trophies = summarize_trophies(rows, now=now, days=7)
        settings = {
            "trophy_goal": 50,
            "farm_plan": [{"brawler": "bull", "target": 500},
                          {"brawler": "piper", "target": 1000}],
        }
        data = brief.build_brief(entries, trophies, settings=settings,
                                 grid={"bull": 500, "piper": 200}, now=now)
        self.assertEqual(data["generated"], "2026-12-28 12:00:00")
        self.assertEqual(data["week"]["wins"], 2)
        self.assertEqual(data["week"]["losses"], 1)
        self.assertEqual(data["week"]["matches"], 3)
        self.assertEqual(data["week"]["net"], 135)
        self.assertEqual(data["week"]["known_days"], 3)
        self.assertEqual(data["today"]["matches"], 2)
        self.assertEqual(data["today_trophies"], 60)
        self.assertEqual(data["trophy_goal"]["goal"], 50)
        self.assertEqual(data["trophy_goal"]["trophies"], 60)
        self.assertTrue(data["trophy_goal"]["reached"])
        self.assertEqual(data["trophy_goal"]["streak"], 2)
        self.assertEqual(data["trophy_goal"]["week_met"], 2)
        self.assertEqual(data["trophy_goal"]["week_days"], 7)
        self.assertEqual(data["plan"], {"done": 1, "total": 2,
                                        "next": "piper", "known": True})

    def test_build_brief_empty_data_is_honest(self):
        now = _now()
        data = brief.build_brief(
            [], [], settings={"trophy_goal": 0, "farm_plan": []},
            grid={}, now=now)
        self.assertEqual(data["week"]["matches"], 0)
        self.assertIsNone(data["week"]["rate"])
        self.assertIsNone(data["week"]["net"])
        self.assertIsNone(data["today_trophies"])
        self.assertEqual(data["today"]["matches"], 0)
        self.assertEqual(data["trophy_goal"]["goal"], 0)
        self.assertEqual(data["trophy_goal"]["streak"], 0)
        self.assertEqual(data["plan"], {"done": 0, "total": 0,
                                        "next": None, "known": False})

    def test_build_brief_plan_without_a_grid_read(self):
        now = _now()
        settings = {"trophy_goal": 0,
                    "farm_plan": [{"brawler": "bull", "target": 500}]}
        data = brief.build_brief([], [], settings=settings, grid={}, now=now)
        self.assertEqual(data["plan"], {"done": 0, "total": 1,
                                        "next": "bull", "known": False})
        data = brief.build_brief([], [], settings=settings,
                                 grid={"nobody": 5}, now=now)
        self.assertFalse(data["plan"]["known"])
        data = brief.build_brief([], [], settings=settings,
                                 grid={"bull": 600}, now=now)
        self.assertEqual(data["plan"], {"done": 1, "total": 1,
                                        "next": None, "known": True})

    def test_build_brief_reads_settings_and_grid_when_none(self):
        now = _now()
        fake = {"wins": 0, "losses": 0, "matches": 0, "rate": None,
                "net": None, "known_days": 0, "today": {},
                "today_trophies": None, "trophy_days": []}
        with mock.patch("vanta.core.brief.week_brief",
                        return_value=fake) as wb, \
                mock.patch("vanta.core.brief.load_settings",
                           return_value={
                               "trophy_goal": 100,
                               "farm_plan": [{"brawler": "bull",
                                              "target": 500}]}) as ls, \
                mock.patch("vanta.core.brief.read_grid_trophies",
                           return_value={"bull": 100}) as rg, \
                mock.patch("vanta.core.brief.stats_paths",
                           return_value=["a", "b"]) as sp:
            data = brief.build_brief(now=now)
        wb.assert_called_once_with(entries=None, trophies=None, now=now)
        ls.assert_called_once_with()
        rg.assert_called_once_with(["a", "b"])
        sp.assert_called_once_with()
        self.assertEqual(data["trophy_goal"]["goal"], 100)
        self.assertEqual(data["plan"]["done"], 0)
        self.assertEqual(data["plan"]["next"], "bull")

    def test_format_brief_lines(self):
        data = {
            "week": {"wins": 12, "losses": 8, "matches": 20, "rate": 0.6,
                     "net": 45},
            "today": {"wins": 3, "losses": 1, "matches": 4, "rate": 0.75,
                      "minutes": 25},
            "trophy_goal": {"goal": 50, "trophies": 60, "remaining": 0,
                            "reached": True, "known": True, "streak": 2},
            "plan": {"done": 1, "total": 2, "next": "piper", "known": True},
        }
        self.assertEqual(brief.format_brief(data), "\n".join([
            "vanta \u00b7 last 7 days",
            "record 12W 8L \u00b7 60%",
            "net trophies +45",
            "today \u00b7 3W 1L \u00b7 75% \u00b7 25 min",
            "trophy goal: 50 reached \u00b7 2d at goal",
            "plan progress: 1 of 2 done, next: Piper",
        ]))

    def test_format_brief_empty_and_unknown_lines(self):
        empty = brief.format_brief({
            "week": {"matches": 0, "net": None},
            "today": {"matches": 0},
            "trophy_goal": {"goal": 0},
            "plan": {"total": 0},
        })
        self.assertEqual(empty, "\n".join([
            "vanta \u00b7 last 7 days",
            "no decided matches this week",
            "net trophies \u2014",
            "today \u00b7 no decided matches yet",
            "trophy goal off",
            "plan progress: empty",
        ]))
        unknown = brief.format_brief({
            "week": {"matches": 0, "net": None},
            "today": {"matches": 0},
            "trophy_goal": {"goal": 100, "trophies": None, "known": False},
            "plan": {"total": 2, "done": 0, "next": "bull",
                     "known": False},
        })
        self.assertIn("trophy goal: no trophies read yet", unknown)
        self.assertIn("plan progress: no trophies read yet", unknown)
        down = brief.format_brief({
            "week": {"wins": 1, "losses": 2, "matches": 3, "rate": 1 / 3,
                     "net": -12},
            "today": {"matches": 0},
            "trophy_goal": {"goal": 100, "trophies": -12, "reached": False,
                            "known": True, "streak": 0},
            "plan": {"total": 0},
        })
        self.assertIn("net trophies -12", down)
        self.assertIn("trophy goal: -12 of 100", down)
        self.assertNotIn("at goal", down)


class BriefCliTest(unittest.TestCase):
    DATA = {
        "generated": "2026-12-28 12:00:00",
        "week": {"wins": 12, "losses": 8, "matches": 20, "rate": 0.6,
                 "net": 45, "known_days": 5},
        "today": {"wins": 3, "losses": 1, "matches": 4, "rate": 0.75,
                  "minutes": 25},
        "today_trophies": 60,
        "trophy_goal": {"goal": 50, "trophies": 60, "remaining": 0,
                        "reached": True, "known": True, "streak": 2,
                        "streak_known": True, "week_met": 3, "week_days": 7},
        "plan": {"done": 1, "total": 2, "next": "piper", "known": True},
    }

    def test_brief_cli_prints_the_text(self):
        out = io.StringIO()
        with mock.patch.object(brief_cli, "build_brief",
                               return_value=self.DATA), \
                contextlib.redirect_stdout(out):
            code = brief_cli.main([])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("record 12W 8L \u00b7 60%", text)
        self.assertIn("trophy goal: 50 reached \u00b7 2d at goal", text)
        self.assertIn("plan progress: 1 of 2 done, next: Piper", text)

    def test_brief_cli_json(self):
        out = io.StringIO()
        with mock.patch.object(brief_cli, "build_brief",
                               return_value=self.DATA), \
                contextlib.redirect_stdout(out):
            code = brief_cli.main(["--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), self.DATA)

    def test_brief_cli_builds_from_the_real_data(self):
        now = _now()
        entries = [_entry(now, 0, "win")]
        rows = [_ledger(now, 0, 60)]
        real = week_brief(entries, summarize_trophies(rows, now=now), now=now)
        out = io.StringIO()
        with mock.patch("vanta.core.brief.week_brief", return_value=real), \
                mock.patch("vanta.core.brief.load_settings",
                           return_value={"trophy_goal": 50,
                                         "farm_plan": []}), \
                mock.patch("vanta.core.brief.read_grid_trophies",
                           return_value={}), \
                contextlib.redirect_stdout(out):
            code = brief_cli.main([])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("record 1W 0L \u00b7 100%", text)
        self.assertIn("net trophies +60", text)
        self.assertIn("trophy goal: 50 reached \u00b7 1d at goal", text)
        self.assertIn("plan progress: empty", text)

    def test_root_help_lists_brief_and_dispatches(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit) as caught:
            root_main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("brief", out.getvalue())
        with mock.patch("vanta.core.brief_cli.main", return_value=0) as run:
            self.assertEqual(root_main(["brief", "--json"]), 0)
        run.assert_called_once_with(["--json"])


class StringsTest(unittest.TestCase):
    def test_trophy_goal_strings_in_three_languages(self):
        keys = ("home.brief.goal_streak", "history.trophy_goal.title",
                "history.trophy_goal.sub", "history.trophy_goal.off",
                "history.trophy_goal.none", "history.trophy_goal.met",
                "history.trophy_goal.streak", "history.trophy_goal.goal")
        for key in keys:
            for code in ("es", "en", "pt"):
                text = i18n.tr(code, key, days=2, met=3, total=7, goal=50)
                self.assertTrue(text and text != key, (key, code))
                self.assertNotIn("{", text, (key, code))


class WindowTest(unittest.TestCase):
    def setUp(self):
        if tk is None:
            raise unittest.SkipTest("Tk is unavailable")
        self.addCleanup(gc.collect)
        try:
            probe = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        probe.withdraw()
        probe.destroy()
        del probe
        gc.collect()
        from vanta.ui import app as ui
        self.ui = ui
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _app(self, language="en"):
        app = self.ui.App("bounty", persist=False, hidden=True,
                          language=language)
        self.addCleanup(app.destroy)
        return app

    def test_brief_goal_line_shows_the_streak(self):
        app = self._app()
        home = app.pages["home"]
        home.jobs.stop()
        brief = home.brief
        app.settings["trophy_goal"] = 50
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 60,
                         "trophy_days": [{"known": True, "trophies": 60},
                                         {"known": True, "trophies": 55}]})
        self.assertEqual(brief.goal.cget("text"),
                         "goal 50 reached \u00b7 2d at goal")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 45,
                         "trophy_days": [{"known": True, "trophies": 45}]})
        self.assertEqual(brief.goal.cget("text"), "goal +45 of 50")
        brief.set_brief({"days": [], "matches": 0, "today": {},
                         "today_trophies": 45,
                         "trophy_days": [{"known": True, "trophies": 55},
                                         {"known": True, "trophies": 45}]})
        self.assertEqual(brief.goal.cget("text"), "goal +45 of 50")

    def test_brief_goal_line_streak_in_spanish_and_portuguese(self):
        app = self._app(language="es")
        home = app.pages["home"]
        home.jobs.stop()
        brief = home.brief
        app.settings["trophy_goal"] = 100
        data = {"days": [], "matches": 0, "today": {},
                "today_trophies": 120,
                "trophy_days": [{"known": True, "trophies": 120},
                                {"known": True, "trophies": 100}]}
        brief.set_brief(data)
        self.assertEqual(brief.goal.cget("text"),
                         "meta 100 lista \u00b7 2d en meta")
        app.language = "pt"
        brief.set_brief(data)
        self.assertEqual(brief.goal.cget("text"),
                         "meta 100 atingida \u00b7 2d na meta")

    def test_brief_reads_real_ledger_rows_for_net_and_goal(self):
        now = _now()
        rows = [_ledger(now, 0, 60), _ledger(now, 1, 55)]
        trophies = summarize_trophies(rows, now=now, days=7)
        data = week_brief([_entry(now, 0, "win")], trophies, now=now)
        app = self._app()
        home = app.pages["home"]
        home.jobs.stop()
        app.settings["trophy_goal"] = 50
        home.brief.set_brief(data)
        self.assertEqual(home.brief.net.cget("text"), "+115 cups")
        self.assertEqual(home.brief.goal.cget("text"),
                         "goal 50 reached \u00b7 2d at goal")

    def test_brief_labels_fit_the_row_at_the_minimum(self):
        for language in ("en", "es", "pt"):
            app = self._app(language=language)
            home = app.pages["home"]
            home.jobs.stop()
            app.settings["trophy_goal"] = 50
            brief = home.brief
            brief.set_brief({
                "days": [{"matches": 1, "wins": 1, "losses": 0}] * 7,
                "wins": 12, "losses": 8, "matches": 20, "rate": 0.6,
                "net": 45,
                "today": {"wins": 3, "losses": 1, "matches": 4,
                          "rate": 0.75, "minutes": 25},
                "today_trophies": 60,
                "trophy_days": [{"known": True, "trophies": 60},
                                {"known": True, "trophies": 55}],
            })
            app.update_idletasks()
            brief._fit(type("Event", (), {"width": 508})())
            app.update_idletasks()
            self.assertLessEqual(
                brief.labels.winfo_reqwidth() + brief.link.winfo_reqwidth(),
                508, language)
            self.assertTrue(brief.goal.winfo_manager(), language)
            self.assertTrue(brief.rate.winfo_manager(), language)

    def test_history_trophy_goal_card_draws_cells(self):
        app = self._app()
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        card = page.trophy_goal_card
        chart = card.chart
        chart.place(x=0, y=0, width=520, height=chart.H)
        app.update()
        rows = [
            {"label": "22/12", "known": True, "trophies": 60},
            {"label": "23/12", "known": True, "trophies": 20},
            {"label": "24/12", "known": False, "trophies": None},
            {"label": "25/12", "known": True, "trophies": 55},
        ]
        card.set_rows(rows, 50)
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("+60", texts)
        self.assertIn("+20", texts)
        self.assertIn("\u2014", texts)
        self.assertIn("22/12", texts)
        self.assertIn("goal 50", texts)
        colours = [chart.itemcget(item, "fill") for item in chart.find_all()
                   if chart.type(item) == "rectangle"]
        self.assertIn(theme.OK, colours)
        self.assertIn(theme.SURFACE3, colours)
        self.assertEqual(
            card.sub.cget("text"),
            "net per day vs the goal \u00b7 7 days \u00b7 2/4 days at goal"
            " \u00b7 1d in a row")

    def test_history_trophy_goal_card_off_and_empty(self):
        app = self._app()
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        card = page.trophy_goal_card
        chart = card.chart
        chart.place(x=0, y=0, width=520, height=chart.H)
        app.update()
        card.set_rows([{"label": "22/12", "known": True, "trophies": 60}], 0)
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("trophy goal off", texts)
        self.assertEqual(card.sub.cget("text"), "trophy goal off")
        card.set_rows([], 50)
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("No trophy rows in the last 7 days.", texts)
        self.assertEqual(card.sub.cget("text"),
                         "No trophy rows in the last 7 days.")
        card.set_rows([{"label": "22/12", "known": False, "trophies": None}],
                      50)
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("No trophy rows in the last 7 days.", texts)

    def test_history_page_packs_the_trophy_goal_card(self):
        app = self._app()
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        page.reload()
        app.update()
        self.assertEqual(page.trophy_goal_card.winfo_manager(), "pack")
        self.assertEqual(len(page.trophy_goal_card.chart.rows), 7)

    def test_history_trophy_goal_card_in_spanish(self):
        app = self._app(language="es")
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        card = page.trophy_goal_card
        card.set_rows([{"label": "22/12", "known": True, "trophies": 60}], 50)
        self.assertEqual(
            card.sub.cget("text"),
            "neto por d\u00eda vs la meta \u00b7 7 d\u00edas \u00b7 1/1 d\u00edas"
            " en meta \u00b7 1d seguidos")
        card.set_rows([], 0)
        self.assertEqual(card.sub.cget("text"), "meta de copas apagada")


if __name__ == "__main__":
    unittest.main()
