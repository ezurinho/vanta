"""The page package's contracts: one module per page, one body gap, one title.

These tests are headless: they read the modules and call the layout method
with a plain grid recorder, so a structural regression fails without a display.
"""
from __future__ import annotations

import ast
import importlib
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui import theme as T
from vanta.ui import ui_pages
from vanta.ui.pages import PAGE_CLASSES
from vanta.ui.ui_jobs import PageJobs
from vanta.ui.ui_section import card_title
from vanta.ui.ui_shell import PageHeader

ROOT = Path(__file__).resolve().parents[1]


class _FakePage:
    """A scheduler without Tk: enough for the lane's cancellation rules."""

    def __init__(self):
        self.jobs = {}
        self._next = 0
        self.alive = True
        self.on_destroy = None

    def bind(self, event, command, add=None):
        if event == "<Destroy>":
            self.on_destroy = command

    def after(self, _ms, command):
        self._next += 1
        self.jobs[self._next] = command
        return self._next

    def after_cancel(self, job):
        self.jobs.pop(job, None)

    def winfo_exists(self):
        return self.alive

    def run(self):
        """One Tk pass: run the callbacks due now, no more."""
        pending = list(self.jobs.values())
        self.jobs.clear()
        for command in pending:
            command()


class PageJobsTest(unittest.TestCase):
    def _settle(self, page, jobs):
        deadline = time.monotonic() + 2.0
        while jobs.busy and time.monotonic() < deadline:
            page.run()
            time.sleep(0.005)
        self.assertFalse(jobs.busy, "the page lane never landed")

    def test_a_newer_request_wins_over_an_older_answer(self):
        page = _FakePage()
        jobs = PageJobs(page, every=0)
        started = threading.Event()
        release = threading.Event()
        seen = []

        def old():
            started.set()
            release.wait(1.0)
            return "old"

        def new():
            release.wait(1.0)
            return "new"

        jobs.submit(old, apply=lambda value, error: seen.append(value))
        self.assertTrue(started.wait(1.0))
        jobs.submit(new, apply=lambda value, error: seen.append(value))
        release.set()
        self._settle(page, jobs)
        self.assertEqual(seen, ["new"])

    def test_hiding_a_page_drops_the_answer_it_was_waiting_for(self):
        page = _FakePage()
        jobs = PageJobs(page, every=0)
        release = threading.Event()
        seen = []

        def slow():
            release.wait(1.0)
            return "late"

        jobs.submit(slow, apply=lambda value, error: seen.append(value))
        jobs.stop()
        release.set()
        page.run()
        self.assertEqual(seen, [])
        self.assertFalse(jobs.busy)

    def test_three_rapid_requests_apply_only_the_last_answer(self):
        page = _FakePage()
        jobs = PageJobs(page, every=0)
        release = threading.Event()
        seen = []

        def slow(label):
            release.wait(1.0)
            return label

        for label in ("one", "two", "three"):
            jobs.submit(lambda label=label: slow(label),
                        apply=lambda value, error: seen.append(value))
        release.set()
        self._settle(page, jobs)
        self.assertEqual(seen, ["three"])

    def test_a_failed_read_hands_its_error_to_the_page(self):
        page = _FakePage()
        jobs = PageJobs(page, every=0)
        seen = []

        def broken():
            raise OSError("the folder is gone")

        jobs.submit(broken, apply=lambda value, error:
                    seen.append((value, type(error).__name__)))
        self._settle(page, jobs)
        self.assertEqual(seen, [(None, "OSError")])

    def test_a_destroyed_page_never_starts_a_job(self):
        page = _FakePage()
        page.alive = False
        jobs = PageJobs(page)
        self.assertFalse(jobs.submit(lambda: "never", apply=lambda v, e: None))
        self.assertFalse(jobs.busy)


