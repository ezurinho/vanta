"""0.9.14: plan progress, push all target and capture profiles.

* The Brawlers page note shows how many plan rows the last grid read got
  done and which brawler is next.
* `vanta plan --push-all --target N` builds the plan under a chosen target.
* Settings (advanced) has a capture profile row: balanced, low-end, quality
  or high-ips; the live route passes the stream flags for the choice.
"""
from __future__ import annotations

import contextlib
import gc
import io
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import farmplan, performance, plan_cli
from vanta.core.brawlers import ROSTER
from vanta.core.resources import load_settings, save_settings
from vanta.ui import ui_live


class PlanProgressTest(unittest.TestCase):
    def test_empty_plan_has_no_progress(self):
        self.assertEqual(farmplan.plan_progress([], {}),
                         {"done": 0, "total": 0, "next": None})
        self.assertEqual(farmplan.plan_progress(None, {"bull": 500}),
                         {"done": 0, "total": 0, "next": None})

    def test_trophy_rows_count_done_and_name_the_next(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 1000}]
        self.assertEqual(
            farmplan.plan_progress(plan, {"bull": 500, "piper": 200}),
            {"done": 1, "total": 2, "next": "piper"})
        self.assertEqual(
            farmplan.plan_progress(plan, {"bull": 500, "piper": 1000}),
            {"done": 2, "total": 2, "next": None})
        self.assertEqual(
            farmplan.plan_progress(plan, {}),
            {"done": 0, "total": 2, "next": "bull"})

    def test_streak_wins_and_matches_rows_use_their_own_counts(self):
        plan = [
            {"brawler": "bull", "target": 500},
            {"brawler": "carl", "target": 10, "kind": "wins"},
            {"brawler": "shelly", "target": 3, "kind": "streak"},
            {"brawler": "piper", "target": 25, "kind": "matches"},
        ]
        self.assertEqual(
            farmplan.plan_progress(plan, {"bull": 500}, streaks={"shelly": 3},
                                   wins={"carl": 10}, matches={"piper": 25}),
            {"done": 4, "total": 4, "next": None})
        self.assertEqual(
            farmplan.plan_progress(plan, {"bull": 500}),
            {"done": 1, "total": 4, "next": "carl"})

    def test_next_matches_next_brawler(self):
        plan = [{"brawler": "bull", "target": 500},
                {"brawler": "piper", "target": 1000}]
        for trophies in ({"bull": 500, "piper": 200},
                         {"bull": 500, "piper": 1000}, {}):
            progress = farmplan.plan_progress(plan, trophies)
            self.assertEqual(progress["next"],
                             farmplan.next_brawler(plan, trophies))


class PushAllTargetCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "settings.json")
        self.env = mock.patch.dict(os.environ, {"VANTA_CONFIG": self.config})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _stats(self, trophies):
        path = os.path.join(self.tmp.name, "farm-stats.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"brawler_trophies_map": trophies}, handle)
        return path

    def _run(self, argv, paths):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(plan_cli, "stats_paths", return_value=paths), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = plan_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_push_all_target_500_takes_only_brawlers_under_it(self):
        path = self._stats({"bull": 500, "piper": 200, "carl": 1000,
                            "shelly": 0})
        code, out, err = self._run(["--push-all", "--target", "500"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "farm plan: shelly 500, piper 500")
        self.assertEqual(load_settings()["farm_plan"], [
            {"brawler": "shelly", "target": 500},
            {"brawler": "piper", "target": 500},
        ])

    def test_push_all_target_250(self):
        path = self._stats({"piper": 200, "shelly": 0, "bull": 300})
        code, out, err = self._run(["--push-all", "--target", "250"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "farm plan: shelly 250, piper 250")

    def test_push_all_target_1000_is_the_default(self):
        path = self._stats({"bull": 500, "piper": 200})
        code, out, err = self._run(["--push-all", "--target", "1000"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "farm plan: piper 1000, bull 1000")

    def test_bad_target_is_refused(self):
        self.assertEqual(self._run(["--set", "bull=500"], [])[0], 0)
        for bad in ("0", "333"):
            code, _out, err = self._run(
                ["--push-all", "--target", bad], [])
            self.assertEqual(code, 2)
            self.assertIn("bad target: %s (choose 100, 250, 500, 750, 1000)"
                          % bad, err)
        self.assertEqual(load_settings()["farm_plan"],
                         [{"brawler": "bull", "target": 500}])

    def test_target_needs_push_all(self):
        for argv in (["--target", "500"], ["--target", "500", "--clear"]):
            code, _out, err = self._run(argv, [])
            self.assertEqual(code, 2)
            self.assertIn("choose --target with --push-all", err)

    def test_push_all_target_when_every_brawler_is_done(self):
        path = self._stats({"bull": 500, "piper": 700})
        code, _out, err = self._run(["--push-all", "--target", "500"], [path])
        self.assertEqual(code, 1)
        self.assertIn("every brawler is at 500 or more", err)
        code, out, err = self._run(["--push-all", "--target", "1000"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "farm plan: bull 1000, piper 1000")

    def test_push_all_with_only_unknown_names_says_no_trophies(self):
        path = self._stats({"nobody": 100})
        code, _out, err = self._run(["--push-all"], [path])
        self.assertEqual(code, 1)
        self.assertIn("no trophies read yet", err)

    def test_push_all_target_reports_left_out(self):
        path = self._stats({unit.id: 100 for unit in ROSTER[:14]})
        code, out, err = self._run(["--push-all", "--target", "500"], [path])
        self.assertEqual(code, 0, err)
        self.assertIn("2 known brawlers left out", out)
        self.assertEqual(len(load_settings()["farm_plan"]), 12)


class PerformanceTest(unittest.TestCase):
    def test_profiles_and_capture_args(self):
        self.assertEqual(performance.PROFILES,
                         ("balanced", "low-end", "quality", "high-ips"))
        self.assertEqual(performance.capture_args("balanced"), [])
        self.assertEqual(performance.capture_args("low-end"),
                         ["--max-size", "480", "--max-fps", "30",
                          "--bit-rate", "2M"])
        self.assertEqual(performance.capture_args("quality"),
                         ["--max-size", "1080", "--max-fps", "60",
                          "--bit-rate", "8M"])
        self.assertEqual(performance.capture_args("high-ips"),
                         ["--max-size", "720", "--max-fps", "90",
                          "--bit-rate", "6M"])

    def test_normalise_and_cycle(self):
        self.assertEqual(performance.normalise_profile("LOW-END"), "low-end")
        for value in ("nope", None, "", "turbo"):
            self.assertEqual(performance.normalise_profile(value), "balanced")
        self.assertEqual(performance.next_profile("balanced"), "low-end")
        self.assertEqual(performance.next_profile("low-end"), "quality")
        self.assertEqual(performance.next_profile("quality"), "high-ips")
        self.assertEqual(performance.next_profile("high-ips"), "balanced")
        self.assertEqual(performance.next_profile("nope"), "low-end")

    def test_settings_round_trip(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = os.path.join(tmp.name, "settings.json")
        with mock.patch.dict(os.environ, {"VANTA_CONFIG": config}):
            self.assertEqual(load_settings()["performance"], "balanced")
            settings = load_settings()
            settings["performance"] = "low-end"
            self.assertTrue(save_settings(settings))
            self.assertEqual(load_settings()["performance"], "low-end")
            settings["performance"] = "turbo"
            self.assertTrue(save_settings(settings))
            self.assertEqual(load_settings()["performance"], "balanced")

    def _fake_app(self, settings=None):
        app = SimpleNamespace(
            _persist=True, mode_id="brawl_ball", session=0, paused=False,
            goals=0, trail=[], snaps=[], view={}, runner=None,
            playstyle_file=os.path.join("playstyles", "universal.pyla"),
            pick=SimpleNamespace(id="shelly", name="Shelly"),
            _pause_event=None, _stop_event=None,
            settings=settings or {})
        app.t = lambda key, **fmt: key
        app._log = lambda *a, **k: None
        app._log_text = lambda *a, **k: None
        app._status = lambda *a, **k: None
        app._sync_home = lambda: None
        app._live_ui = lambda live: None
        app.session_card = SimpleNamespace(
            set_goals=lambda n: None, set_clock=lambda *a: None,
            set_state=lambda *a: None, set_badge=lambda *a: None,
            set_stopping=lambda: None, set_pending_next=lambda n: None)
        app.situation_card = SimpleNamespace(set_idle=lambda: None)
        app.live_card = SimpleNamespace(set_live=lambda live: None)
        app.jobs = SimpleNamespace(after=lambda *a: 1, after_cancel=lambda j: None)
        return app

    def test_live_command_adds_the_profile_flags(self):
        command = ui_live.live_command(self._fake_app())
        self.assertNotIn("--max-size", command)
        self.assertNotIn("--max-fps", command)
        self.assertNotIn("--bit-rate", command)
        command = ui_live.live_command(
            self._fake_app({"performance": "low-end"}))
        self.assertEqual(command[command.index("--max-size") + 1], "480")
        self.assertEqual(command[command.index("--max-fps") + 1], "30")
        self.assertEqual(command[command.index("--bit-rate") + 1], "2M")
        command = ui_live.live_command(
            self._fake_app({"performance": "quality"}))
        self.assertEqual(command[command.index("--max-size") + 1], "1080")
        self.assertEqual(command[command.index("--bit-rate") + 1], "8M")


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
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"brawler_trophies_map": trophies}, handle)
        return path

    def test_settings_performance_row_cycles_and_saves(self):
        app = self._app()
        page = app.pages["settings"]
        self.assertEqual(page.performance_button.text, "balanced")
        page.performance_button.invoke()
        self.assertEqual(app.settings["performance"], "low-end")
        self.assertEqual(page.performance_button.text, "low-end")
        page.performance_button.invoke()
        self.assertEqual(app.settings["performance"], "quality")
        self.assertEqual(page.performance_button.text, "quality")
        page.performance_button.invoke()
        self.assertEqual(app.settings["performance"], "high-ips")
        self.assertEqual(page.performance_button.text, "high-ips")
        page.performance_button.invoke()
        self.assertEqual(app.settings["performance"], "balanced")
        self.assertEqual(page.performance_button.text, "balanced")
        self.assertIn(page.performance_row, page._all_rows)
        self.assertNotIn(page.performance_row, page._simple_rows)

    def test_settings_performance_row_in_spanish(self):
        app = self._app(language="es")
        page = app.pages["settings"]
        self.assertEqual(page.performance_button.text, "equilibrado")
        page.performance_button.invoke()
        self.assertEqual(page.performance_button.text, "bajo consumo")
        page.performance_button.invoke()
        self.assertEqual(page.performance_button.text, "calidad")
        page.performance_button.invoke()
        self.assertEqual(page.performance_button.text, "m\u00e1s fps")

    def test_brawlers_note_shows_plan_progress(self):
        app = self._app()
        app.settings["farm_plan"] = [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 1000},
        ]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        path = self._stats({"bull": 500, "piper": 200})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("Bull 500", text)
        self.assertIn("Piper 1000", text)
        self.assertIn("1 of 2 done", text)
        self.assertIn("next: Piper", text)
        path = self._stats({"bull": 500, "piper": 1000})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("2 of 2 done", text)
        self.assertNotIn("next:", text)
        missing = os.path.join(self.tmp.name, "missing.json")
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[missing]):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("farm plan:", text)
        self.assertNotIn("done", text)

    def test_brawlers_note_progress_in_spanish(self):
        app = self._app(language="es")
        app.settings["farm_plan"] = [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 1000},
        ]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        path = self._stats({"bull": 500, "piper": 200})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.refresh_hero()
        text = page.note.cget("text")
        self.assertIn("1 de 2 hechos", text)
        self.assertIn("siguiente: Piper", text)

    def test_brawlers_note_progress_fits_the_floor(self):
        root = tk.Tk()
        root.withdraw()
        old = float(root.tk.call("tk", "scaling"))
        self.addCleanup(root.destroy)
        self.addCleanup(root.tk.call, "tk", "scaling", old)
        root.tk.call("tk", "scaling", 1.333)
        app = self._app()
        app.minsize(1, 1)
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("1120x700+-16000+-16000")
        app.deiconify()
        app.update()
        app.settings["farm_plan"] = [
            {"brawler": "bull", "target": 500},
            {"brawler": "piper", "target": 1000},
        ]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        path = self._stats({"bull": 500, "piper": 200})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.refresh_hero()
        for _ in range(6):
            app.update_idletasks()
            app.update()
        self.assertIn("1 of 2 done", page.note.cget("text"))
        self.assertLessEqual(page.note.winfo_reqwidth(),
                             page.note.winfo_width() + 2)
        self.assertGreaterEqual(page.roster_view.winfo_height(), 298)
        card = page.cards[24]
        self.assertLessEqual(card.winfo_y() + card.winfo_height(),
                             page.roster_view.winfo_height() + 1)


if __name__ == "__main__":
    unittest.main()
