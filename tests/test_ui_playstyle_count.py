"""The playstyles header counts the files the folder really holds.

The list answers "which", not "how many": a folder with one file and a
folder with twenty looked the same at the top of the page.
"""
from __future__ import annotations

import os
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui import i18n
from vanta.ui.pages.playstyles import PlaystylesPage


class _App:
    """The shell calls the page makes while it is built and shown."""

    playstyle_file = ""

    def t(self, key, **fmt):
        return i18n.tr("en", key, **fmt)

    def open_playstyles(self):
        pass

    def reload_playstyles(self):
        pass

    def import_playstyle(self):
        return None


class PlaystyleCountTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        self.root.withdraw()
        self.root.attributes("-alpha", 0.0)
        self.root.geometry("+-16000+-16000")

    def tearDown(self):
        self.root.destroy()

    def test_the_header_counts_the_files_it_lists(self):
        page = PlaystylesPage(self.root, _App())
        first = os.path.join("a", "one.pyla")
        second = os.path.join("b", "two.pyla")

        page._show([{"path": first}, {"path": second}])
        self.assertEqual(page.count.text, "2 files")

        page._show([{"path": first}])
        self.assertEqual(page.count.text, "1 file")

        page._show([])
        self.assertEqual(page.count.text, "0 files")


if __name__ == "__main__":
    unittest.main()
