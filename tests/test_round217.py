"""0.9.16: ladder plan and trophies by brawler.

* `farmplan.ladder_plan` raises every known brawler one plan target at a
  time; `vanta plan --ladder [--target N]` builds it from the last grid read
  and the Brawlers page gains a `ladder` button.
* History gains a `trophies by brawler` card from the farm ledger.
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

from vanta.core import farmplan, history_week, plan_cli
from vanta.core.brawlers import ROSTER
from vanta.core.resources import load_settings
from vanta.ui import theme


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def _stamp(now, seconds_ago):
    return time.strftime("%Y-%m-%d %H:%M:%S",
                         time.localtime(now - seconds_ago))


class LadderPlanTest(unittest.TestCase):
    def test_ladder_target_rounds_up_to_the_next_tier(self):
        self.assertEqual(farmplan.ladder_target(0), 100)
        self.assertEqual(farmplan.ladder_target(1), 100)
        self.assertEqual(farmplan.ladder_target(99), 100)
        self.assertEqual(farmplan.ladder_target(100), 250)
        self.assertEqual(farmplan.ladder_target(250), 500)
        self.assertEqual(farmplan.ladder_target(300), 500)
        self.assertEqual(farmplan.ladder_target(500), 750)
        self.assertEqual(farmplan.ladder_target(600), 750)
        self.assertEqual(farmplan.ladder_target(750), 1000)
        self.assertEqual(farmplan.ladder_target(950), 1000)
        self.assertEqual(farmplan.ladder_target(999), 1000)
        self.assertEqual(farmplan.ladder_target(1000), 1000)
        self.assertEqual(farmplan.ladder_target(1500), 1000)
        self.assertEqual(farmplan.ladder_target(None), 100)
        self.assertEqual(farmplan.ladder_target(-5), 100)

    def test_ladder_target_never_passes_the_cap(self):
        self.assertEqual(farmplan.ladder_target(0, 250), 100)
        self.assertEqual(farmplan.ladder_target(100, 250), 250)
        self.assertEqual(farmplan.ladder_target(250, 250), 250)
        self.assertEqual(farmplan.ladder_target(300, 500), 500)
        self.assertEqual(farmplan.ladder_target(0, 999), 100)
        self.assertEqual(farmplan.ladder_target(0, 0), 100)

    def test_ladder_plan_gives_each_brawler_its_next_tier(self):
        plan, skipped = farmplan.ladder_plan(
            {"bull": 250, "piper": 0, "carl": 950, "shelly": 1000,
             "colt": 100})
        self.assertEqual(plan, [
            {"brawler": "piper", "target": 100},
            {"brawler": "colt", "target": 250},
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 1000},
        ])
        self.assertEqual(skipped, 0)

    def test_ladder_plan_drops_unknown_names_and_bad_counts(self):
        plan, skipped = farmplan.ladder_plan(
            {"nobody": 5, "bull": "x", "piper": True, "carl": -1,
             "shelly": 50})
        self.assertEqual(plan, [{"brawler": "shelly", "target": 100}])
        self.assertEqual(skipped, 0)

    def test_ladder_plan_caps_at_the_target(self):
        plan, skipped = farmplan.ladder_plan(
            {"bull": 250, "piper": 0, "carl": 450, "shelly": 500,
             "colt": 900}, cap=500)
        self.assertEqual(plan, [
            {"brawler": "piper", "target": 100},
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 500},
        ])
        self.assertEqual(skipped, 0)

    def test_ladder_plan_reports_left_out(self):
        trophies = {unit.id: index for index, unit in enumerate(ROSTER[:14])}
        plan, skipped = farmplan.ladder_plan(trophies)
        self.assertEqual(len(plan), 12)
        self.assertEqual(skipped, 2)
        self.assertEqual([row["brawler"] for row in plan],
                         [unit.id for unit in ROSTER[:12]])
        self.assertEqual(plan[0]["target"], 100)
        self.assertEqual(plan[11]["target"], 100)

    def test_ladder_plan_accepts_display_names(self):
        plan, _skipped = farmplan.ladder_plan({"Bull": 250, "8-Bit": 0})
        self.assertEqual(plan, [
            {"brawler": "8bit", "target": 100},
            {"brawler": "bull", "target": 500},
        ])

    def test_ladder_plan_empty_and_bad_input(self):
        for value in (None, {}, [], "nope"):
            self.assertEqual(farmplan.ladder_plan(value), ([], 0))


class LadderCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "settings.json")
        self.env = mock.patch.dict(os.environ, {"VANTA_CONFIG": self.config})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _stats(self, trophies):
        path = os.path.join(self.tmp.name, "farm-stats.json")
        _write(path, {"brawler_trophies_map": trophies})
        return path

    def _run(self, argv, paths=()):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(plan_cli, "stats_paths",
                               return_value=list(paths)), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = plan_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_ladder_builds_the_next_tier_plan(self):
        path = self._stats({"bull": 250, "piper": 0, "carl": 950,
                            "shelly": 1000})
        code, out, err = self._run(["--ladder"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "farm plan: piper 100, bull 500, carl 1000")
        self.assertEqual(load_settings()["farm_plan"], [
            {"brawler": "piper", "target": 100},
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 1000},
        ])

    def test_ladder_with_target_caps_the_tiers(self):
        path = self._stats({"bull": 250, "piper": 0, "carl": 450,
                            "shelly": 500})
        code, out, err = self._run(["--ladder", "--target", "500"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "farm plan: piper 100, bull 500, carl 500")

    def test_ladder_without_trophies_fails(self):
        code, out, err = self._run(["--ladder"], [])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("no trophies read yet", err)

    def test_ladder_with_only_unknown_names_says_no_trophies(self):
        path = self._stats({"nobody": 100})
        code, _out, err = self._run(["--ladder"], [path])
        self.assertEqual(code, 1)
        self.assertIn("no trophies read yet", err)

    def test_ladder_when_every_brawler_is_at_the_cap(self):
        path = self._stats({"bull": 1000, "piper": 1200})
        code, _out, err = self._run(["--ladder"], [path])
        self.assertEqual(code, 1)
        self.assertIn("every brawler is at 1000 or more", err)
        code, _out, err = self._run(["--ladder", "--target", "500"], [path])
        self.assertEqual(code, 1)
        self.assertIn("every brawler is at 500 or more", err)

    def test_ladder_reports_left_out(self):
        path = self._stats({unit.id: 0 for unit in ROSTER[:14]})
        code, out, err = self._run(["--ladder"], [path])
        self.assertEqual(code, 0, err)
        self.assertIn("2 known brawlers left out", out)
        self.assertEqual(len(load_settings()["farm_plan"]), 12)

    def test_ladder_is_one_choice(self):
        for argv in (["--ladder", "--clear"], ["--ladder", "--push-all"],
                     ["--ladder", "--progress"]):
            code, _out, err = self._run(argv, [])
            self.assertEqual(code, 2, argv)
            self.assertIn("--ladder", err)
            self.assertIn("choose one of", err)

    def test_target_needs_push_all_or_ladder(self):
        code, _out, err = self._run(["--target", "500"], [])
        self.assertEqual(code, 2)
        self.assertIn("choose --target with --push-all or --ladder", err)


class TrophyBrawlerRowsTest(unittest.TestCase):
    def setUp(self):
        self.now = time.time()

    def test_groups_net_trophies_by_brawler(self):
        rows = [
            {"brawler": "bull", "trophy_delta": 8,
             "started": _stamp(self.now, 3600)},
            {"brawler": "Bull", "trophy_delta": -3,
             "started": _stamp(self.now, 1800)},
            {"brawler": "piper", "trophy_delta": -20,
             "started": _stamp(self.now, 7200)},
            {"brawler": "shelly", "trophy_delta": 5,
             "started": _stamp(self.now, 7200)},
        ]
        self.assertEqual(
            history_week.trophy_brawler_rows(rows, now=self.now),
            [{"brawler": "piper", "trophies": -20, "matches": 1,
              "name": "Piper"},
             {"brawler": "bull", "trophies": 5, "matches": 2, "name": "Bull"},
             {"brawler": "shelly", "trophies": 5, "matches": 1,
              "name": "Shelly"}])

    def test_skips_rows_without_a_brawler_delta_or_stamp(self):
        rows = [
            {"brawler": "", "trophy_delta": 50,
             "started": _stamp(self.now, 60)},
            {"brawler": "carl", "trophy_delta": None,
             "started": _stamp(self.now, 60)},
            {"brawler": "colt", "trophy_delta": 10},
            {"brawler": "bull", "trophy_delta": 4,
             "started": _stamp(self.now, 60)},
            "not a row",
        ]
        self.assertEqual(
            history_week.trophy_brawler_rows(rows, now=self.now),
            [{"brawler": "bull", "trophies": 4, "matches": 1,
              "name": "Bull"}])

    def test_window_leaves_old_rows_out(self):
        rows = [
            {"brawler": "bull", "trophy_delta": 10,
             "started": _stamp(self.now, 3600)},
            {"brawler": "colt", "trophy_delta": 99,
             "started": _stamp(self.now, 40 * 86400)},
        ]
        self.assertEqual(
            [row["brawler"] for row in
             history_week.trophy_brawler_rows(rows, now=self.now, days=7)],
            ["bull"])
        self.assertEqual(
            [row["brawler"] for row in
             history_week.trophy_brawler_rows(rows, now=self.now, days=60)],
            ["colt", "bull"])

    def test_limit_and_empty(self):
        rows = [{"brawler": unit.id, "trophy_delta": index + 1,
                 "started": _stamp(self.now, 60)}
                for index, unit in enumerate(ROSTER[:8])]
        self.assertEqual(len(history_week.trophy_brawler_rows(
            rows, now=self.now, limit=3)), 3)
        self.assertEqual(history_week.trophy_brawler_rows([], now=self.now),
                         [])
        self.assertEqual(history_week.trophy_brawler_rows(None, now=self.now),
                         [])

    def test_unknown_brawler_gets_a_title_name(self):
        rows = [{"brawler": "mystery_fighter", "trophy_delta": 5,
                 "started": _stamp(self.now, 60)}]
        self.assertEqual(
            history_week.trophy_brawler_rows(rows, now=self.now),
            [{"brawler": "mystery_fighter", "trophies": 5, "matches": 1,
              "name": "Mystery Fighter"}])

    def test_week_trophy_brawler_rows_reads_the_ledger(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "farm-matches.jsonl")
        with open(path, "w", encoding="utf-8") as handle:
            for row in (
                    {"brawler": "bull", "trophy_delta": 6,
                     "started": _stamp(self.now, 120)},
                    {"brawler": "piper", "trophy_delta": -9,
                     "started": _stamp(self.now, 240)}):
                handle.write(json.dumps(row) + "\n")
            handle.write("not json\n")
        rows = history_week.week_trophy_brawler_rows(now=self.now, path=path)
        self.assertEqual([(row["brawler"], row["trophies"]) for row in rows],
                         [("piper", -9), ("bull", 6)])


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

    def _stats(self, trophies):
        path = os.path.join(self.tmp.name, "farm-stats.json")
        _write(path, {"brawler_trophies_map": trophies})
        return path

    def _log(self, app):
        return app.pages["logs"].text.get("1.0", "end-1c")

    def test_ladder_button_builds_the_plan(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        self.assertEqual(page.ladder_btn.text, "ladder")
        path = self._stats({"bull": 250, "piper": 0, "carl": 950,
                            "shelly": 1000})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.ladder_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": "piper", "target": 100},
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 1000},
        ])
        self.assertIn("ladder plan built", self._log(app))
        self.assertIn("3 brawlers", self._log(app))
        self.assertIn("Piper 100", page.note.cget("text"))

    def test_ladder_button_in_spanish(self):
        app = self._app(language="es")
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        self.assertEqual(page.ladder_btn.text, "escalera")
        path = self._stats({"bull": 250, "piper": 0})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.ladder_btn.invoke()
        self.assertIn("plan escalera armado", self._log(app))
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": "piper", "target": 100},
            {"brawler": "bull", "target": 500},
        ])

    def test_ladder_button_when_every_brawler_is_done(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        app.settings["farm_plan"] = [{"brawler": "bull", "target": 500}]
        path = self._stats({"bull": 1000, "piper": 1200})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.ladder_btn.invoke()
        self.assertEqual(app.settings["farm_plan"],
                         [{"brawler": "bull", "target": 500}])
        self.assertIn("every brawler is at 1000 or more", self._log(app))

    def test_ladder_button_with_only_unknown_names_says_no_trophies(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        path = self._stats({"nobody": 5})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.ladder_btn.invoke()
        self.assertIn("no trophies read yet", self._log(app))

    def test_push_all_with_only_unknown_names_says_no_trophies(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        path = self._stats({"nobody": 5})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.push_btn.invoke()
        self.assertIn("no trophies read yet", self._log(app))
        self.assertNotIn("every brawler is at", self._log(app))

    def test_ladder_button_fits_the_goal_row_at_the_floor(self):
        for language in ("en", "es", "pt"):
            app = self._app(language=language)
            app.minsize(1, 1)
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            app.show_page("brawlers")
            for _ in range(6):
                app.update_idletasks()
                app.update()
            page = app.pages["brawlers"]
            self.assertTrue(page.ladder_btn.winfo_ismapped(), language)
            self.assertTrue(page.push_btn.winfo_ismapped(), language)
            self.assertTrue(page.clear_btn.winfo_ismapped(), language)
            self.assertLessEqual(page.goal_row.winfo_reqwidth(),
                                 page.hero.body.winfo_width(), language)
            left = page.goal_row.winfo_rootx()
            right = left + page.goal_row.winfo_width()
            body_left = page.hero.body.winfo_rootx()
            body_right = body_left + page.hero.body.winfo_width()
            self.assertGreaterEqual(left, body_left - 1, language)
            self.assertLessEqual(right, body_right + 1, language)

    def test_drawdown_chart_draws_points_and_labels(self):
        from vanta.ui.pages.history_charts import TrophyDrawdownChart
        app = self._app()
        app.show_page("history")
        app.update()
        app.pages["history"].jobs.stop()
        chart = TrophyDrawdownChart(app, app)
        self.addCleanup(chart.destroy)
        chart.place(x=0, y=0, width=520, height=chart.H)
        app.update()
        chart.set_data({
            "points": [
                {"label": "12-01", "known": True, "cumulative": 10,
                 "drawdown": 0},
                {"label": "12-02", "known": False, "cumulative": None,
                 "drawdown": None},
                {"label": "12-03", "known": True, "cumulative": 4,
                 "drawdown": -6},
            ],
            "peak": 10, "max_drawdown": -6, "known_days": 2,
        })
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("12-01", texts)
        self.assertIn("12-03", texts)
        self.assertIn("peak +10", texts)
        self.assertIn("max -6", texts)
        kinds = [chart.type(item) for item in chart.find_all()]
        self.assertIn("oval", kinds)
        self.assertIn("line", kinds)
        chart.set_data({})
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("No trophy changes in the farm ledger.", texts)

    def test_trend_card_table_toggles(self):
        app = self._app()
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        card = page.trend_card
        card.set_data({
            "rows": [
                {"weekday": "Mon", "label": "12-01", "matches": 4,
                 "wins": 3, "rate": 0.75},
                {"weekday": "Tue", "label": "12-02", "matches": 0,
                 "wins": 0, "rate": None},
            ],
            "this_week": {"rate": 0.75, "matches": 4},
            "last_week": {"rate": 0.5, "matches": 4},
        })
        card._show_table()
        app.update()
        self.assertTrue(card._table_on)
        self.assertEqual(card.table_button.text, "hide")
        self.assertEqual(card.table.winfo_manager(), "pack")
        labels = [child.cget("text") for child in card.table.winfo_children()
                  if isinstance(child, tk.Label)]
        self.assertIn("Mon 12-01", labels)
        self.assertIn("75%", labels)
        self.assertIn("—", labels)
        card._hide_table()
        app.update()
        self.assertFalse(card._table_on)
        self.assertEqual(card.table_button.text, "table")
        self.assertEqual(card.table.winfo_manager(), "")
        card.set_data({"rows": [], "this_week": {}, "last_week": {}})
        card._show_table()
        app.update()
        labels = [child.cget("text") for child in card.table.winfo_children()
                  if isinstance(child, tk.Label)]
        self.assertIn("No decided matches in the last 14 days.", labels)

    def test_history_trophy_brawler_card_draws_bars(self):
        app = self._app()
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        card = page.trophy_brawler_card
        chart = card.chart
        chart.place(x=0, y=0, width=520, height=chart.H)
        app.update()
        card.set_rows([
            {"brawler": "bull", "name": "Bull", "trophies": 12,
             "matches": 4},
            {"brawler": "piper", "name": "Piper", "trophies": -8,
             "matches": 2},
        ])
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("Bull", texts)
        self.assertIn("Piper", texts)
        self.assertIn("+12 \u00b7 4 matches", texts)
        self.assertIn("-8 \u00b7 2 matches", texts)
        colours = [chart.itemcget(item, "fill") for item in chart.find_all()
                   if chart.type(item) == "rectangle"]
        self.assertIn(theme.ACCENT, colours)
        self.assertIn(theme.BAD, colours)
        self.assertEqual(card.sub.cget("text"),
                         "net trophies \u00b7 last 7 days \u00b7 top Bull +12")

    def test_history_trophy_brawler_card_empty(self):
        app = self._app()
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        card = page.trophy_brawler_card
        chart = card.chart
        chart.place(x=0, y=0, width=520, height=chart.H)
        app.update()
        card.set_rows([])
        chart._draw()
        texts = [chart.itemcget(item, "text") for item in chart.find_all()
                 if chart.type(item) == "text"]
        self.assertIn("No trophy rows in the last 7 days.", texts)
        self.assertEqual(card.sub.cget("text"),
                         "net trophies \u00b7 last 7 days")

    def test_history_page_packs_the_trophy_brawler_card(self):
        app = self._app()
        app.show_page("history")
        app.update()
        page = app.pages["history"]
        page.jobs.stop()
        page.reload()
        app.update()
        self.assertEqual(page.trophy_brawler_card.winfo_manager(), "pack")
        self.assertEqual(page.trophy_brawler_card.chart.rows, [])


if __name__ == "__main__":
    unittest.main()
