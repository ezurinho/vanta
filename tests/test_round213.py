"""0.9.12: farm data in the app folder, OCR in the exe, and push all.

* A frozen exe keeps its ledger, stats, overlay and OCR crops in the app
  data folder instead of the temp folder that is deleted on exit.
* The build bundles the Windows OCR script and Pillow, and the overlay and
  cup watch helpers run through the exe's own entry flags.
* The Brawlers page has a "push all" button: it builds a plan for every
  known brawler under 1000 trophies from the last grid read.
"""
from __future__ import annotations

import contextlib
import gc
import importlib.util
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

from vanta.core import cupwatch, farmplan, farmstats, overlay, resources
from vanta.core.brawlers import ROSTER
from vanta.core.farm import FarmCycle

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load_run_gui():
    path = os.path.join(ROOT, "run_gui.py")
    spec = importlib.util.spec_from_file_location("vanta_run_gui_round213", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_source(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def make_cycle(**kwargs):
    actions = SimpleNamespace(choose_brawler=lambda *a, **k: True)
    return FarmCycle(actions, brawlers=("bull",), clock=lambda: 0.0, **kwargs)


class FrozenDataRootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.appdata = os.path.join(self.tmp.name, "local")
        os.makedirs(self.appdata, exist_ok=True)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.appdata})
        self.env.start()
        self.addCleanup(self.env.stop)

    def frozen(self):
        mei = os.path.join(self.tmp.name, "mei")
        os.makedirs(mei, exist_ok=True)
        for patch in (
                mock.patch.object(resources.sys, "frozen", True, create=True),
                mock.patch.object(resources.sys, "_MEIPASS", mei, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        return mei

    def test_farm_root_is_the_checkout_in_dev(self):
        self.assertEqual(resources.farm_root(), resources.base_dir())

    def test_farm_root_is_app_data_when_frozen(self):
        mei = self.frozen()
        self.assertEqual(resources.farm_root(),
                         os.path.join(self.appdata, "Vanta"))
        self.assertEqual(resources.base_dir(), mei)

    def test_farm_cycle_keeps_data_in_app_data_when_frozen(self):
        self.frozen()
        auto = make_cycle()
        data = os.path.join(self.appdata, "Vanta")
        self.assertEqual(auto.data_root, data)
        self.assertEqual(auto.ledger.jsonl_path,
                         os.path.join(data, "logs", "farm-matches.jsonl"))
        self.assertEqual(auto.stats.path,
                         os.path.join(data, "logs", "farm-stats.json"))
        self.assertTrue(os.path.isfile(auto.stats.path))
        self.assertEqual(auto.ocr.folder,
                         os.path.join(data, "captures", "ocr"))
        self.assertEqual(auto.ocr.script,
                         os.path.join(auto.root, "scripts", "ocr_windows.ps1"))
        self.assertTrue(os.path.isfile(auto.ocr.script))
        self.assertEqual(auto.pick_capture_dir,
                         os.path.join(data, "captures", "pick"))

    def test_explicit_root_keeps_data_beside_it(self):
        root = os.path.join(self.tmp.name, "work")
        os.makedirs(root, exist_ok=True)
        auto = make_cycle(root=root)
        self.assertEqual(auto.root, root)
        self.assertEqual(auto.data_root, root)
        self.assertEqual(auto.ledger.jsonl_path,
                         os.path.join(root, "logs", "farm-matches.jsonl"))
        self.assertEqual(auto.stats.path,
                         os.path.join(root, "logs", "farm-stats.json"))

    def test_explicit_data_root_wins(self):
        root = os.path.join(self.tmp.name, "work")
        data = os.path.join(self.tmp.name, "data")
        os.makedirs(root, exist_ok=True)
        os.makedirs(data, exist_ok=True)
        auto = make_cycle(root=root, data_root=data)
        self.assertEqual(auto.root, root)
        self.assertEqual(auto.data_root, data)
        self.assertEqual(auto.ledger.jsonl_path,
                         os.path.join(data, "logs", "farm-matches.jsonl"))
        self.assertEqual(auto.stats.path,
                         os.path.join(data, "logs", "farm-stats.json"))
        self.assertEqual(auto.ocr.script,
                         os.path.join(root, "scripts", "ocr_windows.ps1"))

    def test_the_live_route_hands_the_overlay_the_data_root(self):
        source = read_source("vanta", "core", "live.py")
        self.assertIn('getattr(full_auto, "data_root", None)', source)
        self.assertIn("spawn_overlay(", source)


class FrozenLaunchTest(unittest.TestCase):
    def test_overlay_command_dev_and_frozen(self):
        dev = overlay.overlay_command("C:/data", parent_pid=7, frozen=False,
                                      executable="python")
        self.assertEqual(dev[:3], ["python", "-m", "vanta.overlay"])
        self.assertEqual(dev[dev.index("--root") + 1], "C:/data")
        self.assertEqual(dev[dev.index("--stats") + 1],
                         os.path.join("C:/data", "logs", "farm-stats.json"))
        self.assertEqual(dev[dev.index("--parent-pid") + 1], "7")
        frozen = overlay.overlay_command("C:/data", parent_pid=7, frozen=True,
                                         executable="C:/VANTA.exe")
        self.assertEqual(frozen[:2], ["C:/VANTA.exe", "--overlay-run"])
        self.assertNotIn("-m", frozen)

    def test_spawn_overlay_uses_the_command(self):
        source = read_source("vanta", "core", "overlay.py")
        self.assertIn("command = overlay_command(root, parent_pid=parent_pid)",
                      source)

    def test_watch_command_dev_and_frozen(self):
        dev = cupwatch.watch_command("C:/repo", data_root="C:/repo", adb="adb",
                                     serial="S1", frozen=False,
                                     executable="python")
        self.assertEqual(dev[:3], ["python", "-m", "vanta.core.cupwatch"])
        self.assertNotIn("--data-root", dev)
        self.assertEqual(dev[dev.index("--serial") + 1], "S1")
        frozen = cupwatch.watch_command("C:/mei", data_root="C:/data",
                                        adb="C:/adb.exe", frozen=True,
                                        executable="C:/VANTA.exe")
        self.assertEqual(frozen[:2], ["C:/VANTA.exe", "--cupwatch-run"])
        self.assertEqual(frozen[frozen.index("--root") + 1], "C:/mei")
        self.assertEqual(frozen[frozen.index("--data-root") + 1], "C:/data")
        self.assertEqual(frozen[frozen.index("--adb") + 1], "C:/adb.exe")
        self.assertNotIn("--serial", frozen)

    def test_cupwatch_main_writes_under_the_data_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "mei")
            data = os.path.join(tmp, "data")
            os.makedirs(root)
            os.makedirs(data)
            calls = []

            def fake_read(root_arg, adb, serial, index, data_root=None):
                calls.append((root_arg, adb, serial, index, data_root))
                return {"index": index, "value": 1234}

            with mock.patch.object(cupwatch, "read_once", fake_read), \
                    mock.patch.object(cupwatch.time, "sleep"), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = cupwatch.main(["--root", root, "--data-root", data,
                                      "--adb", "adb"])
            self.assertEqual(code, 0)
            self.assertEqual([call[4] for call in calls], [data, data])
            path = os.path.join(data, "logs", "cupwatch.jsonl")
            with open(path, encoding="utf-8") as handle:
                row = json.loads(handle.readline())
            self.assertTrue(row["same"])
            self.assertEqual(row["after"], 1234)
            self.assertFalse(os.path.exists(os.path.join(root, "logs")))

    def test_cupwatch_main_reports_a_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            values = iter([{"index": 1, "value": 10},
                           {"index": 2, "value": 20}])
            with mock.patch.object(cupwatch, "read_once",
                                   lambda *a, **k: next(values)), \
                    mock.patch.object(cupwatch.time, "sleep"), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = cupwatch.main(["--root", tmp])
            self.assertEqual(code, 2)
            self.assertTrue(os.path.isfile(
                os.path.join(tmp, "logs", "cupwatch.jsonl")))

    def test_run_gui_runs_the_overlay_and_cupwatch_in_process(self):
        gui = load_run_gui()
        with mock.patch("vanta.core.overlay.main", return_value=3) as main:
            self.assertEqual(gui._overlay(["--root", "x"]), 3)
        main.assert_called_once_with(["--root", "x"])
        with mock.patch("vanta.core.cupwatch.main", return_value=2) as main:
            self.assertEqual(gui._cupwatch(["--root", "x"]), 2)
        main.assert_called_once_with(["--root", "x"])
        source = read_source("run_gui.py")
        self.assertIn('args[:1] == ["--overlay-run"]', source)
        self.assertIn('args[:1] == ["--cupwatch-run"]', source)

    def test_the_frozen_entry_does_not_hand_off_helper_flags(self):
        gui = load_run_gui()
        env = dict(os.environ)
        env.pop("VANTA_LAUNCHED", None)
        with mock.patch.dict(gui.os.environ, env, clear=True), \
                mock.patch.object(gui.sys, "frozen", True, create=True), \
                mock.patch.object(gui.subprocess, "Popen") as popen:
            for flag in ("--overlay-run", "--cupwatch-run"):
                self.assertFalse(gui._hand_to_launcher([flag]))
        popen.assert_not_called()

    def test_build_exe_bundles_the_ocr_script_and_cupwatch(self):
        source = read_source("scripts", "build_exe.py")
        self.assertIn('"ocr_windows.ps1"', source)
        self.assertIn('os.pathsep + "scripts"', source)
        self.assertIn('"--hidden-import", "vanta.core.cupwatch"', source)
        app_build = source.split("def build_launcher", 1)[0]
        self.assertNotIn('"--exclude-module", "PIL"', app_build)
        self.assertTrue(os.path.isfile(
            os.path.join(ROOT, "scripts", "ocr_windows.ps1")))


class PushAllPlanTest(unittest.TestCase):
    def test_push_all_sorts_lowest_first_and_skips_done(self):
        rows, skipped = farmplan.push_all_plan({
            "piper": 750, "bull": 500, "carl": 0, "shelly": 1000,
            "nita": 1001,
        })
        self.assertEqual(rows, [
            {"brawler": "carl", "target": 1000},
            {"brawler": "bull", "target": 1000},
            {"brawler": "piper", "target": 1000},
        ])
        self.assertEqual(skipped, 0)
        self.assertEqual(farmplan.normalise_plan(rows), rows)
        self.assertEqual(farmplan.plan_text(rows),
                         "carl=1000, bull=1000, piper=1000")

    def test_push_all_skips_unknown_names_and_bad_values(self):
        rows, skipped = farmplan.push_all_plan({
            "bull": 500, "nope": 10, "piper": "x", "carl": -5,
            "shelly": True, "nita": None, "8-Bit": 100, "Mr. P": 200,
        })
        self.assertEqual(rows, [
            {"brawler": "8bit", "target": 1000},
            {"brawler": "mrp", "target": 1000},
            {"brawler": "bull", "target": 1000},
        ])
        self.assertEqual(skipped, 0)

    def test_push_all_limit_and_skipped_count(self):
        many = {unit.id: index for index, unit in enumerate(ROSTER[:15])}
        rows, skipped = farmplan.push_all_plan(many)
        self.assertEqual(len(rows), farmplan.MAX_PLAN)
        self.assertEqual(skipped, 15 - farmplan.MAX_PLAN)
        self.assertEqual([row["brawler"] for row in rows],
                         [unit.id for unit in ROSTER[:farmplan.MAX_PLAN]])
        rows, skipped = farmplan.push_all_plan(many, limit=2)
        self.assertEqual([row["brawler"] for row in rows],
                         [ROSTER[0].id, ROSTER[1].id])
        self.assertEqual(skipped, 13)
        rows, skipped = farmplan.push_all_plan(many, limit=0)
        self.assertEqual(rows, [])
        self.assertEqual(skipped, 15)
        rows, skipped = farmplan.push_all_plan(many, limit="bad")
        self.assertEqual(len(rows), farmplan.MAX_PLAN)

    def test_push_all_custom_target_and_empty_input(self):
        rows, skipped = farmplan.push_all_plan(
            {"bull": 500, "piper": 200, "carl": 750}, target=500)
        self.assertEqual(rows, [{"brawler": "piper", "target": 500}])
        self.assertEqual(skipped, 0)
        rows, skipped = farmplan.push_all_plan({"bull": 500}, target=0)
        self.assertEqual(rows, [{"brawler": "bull", "target": 1000}])
        self.assertEqual(farmplan.push_all_plan({}), ([], 0))
        self.assertEqual(farmplan.push_all_plan(None), ([], 0))
        self.assertEqual(farmplan.push_all_plan([("bull", 5)]), ([], 0))
        self.assertEqual(farmplan.PUSH_TARGET, 1000)

    def test_push_all_plan_works_with_next_brawler(self):
        rows, _skipped = farmplan.push_all_plan({"bull": 500, "piper": 200})
        self.assertEqual(farmplan.next_brawler(rows, {"piper": 200}),
                         "piper")
        self.assertEqual(farmplan.next_brawler(rows, {"piper": 1000,
                                                      "bull": 500}), "bull")
        self.assertTrue(farmplan.reached(rows, {"piper": 1000, "bull": 1000}))


class GridTrophiesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, payload, mtime):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            if isinstance(payload, str):
                handle.write(payload)
            else:
                json.dump(payload, handle)
        os.utime(path, (mtime, mtime))
        return path

    def test_read_grid_trophies_reads_the_newest_file(self):
        old = self.write("old.json", {"brawler_trophies_map": {"bull": 100}},
                         1000)
        new = self.write("new.json", {"brawler_trophies_map": {"piper": 200}},
                         2000)
        self.assertEqual(farmstats.read_grid_trophies([old, new]),
                         {"piper": 200})
        self.assertEqual(farmstats.read_grid_trophies([new, old]),
                         {"piper": 200})

    def test_read_grid_trophies_skips_broken_and_empty_files(self):
        good = self.write("good.json", {"brawler_trophies_map": {"bull": 100}},
                          1000)
        broken = self.write("broken.json", "{not json", 3000)
        empty = self.write("empty.json", {"brawler_trophies_map": {}}, 4000)
        wrong = self.write("wrong.json", {"brawler_trophies_map": [1, 2]}, 5000)
        self.assertEqual(farmstats.read_grid_trophies(
            [broken, empty, wrong, good]), {"bull": 100})
        self.assertEqual(farmstats.read_grid_trophies(
            [os.path.join(self.tmp.name, "missing.json")]), {})
        self.assertEqual(farmstats.read_grid_trophies([]), {})

    def test_read_grid_trophies_cleans_values(self):
        path = self.write("stats.json", {"brawler_trophies_map": {
            "Bull": 500, "piper": "250", "carl": "x", "shelly": True,
            "nita": -1, "": 5,
        }}, 1000)
        self.assertEqual(farmstats.read_grid_trophies([path]),
                         {"bull": 500, "piper": 250})

    def test_stats_paths_are_app_data_then_checkout(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name}):
            paths = farmstats.stats_paths()
        self.assertEqual(paths, [
            os.path.join(self.tmp.name, "Vanta", "logs", "farm-stats.json"),
            os.path.join(resources.base_dir(), "logs", "farm-stats.json"),
        ])

    def test_read_grid_trophies_default_uses_stats_paths(self):
        path = self.write("stats.json", {"brawler_trophies_map": {"bull": 42}},
                          1000)
        with mock.patch.object(farmstats, "stats_paths",
                               return_value=[path]):
            self.assertEqual(farmstats.read_grid_trophies(), {"bull": 42})
        with mock.patch.object(farmstats, "stats_paths", return_value=[]):
            self.assertEqual(farmstats.read_grid_trophies(), {})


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

    def _app(self):
        app = self.ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        return app

    def _stats(self, trophies):
        path = os.path.join(self.tmp.name, "farm-stats.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"brawler_trophies_map": trophies}, handle)
        return path

    def _log(self, app):
        return app.pages["logs"].text.get("1.0", "end-1c")

    def test_push_all_builds_the_plan_from_the_last_stats(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        path = self._stats({"bull": 500, "piper": 200, "carl": 1000,
                            "shelly": 0})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.push_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [
            {"brawler": "shelly", "target": 1000},
            {"brawler": "piper", "target": 1000},
            {"brawler": "bull", "target": 1000},
        ])
        self.assertEqual(page.push_btn.text, "push all")
        self.assertIn("Shelly 1000", page.note.cget("text"))
        self.assertIn("plan built", self._log(app))
        self.assertIn("3 brawlers", self._log(app))

    def test_push_all_without_trophies_keeps_the_plan(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        app.settings["farm_plan"] = [{"brawler": "bull", "target": 500}]
        missing = os.path.join(self.tmp.name, "missing.json")
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[missing]):
            page.push_btn.invoke()
        self.assertEqual(app.settings["farm_plan"],
                         [{"brawler": "bull", "target": 500}])
        self.assertIn("no trophies read yet", self._log(app))

    def test_push_all_when_every_brawler_is_done(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        path = self._stats({"bull": 1000, "piper": 1200})
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.push_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [])
        self.assertIn("every brawler is at 1000 or more", self._log(app))

    def test_push_all_reports_the_brawlers_left_out(self):
        app = self._app()
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        trophies = {unit.id: index for index, unit in enumerate(ROSTER[:14])}
        path = self._stats(trophies)
        with mock.patch("vanta.ui.pages.brawlers.stats_paths",
                        return_value=[path]):
            page.push_btn.invoke()
        self.assertEqual(len(app.settings["farm_plan"]), 12)
        self.assertIn("2 left out", self._log(app))

    def test_the_goal_row_fits_the_hero_at_the_floor(self):
        for language, hint, label in (("en", "other targets", "push all"),
                                      ("es", "otras metas", "subir todos")):
            app = self.ui.App(None, persist=False, hidden=True,
                              language=language)
            try:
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
                self.assertEqual(page.goal_hint.cget("text"), hint)
                self.assertEqual(page.push_btn.text, label)
                self.assertTrue(page.push_btn.winfo_ismapped())
                self.assertTrue(page.wins_btn.winfo_ismapped())
                self.assertTrue(page.matches_btn.winfo_ismapped())
                self.assertLessEqual(page.goal_row.winfo_reqwidth(),
                                     page.hero.body.winfo_width(), language)
                left = page.goal_row.winfo_rootx()
                right = left + page.goal_row.winfo_width()
                body_left = page.hero.body.winfo_rootx()
                body_right = body_left + page.hero.body.winfo_width()
                self.assertGreaterEqual(left, body_left - 1, language)
                self.assertLessEqual(right, body_right + 1, language)
            finally:
                app.destroy()
                gc.collect()


if __name__ == "__main__":
    unittest.main()
