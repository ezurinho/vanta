"""The play files page says when a read failed and what it still shows.

The folder read runs in a worker. Its error used to be dropped on the floor:
the reload click left the old list on screen with no sentence, and the user
could not tell a slow folder from one that had been refused.
"""
from __future__ import annotations

import os
import tempfile
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the page needs a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core.learning import Learning
from vanta.ui import i18n
from vanta.ui import theme as T
from vanta.ui.pages.playstyles import PlaystylesPage


class _App:
    """The shell calls the page makes while it is built and painted."""

    def __init__(self, selected: str = ""):
        self.playstyle_file = selected
        self.mode_id = "bounty"
        self.learning = None
        self.selected = []

    def t(self, key, **fmt):
        return i18n.tr("en", key, **fmt)

    def open_playstyles(self):
        pass

    def reload_playstyles(self):
        pass

    def import_playstyle(self):
        return None

    def set_playstyle(self, path):
        self.selected.append(path)


class PlaystylesStateTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        self.root.withdraw()
        self.root.attributes("-alpha", 0.0)
        self.root.geometry("+-16000+-16000")
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def tearDown(self):
        self.root.destroy()

    def test_a_failed_reload_keeps_the_list_and_says_why(self):
        page = PlaystylesPage(self.root, _App())
        page._show([{"path": os.path.join(self.folder.name, "one.pyla")}])
        self.assertEqual(page.count.text, "1 file")

        page._loaded(None, OSError("access denied"))

        text = page.note.cget("text")
        self.assertTrue(text.startswith("could not read the folder:"), text)
        self.assertIn("access denied", text)
        self.assertEqual(page.count.text, "1 file",
                         "the last good list was thrown away by the error")

    def test_a_missing_selected_file_is_named(self):
        missing = os.path.join(self.folder.name, "gone.pyla")
        page = PlaystylesPage(self.root, _App(missing))

        page._show([{"path": os.path.join(self.folder.name, "other.pyla")}])

        self.assertEqual(page.note.cget("text"),
                         "the selected file is gone: gone.pyla \u00b7 pick another")

    def test_a_present_selected_file_leaves_the_folder_note(self):
        selected = os.path.join(self.folder.name, "here.pyla")
        with open(selected, "w", encoding="utf-8") as handle:
            handle.write("{}\n")
        page = PlaystylesPage(self.root, _App(selected))

        page._show([{"path": selected}])

        self.assertTrue(page.note.cget("text").startswith("No imports"))
        self.assertEqual(str(page.note.cget("fg")), T.DIM)

    def test_the_playstyle_coach_recommends_from_own_results(self):
        hawk = os.path.join(self.folder.name, "hawk.pyla")
        base = os.path.join(self.folder.name, "base.pyla")
        for path in (hawk, base):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{}\n")
        app = _App(base)
        app.learning = Learning(os.path.join(self.folder.name, "l.json"))
        for _ in range(4):
            app.learning.record("bounty", "piper", 2, 90.0,
                                finished=True, won=True, playstyle="hawk.pyla")
            app.learning.record("bounty", "piper", 0, 90.0,
                                finished=True, won=False, playstyle="base.pyla")
        page = PlaystylesPage(self.root, app)
        page._show([{"path": base}, {"path": hawk}])
        self.assertIn("coach suggests hawk.pyla", page.coach.meta.cget("text"))
        self.assertIn("4-0 (100%)", page.coach.meta.cget("text"))
        self.assertTrue(page.coach.use_btn.winfo_manager())
        self.assertEqual(page.coach._best_path, hawk)
        page.coach._use()
        self.assertEqual(app.selected, [hawk])
        rows = [label.cget("text") for label in page.coach.rows]
        self.assertTrue(any("hawk.pyla" in text and "best" in text
                            for text in rows))
        self.assertTrue(any("base.pyla" in text and "active" in text
                            for text in rows))

    def test_the_playstyle_coach_is_honest_without_decided_matches(self):
        base = os.path.join(self.folder.name, "base.pyla")
        app = _App(base)
        app.learning = Learning(os.path.join(self.folder.name, "l.json"))
        app.learning.record("bounty", "piper", 2, 90.0,
                            playstyle="base.pyla")
        page = PlaystylesPage(self.root, app)
        page._show([{"path": base}])
        self.assertIn("no decided playstyle matches",
                      page.coach.meta.cget("text"))
        self.assertFalse(page.coach.use_btn.winfo_manager())
        self.assertTrue(page.coach.rows)
        self.assertIn("no decided matches",
                      page.coach.rows[0].cget("text"))


if __name__ == "__main__":
    unittest.main()
