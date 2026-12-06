"""Headless tests for the session worker.

Runner has no Tk import; these run even on a machine without a display.
"""
from __future__ import annotations

import queue
import threading
import time
import unittest

from vanta.core import resources
from vanta.core import runner as worker


class SnapshotShapeTest(unittest.TestCase):
    def test_the_frame_message_carries_every_field_the_field_draws(self):
        # The field's keys have one owner (`format.FIELD_KEYS`); this walks
        # them against a real snapshot, so a reading cannot go missing between
        # the engine and the screen (the bug that hid `stale` once).
        from types import SimpleNamespace

        from vanta.core import format

        world = SimpleNamespace(
            player_pos=(600.0, 400.0), to_tiles=lambda px: px / 60.0,
            enemies=[], teammates=[], ball=None, gems=[], safes=[], zones=[],
            tile_px=60.0, player_hp=0.5, ammo=2 / 3, super_charge=0.4,
            enemy_hp=[])
        bot = SimpleNamespace(
            api=SimpleNamespace(world=world, objective_point=(640.0, 360.0),
                                objective_urgency=0.3, time_left=90.0),
            actions={"brawler": "bull"}, last_aim=None,
            last_hud=SimpleNamespace(stale=("hp",)),
            stats=SimpleNamespace(frames=10, actions=4, exceptions=0,
                                  hud_errors=0),
            stage=SimpleNamespace(stage=SimpleNamespace(value="match")))
        detector = SimpleNamespace(goals=[], gems=[])
        message = worker.Runner._snapshot(
            bot, detector, (0.0, 0.0), 1.0, 30, 150.0, mode_id="heist")
        self.assertEqual(set(format.FIELD_KEYS) - set(message), set(),
                         "the field would draw an empty reading")
        self.assertEqual(message["stale"], ["hp"])
        self.assertEqual(message["mode"], "heist",
                         "the frame names the mode it was played in")


class HeldFieldsTest(unittest.TestCase):
    def test_the_frame_says_which_readings_were_held(self):
        class Held:
            class last_hud:
                stale = ("hp", "ammo")

        self.assertEqual(worker.held_fields(Held()), ["hp", "ammo"])
        self.assertEqual(worker.held_fields(object()), [],
                         "a session with no HUD holds nothing")


