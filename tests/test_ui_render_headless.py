"""Render the real window off-screen and fail when its layout collapses.

PrintWindow draws a mapped window into a bitmap even when the window sits
outside the desktop, so this test never shows a window to the user. It is a
Windows test: Linux keeps `test_ui_xvfb.py`, which needs a display server.

The screenshot goes to `build/ui-render/` as a test artifact. The assertions
are geometry (a widget outside its page, a zero-height control, two cards on
top of each other) and pixels (a blank or single-colour frame), so a layout
that breaks fails the test instead of only changing the picture. A window
mapped at the desktop origin with zero alpha is never visible and takes no
focus, and its frame carries the custom canvases too: the start button and
the update pill are in the saved pixels, which is what the copper check
proves. The strip is cropped from that same painted frame, because
PrintWindow on a plain Tk frame draws its background and nothing else.
"""

from __future__ import annotations

import ctypes
import sys
import unittest
from ctypes import byref, sizeof
from ctypes.wintypes import DWORD, LONG
from pathlib import Path
from unittest import mock

try:
    from PIL import Image
except ImportError:  # pragma: no cover - the test extra installs it
    Image = None

IS_WINDOWS = sys.platform == "win32"


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", DWORD), ("biWidth", LONG), ("biHeight", LONG),
        ("biPlanes", ctypes.c_ushort), ("biBitCount", ctypes.c_ushort),
        ("biCompression", DWORD), ("biSizeImage", DWORD),
        ("biXPelsPerMeter", LONG), ("biYPelsPerMeter", LONG),
        ("biClrUsed", DWORD), ("biClrImportant", DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", DWORD * 3)]


def _capture(hwnd: int, width: int, height: int):
    """The window pixels, without mapping it on the desktop."""
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    window_dc = user32.GetWindowDC(hwnd)
    memory_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    gdi32.SelectObject(memory_dc, bitmap)
    try:
        # Flag 0 asks the window to draw itself; flag 2 needs DWM content and
        # returns an all-black frame for a Tk window.
        if not user32.PrintWindow(hwnd, memory_dc, 0):
            raise AssertionError("PrintWindow refused to draw the window")
        info = _BITMAPINFO()
        info.bmiHeader.biSize = sizeof(_BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        buffer = ctypes.create_string_buffer(width * height * 4)
        lines = gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer,
                                byref(info), 0)
        if lines != height:
            raise AssertionError(f"GetDIBits returned {lines} of {height} lines")
        # Tk writes RGB and leaves the alpha byte at zero: drop it instead of
        # treating the whole frame as transparent.
        return Image.frombuffer("RGBA", (width, height), buffer.raw,
                                "raw", "BGRA", 0, 1).convert("RGB")
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(hwnd, window_dc)


CANVAS_ACCENT = "#FF6A3D"   # the start button's copper


@unittest.skipUnless(IS_WINDOWS, "PrintWindow is a Windows API")
@unittest.skipUnless(Image is not None, "Pillow is needed to save the frame")
class HeadlessRenderTest(unittest.TestCase):
    width = 1280
    height = 800

    @staticmethod
    def _close_app_safely(app) -> None:
        # Tk objects must be finalized on the main thread. On CI the garbage
        # collector ran on a worker thread and Tcl aborted with "Tcl_AsyncDelete:
        # async handler deleted by the wrong thread". Collect here, in order;
        # a window a test already destroyed is skipped instead of raising.
        import gc
        import tkinter as tk
        try:
            app.destroy()
        except (tk.TclError, AttributeError):
            pass
        gc.collect()

    def _close_app(self) -> None:
        # The setUp window, never the fresh one a test swapped into self.app.
        self._close_app_safely(self._setUpApp)

    def setUp(self) -> None:
        from vanta.ui import app as ui

        self.ui = ui
        self.artifacts = Path(__file__).resolve().parent.parent / "build" / "ui-render"
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.app = ui.App("bounty", persist=False, hidden=True, language="en")
        self._setUpApp = self.app
        self.addCleanup(self._close_app)
        self.app.overrideredirect(True)
        # The product floor is 1120x700 so a real window never opens smaller
        # than its type. This test forces the documented 360x640 layout, so it
        # drops the floor for the capture only.
        self.app.minsize(1, 1)
        # At the desktop origin with zero alpha: Windows does not compose the
        # paint of a window outside the desktop, and an off-screen window came
        # back as a black frame with no canvases in it.
        self.app.attributes("-alpha", 0.0)
        self.app.geometry(f"{self.width}x{self.height}+0+0")
        self.app.deiconify()
        self._settle()

    def _settle(self, rounds: int = 6) -> None:
        for _ in range(rounds):
            self.app.update()

    def _capture(self, name: str, width: int | None = None,
                 height: int | None = None):
        self._settle()
        width = self.app.winfo_width() if width is None else width
        height = self.app.winfo_height() if height is None else height
        hwnd = ctypes.windll.user32.GetAncestor(self.app.winfo_id(), 2)
        image = _capture(hwnd, width, height)
        path = self.artifacts / f"{name}.png"
        image.save(path)
        self.assertTrue(path.exists(), f"no artifact at {path}")
        return image

    def _capture_widget(self, widget, name: str):
        """A control's own pixels, cropped from the same painted frame.

        PrintWindow on a plain Tk frame draws its background and nothing
        else, so the crop comes from the top-level capture: the strip, its
        start button and its pills are the pixels the player sees.
        """
        self._settle()
        width = widget.winfo_width()
        height = widget.winfo_height()
        hwnd = ctypes.windll.user32.GetAncestor(self.app.winfo_id(), 2)
        frame = _capture(hwnd, self.app.winfo_width(), self.app.winfo_height())
        left = widget.winfo_rootx() - self.app.winfo_rootx()
        top = widget.winfo_rooty() - self.app.winfo_rooty()
        image = frame.crop((left, top, left + width, top + height))
        path = self.artifacts / f"{name}.png"
        image.save(path)
        return image

    def _assert_canvas_layer(self, image, name: str) -> None:
        """A frame that draws its own canvases: colour and the copper accent."""
        colors = image.getcolors(maxcolors=100_000) or []
        # The strip is a flat dark surface with one copper control: a painted
        # frame has a handful of colours, a blank one has one or two.
        self.assertGreater(len(colors), 5,
                           f"{name}: only {len(colors)} colours, the canvas "
                           "layer was not drawn")
        accent = tuple(int(CANVAS_ACCENT[index:index + 2], 16)
                       for index in (1, 3, 5))
        self.assertTrue(
            any(all(abs(pixel[channel] - accent[channel]) <= 12
                    for channel in range(3)) for _count, pixel in colors),
            f"{name}: the start button's copper {CANVAS_ACCENT} is missing")

    def _assert_rendered(self, image, name: str) -> None:
        width, height = image.size
        colors = image.getcolors(maxcolors=100_000) or []
        self.assertGreater(len(colors), 40,
                           f"{name}: only {len(colors)} colours, the frame is blank")
        dominant = max(count for count, _color in colors) / (width * height)
        # The page is dark and the content is a small part of a 1920 frame:
        # 97% black is normal there. Only a truly empty surface, or one with
        # a handful of pixels, is the blank frame this guard exists for.
        self.assertLess(dominant, 0.995,
                        f"{name}: one colour fills {dominant:.0%} of the frame")

    def _assert_within(self, widget, parent, label: str) -> None:
        self.assertTrue(widget.winfo_ismapped(), f"{label} is not mapped")
        left = widget.winfo_rootx() - parent.winfo_rootx()
        top = widget.winfo_rooty() - parent.winfo_rooty()
        self.assertGreaterEqual(left, -1, f"{label} starts left of its parent")
        self.assertGreaterEqual(top, -1, f"{label} starts above its parent")
        self.assertLessEqual(left + widget.winfo_width(),
                             parent.winfo_width() + 1,
                             f"{label} ends right of its parent")
        self.assertLessEqual(top + widget.winfo_height(),
                             parent.winfo_height() + 1,
                             f"{label} ends below its parent")

    def _assert_inside(self, widget, page, label: str) -> None:
        self.assertTrue(widget.winfo_ismapped(), f"{label} is not mapped")
        self.assertGreater(widget.winfo_width(), 1, f"{label} has no width")
        self.assertGreater(widget.winfo_height(), 1, f"{label} has no height")
        left = widget.winfo_rootx() - page.winfo_rootx()
        top = widget.winfo_rooty() - page.winfo_rooty()
        self.assertGreaterEqual(left, -1, f"{label} starts left of the page")
        self.assertGreaterEqual(top, -1, f"{label} starts above the page")
        self.assertLessEqual(left + widget.winfo_width(), page.winfo_width() + 1,
                             f"{label} ends right of the page")
        self.assertLessEqual(top + widget.winfo_height(), page.winfo_height() + 1,
                             f"{label} ends below the page")

    def test_home_renders_and_keeps_its_bands_apart(self) -> None:
        self.app.show_page("home")
        # The update chip only shows when a newer release exists.
        self.app.updates.state.phase = "available"
        self.app.updates.state.pending_version = "9.9.9"
        self.app._paint_update_state()
        self._settle()
        page = self.app.pages["home"]
        for widget, label in ((page.button, "start"), (page.control, "strip"),
                              (page.band, "band"), (page.hero, "hero")):
            self._assert_inside(widget, page, label)
        self.assertGreaterEqual(page.button.winfo_width(), 180)
        self.assertGreater(len(page.button.find_all()), 0,
                           "the start button has nothing drawn on it")
        self._assert_within(page.button, page.control, "start inside the strip")
        self._assert_within(page.pause, page.control, "pause inside the strip")
        strip_bottom = page.control.winfo_rooty() + page.control.winfo_height()
        self.assertLessEqual(strip_bottom, page.band.winfo_rooty() + 2,
                             "the band overlaps the start strip")
        self.assertTrue(self.app.update_pill.winfo_ismapped())
        self.assertEqual(self.app.update_pill.text, "update 9.9.9")
        self.assertTrue(page.update_pill.winfo_ismapped())
        self.assertEqual(page.update_pill.text, "update 9.9.9")
        self._assert_within(page.update_pill, page.control,
                            "update inside the home strip")
        self._assert_rendered(self._capture("home"), "home")
        # The top-level frame misses the custom button canvas; the strip does
        # render, so a control that paints nothing fails here.
        strip = self._capture_widget(page.control, "home-strip")
        self._assert_canvas_layer(strip, "home-strip")

    def test_the_update_pill_only_shows_when_a_newer_release_exists(self) -> None:
        self.app.show_page("home")
        page = self.app.pages["home"]
        for phase in ("idle", "checking", "error"):
            self.app.updates.state.phase = phase
            self.app._paint_update_state()
            self._settle()
            self.assertFalse(self.app.update_pill.winfo_ismapped(), phase)
            self.assertFalse(page.update_pill.winfo_ismapped(), phase)
        self.app.updates.state.phase = "available"
        self.app.updates.state.pending_version = "9.9.9"
        self.app._paint_update_state()
        self._settle()
        self.assertTrue(self.app.update_pill.winfo_ismapped())
        self.assertEqual(self.app.update_pill.text, "update 9.9.9")
        self.assertTrue(page.update_pill.winfo_ismapped())

    def test_the_header_update_button_checks_and_opens_the_page(self) -> None:
        calls = []

        def check():
            calls.append("check")
            return True

        self.app.updates.start_check = check
        self.app.updates.state.phase = "idle"
        self.app.update_button()
        self.assertEqual(calls, ["check"])
        self.assertEqual(self.app.current_page, "updates")

    def test_the_header_update_button_downloads_and_applies(self) -> None:
        calls = []
        self.app.updates.start_download = lambda: calls.append("download") or True
        self.app._apply_staged_update = (
            lambda **kwargs: calls.append(("apply", kwargs)) or True)
        self.app.updates.state.phase = "available"
        self.app.update_button()
        self.assertEqual(calls, ["download"])
        self.app.updates.state.phase = "ready"
        self.app.update_button()
        self.assertEqual(calls[-1], ("apply", {"force": True,
                                                "relaunch": True}))

    def _fresh_app(self, width: int, height: int):
        """A window built at one size, not resized from another.

        PrintWindow can leave parts of the previous layout in the bitmap when
        one window is resized through four sizes, so the artifact looked like
        duplicated bands even when the geometry was correct. A fresh window
        per size keeps the saved frame honest.

        The window is mapped at the desktop origin with zero alpha, not moved
        off-screen: Windows does not compose the paint of a window outside the
        desktop, so the old frame drew the labels and left every canvas black.
        Zero alpha is invisible on screen and takes no focus, and the paint
        path is the same one a player sees.
        """
        app = self.ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(self._close_app_safely, app)
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        # The product floor is 1120x700; this test forces the documented
        # 900x520 and 360x640 layouts, so it drops the floor for the capture.
        app.minsize(1, 1)
        app.geometry(f"{width}x{height}+0+0")
        app.deiconify()
        for _ in range(10):
            app.update()
        return app

    def test_the_home_bands_hold_at_every_required_size(self) -> None:
        for width, height in ((1280, 800), (1920, 1080),
                              (900, 520), (360, 640)):
            with self.subTest(size=f"{width}x{height}"):
                app = self._fresh_app(width, height)
                try:
                    self._check_home_size(width, height, app)
                finally:
                    self._close_app_safely(app)

    def _check_home_size(self, width, height, app) -> None:
        self.app = app
        app.show_page("home")
        app.updates.state.phase = "available"
        app.updates.state.pending_version = "9.9.9"
        app._paint_update_state()
        for _ in range(6):
            app.update()
        page = app.pages["home"]
        self.assertLessEqual(abs(self.app.winfo_width() - width), 2,
                             f"the window did not take {width} px")
        self.assertLessEqual(abs(self.app.winfo_height() - height), 2,
                             f"the window did not take {height} px")
        for widget, label in ((page.button, "start"),
                              (page.control, "strip"),
                              (page.band, "band"),
                              (page.hero, "hero")):
            self._assert_inside(widget, page, label)
        self._assert_within(page.button, page.control,
                            f"start inside the strip at {width}")
        self._assert_within(page.pause, page.control,
                            f"pause inside the strip at {width}")
        # The update action is part of the strip, not only the app
        # header: the deliverable is the button the session starts on.
        self._assert_within(page.update_pill, page.control,
                            f"update inside the strip at {width}")
        # PrintWindow omits custom canvases from the top-level frame,
        # so the saved picture cannot prove the strip paints. These
        # three are canvases: an empty item list or a bbox outside the
        # control is the same failure a blank button would be.
        for widget, label in ((page.update_pill, "update"),
                              (page.pause, "pause"),
                              (page.button, "start")):
            self.assertGreater(len(widget.find_all()), 0,
                               f"{label} canvas is empty at {width}")
            bbox = widget.bbox("all")
            self.assertIsNotNone(bbox,
                                 f"{label} has no painted bbox at {width}")
            # A 1 px border is drawn on the edge and Tk rounds the
            # bbox up; anything past 2 px is a real clip.
            self.assertLessEqual(bbox[2], widget.winfo_width() + 2,
                                 f"{label} paints outside itself at {width}")
        # The inner rows, not only the cards: at 360 the actions
        # leave the left column and share one card with it.
        self._assert_within(page.strip_left, page.control,
                            f"mode column inside the strip at {width}")
        self._assert_within(page.strip_right, page.control,
                            f"actions inside the strip at {width}")
        left_bottom = (page.strip_left.winfo_rooty()
                       + page.strip_left.winfo_height())
        if page._narrow:
            self.assertLessEqual(
                left_bottom, page.strip_right.winfo_rooty() + 1,
                f"the mode column overlaps the actions at {width}")
        update_right = (page.update_pill.winfo_rootx()
                        + page.update_pill.winfo_width())
        self.assertLessEqual(
            update_right, page.pause.winfo_rootx() + 1,
            f"update overlaps pause at {width}")
        cells = list(page._band_cells)
        for cell, _caption in cells:
            self._assert_within(cell, page.band,
                                f"band cell inside the band at {width}")
        if page._narrow:
            first_bottom = (cells[0][0].winfo_rooty()
                            + cells[0][0].winfo_height())
            self.assertLessEqual(
                first_bottom, cells[1][0].winfo_rooty() + 1,
                f"the two band cells overlap at {width}")
        strip_bottom = (page.control.winfo_rooty()
                        + page.control.winfo_height())
        self.assertLessEqual(strip_bottom, page.band.winfo_rooty() + 2,
                             f"the band overlaps the strip at {width}")
        band_bottom = page.band.winfo_rooty() + page.band.winfo_height()
        self.assertLessEqual(band_bottom,
                             page.winfo_rooty() + page.winfo_height(),
                             f"the band runs out of the page at {width}")
        frame = self._capture(f"home-{width}x{height}")
        self._assert_rendered(frame, f"home {width}x{height}")
        # The canvas layer is what the user presses: the copper of
        # Start has to be in the saved frame at every size, not only
        # in the item list.
        self._assert_canvas_layer(frame, f"home {width}x{height}")

    def test_history_renders_its_cards_without_overlap(self) -> None:
        from vanta.ui.pages import history as history_page

        totals = {"sessions": 3, "seconds": 620.0, "frames": 900,
                  "size": 4096, "damaged": 1}
        with mock.patch.object(history_page, "scan_history",
                               return_value=([], totals)):
            self.app.show_page("history")
            page = self.app.pages["history"]
            page.reload()
            self._settle()
            cards = list(page.summary_cards.values())
            for card in cards:
                self._assert_inside(card, page, "summary card")
            for first, second in zip(cards, cards[1:], strict=False):
                first_right = first.winfo_rootx() + first.winfo_width()
                self.assertLessEqual(first_right, second.winfo_rootx() + 1,
                                     "two summary cards overlap")
            self.assertIn("1", page.damaged.cget("text"))
            self._assert_rendered(self._capture("history"), "history")

    def test_settings_renders_without_a_widget_outside_the_page(self) -> None:
        self.app.show_page("settings")
        self._settle()
        page = self.app.pages["settings"]
        self._assert_inside(page.about_note, page, "about note")
        # The dark-theme row is the one control a fresh install may change
        # first: it has to sit inside the session card, under the record row.
        self._assert_inside(page.theme_row, page, "theme row")
        self.assertGreaterEqual(page.theme_row.winfo_rooty(),
                                page.record.winfo_rooty(),
                                "the theme row rides over the record row")
        # 0.7.0: the stop-at-goal toggle sits inside the session card, under
        # the tilt row, and its switch is mapped.
        self._assert_inside(page.goal_stop_row, page, "goal stop row")
        self.assertGreaterEqual(page.goal_stop_row.winfo_rooty(),
                                page.tilt_row.winfo_rooty(),
                                "the goal stop row rides over the tilt row")
        self.assertLessEqual(page.goal_stop_row.winfo_rooty(),
                             page.brawler_row.winfo_rooty(),
                             "the goal stop row is not above the brawler row")
        self.assertTrue(page.goal_stop_toggle.winfo_ismapped())
        self._assert_rendered(self._capture("settings"), "settings")


if __name__ == "__main__":
    unittest.main()
