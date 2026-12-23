"""Regression tests for the desktop shell.

They need a real Tk; on a headless machine they skip instead of failing.
The two bugs these pin: the saved mode was overwritten on launch, and a
frame without a player crashed the radar.
"""
from __future__ import annotations

import gc
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import weakref
from types import SimpleNamespace
from unittest import mock

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta import gui
from vanta.core import dpi, history, live, mapdata, modes, resources
from vanta.core import runner as runner_module
from vanta.core.brawlers import ROSTER
from vanta.core.learning import Learning
from vanta.ui import app as ui
from vanta.ui import i18n, theme, ui_engine, ui_map, ui_tokens
from vanta.ui.pages import PAGE_CLASSES
from vanta.ui.pages import history as history_page
from vanta.ui.pages import playstyles as playstyles_page

# One Tk interpreter for the whole module.
#
# The 213 windowed checks belong to a windowed pass.  The daily suite must
# show no window, so the file skips unless the caller asks for it.  Before
# this guard the full suite hung here for tens of minutes while the app under
# test kept a Toplevel alive.
if os.environ.get("VANTA_TK") != "1":
    raise unittest.SkipTest("set VANTA_TK=1 to run the Tk window tests")

# One Tk interpreter for the whole module.  The app under test is itself a
# tk.Tk, so the old _window created a second interpreter per test: 205 tests
# kept hundreds of Tcl interpreters alive and the file slowed down until the
# full suite looked hung.  The shared root only carries the scaling that Tk
# keeps process-wide; the app keeps its own interpreter and is destroyed per
# test.  A headless machine still skips at the import above.
_SHARED_ROOT = None


def shared_root():
    global _SHARED_ROOT
    if _SHARED_ROOT is None:
        _SHARED_ROOT = tk.Tk()
        _SHARED_ROOT.withdraw()
    return _SHARED_ROOT


def luminance(color: str) -> float:
    """WCAG relative luminance of a `#rrggbb` colour."""

    def linear(at):
        channel = int(color[at:at + 2], 16) / 255.0
        return (channel / 12.92 if channel <= 0.04045
                else ((channel + 0.055) / 1.055) ** 2.4)

    return 0.2126 * linear(1) + 0.7152 * linear(3) + 0.0722 * linear(5)


def contrast(fg: str, bg: str) -> float:
    """The WCAG contrast ratio of two colours, from 1:1 to 21:1."""
    high, low = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _tk_available():
    try:
        root = tk.Tk()
        root.withdraw()
        root.destroy()
        return True
    except Exception:
        return False

TK = _tk_available()

def _frame(player=(100.0, 100.0)):
    return {
        "type": "frame", "session": 1, "fps": 60.0, "frames": 10, "actions": 4,
        "errors": 0, "uptime": 0.5, "stage": "match", "player": player,
        "enemies": [(200.0, 200.0)], "teammates": [], "aim": (150.0, 120.0),
        "ball": None, "gems": [], "safes": [], "zone": None,
        "objective": (300.0, 300.0), "urgency": 0.6, "distance": 4.2,
        "threat": 0.2, "pressure": 1.1, "range": 320.0, "move": (1, 0),
        "goals": 0, "gem_count": 0, "hp": 1.0, "ammo": 1.0, "super": 0.0,
        "clock": 120.0, "match_len": 150.0,
    }

class LaunchTest(unittest.TestCase):
    def test_no_mode_override_lets_the_saved_mode_win(self):
        with mock.patch.object(ui, "run_ui", return_value=0) as run:
            self.assertEqual(gui.main([]), 0)
        self.assertIsNone(run.call_args[0][0])

    def test_background_starts_hidden_then_minimised(self):
        calls = []

        class FakeApp:
            def __init__(self, mode_id, hidden=False):
                calls.append(("init", mode_id, hidden))
            def attributes(self, name, value):
                calls.append(("attr", name, value))
            def update(self):
                calls.append(("update",))
            def winfo_id(self):
                return 31337
            def iconify(self):
                calls.append(("iconify",))
            def deiconify(self):
                calls.append(("deiconify",))
            def start_update_check(self):
                # The background launch asks for the update feed after the
                # window exists; the double has to answer the same call.
                calls.append(("update_check",))
            def mainloop(self):
                calls.append(("mainloop",))

        class FakeUser32:
            def __init__(self):
                self.calls = []
            def GetForegroundWindow(self):
                return 424242
            def GetParent(self, hwnd):
                return 777
            def ShowWindow(self, hwnd, cmd):
                self.calls.append(("show", hwnd, cmd))
            def SetForegroundWindow(self, hwnd):
                self.calls.append(("focus", hwnd))

        user32 = FakeUser32()
        with mock.patch.object(ui, "App", FakeApp), \
                mock.patch.object(ui.ctypes, "windll", mock.Mock(user32=user32),
                                  create=True):
            self.assertEqual(ui.run_ui("heist", background=True), 0)
        self.assertIn(("init", "heist", True), calls)
        self.assertIn(("show", 777, 7), user32.calls)
        self.assertIn(("focus", 424242), user32.calls)
        self.assertEqual(calls[-1], ("mainloop",))

