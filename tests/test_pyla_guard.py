"""The guard's rules are the difference between "keeps farming" and "kills the
farm at 3 a.m.", so they are pinned here: a run in progress, a stopping run and
a stop that the user asked for must never be restarted."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pyla_guard  # noqa: E402

RUNNING = {"is_running": True, "state": "running", "last_error": ""}
STOPPED_OK = {"is_running": False, "state": "stopped", "last_error": ""}
CRASHED = {"is_running": False, "state": "error", "last_error": "[WinError 5] Access is denied"}
STOPPING = {"is_running": False, "state": "stopping", "last_error": "[WinError 5] Access is denied"}


class PlanTests(unittest.TestCase):
    def plan(self, status, queue_len=31, snapshot=31, playstyle="trio_showdown_v4.pyla", now=1000, last=None,
             starts=0, zero_fps_cycles=0, menu_stuck=False):
        return pyla_guard.plan(status, queue_len, snapshot, playstyle, now, last, starts,
                               zero_fps_cycles=zero_fps_cycles, menu_stuck=menu_stuck)

    def test_a_live_run_is_never_touched(self):
        self.assertEqual(self.plan(RUNNING), [])

    def test_a_stopping_run_is_never_touched(self):
        self.assertEqual(self.plan(STOPPING), [])

    def test_a_manual_stop_is_left_alone(self):
        self.assertEqual(self.plan(STOPPED_OK), [])

    def test_a_manual_stop_does_not_refill_a_queue_you_emptied(self):
        self.assertEqual(self.plan(STOPPED_OK, queue_len=0), [])

    def test_a_paused_run_is_a_decision_not_a_fault(self):
        paused = {"is_running": True, "state": "paused", "last_error": "", "fps_average_10s": 0.0}
        pausing = {"is_running": True, "state": "pausing", "last_error": "", "fps_average_10s": 0.0}
        self.assertEqual(self.plan(paused, zero_fps_cycles=99), [])
        self.assertEqual(self.plan(pausing, zero_fps_cycles=99), [])

    def test_a_short_queue_after_an_error_is_finished(self):
        self.assertEqual(self.plan(CRASHED, queue_len=3), ["restore-queue", "start"])

    def test_the_menu_trap_is_recognised_before_the_silent_timer(self):
        self.assertEqual(self.plan(RUNNING, zero_fps_cycles=1, menu_stuck=True), ["restart-runtime"])

    def test_old_menu_markers_do_not_restart_a_healthy_match(self):
        """The log ring holds old traps for hours; only the tail counts, and a
        run that is drawing frames at 110 fps is not stuck whatever it says."""
        old = ["Brawler menu is still opening"] * 162 + ["State: match", "118.0 FPS"]
        healthy = {"is_running": True, "state": "running", "last_error": "", "fps_average_10s": 118.0}
        self.assertFalse(pyla_guard.looks_stuck(healthy, old))

    def test_a_real_menu_tail_is_stuck(self):
        silent = {"is_running": True, "state": "running", "last_error": "", "fps_average_10s": 0.0}
        tail = ["Automatic brawler selection started for bull"] + ["Brawler menu is still opening"] * 10
        self.assertTrue(pyla_guard.looks_stuck(silent, tail))
        self.assertFalse(pyla_guard.looks_stuck(silent, ["State: match", "0.0 FPS"]))

    def test_a_long_matchmaking_wait_is_not_the_trap(self):
        waiting = {"is_running": True, "state": "match_making", "last_error": "", "fps_average_10s": 0.0}
        self.assertEqual(self.plan(waiting, zero_fps_cycles=pyla_guard.STUCK_CYCLES - 1), [])

    def test_a_crash_with_a_queue_starts_again(self):
        self.assertEqual(self.plan(CRASHED), ["start"])

    def test_a_crash_with_an_empty_queue_replays_the_snapshot_first(self):
        self.assertEqual(self.plan(CRASHED, queue_len=0), ["restore-queue", "start"])

    def test_no_snapshot_means_no_queue_replay(self):
        self.assertEqual(self.plan(CRASHED, queue_len=0, snapshot=0), ["start"])

    def test_the_playstyle_is_put_back_before_the_start(self):
        self.assertEqual(self.plan(CRASHED, playstyle="trio_apex_v3_2.pyla"),
                         ["activate-playstyle", "start"])

    def test_the_cooldown_holds_a_second_restart_back(self):
        self.assertEqual(self.plan(CRASHED, now=1000, last=950), ["start-throttled"])

    def test_a_full_hour_of_restarts_stops_the_loop(self):
        self.assertEqual(self.plan(CRASHED, now=1000, last=0, starts=pyla_guard.MAX_STARTS_PER_HOUR),
                         ["start-throttled"])

    def test_an_unreachable_ui_asks_for_a_relaunch(self):
        self.assertEqual(self.plan({}), ["relaunch-app"])

    def test_a_run_without_frames_for_minutes_is_restarted(self):
        stuck = {"is_running": True, "state": "running", "last_error": "", "fps_average_10s": 0.0}
        self.assertEqual(self.plan(stuck, zero_fps_cycles=pyla_guard.STUCK_CYCLES), ["restart-runtime"])
        self.assertEqual(self.plan(stuck, zero_fps_cycles=pyla_guard.STUCK_CYCLES - 1), [])

    def test_a_stuck_run_spends_the_same_budget_as_a_crash(self):
        """Otherwise the trap becomes a stop/start every minute all night."""
        stuck = {"is_running": True, "state": "running", "last_error": "", "fps_average_10s": 0.0}
        self.assertEqual(self.plan(stuck, zero_fps_cycles=pyla_guard.STUCK_CYCLES,
                                   starts=pyla_guard.MAX_STARTS_PER_HOUR), ["restart-throttled"])
        self.assertEqual(self.plan(stuck, zero_fps_cycles=pyla_guard.STUCK_CYCLES, now=1000, last=950),
                         ["restart-throttled"])

    def test_a_playing_match_is_left_alone(self):
        playing = {"is_running": True, "state": "running", "last_error": "", "fps_average_10s": 110.0}
        self.assertEqual(self.plan(playing, zero_fps_cycles=0), [])
        self.assertEqual(self.plan(playing, zero_fps_cycles=pyla_guard.STUCK_CYCLES - 1), [])


if __name__ == "__main__":
    unittest.main()
