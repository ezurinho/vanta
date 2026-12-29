"""0.9.19: plan progress for wins, matches and streak rows.

* `farmplan.plan_counts` and `plan_row_progress` read the farm ledger with
  the same rules full auto uses.
* `vanta plan --progress` and `vanta brief` judge wins, matches and streak
  rows from the ledger instead of counting them as not done.
* `vanta plan --progress --json` and `vanta brief --json` carry per-row
  progress.
* The Brawlers page note shows the same progress for every row kind.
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
from types import SimpleNamespace
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import brief, farmplan, history, history_week, plan_cli


def _now():
    return time.mktime((2026, 12, 29, 12, 0, 0, 0, 0, -1))


def _results(brawler, result, count):
    return [{"brawler": brawler, "result": result} for _ in range(count)]


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def _mixed_rows():
    return (_results("carl", "victory", 10)
            + _results("shelly", "victory", 20)
            + _results("shelly", "defeat", 5)
            + _results("piper", "victory", 2)
            + _results("piper", "defeat", 1)
            + _results("piper", "victory", 2)
            + _results("piper", "draw", 1)
            + _results("nita", "victory", 9))


class PlanCountsTest(unittest.TestCase):
    def test_plan_counts_reads_wins_matches_and_streaks(self):
        plan = farmplan.parse_plan_text(
            "carl=wins10,shelly=matches25,piper=w3,bull=500")
        counts = farmplan.plan_counts(plan, _mixed_rows())
        self.assertEqual(counts, {
            "streaks": {"carl": 10, "shelly": 0, "piper": 2, "bull": 0},
            "wins": {"carl": 10, "shelly": 20, "piper": 4, "bull": 0},
            "matches": {"carl": 10, "shelly": 25, "piper": 6, "bull": 0},
        })

    def test_plan_counts_accepts_ledger_objects_and_damaged_rows(self):
        rows = [
            SimpleNamespace(brawler="carl", result="victory"),
            SimpleNamespace(brawler="carl", result="win"),
            SimpleNamespace(brawler="carl", result="loss"),
            SimpleNamespace(brawler="carl", result="draw"),
            SimpleNamespace(brawler="carl", result="?"),
            SimpleNamespace(brawler="piper", result="victory"),
            {"brawler": "carl", "result": "defeat"},
            {"brawler": "", "result": "victory"},
            {"brawler": "carl", "result": None},
            "junk",
            None,
        ]
        counts = farmplan.plan_counts(
            [{"brawler": "carl", "target": 5, "kind": "wins"}], rows)
        self.assertEqual(counts["streaks"], {"carl": 0})
        self.assertEqual(counts["wins"], {"carl": 2})
        self.assertEqual(counts["matches"], {"carl": 5})

    def test_plan_needs_trophies_and_ledger(self):
        trophy = [{"brawler": "bull", "target": 500}]
        self.assertTrue(farmplan.plan_needs_trophies(trophy))
        self.assertFalse(farmplan.plan_needs_ledger(trophy))
        for kind, target in (("streak", 3), ("wins", 10), ("matches", 25)):
            plan = [{"brawler": "carl", "target": target, "kind": kind}]
            self.assertFalse(farmplan.plan_needs_trophies(plan), kind)
            self.assertTrue(farmplan.plan_needs_ledger(plan), kind)
        mixed = [{"brawler": "bull", "target": 500},
                 {"brawler": "carl", "target": 10, "kind": "wins"}]
        self.assertTrue(farmplan.plan_needs_trophies(mixed))
        self.assertTrue(farmplan.plan_needs_ledger(mixed))
        for empty in ([], None, "bad", [{"brawler": "", "target": 500}]):
            self.assertFalse(farmplan.plan_needs_trophies(empty))
            self.assertFalse(farmplan.plan_needs_ledger(empty))

    def test_plan_row_progress_reports_have_and_done(self):
        plan = [
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "shelly", "target": 25, "kind": "matches"},
            {"brawler": "piper", "target": 3, "kind": "streak"},
            {"brawler": "bull", "target": 500},
        ]
        counts = farmplan.plan_counts(plan, _mixed_rows())
        rows = farmplan.plan_row_progress(plan, {"bull": 500}, **counts)
        self.assertEqual(rows, [
            {"brawler": "carl", "kind": "wins", "target": 10,
             "have": 10, "done": True},
            {"brawler": "shelly", "kind": "matches", "target": 25,
             "have": 25, "done": True},
            {"brawler": "piper", "kind": "streak", "target": 3,
             "have": 2, "done": False},
            {"brawler": "bull", "kind": "trophies", "target": 500,
             "have": 500, "done": True},
        ])
        rows = farmplan.plan_row_progress(plan, {}, **counts)
        self.assertEqual(rows[3], {
            "brawler": "bull", "kind": "trophies", "target": 500,
            "have": None, "done": False,
        })


class FarmLedgerRowsTest(unittest.TestCase):
    def test_farm_ledger_rows_reads_jsonl_and_skips_bad_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "farm-matches.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"brawler": "carl",
                                         "result": "victory"}) + "\n")
                handle.write("\n")
                handle.write("{not json\n")
                handle.write(json.dumps([1, 2]) + "\n")
                handle.write(json.dumps(5) + "\n")
                handle.write(json.dumps({"brawler": "piper",
                                         "result": "defeat"}) + "\n")
            rows = history_week.farm_ledger_rows(path)
        self.assertEqual(rows, [
            {"brawler": "carl", "result": "victory"},
            {"brawler": "piper", "result": "defeat"},
        ])

    def test_farm_ledger_rows_missing_file_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                history_week.farm_ledger_rows(os.path.join(tmp, "none.jsonl")),
                [])

    def test_farm_ledger_rows_uses_the_ledger_path(self):
        rows = [{"brawler": "carl", "result": "victory"}]
        with mock.patch("vanta.core.history_week._trophy_ledger_path",
                        return_value="ledger.jsonl") as path, \
                mock.patch("vanta.core.history_week._read_trophy_ledger",
                           return_value=rows) as read:
            self.assertEqual(history_week.farm_ledger_rows(), rows)
        path.assert_called_once_with()
        read.assert_called_once_with("ledger.jsonl")
        self.assertIs(history.farm_ledger_rows, history_week.farm_ledger_rows)


class PlanProgressCliTest(unittest.TestCase):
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

    def _run(self, argv, paths=(), rows=()):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(plan_cli, "stats_paths",
                               return_value=list(paths)), \
                mock.patch.object(plan_cli, "farm_ledger_rows",
                                  return_value=list(rows)), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = plan_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_progress_reads_wins_matches_and_streaks_without_a_grid(self):
        self.assertEqual(
            self._run(["--set", "carl=wins10,shelly=matches25,piper=w3"])[0],
            0)
        rows = (_results("carl", "victory", 10)
                + _results("shelly", "victory", 20)
                + _results("shelly", "defeat", 5)
                + _results("piper", "victory", 2)
                + _results("piper", "defeat", 1)
                + _results("piper", "victory", 1))
        code, out, err = self._run(["--progress"], rows=rows)
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "plan progress: 2 of 3 done, next: Piper")
        rows += _results("piper", "victory", 2)
        code, out, err = self._run(["--progress"], rows=rows)
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "plan progress: 3 of 3 done")

    def test_progress_mixed_plan_counts_every_kind(self):
        self.assertEqual(self._run(["--set", "bull=500,carl=wins10"])[0], 0)
        path = self._stats({"bull": 500})
        code, out, err = self._run(
            ["--progress"], [path], rows=_results("carl", "victory", 10))
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "plan progress: 2 of 2 done")

    def test_progress_trophy_row_still_needs_the_grid(self):
        self.assertEqual(self._run(["--set", "bull=500,carl=wins10"])[0], 0)
        code, out, err = self._run(
            ["--progress"], [], rows=_results("carl", "victory", 10))
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("plan progress: no trophies read yet", err)

    def test_progress_unknown_grid_names_do_not_count_as_a_read(self):
        self.assertEqual(self._run(["--set", "bull=500"])[0], 0)
        path = self._stats({"nobody": 5})
        code, out, err = self._run(["--progress"], [path])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("plan progress: no trophies read yet", err)

    def test_progress_without_ledger_rows_reads_zero(self):
        self.assertEqual(self._run(["--set", "carl=wins5"])[0], 0)
        code, out, err = self._run(["--progress"], rows=[])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "plan progress: 0 of 1 done, next: Carl")

    def test_progress_json_prints_rows(self):
        self.assertEqual(self._run(["--set", "carl=wins10,piper=w3"])[0], 0)
        rows = (_results("carl", "victory", 10)
                + _results("piper", "victory", 1))
        code, out, err = self._run(["--progress", "--json"], rows=rows)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), {
            "done": 1,
            "total": 2,
            "next": "piper",
            "rows": [
                {"brawler": "carl", "kind": "wins", "target": 10,
                 "have": 10, "done": True},
                {"brawler": "piper", "kind": "streak", "target": 3,
                 "have": 1, "done": False},
            ],
        })

    def test_progress_json_empty_plan(self):
        code, out, err = self._run(["--progress", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), {
            "done": 0, "total": 0, "next": None, "rows": []})

    def test_json_needs_progress(self):
        code, _out, err = self._run(["--json"])
        self.assertEqual(code, 2)
        self.assertIn("choose --json with --progress", err)
        code, _out, err = self._run(["--json", "--clear"])
        self.assertEqual(code, 2)
        self.assertIn("choose --json with --progress", err)

    def test_progress_json_without_trophies_fails(self):
        self.assertEqual(self._run(["--set", "bull=500"])[0], 0)
        code, out, err = self._run(["--progress", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("plan progress: no trophies read yet", err)


class BriefPlanTest(unittest.TestCase):
    def test_build_brief_reads_ledger_counts_for_the_plan(self):
        now = _now()
        plan = farmplan.parse_plan_text("carl=wins10,shelly=matches25,piper=w3")
        data = brief.build_brief(
            [], [], settings={"trophy_goal": 0, "farm_plan": plan},
            grid={}, now=now, rows=_mixed_rows())
        self.assertEqual(data["plan"], {
            "done": 2, "total": 3, "next": "piper", "known": True})
        self.assertEqual(data["plan_rows"], [
            {"brawler": "carl", "kind": "wins", "target": 10,
             "have": 10, "done": True},
            {"brawler": "shelly", "kind": "matches", "target": 25,
             "have": 25, "done": True},
            {"brawler": "piper", "kind": "streak", "target": 3,
             "have": 2, "done": False},
        ])
        text = brief.format_brief(data)
        self.assertIn("plan progress: 2 of 3 done, next: Piper", text)
        self.assertNotIn("no trophies read yet", text)

    def test_build_brief_reads_the_saved_ledger_when_rows_is_none(self):
        now = _now()
        plan = [{"brawler": "carl", "target": 5, "kind": "wins"}]
        rows = _results("carl", "victory", 5)
        with mock.patch("vanta.core.brief.farm_ledger_rows",
                        return_value=rows) as read:
            data = brief.build_brief(
                [], [], settings={"trophy_goal": 0, "farm_plan": plan},
                grid={}, now=now)
        read.assert_called_once_with()
        self.assertEqual(data["plan"], {
            "done": 1, "total": 1, "next": None, "known": True})

    def test_build_brief_mixed_plan_needs_the_grid(self):
        now = _now()
        plan = farmplan.parse_plan_text("bull=500,carl=wins10")
        rows = _results("carl", "victory", 10)
        data = brief.build_brief(
            [], [], settings={"trophy_goal": 0, "farm_plan": plan},
            grid={}, now=now, rows=rows)
        self.assertEqual(data["plan"], {
            "done": 1, "total": 2, "next": "bull", "known": False})
        text = brief.format_brief(data)
        self.assertIn("plan progress: 1 of 2 done, next: Bull", text)
        self.assertNotIn("no trophies read yet", text)
        data = brief.build_brief(
            [], [], settings={"trophy_goal": 0, "farm_plan": plan},
            grid={"bull": 500}, now=now, rows=rows)
        self.assertEqual(data["plan"], {
            "done": 2, "total": 2, "next": None, "known": True})

    def test_build_brief_empty_plan_has_no_rows(self):
        now = _now()
        data = brief.build_brief(
            [], [], settings={"trophy_goal": 0, "farm_plan": []},
            grid={}, now=now)
        self.assertEqual(data["plan_rows"], [])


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

    def test_brawlers_note_reads_ledger_for_wins_and_streaks(self):
        app = self._app()
        app.settings["farm_plan"] = [
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "piper", "target": 3, "kind": "streak"},
        ]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        rows = (_results("carl", "victory", 10)
                + _results("piper", "victory", 2))
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[]), \
                mock.patch("vanta.ui.pages.brawlers.farm_ledger_rows",
                           return_value=rows):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("Carl wins 10", text)
        self.assertIn("1 of 2 done", text)
        self.assertIn("next: Piper", text)
        rows.append({"brawler": "piper", "result": "victory"})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[]), \
                mock.patch("vanta.ui.pages.brawlers.farm_ledger_rows",
                           return_value=rows):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("2 of 2 done", text)
        self.assertNotIn("next:", text)

    def test_brawlers_note_mixed_plan_needs_the_grid(self):
        app = self._app()
        app.settings["farm_plan"] = [
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 10, "kind": "wins"},
        ]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        rows = _results("carl", "victory", 10)
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[]), \
                mock.patch("vanta.ui.pages.brawlers.farm_ledger_rows",
                           return_value=rows):
            page.refresh_hero()
        self.assertNotIn("done", page.note.cget("text"))
        path = self._stats({"bull": 500})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]), \
                mock.patch("vanta.ui.pages.brawlers.farm_ledger_rows",
                           return_value=rows):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("2 of 2 done", text)
        self.assertNotIn("next:", text)

    def test_brawlers_note_ledger_progress_in_spanish(self):
        app = self._app(language="es")
        app.settings["farm_plan"] = [
            {"brawler": "carl", "target": 10, "kind": "wins"}]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        rows = _results("carl", "victory", 4)
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[]), \
                mock.patch("vanta.ui.pages.brawlers.farm_ledger_rows",
                           return_value=rows):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("0 de 1 hechos", text)
        self.assertIn("siguiente: Carl", text)


if __name__ == "__main__":
    unittest.main()