class RunnerTest(unittest.TestCase):
    def test_a_runner_paused_before_the_first_step_has_no_active_time(self):
        out = queue.Queue()
        stop = threading.Event()
        pause = threading.Event()
        pause.set()
        runner = worker.Runner(
            "bounty", resources.playstyle_path("universal.pyla"),
            out, stop, record=False, brawler="piper", pause=pause)
        runner.start()
        time.sleep(0.2)
        stop.set()
        runner.join(timeout=2.0)
        messages = []
        while not out.empty():
            messages.append(out.get_nowait())
        summary = [m.get("summary") for m in messages
                   if m.get("type") == "stopped" and m.get("summary")][0]
        self.assertEqual(summary["active"], 0.0)
        self.assertEqual(summary["frames"], 0)
        self.assertFalse(summary["ended"])
        self.assertEqual(summary["result"], "open")

    def test_a_frame_error_stops_with_a_summary_instead_of_dying_silently(self):
        class BrokenBot:
            mode = "bounty"
            last_aim = None

            class _Stats:
                frames = 0
                actions = 0
                supers = 0
                exceptions = 0
                last_error = None
                hud_errors = 2
                last_hud_error = "bad hud"

            stats = _Stats()

            def step(self):
                raise RuntimeError("detector failed")

        class Detector:
            finished = False
            goals = 0

            def advance(self, *args):
                pass

        out = queue.Queue()
        runner = worker.Runner(
            "bounty", resources.playstyle_path("universal.pyla"),
            out, threading.Event(), record=False)
        runner._loop(BrokenBot(), Detector(), None)
        messages = []
        while not out.empty():
            messages.append(out.get_nowait())
        stopped = [m for m in messages if m.get("type") == "stopped"]
        self.assertEqual(len(stopped), 1, "the UI must always get a terminal message")
        self.assertEqual(stopped[0]["summary"]["result"], "open")
        self.assertFalse(stopped[0]["summary"]["ended"])
        self.assertTrue(stopped[0]["summary"]["failed"])
        self.assertEqual(stopped[0]["summary"]["error"], "detector failed")
        self.assertEqual(stopped[0]["summary"]["hud_errors"], 2)
        self.assertEqual(stopped[0]["summary"]["last_hud_error"], "bad hud")
        self.assertTrue(any(m.get("type") == "log"
                            and m.get("key") == "log.run_engine_stopped"
                            and m.get("fmt") == {"error": "detector failed"}
                            for m in messages))

    def test_the_loop_reports_a_repeating_playstyle_error_once(self):
        from vanta.core.sandbox import Playstyle
        from vanta.core.session import build
        from vanta.core.sim import SimDetector

        song, detector, bot = build(
            "bounty", resources.playstyle_path("universal.pyla"),
            detector=SimDetector("bounty"), brawler="piper")
        broken = Playstyle(path="<test>")
        broken.code = compile("x = undefined_name", "<test>", "exec")
        bot.playstyle = broken
        out = queue.Queue()
        stop = threading.Event()
        runner = worker.Runner(
            "bounty", resources.playstyle_path("universal.pyla"),
            out, stop, record=False, brawler="piper")
        timer = threading.Timer(0.25, stop.set)
        timer.start()
        runner._loop(bot, detector, None)
        timer.cancel()
        messages = []
        while not out.empty():
            messages.append(out.get_nowait())
        errors = [m["fmt"]["error"] for m in messages
                  if m.get("type") == "log"
                  and m.get("key") == "log.run_playstyle_error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("undefined_name", errors[0])

    def test_the_loop_reports_a_repeating_hud_error_once(self):
        from vanta.core.session import build
        from vanta.core.sim import SimDetector

        class BrokenHud:
            def read(self, *args, **kwargs):
                raise ValueError("bad hud")

        song, detector, bot = build(
            "bounty", resources.playstyle_path("universal.pyla"),
            detector=SimDetector("bounty"), brawler="piper")
        bot.hud = BrokenHud()
        out = queue.Queue()
        stop = threading.Event()
        runner = worker.Runner(
            "bounty", resources.playstyle_path("universal.pyla"),
            out, stop, record=False, brawler="piper")
        timer = threading.Timer(0.25, stop.set)
        timer.start()
        runner._loop(bot, detector, None)
        timer.cancel()
        messages = []
        while not out.empty():
            messages.append(out.get_nowait())
        errors = [m["fmt"]["error"] for m in messages
                  if m.get("type") == "log" and m.get("key") == "log.run_hud"]
        self.assertEqual(errors, ["bad hud"])

    def test_a_build_failure_carries_a_failed_summary(self):
        out = queue.Queue()
        runner = worker.Runner(
            "bounty", "missing-playstyle.pyla", out, threading.Event(),
            record=False)
        runner.run()
        messages = []
        while not out.empty():
            messages.append(out.get_nowait())
        stopped = [m for m in messages if m.get("type") == "stopped"]
        self.assertEqual(len(stopped), 1)
        self.assertTrue(stopped[0]["summary"]["failed"])
        self.assertTrue(stopped[0]["summary"]["error"])

    def test_a_failure_after_the_bell_never_emits_a_won_summary(self):
        """A broken engine cannot report a result it did not live to confirm.

        The detector decides the match and then throws in the same advance().
        The worker used to forward `failed=True` together with
        `won=True/ended=True/result=win`, leaving every consumer to undo it.
        """

        class Decider:
            finished = False
            won = False
            result = "open"
            goals = 1
            kills = 0
            deaths = 0
            damage_taken = 0.0

            def advance(self, *args):
                self.finished = True
                self.won = True
                self.result = "win"
                raise RuntimeError("hud read failed after the bell")

        class Bot:
            mode = "bounty"
            last_aim = None

            class _Stats:
                frames = 1
                actions = 0
                supers = 0
                exceptions = 0
                last_error = None
                hud_errors = 0
                last_hud_error = None

            stats = _Stats()

            def step(self):
                return (0.0, 0.0)

        out = queue.Queue()
        runner = worker.Runner(
            "bounty", resources.playstyle_path("universal.pyla"),
            out, threading.Event(), record=False, brawler="piper")
        runner._loop(Bot(), Decider(), None)
        messages = []
        while not out.empty():
            messages.append(out.get_nowait())
        stopped = [m["summary"] for m in messages if m.get("type") == "stopped"]
        self.assertEqual(len(stopped), 1)
        summary = stopped[0]
        self.assertTrue(summary["failed"])
        self.assertFalse(summary["won"])
        self.assertFalse(summary["ended"])
        self.assertFalse(summary["finished"])
        self.assertEqual(summary["result"], "open")
        over = [m.get("key") for m in messages if m.get("type") == "log"]
        self.assertNotIn("log.run_over", over)

    def test_a_repeated_playstyle_error_is_reported_once(self):
        out = queue.Queue()
        runner = worker.Runner(
            "bounty", "unused.pyla", out, threading.Event(), record=False)

        class Stats:
            exceptions = 1
            last_error = "boom"

        class Bot:
            stats = Stats()

        bot = Bot()
        previous = runner._report_playstyle_error(bot, None)
        previous = runner._report_playstyle_error(bot, previous)
        bot.stats.last_error = "different"
        runner._report_playstyle_error(bot, previous)
        messages = []
        while not out.empty():
            messages.append(out.get_nowait())
        errors = [m["fmt"]["error"] for m in messages
                  if m.get("type") == "log"
                  and m.get("key") == "log.run_playstyle_error"]
        self.assertEqual(errors, ["boom", "different"])
