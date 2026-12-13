"""The command palette's page list comes from the rail, not a second copy.

The palette used to spell the pages out by hand, and the hand-written list was
missing the Updates page: Ctrl K promised every page and could not open the
one that says what will install on restart. These checks build the command list
with a stand-in app, so they need no window and no Tk root.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui.i18n import STRINGS
from vanta.ui.ui_shell import CommandPalette
from vanta.ui.ui_tokens import NAV


class _App:
    """The calls `build_commands` makes, and nothing else."""

    def __init__(self):
        self.pages = []
        self.checked = 0
        self.modes = []

    def t(self, key, **fmt):
        text = STRINGS[key]["en"]
        return text.format(**fmt) if fmt else text

    def show_page(self, key):
        self.pages.append(key)

    def set_mode(self, key):
        self.modes.append(key)

    def start_update_check(self):
        self.checked += 1

    def start(self):
        pass

    def stop(self):
        pass

    def set_autopick(self, value):
        pass

    def open_logs(self):
        pass

    def open_data(self):
        pass

    def reload_playstyles(self):
        pass

    def open_repo(self):
        pass


def _labels(app):
    palette = SimpleNamespace(app=app)
    return CommandPalette.build_commands(palette)


class PalettePageTest(unittest.TestCase):
    def test_every_rail_page_has_a_palette_command(self):
        app = _App()
        commands = _labels(app)
        labels = [label for label, _hint, _run in commands]
        for key, _icon in NAV:
            expected = "%s %s" % (app.t("palette.open"),
                                  app.t("page.%s.title" % key))
            self.assertIn(expected, labels,
                          "the palette cannot reach the %s page" % key)

    def test_the_updates_page_opens_from_the_palette(self):
        app = _App()
        commands = _labels(app)
        run = next(run for label, _hint, run in commands
                   if label.endswith(" %s" % app.t("page.updates.title")))
        run()
        self.assertEqual(app.pages, ["updates"])

    def test_the_palette_can_ask_for_an_update_check(self):
        app = _App()
        commands = _labels(app)
        label = app.t("palette.check_updates")
        self.assertEqual(sum(1 for text, _hint, _run in commands
                             if text == label), 1)
        run = next(run for text, _hint, run in commands if text == label)
        run()
        self.assertEqual(app.checked, 1)


if __name__ == "__main__":
    unittest.main()