class PageStructureTest(unittest.TestCase):
    def test_the_facade_only_re_exports_the_pages(self):
        """A page defined again in ui_pages.py would be a second owner."""
        tree = ast.parse(Path(ui_pages.__file__).read_text(encoding="utf-8"))
        defined = [node.name for node in tree.body
                   if isinstance(node, (ast.ClassDef, ast.FunctionDef))]
        self.assertEqual(defined, [],
                         "ui_pages.py defines %s instead of re-exporting"
                         % ", ".join(defined))

    def test_the_app_reads_the_pages_package_not_the_facade(self):
        """The compatibility facade is for callers outside the package."""
        app = (ROOT / "vanta" / "ui" / "app.py").read_text(encoding="utf-8")
        self.assertIn("from .pages import", app)
        self.assertNotIn("from .ui_pages import", app)

    def test_every_page_has_one_module_and_the_same_object(self):
        for module_name, page in PAGE_CLASSES:
            module = importlib.import_module("vanta.ui.pages." + module_name)
            self.assertIs(getattr(module, page.__name__), page)
            self.assertEqual(page.__module__, "vanta.ui.pages." + module_name)
            self.assertIs(getattr(ui_pages, page.__name__), page,
                          "%s is exported from two places" % page.__name__)
        self.assertIs(ui_pages.save_error_text,
                      importlib.import_module("vanta.ui.pages.errors")
                      .save_error_text)

    def test_the_body_gap_is_owned_by_the_header(self):
        class Grid:
            def __init__(self):
                self.options = {}

            def grid(self, **options):
                self.options = options

        widget = Grid()
        returned = PageHeader.body_grid(widget, row=1, column=2,
                                        columnspan=3, sticky="ew", padx=4,
                                        bottom=9)
        self.assertIs(returned, widget)
        self.assertEqual(widget.options["pady"], (T.GAP_ROW, 9))
        self.assertEqual(widget.options["row"], 1)
        self.assertEqual(widget.options["column"], 2)
        self.assertEqual(widget.options["columnspan"], 3)
        self.assertEqual(widget.options["sticky"], "ew")
        self.assertEqual(widget.options["padx"], 4)

    def test_every_grid_page_asks_the_header_for_its_body_gap(self):
        """The first line is the header's contract, not each page's copy."""
        for module_name in ("dashboard", "queue", "playstyles", "history",
                            "logs", "profile", "settings", "debug", "updates"):
            module = importlib.import_module("vanta.ui.pages." + module_name)
            tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
            calls = [node for node in ast.walk(tree)
                     if isinstance(node, ast.Call)
                     and isinstance(node.func, ast.Attribute)
                     and node.func.attr == "body_grid"]
            self.assertTrue(calls,
                            "%s starts its body without the header" % module_name)
            manual = []
            for node in ast.walk(tree):
                # Only the body's first row is the header's contract.  A
                # footer or a note stacked under a card uses pack on purpose;
                # flagging those made every page look like a copied body.
                if (not isinstance(node, ast.Call)
                        or not isinstance(node.func, ast.Attribute)
                        or node.func.attr != "grid"):
                    continue
                for keyword in node.keywords:
                    if keyword.arg != "pady" or not isinstance(
                            keyword.value, ast.Tuple):
                        continue
                    first = keyword.value.elts[0] if keyword.value.elts else None
                    if isinstance(first, ast.Attribute) and first.attr == "GAP_ROW":
                        manual.append(node.lineno)
            self.assertEqual(manual, [],
                             "%s starts its body with a copied gap" % module_name)

    def test_the_app_exports_every_registered_page(self):
        from vanta.ui import app as ui

        exported = set(ui.__all__)
        for _key, page in PAGE_CLASSES:
            self.assertIn(page.__name__, exported)
            self.assertIs(getattr(ui, page.__name__), page)
        # The package is the public surface, and the CLI's --ui branch must
        # resolve it without opening a window.
        from vanta.ui import App, run_ui, selftest_ui
        self.assertIs(App, ui.App)
        self.assertIs(run_ui, ui.run_ui)
        self.assertIs(selftest_ui, ui.selftest_ui)
        with mock.patch.object(ui, "run_ui", return_value=0) as run:
            from vanta.__main__ import main
            self.assertEqual(main(["--ui"]), 0)
            run.assert_called_once()

    def test_the_pages_package_star_exports_the_classes(self):
        namespace = {}
        exec("from vanta.ui.pages import *", namespace)
        for _key, page in PAGE_CLASSES:
            self.assertIs(namespace[page.__name__], page)
        self.assertIs(namespace["save_error_text"], ui_pages.save_error_text)

    def test_the_card_heading_has_one_helper(self):
        profile = (ROOT / "vanta" / "ui" / "pages" / "profile.py").read_text(
            encoding="utf-8")
        settings = (ROOT / "vanta" / "ui" / "pages" / "settings.py").read_text(
            encoding="utf-8")
        self.assertNotIn("def _title(", profile)
        self.assertNotIn("def _title(", settings)
        self.assertIn("card_title(", profile)
        self.assertIn("card_title(", settings)
        self.assertTrue(callable(card_title))
        self.assertTrue((ROOT / "vanta" / "ui" / "pages" / "settings.py").is_file())

    def test_a_map_face_has_one_owner(self):
        """Cards place a square map face; they do not each decode one."""
        names = ("ui_widgets.py", "ui_session_card.py", "ui_queue_cards.py")
        widgets = "".join((ROOT / "vanta" / "ui" / name).read_text(
            encoding="utf-8") for name in names)
        map_face = (ROOT / "vanta" / "ui" / "ui_map.py").read_text(
            encoding="utf-8")
        self.assertIn("class MapThumb", map_face)
        self.assertIn("from .map_sizes import MINI_SIZE, ROW_SIZE", widgets)
        self.assertIn("MINI_SIZE", widgets)
        self.assertIn("ROW_SIZE", widgets)
        self.assertNotIn("app.map_portrait", widgets,
                         "a card still decodes its own map")
        self.assertNotIn("map_tile", widgets,
                         "the old landscape map tile survived")
        self.assertGreaterEqual(widgets.count("MapThumb("), 3)
        self.assertIn("header_map.set_map", widgets)
        self.assertIn("self.map_thumb.set_map", widgets)


if __name__ == "__main__":
    unittest.main()
