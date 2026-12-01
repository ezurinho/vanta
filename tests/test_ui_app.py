"""Regression tests for the desktop shell.

They need a real Tk; on a headless machine they skip instead of failing.
The two bugs these pin: the saved mode was overwritten on launch, and a
frame without a player crashed the radar.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from vanta import gui, history, resources, runner as runner_module, theme, ui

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
        # Collect a destroyed Tk root in the same thread that built it; a later
        # heavy test can otherwise trigger its finalizer at an unsafe moment.
        import gc
        gc.collect()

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

    def test_auto_next_setting_round_trips(self):
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, auto_next=False))
        self.assertFalse(resources.load_settings()["auto_next"])
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS, auto_next=True))
        self.assertTrue(resources.load_settings()["auto_next"])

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
            popen.assert_called_once_with(["VANTA.exe"])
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

    def test_a_mode_change_clears_the_pin_and_follows_the_mode_playstyle(self):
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
            self.assertEqual(os.path.basename(app.playstyle_file), "ball_hawk.pyla")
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
            self.assertEqual(app.title_lbl.cget("text"), "Modos")
            self.assertEqual(app.t("nav.settings"), "Configura\u00e7\u00f5es")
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
            self.assertGreaterEqual(page.roster.winfo_height(),
                                    page.roster.winfo_reqheight())
            last = page.cards[-1]
            bottom = (last.winfo_rooty() - page.winfo_rooty()
                      + last.winfo_height())
            self.assertLessEqual(bottom, page.winfo_height())
        finally:
            app.destroy()

    def test_settings_fits_at_the_supported_minimum(self):
        app = ui.App("brawl_ball", persist=False, hidden=True)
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
        app = ui.App("brawl_ball", persist=False, hidden=True)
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
            self.assertEqual(app.session_card.state.cget("text"), "Paused")
            self.assertEqual(app.status_pill.text, "Paused")
            self.assertEqual(app.rail_state.cget("text"), "Paused")
            button.event_generate("<Button-1>", x=10, y=10)
            button.event_generate("<ButtonRelease-1>", x=10, y=10)
            app.update()
            self.assertFalse(app.paused)
            self.assertFalse(app._pause_event.is_set())
            self.assertEqual(app.session_card.state.cget("text"), "Running")
            self.assertEqual(app.status_pill.text, "Running")
        finally:
            app.stop()
            app.destroy()

    def test_the_profile_reads_the_coach_and_shows_a_best_brawler(self):
        app = ui.App("bounty", persist=True, hidden=True)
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

    def test_finishing_a_session_teaches_the_next_pick(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            before = app.learning.summary()["sessions"]
            summary = {"frames": 100, "actions": 10, "errors": 0, "goals": 2,
                       "uptime": 60.0, "active": 60.0, "fps": 60.0,
                       "avg_fps": 60.0, "mode": "bounty", "brawler": app.pick.id,
                       "finished": True, "won": True}
            app._finish(summary)
            self.assertEqual(app.learning.summary()["sessions"], before + 1)
            self.assertEqual(app.learning.summary()["goals"], 2)
            self.assertEqual(app.learning.summary()["wins"], 1)
            self.assertEqual(app.session_card.state.cget("text"), "Won")
            self.assertEqual(app.status_pill.text, "Won")
            self.assertTrue(app.session_card.stop_btn._enabled)
            self.assertEqual(app.session_card.stop_btn.text, "Cancel")
            app.stop()
            self.assertIsNone(app._auto_job)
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
            app._finish(summary)
            self.assertEqual(app.learning.summary()["sessions"], 0)
        finally:
            app.destroy()

    def test_a_finished_match_stops_and_learns_an_open_timeout(self):
        with mock.patch.dict(runner_module.MODE_SECONDS, {"brawl_ball": 0.5}), \
                mock.patch("vanta.learning.MIN_SECONDS", 0.1):
            app = ui.App("brawl_ball", persist=True, hidden=True)
            try:
                app.set_recording(False)
                app.start()
                for _ in range(180):
                    app.update()
                    time.sleep(0.01)
                    if app.runner is None:
                        break
                self.assertIsNone(app.runner)
                self.assertEqual(app.session_card.state.cget("text"), "Open")
                self.assertEqual(app.status_pill.text, "Open")
                summary = app.learning.summary()
                self.assertEqual(summary["sessions"], 1)
                self.assertEqual(summary["finished"], 0)
                self.assertEqual(summary["losses"], 0)
                self.assertEqual(summary["recent"][0]["result"], "open")
                # A result arms the next match; the visible Stop cancels it.
                self.assertIsNotNone(app._auto_job)
                self.assertTrue(app.session_card.stop_btn._enabled)
                self.assertEqual(app.session_card.stop_btn.text, "Cancel")
                app.stop()
                self.assertIsNone(app._auto_job)
                self.assertFalse(app.session_card.stop_btn._enabled)
            finally:
                app.stop()
                app.destroy()

    def test_auto_next_retries_a_failing_engine_then_stops(self):
        # This exercises the real Runner -> poll -> _finish -> after() loop,
        # not a hand-called _finish with a fabricated summary.
        with mock.patch.object(ui, "RETRY_NEXT_MS", 40):
            app = ui.App("bounty", persist=True, hidden=True)
            try:
                app.set_recording(False)
                app.playstyle_file = "missing-playstyle.pyla"
                app.start()
                deadline = time.time() + 1.5
                while time.time() < deadline and app.status_pill.text != "Failed":
                    app.update()
                    time.sleep(0.005)
                self.assertEqual(app.status_pill.text, "Failed")
                self.assertEqual(app._failures, ui.MAX_SESSION_FAILURES)
                self.assertIsNone(app._auto_job)
                self.assertGreaterEqual(app.session, ui.MAX_SESSION_FAILURES)
                logs = app.pages["logs"].text.get("1.0", "end")
                self.assertIn("engine retry 1/3", logs)
                self.assertIn("auto next stopped after 3 engine failures", logs)
            finally:
                app.stop()
                app.destroy()

    def test_a_stalled_engine_is_reported_and_not_retried(self):
        app = ui.App("bounty", persist=True, hidden=True)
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
            self.assertEqual(app.status_pill.text, "Stalled")
            self.assertEqual(app.session_card.state.cget("text"), "Stalled")
            self.assertEqual(app.session_card.badge.text, "STALL")
            self.assertIsNone(app._auto_job)
            self.assertFalse(app.session_card.start_btn._enabled)
            self.assertTrue(app.session_card.stop_btn._enabled)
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

        app = ui.App("bounty", persist=False, hidden=True)
        try:
            app.runner = Finished()
            self.assertFalse(app._stalled())
            app._tick()
            self.assertEqual(app.status_pill.text, "Idle")
            self.assertIsNone(app._auto_job)
        finally:
            app.runner = None
            app.destroy()

    def test_stop_keeps_a_blocked_runner_from_restarting(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            class Blocked:
                def is_alive(self):
                    return True

                def join(self, timeout=None):
                    return None

            app.runner = Blocked()
            app.stop()
            self.assertIsNotNone(app.runner)
            self.assertEqual(app.status_pill.text, "Stalled")
            self.assertFalse(app.session_card.start_btn._enabled)
            self.assertFalse(app.session_card.stop_btn._enabled)
        finally:
            app.runner = None
            app.destroy()

    def test_a_failure_after_a_decided_result_is_not_a_win(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            app._finish({"frames": 100, "actions": 10, "errors": 0,
                         "goals": 2, "uptime": 60.0, "active": 60.0,
                         "avg_fps": 60.0, "mode": "bounty",
                         "brawler": app.pick.id, "ended": True,
                         "finished": True, "won": True, "result": "win",
                         "failed": True, "error": "late crash"})
            self.assertEqual(app.status_pill.text, "Retry")
            self.assertNotEqual(app.session_card.state.cget("text"), "Won")
            self.assertEqual(app.learning.summary()["sessions"], 0)
            self.assertEqual(app._failures, 1)
        finally:
            app.stop()
            app.destroy()

    def test_a_late_summary_after_stop_does_not_start_auto_next(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            app.set_recording(False)
            app.playstyle_file = "missing-playstyle.pyla"
            app.start()
            app.stop()
            for _ in range(80):
                app.update()
                time.sleep(0.005)
            self.assertIsNone(app._auto_job)
            self.assertEqual(app.status_pill.text, "Idle")
            self.assertEqual(app.session_card.state.cget("text"), "Ready")
            self.assertEqual(app._failures, 0)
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
            app = ui.App("bounty", persist=True, hidden=True)
            try:
                app.set_recording(False)
                with tempfile.TemporaryDirectory() as tmp:
                    app.learning = ui.Learning(
                        path=os.path.join(tmp, "learning.json"), enabled=True)
                    before = app.learning.summary()
                    with mock.patch.object(ui, "Runner", FakeRunner):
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
                    self.assertIsNone(app._auto_job)
                    self.assertEqual(app.status_pill.text,
                                     "Won" if won else "Lost")
                    self.assertEqual(app.session_card.state.cget("text"),
                                     "Won" if won else "Lost")
                    after = app.learning.summary()
                    self.assertEqual(after["sessions"], before["sessions"] + 1)
                    self.assertEqual(after["finished"], before["finished"] + 1)
            finally:
                app.stop()
                app.destroy()

    def test_a_second_terminal_summary_does_not_erase_the_first(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            summary = {"frames": 600, "actions": 20, "errors": 0,
                       "goals": 2, "uptime": 60.0, "active": 60.0,
                       "avg_fps": 10.0, "mode": "bounty",
                       "brawler": app.pick.id, "ended": True,
                       "finished": True, "won": True, "result": "win",
                       "failed": False, "error": None}
            app._finish(summary)
            app._finish(summary)
            self.assertEqual(app.status_pill.text, "Won")
            self.assertEqual(app.session_card.state.cget("text"), "Won")
        finally:
            app.destroy()

    def test_a_failed_session_uses_one_failed_state(self):
        app = ui.App("bounty", persist=False, hidden=True)
        try:
            app._finish({"frames": 0, "actions": 0, "errors": 0, "goals": 0,
                         "uptime": 0.0, "active": 0.0, "avg_fps": 0.0,
                         "mode": "bounty", "brawler": app.pick.id,
                         "ended": False, "finished": False, "won": False,
                         "result": "open", "failed": True, "error": "boom"})
            self.assertEqual(app.status_pill.text, "Failed")
            self.assertEqual(app.session_card.state.cget("text"), "Failed")
            self.assertEqual(app.session_card.badge.text, "FAIL")
            self.assertTrue(app.session_card.start_btn._enabled)
        finally:
            app.stop()
            app.destroy()

    def test_cancelling_a_retry_clears_the_retry_state(self):
        app = ui.App("bounty", persist=True, hidden=True)
        try:
            app.set_recording(False)
            app._finish({"frames": 0, "actions": 0, "errors": 0, "goals": 0,
                         "uptime": 0.0, "active": 0.0, "avg_fps": 0.0,
                         "mode": "bounty", "brawler": app.pick.id,
                         "ended": False, "finished": False, "won": False,
                         "result": "open", "failed": True, "error": "boom"})
            self.assertIsNotNone(app._auto_job)
            self.assertEqual(app.session_card.state.cget("text"), "Retrying")
            app.stop()
            self.assertIsNone(app._auto_job)
            self.assertEqual(app.status_pill.text, "Idle")
            self.assertEqual(app.session_card.state.cget("text"), "Ready")
            self.assertEqual(app.session_card.badge.text, "IDLE")
        finally:
            app.stop()
            app.destroy()

    def test_auto_next_starts_a_second_match(self):
        with mock.patch.dict(runner_module.MODE_SECONDS, {"brawl_ball": 0.5}), \
                mock.patch("vanta.learning.MIN_SECONDS", 0.1):
            app = ui.App("brawl_ball", persist=True, hidden=True)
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
                self.assertEqual(app.session_card.state.cget("text"), "Running")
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
                self.assertIn("in form", app.pages["brawlers"].why.cget("text"))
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
            app._frame(_frame(player=None))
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

class HistoryScanTest(unittest.TestCase):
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
            self.assertEqual(entries[0]["mode"], "Bounty")
            self.assertEqual(totals["frames"], 2)
            self.assertAlmostEqual(totals_again["seconds"], 2.5)
            self.assertEqual(again[0]["frames"], 2)

            # A finished log is still being written by its runner; the next
            # page open must see the new tail, not the cached prefix.
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": 15.0, "mode": "bounty"}) + "\n")
            with mock.patch.object(history, "logs_dir", return_value=tmp), \
                    mock.patch.object(history, "read_log", wraps=history.read_log) as read:
                _entries, refreshed = ui.scan_history(limit=7)
                self.assertEqual(read.call_count, 1)
            self.assertEqual(refreshed["frames"], 3)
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

if __name__ == "__main__":
    unittest.main()
