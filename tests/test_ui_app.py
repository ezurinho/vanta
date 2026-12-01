"""Regression tests for the desktop shell.

They need a real Tk; on a headless machine they skip instead of failing.
The two bugs these pin: the saved mode was overwritten on launch, and a
frame without a player crashed the radar.
"""
from __future__ import annotations

import os
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from brawl_wraith import gui, resources, theme, ui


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
                mock.patch.object(ui.ctypes, "windll", mock.Mock(user32=user32)):
            self.assertEqual(ui.run_ui("heist", background=True), 0)
        self.assertIn(("init", "heist", True), calls)
        self.assertIn(("show", 777, 7), user32.calls)
        self.assertIn(("focus", 424242), user32.calls)
        self.assertEqual(calls[-1], ("mainloop",))


@unittest.skipUnless(TK, "tkinter needs a display")
class ShellTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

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

    def test_a_launch_override_does_not_become_the_default(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, mode="gem_grab"))
        app = ui.App("heist", persist=True, hidden=True)
        try:
            self.assertEqual(app.mode_id, "heist")
            app._save()          # what closing the window does
            self.assertEqual(resources.load_settings()["mode"], "gem_grab")
        finally:
            app.destroy()

    def test_the_brawlers_page_pins_and_starts_with_the_pick(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, mode="bounty",
                                     autopick=True, pinned=""))
        app = ui.App(None, persist=True, hidden=True)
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
            self.assertEqual(page.badge.text, "PINNED")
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
            self.assertIsNot(app.runner, first)
            self.assertEqual(app.runner.brawler, app.pick.id)
            self.assertEqual(app.pick.brawler.role, "sniper")
            app.stop()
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

    def test_settings_fits_at_the_supported_minimum(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
        try:
            app.geometry("1120x700")
            app.attributes("-alpha", 0.01)
            app.deiconify()
            app.update()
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
            app._frame(_frame(player=None))
            app.update_idletasks()
            self.assertIsNone(app.snaps[-1]["player"])
            self.assertEqual(app.snaps[-1]["frames"], 10)
        finally:
            app.destroy()


@unittest.skipUnless(TK, "tkinter needs a display")
class RadarTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
