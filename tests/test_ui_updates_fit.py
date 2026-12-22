"""The Updates page fits its cards at every size, with no overlap.

The page used to paint two cards one pixel tall and a changelog whose Text
asked for 80 columns, so the reading ran under the card's border at a small
window. These checks pin the real geometry on a window that is laid out but
never shown on the desktop.
"""
from __future__ import annotations

import gc
import os
import tempfile
import time
import unittest
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core import resources
from vanta.core.updates import UpdateCheck
from vanta.ui import app as ui
from vanta.ui import i18n
from vanta.ui import theme as T

if os.environ.get("VANTA_TK") != "1":
    raise unittest.SkipTest("set VANTA_TK=1 to run the Tk window tests")

SIZES = ((900, 600), (1280, 720), (1600, 900))


def rect(widget):
    return (widget.winfo_rootx(), widget.winfo_rooty(),
            widget.winfo_width(), widget.winfo_height())


def inside(child, parent, tolerance=1):
    cx, cy, cw, ch = rect(child)
    px, py, pw, ph = rect(parent)
    return (cx >= px - tolerance and cy >= py - tolerance
            and cx + cw <= px + pw + tolerance
            and cy + ch <= py + ph + tolerance)


def overlaps(first, second):
    ax, ay, aw, ah = rect(first)
    bx, by, bw, bh = rect(second)
    if aw <= 0 or ah <= 0 or bw <= 0 or bh <= 0:
        return False
    return not (ax + aw <= bx or bx + bw <= ax
                or ay + ah <= by or by + bh <= ay)


class UpdatesFitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = mock.patch.dict(os.environ,
                                    {"LOCALAPPDATA": self.tmp.name})
        self._old.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS))

    def tearDown(self):
        self._old.stop()
        self.tmp.cleanup()
        gc.collect()

    @staticmethod
    def _window(size):
        app = ui.App(None, persist=False, hidden=True, language="en")
        app.minsize(1, 1)   # these checks pin their own size, not the floor
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("%dx%d+-16000+-16000" % size)
        app.deiconify()
        app.update()
        app.show_page("updates")
        return app

    @staticmethod
    def _settle(app, page, seconds=3.0):
        """Pump Tk until the packed facts card has its content's height."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            app.update_idletasks()
            app.update()
            if page.status_panel.winfo_height() > 20:
                return
            time.sleep(0.01)
        raise AssertionError("the updates page never fitted its cards")

    def test_the_two_shapes_fold_on_the_page_width(self):
        for size, folded in (((900, 600), True),
                             ((1280, 720), False),
                             ((1600, 900), False)):
            app = self._window(size)
            try:
                page = app.pages["updates"]
                self._settle(app, page)
                self.assertEqual(page._folded, folded, size)
            finally:
                app.destroy()

    def test_no_card_or_button_leaves_its_frame_at_three_sizes(self):
        for size in SIZES:
            app = self._window(size)
            try:
                page = app.pages["updates"]
                self._settle(app, page)
                canvas = page.changes_panel._canvas
                status = page.status_panel._canvas
                self.assertTrue(inside(page.status_panel, page), size)
                self.assertTrue(inside(page.changes_panel, page), size)
                self.assertTrue(inside(page.changelog, canvas),
                                "the reading left its card at %s" % (size,))
                self.assertTrue(inside(page.action_button, status), size)
                self.assertTrue(inside(page.mode_notify, status), size)
                self.assertTrue(inside(page.mode_stage, status), size)
                self.assertTrue(inside(page.mode_hint, status), size)
                self.assertFalse(overlaps(page.status_panel,
                                          page.changes_panel), size)
                self.assertGreater(page.changelog.winfo_width(), 40, size)
                self.assertGreater(page.changelog.winfo_height(), 40, size)
            finally:
                app.destroy()

    def test_the_changelog_text_does_not_ask_for_its_old_80_by_24(self):
        app = self._window((900, 600))
        try:
            page = app.pages["updates"]
            self._settle(app, page)
            self.assertEqual(int(page.changelog.cget("width")), 1)
            self.assertEqual(int(page.changelog.cget("height")), 1)
            self.assertEqual(str(page.changelog.cget("wrap")), "word")
        finally:
            app.destroy()

    def test_every_sentence_wraps_to_the_facts_card(self):
        for size in ((900, 600), (1280, 720)):
            app = self._window(size)
            try:
                page = app.pages["updates"]
                self._settle(app, page)
                room = page.status_panel._canvas.winfo_width() \
                    - 2 * page.status_panel.pad
                self.assertEqual(int(page.note.cget("wraplength")), room)
                self.assertEqual(int(page.mode_hint.cget("wraplength")), room)
            finally:
                app.destroy()

    def test_an_error_grows_the_card_instead_of_leaving_it(self):
        app = self._window((1280, 720))
        try:
            page = app.pages["updates"]
            self._settle(app, page)
            before = page.status_panel.winfo_height()
            page.app.updates.state.phase = "error"
            page.app.updates.state.error = (
                "could not reach github: the connection timed out after "
                "eight seconds while reading the latest release")
            page.render()
            self._settle(app, page)
            self.assertTrue(page.note.winfo_ismapped())
            self.assertTrue(inside(page.note, page.status_panel._canvas))
            self.assertGreater(page.status_panel.winfo_height(), before)
            self.assertTrue(inside(page.action_button,
                                   page.status_panel._canvas))
            self.assertFalse(overlaps(page.status_panel,
                                      page.changes_panel))
        finally:
            app.destroy()

    def test_the_changelog_is_a_single_known_font(self):
        app = self._window((1280, 720))
        try:
            page = app.pages["updates"]
            self._settle(app, page)
            self.assertEqual(str(page.changelog.cget("font")),
                             str(T.font(T.SMALL)))
            self.assertEqual(T.font(T.SMALL).actual("family"), T.family())
        finally:
            app.destroy()

    def test_the_short_labels_are_lowercase(self):
        keys = ("updates.button", "updates.button_checking",
                "updates.button_error", "updates.status",
                "updates.changes", "updates.check",
                "updates.download", "updates.restart", "updates.mode",
                "updates.mode.notify", "updates.mode.stage",
                "updates.state.idle", "updates.state.available",
                "updates.state.downloading", "updates.state.ready",
                "updates.state.error", "updates.no_changelog",
                "updates.ready_note", "updates.downloading_note",
                "updates.mode.hint")
        for key in keys:
            text = i18n.tr("en", key)
            first = text.lstrip()[:1]
            self.assertTrue(first.islower(),
                            "%s reads %r" % (key, text))

    def test_the_policy_label_names_the_active_mode(self):
        app = self._window((1280, 720))
        try:
            page = app.pages["updates"]
            self._settle(app, page)
            # The default policy can change. The label must name the mode
            # that is active, and both controls stay usable.
            for mode in ("notify", "stage"):
                app.set_update_mode(mode)
                page.render()
                text = page.policy_label.cget("text")
                self.assertIn(i18n.tr("en", "updates.mode." + mode), text)
                self.assertTrue(page.mode_notify._enabled)
                self.assertTrue(page.mode_stage._enabled)
        finally:
            app.destroy()

    def test_the_page_has_no_second_check_button_in_its_header(self):
        app = self._window((1280, 720))
        try:
            page = app.pages["updates"]
            self.assertFalse(hasattr(page, "check_button"))
            self.assertEqual(page.header.right.winfo_children(), [])
        finally:
            app.destroy()

    def test_a_ready_update_is_applied_once_on_launch(self):
        app = self._window((1280, 720))
        real_destroy = app.destroy
        try:
            app._auto_update = True
            app.updates.mode = "stage"
            app.updates.state.phase = "ready"
            calls, closed = [], []
            app._apply_staged_update = lambda **kwargs: calls.append(kwargs) \
                or True
            app.destroy = lambda: closed.append(True)
            app._maybe_apply_update()
            app._maybe_apply_update()
            self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0]["force"])
            self.assertEqual(len(closed), 1)
        finally:
            real_destroy()

    def test_the_notes_link_is_a_translated_keyboard_control(self):
        app = self._window((1280, 720))
        try:
            page = app.pages["updates"]
            self._settle(app, page)
            self.assertEqual(page.notes_link.text,
                             i18n.tr("en", "updates.notes"))
            self.assertNotEqual(page.notes_link.text, "updates.notes")
            self.assertEqual(str(page.notes_link.cget("takefocus")), "1")
            self.assertTrue(page.notes_link.bind("<space>"))
        finally:
            app.destroy()

    def test_an_empty_changelog_shows_the_empty_state_and_hides_the_bar(self):
        app = self._window((1280, 720))
        try:
            page = app.pages["updates"]
            self._settle(app, page)
            self.assertTrue(page.empty.place_info())
            self.assertEqual(page.changelog.get("1.0", "end").strip(), "")
            self.assertEqual(page.progress.winfo_manager(), "")
            app.updates.state.check = UpdateCheck(
                current="0.7.9", version="0.8.0", available=True,
                published="2026-12-22", changelog="## fixed\n- a real note",
                release_url="https://example.invalid")
            app.updates.state.phase = "available"
            page.render()
            self._settle(app, page)
            self.assertFalse(page.empty.place_info())
            self.assertIn("a real note", page.changelog.get("1.0", "end"))
            app.updates.state.phase = "downloading"
            app.updates.state.progress = 0.4
            page.render()
            self._settle(app, page)
            self.assertEqual(page.progress.winfo_manager(), "pack")
        finally:
            app.destroy()

    def test_the_rail_keeps_every_row_at_a_short_size(self):
        app = self._window((900, 600))
        try:
            app.update_idletasks()
            app.update()
            rail = app.nav["updates"].master
            # Simple is the default: only the rows it shows are packed into
            # the rail, the rest stay out of it on purpose. Every packed row
            # must sit inside the rail; turning advanced puts them all back.
            hidden = [key for key, item in app.nav.items()
                      if not item.winfo_ismapped()]
            self.assertTrue(hidden, "simple mode hides the advanced rail rows")
            for key, item in app.nav.items():
                if key in hidden:
                    continue
                self.assertTrue(inside(item, rail),
                                "the %s row left the rail" % key)
            self.assertTrue(inside(app.rail_state, rail),
                            "the version card left the rail")
            for child in rail.winfo_children():
                if not child.winfo_ismapped():
                    continue
                self.assertLessEqual(
                    child.winfo_y() + child.winfo_height(),
                    rail.winfo_height(),
                    "the rail cut %s" % child.winfo_name())
        finally:
            app.destroy()
        # Advanced brings every row back. At the product floor (1120x700) the
        # full rail fits; 900x600 is below the floor and only simple fits.
        app = self._window((1120, 700))
        try:
            app.toggle_ui_mode()
            app.update_idletasks()
            app.update()
            rail = app.nav["updates"].master
            for key, item in app.nav.items():
                self.assertTrue(item.winfo_ismapped(),
                                "the %s row is hidden in advanced" % key)
                self.assertTrue(inside(item, rail),
                                "the %s row left the rail in advanced" % key)
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
