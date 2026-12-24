"""0.9.15: backup file, clear plan button and plan progress on the CLI.

* `vanta backup` packs the settings, the learning and the playstyle options
  into one JSON file and restores them from it.
* Settings (advanced) gains `export backup` and `import backup` buttons.
* The Brawlers page gains a `clear plan` button.
* `vanta plan --progress` prints how many rows are done and the next brawler.
"""
from __future__ import annotations

import contextlib
import gc
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import backup, backup_cli, plan_cli
from vanta.core.resources import load_settings, save_settings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class BackupCoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app_dir = os.path.join(self.tmp.name, "Vanta")

    def _seed(self):
        settings = load_settings()
        settings["farm_plan"] = [{"brawler": "bull", "target": 500}]
        settings["language"] = "es"
        self.assertTrue(save_settings(settings))
        _write(backup.learning_path(),
               {"version": 3, "modes": {"bounty": {"bull": {"sessions": 4}}}})
        _write(os.path.join(self.app_dir, "playstyle-options.json"),
               {"universal.pyla": {"withdraw_hp": 0.4}})

    def test_collect_packs_the_three_files(self):
        self._seed()
        data = backup.collect()
        self.assertEqual(data[backup.MARKER], backup.VERSION)
        self.assertEqual(data["settings"]["language"], "es")
        self.assertEqual(data["settings"]["farm_plan"],
                         [{"brawler": "bull", "target": 500}])
        self.assertEqual(data["learning"]["modes"]["bounty"]["bull"]["sessions"],
                         4)
        self.assertEqual(data["playstyle_options"]["universal.pyla"]
                         ["withdraw_hp"], 0.4)
        self.assertIn("version", data)
        self.assertIn("created", data)

    def test_collect_without_files_gives_empty_parts(self):
        data = backup.collect()
        self.assertEqual(data["learning"], {})
        self.assertEqual(data["playstyle_options"], {})
        self.assertEqual(data["settings"]["language"], "en")

    def test_backup_name_is_timestamped(self):
        name = backup.backup_name(0)
        self.assertTrue(name.startswith("vanta-backup-"))
        self.assertTrue(name.endswith(".json"))
        self.assertEqual(len(name), len("vanta-backup-20260101-000000.json"))

    def test_export_writes_one_file_and_leaves_no_temp(self):
        self._seed()
        path = os.path.join(self.tmp.name, "out.json")
        self.assertEqual(backup.export_backup(path=path), path)
        self.assertTrue(os.path.isfile(path))
        self.assertFalse(os.path.exists(path + ".tmp"))
        data = _read(path)
        self.assertEqual(data[backup.MARKER], backup.VERSION)
        self.assertEqual(data["settings"]["language"], "es")

    def test_export_with_no_path_lands_in_the_logs_folder(self):
        self._seed()
        path = backup.export_backup()
        logs = os.path.join(self.app_dir, "logs")
        self.assertEqual(os.path.dirname(path), logs)
        self.assertTrue(os.path.basename(path).startswith(backup.PREFIX))
        self.assertTrue(os.path.isfile(path))

    def test_import_restores_all_three_parts(self):
        self._seed()
        path = os.path.join(self.tmp.name, "full.json")
        backup.export_backup(path=path)
        os.remove(backup.learning_path())
        options = os.path.join(self.app_dir, "playstyle-options.json")
        os.remove(options)
        save_settings(dict(load_settings(), language="en", farm_plan=[]))
        written = backup.import_backup(path)
        self.assertEqual(written, {"settings": True, "learning": True,
                                   "playstyle_options": True})
        self.assertEqual(load_settings()["language"], "es")
        self.assertEqual(load_settings()["farm_plan"],
                         [{"brawler": "bull", "target": 500}])
        self.assertEqual(_read(backup.learning_path())["modes"]["bounty"]
                         ["bull"]["sessions"], 4)
        self.assertEqual(_read(options)["universal.pyla"]["withdraw_hp"], 0.4)

    def test_import_keeps_learning_when_the_backup_has_none(self):
        self._seed()
        path = os.path.join(self.tmp.name, "settings-only.json")
        _write(path, {backup.MARKER: backup.VERSION,
                      "settings": {"language": "pt"}})
        written = backup.import_backup(path)
        self.assertEqual(written, {"settings": True, "learning": False,
                                   "playstyle_options": False})
        self.assertEqual(load_settings()["language"], "pt")
        self.assertEqual(_read(backup.learning_path())["modes"]["bounty"]
                         ["bull"]["sessions"], 4)

    def test_import_refuses_a_file_that_is_not_a_backup(self):
        bad_json = os.path.join(self.tmp.name, "bad.json")
        with open(bad_json, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        wrong = os.path.join(self.tmp.name, "wrong.json")
        _write(wrong, {"hello": "world"})
        no_settings = os.path.join(self.tmp.name, "noset.json")
        _write(no_settings, {backup.MARKER: backup.VERSION, "settings": []})
        for path, needle in ((bad_json, "not a VANTA backup"),
                             (wrong, "not a VANTA backup"),
                             (no_settings, "bad backup: no settings"),
                             (os.path.join(self.tmp.name, "missing.json"),
                              "cannot read")):
            with self.assertRaises(ValueError) as caught:
                backup.import_backup(path)
            self.assertIn(needle, str(caught.exception), path)

    def test_latest_backup_picks_the_newest_file(self):
        logs = os.path.join(self.app_dir, "logs")
        os.makedirs(logs, exist_ok=True)
        self.assertIsNone(backup.latest_backup())
        older = os.path.join(logs, "vanta-backup-20260101-000000.json")
        newer = os.path.join(logs, "vanta-backup-20260102-000000.json")
        _write(older, {backup.MARKER: backup.VERSION, "settings": {}})
        _write(newer, {backup.MARKER: backup.VERSION, "settings": {}})
        os.utime(older, (1000, 1000))
        os.utime(newer, (2000, 2000))
        self.assertEqual(backup.latest_backup(), newer)
        _write(os.path.join(logs, "other.json"), {})
        self.assertEqual(backup.latest_backup(), newer)


class BackupCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = backup_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_export_and_import_round_trip(self):
        settings = load_settings()
        settings["farm_plan"] = [{"brawler": "piper", "target": 1000}]
        save_settings(settings)
        path = os.path.join(self.tmp.name, "copy.json")
        code, out, err = self._run(["--export", path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "backup saved: %s" % path)
        save_settings(dict(load_settings(), farm_plan=[]))
        code, out, err = self._run(["--import", path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "backup restored: settings, learning, playstyle_options")
        self.assertEqual(load_settings()["farm_plan"],
                         [{"brawler": "piper", "target": 1000}])

    def test_export_with_no_path_uses_the_logs_folder(self):
        code, out, err = self._run(["--export"])
        self.assertEqual(code, 0, err)
        saved = out.strip().split("backup saved: ", 1)[1]
        self.assertTrue(os.path.isfile(saved))
        self.assertEqual(os.path.dirname(saved),
                         os.path.join(self.tmp.name, "Vanta", "logs"))

    def test_latest_restores_the_newest_backup(self):
        first = os.path.join(self.tmp.name, "first.json")
        second = os.path.join(self.tmp.name, "second.json")
        _write(first, {backup.MARKER: backup.VERSION,
                       "settings": {"language": "es"}})
        _write(second, {backup.MARKER: backup.VERSION,
                        "settings": {"language": "pt"}})
        os.utime(first, (1000, 1000))
        os.utime(second, (2000, 2000))
        logs = os.path.join(self.tmp.name, "Vanta", "logs")
        os.makedirs(logs, exist_ok=True)
        os.replace(first, os.path.join(logs, "vanta-backup-1.json"))
        os.replace(second, os.path.join(logs, "vanta-backup-2.json"))
        os.utime(os.path.join(logs, "vanta-backup-1.json"), (1000, 1000))
        os.utime(os.path.join(logs, "vanta-backup-2.json"), (2000, 2000))
        code, out, err = self._run(["--latest"])
        self.assertEqual(code, 0, err)
        self.assertIn("backup restored", out)
        self.assertEqual(load_settings()["language"], "pt")

    def test_latest_without_backups_fails(self):
        code, _out, err = self._run(["--latest"])
        self.assertEqual(code, 1)
        self.assertIn("no backup found", err)

    def test_bad_backup_exits_2(self):
        bad = os.path.join(self.tmp.name, "bad.json")
        _write(bad, {"nope": 1})
        code, _out, err = self._run(["--import", bad])
        self.assertEqual(code, 2)
        self.assertIn("bad backup: not a VANTA backup", err)

    def test_two_actions_are_refused(self):
        code, _out, err = self._run(["--export", "a.json", "--latest"])
        self.assertEqual(code, 2)
        self.assertIn("choose one of --export, --import or --latest", err)

    def test_root_help_lists_backup_and_its_flags(self):
        env = dict(os.environ, PYTHONPATH=ROOT)
        root = subprocess.run([sys.executable, "-m", "vanta", "--help"],
                              cwd=ROOT, capture_output=True, text=True,
                              timeout=90, env=env)
        self.assertEqual(root.returncode, 0, root.stderr)
        self.assertIn("plan|backup", root.stdout)
        self.assertIn("vanta backup", root.stdout)
        sub = subprocess.run([sys.executable, "-m", "vanta", "backup", "--help"],
                             cwd=ROOT, capture_output=True, text=True,
                             timeout=90, env=env)
        self.assertEqual(sub.returncode, 0, sub.stderr)
        for flag in ("--export", "--import", "--latest"):
            self.assertIn(flag, sub.stdout)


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

    def _run(self, argv, paths=()):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(plan_cli, "stats_paths", return_value=list(paths)), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = plan_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_progress_prints_done_and_next(self):
        self.assertEqual(self._run(["--set", "bull=500,piper=1000"])[0], 0)
        path = self._stats({"bull": 500, "piper": 200})
        code, out, err = self._run(["--progress"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "plan progress: 1 of 2 done, next: Piper")

    def test_progress_all_done_names_no_next(self):
        self.assertEqual(self._run(["--set", "bull=500,piper=1000"])[0], 0)
        path = self._stats({"bull": 600, "piper": 1000})
        code, out, err = self._run(["--progress"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "plan progress: 2 of 2 done")

    def test_progress_empty_plan(self):
        code, out, err = self._run(["--progress"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "plan progress: empty")

    def test_progress_without_trophies(self):
        self.assertEqual(self._run(["--set", "bull=500"])[0], 0)
        code, out, err = self._run(["--progress"], [])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("plan progress: no trophies read yet", err)

    def test_progress_counts_streak_rows_as_not_done(self):
        self.assertEqual(self._run(["--set", "bull=500,shelly=w3"])[0], 0)
        path = self._stats({"bull": 600, "shelly": 100})
        code, out, err = self._run(["--progress"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "plan progress: 1 of 2 done, next: Shelly")

    def test_progress_is_exclusive(self):
        code, _out, err = self._run(["--progress", "--clear"])
        self.assertEqual(code, 2)
        self.assertIn("--progress", err)
        self.assertIn("choose one of", err)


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

    def _app(self, language="en", persist=False):
        app = self.ui.App("bounty", persist=persist, hidden=True,
                          language=language)
        self.addCleanup(app.destroy)
        return app

    def _log(self, app):
        return app.pages["logs"].text.get("1.0", "end-1c")

    def test_clear_plan_button_empties_the_plan(self):
        app = self._app()
        app.settings["farm_plan"] = [{"brawler": "bull", "target": 500}]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        self.assertEqual(page.clear_btn.text, "clear plan")
        page.clear_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [])
        self.assertIn("plan cleared", self._log(app))
        self.assertIn("1 brawlers", self._log(app))
        page.clear_btn.invoke()
        self.assertIn("no plan to clear", self._log(app))

    def test_clear_plan_button_in_spanish(self):
        app = self._app(language="es")
        app.settings["farm_plan"] = [{"brawler": "bull", "target": 500},
                                     {"brawler": "piper", "target": 1000}]
        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        self.assertEqual(page.clear_btn.text, "borrar plan")
        page.clear_btn.invoke()
        self.assertEqual(app.settings["farm_plan"], [])
        self.assertIn("plan borrado", self._log(app))
        self.assertIn("2 brawlers", self._log(app))

    def test_clear_plan_button_fits_the_goal_row_at_the_floor(self):
        for language in ("en", "es"):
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
            self.assertTrue(page.clear_btn.winfo_ismapped(), language)
            self.assertLessEqual(page.goal_row.winfo_reqwidth(),
                                 page.hero.body.winfo_width(), language)
            left = page.goal_row.winfo_rootx()
            right = left + page.goal_row.winfo_width()
            body_left = page.hero.body.winfo_rootx()
            body_right = body_left + page.hero.body.winfo_width()
            self.assertGreaterEqual(left, body_left - 1, language)
            self.assertLessEqual(right, body_right + 1, language)

    def test_settings_backup_export_and_import_buttons(self):
        app = self._app(persist=True)
        app.settings["farm_plan"] = [{"brawler": "bull", "target": 500}]
        app._save()
        app.show_page("settings")
        app.update()
        page = app.pages["settings"]
        self.assertEqual(page.export_btn.text, "export backup")
        self.assertEqual(page.import_btn.text, "import backup")
        page.export_btn.invoke()
        logs = self._log(app)
        self.assertIn("backup saved to", logs)
        saved = logs.split("backup saved to ", 1)[1].splitlines()[0].strip()
        self.assertTrue(os.path.isfile(saved), saved)
        app.settings["farm_plan"] = []
        app._save()
        with mock.patch("vanta.ui.pages.settings.filedialog.askopenfilename",
                        return_value=saved):
            page.import_btn.invoke()
        self.assertEqual(app.settings["farm_plan"],
                         [{"brawler": "bull", "target": 500}])
        self.assertIn("backup restored", self._log(app))

    def test_settings_import_cancelled_does_nothing(self):
        app = self._app(persist=True)
        app.show_page("settings")
        app.update()
        page = app.pages["settings"]
        before = dict(app.settings)
        with mock.patch("vanta.ui.pages.settings.filedialog.askopenfilename",
                        return_value=""):
            page.import_btn.invoke()
        self.assertEqual(app.settings, before)
        self.assertNotIn("backup restored", self._log(app))

    def test_settings_import_bad_file_logs_error(self):
        app = self._app(persist=True)
        app.show_page("settings")
        app.update()
        page = app.pages["settings"]
        bad = os.path.join(self.tmp.name, "bad.json")
        _write(bad, {"nope": 1})
        with mock.patch("vanta.ui.pages.settings.filedialog.askopenfilename",
                        return_value=bad):
            page.import_btn.invoke()
        self.assertIn("bad backup:", self._log(app))

    def test_settings_import_reloads_the_learning(self):
        app = self._app(persist=True)
        learning_path = backup.learning_path()
        _write(learning_path, {"version": 3, "modes": {"bounty": {
            "bull": {"sessions": 4, "wins": 3, "losses": 1, "finished": 4,
                     "goals": 4, "seconds": 120, "best": 2, "frames": 0,
                     "actions": 0}}}})
        app.show_page("settings")
        app.update()
        page = app.pages["settings"]
        page.export_btn.invoke()
        logs = self._log(app)
        saved = logs.split("backup saved to ", 1)[1].splitlines()[0].strip()
        os.remove(learning_path)
        app.learning = type(app.learning)(enabled=True)
        self.assertEqual(app.learning.mode_rows("bounty"), [])
        with mock.patch("vanta.ui.pages.settings.filedialog.askopenfilename",
                        return_value=saved):
            page.import_btn.invoke()
        rows = app.learning.mode_rows("bounty")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "bull")
        self.assertEqual(rows[0]["wins"], 3)

    def test_settings_backup_row_fits_the_data_card(self):
        app = self._app()
        app.set_ui_mode("advanced")
        app.minsize(1, 1)
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("1120x700+-16000+-16000")
        app.deiconify()
        app.update()
        app.show_page("settings")
        for _ in range(8):
            app.update_idletasks()
            app.update()
        page = app.pages["settings"]
        self.assertTrue(page.backup_row.winfo_ismapped())
        self.assertTrue(page.export_btn.winfo_ismapped())
        self.assertTrue(page.import_btn.winfo_ismapped())
        self.assertLessEqual(page.backup_row.winfo_reqwidth(),
                             page.data_panel.body.winfo_width())
        self.assertLessEqual(
            page.data_panel.winfo_y() + page.data_panel.winfo_height(),
            page.right.winfo_height() + 1)


if __name__ == "__main__":
    unittest.main()
