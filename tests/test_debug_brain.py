"""The active playstyle on the Debug page: what its header declares.

`vanta.core.pyla.describe_file` reads and validates a playstyle header
without running the body; the Debug page paints those rows so a threshold
the user set can be compared with what the brain actually did. A file that
does not validate shows its own error line under the card, never a dash.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from vanta.core import pyla

UNIVERSAL = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "..", "playstyles", "universal.pyla")

GOOD = ('{"schema":"vanta.pyla","schema_version":1,"id":"mine",'
        '"name":"Mine","parameters":{"aggression":1.4,"withdraw_hp":0.6,'
        '"super_hp":0.45,"strafe":0.3,"engage":0.55,'
        '"dodge":{"step":0.08}}}\n\nmovement = (0.0, 0.0)\n')
BROKEN = ('{"schema":"vanta.pyla","schema_version":1,"id":"mine",'
          '"name":"Mine","parameters":{"super_hp":0.99}}\n\n'
          'movement = (0.0, 0.0)\n')


class DescribeFileTest(unittest.TestCase):
    def _write(self, folder, name, text):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_a_valid_header_reports_only_the_declared_parameters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self._write(folder, "mine.pyla", GOOD)
            info = pyla.describe_file(path)
        self.assertTrue(info["ok"])
        self.assertEqual(info["error"], "")
        self.assertEqual(info["id"], "mine")
        self.assertEqual(info["parameters"]["super_hp"], 0.45)
        self.assertEqual(info["parameters"]["withdraw_hp"], 0.6)
        self.assertEqual(info["parameters"]["dodge"], {"step": 0.08})
        self.assertNotIn("gadget_hp", info["parameters"],
                         "an undeclared parameter stays absent, not zero")

    def test_a_broken_threshold_names_the_field_and_the_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self._write(folder, "mine.pyla", BROKEN)
            info = pyla.describe_file(path)
        self.assertFalse(info["ok"])
        self.assertIn("parameters.super_hp", info["error"])
        self.assertEqual(info["parameters"], {})

    def test_a_missing_file_is_a_reason_not_a_crash(self):
        info = pyla.describe_file(os.path.join("nope", "gone.pyla"))
        self.assertFalse(info["ok"])
        self.assertTrue(info["error"])

    def test_no_playstyle_selected_is_a_reason_not_a_crash(self):
        info = pyla.describe_file("")
        self.assertFalse(info["ok"])
        self.assertEqual(info["parameters"], {})

    def test_the_bundled_universal_validates_with_no_thresholds(self):
        info = pyla.describe_file(UNIVERSAL)
        self.assertTrue(info["ok"], info["error"])
        self.assertEqual(info["parameters"], {})


class DebugBrainRowsTest(unittest.TestCase):
    def _app(self):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            self.skipTest("Tk is unavailable")
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("no display for the window test")
        from vanta.ui import app as ui

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        return app

    def test_the_rows_show_the_declared_thresholds(self):
        app = self._app()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "mine.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(GOOD)
            app.playstyle_file = path
            app.show_page("debug")
            app.update()
            page = app.pages["debug"]
            self.assertEqual(page.brain_rows["file"].full, "mine.pyla")
            self.assertEqual(page.brain_rows["aggression"].full, "1.4")
            self.assertEqual(page.brain_rows["withdraw_hp"].full, "0.6")
            self.assertEqual(page.brain_rows["super_hp"].full, "0.45")
            self.assertEqual(page.brain_rows["gadget_hp"].full,
                             app.t("debug.default"))
            self.assertEqual(page.brain_rows["strafe"].full, "0.3")
            self.assertEqual(page.brain_rows["engage"].full, "0.55")
            self.assertEqual(page.brain_rows["dodge"].full, "step")
            self.assertEqual(page.brain_note.cget("text"), "")
            page.copy_report()
            report = app.clipboard_get()
        self.assertIn(app.t("debug.brain"), report)
        self.assertIn("super_hp: 0.45", report)
        self.assertIn("engage: 0.55", report)

    def test_a_broken_file_shows_its_error_under_the_card(self):
        app = self._app()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "mine.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(BROKEN)
            app.playstyle_file = path
            app.show_page("debug")
            app.update()
            page = app.pages["debug"]
            self.assertEqual(page.brain_rows["file"].full, "mine.pyla")
            self.assertEqual(page.brain_rows["super_hp"].full, "\u2014")
            self.assertIn("parameters.super_hp", page.brain_note.cget("text"))
            self.assertTrue(page.brain_note.winfo_manager(),
                            "the failure sentence is on the card")
            page.copy_report()
            self.assertIn("parameters.super_hp", app.clipboard_get())

    def test_switching_playstyle_rereads_the_header(self):
        app = self._app()
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "mine.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(GOOD)
            app.playstyle_file = path
            app.show_page("home")
            app.show_page("debug")
            app.update()
            self.assertEqual(page.brain_rows["super_hp"].full, "0.45")


class DebugSaveReportTest(unittest.TestCase):
    """The report is a file as well as a clipboard line."""

    def _app(self):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            self.skipTest("Tk is unavailable")
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("no display for the window test")
        from vanta.ui import app as ui

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        return app

    def test_save_report_writes_the_same_lines_under_logs(self):
        app = self._app()
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch("vanta.ui.pages.debug.logs_dir",
                            return_value=folder):
                page.save_report()
            names = os.listdir(folder)
            self.assertEqual(len(names), 1)
            name = names[0]
            self.assertTrue(name.startswith("diagnostics-"), name)
            self.assertTrue(name.endswith(".txt"), name)
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                saved = handle.read()
        self.assertTrue(saved.startswith("VANTA "))
        self.assertIn(app.t("debug.brain"), saved)
        self.assertIn(app.t("debug.strafe") + ":", saved)
        self.assertEqual(page.copy_note.cget("text"),
                         app.t("debug.saved", name=name))

    def test_a_failed_write_is_a_receipt_not_a_crash(self):
        app = self._app()
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        with mock.patch("vanta.ui.pages.debug.logs_dir",
                        side_effect=OSError("denied")):
            page.save_report()
        self.assertIn("OSError", page.copy_note.cget("text"))
        self.assertTrue(page.field_rows["stage"].full)


class DebugBundleTest(unittest.TestCase):
    """One zip carries the report, the console tail and the settings."""

    def _app(self):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            self.skipTest("Tk is unavailable")
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("no display for the window test")
        from vanta.ui import app as ui

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        return app

    def test_bundle_writes_the_three_files_and_reports_the_name(self):
        import json
        import zipfile

        app = self._app()
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        app._log("a line the console kept", "txt")
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch("vanta.ui.pages.debug.logs_dir",
                            return_value=folder):
                page.bundle_report()
            names = os.listdir(folder)
            self.assertEqual(len(names), 1)
            name = names[0]
            self.assertTrue(name.startswith("bundle-"), name)
            self.assertTrue(name.endswith(".zip"), name)
            with zipfile.ZipFile(os.path.join(folder, name)) as archive:
                entries = sorted(archive.namelist())
                diagnostics = archive.read("diagnostics.txt").decode("utf-8")
                console = archive.read("console.txt").decode("utf-8")
                settings = json.loads(
                    archive.read("settings.json").decode("utf-8"))
        self.assertEqual(entries,
                         ["console.txt", "diagnostics.txt", "settings.json"])
        self.assertTrue(diagnostics.startswith("VANTA "))
        self.assertIn(app.t("debug.brain"), diagnostics)
        self.assertIn("a line the console kept", console)
        self.assertIn("version", settings)
        self.assertIn("settings", settings)
        self.assertTrue(settings["playstyle"].endswith(".pyla"),
                        settings["playstyle"])
        self.assertEqual(page.copy_note.cget("text"),
                         app.t("debug.bundled", name=name))

    def test_a_failed_bundle_is_a_receipt_not_a_crash(self):
        app = self._app()
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        with mock.patch("vanta.ui.pages.debug.logs_dir",
                        side_effect=OSError("denied")):
            page.bundle_report()
        self.assertIn("OSError", page.copy_note.cget("text"))
        self.assertTrue(page.field_rows["stage"].full)


if __name__ == "__main__":
    unittest.main()