@unittest.skipUnless(TK, "tkinter needs a display")
class ShellTest(unittest.TestCase):
    @staticmethod
    def _wait_photos(app, page, seconds=3.0):
        """Pump Tk until the chunked face loader has filled the grid."""
        deadline = time.monotonic() + seconds
        while (time.monotonic() < deadline
               and not all(card._photo_loaded for card in page.cards)):
            app.update()
            time.sleep(0.005)

    @staticmethod
    def _laid_out(size=(1120, 700), language="en"):
        """A window the app lays out without showing it on the desktop.

        Transparent, off the screen and undecorated: the pages are mapped
        and measured, and no window appears for the user.
        """
        app = ui.App("bounty", persist=False, hidden=True, language=language)
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("%dx%d+-16000+-16000" % size)
        app.deiconify()
        app.update()
        return app

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        # Collect a destroyed Tk root in the same thread that built it; a later
        # heavy test can otherwise trigger its finalizer at an unsafe moment.
        import gc
        gc.collect()

    def test_the_app_builds_exactly_the_page_registry(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            self.assertEqual(tuple(app.pages),
                             tuple(key for key, _page in PAGE_CLASSES))
        finally:
            app.destroy()

    def test_a_history_page_does_not_say_empty_while_it_scans(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            page = app.pages["history"]
            release = threading.Event()
            real = history.scan_history

            def slow(limit=7, cancel=None):
                release.wait(1.0)
                return real(limit=limit)

            history.clear_cache()
            with tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history_page, "scan_history",
                                      side_effect=slow):
                app.show_page("history")
                app.update()
                self.assertEqual(page.empty.winfo_manager(), "")
                self.assertEqual(page.loading.winfo_manager(), "pack")
                release.set()
                deadline = time.monotonic() + 2.0
                while page.jobs.busy and time.monotonic() < deadline:
                    app.update()
                    time.sleep(0.005)
                app.update()
                self.assertEqual(page.loading.winfo_manager(), "")
                self.assertEqual(page.empty.winfo_manager(), "pack")
        finally:
            app.destroy()
        history.clear_cache()

    def test_a_playstyle_page_paints_the_row_its_worker_found(self):
        entry = {"path": os.path.join(os.getcwd(), "one.pyla"),
                 "bundled": True, "name": "One", "description": "d",
                 "author": "a", "date": "", "size": 10}
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            page = app.pages["playstyles"]
            with mock.patch.object(playstyles_page, "list_playstyles",
                                   return_value=[entry]):
                app.show_page("playstyles")
                app.update()
                deadline = time.monotonic() + 2.0
                while page.jobs.busy and time.monotonic() < deadline:
                    app.update()
                    time.sleep(0.005)
                app.update()
            self.assertEqual(len(page.rows), 1)
            self.assertFalse(page.empty.place_info())
        finally:
            app.destroy()

    def test_the_saved_mode_survives_launch(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     mode="gem_grab", record=False))
        app = ui.App(None, persist=True, hidden=True)
        try:
            app.update_idletasks()
            self.assertEqual(app.mode_id, "gem_grab")
            self.assertFalse(app.recording)
            self.assertEqual(resources.load_settings()["mode"], "gem_grab")
        finally:
            app.destroy()

    def test_a_fresh_install_opens_in_english(self):
        """The shell's default is English: a window without a saved choice
        (and without a forced language) opens in English, not in Spanish."""
        app = ui.App(None, persist=True, hidden=True)
        try:
            app.update_idletasks()
            self.assertEqual(app.language, "en")
            self.assertEqual(app.status_pill.text, "idle")
            self.assertEqual(app.title_lbl.cget("text"), "home")
        finally:
            app.destroy()

    def test_the_first_paint_only_offers_a_session_that_can_start(self):
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            app.update_idletasks()
            self.assertTrue(app.session_card.start_btn._enabled)
            self.assertFalse(app.session_card.pause_btn._enabled)
            self.assertFalse(app.session_card.stop_btn._enabled)
            self.assertNotIn("P to pause",
                             app.session_card.space_hint.cget("text"))
            self.assertEqual(app.session_card.badge.winfo_manager(), "")
            self.assertEqual(app.situation_card.badge.winfo_manager(), "")
            self.assertIn("pressure \u2014",
                          app.situation_card.footer.cget("text"))
            # Starting a session clears the card through set_idle: that
            # path must not bring the invented 0.0 back.
            app.situation_card.set_idle()
            self.assertIn("pressure \u2014",
                          app.situation_card.footer.cget("text"))
            self.assertNotIn("Pressure 0.0",
                             app.situation_card.footer.cget("text"))
        finally:
            app.destroy()

    def test_a_launch_override_does_not_become_the_default(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, mode="gem_grab"))
        app = ui.App("heist", persist=True, hidden=True)
        try:
            self.assertEqual(app.mode_id, "heist")
            app._save()          # what closing the window does
            self.assertEqual(resources.load_settings()["mode"], "gem_grab")
        finally:
            app.destroy()

    def test_auto_next_setting_round_trips(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, auto_next=False))
        loaded = resources.load_settings()
        self.assertFalse(loaded["auto_next"])
        self.assertEqual(loaded["auto_next_mode"], "off")
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, auto_next=True))
        loaded = resources.load_settings()
        self.assertTrue(loaded["auto_next"])
        self.assertEqual(loaded["auto_next_mode"], "next")
        for mode in ("off", "next", "rematch"):
            resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                         auto_next_mode=mode))
            loaded = resources.load_settings()
            self.assertEqual(loaded["auto_next_mode"], mode)
            self.assertEqual(loaded["auto_next"], mode != "off")

    def test_settings_cycle_switches_auto_next_flow_and_saves(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     auto_next_mode="next"))
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            app.show_page("settings")
            app.update()
            page = app.pages["settings"]
            self.assertEqual(app.auto_next_mode, "next")
            self.assertEqual(page.next_button.text, "next match")
            page.next_button.invoke()
            app.update()
            self.assertEqual(app.auto_next_mode, "rematch")
            self.assertTrue(app.auto_next)
            self.assertEqual(page.next_button.text, "rematch")
            page.next_button.invoke()
            app.update()
            self.assertEqual(app.auto_next_mode, "off")
            self.assertFalse(app.auto_next)
            self.assertEqual(page.next_button.text, "off")
            stored = resources.load_settings()
            self.assertEqual(stored["auto_next_mode"], "off")
            self.assertFalse(stored["auto_next"])
            page.next_button.invoke()
            app.update()
            self.assertEqual(app.auto_next_mode, "next")
            self.assertEqual(resources.load_settings()["auto_next_mode"], "next")
        finally:
            app.destroy()

    def test_the_brawlers_page_pins_and_starts_with_the_pick(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, mode="bounty",
                                     autopick=True, pinned=""))
        app = ui.App(None, persist=True, hidden=True, language="en")
        try:
            app.update()
            page = app.pages["brawlers"]
            self.assertEqual(len(page.cards), len(ui.ROSTER))
            self.assertEqual(app.pick.brawler.role, "sniper")

            self.assertGreater(app.pick.match, 0)
            self.assertLess(app.pick.match, 100)
            self.assertEqual(page.match.cget("text"), "%d%%" % app.pick.match)

            app.set_pinned("bull")
            self.assertTrue(app.pick.pinned)
            self.assertEqual(app.pick.id, "bull")
            self.assertEqual(page.badge.text, "pinned")
            self.assertEqual(app.session_card.brawler.cget("text"), "Bull")
            self.assertEqual(resources.load_settings()["pinned"], "bull")

            app.show_page("dashboard")
            app.start()
            for _ in range(60):
                app.update()
                if app.snaps:
                    break
                time.sleep(0.01)
            self.assertEqual(app.runner.brawler, "bull")
            self.assertEqual(app.snaps[-1]["brawler"], "bull")
            app.stop()

            app.set_pinned("bull")          # the same card again clears it
            self.assertFalse(app.pick.pinned)
            self.assertEqual(app.pick.brawler.role, "sniper")
            self.assertEqual(resources.load_settings()["pinned"], "")
        finally:
            app.destroy()

    def test_auto_pick_off_falls_back_to_bull_and_is_remembered(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            app.set_autopick(False)
            self.assertTrue(app.pick.manual)
            self.assertEqual(app.pick.id, "bull")
            self.assertEqual(app.session_card.brawler.cget("text"), "Bull")
            self.assertFalse(resources.load_settings()["autopick"])

            app.start()
            for _ in range(60):
                app.update()
                if app.snaps:
                    break
                time.sleep(0.01)
            self.assertEqual(app.runner.brawler, "bull")
            app.stop()

            app.set_autopick(True)
            self.assertEqual(app.pick.brawler.role, "sniper")
        finally:
            app.destroy()

    def test_a_mode_change_restarts_with_the_new_pick(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
        try:
            app.start()
            for _ in range(60):
                app.update()
                if app.snaps:
                    break
                time.sleep(0.01)
            first = app.runner
            self.assertEqual(first.brawler, app.pick.id)

            app.set_mode("bounty")
            # A stop is asynchronous: the next session starts after the old
            # one has left, not beside a thread still reading the source.
            for _ in range(120):
                app.update()
                if app.runner is not None and app.runner is not first:
                    break
                time.sleep(0.01)
            self.assertIsNot(app.runner, first)
            self.assertEqual(app.runner.brawler, app.pick.id)
            self.assertEqual(app.pick.brawler.role, "sniper")
            app.stop()
            for _ in range(120):
                app.update()
                if app.runner is None:
                    break
                time.sleep(0.01)
            self.assertIsNone(app.runner,
                              "Stop after a mode change restarted the mode")
        finally:
            app.destroy()

    def test_a_launch_override_follows_its_recommended_playstyle(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     mode="brawl_ball",
                                     playstyle="ball_hawk.pyla"))
        app = ui.App("showdown_solo", persist=False, hidden=True)
        try:
            self.assertEqual(app.mode_id, "showdown_solo")
            self.assertEqual(os.path.basename(app.playstyle_file), "universal.pyla")
        finally:
            app.destroy()

    def test_selecting_the_active_mode_does_not_restart_a_runner(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            app.start()
            for _ in range(60):
                app.update()
                if app.snaps:
                    break
                time.sleep(0.01)
            first = app.runner
            app.set_mode("bounty")
            self.assertIs(app.runner, first)
            app.stop()
        finally:
            app.destroy()

    def test_restart_relaunches_the_frozen_binary(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            with mock.patch("sys.frozen", True, create=True), \
                    mock.patch.object(ui.sys, "executable", "VANTA.exe"), \
                    mock.patch.object(ui.subprocess, "Popen") as popen, \
                    mock.patch.object(app, "destroy") as destroy:
                app.restart_app()
            popen.assert_called_once()
            self.assertEqual(popen.call_args.args[0], ["VANTA.exe"])
            destroy.assert_called_once()
        finally:
            app.destroy()

    def test_restart_goes_through_the_launcher_when_it_exists(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            with mock.patch("sys.frozen", True, create=True), \
                    mock.patch.object(ui.sys, "executable", "VANTA.exe"), \
                    mock.patch("vanta.core.launcher.launcher_exe",
                               return_value="VANTA-Launcher.exe"), \
                    mock.patch("vanta.ui.app.os.path.isfile",
                               return_value=True), \
                    mock.patch("vanta.core.updates.exe_looks_valid",
                               return_value=True), \
                    mock.patch.object(ui.subprocess, "Popen") as popen, \
                    mock.patch.object(app, "destroy") as destroy:
                app.restart_app()
            self.assertEqual(popen.call_args.args[0], ["VANTA-Launcher.exe"])
            destroy.assert_called_once()
        finally:
            app.destroy()

    def test_selecting_the_active_mode_still_applies_its_recommendation(self):
        app = ui.App("showdown_solo", persist=False, hidden=True)
        try:
            app.playstyle_file = resources.resolve_playstyle("ball_hawk.pyla")
            app.settings["playstyle"] = "ball_hawk.pyla"
            app.set_mode("showdown_solo")
            self.assertEqual(os.path.basename(app.playstyle_file), "universal.pyla")
        finally:
            app.destroy()

    def test_a_mode_change_clears_the_pin_and_keeps_the_universal_playstyle(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
        try:
            app.playstyle_file = resources.resolve_playstyle("universal.pyla")
            app.settings["playstyle"] = "universal.pyla"
            app.set_pinned("bull")
            self.assertTrue(app.pick.pinned)

            app.set_mode("showdown_solo")
            self.assertEqual(app.pinned, "")
            self.assertFalse(app.pick.pinned)
            self.assertEqual(os.path.basename(app.playstyle_file), "universal.pyla")
            self.assertEqual(app.pick.id, app.picker.best("showdown_solo")[2].id)

            app.set_mode("brawl_ball")
            # The owner's file is never replaced by a mode switch: every
            # mode runs the universal playstyle in this build.
            self.assertEqual(os.path.basename(app.playstyle_file), "universal.pyla")
            self.assertEqual(app.pick.id, app.picker.best("brawl_ball")[2].id)
        finally:
            app.destroy()

    def test_language_choice_is_saved_for_the_next_window(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS))
        app = ui.App(None, persist=True, hidden=True, language="en")
        try:
            app.set_language("pt")
        finally:
            app.destroy()
        self.assertEqual(resources.load_settings()["language"], "pt")

        reopened = ui.App(None, persist=False, hidden=True)
        try:
            self.assertEqual(reopened.language, "pt")
        finally:
            reopened.destroy()

    def test_a_forced_language_reaches_the_page_header(self):
        app = ui.App("bounty", persist=False, hidden=True, language="pt")
        try:
            app.show_page("queue")
            self.assertEqual(app.title_lbl.cget("text"), "modos")
            self.assertEqual(app.t("nav.settings"), "configura\u00e7\u00f5es")
        finally:
            app.destroy()

    def test_auto_off_beats_a_pin_and_a_tap_turns_it_back_on(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, mode="bounty",
                                     autopick=False, pinned="piper"))
        app = ui.App(None, persist=True, hidden=True)
        try:
            self.assertFalse(app.autopick)
            self.assertEqual(app.pinned, "")
            app._save()
            self.assertEqual(resources.load_settings()["pinned"], "")
            self.assertTrue(app.pick.manual)
            self.assertEqual(app.pick.id, "bull")

            app.set_pinned("piper")      # a tap is a deliberate choice
            self.assertTrue(app.autopick)
            self.assertTrue(app.pick.pinned)
            self.assertEqual(app.pick.id, "piper")

            app.set_autopick(False)      # off clears the pin and plays Bull
            self.assertEqual(app.pinned, "")
            self.assertTrue(app.pick.manual)
            self.assertEqual(app.pick.id, "bull")
            self.assertEqual(resources.load_settings()["pinned"], "")
        finally:
            app.destroy()

    def test_brawlers_grid_fits_at_the_supported_minimum(self):
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            app.show_page("brawlers")
            app.update()
            page = app.pages["brawlers"]
            # All 109 cards exist and the viewport scrolls: the last one is
            # reachable at the same 700 px without shrinking the grid onto
            # itself or clipping its final row.
            self.assertGreater(page.roster.winfo_reqheight(),
                               page.roster_view.winfo_height())
            before = page.roster_view.yview()
            page.roster_view.event_generate("<MouseWheel>", delta=-120)
            app.update()
            self.assertGreater(page.roster_view.yview()[0], before[0],
                               "the wheel over the empty viewport did nothing")
            page.roster_view.yview_moveto(1.0)
            app.update()
            last = page.cards[-1]
            bottom = (last.winfo_rooty() - page.roster_view.winfo_rooty()
                      + last.winfo_height())
            self.assertLessEqual(bottom, page.roster_view.winfo_height() + 2)
            self.assertIsNotNone(page.roster_view.bbox("all"))
        finally:
            app.destroy()

    def test_brawler_header_names_the_live_roster_count(self):
        for code in ("en", "es", "pt"):
            app = ui.App("bounty", persist=False, hidden=True, language=code)
            try:
                words = app.pages["brawlers"].header.sub.cget("text")
                self.assertEqual(words, app.t("page.brawlers.sub",
                                               n=len(ROSTER)))
                self.assertIn(str(len(ROSTER)), words)
                self.assertNotIn("{n}", words)
            finally:
                app.destroy()

    def test_the_dashboard_radar_has_its_idle_rings(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            radar = app.pages["dashboard"].situation.radar
            ovals = [item for item in radar.find_all()
                     if radar.type(item) == "oval"]
            lines = [item for item in radar.find_all()
                     if radar.type(item) == "line"]
            self.assertGreaterEqual(len(ovals), 5)
            self.assertGreaterEqual(len(lines), 2)
            self.assertEqual(radar.state, {})
        finally:
            app.destroy()

    def test_the_home_has_no_sandbox_promise_under_start(self):
        # Start now opens the real route: Home must not promise a simulation.
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            texts = []

            def walk(widget):
                for child in widget.winfo_children():
                    try:
                        texts.append(str(child.cget("text")))
                    except Exception:
                        pass
                    walk(child)

            walk(app.pages["home"])
            joined = " ".join(texts).lower()
            self.assertNotIn("sandbox", joined)
            self.assertNotIn("does not open", joined)
            self.assertNotIn("preview on this machine", joined)
        finally:
            app.destroy()

    def test_closing_the_app_releases_the_roster_faces(self):
        app = ui.App("bounty", persist=False, hidden=True)
        closed = False
        try:
            card = app.pages["brawlers"].cards[0]
            card.load_photo()
            self.assertIsNotNone(card._photo)
            app.destroy()
            closed = True
            self.assertIsNone(card._photo)
        finally:
            if not closed:
                app.destroy()

    def test_settings_fits_at_the_supported_minimum(self):
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            # Fully transparent and off the desktop: laying out the page must
            # never make a window appear on the user's screen.
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            self.assertLessEqual(app.winfo_x(), -8000)
            app.show_page("settings")
            app.update()
            page = app.pages["settings"]
            self.assertGreaterEqual(page.left.winfo_height(),
                                    page.left.winfo_reqheight())
            self.assertGreaterEqual(page.right.winfo_height(),
                                    page.right.winfo_reqheight())
            self.assertIn("%d%% match" % app.pick.match,
                          page.brawler_row.value.cget("text"))
        finally:
            app.destroy()

    def test_pause_holds_the_world_and_resumes(self):
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            # A real click needs a mapped widget; this mapping is invisible:
            # transparent, borderless and 16,000 px off the desktop.
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            app.set_recording(False)   # no temp log to race the teardown
            app.start()
            for _ in range(30):
                app.update()
                time.sleep(0.01)
            # Click the actual button: this is the path a user takes, and it
            # covers the canvas' press/release wiring, not just the method.
            button = app.session_card.pause_btn
            button.event_generate("<Button-1>", x=10, y=10)
            button.event_generate("<ButtonRelease-1>", x=10, y=10)
            app.update()
            self.assertTrue(app.paused)
            self.assertTrue(app._pause_event.is_set())
            self.assertEqual(app.session_card.state.cget("text"), "paused")
            self.assertEqual(app.status_pill.text, "paused")
            self.assertEqual(app.rail_state.cget("text"), "paused")
            button.event_generate("<Button-1>", x=10, y=10)
            button.event_generate("<ButtonRelease-1>", x=10, y=10)
            app.update()
            self.assertFalse(app.paused)
            self.assertFalse(app._pause_event.is_set())
            self.assertEqual(app.session_card.state.cget("text"), "running")
            self.assertEqual(app.status_pill.text, "running")
        finally:
            app.stop()
            app.destroy()

    def test_closing_a_run_writes_the_summary_and_profile_shows_it(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            for goals, won in ((3, True), (1, False)):
                summary = {"frames": 100, "actions": 10, "errors": 0,
                           "goals": goals, "uptime": 60.0, "active": 60.0,
                           "fps": 60.0, "avg_fps": 60.0, "mode": "bounty",
                           "brawler": app.pick.id, "finished": True, "won": won}
                app.controller._finish(summary)
                app.controller._summarized = False
            self.assertEqual(len(app.controller.run_rows), 2)
            with mock.patch("vanta.ui.ui_app_actions.logs_dir",
                            return_value=self.tmp.name):
                result = app.finish_session_summary()
            self.assertIsNotNone(result)
            self.assertTrue(os.path.isfile(result["markdown"]))
            self.assertTrue(os.path.isfile(result["json"]))
            self.assertEqual(result["data"]["matches"], 2)
            self.assertEqual(result["data"]["win_rate"], 0.5)
            self.assertEqual(app.controller.run_rows, [])
            self.assertEqual(app.settings["last_session_summary"]["matches"], 2)
            app.show_page("profile")
            app.update()
            note = app.pages["profile"].coach_note.cget("text")
            self.assertIn("last session: 2 matches", note)
            self.assertIn("50%", note)
            self.assertIn("4 goals", note)
            logs = app.pages["logs"].text.get("1.0", "end")
            self.assertIn("session summary: 2 matches", logs)
        finally:
            app.destroy()

    def test_the_coach_notice_names_a_changed_playstyle_pick(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            for _ in range(2):
                app.learning.record("bounty", "piper", 3, 60.0, 100, 5,
                                    finished=True, won=True,
                                    playstyle="universal.pyla")
            self.assertIsNone(app.update_coach_notice())
            for _ in range(3):
                app.learning.record("bounty", "piper", 3, 60.0, 100, 5,
                                    finished=True, won=True,
                                    playstyle="ball_hawk.pyla")
            notice = app.update_coach_notice()
            self.assertIsNotNone(notice)
            self.assertEqual((notice["old"], notice["new"]),
                             ("universal.pyla", "ball_hawk.pyla"))
            page = app.pages["playstyles"]
            page.coach.refresh(resources.list_playstyles())
            app.update()
            self.assertEqual(page.coach.notice.winfo_manager(), "pack")
            text = page.coach.notice_label.cget("text")
            self.assertIn("coach changed to ball_hawk.pyla", text)
            self.assertIn("was universal.pyla", text)
            app.dismiss_coach_notice()
            app.update()
            self.assertIsNone(app.coach_notice)
            self.assertEqual(page.coach.notice.winfo_manager(), "")
        finally:
            app.destroy()

    def test_profile_shows_the_win_rate_trend_sparkline(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            for index in range(8):
                app.learning.record("bounty", "piper", 3, 60.0, 100, 5,
                                    finished=True, won=index < 4,
                                    playstyle="universal.pyla")
            app.show_page("profile")
            app.update()
            page = app.pages["profile"]
            self.assertEqual(page.trend_label.cget("text"),
                             "trend 100% \u2192 0%")
            self.assertEqual(page.trend_spark.winfo_manager(), "pack")
            self.assertGreaterEqual(len(page.trend_spark.find_all()), 2)
        finally:
            app.destroy()

    def test_the_profile_reads_the_coach_and_shows_a_best_brawler(self):
        # English on purpose: this pins the copy as well as the numbers.
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            app.learning.record("bounty", "piper", 3, 60.0, 100, 5,
                                finished=True, won=True)
            app.learning.record("bounty", "piper", 4, 60.0, 100, 6,
                                finished=True, won=True)
            app.learning.record("bounty", "bull", 1, 60.0, 100, 2,
                                finished=True, won=False)
            app.show_page("profile")
            app.update()
            page = app.pages["profile"]
            self.assertEqual(page.cards["sessions"].value.cget("text"), "3")
            self.assertEqual(page.cards["won"].value.cget("text"), "2")
            self.assertEqual(page.cards["goals"].value.cget("text"), "8")
            self.assertEqual(page.cards["win"].value.cget("text"), "67%")
            self.assertEqual(page.best_name.cget("text"), "Piper")
            self.assertEqual(page.best_rate.cget("text"), "100%")
            self.assertIn("2-0 over 2 finished", page.best_role.cget("text"))
        finally:
            app.destroy()

    def test_the_coach_exports_pins_and_shows_block_progress(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        try:
            app.learning = Learning(os.path.join(tmp.name, "learning.json"))
            for _ in range(2):
                app.learning.record("bounty", "piper", 2, 90.0,
                                    finished=True, won=True,
                                    playstyle="universal.pyla")
            app.learning.record("bounty", "bull", 0, 90.0,
                                finished=True, won=False,
                                playstyle="universal.pyla")
            app.show_page("profile")
            app.update()
            page = app.pages["profile"]
            piper = next(row for row in page.rows
                         if row._data and row._data[1].id == "piper")
            self.assertEqual((piper._data[5], piper._data[9], piper._data[10]),
                             (2, 2, 5))
            bull = next(row for row in page.rows
                        if row._data and row._data[1].id == "bull")
            self.assertEqual((bull._data[9], bull._data[10]), (1, 5))
            self.assertTrue(page.pin_best_btn.winfo_manager())
            with mock.patch("vanta.ui.ui_app_actions.app_data_dir",
                            return_value=tmp.name):
                result = app.export_coach()
            self.assertTrue(os.path.isfile(result["path"]))
            with open(result["path"], encoding="utf-8") as fh:
                report = fh.read()
            self.assertIn("| Piper | 2 | 2-0 | 100% | 2.0 | 2/5 |", report)
            self.assertIn("| universal.pyla (best) | 3 | 2-1 | 67% | 1.3 |",
                          report)
            self.assertTrue(os.path.isfile(result["csv"]))
            with open(result["csv"], encoding="utf-8", newline="") as fh:
                csv_text = fh.read()
            self.assertIn("when,mode,brawler,brawler_name,playstyle,result,goals,seconds",
                          csv_text)
            self.assertIn(",bounty,piper,Piper,universal.pyla,win,2,90.0", csv_text)
            self.assertEqual(app.pin_coach_best(), "piper")
            self.assertEqual(app.pinned, "piper")
            app._refresh_pick()
            self.assertEqual(app.pick.id, "piper")
        finally:
            app.destroy()

    def test_profile_shows_focus_and_form_from_own_matches(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        try:
            app.learning = Learning(os.path.join(tmp.name, "learning.json"))
            for _ in range(5):
                app.learning.record("bounty", "bull", 0, 90.0,
                                    finished=True, won=False,
                                    playstyle="base.pyla")
            for _ in range(5):
                app.learning.record("bounty", "piper", 2, 90.0,
                                    finished=True, won=True,
                                    playstyle="hawk.pyla")
            app.show_page("profile")
            app.update()
            note = app.pages["profile"].coach_note.cget("text")
            self.assertIn("focus: Bull 0-5 (0%) · practice hawk.pyla", note)
            self.assertIn("form: last 5 100% vs previous 0% · +100%", note)
            self.assertIn("best in Bounty: Piper 5-0 (100%)", note)
        finally:
            app.destroy()

    def test_profile_week_modes_and_html_export_button(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        try:
            app.learning = Learning(os.path.join(tmp.name, "learning.json"))
            app.learning.record("bounty", "piper", 2, 90.0,
                                finished=True, won=True, playstyle="hawk.pyla")
            app.learning.record("brawl_ball", "bull", 1, 90.0,
                                finished=True, won=False, playstyle="base.pyla")
            app.show_page("profile")
            app.update()
            page = app.pages["profile"]
            note = page.coach_note.cget("text")
            self.assertIn("week: 2 matches · 1-1 (50%) · 3 goals", note)
            self.assertIn("modes: bounty 1-0 (100%) · brawl_ball 0-1 (0%)", note)
            with mock.patch("vanta.ui.ui_app_actions.app_data_dir",
                            return_value=tmp.name):
                page.html_btn.invoke()
            files = [name for name in os.listdir(tmp.name)
                     if name.endswith(".html")]
            self.assertEqual(len(files), 1)
            with open(os.path.join(tmp.name, files[0]), encoding="utf-8") as fh:
                report = fh.read()
            self.assertIn("<!doctype html>", report)
            self.assertIn("by mode", report)
            self.assertIn("week: this week:", report)
        finally:
            app.destroy()

    def test_profile_shows_tilt_best_time_and_streak_from_own_matches(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        try:
            app.learning = Learning(os.path.join(tmp.name, "learning.json"))
            # oldest first: 4 wins piper at 14-17, then 3 losses bull at 18-20
            for _hour in (14, 15, 16, 17):
                app.learning.record("bounty", "piper", 2, 90.0,
                                    finished=True, won=True,
                                    playstyle="hawk.pyla")
            for _hour in (18, 19, 20):
                app.learning.record("bounty", "bull", 0, 90.0,
                                    finished=True, won=False,
                                    playstyle="base.pyla")
            hours = [20, 19, 18, 17, 16, 15, 14]
            for item, hour in zip(app.learning._recent, hours, strict=False):
                item["at"] = int(time.mktime((2026, 12, 16, hour, 0, 0, 0, 0, -1)))
            app.show_page("profile")
            app.update()
            note = app.pages["profile"].coach_note.cget("text")
            self.assertIn("break: 3 losses in a row", note)
            self.assertIn("best time: afternoon 12-18 (100%, 4-0)", note)
            self.assertIn("streak: Piper 4 wins in a row \u00b7 4 decided", note)
        finally:
            app.destroy()

    def test_the_history_draft_card_loads_meta_and_cycles_the_map(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        logs = os.path.join(tmp.name, "logs")
        os.makedirs(logs)
        try:
            app.learning = Learning(os.path.join(tmp.name, "learning.json"))
            for _ in range(2):
                app.learning.record("bounty", "piper", 2, 90.0,
                                    finished=True, won=True)
            totals = {"sessions": 0, "seconds": 0.0, "frames": 0,
                      "size": 0, "damaged": 0}
            with mock.patch.object(history_page, "scan_history",
                                   return_value=([], totals)),                     mock.patch("vanta.ui.pages.draft_card.logs_dir",
                               return_value=logs):
                app.show_page("history")
                page = app.pages["history"]
                page.jobs.stop()
                page.reload()
                app.update()
                card = page.draft_card
                self.assertIn("Bounty", card.sub.cget("text"))
                self.assertEqual(card.export_btn.text, "meta")
                self.assertEqual(card.load_btn.text, "load")
                self.assertEqual(card.map_btn.text, "map")
                self.assertIn("no meta snapshot", card.status.cget("text"))
                card._load_meta()
                self.assertIn("no draft-meta.json", card.status.cget("text"))
                card._export_meta()
                self.assertIn("meta saved: draft-meta.json", card.status.cget("text"))
                path = os.path.join(logs, "draft-meta.json")
                self.assertTrue(os.path.isfile(path))
                first_map = card.map_id
                snapshot = {
                    "version": 1,
                    "source": "local notes",
                    "updated": "2026-12-16",
                    "brawlers": {
                        "piper": {
                            "tier": "S", "score": 0.9,
                            "counters": ["bull"], "synergy": ["poco"],
                        },
                    },
                    "maps": {first_map: {"picks": ["piper"]}},
                }
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(snapshot, handle)
                card._load_meta()
                app.update()
                self.assertIn("meta loaded: 1 brawlers", card.status.cget("text"))
                self.assertIn("brief: ban Piper", card.brief.cget("text"))
                self.assertIn("history: last: bounty", card.history.cget("text"))
                self.assertTrue(os.path.isfile(os.path.join(logs, "draft-history.json")))
                self.assertEqual(card.rows[0]["name"].cget("text"), "Piper")
                self.assertIn("meta S", card.rows[0]["tag"].cget("text"))
                self.assertIn("map #1", card.rows[0]["tag"].cget("text"))
                why = card.rows[0]["why"].cget("text")
                self.assertIn("own 2-0 in Bounty", why)
                self.assertIn("meta 90%", why)
                self.assertIn("counters: Bull", why)
                self.assertIn("synergy: Poco", why)
                self.assertEqual(card.ban_btn.text, "ban")
                card._toggle_bans()
                app.update()
                self.assertEqual(card.rows[0]["name"].cget("text"), "Piper")
                self.assertEqual(card.rows[0]["tag"].cget("text"), "ban")
                self.assertIn("meta S", card.rows[0]["why"].cget("text"))
                card._toggle_bans()
                app.update()
                self.assertNotEqual(card.rows[0]["tag"].cget("text"), "ban")
                card._cycle_map()
                self.assertNotEqual(card.map_id, first_map)
                self.assertIn(mapdata.by_id(card.map_id).name,
                              card.sub.cget("text"))
        finally:
            app.destroy()

    def test_the_draft_card_live_enemies_why_and_winrate(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        logs = os.path.join(tmp.name, "logs")
        os.makedirs(logs)
        try:
            app.learning = Learning(os.path.join(tmp.name, "learning.json"))
            for _ in range(2):
                app.learning.record("bounty", "piper", 2, 90.0,
                                    finished=True, won=True)
            app.learning.record("bounty", "piper", 0, 90.0,
                                finished=True, won=False)
            totals = {"sessions": 0, "seconds": 0.0, "frames": 0,
                      "size": 0, "damaged": 0}
            first_map = mapdata.default("bounty").id
            snapshot = {
                "version": 1, "source": "local notes",
                "brawlers": {
                    "piper": {"tier": "S", "score": 1.0},
                    "shelly": {"tier": "A", "score": 0.8, "counters": ["bull"]},
                    "bull": {"tier": "C", "score": 0.4},
                },
                "maps": {first_map: {"picks": ["piper"], "winrate": 52}},
                "modes": {"bounty": {"winrate": 0.5}},
            }
            with open(os.path.join(logs, "draft-meta.json"), "w",
                      encoding="utf-8") as handle:
                json.dump(snapshot, handle)
            with mock.patch.object(history_page, "scan_history",
                                   return_value=([], totals)), \
                    mock.patch("vanta.ui.pages.draft_card.logs_dir",
                               return_value=logs):
                app.show_page("history")
                page = app.pages["history"]
                page.jobs.stop()
                page.reload()
                app.update()
                card = page.draft_card
                card._load_meta()
                app.update()
                self.assertIn("why: ban ", card.why.cget("text"))
                self.assertIn("meta S", card.why.cget("text"))
                self.assertIn("pick ", card.why.cget("text"))
                self.assertEqual("winrate: mode own 67% (2-1) \u00b7 map 52%",
                                 card.winrate.cget("text"))
                self.assertIn("add enemies", card.live.cget("text"))
                card.foe_entry.insert(0, "bull")
                card._add_foe()
                app.update()
                self.assertIn("live: vs Bull: Shelly", card.live.cget("text"))
                self.assertIn("answer Shelly to Bull", card.brief.cget("text"))
                self.assertIn("answer ", card.why.cget("text"))
                self.assertIn("counters Bull", card.why.cget("text"))
                names = [row["name"].cget("text") for row in card.rows]
                self.assertNotIn("Bull", names)
                self.assertEqual(card._foes, ["bull"])
                card.foe_entry.insert(0, "bull")
                card._add_foe()
                self.assertEqual(card._foes, ["bull"], "a foe is not added twice")
                card._clear_foes()
                app.update()
                self.assertIn("add enemies", card.live.cget("text"))
                self.assertNotIn("answer ", card.why.cget("text"))
                self.assertEqual(card._foes, [])
        finally:
            app.destroy()

    def test_the_goal_word_agrees_with_its_number(self):
        app = ui.App("bounty", persist=False, hidden=True, language="es")
        try:
            app.session_card.set_goals(1)
            self.assertEqual(app.session_card.goal_word.cget("text"), "gol")
            app.session_card.set_goals(2)
            self.assertEqual(app.session_card.goal_word.cget("text"), "goles")
        finally:
            app.destroy()

    def test_finishing_a_session_teaches_the_next_pick(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            before = app.learning.summary()["sessions"]
            summary = {"frames": 100, "actions": 10, "errors": 0, "goals": 2,
                       "uptime": 60.0, "active": 60.0, "fps": 60.0,
                       "avg_fps": 60.0, "mode": "bounty", "brawler": app.pick.id,
                       "finished": True, "won": True}
            app.controller._finish(summary)
            self.assertEqual(app.learning.summary()["sessions"], before + 1)
            self.assertEqual(app.learning.summary()["goals"], 2)
            self.assertEqual(app.learning.summary()["wins"], 1)
            styles = [row["id"] for row in
                      app.learning.summary()["playstyles"]]
            self.assertIn(os.path.basename(app.playstyle_file), styles)
            self.assertEqual(app.session_card.state.cget("text"), "won")
            self.assertEqual(app.status_pill.text, "won")
            self.assertTrue(app.session_card.stop_btn._enabled)
            self.assertEqual(app.session_card.stop_btn.text, "cancel")
            app.stop()
            self.assertIsNone(app.controller._auto_job)
            self.assertFalse(app.session_card.stop_btn._enabled)
        finally:
            app.destroy()

    def test_a_paused_only_session_is_not_learned(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            summary = {"frames": 30, "actions": 2, "errors": 0, "goals": 0,
                       "uptime": 60.0, "active": 0.0, "avg_fps": 30.0,
                       "mode": "bounty", "brawler": app.pick.id,
                       "finished": False, "won": False}
            app.controller._finish(summary)
            self.assertEqual(app.learning.summary()["sessions"], 0)
        finally:
            app.destroy()

    def test_a_finished_match_stops_and_learns_an_open_timeout(self):
        with mock.patch.dict(runner_module.MODE_SECONDS, {"brawl_ball": 0.5}), \
                mock.patch("vanta.core.learning.MIN_SECONDS", 0.1):
            # The test reads English labels: pin the language, or the
            # host's saved setting decides which words this asserts.
            app = ui.App("brawl_ball", persist=True, hidden=True,
                         language="en")
            try:
                app.set_recording(False)
                app.start()
                for _ in range(180):
                    app.update()
                    time.sleep(0.01)
                    if app.runner is None:
                        break
                self.assertIsNone(app.runner)
                self.assertEqual(app.session_card.state.cget("text"), "open")
                self.assertEqual(app.status_pill.text, "open")
                summary = app.learning.summary()
                self.assertEqual(summary["sessions"], 1)
                self.assertEqual(summary["finished"], 0)
                self.assertEqual(summary["losses"], 0)
                self.assertEqual(summary["recent"][0]["result"], "open")
                # A result arms the next match; the visible Stop cancels it.
                self.assertIsNotNone(app.controller._auto_job)
                self.assertTrue(app.session_card.stop_btn._enabled)
                self.assertEqual(app.session_card.stop_btn.text, "cancel")
                app.stop()
                self.assertIsNone(app.controller._auto_job)
                self.assertFalse(app.session_card.stop_btn._enabled)
            finally:
                app.stop()
                app.destroy()

    def test_auto_next_retries_a_failing_engine_then_stops(self):
        # This exercises the real Runner -> poll -> _finish -> after() loop,
        # not a hand-called _finish with a fabricated summary.
        with mock.patch("vanta.ui.ui_session.RETRY_NEXT_MS", 40):
            app = ui.App("bounty", persist=True, hidden=True, language="en")
            try:
                app.set_recording(False)
                app.playstyle_file = "missing-playstyle.pyla"
                app.start()
                deadline = time.time() + 1.5
                while time.time() < deadline and app.status_pill.text != "failed":
                    app.update()
                    time.sleep(0.005)
                self.assertEqual(app.status_pill.text, "failed")
                self.assertEqual(app.controller._failures, ui.MAX_SESSION_FAILURES)
                self.assertIsNone(app.controller._auto_job)
                self.assertGreaterEqual(app.session, ui.MAX_SESSION_FAILURES)
                logs = app.pages["logs"].text.get("1.0", "end")
                self.assertIn("engine retry 1/3", logs)
                self.assertIn("auto next stopped after 3 engine failures", logs)
            finally:
                app.stop()
                app.destroy()

    def test_the_session_card_wears_the_pick_face(self):
        """A card that says «Darryl» over the app's mark reads as a mock-up."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            card = app.session_card
            self.assertEqual(card._face_id, app.pick.id)
            kinds = [card.avatar.type(item) for item in card.avatar.find_all()]
            self.assertIn("image", kinds)
            self.assertIsNotNone(card._face)      # the art ships with the app
            app.set_pinned("darryl")
            self.assertEqual(card._face_id, "darryl")
            self.assertEqual(card.brawler.cget("text"), "Darryl")
            self.assertIsNotNone(card._face)
        finally:
            app.destroy()

    def test_a_shipped_playstyle_says_what_it_does_in_the_page_language(self):
        """A bundled file is UI copy; the user's own file stays as written."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="es")
        try:
            path = os.path.join("playstyles", "ball_hawk.pyla")
            shipped = ui_tokens.local_description(app, path,
                                                  "Native Brawl Ball", True)
            self.assertIn("Brawl Ball de Pyla", shipped)
            self.assertNotIn("Native Brawl Ball", shipped)
            mine = ui_tokens.local_description(app, "mine.pyla",
                                               "My own words")
            self.assertEqual(mine, "My own words")
            missing = ui_tokens.local_description(app, "mine.pyla")
            self.assertEqual(missing, app.t("playstyles.no_description"))
        finally:
            app.destroy()

    def test_the_log_page_writes_its_lines_in_the_page_language(self):
        app = ui.App("brawl_ball", persist=False, hidden=True, language="es")
        try:
            app._log(app.t("log.paused"), "dim")
            app._log(app.t("log.starting", mode="Brawl Ball"), "dim")
            text = app.pages["logs"].text.get("1.0", "end")
            self.assertIn("sesión en pausa", text)
            self.assertIn("arrancando la sesión", text)
            self.assertNotIn("session paused", text)
        finally:
            app.destroy()

    def test_the_engine_log_writes_its_keys_in_the_page_language(self):
        """The engine sends a key: a session in Spanish never shows English."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="es")
        try:
            app.controller._handle({
                "type": "log", "level": "ok", "session": app.session,
                "key": "log.run_started",
                "fmt": {"mode": "Brawl Ball", "song": "Brawl Ball"}})
            app.controller._handle({
                "type": "log", "level": "dim", "session": app.session,
                "key": "log.run_stopped",
                "fmt": {"frames": 248, "actions": 3}})
            app.controller._handle({
                "type": "log", "level": "dim", "session": app.session,
                "text": "engine offline"})
            text = app.pages["logs"].text.get("1.0", "end")
            self.assertIn("partida iniciada \u00b7 Brawl Ball \u00b7 Brawl Ball",
                          text)
            self.assertIn("sesi\u00f3n detenida \u00b7 248 cuadros \u00b7 3 acciones",
                          text)
            self.assertIn("engine offline", text)
            self.assertNotIn("session started", text)
            self.assertNotIn("session stopped", text)
        finally:
            app.destroy()

    def test_the_language_strip_lights_the_live_language_without_a_save(self):
        """A window that loaded no file lights the language it speaks."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="es")
        try:
            app.settings["language"] = "en"   # a file this window never loaded
            app.pages["settings"]._build_language_buttons()
            page = app.pages["settings"]
            self.assertIn("Espa\u00f1ol", str(page.lang_note.cget("text")))
        finally:
            app.destroy()

    def test_the_clock_note_says_of_in_the_page_language(self):
        app = ui.App("bounty", persist=False, hidden=True, language="es")
        try:
            frame = _frame()
            frame["clock"] = 90.0
            app.controller._frame(frame)
            self.assertEqual(app.session_card.clock_note.cget("text"),
                             "de 02:30")
            self.assertEqual(app.stat_cards[0].caption.cget("text"),
                             "cuadros por segundo")
        finally:
            app.stop()
            app.destroy()

    def test_the_home_and_the_pill_agree_after_a_failed_start(self):
        """Three surfaces, one answer: the hero said «Listo» and the rest failed."""
        app = ui.App(None, persist=False, hidden=True, language="es")
        try:
            with mock.patch("vanta.ui.ui_session.Runner",
                            side_effect=RuntimeError("no capture")):
                app.start()
            app.update()
            self.assertEqual(app.status_pill.text, "fallida")
            self.assertEqual(app.pages["home"].status.text, "fallida")
        finally:
            app.destroy()

    def test_the_history_row_writes_the_month_in_the_page_language(self):
        """The row is presentation: a C-locale month is an English leak."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="es")
        try:
            app.show_page("history")
            app.update()
            row = ui.HistoryRow(app.pages["history"].list, app)
            # A withdrawn window never maps its children, and the row does
            # not draw at a one-pixel width. Give it the width it would get
            # from the page so this stays a test of the words, not of Tk's
            # mapping order.
            row.place(x=0, y=0, width=800, height=ui.HistoryRow.H)
            when = time.localtime(time.mktime((2026, 12, 3, 12, 0, 0,
                                               0, 0, -1)))
            row.set_entry({"path": "x", "mode": "Brawl Ball", "when": when,
                           "time": "12:00", "frames": 10, "seconds": 30.0,
                           "size": 1024})
            app.update()
            row._draw()                     # a hidden window gets no Configure
            texts = [row.itemcget(item, "text") for item in row.find_all()
                     if row.type(item) == "text"]
            self.assertIn("03 dic", texts)
        finally:
            app.destroy()

    def test_the_history_row_names_its_frames_once(self):
        """The row adds the count, so the sentence does not repeat it."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.show_page("history")
            app.update()
            row = ui.HistoryRow(app.pages["history"].list, app)
            row.place(x=0, y=0, width=800, height=ui.HistoryRow.H)
            app.update()
            when = time.localtime(time.mktime((2026, 12, 3, 12, 0, 0,
                                               0, 0, -1)))
            row.set_entry({"path": "x", "mode": "Brawl Ball", "when": when,
                           "time": "12:00", "frames": 10, "seconds": 30.0,
                           "size": 1024})
            row._draw()
            texts = [row.itemcget(item, "text") for item in row.find_all()
                     if row.type(item) == "text"]
            self.assertTrue(any(text.startswith("10 frames")
                                for text in texts), texts)
            self.assertFalse(any("frames frames" in text for text in texts),
                             texts)
        finally:
            app.destroy()

    def test_the_hour_card_draws_four_time_bands(self):
        """The History card paints the same bands the index returns."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.show_page("history")
            app.update()
            chart = app.pages["history"].hour_card.chart
            chart.place(x=0, y=0, width=520, height=chart.H)
            app.update()
            chart.set_rows([
                {"band": "00-05", "wins": 2, "losses": 1,
                 "matches": 3, "rate": 2 / 3},
                {"band": "06-11", "wins": 0, "losses": 0,
                 "matches": 0, "rate": None},
                {"band": "12-17", "wins": 1, "losses": 1,
                 "matches": 2, "rate": 0.5},
                {"band": "18-23", "wins": 1, "losses": 0,
                 "matches": 1, "rate": 1.0},
            ])
            chart._draw()
            texts = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            for band in ("00-05", "06-11", "12-17", "18-23"):
                self.assertIn(band, texts)
            self.assertIn("2W \u00b7 1L \u00b7 67%", texts)
            self.assertIn("no data", texts)
        finally:
            app.destroy()

    def test_the_trophy_card_draws_seven_flat_days(self):
        """Positive days rise, negative days fall, and an empty ledger says so."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.show_page("history")
            app.update()
            chart = app.pages["history"].trophy_card.chart
            chart.place(x=0, y=0, width=520, height=chart.H)
            app.update()
            rows = [
                {"date": "2026-12-0%d" % day, "label": "0%d/12" % day,
                 "trophies": delta, "matches": 1, "known": True}
                for day, delta in ((2, 12), (3, -5), (4, 0),
                                   (5, 7), (6, -2), (7, 3), (8, 9))
            ]
            chart.set_rows(rows)
            chart._draw()
            texts = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            self.assertIn("02/12", texts)
            self.assertIn("08/12", texts)
            self.assertIn("+12", texts)
            self.assertIn("-5", texts)
            colours = [chart.itemcget(item, "fill") for item in chart.find_all()
                       if chart.type(item) == "rectangle"]
            self.assertIn(theme.ACCENT, colours)
            self.assertIn(theme.BAD, colours)
            chart.set_rows([])
            chart._draw()
            empty = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            self.assertIn(app.t("history.trophies.none"), empty)
        finally:
            app.destroy()

    def test_the_underwater_card_draws_a_bar_for_each_recorded_day(self):
        """The underwater card shows depth, gaps and the recovered days."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.show_page("history")
            app.update()
            card = app.pages["history"].underwater_card
            chart = card.chart
            chart.place(x=0, y=0, width=520, height=chart.H)
            app.update()
            card.set_rows({"points": [
                {"label": "01/12", "known": True, "drawdown": 0},
                {"label": "02/12", "known": True, "drawdown": -5},
                {"label": "03/12", "known": True, "drawdown": -15},
                {"label": "04/12", "known": False, "drawdown": None},
                {"label": "05/12", "known": True, "drawdown": -2},
            ]})
            chart._draw()
            texts = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            self.assertIn("01/12", texts)
            self.assertIn("05/12", texts)
            self.assertIn("peak 0", texts)
            self.assertIn("deep -15", texts)
            self.assertEqual(sum(1 for item in chart.find_all()
                                 if chart.type(item) == "rectangle"), 4)
            self.assertIn("underwater 3/4 recorded \u00b7 longest 2d \u00b7 now 1d",
                          card.sub.cget("text"))
        finally:
            app.destroy()

    def test_history_cards_scroll_instead_of_clipping_the_last_ones(self):
        """At the minimum window the card stack is taller than the page."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.geometry("1120x700")
            app.show_page("history")
            for _ in range(10):
                app.update()
            page = app.pages["history"]
            page.jobs.stop()
            # The scan is a worker on the real page; read it here so every
            # card is laid out before the viewport is measured.
            page.reload()
            app.update()
            region = [int(float(value)) for value in
                      str(page.view.cget("scrollregion")).split()]
            self.assertGreater(region[3], page.view.winfo_height(),
                               "the card stack fits, so this test proves nothing")
            self.assertGreater(page.mode_card.winfo_y(), page.view.winfo_height())
            page.view.yview_moveto(1.0)
            app.update()
            self.assertAlmostEqual(page.view.yview()[1], 1.0, places=2)
        finally:
            app.destroy()

    def test_the_mode_card_draws_bars_and_opens_a_text_table(self):
        """The mode card has a real chart and the same rows as a table."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.show_page("history")
            app.update()
            # Stop the page's async scan: it would replace the rows this test
            # sets, and the table is the thing under test.
            app.pages["history"].jobs.stop()
            card = app.pages["history"].mode_card
            chart = card.chart
            chart.place(x=0, y=0, width=520, height=chart.H)
            app.update()
            card.set_rows([
                {"mode": "Brawl Ball", "matches": 3, "wins": 2, "losses": 1,
                 "rate": 2 / 3},
                {"mode": "Gem Grab", "matches": 2, "wins": 1, "losses": 1,
                 "rate": 0.5},
            ])
            chart._draw()
            texts = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            self.assertIn("Brawl Ball", texts)
            self.assertIn("67% \u00b7 3", texts)
            self.assertIn("best Brawl Ball 67% \u00b7 5 decided",
                          card.sub.cget("text"))
            card._show_table()
            app.update()
            labels = [child.cget("text") for child in card.table.winfo_children()
                      if child.winfo_class() == "Label"]
            self.assertIn("Brawl Ball", labels)
            self.assertIn("67%", labels)
            self.assertEqual(card.table_button.text, "hide")
            card._hide_table()
            self.assertFalse(card.table.winfo_manager())
            self.assertEqual(card.table_button.text, "table")
        finally:
            app.destroy()

    def test_the_weekday_card_draws_one_flat_bar_per_day(self):
        """The weekday average uses the same flat bar chart as the day total."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.show_page("history")
            app.update()
            chart = app.pages["history"].trophy_weekday_card.chart
            chart.place(x=0, y=0, width=520, height=chart.H)
            app.update()
            rows = [
                {"label": label, "trophies": value, "net": value,
                 "matches": 2 if value else 0, "known": bool(value)}
                for label, value in (("Mon", 15), ("Tue", -6), ("Wed", 0),
                                     ("Thu", 0), ("Fri", 0), ("Sat", 0),
                                     ("Sun", 0))
            ]
            chart.set_rows(rows)
            chart._draw()
            texts = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            self.assertIn("Mon", texts)
            self.assertIn("Sun", texts)
            self.assertIn("+15", texts)
            self.assertIn("-6", texts)
            colours = [chart.itemcget(item, "fill") for item in chart.find_all()
                       if chart.type(item) == "rectangle"]
            self.assertIn(theme.ACCENT, colours)
            self.assertIn(theme.BAD, colours)
        finally:
            app.destroy()

    def test_the_trophy_hour_card_paints_the_real_cells(self):
        """Each day has 24 cells, and only a matched hour gets a colour."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            app.show_page("history")
            app.update()
            chart = app.pages["history"].trophy_hour_card.chart
            chart.place(x=0, y=0, width=620, height=chart.H)
            app.update()
            rows = []
            for day in range(1, 8):
                hours = [{"hour": hour, "trophies": 0, "matches": 0,
                          "known": False} for hour in range(24)]
                hours[9] = {"hour": 9, "trophies": 6, "matches": 1, "known": True}
                hours[20] = {"hour": 20, "trophies": -3, "matches": 1, "known": True}
                rows.append({"date": "2026-12-0%d" % day,
                             "label": "0%d/12" % day, "hours": hours,
                             "trophies": 3, "known": True})
            chart.set_rows(rows)
            chart._draw()
            texts = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            self.assertIn("01/12", texts)
            self.assertIn("07/12", texts)
            self.assertIn("00", texts)
            self.assertIn("23", texts)
            colours = [chart.itemcget(item, "fill").lower()
                       for item in chart.find_all()
                       if chart.type(item) == "rectangle"]
            self.assertIn(theme.ACCENT.lower(), colours)
            self.assertIn(theme.LINE_SOFT.lower(), colours)
            self.assertGreaterEqual(len(set(colours)), 3,
                                    "positive, negative and empty cells differ")
            chart.set_rows([])
            chart._draw()
            empty = [chart.itemcget(item, "text") for item in chart.find_all()
                     if chart.type(item) == "text"]
            self.assertIn(app.t("history.trophyhours.none"), empty)
        finally:
            app.destroy()

    def test_the_card_speaks_spanish_after_a_failure_and_a_stop(self):
        app = ui.App("bounty", persist=True, hidden=True, language="es")
        try:
            app.set_recording(False)
            app.controller._finish({"frames": 0, "actions": 0, "errors": 0,
                         "goals": 0, "uptime": 0.0, "active": 0.0,
                         "avg_fps": 0.0, "mode": "bounty",
                         "brawler": app.pick.id, "ended": False,
                         "finished": False, "won": False, "result": "open",
                         "failed": True, "error": "boom"})
            self.assertEqual(app.session_card.state.cget("text"),
                             "reintentando")
            self.assertEqual(app.session_card.badge.text, "reintento")
            app.stop()
            self.assertEqual(app.session_card.state.cget("text"), "listo")
            self.assertEqual(app.session_card.badge.text, "inactivo")
        finally:
            app.stop()
            app.destroy()

    def test_the_session_card_falls_back_to_the_mark_without_art(self):
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            card = app.session_card
            ghost = type("Pick", (), {"id": "no_such_brawler",
                                      "name": "Ghost"})()
            card.set_brawler(ghost)
            self.assertIsNone(card._face)
            self.assertEqual(card.brawler.cget("text"), "Ghost")
            # The tinted slot and the three mark shapes: no image.
            kinds = [card.avatar.type(item) for item in card.avatar.find_all()]
            self.assertEqual(len(kinds), 4)
            self.assertNotIn("image", kinds)
        finally:
            app.destroy()

    def test_the_session_card_says_the_win_condition_in_words(self):
        app = ui.App("brawl_ball", persist=False, hidden=True, language="es")
        try:
            text = app.session_card.sub.cget("text")
            self.assertIn("Marca dos goles", text)
            self.assertNotIn("mode.", text)
        finally:
            app.destroy()

    def test_the_mark_is_painted_once_and_stays_still(self):
        """No pass of light: the flat mark is drawn and left alone."""
        app = ui.App("brawl_ball", persist=False, hidden=True, language="en")
        try:
            stage = app.pages["home"].stage
            self.assertFalse(hasattr(stage, "_glint"),
                             "the stage still animates a glint")
            before = (len(stage.find_all()),
                      tuple(stage.find_all()))
            stage._draw()
            after = (len(stage.find_all()),
                     tuple(stage.find_all()))
            self.assertEqual(before, after)
        finally:
            app.destroy()

    def test_brawler_photos_load_only_when_brawlers_opens(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            page = app.pages["brawlers"]
            self.assertFalse(any(card._photo_loaded for card in page.cards))
            app.show_page("brawlers")
            self.assertFalse(any(card._photo_loaded for card in page.cards),
                             "a face decoded before the page's first paint")
            self._wait_photos(app, page)
            self.assertTrue(all(card._photo_loaded for card in page.cards))
        finally:
            app.destroy()

    def test_a_hidden_page_takes_its_map_renders_on_show(self):
        """The queue and the dashboard decode their maps only when shown.

        Both build their tiles while Home is opening; a render decoded there
        was CPU on a page the user had not opened.
        """
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            queue = app.pages["queue"]
            self.assertEqual([row.mode for row in queue.rows],
                             [None] * len(modes.MODES))
            self.assertEqual([row.map_thumb._map_id for row in queue.rows],
                             [""] * len(modes.MODES))
            self.assertEqual([mini.mode for mini in app.queue_card.minis],
                             [None] * app.queue_card.ROWS)
            self.assertEqual(app.session_card.header_map._map_id, "")
            app.show_page("queue")
            app.update()
            self.assertEqual([row.mode for row in queue.rows],
                             list(modes.MODES.values()))
            expected = [bool(mapdata.default(mode.id))
                        for mode in modes.MODES.values()]
            self.assertEqual([bool(row.map_thumb._map_id)
                              for row in queue.rows], expected)
            app.show_page("dashboard")
            app.update()
            self.assertTrue(all(mini.mode is not None
                                for mini in app.queue_card.minis))
            self.assertTrue(app.session_card.header_map._map_id)
        finally:
            app.destroy()

    def test_the_roster_paints_its_photos_in_english_and_spanish(self):
        """The default shell is English: its roster must paint like Spanish."""
        for code in ("en", "es"):
            app = ui.App("bounty", persist=False, hidden=True, language=code)
            try:
                page = app.pages["brawlers"]
                app.show_page("brawlers")
                self._wait_photos(app, page)
                self.assertTrue(all(card._photo_loaded for card in page.cards),
                                code)
                self.assertGreaterEqual(len(page.cards), 30, code)
            finally:
                app.destroy()

    def test_leaving_mid_refresh_does_not_leave_stale_cards(self):
        """Hiding brawlers cancels the card batches; showing it redraws them."""
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            page = app.pages["brawlers"]
            app.show_page("brawlers")
            app.update()
            app.set_mode("heist")
            app.show_page("dashboard")
            app.show_page("brawlers")
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and page.dirty:
                app.update()
                time.sleep(0.005)
            ranked = {b.id: match for match, _score, b in
                      app.picker.ranked(app.mode_id, app.learning)}
            stale = [(card.brawler.id, card.match, ranked[card.brawler.id])
                     for card in page.cards
                     if card.match != ranked[card.brawler.id]]
            self.assertEqual(stale, [])
            self.assertFalse(page.dirty)
        finally:
            app.destroy()

    def test_the_settings_playstyle_card_keeps_the_universal_file(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            page = app.pages["settings"]
            app.show_page("settings")
            app.update()
            app.set_mode("brawl_ball")
            for _ in range(20):
                app.update()
                time.sleep(0.005)
            self.assertIn("universal",
                          page.playstyle_row.value.cget("text").lower())
            self.assertEqual(os.path.basename(app.playstyle_file),
                             "universal.pyla")
            self.assertEqual(app.mode_id, "brawl_ball")
        finally:
            app.destroy()

    def test_a_finished_session_logs_its_goals_without_a_placeholder(self):
        """The English shell formats `log.n_goals`: it used to print the
        template's `{s}` because its two call sites passed no suffix."""
        for code, word in (("en", "2 goals"), ("es", "2 goles")):
            app = ui.App("bounty", persist=False, hidden=True, language=code)
            try:
                lines = []
                def collect(text, kind="info", into=lines):
                    into.append(text)
                app._log = collect
                app.controller._finish({"goals": 2, "frames": 120,
                                         "actions": 10, "active": 30.0,
                                         "result": "open"})
                summary = [line for line in lines if "{" in line]
                self.assertEqual(summary, [], code)
                self.assertTrue(any(word in line for line in lines), lines)
            finally:
                app.destroy()

    def test_settings_paints_before_the_manager_query_lands(self):
        """The engine rows ask a subprocess: the first click on Settings
        must paint the page and fill the rows when the worker lands."""
        gate = threading.Event()
        real = live.find_tools

        def slow(*args, **kwargs):
            gate.wait(3.0)
            return real(*args, **kwargs)

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            with mock.patch.object(live, "find_tools", slow):
                begin = time.perf_counter()
                app.show_page("settings")
                app.update()
                self.assertLess(time.perf_counter() - begin, 0.25)
                gate.set()
                page = app.pages["settings"]
                for _ in range(80):
                    app.update()
                    time.sleep(0.02)
                    if page.engine.state == "ready":
                        break
                self.assertEqual(page.engine.state, "ready")
                self.assertTrue(page.engine.cards["simulator"].reading
                                .cget("text"))
        finally:
            gate.set()
            app.destroy()

    def test_a_hidden_dashboard_does_not_repaint_the_pitch(self):
        """Iconic/withdrawn means there is no pixel to update: no draw job."""
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            class Live:
                last_progress = time.monotonic()

                def is_alive(self):
                    return True

            app.runner = Live()
            app.snaps = [_frame()]
            app.current_page = "dashboard"
            calls = []
            app.pitch.set_view = lambda *args, **kwargs: calls.append(args)
            before = app.draws
            app._tick()
            self.assertEqual(calls, [])
            self.assertEqual(app.draws, before)
        finally:
            app.runner = None
            app.destroy()

    def test_a_stalled_engine_is_reported_and_not_retried(self):
        # The words it pins are the Spanish ones: the app opens in English
        # by default now, so this window asks for Spanish on purpose.
        app = ui.App("bounty", persist=True, hidden=True, language="es")
        try:
            class Stalled:
                def __init__(self):
                    self.last_progress = time.monotonic() - ui.STALL_SECONDS - 1.0

                def is_alive(self):
                    return True

                def join(self, timeout=None):
                    return None

            app.runner = Stalled()
            app._tick()
            self.assertEqual(app.status_pill.text, "estancada")
            self.assertEqual(app.session_card.state.cget("text"), "estancada")
            self.assertEqual(app.session_card.badge.text, "parada")
            self.assertIsNone(app.controller._auto_job)
            self.assertFalse(app.session_card.start_btn._enabled)
            # The source cannot be joined: the way out is closing VANTA,
            # named on the one button that remains live.
            self.assertTrue(app.session_card.stop_btn._enabled)
            self.assertEqual(app.session_card.stop_btn.text, "cerrar VANTA")
            home = app.pages["home"]
            self.assertTrue(home.button._enabled)
            self.assertFalse(home.stage.live)
            self.assertEqual(home.status.text, "estancada")
            self.assertEqual(home.button.text, "cerrar VANTA")
        finally:
            app.runner = None
            app.destroy()

    def test_a_finished_thread_is_not_declared_stalled(self):
        """A thread that is gone is not a stall: its summary is already queued.

        A slow moment of Tk could make progress look stale for longer than
        STALL_SECONDS while the worker had already decided the match, and the
        watchdog threw that decided result away. Only a live thread can stall.
        """

        class Finished:
            def __init__(self):
                self.last_progress = time.monotonic() - ui.STALL_SECONDS - 1.0

            def is_alive(self):
                return False

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.runner = Finished()
            self.assertFalse(app._stalled())
            app._tick()
            self.assertEqual(app.status_pill.text, "idle")
            self.assertIsNone(app.controller._auto_job)
        finally:
            app.runner = None
            app.destroy()

    def test_stop_keeps_a_blocked_runner_from_restarting(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            class Blocked:
                def is_alive(self):
                    return True

                def join(self, timeout=None):
                    raise AssertionError("Stop must not join on Tk's thread")

            app.runner = Blocked()
            app.stop()
            self.assertTrue(app.controller._stopping)
            app.controller._cancel_stop_poll()
            app.controller._stopped_at -= ui.STALL_SECONDS
            app.controller._poll_stop()
            self.assertIsNotNone(app.runner)
            self.assertEqual(app.status_pill.text, "stalled")
            self.assertFalse(app.session_card.start_btn._enabled)
            # A blocked source cannot be joined, so its third button is the
            # way out: it closes VANTA instead of staying disabled.
            self.assertTrue(app.session_card.stop_btn._enabled)
            self.assertEqual(app.session_card.stop_btn.text,
                             app.t("state.close_app"))
        finally:
            app.runner = None
            app.destroy()

    def test_a_failure_after_a_decided_result_is_not_a_win(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            app.controller._finish({"frames": 100, "actions": 10, "errors": 0,
                         "goals": 2, "uptime": 60.0, "active": 60.0,
                         "avg_fps": 60.0, "mode": "bounty",
                         "brawler": app.pick.id, "ended": True,
                         "finished": True, "won": True, "result": "win",
                         "failed": True, "error": "late crash"})
            self.assertEqual(app.status_pill.text, "retry")
            self.assertNotEqual(app.session_card.state.cget("text"), "won")
            self.assertEqual(app.learning.summary()["sessions"], 0)
            self.assertEqual(app.controller._failures, 1)
        finally:
            app.stop()
            app.destroy()

    def test_closing_with_a_live_runner_leaves_the_session(self):
        class LiveRunner:
            def join(self, timeout=None):
                raise AssertionError("Closing must not join on Tk's thread")

            def is_alive(self):
                return True

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        runner = LiveRunner()
        app.runner = runner
        app._close()
        self.assertTrue(app._stop_event.is_set())
        self.assertIs(app.runner, runner)
        self.assertFalse(app.controller._stopping)

    def test_restart_waits_for_a_leaving_runner(self):
        class LiveRunner:
            def join(self, timeout=None):
                raise AssertionError("Restart must not join on Tk's thread")

            def is_alive(self):
                return True

        app = ui.App("bounty", persist=False, hidden=True, language="en")
        app.runner = LiveRunner()
        try:
            with mock.patch("vanta.ui.app.subprocess.Popen") as launch:
                app.restart_app()
            launch.assert_not_called()
            self.assertTrue(app.controller._stopping)
            self.assertIsNotNone(app._restart_job)
        finally:
            app.runner = None
            app.destroy()

    def test_a_late_summary_after_stop_does_not_start_auto_next(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            app.set_recording(False)
            app.playstyle_file = "missing-playstyle.pyla"
            app.start()
            app.stop()
            for _ in range(80):
                app.update()
                time.sleep(0.005)
            self.assertIsNone(app.controller._auto_job)
            self.assertEqual(app.status_pill.text, "idle")
            self.assertEqual(app.session_card.state.cget("text"), "ready")
            self.assertEqual(app.controller._failures, 0)
        finally:
            app.stop()
            app.destroy()

    def test_a_late_decided_result_after_stop_is_recorded_without_auto_next(self):
        class FakeRunner:
            def __init__(self, *args, **kwargs):
                self.last_progress = time.monotonic()

            def start(self):
                pass

            def join(self, timeout=None):
                return None

            def is_alive(self):
                return False

        for result in ("win", "loss"):
            app = ui.App("bounty", persist=True, hidden=True, language="en")
            try:
                app.set_recording(False)
                with tempfile.TemporaryDirectory() as tmp:
                    app.learning = ui.Learning(
                        path=os.path.join(tmp, "learning.json"), enabled=True)
                    before = app.learning.summary()
                    with mock.patch("vanta.ui.ui_session.Runner", FakeRunner):
                        app.start()
                    app.stop()
                    won = result == "win"
                    app.events.put({
                        "type": "stopped", "session": app.session,
                        "summary": {
                            "frames": 600, "actions": 20, "errors": 0,
                            "goals": 2, "uptime": 60.0, "active": 60.0,
                            "avg_fps": 10.0, "mode": "bounty",
                            "brawler": app.pick.id, "ended": True,
                            "finished": True, "won": won,
                            "result": result, "failed": False, "error": None,
                        },
                    })
                    for _ in range(20):
                        app.update()
                        time.sleep(0.005)
                    self.assertIsNone(app.controller._auto_job)
                    self.assertEqual(app.status_pill.text,
                                     "won" if won else "lost")
                    self.assertEqual(app.session_card.state.cget("text"),
                                     "won" if won else "lost")
                    after = app.learning.summary()
                    self.assertEqual(after["sessions"], before["sessions"] + 1)
                    self.assertEqual(after["finished"], before["finished"] + 1)
            finally:
                app.stop()
                app.destroy()

    def test_a_second_terminal_summary_does_not_erase_the_first(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            summary = {"frames": 600, "actions": 20, "errors": 0,
                       "goals": 2, "uptime": 60.0, "active": 60.0,
                       "avg_fps": 10.0, "mode": "bounty",
                       "brawler": app.pick.id, "ended": True,
                       "finished": True, "won": True, "result": "win",
                       "failed": False, "error": None}
            app.controller._finish(summary)
            app.controller._finish(summary)
            self.assertEqual(app.status_pill.text, "won")
            self.assertEqual(app.session_card.state.cget("text"), "won")
        finally:
            app.destroy()

    def test_a_failed_session_uses_one_failed_state(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.controller._finish({"frames": 0, "actions": 0, "errors": 0, "goals": 0,
                         "uptime": 0.0, "active": 0.0, "avg_fps": 0.0,
                         "mode": "bounty", "brawler": app.pick.id,
                         "ended": False, "finished": False, "won": False,
                         "result": "open", "failed": True, "error": "boom"})
            self.assertEqual(app.status_pill.text, "failed")
            self.assertEqual(app.session_card.state.cget("text"), "failed")
            self.assertEqual(app.session_card.badge.text, "fail")
            self.assertTrue(app.session_card.start_btn._enabled)
        finally:
            app.stop()
            app.destroy()

    def test_cancelling_a_retry_clears_the_retry_state(self):
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            app.set_recording(False)
            app.controller._finish({"frames": 0, "actions": 0, "errors": 0, "goals": 0,
                         "uptime": 0.0, "active": 0.0, "avg_fps": 0.0,
                         "mode": "bounty", "brawler": app.pick.id,
                         "ended": False, "finished": False, "won": False,
                         "result": "open", "failed": True, "error": "boom"})
            self.assertIsNotNone(app.controller._auto_job)
            self.assertEqual(app.session_card.state.cget("text"), "retrying")
            app.stop()
            self.assertIsNone(app.controller._auto_job)
            self.assertEqual(app.status_pill.text, "idle")
            self.assertEqual(app.session_card.state.cget("text"), "ready")
            self.assertEqual(app.session_card.badge.text, "idle")
        finally:
            app.stop()
            app.destroy()

    def test_auto_next_starts_a_second_match(self):
        with mock.patch.dict(runner_module.MODE_SECONDS, {"brawl_ball": 0.5}), \
                mock.patch("vanta.core.learning.MIN_SECONDS", 0.1):
            app = ui.App("brawl_ball", persist=True, hidden=True,
                         language="en")
            try:
                app.set_recording(False)
                app.start()
                for _ in range(500):
                    app.update()
                    time.sleep(0.01)
                    if app.session >= 2 and app.runner is not None:
                        break
                self.assertGreaterEqual(app.session, 2)
                self.assertIsNotNone(app.runner)
                self.assertEqual(app.session_card.state.cget("text"), "running")
            finally:
                app.stop()
                app.destroy()

    def test_the_coach_risk_reaches_the_runner(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            app.set_recording(False)
            with mock.patch.object(app.learning, "aggression", return_value=1.04):
                app.start()
                self.assertAlmostEqual(app.runner.aggression, 1.04)
        finally:
            app.stop()
            app.destroy()

    def test_a_learned_edge_marks_the_page_and_changes_the_pick(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            underdog = app.picker.ranked("bounty")[-1][2]
            with mock.patch.object(
                    app.learning, "bonus",
                    side_effect=lambda mode, bid: 1.0 if bid == underdog.id else 0.0):
                app._refresh_pick()
                app.show_page("brawlers")
                app.update()
                self.assertEqual(app.pick.id, underdog.id)
                self.assertIn(app.t("brawlers.in_form", n=app.pick.learned),
                              app.pages["brawlers"].why.cget("text"))
                card = app.pages["brawlers"].by_id[underdog.id]
                self.assertTrue(card.form)
        finally:
            app.destroy()

    def test_profile_fits_at_the_supported_minimum(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            for _ in range(2):
                app.learning.record("bounty", "piper", 3, 60.0,
                                    finished=True, won=True)
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            app.show_page("profile")
            app.update()
            page = app.pages["profile"]
            body = page.body
            coach = body.winfo_children()[1]
            self.assertGreaterEqual(page.winfo_height(), page.winfo_reqheight())
            self.assertGreaterEqual(coach.body.winfo_height(),
                                    coach.body.winfo_reqheight())
            self.assertEqual(page.cards["win"].value.cget("text"), "100%")
        finally:
            app.destroy()

    def test_a_hidden_app_never_maps(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
        try:
            app.update_idletasks()
            app.update()
            self.assertEqual(app.winfo_ismapped(), 0)
            self.assertEqual(app.winfo_viewable(), 0)
        finally:
            app.destroy()

    def test_two_apps_in_one_process(self):
        # theme.font caches per interpreter; a stale Font dies with its Tk.
        for _ in range(2):
            app = ui.App("brawl_ball", persist=False, hidden=True)
            app.update_idletasks()
            app.destroy()

    def test_a_frame_without_a_player_does_not_raise(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
        try:
            app.controller._frame(_frame(player=None))
            app.update_idletasks()
            self.assertIsNone(app.snaps[-1]["player"])
            self.assertEqual(app.snaps[-1]["frames"], 10)
        finally:
            app.destroy()

    def test_the_playstyle_note_accepts_a_tk_wraplength_value(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
        try:
            page = app.pages["playstyles"]
            page._wrap_note(type("Event", (), {"width": 500})())
            self.assertEqual(int(str(page.note.cget("wraplength"))), 496)
        finally:
            app.destroy()

    def test_the_visible_log_is_bounded(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
        try:
            for index in range(ui.LOG_LINES + ui.LOG_TRIM + 25):
                app._log("line %d" % index)
            text = app.pages["logs"].text
            body = text.get("1.0", "end-1c")
            lines = body.count("\n") + 1
            self.assertLessEqual(lines, ui.LOG_LINES + ui.LOG_TRIM + 1)
            self.assertIn("line %d" % (ui.LOG_LINES + ui.LOG_TRIM + 24), body)
            self.assertNotIn("line 0\n", body)
        finally:
            app.destroy()

    def test_the_console_follows_the_end_only_from_the_end(self):
        """`see("end")` on every line made reading an error impossible.

        The engine writes while a match runs, and a console that jumps to
        the tail on each line cannot be read: the view follows only from
        the end, and an insert under a scrolled-up reader keeps their line.
        """
        app = self._laid_out()
        try:
            app.show_page("logs")
            app.update()
            text = app.pages["logs"].text
            for index in range(140):
                app._log("line %03d" % index)
            app.update()
            # At the end it follows: the newest line is on screen.
            text.yview_moveto(1.0)
            app.update()
            app._log("the newest line")
            app.update()
            self.assertGreaterEqual(text.yview()[1], 0.999)
            self.assertIn("the newest line", text.get("1.0", "end"))
            # Up the page the next line arrives under the reader's line:
            # it must not drag the console down to the engine's tail.
            text.yview_moveto(0.35)
            app.update()
            top = text.index("@0,0")
            self.assertLess(text.yview()[1], 0.999)
            app._log("a line while the reader is up")
            app.update()
            self.assertEqual(text.index("@0,0"), top,
                             "the insert dragged the console away")
            self.assertIn("a line while the reader is up",
                          text.get("1.0", "end"))
            # Off the console, the tail keeps up: coming back reads the
            # newest line, not the one from before the match.
            app.show_page("settings")
            app.update()
            app._log("a line while the console is away")
            app.update()
            app.show_page("logs")
            app.update()
            self.assertGreaterEqual(text.yview()[1], 0.999)
            self.assertIn("a line while the console is away",
                          text.get("1.0", "end"))
            # The bounded trim is the other way to drag a reader: the
            # 2,000-line console drops old lines, and the line being
            # read has to stay under the dropped ones, not slide.
            app.clear_log()
            app.update()
            with (mock.patch.object(ui, "LOG_LINES", 80),
                  mock.patch.object(ui, "LOG_TRIM", 16)):
                for index in range(90):
                    app._log("line %02d" % index)
                app.update()
                text.yview_moveto(0.6)
                app.update()
                line = text.get("@0,0", "@0,0 lineend")
                for index in range(20):
                    app._log("trim %02d" % index)
                app.update()
                self.assertEqual(text.get("@0,0", "@0,0 lineend"), line,
                                 "the trim dragged the console away")
        finally:
            app.destroy()

    def test_the_console_wears_the_roster_rail(self):
        """The console scrolls with the roster's rail, not a native bar."""
        app = self._laid_out()
        try:
            app.show_page("logs")
            app.update()
            page = app.pages["logs"]
            self.assertIsInstance(page.rail, theme.ScrollRail)
            app._log("one line")
            app.update()
            self.assertEqual(int(page.rail.cget("width")), 1,
                             "the rail over a session that fits")
            for index in range(140):
                app._log("line %03d" % index)
            app.update()
            self.assertEqual(int(page.rail.cget("width")), 10,
                             "the rail over a session that scrolls")
            # The rail's track scrolls the console, like the roster's.
            page.text.yview_moveto(0.0)
            app.update()
            self.assertLess(page.text.yview()[0], 0.5)
            _, bottom = page.rail._track()
            page.rail._press(type("Event", (), {"y": bottom - 3})())
            app.update()
            self.assertGreater(page.text.yview()[0], 0.5,
                               "the rail's track did not scroll the console")
            # Clear takes the rail with the session: nothing to scroll.
            app.clear_log()
            app.update()
            self.assertEqual(int(page.rail.cget("width")), 1,
                             "the rail over a cleared console")
        finally:
            app.destroy()

    def test_every_page_starts_its_header_on_one_line(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            headers = set()
            bodies = set()
            centers = set()
            for key in ("dashboard", "queue", "brawlers", "playstyles",
                        "history", "profile", "logs", "settings"):
                app.show_page(key)
                app.update()
                page = app.pages[key]
                header = page.header
                self.assertTrue(header.sub.cget("text"))
                # One page margin and one line: the same block every time.
                self.assertEqual(header.winfo_x(), ui.GUTTER_X)
                self.assertEqual(header.winfo_y(), ui.GUTTER)
                headers.add((header.winfo_height(), header.winfo_y()))
                # A pill or a button does not push the first card down.
                for child in page.winfo_children():
                    if child is header or child.winfo_class() == "Canvas":
                        continue
                    if child.winfo_manager() in ("grid", "pack"):
                        bodies.add(child.winfo_y())
                        break
                # The controls are centred with the sentence, not under it.
                if header.right.winfo_children():
                    centers.add(round(header.sub.winfo_rooty()
                                      + header.sub.winfo_height() / 2.0, 1))
                    for control in header.right.winfo_children():
                        centers.add(round(control.winfo_rooty()
                                          + control.winfo_height() / 2.0, 1))
            self.assertEqual(len(headers), 1,
                             "the page headers are not one block")
            self.assertEqual(len(bodies), 1,
                             "the page bodies start on different lines")
            self.assertLessEqual(max(centers) - min(centers), 1.0,
                                 "a header control is not centred with the sentence")
        finally:
            app.destroy()

    def test_a_page_without_data_says_what_starts_it(self):
        empty = ([], {"sessions": 0, "seconds": 0.0, "frames": 0, "size": 0})
        app = ui.App("bounty", persist=True, hidden=True, language="en")
        try:
            with mock.patch.object(history_page, "scan_history",
                                   return_value=empty):
                app.show_page("history")
                app.update()
                page = app.pages["history"]
                deadline = time.monotonic() + 2.0
                while page.jobs.busy and time.monotonic() < deadline:
                    app.update()
                    time.sleep(0.005)
                app.update()
                self.assertEqual(page.empty.winfo_manager(), "pack")
                self.assertTrue(page.empty.title.cget("text"))
                self.assertTrue(page.empty.hint.cget("text"))
                self.assertIsNotNone(page.empty.button)
                # The totals are still stated, as a zero and not a dash.
                self.assertEqual(page.summary_cards["frames"].value.cget("text"),
                                 "0")
                self.assertEqual(page.summary_cards["time"].value.cget("text"),
                                 "0 s")
        finally:
            app.destroy()

    def test_an_empty_coach_hides_its_six_rows(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.show_page("profile")
            app.update()
            page = app.pages["profile"]
            self.assertEqual(page.empty.winfo_manager(), "pack")
            for row_widget in page.rows:
                self.assertEqual(row_widget.winfo_manager(), "")
        finally:
            app.destroy()

    def test_the_log_page_says_what_it_will_hold(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            page = app.pages["logs"]
            self.assertTrue(page.empty.place_info())
            self.assertEqual(page.empty.title.cget("text"),
                             app.t("empty.logs.title"))
            self.assertEqual(page.empty.hint.cget("text"),
                             app.t("empty.logs.hint"))
            app._log("first real line")
            self.assertFalse(page.empty.place_info())
            self.assertIn("first real line", page.text.get("1.0", "end"))
            app.clear_log()
            self.assertTrue(page.empty.place_info())
        finally:
            app.destroy()

    def test_a_missing_portrait_draws_the_initials(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            app.show_page("brawlers")
            app.update()
            card = app.pages["brawlers"].cards[0]
            self.assertEqual(card.find_withtag("initials"), ())
            app._portraits.clear()
            with mock.patch.object(ui.portraits, "load", return_value=None):
                card._photo_loaded = False
                card._photo = None
                card.load_photo()
                card._draw()
            texts = [card.itemcget(item, "text")
                     for item in card.find_withtag("initials")]
            self.assertEqual(texts, [card.brawler.initials])
        finally:
            app.destroy()

    def test_the_pinned_pick_and_a_manual_pick_are_marked_apart(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            app.show_page("brawlers")
            app.update()
            card = app.pages["brawlers"].by_id["bull"]
            self.assertEqual(card.find_withtag("pin"), ())
            app.set_pinned("bull")
            app.update()
            self.assertNotEqual(card.find_withtag("pin"), ())
            self.assertEqual(card.itemcget(card.find_all()[0], "dash"), "")
            app.set_autopick(False)      # manual: no star, a dashed frame
            app.update()
            self.assertEqual(card.find_withtag("pin"), ())
            self.assertTrue(card.itemcget(card.find_all()[0], "dash"))
        finally:
            app.destroy()

    def test_every_drawn_control_takes_the_keyboard(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            # Pause is disabled before a session exists; Start is the
            # action an idle shell draws, so it is the one that takes keys.
            button = app.session_card.start_btn
            self.assertEqual(str(button.cget("takefocus")), "1")
            self.assertTrue(button.bind("<space>"))
            self.assertTrue(button.bind("<Return>"))
            calls = []
            button.command = lambda: calls.append(1)
            button.invoke()
            self.assertEqual(calls, [1])
            button.set_enabled(False)
            button.invoke()              # a disabled control ignores Space
            self.assertEqual(calls, [1])
            button.set_enabled(True)
            button.focus_force()
            app.update()
            self.assertTrue(button._focused)
            self.assertNotEqual(button.find_withtag("focus"), ())
            button.event_generate("<space>")
            app.update()
            self.assertEqual(calls, [1, 1])
        finally:
            app.stop()
            app.destroy()

    def test_home_never_calls_a_paused_session_running(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.set_recording(False)
            app.start()
            for _ in range(30):
                app.update()
                time.sleep(0.01)
            home = app.pages["home"]
            self.assertEqual(home.status.text, app.t("home.running"))
            self.assertEqual(home.status.tone, theme.OK)
            # The Home's pause is the dashboard's second action: a session
            # gives it the hold it offers, and its own press is the pause.
            self.assertTrue(home.pause._enabled)
            self.assertEqual(home.pause.text, app.t("action.pause"))
            app.toggle_pause()
            for _ in range(10):
                app.update()
                time.sleep(0.01)
            # A held clock is not a live match: copper, never green.
            self.assertEqual(home.status.text, app.t("home.paused"))
            self.assertEqual(home.status.tone, theme.ACCENT)
            self.assertEqual(home.button.text, app.t("home.stop"))
            self.assertEqual(home.pause.text, app.t("action.resume"),
                             "the Home's pause does not offer the resume")
            self.assertFalse(app.live_card.badge.text == "live")
            # The button is the path a user takes, not the method: its own
            # press resumes the clock it holds.
            home.pause.invoke()
            app.update()
            self.assertEqual(home.status.text, app.t("home.running"))
            self.assertEqual(home.status.tone, theme.OK)
            self.assertEqual(home.pause.text, app.t("action.pause"))
        finally:
            app.stop()
            app.destroy()

    def test_the_home_arrows_step_through_the_modes(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            # A rail card answers a pointer, and a pointer needs the card
            # mapped: the window is borderless, transparent and off-screen.
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            home = app.pages["home"]
            before = app.mode_id
            home.step_mode(1)
            self.assertNotEqual(app.mode_id, before,
                                "the home arrows did not change the mode")
            self.assertEqual(home.mode_lbl.cget("text"),
                             modes.get(app.mode_id).name,
                             "the mode label did not follow the mode")
            # The rail reads the same order from the next mode: the one the
            # session is on is the strip right above it, not a card again.
            order = [mode.id for mode in modes.MODES.values()]
            index = order.index(app.mode_id)
            self.assertEqual(
                [card.mode.id for card in home.rail_cards],
                [order[(index + column + 1) % len(order)]
                 for column in range(len(home.rail_cards))],
                "the home queue does not follow the mode's order")
            self.assertNotIn(app.mode_id,
                             [card.mode.id for card in home.rail_cards],
                             "the home queue repeats the mode above it")
            self.assertEqual(
                home.rail_pos.cget("text"),
                app.t("home.queue.position", i=(index + 1) % len(order) + 1,
                       n=len(order)),
                "the home queue names another place in the order")
            home.step_mode(-1)
            self.assertEqual(app.mode_id, before)
            for _ in range(len(modes.MODES)):
                home.step_mode(1)
            self.assertEqual(app.mode_id, before,
                             "the selector does not wrap")
            # A card is a real way in: the press and release a pointer
            # makes switch the mode, and the rail answers with its next
            # card instead of the one the pointer pressed.
            order = [mode.id for mode in modes.MODES.values()]
            card = home.rail_cards[0]
            hope = card.mode.id
            card.event_generate("<ButtonPress-1>", x=8, y=8)
            card.event_generate("<ButtonRelease-1>", x=8, y=8)
            app.update()
            self.assertEqual(app.mode_id, hope,
                             "a press on the home queue did not switch the mode")
            self.assertEqual(home.rail_cards[0].mode.id,
                             order[(order.index(hope) + 1) % len(order)],
                             "the home queue did not recentre on the press")
        finally:
            app.destroy()

    def test_the_palette_tags_the_modes_in_the_page_language(self):
        app = ui.App("bounty", persist=False, hidden=True, language="es")
        try:
            tags = {category for _label, category, _run
                    in app.palette.build_commands()}
            self.assertIn(app.t("palette.cat.mode"), tags)
            self.assertNotIn("mode", tags)
        finally:
            app.destroy()

    def test_the_palette_keeps_its_keys_when_focus_moves(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            palette = app.palette
            # The keys live on the palette, not only on its entry: a click on
            # a row left them dead until the entry was clicked again.
            self.assertTrue(palette.bind("<Up>"))
            self.assertTrue(palette.list.bind("<Down>"))
            palette.open()
            app.update()
            self.assertTrue(app.palette_open)
            self.assertEqual(palette.selected, 0)
            # Every page is reachable from the menu, including the Home
            # the rail opens on: it used to be the one page left out.
            labels = [row[2].cget("text") for row in palette.rows]
            self.assertIn("open home", labels)
            self.assertEqual(palette._escape(), "break")
            self.assertFalse(app.palette_open)
        finally:
            app.destroy()

    def test_the_palette_rewrites_its_rows_instead_of_rebuilding_them(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            palette = app.palette
            palette.open()
            app.update()
            first = palette.rows[0]
            self.assertEqual(first[0].winfo_reqheight(), 36,
                             "the row lost the height the palette is laid out for")
            palette.entry.insert(0, "settings")
            palette._refresh()
            app.update()
            self.assertIs(palette.rows[0], first,
                          "a keystroke rebuilt the rows")
            self.assertIn("settings", first[2].cget("text"))
            palette.entry.delete(0, "end")
            palette.entry.insert(0, "zzzz")
            palette._refresh()
            app.update()
            self.assertEqual(first[0].grid_info(), {},
                             "an empty match still shows a row")
            self.assertTrue(palette.empty.grid_info(),
                            "the empty state is not where the rows were")
        finally:
            app.destroy()

    def test_the_palette_reaches_a_row_past_its_eight(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            palette = app.palette
            palette.open()
            palette.entry.delete(0, "end")
            palette.entry.insert(0, "play")
            palette._refresh()
            app.update()
            total = len(palette.matches)
            self.assertGreater(total, len(palette.rows))
            # The selection walks the whole list, not the eight rows:
            # the last command used to be unreachable from the keys.
            wanted = total - 1
            palette.selected = wanted
            palette._refresh()
            app.update()
            self.assertGreaterEqual(palette._offset, 1)
            row = palette.rows[wanted - palette._offset]
            self.assertIn("play", row[2].cget("text"))
            self.assertTrue(palette.count.cget("text"))
            # A click on the visible row runs the match the offset
            # points at, not the row the mouse landed on.
            before = app.mode_id
            row[0].event_generate("<Button-1>", x=5, y=5)
            app.update()
            self.assertNotEqual(app.mode_id, before)
            self.assertFalse(app.palette_open)
            palette.open()
            app.update()
            palette._move(-1)
            app.update()
            everything = len(palette.matches)
            self.assertEqual(palette.selected, everything - 1)
            self.assertEqual(palette._offset, everything - len(palette.rows))
            palette._move(1)
            app.update()
            self.assertEqual(palette.selected, 0)
            self.assertEqual(palette._offset, 0)
        finally:
            app.destroy()

    def test_the_palette_dims_the_page_behind_it(self):
        """The page goes dark, the content keeps its size, the rail stays."""
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            palette = app.palette
            self.assertFalse(palette.scrim.winfo_ismapped())
            palette.open()
            app.update()
            self.assertTrue(palette.scrim.winfo_ismapped(),
                            "the page stays lit under the sheet")
            self.assertEqual(palette.scrim.winfo_width(),
                             app.content.winfo_width(),
                             "the scrim misses part of the page")
            self.assertEqual(palette.scrim.master, app.content,
                             "the scrim would dim the rail too")
            self.assertEqual(palette._escape(), "break")
            app.update()
            self.assertFalse(palette.scrim.winfo_ismapped(),
                             "the scrim stayed over the page")
        finally:
            app.destroy()

    def test_a_page_change_closes_the_palette(self):
        """The page rises over the sheet, so the sheet has to go first."""
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.geometry("1120x700+-16000+-16000")
            app.deiconify()
            app.update()
            app.toggle_palette()
            app.update()
            self.assertTrue(app.palette_open)
            app.show_page("dashboard")
            app.update()
            self.assertFalse(app.palette_open,
                             "the palette stayed behind the new page")
            self.assertFalse(app.palette.winfo_ismapped(),
                             "the palette is hidden under the page")
            self.assertFalse(app.palette.scrim.winfo_ismapped(),
                              "the page stayed dim behind it")
            app.toggle_palette()
            app.update()
            self.assertTrue(app.palette_open,
                            "the next Ctrl K did not open it")
        finally:
            app.destroy()


    def test_destroy_lets_go_of_the_portraits_before_the_root(self):
        app = ui.App("bounty", persist=False, hidden=True, language="en")
        try:
            photo = app.portrait("bull", 34)
            self.assertTrue(photo)
            name = str(photo)
            image = weakref.ref(photo)
            paths = [str(page) for page in app.pages.values()]
            del photo
            app._release_pages()
            gc.collect()
            self.assertIsNone(image(), "the PhotoImage outlived the root")
            for path in paths:
                self.assertEqual(app.tk.call("winfo", "exists", path), 0,
                                 "a page frame outlived its portraits")
            self.assertEqual(app._portraits, {})
            self.assertEqual(app.pages, {})
            self.assertNotIn(name, app.tk.call("image", "names"))
        finally:
            app.destroy()


class FormatTest(unittest.TestCase):
    """The words every page prints: one duration, one count, one spelling."""

    def test_the_profile_speaks_every_language_with_one_finished_session(self):
        for code in ("es", "en", "pt"):
            app = ui.App("bounty", persist=False, hidden=True, language=code)
            try:
                app.learning.enabled = True
                app.learning.record("bounty", "bull", 0, 30.0, 60, 0)
                app.learning.record("bounty", "bull", 1, 30.0, 60, 1)
                app.show_page("profile")
                app.update()
                page = app.pages["profile"]
                for label in (page.best_role, page.best_rate):
                    text = label.cget("text")
                    self.assertNotIn("{", text, code)
            finally:
                app.destroy()

    def test_the_counts_agree_with_a_single_number(self):
        strings = i18n.STRINGS
        self.assertEqual(
            strings["profile.record"]["es"].format(
                finished=1, wins=1, losses=0, es=""),
            "1 terminado  \u00b7  1-0")
        self.assertEqual(
            strings["coach.sessions_record"]["es"].format(
                sessions=1, wins=1, losses=0, es=""),
            "1 sesi\u00f3n  \u00b7  1-0")
        self.assertEqual(
            strings["coach.sessions_goals"]["es"].format(
                sessions=1, goals=1, es="", es_g=""),
            "1 sesi\u00f3n  \u00b7  1 gol")
        self.assertEqual(
            strings["profile.best_goals"]["es"].format(
                role="Tanque", goals=1, n=1, es="", es_g=""),
            "Tanque \u00b7 1 gol en 1 sesi\u00f3n")

    def test_a_duration_reads_like_a_person_says_it(self):
        self.assertEqual(ui.fmt_duration(42), "42 s")
        self.assertEqual(ui.fmt_duration(252), "4 min 12 s")
        self.assertEqual(ui.fmt_duration(4321), "1 h 12 min")

    def test_a_count_is_grouped_with_a_thin_space(self):
        self.assertEqual(ui.fmt_count(999), "999")
        self.assertEqual(ui.fmt_count(1234), "1 234")
        self.assertEqual(ui.fmt_count(1234567), "1 234 567")
        self.assertEqual(ui.fmt_count(None), "\u2014")


class HistoryScanTest(unittest.TestCase):
    def test_a_history_page_paints_the_scan_after_its_worker_lands(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 10.0, "mode": "bounty"}) + "\n")
                fh.write(json.dumps({"t": 13.0, "end": True,
                                     "mode": "bounty", "result": "win",
                                     "brawler": "darryl", "goals": 2,
                                     "frames": 3}) + "\n")
            app = ui.App("bounty", persist=False, hidden=True, language="en")
            try:
                page = app.pages["history"]
                release = threading.Event()
                real = history.scan_history

                def slow(limit=7, cancel=None):
                    release.wait(1.0)
                    return real(limit=limit)

                with mock.patch.object(history, "logs_dir", return_value=tmp), \
                        mock.patch.object(history_page, "scan_history",
                                          side_effect=slow):
                    app.show_page("history")
                    app.update()
                    self.assertTrue(page.jobs.busy)
                    self.assertEqual(page.rows, [])
                    release.set()
                    deadline = time.monotonic() + 2.0
                    while page.jobs.busy and time.monotonic() < deadline:
                        app.update()
                        time.sleep(0.005)
                    app.update()
                self.assertEqual(len(page.rows), 1)
                self.assertFalse(page.empty.place_info())
            finally:
                app.destroy()
        history.clear_cache()

    def test_a_second_scan_reuses_the_same_log_reads(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            for at in range(80):
                path = os.path.join(tmp, "match_%d_bounty.jsonl" % at)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"t": 0.0, "mode": "bounty"},
                                         separators=(",", ":")) + "\n")
            real = history.read_log
            calls = []

            def counted(path):
                calls.append(path)
                return real(path)

            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log", side_effect=counted):
                _entries, first = ui.scan_history(limit=7)
                _entries, second = ui.scan_history(limit=7)
            self.assertEqual(len(calls), 80)
            self.assertEqual(first["sessions"], 80)
            self.assertEqual(second, first)
        history.clear_cache()

    def test_a_fresh_process_reuses_the_persisted_index(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            for at in range(2):
                path = os.path.join(tmp, "match_%d_bounty.jsonl" % at)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"t": float(at), "mode": "bounty"}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                _entries, first = ui.scan_history(limit=7)
            # A new process has no memory cache: only the file can make the
            # second start cheap, and a stale index would be worse than none.
            history.clear_cache()

            def unreadable(path):
                raise AssertionError("a persisted index still parsed %s" % path)

            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log", side_effect=unreadable):
                _entries, second = ui.scan_history(limit=7)
            self.assertEqual(second, first)
            self.assertEqual(second["sessions"], 2)
        history.clear_cache()

    def test_an_appended_log_reads_only_that_log(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            paths = [os.path.join(tmp, "match_%d_bounty.jsonl" % at)
                     for at in range(2)]
            for path, at in zip(paths, (10.0, 20.0), strict=False):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"t": at, "mode": "bounty"}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                ui.scan_history(limit=7)
            with open(paths[1], "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 23.0, "end": True,
                                     "mode": "bounty", "result": "win",
                                     "frames": 3}) + "\n")
            real = history.read_log
            calls = []

            def counted(path):
                calls.append(os.path.basename(path))
                return real(path)

            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log", side_effect=counted):
                entries, totals = ui.scan_history(limit=7)
            self.assertEqual(calls, ["match_1_bounty.jsonl"])
            self.assertEqual(totals["sessions"], 2)
            self.assertEqual(entries[0]["result"], "win")
        history.clear_cache()

    def test_a_deleted_log_leaves_the_totals_with_it(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            paths = [os.path.join(tmp, "match_%d_bounty.jsonl" % at)
                     for at in range(3)]
            for path, at in zip(paths, (10.0, 20.0, 30.0), strict=False):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"t": at, "mode": "bounty"}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                _entries, first = ui.scan_history(limit=7)
                os.remove(paths[1])
                _entries, second = ui.scan_history(limit=7)
                _entries, third = ui.scan_history(limit=7)
            self.assertEqual(first["sessions"], 3)
            self.assertEqual(second["sessions"], 2)
            self.assertEqual(third["sessions"], 2)
        history.clear_cache()

    def test_a_deleted_log_is_seen_even_when_the_folder_stamp_is_stale(self):
        # Windows does not always stamp the folder when a child is deleted,
        # so the fast path must also compare the folder's names with the
        # index instead of trusting the stamp alone.
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            paths = [os.path.join(tmp, "match_%d_bounty.jsonl" % at)
                     for at in range(3)]
            for path, at in zip(paths, (10.0, 20.0, 30.0), strict=False):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"t": at, "mode": "bounty"}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                _entries, first = ui.scan_history(limit=7)
                stamp = os.stat(tmp).st_mtime_ns
                os.remove(paths[1])
                os.utime(tmp, ns=(stamp, stamp))
                _entries, second = ui.scan_history(limit=7)
            self.assertEqual(first["sessions"], 3)
            self.assertEqual(second["sessions"], 2)
        history.clear_cache()

    def test_a_cancelled_scan_does_not_leave_its_totals(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            for at in range(2):
                path = os.path.join(tmp, "match_%d_bounty.jsonl" % at)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"t": float(at), "mode": "bounty"})
                             + "\n")
            release = threading.Event()
            real = history.read_log

            def cancel_after_one(path):
                release.set()
                return real(path)

            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log",
                                      side_effect=cancel_after_one):
                entries, partial = ui.scan_history(limit=7,
                                                    cancel=release.is_set)
            self.assertEqual(partial["sessions"], 1)
            self.assertEqual(len(entries), 1)
            # An abandoned scan is not the folder: the next open still reads
            # both logs instead of trusting half a header.
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                _entries, fresh = ui.scan_history(limit=7)
            self.assertEqual(fresh["sessions"], 2)
        history.clear_cache()

    def test_sessions_count_only_the_logs_that_read(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            good = os.path.join(tmp, "match_1_bounty.jsonl")
            bad = os.path.join(tmp, "match_2_bounty.jsonl")
            for path, at in ((good, 10), (bad, 20)):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"t": float(at), "mode": "bounty"},
                                         separators=(",", ":")) + "\n")
            real = history.read_log

            def unreadable(path):
                if path == bad:
                    raise OSError("gone mid-scan")
                return real(path)

            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log", side_effect=unreadable):
                entries, totals = ui.scan_history(limit=7)
            self.assertEqual(totals["sessions"], 1)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["frames"], 3)
        history.clear_cache()

    def test_a_large_compact_malformed_line_is_discarded(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                for at in range(300):
                    fh.write(json.dumps({"t": float(at), "mode": "bounty"},
                                         separators=(",", ":")) + "\n")
                # Balanced braces and a plausible prefix, but not JSON.
                fh.write('{"t":300.0,"mode":"bounty",garbage}\n')
                fh.write(json.dumps({"t": 300.0, "end": True,
                                     "mode": "bounty", "result": "win"},
                                    separators=(",", ":")) + "\n")
            self.assertGreater(os.path.getsize(path), 8 * 1024)
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                entries, totals = ui.scan_history(limit=7)
            self.assertEqual(totals["frames"], 900)
            self.assertEqual(entries[0]["frames"], 900)
            self.assertAlmostEqual(entries[0]["seconds"], 299.0)
            self.assertEqual(entries[0]["result"], "win")
        history.clear_cache()

    def test_a_large_log_with_a_torn_first_or_middle_line_is_exact(self):
        for broken_at in (0, 150):
            with self.subTest(broken_at=broken_at):
                history.clear_cache()
                with tempfile.TemporaryDirectory() as tmp:
                    path = os.path.join(tmp, "match_test_bounty.jsonl")
                    lines = [json.dumps({"t": float(at), "mode": "bounty"})
                             for at in range(300)]
                    lines[broken_at] = '{"t": 1.0'
                    lines.append(json.dumps({"t": 300.0, "end": True,
                                             "mode": "bounty",
                                             "result": "win",
                                             "frames": 300}))
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write("\n".join(lines) + "\n")
                    self.assertGreater(os.path.getsize(path), 8 * 1024)
                    with mock.patch.object(history, "logs_dir", return_value=tmp):
                        entries, totals = ui.scan_history(limit=7)
                    self.assertEqual(totals["frames"], 300)
                    self.assertEqual(entries[0]["frames"], 300)
                    # A torn first line is before t=0; a torn middle line
                    # removes only itself, so the full span is unchanged.
                    self.assertAlmostEqual(entries[0]["seconds"],
                                           298.0 if broken_at == 0 else 299.0)
                    self.assertEqual(entries[0]["mode"], "Bounty")
        history.clear_cache()

    def test_a_large_log_reads_its_tail_and_skips_a_torn_last_line(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                for at in range(300):
                    fh.write(json.dumps({"t": float(at), "mode": "bounty"})
                             + "\n")
                fh.write(json.dumps({"t": 300.0, "end": True,
                                     "mode": "bounty", "result": "win",
                                     "frames": 300}) + "\n")
                fh.write('{"t": 301.0')
            self.assertGreater(os.path.getsize(path), 8 * 1024)
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                entries, totals = ui.scan_history(limit=7)
            self.assertEqual(totals["frames"], 300)
            self.assertEqual(entries[0]["frames"], 300)
            self.assertEqual(entries[0]["result"], "win")
            self.assertAlmostEqual(entries[0]["seconds"], 299.0)
        history.clear_cache()

    def test_a_large_unfinished_log_has_no_result_and_keeps_its_frames(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                for at in range(300):
                    fh.write(json.dumps({"t": float(at), "mode": "bounty"})
                             + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                entries, totals = ui.scan_history(limit=7)
            self.assertEqual(totals["frames"], 900)
            self.assertEqual(entries[0]["frames"], 900)
            self.assertIsNone(entries[0]["result"])
        history.clear_cache()

    def test_a_finished_session_says_how_it_went(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 10.0, "mode": "bounty"}) + "\n")
                fh.write(json.dumps({"t": 12.0, "mode": "bounty"}) + "\n")
                fh.write(json.dumps({"t": 13.0, "end": True, "mode": "bounty",
                                      "result": "win", "brawler": "darryl",
                                      "goals": 2, "kills": 3, "deaths": 1,
                                      "frames": 3, "damage": 1200.4}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                entries, totals = ui.scan_history(limit=7)
            self.assertEqual(entries[0]["frames"], 3)
            self.assertEqual(entries[0]["result"], "win")
            self.assertEqual(entries[0]["brawler"], "darryl")
            self.assertEqual(entries[0]["goals"], 2)
            self.assertEqual(entries[0]["kills"], 3)
            self.assertEqual(entries[0]["deaths"], 1)
            self.assertEqual(entries[0]["damage"], 1200)
            self.assertFalse(entries[0]["failed"])
            self.assertEqual(totals["frames"], 3)

    def test_a_failed_session_is_marked_as_a_failure(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 10.0, "mode": "bounty"}) + "\n")
                fh.write(json.dumps({"t": 13.0, "end": True, "mode": "bounty",
                                      "result": "win", "brawler": "darryl",
                                      "failed": True, "frames": 3}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                app = ui.App("bounty", persist=False, hidden=True, language="es")
                try:
                    page = app.pages["history"]
                    page.reload()
                    texts = []
                    for row in page.rows:
                        with mock.patch.object(row, "winfo_width",
                                               return_value=800), mock.patch.object(
                                row, "winfo_height", return_value=54):
                            row._draw()
                        texts += [row.itemcget(item, "text")
                                  for item in row.find_all()
                                  if row.type(item) == "text"]
                    self.assertTrue(any("falla" in str(t) for t in texts), texts)
                    self.assertFalse(any("victoria" in str(t) for t in texts),
                                     texts)
                finally:
                    app.destroy()
        history.clear_cache()


    def test_a_history_row_says_how_the_session_went(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 10.0, "mode": "bounty"}) + "\n")
                fh.write(json.dumps({"t": 12.0, "mode": "bounty"}) + "\n")
                fh.write(json.dumps({"t": 13.0, "end": True, "mode": "bounty",
                                      "result": "win", "brawler": "darryl",
                                      "kills": 3, "deaths": 1,
                                      "damage": 1200.0}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                app = ui.App("bounty", persist=False, hidden=True, language="es")
                try:
                    page = app.pages["history"]
                    page.reload()
                    texts = []
                    for row in page.rows:
                        # A hidden window has no geometry: give the row the
                        # width the list would have and let it draw.
                        with mock.patch.object(row, "winfo_width",
                                               return_value=800), mock.patch.object(
                                row, "winfo_height", return_value=54):
                            row._draw()
                        texts += [row.itemcget(item, "text")
                                  for item in row.find_all()
                                  if row.type(item) == "text"]
                    self.assertTrue(any("victoria" in str(t) for t in texts), texts)
                    self.assertTrue(any("3 bajas" in str(t) for t in texts), texts)
                    self.assertTrue(any("1 muerte" in str(t) for t in texts), texts)
                    self.assertTrue(any("1 200 de da\u00f1o" in str(t)
                                        for t in texts), texts)
                    self.assertTrue(any("Darryl" in str(t) or "darryl" in str(t)
                                        for t in texts), texts)
                finally:
                    app.destroy()
        history.clear_cache()

    def test_a_log_is_parsed_once_and_reused(self):
        history.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_test_bounty.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 10.0, "mode": "bounty"}) + "\n")
                fh.write(json.dumps({"t": 12.5, "mode": "bounty"}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log", wraps=history.read_log) as read:
                entries, totals = ui.scan_history(limit=7)
                self.assertEqual(read.call_count, 1)
                again, totals_again = ui.scan_history(limit=7)
                self.assertEqual(read.call_count, 1)
            self.assertIsNone(entries[0]["result"])
            self.assertEqual(entries[0]["mode"], "Bounty")
            self.assertEqual(totals["frames"], 6)
            self.assertAlmostEqual(totals_again["seconds"], 2.5)
            self.assertEqual(again[0]["frames"], 6)

            # A finished log is still being written by its runner; the next
            # page open must see the new tail, not the cached prefix.
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 15.0, "mode": "bounty"}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log", wraps=history.read_log) as read:
                _entries, refreshed = ui.scan_history(limit=7)
                self.assertEqual(read.call_count, 1)
            self.assertEqual(refreshed["frames"], 9)
            self.assertEqual(totals["frames"], 6)
            self.assertAlmostEqual(refreshed["seconds"], 5.0)

@unittest.skipUnless(TK, "tkinter needs a display")
class RadarTest(unittest.TestCase):
    def tearDown(self):
        import gc
        gc.collect()

    def test_radar_without_a_player_only_draws_rings(self):
        root = tk.Tk()
        root.withdraw()
        try:
            radar = theme.Radar(root, size=76)
            radar.set_state({"live": True, "player": None,
                             "enemies": [(10.0, 10.0)], "teammates": [],
                             "ball": None, "objective": (5.0, 5.0),
                             "range": 300.0})
            radar.rotate(0.1)
            self.assertIsNone(radar.state.get("player"))
        finally:
            root.destroy()

class SelftestTest(unittest.TestCase):
    """The UI's own smoke test: it is what runs when no window can open."""

    def test_the_selftest_passes_and_its_report_names_every_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ui-selftest.txt")
            result = ui.selftest_ui(path)
            with open(path, encoding="utf-8") as fh:
                report = fh.read()
            self.assertEqual(result, 0, report)
        self.assertIn("pages: %d" % len(ui.NAV), report)
        self.assertIn("nav items: %d" % len(ui.NAV), report)
        self.assertIn("brawler cards: %d" % len(ROSTER), report)
        # The packaged app shipped without roster photos once: the report
        # names every one of them, and the build gate reads this line.
        self.assertIn("brawler photos: %d of %d" % (len(ROSTER), len(ROSTER)),
                      report)
        self.assertIn("queue title: queue  rows: %d" % len(modes.MODES), report)
        # The report counts its claims: a deleted check must fail here.
        self.assertIn("checks: 35", report)
        self.assertEqual(report.splitlines()[-1], "OK")


class PitchDetailTest(unittest.TestCase):
    """The field's detail: its pips, its two colour families and its numbers."""

    def test_the_pips_are_the_magazine_in_thirds(self):
        for value, pips in ((1.0, (True, True, True)),
                            (2 / 3, (True, True, False)),
                            (0.0, (False, False, False)),
                            (None, ()),
                            (1.7, (True, True, True)),
                            (-0.2, (False, False, False))):
            self.assertEqual(ui.ammo_pips(value), pips, value)

    def test_the_two_tints_stay_in_their_own_family(self):
        # Green player, red enemy: a full-health enemy must never wear the
        # player's green, and the player's ring must never wear the enemy red.
        for value in (0.0, 0.35, 0.7, 1.0):
            self.assertNotEqual(ui.enemy_tone(value), theme.OK, value)
            self.assertNotEqual(ui.hp_tone(value), theme.BAD, value)
        self.assertNotEqual(ui.ENEMY_NUMBER, theme.OK,
                            "the enemy % must never be the player's green")

    def test_the_legend_explains_the_held_style(self):
        for lang, word in (("es", "atenuado"), ("en", "dimmed"),
                           ("pt", "esmaecido")):
            legend = i18n.tr(lang, "live.legend")
            self.assertIn(word, legend, lang)
            self.assertIn("%", legend, lang)

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_card_and_the_field_tell_the_same_story(self):
        # The field dims a held reading; the card beside it must say so too,
        # or the two surfaces disagree about the same frame.
        root = tk.Tk()
        root.withdraw()
        try:
            card = ui.SituationCard(root, SimpleNamespace(
                t=lambda key: i18n.tr("en", key)))
            card.update_from({"hp": 0.5, "ammo": 2 / 3, "pressure": 0.4,
                              "stale": ["hp"], "stage": "match"})
            self.assertIn("held: hp", card.footer.cget("text"))
            self.assertEqual(card.meters["health"].val.cget("fg"),
                             theme.MUTED, "the card dims what the field dashes")
            card.update_from({"hp": 0.5, "ammo": 2 / 3, "pressure": 0.4,
                              "stale": [], "stage": "match"})
            self.assertNotIn("held:", card.footer.cget("text"))
            self.assertEqual(card.meters["health"].val.cget("fg"),
                             theme.TEXT)
            card.set_idle()
            self.assertEqual(card.meters["health"].val.cget("fg"),
                             theme.TEXT, "idle must not stay held")
            card.update_from({"hp": None, "ammo": None, "stage": "match"})
            self.assertEqual(card.meters["health"].val.cget("text"),
                             "\u2014",
                             "an unknown bar must not read as 0%")
        finally:
            root.destroy()

    def test_the_view_keeps_every_field_the_field_reads(self):
        # A hand-kept eased-key list dropped `stale` once and the held ring
        # never reached the screen: the app side is where it broke. The view
        # keeps exactly the declared keys, not the whole frame message.
        app = SimpleNamespace(view={})
        ui.App._ease_view(app, {"player": (600.0, 500.0), "hp": 0.5,
                                "stale": ["hp"], "move": (0.0, 0.0)})
        self.assertEqual(app.view["stale"], ["hp"])
        ui.App._ease_view(app, {"player": (610.0, 500.0), "hp": 0.4,
                                "stale": [], "move": (1.0, 0.0),
                                "fps": 60.0, "stage": "match"})
        self.assertEqual(app.view["stale"], [])
        self.assertNotEqual(app.view["hp"], 0.4, "the bar still glides")
        self.assertEqual(set(app.view), set(ui.FIELD_KEYS),
                         "the view keeps the field's keys, not the message")

    def test_the_small_numbers_stay_legible_on_the_field(self):
        self.assertGreaterEqual(contrast(ui.ENEMY_NUMBER, theme.SURFACE), 4.5,
                                "the enemy % is unreadable at a glance")
        self.assertGreaterEqual(contrast(ui.hp_tone(0.0), theme.SURFACE), 3.0,
                                "the dying player's ring fades into the field")
        self.assertGreaterEqual(contrast(ui.BAR_TRACK, ui.BODY_HALO), 2.5,
                                "the empty half of the ring disappears")
        self.assertGreaterEqual(contrast(ui.BAR_TRACK, ui.ARENA), 2.5)
        self.assertGreaterEqual(contrast(ui.PIP_EMPTY, ui.ARENA), 2.5,
                                "0/3 and no reading look the same")

    def test_an_enemy_health_glides_instead_of_snapping(self):
        eased = ui.ease_enemies([(100.0, 100.0, 0.2)],
                                 [(100.0, 100.0, 0.6)], k=0.5)
        self.assertEqual(len(eased), 1)
        self.assertAlmostEqual(eased[0][2], 0.4, places=6)
        known = ui.ease_enemies([(1.0, 1.0, None)], [(1.0, 1.0, 0.5)], k=0.5)
        self.assertEqual(known[0][2], 0.5, "an unknown bar is not invented")

    @unittest.skipUnless(TK, "needs a real Tk")
    def _field(self, view):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        pitch = ui.Pitch(root, 520, 300)
        pitch.set_view(view, [], 0.0)
        pitch.update_idletasks()
        return pitch

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_field_draws_every_mark(self):
        pitch = self._field({"player": (600.0, 500.0), "hp": 0.5,
                             "ammo": 2 / 3, "super": 0.5,
                             "enemies": [(700.0, 500.0, 0.4)]})
        for tag in ("player_hp", "player_hp_track", "player_super",
                    "player_ammo", "enemy_hp", "enemy_hp_track",
                    "enemy_hp_number"):
            self.assertTrue(pitch.find_withtag(tag), tag)
        number = pitch.find_withtag("enemy_hp_number")[0]
        self.assertEqual(pitch.itemcget(number, "text"), "40")
        self.assertEqual(pitch.itemcget(number, "fill"), ui.ENEMY_NUMBER)

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_field_keeps_its_marks_apart(self):
        pitch = self._field({"player": (600.0, 500.0), "hp": 0.5,
                             "ammo": 2 / 3, "super": 0.5,
                             "enemies": [(700.0, 500.0, 0.4)]})
        pips = pitch.bbox("player_ammo")
        self.assertLessEqual(pitch.bbox("player_super")[3], pips[1],
                             "the pips sit on the super arc")
        self.assertLessEqual(pitch.bbox("player_hp_track")[3], pips[1],
                             "the pips sit on the health ring")
        # The body's filled halo is wider than the health ring: drawn after
        # the ring it would hide it completely.
        body = pitch.find_withtag("player_body")[0]
        self.assertLess(body, pitch.find_withtag("player_hp")[0],
                        "the body covers the health ring")

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_a_fresh_magazine_is_lit(self):
        pitch = self._field({"player": (600.0, 500.0), "hp": 0.5,
                             "ammo": 2 / 3, "super": 0.5})
        pips = pitch.find_withtag("player_ammo")
        self.assertEqual(pitch.itemcget(pips[0], "fill"), theme.TEXT)
        self.assertEqual(pitch.itemcget(pips[2], "fill"), ui.PIP_EMPTY,
                         "the empty third pip is quiet")

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_a_held_magazine_and_super_are_drawn_as_held(self):
        root = tk.Tk()
        root.withdraw()
        try:
            pitch = ui.Pitch(root, 520, 300)
            pitch.set_view({"player": (600.0, 500.0), "hp": 0.9,
                            "ammo": 1.0, "super": 0.8,
                            "stale": ["ammo", "super"]}, [], 0.0)
            pip = pitch.find_withtag("player_ammo")[0]
            self.assertNotEqual(pitch.itemcget(pip, "fill"), theme.TEXT)
            halo = pitch.find_withtag("player_super")[0]
            self.assertEqual(pitch.itemcget(halo, "dash"), "2 2")
        finally:
            root.destroy()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_unknown_health_is_not_an_empty_ring(self):
        root = tk.Tk()
        root.withdraw()
        try:
            pitch = ui.Pitch(root, 520, 300)
            base = {"player": (600.0, 500.0), "ammo": 1.0, "super": 0.5}
            pitch.set_view(dict(base, hp=None), [], 0.0)
            self.assertFalse(pitch.find_withtag("player_hp_track"),
                             "unknown health must draw no gauge")
            pitch.set_view(dict(base, hp=0.0), [], 0.0)
            self.assertTrue(pitch.find_withtag("player_hp_track"),
                            "0% is a known, empty gauge")
            self.assertFalse(pitch.find_withtag("player_hp"))
            pitch.set_view(dict(base, hp=0.0, stale=["hp"]), [], 0.0)
            track = pitch.find_withtag("player_hp_track")[0]
            self.assertEqual(pitch.itemcget(track, "dash"), "2 2",
                             "a held zero still says it is held")
            self.assertEqual(pitch.itemcget(track, "outline"),
                             ui.BAR_TRACK, "the track keeps its visible tone")
        finally:
            root.destroy()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_held_zero_magazine_and_super_still_say_held(self):
        # A zero is the one value with no mark of its own: the empty pips and
        # the missing halo look exactly like a fresh 0/3 and an empty super.
        root = tk.Tk()
        root.withdraw()
        try:
            pitch = ui.Pitch(root, 520, 300)
            base = {"player": (600.0, 500.0), "hp": 0.5, "ammo": 0.0,
                    "super": 0.0}
            pitch.set_view(dict(base), [], 0.0)
            self.assertFalse(pitch.find_withtag("player_ammo_held"))
            self.assertFalse(pitch.find_withtag("player_super"))
            track = pitch.find_withtag("player_super_track")[0]
            self.assertEqual(pitch.itemcget(track, "dash"), "")
            pitch.set_view(dict(base, stale=["ammo", "super"]), [], 0.0)
            rule = pitch.find_withtag("player_ammo_held")[0]
            self.assertEqual(pitch.itemcget(rule, "dash"), "2 2")
            track = pitch.find_withtag("player_super_track")[0]
            self.assertEqual(pitch.itemcget(track, "dash"), "2 2")
            self.assertFalse(pitch.find_withtag("player_super"),
                             "a zero super has no filler arc")
            pips = pitch.bbox("player_ammo")
            self.assertGreaterEqual(pitch.bbox("player_ammo_held")[1], pips[3],
                                    "the held rule clears the pips")
        finally:
            root.destroy()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_an_unknown_super_is_not_an_empty_one(self):
        # Unknown and 0% must not look alike in the field, as with health.
        root = tk.Tk()
        root.withdraw()
        try:
            pitch = ui.Pitch(root, 520, 300)
            pitch.set_view({"player": (600.0, 500.0), "super": None}, [], 0.0)
            self.assertFalse(pitch.find_withtag("player_super_track"),
                             "an unknown super must draw no gauge")
            pitch.set_view({"player": (600.0, 500.0), "super": 0.0}, [], 0.0)
            self.assertTrue(pitch.find_withtag("player_super_track"),
                            "0% is a known, empty gauge")
            self.assertFalse(pitch.find_withtag("player_super"))
        finally:
            root.destroy()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_enemy_percent_stays_inside_the_arena(self):
        root = tk.Tk()
        root.withdraw()
        try:
            for width in (508, 520, 623):
                pitch = ui.Pitch(root, width, 300)
                for hp in (0.4, 1.0):
                    for x, y in ((20.0, 20.0), (1260.0, 20.0), (20.0, 700.0),
                                 (1260.0, 700.0), (640.0, 20.0), (640.0, 700.0),
                                 (20.0, 360.0), (1260.0, 360.0)):
                        pitch.set_view({"enemies": [(x, y, hp)]}, [], 0.0)
                        number = pitch.bbox("enemy_hp_number")
                        bar = pitch.bbox("enemy_hp_track")
                        where = "at %s in %d, hp %s" % ((x, y), width, hp)
                        self.assertGreaterEqual(number[0], 0,
                                                "the %% is clipped left " + where)
                        self.assertLessEqual(number[2], width,
                                             "the %% is clipped right " + where)
                        self.assertGreaterEqual(number[1], 0,
                                                "the %% is clipped top " + where)
                        self.assertLessEqual(number[3], pitch.h,
                                             "the %% is clipped bottom " + where)
                        self.assertTrue(number[0] >= bar[2]
                                        or number[2] <= bar[0]
                                        or number[3] <= bar[1],
                                        "the %% covers the bar " + where)
        finally:
            root.destroy()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_neighbouring_numbers_stay_apart(self):
        pitch = self._field({"enemies": [(700.0, 400.0, 0.4),
                                         (706.0, 402.0, 0.9)]})
        first, second = (pitch.bbox(item)
                         for item in pitch.find_withtag("enemy_hp_number"))
        self.assertTrue(first[2] <= second[0] or second[2] <= first[0]
                        or first[3] <= second[1] or second[3] <= first[1],
                        "two numbers on one spot: %s %s" % (first, second))

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_enemy_percent_respects_a_scaled_font(self):
        # Tk scales fonts with the display, and caches a font per interpreter:
        # each scaling gets a fresh root, as a 125%/150% desktop would.
        for scaling in (1.667, 2.0):
            root = tk.Tk()
            root.withdraw()
            # Scaling is display-wide: put it back, or every later test
            # lays out at 125/150%.
            old = float(root.tk.call("tk", "scaling"))
            self.addCleanup(root.destroy)
            self.addCleanup(root.tk.call, "tk", "scaling", old)
            root.tk.call("tk", "scaling", scaling)
            pitch = ui.Pitch(root, 508, 300)
            for y in (20.0, 40.0, 45.0, 700.0):
                pitch.set_view({"enemies": [(640.0, y, 1.0)]}, [], 0.0)
                pitch.update_idletasks()
                number = pitch.bbox("enemy_hp_number")
                bar = pitch.bbox("enemy_hp_track")
                self.assertGreaterEqual(number[1], 0, "clipped at y=%s" % y)
                self.assertTrue(number[0] >= bar[2] or number[2] <= bar[0]
                                or number[3] <= bar[1],
                                "the %% covers the bar at y=%s" % y)
            pitch.set_view({"enemies": [(640.0, 40.0, 1.0)]}, [], 0.0)
            box = pitch.bbox("enemy_hp_number")
            self.assertGreater(box[3] - box[1], 9,
                               "the font did not scale, so the test proves nothing")

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_key_takes_the_side_that_leaves_the_bigger_field(self):
        # A short card wants the key beside the field (the height is the
        # scarce side); a tall card wants it below (the width is).
        # The real key, not a stand-in: its width decides the crossover.
        text = i18n.tr("es", "live.legend")
        for width, height, beside in ((530, 260, True), (550, 300, True),
                                       (655, 394, False)):
            root = tk.Tk()
            root.withdraw()
            card = ui.LiveCard(root, SimpleNamespace(t=lambda key: text))
            card.pack(fill="both", expand=True)
            # The project's offscreen window: a withdrawn root never lays out.
            root.overrideredirect(True)
            root.attributes("-alpha", 0.0)
            root.geometry("%dx%d+-16000+-16000" % (width, height))
            root.deiconify()
            root.update()
            try:
                pitch, legend = card.pitch, card.legend
                where = "at %dx%d" % (width, height)
                if beside:
                    self.assertGreaterEqual(
                        legend.winfo_x(), pitch.winfo_x() + pitch.winfo_width(),
                        "the key is not beside the field " + where)
                    self.assertGreaterEqual(pitch.winfo_width(), 330, where)
                    self.assertGreaterEqual(pitch.winfo_height(), 190, where)
                else:
                    self.assertGreaterEqual(
                        legend.winfo_y(), pitch.winfo_y() + pitch.winfo_height(),
                        "the key is not below the field " + where)
                    self.assertGreaterEqual(pitch.winfo_width(), 600, where)
                    self.assertGreaterEqual(pitch.winfo_height(), 270, where)
            finally:
                # A fresh Tk root needs fresh Font objects: the cache is tied
                # to the interpreter that made the previous root.
                root.destroy()
                theme.clear_fonts()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_move_tick_stops_before_the_magazine(self):
        root = tk.Tk()
        root.withdraw()
        try:
            pitch = ui.Pitch(root, 520, 300)
            pitch.set_view({"player": (600.0, 500.0), "hp": 0.5,
                            "ammo": 1.0, "move": (0.0, 1.0)}, [], 0.0)
            tick = pitch.coords(pitch.find_withtag("player_move")[0])
            pips = pitch.bbox("player_ammo")
            self.assertLessEqual(tick[3], pips[1],
                                 "the tick ends under the middle pip")
        finally:
            root.destroy()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_the_super_wears_the_same_colour_as_its_meter(self):
        root = tk.Tk()
        root.withdraw()
        try:
            pitch = ui.Pitch(root, 520, 300)
            pitch.set_view({"player": (600.0, 500.0), "super": 0.5}, [], 0.0)
            halo = pitch.find_withtag("player_super")[0]
            self.assertEqual(pitch.itemcget(halo, "outline"), theme.INFO)
        finally:
            root.destroy()

    @unittest.skipUnless(TK, "needs a real Tk")
    def test_a_held_reading_is_drawn_as_held(self):
        # The HUD serves an unreadable bar from its hold: the ring is dashed
        # and dimmed, or the field would show a held value as the truth.
        root = tk.Tk()
        root.withdraw()
        try:
            pitch = ui.Pitch(root, 520, 300)
            pitch.set_view({"player": (600.0, 500.0), "hp": 0.5,
                            "stale": ["hp"]}, [], 0.0)
            ring = pitch.find_withtag("player_hp")[0]
            self.assertEqual(pitch.itemcget(ring, "dash"), "2 2")
            self.assertNotEqual(pitch.itemcget(ring, "outline"),
                                 ui.hp_tone(0.5))
        finally:
            root.destroy()


@unittest.skipUnless(TK, "needs a real Tk")
class PanelLookTest(unittest.TestCase):
    """The card's look: a fill by default, and only the lines it asks for."""

    def _panel(self, **kwargs):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        panel = theme.Panel(root, **kwargs)
        panel.pack(fill="both", expand=True)
        root.overrideredirect(True)
        root.attributes("-alpha", 0.0)
        root.geometry("200x120+-16000+-16000")
        root.deiconify()
        root.update()
        return panel

    def test_a_borderless_panel_draws_only_its_fill(self):
        panel = self._panel(border=None)
        shape = panel._canvas.find_withtag("shape")
        self.assertEqual(len(shape), 1, "a borderless card still drew extra lines")
        self.assertEqual(panel._canvas.itemcget(shape[0], "outline"), "")

    def test_an_icon_slot_centres_its_icon_with_room_for_the_stroke(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        slot = theme.IconSlot(root, "safe", size=13, color=theme.DIM)
        left, top, right, bottom = slot.bbox("all")
        self.assertGreaterEqual(left, 0)
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(right, slot.box)
        self.assertLessEqual(bottom, slot.box)
        self.assertAlmostEqual((left + right) / 2.0, slot.box / 2.0, delta=0.75)
        self.assertAlmostEqual((top + bottom) / 2.0, slot.box / 2.0, delta=0.75)

    def test_instrument_lines_clear_three_to_one_contrast(self):
        self.assertGreaterEqual(contrast(theme.RADAR_RING, theme.SURFACE), 3.0)
        self.assertGreaterEqual(contrast(theme.SCROLL_THUMB, theme.STAGE), 3.0)

    def test_a_stat_row_shares_one_figure_size(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        row = tk.Frame(root, bg=theme.BG, width=300, height=120)
        row.grid_propagate(False)
        row.pack()
        row.grid_columnconfigure(0, weight=1, uniform="metric")
        row.grid_columnconfigure(1, weight=1, uniform="metric")
        short = theme.StatCard(row, "Sessions", "3")
        short.grid(row=0, column=0, sticky="nsew")
        long = theme.StatCard(row, "Recorded", "3 min 37 s")
        long.grid(row=0, column=1, sticky="nsew")
        root.overrideredirect(True)
        root.attributes("-alpha", 0.0)
        root.geometry("360x160+-16000+-16000")
        root.deiconify()
        root.update()
        theme.fit_stat_row((short, long))
        root.update()
        self.assertEqual(str(short.value.cget("font")),
                         str(long.value.cget("font")),
                         "the row grew two figure sizes")
        self.assertLessEqual(long.value.winfo_reqwidth(),
                             long.value.winfo_width() + 2,
                             "the figure is wider than the card")
        self.assertGreaterEqual(long.value.winfo_height(),
                                long.value.winfo_reqheight())

    def test_a_button_corner_follows_its_height(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        for height, radius in ((24, 7), (56, 14)):
            button = theme.Button(root, "Go", height=height, bg=theme.BG)
            shape = button.find_all()[0]
            coords = button.coords(shape)
            self.assertAlmostEqual(coords[0], radius, places=1,
                                   msg="the drawn corner ignores the height")
            self.assertAlmostEqual(coords[1], 0, places=1)

    def test_an_icon_stroke_scales_with_its_size(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)

        def widths(size):
            canvas = tk.Canvas(root)
            theme.icon(canvas, "ball", 40, 40, size=size, width=1.6)
            return {float(canvas.itemcget(item, "width"))
                    for item in canvas.find_all()}

        self.assertEqual(widths(13), {1.0})    # a hairline, not 1.6 px
        self.assertEqual(widths(48), {3.0})    # the same stroke, bigger

    def test_the_card_outline_is_drawn_exactly(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        item = theme.rounded(canvas, 0, 0, 100, 60, 12)
        self.assertIn(canvas.itemcget(item, "smooth").lower(), ("", "0", "false"),
                      msg="a smooth polygon would spline the arc away")

    def test_the_card_is_drawn_in_its_own_box(self):
        panel = self._panel()
        canvas = panel._canvas
        coords = canvas.coords(canvas.find_withtag("shape")[0])
        w, h = panel._size
        self.assertEqual(min(coords[0::2]), 0, "the card starts a row in")
        self.assertEqual(max(coords[0::2]), w - 1, "the card ends a column in")
        self.assertEqual(min(coords[1::2]), 0)
        self.assertEqual(max(coords[1::2]), h - 1)

    def test_a_button_is_drawn_in_its_own_box(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        hits = []
        button = theme.Button(root, "Go", lambda: hits.append(1))
        coords = button.coords(button.find_all()[0])
        self.assertEqual(min(coords[0::2]), 0, "the button starts a row in")
        self.assertEqual(max(coords[0::2]), button.w - 1,
                         "the button ends a column in")
        self.assertEqual(min(coords[1::2]), 0)
        self.assertEqual(max(coords[1::2]), button.h - 1)
        # Pressing deepens the ink and the label, but the control's box and
        # silhouette stay put: a moving shape reads as a layout jump.
        button._press(None)
        self.assertEqual(button._dip, 1.0)
        self.assertEqual(button.coords(button.find_all()[0]), coords)
        button._release(None)
        self.assertEqual(hits, [1])
        # A drag that leaves the control is a cancelled press, not a click.
        button._press(None)
        button._release(SimpleNamespace(x=-12, y=8))
        self.assertEqual(hits, [1])

    def test_the_card_has_no_lit_edge(self):
        panel = self._panel()
        canvas = panel._canvas
        lines = [item for item in canvas.find_withtag("shape")
                 if canvas.type(item) == "line"]
        self.assertEqual(lines, [], "the flat card still paints a light")

    def test_the_button_has_no_lit_edge(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        button = theme.Button(root, "Go")
        lines = [item for item in button.find_all()
                 if button.type(item) == "line"]
        self.assertEqual(lines, [], "the flat button still paints a light")

    def test_the_card_is_one_flat_shape(self):
        panel = self._panel()
        canvas = panel._canvas
        order = canvas.find_all()
        shapes = canvas.find_withtag("shape")
        self.assertEqual(len(shapes), 1, "a card is one fill and one border")
        self.assertEqual(canvas.type(shapes[0]), "polygon")
        self.assertEqual(canvas.itemcget(shapes[0], "fill").lower(),
                         panel.fill.lower(),
                         msg="the card is drawn as its own shadow")
        self.assertLess(order.index(shapes[0]), order.index(panel._win),
                        msg="the body's window is under the card's surface")

    def test_the_default_card_edge_is_defined(self):
        panel = self._panel()
        shape = panel._canvas.find_withtag("shape")
        self.assertEqual(len(shape), 1, "the flat card has one border")
        self.assertEqual(panel._canvas.itemcget(shape[0], "outline").lower(),
                         theme.EDGE.lower())


@unittest.skipUnless(TK, "needs a real Tk")
class ControlMotionTest(unittest.TestCase):
    """The controls answer on release, not on the first contact."""

    def _root(self):
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-alpha", 0.0)
        root.geometry("200x120+-16000+-16000")
        root.deiconify()
        self.addCleanup(root.destroy)
        root.update()
        return root

    def test_an_icon_button_waits_for_release(self):
        root = self._root()
        hits = []
        button = theme.IconButton(root, "chevron", lambda: hits.append(1))
        button.pack()
        root.update()
        button.event_generate("<ButtonPress-1>", x=8, y=8)
        root.update()
        self.assertEqual(hits, [], "the icon acted before the pointer lifted")
        self.assertEqual(button._dip, 1.0)
        button.event_generate("<ButtonRelease-1>", x=8, y=8)
        root.update()
        self.assertEqual(hits, [1], "the icon did not act on release")
        button.event_generate("<ButtonPress-1>", x=8, y=8)
        button.event_generate("<ButtonRelease-1>", x=-12, y=8)
        root.update()
        self.assertEqual(hits, [1], "the icon acted after a cancelled drag")

    def test_a_toggle_changes_once_on_release(self):
        root = self._root()
        values = []
        toggle = theme.Toggle(root, False, values.append)
        toggle.pack()
        root.update()
        toggle.event_generate("<ButtonPress-1>", x=8, y=8)
        root.update()
        self.assertFalse(toggle.value, "the toggle flipped before release")
        self.assertTrue(toggle._down)
        toggle.event_generate("<ButtonRelease-1>", x=8, y=8)
        root.update()
        self.assertTrue(toggle.value)
        self.assertEqual(values, [True], "the callback ran more than once")
        self.assertFalse(toggle._down)
        toggle.event_generate("<ButtonPress-1>", x=8, y=8)
        toggle.event_generate("<ButtonRelease-1>", x=-12, y=8)
        root.update()
        self.assertTrue(toggle.value, "a cancelled drag flipped the toggle")
        self.assertEqual(values, [True])

    def test_a_map_waits_for_a_release_inside(self):
        root = self._root()
        hits = []
        thumb = ui_map.MapThumb(root, SimpleNamespace(), command=lambda: hits.append(1))
        thumb.pack()
        root.update()
        thumb.event_generate("<ButtonPress-1>", x=5, y=5)
        root.update()
        self.assertEqual(hits, [], "the map opened before the pointer lifted")
        thumb.event_generate("<ButtonRelease-1>", x=5, y=5)
        root.update()
        self.assertEqual(hits, [1], "the map did not open on release")
        thumb.event_generate("<ButtonPress-1>", x=5, y=5)
        thumb.event_generate("<ButtonRelease-1>", x=-12, y=5)
        root.update()
        self.assertEqual(hits, [1], "the map opened after a cancelled drag")

    def test_a_map_tile_paints_before_it_decodes(self):
        """A tile paints its objective mark first and its render later.

        The dashboard and the queue build their tiles while the home page is
        still opening; decoding every PNG there held the first window.
        """
        root = self._root()
        decoded = []

        class FakeApp:
            def map_portrait(self, map_id, size):
                decoded.append(map_id)
                return tk.PhotoImage(width=size, height=size, master=root)

        thumb = ui_map.MapThumb(root, FakeApp())
        thumb.pack()
        root.update()
        thumb.set_map("15000001")
        self.assertEqual(decoded, [], "the render decoded before the paint")
        kinds = {thumb.type(item) for item in thumb.find_all()}
        self.assertNotIn("image", kinds)
        self.assertIn("oval", kinds, "the tile lost its objective mark")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not decoded:
            root.update()
            time.sleep(0.005)
        self.assertEqual(decoded, ["15000001"])
        kinds = {thumb.type(item) for item in thumb.find_all()}
        self.assertIn("image", kinds, "the tile never painted its render")

        # A tile destroyed before its turn must not decode at all.
        other = ui_map.MapThumb(root, FakeApp())
        other.pack()
        root.update()
        other.set_map("15000002")
        other.destroy()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        self.assertEqual(decoded, ["15000001"],
                         "a destroyed tile still decoded its render")


class FloorTest(unittest.TestCase):
    """A card, a button and a chip stand on their parent's floor.

    Each of them paints its own box around a rounded shape, so a default of
    the page's colour left a rectangle of the wrong floor in every corner
    of a card, and a slab of it under a header's quiet button.
    """

    def _room(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        room = tk.Frame(root, bg="#123456", width=200, height=120)
        room.pack()
        root.update_idletasks()
        return room

    def test_a_card_takes_the_floor_it_is_put_on(self):
        room = self._room()
        for widget in (theme.Panel(room), theme.Button(room, "Go"),
                       theme.Pill(room, "live"),
                       theme.IconButton(room, "folder")):
            self.assertEqual(str(widget.cget("bg")).lower(), "#123456")

    def test_a_named_system_colour_resolves_to_hex(self):
        # A bare Frame answers "SystemButtonFace", which cannot be mixed:
        # the floor has to be resolved before a card paints with it.
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        self.assertRegex(theme.floor(tk.Frame(root)), r"^#[0-9a-f]{6}$")


@unittest.skipUnless(TK, "needs a real Tk")
class DpiOrderTest(unittest.TestCase):
    """The process is told the display's DPI before Tk reads it.

    Tk asks Windows for the screen's DPI when its interpreter starts and
    keeps that number for every window. A process made aware after the root
    exists has already read 96 dpi, so Windows stretches the whole window on
    a scaled display and every edge and letter comes out soft.
    """

    def _realize(self, app):
        # Only X11 reports 1x1 for a withdrawn root. Mapping on Windows makes
        # the window manager clamp the size to the real desktop, which replaces
        # the requested geometry this test is checking.
        if app.tk.call("tk", "windowingsystem") != "x11":
            return
        app.attributes("-alpha", 0.0)
        app.geometry("+0+0")
        app.deiconify()
        app.update_idletasks()

    def test_the_window_follows_the_display_dpi(self):
        # 1320x860 is the size at 96 dpi; at 200% it has to be twice as
        # big, or a high-DPI laptop opens the app at half the size its
        # type is drawn for.
        with tempfile.TemporaryDirectory() as appdata, \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": appdata}), \
                mock.patch.object(tk.Tk, "winfo_fpixels", return_value=192.0), \
                mock.patch.object(tk.Tk, "winfo_screenwidth", return_value=3840), \
                mock.patch.object(tk.Tk, "winfo_screenheight", return_value=2160):
            app = ui.App(hidden=True, persist=False)
            try:
                self._realize(app)
                self.assertTrue(app.geometry().startswith("2640x1720"),
                                "the window kept its 96 dpi size at 200%")
                self.assertEqual(app.minsize(), (2240, 1400),
                                 "the floor stayed at 96 dpi under 200% type")
            finally:
                app.destroy()

    def test_the_window_never_opens_bigger_than_the_screen(self):
        # At 200% on a 1080p screen, twice 1320x860 would not fit; the
        # window takes the room the screen has, not the room it wants.
        with tempfile.TemporaryDirectory() as appdata, \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": appdata}), \
                mock.patch.object(tk.Tk, "winfo_fpixels", return_value=192.0), \
                mock.patch.object(tk.Tk, "winfo_screenwidth", return_value=1920), \
                mock.patch.object(tk.Tk, "winfo_screenheight", return_value=1080):
            app = ui.App(hidden=True, persist=False)
            try:
                self._realize(app)
                self.assertTrue(app.geometry().startswith("1840x960"),
                                "the window is bigger than the screen")
            finally:
                app.destroy()

    def test_the_app_sets_dpi_awareness_before_it_makes_the_root(self):
        events = []
        original = tk.Tk.__init__

        def spy(self, *args, **kwargs):
            events.append("root")
            original(self, *args, **kwargs)

        with mock.patch.object(tk.Tk, "__init__", spy), \
                mock.patch.object(ui, "dpi_aware",
                                  lambda: events.append("dpi")):
            app = ui.App(hidden=True, persist=False)
            app.destroy()
        self.assertEqual(events[:2], ["dpi", "root"])


@unittest.skipUnless(os.name == "nt", "the Windows DPI APIs")
class DpiAwarenessTest(unittest.TestCase):
    """One call, one policy, and a desktop that lacks the API is not fatal.

    The window, the recorder and the overlay all ask for this; the first
    caller decides what the process gets, so the call has to be one and it
    has to fall back instead of raising on an old Windows.
    """

    def test_awareness_is_set_once_and_the_legacy_call_is_the_fallback(self):
        calls = []
        with mock.patch.object(dpi, "_SET", False), \
                mock.patch.object(dpi, "_shcore",
                                  lambda value: calls.append(("shcore", value))), \
                mock.patch.object(dpi, "_user32",
                                  lambda: calls.append(("user32",))):
            dpi.aware()
            dpi.aware()
        self.assertEqual(calls, [("shcore", 1)])

    def test_a_windows_without_shcore_uses_the_legacy_call(self):
        calls = []

        def no_shcore(value):
            raise OSError("no shcore")

        with mock.patch.object(dpi, "_SET", False), \
                mock.patch.object(dpi, "_shcore", no_shcore), \
                mock.patch.object(dpi, "_user32",
                                  lambda: calls.append("user32")):
            dpi.aware()
        self.assertEqual(calls, ["user32"])

    def test_no_dpi_api_at_all_does_not_raise(self):
        def fail(*args):
            raise OSError("no api")

        with mock.patch.object(dpi, "_SET", False), \
                mock.patch.object(dpi, "_shcore", fail), \
                mock.patch.object(dpi, "_user32", fail):
            dpi.aware()


@unittest.skipUnless(TK, "needs a real Tk")
class HomeStageTest(unittest.TestCase):
    """The room is flat: one floor, one grid, no glow behind it.

    The old room stacked light washes under the grid. The washes were a
    gradient, and a flat grid over them read as stripes. The room now has
    no filled oval at all; the grid is the only texture, and it starts off
    the frame so the page keeps its 1 px contour.
    """

    def test_the_grid_stays_flat_and_off_the_frame(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        room = ui.HomeBackdrop(root)
        room.place(x=0, y=0, width=420, height=360)
        root.overrideredirect(True)
        root.attributes("-alpha", 0.0)
        root.geometry("420x360+-16000+-16000")
        root.deiconify()
        root.update()
        room._build()
        kinds = [room.type(item) for item in room.find_all()]
        self.assertNotIn("oval", kinds, "the room still paints a glow")
        verticals = [item for item in room.find_all()
                     if room.type(item) == "line" and room.coords(item)[1] == 0]
        self.assertTrue(verticals, "the room lost its grid")
        self.assertNotIn(0, [room.coords(item)[0] for item in verticals],
                         "a line on the edge doubles the frame")
        first = next(item for item in verticals
                     if room.coords(item)[0] == 64)
        self.assertGreater(luminance(room.itemcget(first, "fill")),
                           luminance(theme.STAGE),
                           "a grid line is darker than the floor")


@unittest.skipUnless(TK, "needs a real Tk")
class PageGlideTest(unittest.TestCase):
    """A page settles from the side the tab moved, and a re-click stays still.

    The bug these pin: the negative direction slid with `max(0, ...)` over a
    negative span, so going back jumped in one frame instead of gliding. The
    glide is a move, not a margin: a padx slide laid the whole page out
    again on every frame, which is what made a tab press look stuck.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS))
        app = ui.App(persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        # Offscreen and transparent, but laid out for real: a withdrawn
        # window never computes geometry, and `hidden` also turns the
        # animations off, so the slide is forced back on here.
        app.animations = True
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("1180x760+-16000+-16000")
        app.deiconify()
        app.update()
        self.app = app

    def tearDown(self):
        # A slide is 12 x 12 ms; let the last one finish, or its alarm fires
        # against Tk commands the destroy has already deleted.
        try:
            alive = bool(self.app.winfo_exists())
        except tk.TclError:
            alive = False
        if alive:
            self._settle()
        self.env.stop()
        self.tmp.cleanup()
        import gc
        gc.collect()

    def _settle(self):
        for _ in range(30):
            self.app.update()
            time.sleep(0.01)

    def test_a_page_glides_in_from_the_right_moving_forward(self):
        self.app.show_page("queue")
        self._settle()
        self.app.show_page("settings")
        page = self.app.pages["settings"]
        self.assertEqual(int(page.place_info()["x"]), 14)
        self.app.show_page("queue")      # moving away resets its place
        self.assertEqual(int(page.place_info()["x"]), 0)

    def test_a_page_glides_in_from_the_left_moving_back(self):
        self.app.show_page("settings")
        self._settle()
        self.app.show_page("queue")
        page = self.app.pages["queue"]
        self.assertEqual(int(page.place_info()["x"]), -14)
        self.app.show_page("settings")
        self.assertEqual(int(page.place_info()["x"]), 0)

    def test_reclicking_the_tab_leaves_the_page_still(self):
        self.app.show_page("queue")
        self._settle()
        page = self.app.pages["queue"]
        self.app.show_page("queue")
        self.assertEqual(int(page.place_info()["x"]), 0)
        self.assertEqual(page.winfo_x(), 0)

    def test_interrupting_a_slide_leaves_no_margin(self):
        self.app.show_page("queue")
        self._settle()
        self.app.show_page("settings")
        self.app.show_page("dashboard")      # interrupt before it settles
        self._settle()
        self.assertEqual(int(self.app.pages["settings"].place_info()["x"]), 0)
        self.assertEqual(int(self.app.pages["dashboard"].place_info()["x"]), 0)

    def test_a_window_closed_mid_slide_drops_its_step(self):
        """The queued step must not outlive the window: `after` cancel is
        what stops Tk from printing "invalid command name ...step"."""
        # Its own window: the test closes it, and the shared one stays
        # alive for `tearDown`'s settle.
        app = ui.App(persist=False, hidden=True, language="en")
        app.animations = True
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("1180x760+-16000+-16000")
        app.deiconify()
        app.update()
        app.show_page("settings")
        self.assertIsNotNone(app._slide_job)
        app.destroy()
        self.assertIsNone(app._slide_job)


@unittest.skipUnless(TK, "needs a real Tk")
class StartFailureTest(unittest.TestCase):
    """A start that fails is a state, not an exception in the Tk callback."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS))

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        import gc
        gc.collect()

    def test_a_failed_start_names_the_state_and_can_retry(self):
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            with mock.patch("vanta.ui.ui_session.Runner",
                            side_effect=RuntimeError("no capture")):
                app.start()
            app.update()
            self.assertIsNone(app.runner)
            self.assertEqual(app.session_card.state.cget("text"), "failed")
            self.assertEqual(app.session_card.badge.text, "fail")
            self.assertTrue(app.session_card.start_btn._enabled)
            with mock.patch("vanta.ui.ui_session.Runner",
                            side_effect=RuntimeError("no capture")):
                app.start()
            app.update()
            self.assertEqual(app.session_card.state.cget("text"), "failed")
            self.assertIsNone(app.runner)
        finally:
            app.destroy()



@unittest.skipUnless(TK, "needs a real Tk")
class ScrollRailTest(unittest.TestCase):
    """The app's scroll rail reports like a scrollbar and drags its thumb."""

    def setUp(self):
        self.root = tk.Tk()
        # The rail needs a computed height, not a visible window: the root
        # is mapped at zero alpha so the suite never shows it on screen.
        self.root.overrideredirect(True)
        self.root.attributes("-alpha", 0.0)
        self.root.geometry("240x220")
        self.calls = []
        self.rail = theme.ScrollRail(self.root, lambda *a: self.calls.append(a))
        self.rail.pack(fill="y", padx=8)
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_a_click_on_the_track_moves_the_view(self):
        self.rail.set("0.0", "0.5")
        event = type("Event", (), {"y": 150})()
        self.rail._press(event)
        self.assertTrue(self.calls)
        self.assertEqual(self.calls[-1][0], "moveto")
        self.assertGreater(self.calls[-1][1], 0.5)

    def test_the_thumb_is_visible_and_stays_inside_the_track(self):
        self.rail.set("0.25", "0.5")
        top, bottom = self.rail._track()
        y1, y2 = self.rail._thumb()
        self.assertGreaterEqual(y1, top)
        self.assertLessEqual(y2, bottom)
        self.assertGreaterEqual(y2 - y1, 24)

    def test_a_drag_reports_the_new_fraction(self):
        self.rail.set("0.0", "0.5")
        y1, y2 = self.rail._thumb()
        down = type("Event", (), {"y": (y1 + y2) / 2})()
        self.rail._press(down)
        moved = type("Event", (), {"y": (y1 + y2) / 2 + 90})()
        self.rail._move(moved)
        self.assertEqual(self.calls[-1][0], "moveto")
        self.assertGreater(self.calls[-1][1], 0.2)

    def test_content_that_fits_hides_the_rail(self):
        fresh = theme.ScrollRail(self.root, lambda *a: None)
        self.assertEqual(int(fresh.cget("width")), 1)
        fresh.destroy()
        self.rail.set("0.0", "1.0")
        self.assertTrue(self.rail._full)
        self.assertEqual(self.rail.find_all(), ())
        before = len(self.calls)
        self.rail._press(type("Event", (), {"y": 100})())
        self.assertEqual(len(self.calls), before)


# The recorded fold numbers were measured on the reference Segoe UI metrics.


@unittest.skipUnless(TK, "needs a real Tk")
@unittest.skipUnless(
    sys.platform.startswith("win"),
    "these folds are measured against the Windows Segoe UI metrics; "
    "another font folds the same window at a different point")
class ScaledLayoutTest(unittest.TestCase):
    """A page that cannot scroll drops what does not fit instead of cutting it.

    Fonts follow the display but the cards keep their pixel sizes, so at
    125/150% something has to give. These pin which part gives: the prose
    before the numbers, the shortcuts before the panel, the footer before
    the card, and the number always keeps its own height.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS))

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        import gc
        gc.collect()

    def _window(self, width, height, scaling, language="en", ui_mode="simple"):
        root = shared_root()
        old = float(root.tk.call("tk", "scaling"))
        self.addCleanup(root.tk.call, "tk", "scaling", old)
        root.tk.call("tk", "scaling", scaling)
        app = ui.App(persist=False, hidden=True, language=language)
        if ui_mode != "simple":
            app.set_ui_mode(ui_mode)
        self.addCleanup(app.destroy)
        # Offscreen and transparent, but laid out for real: a withdrawn
        # window never computes geometry.
        app.minsize(1, 1)   # the test pins its own window, not the floor
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("%dx%d+-16000+-16000" % (width, height))
        app.deiconify()
        app.update()
        return app

    def test_a_stat_number_keeps_its_own_height_at_150(self):
        app = self._window(1320, 860, 1.667)
        page = app.pages["dashboard"]
        app.show_page("dashboard")
        # The farm strip hides the telemetry row on the player's page; the
        # row is mapped here because its card geometry is what this pins.
        page.stats_row.grid()
        app.update()
        for card in app.stat_cards:
            self.assertGreaterEqual(
                card.value.winfo_height(), card.value.winfo_reqheight(),
                "the number is taller than the room the card gives it")

    def test_a_short_column_keeps_the_edge_numbers_and_drops_the_prose(self):
        app = self._window(1120, 700, 1.333)
        page = app.pages["profile"]
        app.show_page("profile")
        app.update()
        self.assertEqual(page._edge_state, "light")
        self.assertTrue(page.edge_panel.winfo_ismapped())
        self.assertFalse(page._edge_copy_shown)
        bottom = max(row.winfo_y() + row.winfo_height() for row in page.edge_rows)
        self.assertLessEqual(bottom, page.edge_panel.body.winfo_height())

    def test_the_edge_goes_before_it_is_cut_at_150(self):
        app = self._window(1120, 700, 1.667)
        page = app.pages["profile"]
        app.show_page("profile")
        app.update()
        self.assertEqual(page._edge_state, "hidden")
        self.assertFalse(page.edge_panel.winfo_ismapped())

    def test_a_tall_column_shows_the_whole_edge(self):
        app = self._window(1320, 860, 1.333)
        page = app.pages["profile"]
        app.show_page("profile")
        app.update()
        self.assertEqual(page._edge_state, "full")
        self.assertTrue(page._edge_copy_shown)
        bottom = max(row.winfo_y() + row.winfo_height() for row in page.edge_rows)
        self.assertLessEqual(bottom, page.edge_panel.body.winfo_height())

    def test_shortcuts_disappear_before_their_panel_is_cut(self):
        app = self._window(1120, 700, 1.667)
        page = app.pages["settings"]
        app.show_page("settings")
        app.update()
        self.assertFalse(page._shortcuts_shown)
        self.assertFalse(page._left_panels[2].winfo_ismapped())

    def test_shortcuts_stay_where_they_fit(self):
        app = self._window(1320, 860, 1.333)
        page = app.pages["settings"]
        app.show_page("settings")
        app.update()
        self.assertTrue(page._shortcuts_shown)

    def test_the_queue_footer_leaves_the_card_before_it_overflows(self):
        app = self._window(1120, 700, 1.333)
        card = app.pages["dashboard"].queue
        app.show_page("dashboard")
        app.update()
        self.assertFalse(card._more_shown)
        self.assertFalse(card.more.winfo_ismapped())

    def test_the_queue_note_needs_its_scaled_height(self):
        # The note is not free: at the design size the card holds it, and at
        # the minimum with the biggest fonts the card is too short, so it
        # takes the note away instead of cutting it.
        app = self._window(1320, 860, 1.333)
        card = app.pages["dashboard"].queue
        app.show_page("dashboard")
        app.update()
        self.assertTrue(card._detail_shown)
        self.assertTrue(card._more_shown)

        short = self._window(1120, 700, 1.667)
        card = short.pages["dashboard"].queue
        short.show_page("dashboard")
        short.update()
        self.assertFalse(card._detail_shown)
        # And the rows it does show are rows the card really has room for:
        # the old slot count was a literal 36 px tall while the rows had
        # grown, so the last one sat under the note.
        last = card.minis[card._slots - 1]
        self.assertLessEqual(
            last.winfo_y() + last.H, card.body.winfo_height() + 1,
            "the queue claims more rows than fit in the card")

    def test_the_situation_keeps_super_and_its_numbers_at_150(self):
        # The card is one pixel short of the four meters and the legend at
        # the design size, and that pixel is the border, not a reading.
        app = self._window(1979, 1290, 2.0)
        app.show_page("dashboard")
        app.update()
        card = app.pages["dashboard"].situation
        self.assertEqual(card._meters_shown,
                         ("objective", "threat", "health", "super"),
                         "a meter the card can hold is still hidden")
        self.assertTrue(card._footer_shown,
                        "the numbers stayed off for want of a pixel")

    def test_the_session_buttons_keep_their_edge_at_150(self):
        for language in ("en", "es"):
            app = self._window(1120, 700, 1.667, language=language)
            card = app.session_card
            app.show_page("dashboard")
            app.update()
            self.assertFalse(card._sub_shown)
            self.assertEqual(card.buttons.winfo_height(),
                             card.buttons.winfo_reqheight())
            # Pause and Stop are peers: the two ghost actions share one
            # width (86 against 100 read as an unfinished row).
            self.assertEqual(card.pause_btn.winfo_width(),
                             card.stop_btn.winfo_width(),
                             "the two ghost buttons are not one width in %s"
                             % language)

    def test_the_spanish_parts_keep_their_own_boxes_at_150(self):
        """The keycap, the buttons and the radar fit at 1120x700/150 %.

        The keycap was the last widget packed, so the packer cut 11 px off
        ESPACIO; the radar was drawn for 64 px inside a 51 px column; and
        the session's three buttons lost 4 px of their 30 px height because
        the card kept a clock sentence it could not hold.
        """
        app = self._window(1120, 700, 1.667, language="es")
        app.show_page("dashboard")
        app.update()
        app.update()
        card = app.session_card
        for widget, name in ((card.space_key, "keycap"),
                             (card.start_btn, "start button"),
                             (card.pause_btn, "pause button"),
                             (card.stop_btn, "stop button"),
                             (app.situation_card.radar, "radar")):
            box = widget.bbox("all")
            self.assertIsNotNone(box, name)
            self.assertLessEqual(box[2], widget.winfo_width() + 2,
                                 "the %s is cut by its width" % name)
            self.assertLessEqual(box[3], widget.winfo_height() + 2,
                                 "the %s is cut by its height" % name)
        self.assertTrue(card.space_key.winfo_ismapped(),
                        "the keycap left the card")
        self.assertFalse(card.space_hint.winfo_ismapped(),
                         "the sentence stayed where the key cannot fit")

    def test_the_about_panel_goes_before_its_button_is_cut(self):
        app = self._window(1120, 700, 1.667, ui_mode="advanced")
        page = app.pages["settings"]
        app.show_page("settings")
        app.update()
        self.assertFalse(page._about_shown)
        self.assertFalse(page._right_panels[3].winfo_ismapped())

    def test_the_situation_never_drops_health_at_150(self):
        app = self._window(1120, 700, 1.667)
        page = app.pages["dashboard"]
        app.show_page("dashboard")
        app.update()
        situation = page.situation
        self.assertEqual(situation._meters_shown, ("objective", "health"))
        self.assertTrue(situation.meters["health"].winfo_ismapped())
        self.assertFalse(situation.meters["super"].winfo_ismapped())
        for meter in situation.meters.values():
            if meter.winfo_ismapped():
                self.assertGreaterEqual(meter.name.winfo_height(),
                                        meter.name.winfo_reqheight())

    def test_the_situation_footer_stays_at_the_opening_size(self):
        app = self._window(1320, 860, 1.333)
        page = app.pages["dashboard"]
        app.show_page("dashboard")
        app.update()
        situation = page.situation
        self.assertTrue(situation._footer_shown)
        self.assertTrue(situation.footer.winfo_ismapped())
        self.assertEqual(len(situation._meters_shown), 4)

    def test_the_edge_returns_in_order_after_a_shrink(self):
        app = self._window(1320, 860, 1.667)
        page = app.pages["profile"]
        app.show_page("profile")
        app.update()
        self.assertEqual(page._edge_state, "full")
        app.geometry("1120x700")
        app.update()
        self.assertEqual(page._edge_state, "hidden")
        self.assertFalse(page._edge_copy_shown,
                         "a hidden panel still claims its prose is on screen")
        app.geometry("1320x860")
        app.update()
        self.assertEqual(page._edge_state, "full")
        self.assertTrue(page._edge_copy_shown)
        self.assertLess(page.edge_copy.winfo_y(), page.edge_rows[0].winfo_y(),
                        "the prose comes back above the numbers it explains")

    def test_the_debug_page_reports_the_sandbox(self):
        """The Debug page reads what the app already knows, never the game.

        It is the sandbox's own report: the runtime, the engine probe, the
        folders the data lands in and the last frame the brain read. Copy
        writes those lines to the clipboard, so a report carries the state
        instead of a screenshot.
        """
        app = self._window(1320, 860, 1.333)
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        self.assertEqual(app.title_lbl.cget("text"), "debug")
        self.assertTrue(app.nav["debug"].active)
        self.assertTrue(page.runtime_rows["version"].reading.cget("text")
                        .startswith("VANTA v"))
        self.assertTrue(page.runtime_rows["tk"].reading.cget("text"))
        self.assertTrue(page.files_rows["logs"].reading.cget("text"))
        self.assertEqual(page.files_rows["data"].full,
                         resources.app_data_dir())
        # The engine probe is a subprocess, like the Settings rows: wait
        # for the worker instead of reading the dash it has not painted.
        deadline = time.monotonic() + 5.0
        while page.jobs.busy and time.monotonic() < deadline:
            app.update()
            time.sleep(0.005)
        app.update()
        self.assertEqual(page.engine_rows["simulator"].reading.cget("text"),
                         app.t("engine.active"))
        # The page said what it was doing and cleared it when the probe
        # answered: a dash is not a failure to explain, and a failure is.
        self.assertEqual(page.engine_note.cget("text"), "")
        # The receipt appears without moving the action: the button owns
        # the header's edge, so the word grows leftward beside it.
        at = page.copy_button.winfo_rootx()
        page.copy_report()
        app.update()
        self.assertEqual(page.copy_button.winfo_rootx(), at)
        self.assertLess(page.copy_note.winfo_rootx(),
                        page.copy_button.winfo_rootx())
        report = app.clipboard_get().replace("\r\n", "\n")
        self.assertTrue(report.startswith("VANTA "))
        self.assertNotIn("VANTA v", report,
                         "the banner already names the build")
        self.assertIn(app.t("debug.python") + ":", report)
        # A report is grouped like the page: one heading per card, in the
        # page's order, a blank line between cards, and every heading
        # before the rows it names. Eighteen loose lines made a reader
        # guess which row belonged to which card.
        order = [app.t(key) for key in ("debug.runtime", "debug.files",
                                        "debug.brain", "debug.engine",
                                        "debug.field")]
        places = [report.index(title) for title in order]
        self.assertEqual(places, sorted(places))
        self.assertLess(places[0], report.index(app.t("debug.python") + ":"))
        self.assertLess(places[1], report.index(app.t("debug.data") + ":"))
        self.assertLess(places[2], report.index(app.t("debug.file") + ":"))
        self.assertLess(places[3], report.index(app.t("settings.simulator")
                                                + ":"))
        self.assertLess(places[4], report.index(app.t("debug.stage") + ":"))
        self.assertEqual(report.count("\n\n"), 5)
        self.assertNotIn("\n\n\n", report)
        # A frame the brain read: the field card paints it and the report
        # carries the same numbers, not the dashes of the first paint.
        app.snaps.append({"stage": "match", "mode": "heist", "clock": 95,
                          "hp": 0.62, "ammo": 2 / 3, "ball": True,
                          "enemies": [1, 1]})
        page._follow_now()
        app.update()
        self.assertEqual(page.field_rows["clock"].reading.cget("text"),
                         "01:35")
        self.assertEqual(page.field_rows["health"].reading.cget("text"), "62%")
        self.assertEqual(page.field_rows["ammo"].reading.cget("text"), "2/3")
        self.assertEqual(page.field_rows["ball"].reading.cget("text"),
                         app.t("debug.yes"))
        self.assertEqual(page.field_rows["enemies"].reading.cget("text"), "2")
        # The card reads the frame's mode, not the app's pick after it.
        self.assertEqual(page.field_rows["mode"].reading.cget("text"),
                         modes.get("heist").name)
        page.copy_report()
        report = app.clipboard_get()
        self.assertIn(app.t("debug.clock") + ": 01:35", report)
        self.assertIn(app.t("debug.health") + ": 62%", report)
        # A folder that cannot be read says so, in its row and under the
        # card, instead of showing the same dash as an unread field.
        with mock.patch("vanta.ui.pages.debug.app_data_dir",
                        side_effect=OSError("no")):
            page._fill()
        app.update()
        self.assertEqual(page.files_rows["data"].reading.cget("text"),
                         app.t("debug.unreadable"))
        self.assertIn("OSError", page.files_note.cget("text"))
        self.assertTrue(page.files_note.winfo_ismapped())
        page.copy_report()
        self.assertIn("OSError", app.clipboard_get())

    def test_the_debug_page_follows_a_frame_on_its_own_timer(self):
        """The follow is a job, not a one-shot: a frame the brain reads
        after the page opened reaches the rows without another show.
        """
        app = self._window(1320, 860, 1.333)
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        self.assertIsNotNone(page._follow_job)
        app.snaps.append({"stage": "match", "mode": "bounty", "clock": 42,
                          "hp": 0.5, "ammo": 1, "ball": False,
                          "enemies": []})
        deadline = time.monotonic() + 5.0
        while (page.field_rows["clock"].reading.cget("text") != "00:42"
               and time.monotonic() < deadline):
            app.update()
            time.sleep(0.01)
        self.assertEqual(page.field_rows["clock"].reading.cget("text"),
                         "00:42")

    def test_a_new_session_clears_the_previous_frame(self):
        """Starting a session empties the frame buffer: the page must not
        keep the old numbers beside a sentence about the new session.
        """
        app = self._window(1320, 860, 1.333)
        app.show_page("debug")
        app.update()
        page = app.pages["debug"]
        app.snaps.append({"stage": "match", "mode": "heist", "clock": 95,
                          "hp": 0.62, "ammo": 1, "ball": True,
                          "enemies": [1]})
        page._follow_now()
        app.update()
        self.assertEqual(page.field_rows["clock"].reading.cget("text"),
                         "01:35")
        # What SessionController.start does before the first frame arrives.
        app.snaps = []
        app.runner = object()
        page._follow_now()
        app.update()
        self.assertEqual(page.field_rows["clock"].reading.cget("text"),
                         "\u2014")
        self.assertEqual(page.field_note.cget("text"),
                         app.t("debug.waiting"))
        page.copy_report()
        report = app.clipboard_get()
        self.assertNotIn("01:35", report)
        self.assertIn(app.t("debug.waiting"), report)
        app.runner = None
        page._follow_now()
        app.update()
        self.assertEqual(page.field_note.cget("text"),
                         app.t("debug.no_frame"))

    def test_ctrl_zero_opens_the_tenth_page(self):
        """The rail's tenth page is one keystroke away like the other nine."""
        app = self._window(1320, 860, 1.333)
        # The suite builds several windows; the tenth page's key must land
        # on this one rather than on a leftover root.
        app.focus_force()
        app.update()
        app.event_generate("<Control-Key-0>", when="now")
        app.update()
        self.assertEqual(app.current_page, "debug")

    def test_a_cancelled_probe_is_asked_again_when_the_page_returns(self):
        """Hiding cancels the lane; the card must not keep saying it is
        asking for an answer nobody will bring, and the next show asks.
        """
        app = self._window(1320, 860, 1.333)
        gate = threading.Event()
        calls = []
        states = {key: (True, "engine.active", ()) for key in ui_engine.KEYS}

        def probe():
            calls.append(1)
            gate.wait(5.0)
            return states

        with mock.patch.object(ui_engine, "engine_status", probe):
            app.show_page("debug")
            app.update()
            page = app.pages["debug"]
            self.assertEqual(page.engine.state, "asking")
            self.assertEqual(page.engine_note.cget("text"),
                             app.t("engine.asking"))
            app.show_page("home")
            app.update()
            self.assertFalse(page.jobs.busy)
            # Well inside the five-second guard: the stale state, not the
            # clock, is what decides that the probe has to run again.
            app.show_page("debug")
            app.update()
            self.assertTrue(page.jobs.busy)
            # The second worker may not have reached `calls.append` yet:
            # wait for its start instead of racing it.
            deadline = time.monotonic() + 5.0
            while len(calls) < 2 and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual(len(calls), 2)
            gate.set()
            deadline = time.monotonic() + 5.0
            while page.jobs.busy and time.monotonic() < deadline:
                app.update()
                time.sleep(0.005)
            app.update()
        self.assertEqual(page.engine.state, "ready")
        self.assertEqual(page.engine_note.cget("text"), "")
        page.copy_report()
        report = app.clipboard_get()
        self.assertNotIn(app.t("engine.asking"), report)
        self.assertIn(app.t("engine.active"), report)

    def test_the_debug_page_says_when_the_manager_fails(self):
        """A probe that raised is not four empty engines: the page says so,
        and a copied report carries the same sentence with its rows.
        """
        app = self._window(1320, 860, 1.333)
        with mock.patch.object(ui_engine, "engine_status",
                               side_effect=RuntimeError("boom")):
            app.show_page("debug")
            app.update()
            page = app.pages["debug"]
            deadline = time.monotonic() + 5.0
            while page.jobs.busy and time.monotonic() < deadline:
                app.update()
                time.sleep(0.005)
            app.update()
            self.assertEqual(page.engine.state, "failed")
            self.assertEqual(page.engine_note.cget("text"),
                             app.t("engine.failed"))
            page.copy_report()
            self.assertIn(app.t("engine.failed"), app.clipboard_get())

    def test_a_failed_probe_does_not_leave_the_last_answer_on_screen(self):
        """A later probe that fails empties the rows: four green "Active"
        readings under "the manager did not answer" is the one thing the
        page promises never to say.
        """
        app = self._window(1320, 860, 1.333)
        states = {key: (True, "engine.active", ()) for key in ui_engine.KEYS}
        calls = []

        def probe():
            calls.append(1)
            if len(calls) == 1:
                return states
            raise RuntimeError("boom")

        with mock.patch.object(ui_engine, "engine_status", probe):
            app.show_page("debug")
            app.update()
            page = app.pages["debug"]
            deadline = time.monotonic() + 5.0
            while page.jobs.busy and time.monotonic() < deadline:
                app.update()
                time.sleep(0.005)
            app.update()
            self.assertEqual(page.engine.state, "ready")
            self.assertEqual(page.engine_rows["simulator"].reading.cget("text"),
                             app.t("engine.active"))
            page.engine.at = 0.0    # the five-second guard has passed
            page.engine.refresh(page.jobs)
            deadline = time.monotonic() + 5.0
            while page.jobs.busy and time.monotonic() < deadline:
                app.update()
                time.sleep(0.005)
            app.update()
        self.assertEqual(page.engine.state, "failed")
        self.assertEqual(page.engine_rows["simulator"].reading.cget("text"),
                         "\u2014")
        page.copy_report()
        report = app.clipboard_get()
        self.assertNotIn(app.t("engine.active"), report)
        self.assertIn(app.t("engine.failed"), report)
        self.assertIn("boom", app.pages["logs"].text.get("1.0", "end"))

    def test_settings_does_not_restore_a_failed_probe(self):
        """A re-show asks again or leaves the failure alone: a failed
        probe's empty rows must not return as four green ones.
        """
        app = self._window(1320, 860, 1.333)
        states = {key: (True, "engine.active", ()) for key in ui_engine.KEYS}
        calls = []

        def probe():
            calls.append(1)
            if len(calls) == 1:
                return states
            raise RuntimeError("boom")

        with mock.patch.object(ui_engine, "engine_status", probe):
            app.show_page("settings")
            app.update()
            page = app.pages["settings"]
            deadline = time.monotonic() + 5.0
            while page.jobs.busy and time.monotonic() < deadline:
                app.update()
                time.sleep(0.005)
            app.update()
            self.assertEqual(page.engine.cards["simulator"].reading
                             .cget("text"), app.t("engine.active"))
            page.engine.at = 0.0
            page.engine.refresh(page.jobs)
            deadline = time.monotonic() + 5.0
            while page.jobs.busy and time.monotonic() < deadline:
                app.update()
                time.sleep(0.005)
            app.update()
            self.assertEqual(page.engine.state, "failed")
            self.assertEqual(page.engine.cards["simulator"].reading
                             .cget("text"), "\u2014")
            # Inside the guard the re-show asks nothing, so only the card's
            # own state can decide what the rows show.
            app.show_page("home")
            app.update()
            app.show_page("settings")
            app.update()
            self.assertEqual(page.engine.cards["simulator"].reading
                             .cget("text"), "\u2014")
        self.assertEqual(len(calls), 2)

    def test_a_long_duration_stays_whole_at_150_percent(self):
        app = self._window(1120, 700, 1.667)
        app.learning.enabled = True
        for _ in range(20):
            app.learning.record("bounty", "bull", 0, 60.0, 300, 0)
        page = app.pages["profile"]
        app.show_page("profile")
        app.update()
        app.update()
        value = page.cards["time"].value
        self.assertLessEqual(value.winfo_reqwidth(), value.winfo_width() + 2,
                             "the duration is cut: %r" % value.cget("text"))

    def test_every_data_page_sits_on_the_same_quiet_stage(self):
        app = self._window(1320, 860, 1.333)
        for key in ("dashboard", "queue", "brawlers", "playstyles",
                    "history", "profile", "logs", "settings", "debug"):
            page = app.pages[key]
            backdrops = [child for child in page.winfo_children()
                         if isinstance(child, ui.PageBackdrop)]
            self.assertEqual(len(backdrops), 1, key)
            # The stack is the creation order: the backdrop is made first,
            # so it is the page's first child and every card sits over it.
            self.assertIs(page.winfo_children()[0], backdrops[0],
                          "a backdrop is above its page's cards: " + key)
        home = [child for child in app.pages["home"].winfo_children()
                if isinstance(child, ui.PageBackdrop)]
        self.assertEqual(home, [], "the home has its own stage")
        # The rows are the page's floor too: their canvases and the mode
        # row's rest fill share STAGE, or a list is twenty bands of old
        # black over the room.
        for widget in list(app.pages["queue"].rows)[:2]:
            self.assertEqual(str(widget.cget("bg")), theme.STAGE, "queue")
        for cell in app.pages["brawlers"].roster.winfo_children()[:2]:
            self.assertEqual(str(cell.cget("bg")), theme.STAGE, "brawlers")

    def test_the_settings_copy_fits_its_column_at_the_minimum(self):
        app = self._window(1120, 700, 1.333)
        page = app.pages["settings"]
        app.show_page("settings")
        app.update()
        app.update()
        for label, name in ((page.play_desc, "play file line"),
                            (page.about_note, "about note")):
            if not label.winfo_ismapped():
                # The About card folds away on short columns (see the 150 %
                # test below); an unmapped label has no column to fit.
                continue
            self.assertLessEqual(
                label.winfo_reqwidth(), label.winfo_width() + 2,
                "the %s is wider than its column" % name)
            self.assertGreaterEqual(label.winfo_height(),
                                    label.winfo_reqheight())

    def test_a_long_count_steps_the_dashboard_row_down(self):
        app = self._window(1120, 700, 1.667)
        page = app.pages["dashboard"]
        app.show_page("dashboard")
        page.stats_row.grid()
        app.update()
        app.shown = {"fps": 0.0, "frames": 1234567.0, "actions": 0.0}
        app.targets = {"fps": 0.0, "frames": 1234567.0, "actions": 0.0}
        app._ease_stats()
        app.update()
        fonts = {str(card.value.cget("font")) for card in app.stat_cards}
        self.assertEqual(len(fonts), 1, "the row grew two figure sizes")
        for card in app.stat_cards:
            self.assertLessEqual(card.value.winfo_reqwidth(),
                                 card.value.winfo_width() + 2,
                                 "a figure is wider than its card")

    def test_the_about_note_re_expands_after_a_shrink(self):
        app = self._window(1320, 860, 1.333)
        page = app.pages["settings"]
        app.show_page("settings")
        app.update()
        app.update()
        wide = int(str(page.about_note.cget("wraplength")))
        app.geometry("1120x700")
        app.update()
        app.update()
        narrow = int(str(page.about_note.cget("wraplength")))
        self.assertLess(narrow, wide)
        app.geometry("1320x860")
        app.update()
        app.update()
        self.assertGreater(int(str(page.about_note.cget("wraplength"))),
                           narrow)

    def test_the_settings_copy_fits_at_150_percent(self):
        app = self._window(1120, 700, 1.667)
        page = app.pages["settings"]
        app.show_page("settings")
        app.update()
        app.update()
        self.assertLessEqual(page.play_desc.winfo_reqwidth(),
                             page.play_desc.winfo_width() + 2)
        self.assertGreaterEqual(page.play_desc.winfo_height(),
                                page.play_desc.winfo_reqheight())
        if page.about_note.winfo_ismapped():
            self.assertLessEqual(page.about_note.winfo_reqwidth(),
                                 page.about_note.winfo_width() + 2)
            self.assertGreaterEqual(page.about_note.winfo_height(),
                                    page.about_note.winfo_reqheight())

    def test_the_queue_footer_comes_back_after_a_shrink(self):
        app = self._window(1320, 860, 1.333)
        card = app.pages["dashboard"].queue
        app.show_page("dashboard")
        app.update()
        self.assertTrue(card._more_shown)
        app.geometry("1120x700")
        app.update()
        self.assertFalse(card._more_shown)
        self.assertFalse(card.detail.winfo_ismapped())
        app.geometry("1320x860")
        app.update()
        self.assertTrue(card._more_shown)
        self.assertTrue(card.detail.winfo_ismapped())
        self.assertLess(card.detail.winfo_y(), card.more.winfo_y(),
                        "the note sits under the footer instead of above it")

    def test_the_weights_strip_is_whole_when_the_note_is_shown(self):
        app = self._window(1320, 860, 1.333)
        card = app.pages["dashboard"].queue
        app.show_page("dashboard")
        app.update()
        self.assertTrue(card._detail_shown)
        self.assertLessEqual(card.weights.bbox("all")[3],
                             card.weights.winfo_height())

    def test_the_roster_keeps_whole_rows_at_the_minimum_window(self):
        app = self._window(1120, 700, 1.333)
        page = app.pages["brawlers"]
        app.show_page("brawlers")
        app.update()
        # The fifth row is the lowest one the viewport holds at 700 px: a
        # cell taller than the viewport leaves its foot cut at the page edge.
        card = page.cards[24]
        self.assertLessEqual(
            card.winfo_y() + card.winfo_height(),
            page.roster_view.winfo_height() + 1,
            "the roster's fifth row ends under the page edge")

    def test_the_brawlers_header_takes_the_same_column_as_its_grid(self):
        app = self._window(1920, 1080, 1.333)
        page = app.pages["brawlers"]
        app.show_page("brawlers")
        app.update()
        app.update()
        self.assertEqual(page.header.winfo_x(), page.hero.winfo_x(),
                         "the header starts on another edge than the grid")
        self.assertEqual(page.header.winfo_width(), page.hero.winfo_width(),
                         "the header is wider than the card column")

if __name__ == "__main__":
    unittest.main()
