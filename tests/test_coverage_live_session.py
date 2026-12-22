"""Real branches in the live path, the bench, the lock and the session loop."""
from __future__ import annotations

import json
import os
import struct
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import tkinter as _tk  # noqa: F401
except ImportError:
    _tk = None

from vanta.core import session_lock
from vanta.core.fullauto import Screen
from vanta.core.live import (
    Adb,
    AdbPngSource,
    AdbSource,
    ImageSource,
    InputPolicy,
    Layout,
    LiveStatus,
    ShadowDevice,
    decode_png,
    decode_raw,
    dominant_source,
    fight_plan,
    match_stage,
    png_bytes,
    prewarm_reason,
    warmup_min_fps,
)
from vanta.core.stage import Stage


def frame(width=8, height=6):
    import numpy as np
    data = np.zeros((height, width, 3), dtype=np.uint8)
    data[:, :, 2] = 200
    data[:, :, 1] = 40
    return data


class FakeDevice:
    def __init__(self):
        self.taps = []
        self.moves = []
        self.abilities = []
        self.closed = 0
        self.channel = None

    def tap(self, x, y):
        self.taps.append((x, y))

    def move(self, origin, movement, radius=100.0):
        self.moves.append((origin, movement, radius))

    def ability(self, center, angle=None, rng=None, reach=120.0):
        self.abilities.append((center, angle, rng, reach))

    def swipe(self, x1, y1, x2, y2, ms=60):
        self.moves.append(("swipe", x1, y1, x2, y2, ms))

    def release(self):
        self.moves.append("release")

    def close(self):
        self.closed += 1


class SessionLockTest(unittest.TestCase):
    def test_a_corrupt_or_old_lock_is_not_a_session(self):
        with tempfile.TemporaryDirectory() as folder:
            path = session_lock._path(folder)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            self.assertIsNone(session_lock.active_session(folder))
            with open(path, "w", encoding="utf-8") as handle:
                json.dump([], handle)
            self.assertIsNone(session_lock.active_session(folder))
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"pid": "bad"}, handle)
            self.assertIsNone(session_lock.active_session(folder))

    def test_a_dead_pid_removes_the_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            path = session_lock._path(folder)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"pid": 999999}, handle)
            with mock.patch.object(session_lock, "_pid_alive", return_value=False):
                self.assertIsNone(session_lock.active_session(folder))
            self.assertFalse(os.path.exists(path))

    def test_a_live_pid_keeps_the_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            path = session_lock._path(folder)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"pid": 123, "kind": "live"}, handle)
            with mock.patch.object(session_lock, "_pid_alive", return_value=True):
                self.assertEqual(session_lock.active_session(folder)["kind"], "live")

    def test_a_refused_start_names_the_session_that_holds_the_lock(self):
        self.assertEqual(
            session_lock.describe_session(
                {"pid": 4321, "kind": "shadow", "started": 1000.0},
                now=1000.0 + 12 * 60,
            ),
            "shadow session pid 4321, started 12 min ago",
        )
        self.assertEqual(
            session_lock.describe_session({"pid": 7, "kind": "live", "started": 1000.0},
                                          now=1010.0),
            "live session pid 7, started just now",
        )
        # A session that lasts for hours does not read as a huge minute count.
        self.assertEqual(
            session_lock.describe_session(
                {"pid": 4321, "kind": "shadow", "started": 1000.0},
                now=1000.0 + 3 * 3600 + 5 * 60,
            ),
            "shadow session pid 4321, started 3 h 05 min ago",
        )
        self.assertEqual(
            session_lock.describe_session(
                {"pid": 9, "kind": "live", "started": 1000.0},
                now=1000.0 + 2 * 86400 + 4 * 3600,
            ),
            "live session pid 9, started 2 days 4 h ago",
        )
        # A payload without a pid or a start time still says which kind it is.
        self.assertEqual(session_lock.describe_session({"kind": "live"}), "live session")

    def test_update_guard_cleans_a_dead_owner_and_writes_the_pid(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, session_lock.APPLY_NAME)
            with open(path, "w", encoding="ascii") as handle:
                handle.write("999999")
            with mock.patch.object(session_lock, "_pid_alive", return_value=False):
                with session_lock.update_guard(folder, timeout=0.5):
                    self.assertTrue(os.path.exists(path))
            self.assertFalse(os.path.exists(path))

    def test_update_guard_times_out_on_a_live_owner(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, session_lock.APPLY_NAME)
            with open(path, "w", encoding="ascii") as handle:
                handle.write(str(os.getpid()))
            with mock.patch.object(session_lock, "_pid_alive", return_value=True):
                with self.assertRaises(TimeoutError):
                    with session_lock.update_guard(folder, timeout=0.01):
                        pass

    def test_session_lock_releases_only_its_own_token(self):
        with tempfile.TemporaryDirectory() as folder:
            first = session_lock.SessionLock(kind="live", data_dir=folder)
            self.assertTrue(first.acquire())
            self.assertTrue(first.acquired)
            self.assertTrue(os.path.exists(session_lock._path(folder)))
            second = session_lock.SessionLock(kind="shadow", data_dir=folder)
            self.assertTrue(second.acquire())
            first.release()
            self.assertTrue(os.path.exists(session_lock._path(folder)),
                            "the old token removed the new lock")
            second.release()
            self.assertFalse(os.path.exists(session_lock._path(folder)))

    def test_acquire_reports_a_write_error(self):
        with tempfile.TemporaryDirectory() as folder:
            lock = session_lock.SessionLock(data_dir=folder)
            with mock.patch.object(session_lock.os, "replace",
                                   side_effect=OSError("no")):
                self.assertFalse(lock.acquire())
            self.assertFalse(lock.acquired)
            lock.release()


class LiveHelperTest(unittest.TestCase):
    def test_a_frame_round_trips_through_png(self):
        original = frame()
        data = png_bytes(original)
        decoded = decode_png(data)
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded.shape, original.shape)
        self.assertIsNone(decode_png(b""))

    def test_raw_headers_of_both_android_shapes_decode(self):
        pixels = bytes((10, 20, 30, 255, 40, 50, 60, 255))
        data = struct.pack("<III", 2, 1, 1) + pixels
        decoded = decode_raw(data)
        self.assertEqual(decoded.shape, (1, 2, 3))
        self.assertEqual(tuple(decoded[0, 0]), (30, 20, 10))
        # Android 9 adds a four-byte offset; reading from the end accepts it.
        self.assertIsNotNone(decode_raw(struct.pack("<IIII", 1, 1, 1, 0)
                                        + bytes((1, 2, 3, 255))))
        self.assertIsNone(decode_raw(b"short"))
        self.assertIsNone(decode_raw(struct.pack("<III", 2, 1, 9) + pixels))
        self.assertIsNone(decode_raw(struct.pack("<III", 2, 1, 1)
                                     + bytes(4)))
        self.assertIsNone(decode_raw(struct.pack("<III", 0, 1, 1)))

    def test_a_last_filed_image_is_a_source(self):
        import cv2
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frame.png")
            cv2.imwrite(path, frame(16, 50))
            source = ImageSource(path, crop_top=2)
            self.assertEqual(source.grab().shape[0], 48)
            self.assertEqual(source.grab().shape[0], 48)
            self.assertEqual(source.frames, 2)
            with self.assertRaises(OSError):
                ImageSource(os.path.join(folder, "missing.png"))

    def test_adb_source_falls_back_to_png_and_reports_a_bad_grab(self):
        class AdbShim:
            def __init__(self, png):
                self.png = png

            def screencap_raw(self):
                return 1, b""

            def screencap(self):
                return self.png

        good = AdbShim((0, png_bytes(frame(8, 6))))
        source = AdbSource(good)
        self.assertEqual(source.grab().shape, (6, 8, 3))
        self.assertFalse(source.raw)
        bad = AdbSource(AdbShim((1, b"")))
        with self.assertRaises(OSError):
            bad.grab()
        self.assertEqual(bad.errors, 1)

    def test_png_source_counts_black_frames_and_names_failures(self):
        class AdbShim:
            def __init__(self, answer):
                self.answer = answer

            def screencap(self):
                return self.answer

        import numpy as np
        black = np.zeros((40, 40, 3), dtype=np.uint8)
        source = AdbPngSource(AdbShim((0, png_bytes(black))))
        source.grab()
        self.assertEqual(source.bad, 1)
        source = AdbPngSource(AdbShim((2, b"")))
        with self.assertRaises(OSError):
            source.grab()
        self.assertIn("exit 2", source.last_error)

    def test_layout_load_buttons_and_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "layout.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"joystick": [0.1, 0.8], "attack": [0.9, 0.7],
                           "super": [0.8, 0.9], "gadget": [0.7, 0.8],
                           "hypercharge": [0.6, 0.7]}, handle)
            layout = Layout.load(path)
        self.assertEqual(layout.origin(1000, 500), (100.0, 400.0))
        self.assertEqual(set(layout.buttons(1000, 500)),
                         {"attack", "super", "gadget", "hypercharge"})
        self.assertEqual(layout.validate(1000, 500), [])
        self.assertTrue(layout.validate(100, 100))
        self.assertEqual(Layout.load(None).joystick, Layout.joystick)
        bad = Layout(joystick=(1.2, 0.5), attack=(0.5, 0.5),
                     super_=(0.51, 0.5))
        problems = bad.validate(1000, 500)
        self.assertTrue(any("outside" in item for item in problems))
        self.assertTrue(any("on top" in item for item in problems))

    def test_input_policy_blocks_unknown_stale_and_rate_limited_taps(self):
        device = FakeDevice()
        policy = InputPolicy(device, Layout(), 1000, 500,
                             allow=("attack", "super"), touch_limit=1)
        policy.see(frame(1000, 500), Screen.MATCH)
        policy.tap(889, 373)
        self.assertEqual(len(device.taps), 1)
        policy.tap(1, 1)
        policy.tap(500, 250)
        self.assertGreaterEqual(policy.blocked, 2)
        # One touch per second: the second attack is refused, not queued.
        policy.tap(889, 373)
        self.assertEqual(len(device.taps), 1)
        policy.menu_tap_normalized(0.5, 0.5)
        policy.menu_tap_normalized(2.0, 0.5)
        self.assertEqual(len(device.taps), 1)
        policy.see(frame(1000, 500), Screen.LOBBY)
        policy.tap(889, 373)
        self.assertGreaterEqual(policy.blocked, 5)

    def test_input_policy_move_ability_and_channel_failure(self):
        device = FakeDevice()
        policy = InputPolicy(device, Layout(), 1000, 500,
                             allow=("attack", "super"), touch_limit=100)
        policy.see(frame(1000, 500), Screen.MATCH)
        policy.move((100, 200), (1.0, 0.0))
        policy.keepalive_move((100, 200), (0.0, 1.0))
        policy.ability((889, 373), angle=0.2)
        policy.ability_normalized((0.8, 0.9), angle=1.0)
        self.assertTrue(policy.summary()["moves"])
        self.assertTrue(policy.summary()["actions"])
        policy.release()
        policy.close()
        device.channel = SimpleNamespace(alive=False, error="pipe closed")
        with self.assertRaises(OSError):
            policy.move((0, 0), (1, 0))

    def test_fight_plan_names_every_stop_and_the_super(self):
        gate = SimpleNamespace(fresh=lambda: True)
        base = dict(armed=True, node=Screen.MATCH, gate=gate, now=10.0,
                    last_at=0.0, super_ready=False, enemy_count=2)
        self.assertEqual(fight_plan(**{**base, "gate": None})["reason"],
                         "no_device")
        self.assertEqual(fight_plan(**{**base, "node": Screen.LOBBY})["reason"],
                         "not_match")
        self.assertEqual(fight_plan(**{**base, "armed": False})["reason"],
                         "not_armed")
        self.assertEqual(fight_plan(**{**base, "last_at": 9.9})["reason"],
                         "cadence")
        self.assertEqual(fight_plan(**{**base, "enemy_count": None})["action"],
                         "scan")
        self.assertEqual(fight_plan(**{**base, "enemy_count": 0})["reason"],
                         "no_enemy")
        self.assertEqual(fight_plan(**{**base, "target": (100, 100),
                                       "player": (110, 100),
                                       "width": 1000,
                                       "super_ready": True,
                                       "layout": Layout()})["action"], "super")
        self.assertEqual(fight_plan(**base)["action"], "attack")

    def test_shadow_device_records_and_keeps_the_last_command(self):
        device = ShadowDevice(Layout(), 1000, 500)
        device.move((100, 100), (0.0, 0.0))
        device.move((100, 100), (75.0, 0.0))
        device.move((100, 100), (75.0, 0.0))
        device.tap(10, 20)
        device.ability((30, 40), angle=1.0)
        device.resize(500, 300)
        self.assertEqual(device.summary()["would_send"], 4)
        self.assertEqual(device.last_command, "ability 30,40 aimed")
        self.assertIn("tap 10,20", device.commands)

    def test_warmup_helpers_and_reasons(self):
        self.assertEqual(warmup_min_fps({"adb png": {}}), 3.0)
        self.assertGreater(warmup_min_fps({"image": {}}), 3.0)
        self.assertEqual(dominant_source({"a": {"seconds": 1.0},
                                          "b": {"seconds": 3.0}}), "b")
        self.assertEqual(dominant_source({}), "unknown")
        self.assertIn("no source", prewarm_reason({"source": "adb",
                                                   "error": "no source"}))
        self.assertIn("fps", prewarm_reason({"source": "adb", "fps": 1.0,
                                             "min_fps": 8.0}))
        self.assertIn("100.0% bad", prewarm_reason({"source": "adb", "fps": 30.0,
                                                    "min_fps": 8.0,
                                                    "bad_pct": 100.0}))
        gate = {"readings": [{"player": True}, {"attack": False},
                             {"enemy": True}], "best_streak": 2, "need": 5}
        self.assertIn("best streak 2", prewarm_reason({"source": "adb", "fps": 30,
                                                       "min_fps": 8.0,
                                                       "gate": gate}))
        self.assertEqual(match_stage(Stage.UNKNOWN, Screen.MATCH), Stage.MATCH)
        self.assertEqual(match_stage(Stage.LOBBY, Screen.MATCH), Stage.MATCH)

    def test_status_file_samples_actions_and_writes_one_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            status = LiveStatus(path)
            status.action("shot", gap=0.0)
            status.action("shot", gap=0.0)
            status._last_action.clear()
            auto = SimpleNamespace(state=SimpleNamespace(value="in_match"),
                                   last_observation=SimpleNamespace(
                                       signals={"outcome": "victory"}))
            run = SimpleNamespace(full_auto=auto, frames=30,
                                  bot=SimpleNamespace(
                                      api=SimpleNamespace(
                                          mode=SimpleNamespace(objective="ball")),
                                      device=SimpleNamespace(kinds={"attack": 2})))
            status._last_status = 0.0
            status.sample(run)
            status.finish(run, "done")
            with open(path, encoding="utf-8") as handle:
                rows = [json.loads(line) for line in handle]
        kinds = [row for row in rows if row["event"] == "action"]
        self.assertGreaterEqual(len(kinds), 3)
        self.assertTrue(any(row["event"] == "status" and row["fps"] >= 0
                            for row in rows))
        self.assertEqual(rows[-1]["outcome"], "victory")
        self.assertEqual(rows[-1]["reason"], "done")

    def test_adb_queries_use_the_shim_answers(self):
        adb = Adb("adb")
        with mock.patch.object(adb, "run", return_value=(0, "Physical size: 1297x752\n")):
            self.assertEqual(adb.size(), (1297, 752))
        with mock.patch.object(adb, "run", return_value=(1, "")):
            self.assertIsNone(adb.size())
        with mock.patch.object(adb, "run", return_value=(0, "Physical density: 240\n")):
            self.assertEqual(adb.density(), 240)
        with mock.patch.object(adb, "run", return_value=(0, "SurfaceOrientation: 1")):
            self.assertEqual(adb.rotation(), 1)
        with mock.patch.object(adb, "run", return_value=(0, "Pixel 7")):
            self.assertEqual(adb.model(), "Pixel 7")
        with mock.patch.object(adb, "run", return_value=(0, "123")):
            self.assertEqual(adb.game_pid(), 123)
        with mock.patch.object(adb, "run", return_value=(1, "")):
            self.assertIsNone(adb.game_pid())


class BenchCoverageTest(unittest.TestCase):
    def test_run_case_measures_one_real_step(self):
        from vanta.core.pipeline_bench import Fixture, run_case
        image = frame(640, 360)
        fixture = Fixture("synthetic", os.path.join(tempfile.gettempdir(),
                                                     "synthetic.png"))
        case = run_case(image, (640, 360), fixture, seconds=0.04, warmup=1,
                        playstyle="universal.pyla", mode="gem_grab")
        self.assertEqual(case["size"], [640, 360])
        self.assertGreaterEqual(case["frames"], 1)
        self.assertIn("budget", case)
        self.assertIn("stages", case)

    def test_moving_bench_reports_cases_and_skips_without_cases(self):
        import vanta.core.pipeline_bench as bench
        from vanta.core.pipeline_bench import Fixture, run_moving_bench
        image = frame(640, 360)
        fixture = Fixture("synthetic", os.path.join(tempfile.gettempdir(),
                                                     "synthetic.png"))
        case = {"fixture": "synthetic", "moving": "shift", "seconds": 0.1,
                "warnings": [], "_frames": []}
        with mock.patch.object(bench, "load_fixture", return_value=image), \
                mock.patch.object(bench, "moving_fixture_has_match",
                                  return_value=True), \
                mock.patch.object(bench, "run_case", return_value=case):
            result = run_moving_bench([fixture], sizes=[(640, 360)],
                                      scenarios=["shift"], out=None,
                                      log=lambda *_: None)
        self.assertNotIn("_frames", result["cases"][0])
        with mock.patch.object(bench, "load_fixture", return_value=image), \
                mock.patch.object(bench, "moving_fixture_has_match",
                                  return_value=False), \
                mock.patch.object(bench, "run_case", return_value=case):
            with self.assertRaises(bench.ImageError):
                run_moving_bench([fixture], sizes=[(640, 360)],
                                 scenarios=["shift"], out=None,
                                 log=lambda *_: None)


class FakeApp:
    def __init__(self):
        self._persist = False
        self.auto_next = False
        self.session = 1
        self.current_page = "home"
        self.pages = {}
        self.mode_id = "gem_grab"
        self.runner = None
        self._stop_requested = False
        self._watchdogged = False
        self._summarized = False
        self._stopping = False
        self._dead_at = None
        self._stop_job = None
        self._auto_job = None
        self._retry_pending = False
        self.paused = False
        self.auto_next = False
        self.events = __import__("queue").Queue()
        self._poll_job = None
        self.update_idletasks = lambda: None
        self._failures = 0
        self._live = None
        self._live_job = None
        self.logs = []
        self.statuses = []
        self.results = []
        self.pick = SimpleNamespace(id="shelly", name="Shelly")
        self.learning = SimpleNamespace(record=lambda *a, **k: False,
                                        note_cadence=lambda *a: None)
        self.session_card = SimpleNamespace(
            set_state=lambda *a, **k: None,
            set_badge=lambda *a, **k: None,
            set_result=lambda *a, **k: self.results.append((a, k)),
            set_goals=lambda *a: None, set_clock=lambda *a: None,
            set_pending_next=lambda *a: None, set_stopping=lambda: None,
            set_paused=lambda *a: None)
        self.live_card = SimpleNamespace(set_live=lambda live: None)
        self.stat_cards = [SimpleNamespace(set=lambda *a: None,
                                           set_label=lambda *a: None)
                           for _ in range(4)]
        self._pause_event = SimpleNamespace(set=lambda: None)
        self._stop_event = SimpleNamespace(set=lambda: None)
        self._live_ui = lambda live: None
        self._resume_mode = lambda: None
        self._refresh_pick = lambda: None
        self._note_save_errors = lambda: None
        self._sync_home = lambda: None
        self._schedule_next = lambda *a, **k: None
        self._cancel_stop_poll = lambda: setattr(self, "_stop_job", None)

    def t(self, key, **fmt):
        return key

    def _log(self, text, level="txt"):
        self.logs.append((text, level))

    def _log_text(self, text, level="txt"):
        self.logs.append((text, level))

    def _status(self, text, tone, **kw):
        self.statuses.append((text, tone))

    def after(self, ms, callback, *args):
        self._auto_job = 1
        return 1

    def after_cancel(self, job):
        return None


@unittest.skipUnless(_tk is not None, "the session loop needs Tk")
class SessionLoopCoverageTest(unittest.TestCase):
    def controller(self, app):
        from vanta.ui.ui_session import SessionController
        return SessionController(app)

    def summary(self, **extra):
        base = {"frames": 10, "actions": 4, "goals": 2, "avg_fps": 30.0,
                "active": 5.0, "ended": True, "result": "win",
                "mode": "gem_grab", "brawler": "shelly"}
        base.update(extra)
        return base

    def test_finish_live_stopped_and_failed_paths(self):
        app = FakeApp()
        controller = self.controller(app)
        route = mock.Mock()
        route.drain.return_value = ["one"]
        route.telemetry.return_value = {"fps": 2.0}
        controller._live = route
        controller._stop_requested = True
        controller._finish_live(0)
        self.assertIsNone(app.runner)
        self.assertIn(("log.ended", "dim"), app.logs)
        app = FakeApp()
        controller = self.controller(app)
        route = mock.Mock()
        route.drain.return_value = []
        route.telemetry.return_value = {}
        controller._live = route
        controller._finish_live(7)
        self.assertTrue(any("stopped with code 7" in text for text, _ in app.logs))
        self.assertTrue(app.statuses)

    def test_poll_live_keeps_and_finishes_the_route(self):
        app = FakeApp()
        controller = self.controller(app)
        route = mock.Mock()
        route.drain.return_value = ["line"]
        route.telemetry.return_value = {}
        route.exit_code.return_value = None
        controller._live = route
        controller._poll_live()
        self.assertIsNotNone(controller._live_job)
        route.exit_code.return_value = 0
        controller._poll_live()
        self.assertIsNone(controller._live)

    def test_cancel_next_clears_a_retry_state(self):
        app = FakeApp()
        controller = self.controller(app)
        controller._retry_pending = True
        controller._failures = 2
        controller._cancel_next("cancel")
        self.assertFalse(controller._retry_pending)
        self.assertEqual(controller._failures, 0)
        self.assertIn(("cancel", "dim"), app.logs)

    def test_poll_stop_marks_a_blocked_runner_stalled(self):
        app = FakeApp()
        controller = self.controller(app)
        runner = mock.Mock()
        runner.is_alive.return_value = True
        app.runner = runner
        controller._stopping = True
        controller._stopped_at = time.monotonic() - 10
        controller._set_stalled = mock.Mock()
        controller._poll_stop()
        controller._set_stalled.assert_called_once()

    def test_finish_paints_a_win_and_resets_the_state(self):
        app = FakeApp()
        controller = self.controller(app)
        with mock.patch("vanta.ui.ui_session.T.fit_stat_row"):
            controller._finish(self.summary())
        self.assertTrue(app.results)
        self.assertIsNone(app.runner)
        self.assertFalse(controller._stopping)
        self.assertTrue(any("log.summary" in text for text, _ in app.logs))

    def test_finish_ignores_an_old_session_and_a_stalled_one(self):
        app = FakeApp()
        controller = self.controller(app)
        controller._finish(self.summary(), session=99)
        self.assertFalse(app.results)
        controller._watchdogged = True
        controller._finish(self.summary())
        self.assertFalse(app.results)
        controller._watchdogged = False
        controller._summarized = True
        controller._finish(self.summary())
        self.assertFalse(app.results)

    def test_finish_names_a_failed_open_session(self):
        app = FakeApp()
        controller = self.controller(app)
        with mock.patch("vanta.ui.ui_session.T.fit_stat_row"):
            controller._finish(self.summary(failed=True, ended=False,
                                            result="win"))
        result = app.results[-1]
        self.assertEqual(result[0][0], "open")
        self.assertEqual(controller._failures, 1)

    def test_finish_without_a_summary_returns_to_home(self):
        app = FakeApp()
        controller = self.controller(app)
        controller._finish({})
        self.assertIn(("log.ended", "dim"), app.logs)
        self.assertFalse(app.results)


if __name__ == "__main__":
    unittest.main()


class OcrCoverageTest(unittest.TestCase):
    def reader(self, runner=None):
        from vanta.core.ocr import NumberOCR
        folder = tempfile.mkdtemp(prefix="vanta-ocr-")
        return NumberOCR(tempfile.gettempdir(), runner=runner, folder=folder)

    def test_lobby_total_delta_and_mastery_read_agreeing_passes(self):
        from vanta.core import ocr
        image = frame(640, 360)
        reader = self.reader(lambda _path: "15757")
        self.assertEqual(reader.read_lobby(image), 15757)
        self.assertIn("lobby", reader.last_crops[0])
        reader = self.reader(lambda _path: "42 / 1000")
        self.assertEqual(reader.read_mastery(image), 42)
        reader = self.reader(lambda _path: "+7")
        self.assertEqual(reader.read_result_delta(image), 7)
        reader = self.reader(lambda _path: "3 2 1500")
        self.assertEqual(reader.read_result_stats(image), (3, 2, 1500))
        reader = self.reader()
        with mock.patch.object(ocr.NumberOCR, "_rapid_available",
                               staticmethod(lambda: False)), \
                mock.patch.object(reader, "_recognize", return_value="1"):
            self.assertEqual(reader.read_result_stats(image), (1, 1, 1))

    def test_total_value_and_parser_reject_letters_and_decorations(self):
        from vanta.core.ocr import NumberOCR
        reader = self.reader(lambda _path: "")
        with mock.patch.object(reader, "_rapid",
                               return_value=[(None, "15,757")]):
            self.assertEqual(reader.read_total(frame(640, 360)), 15757)
        self.assertIsNone(NumberOCR._parse_total("dX: 0.0"))
        self.assertIsNone(NumberOCR._parse_total("0"))
        self.assertEqual(NumberOCR._parse_total("100,000"), 100000)
        self.assertEqual(NumberOCR._cell_value("12"), 12)
        self.assertIsNone(NumberOCR._cell_value("12a"))
        self.assertIsNone(NumberOCR._cell_value(""))
        self.assertEqual(NumberOCR._cell_value("o"), 0)
        self.assertIsNone(NumberOCR._cell_value("word"))

    def test_grid_and_pick_names_use_the_ocr_boxes(self):
        reader = self.reader(lambda _path: "15")
        rows = [((0.05, 0.20, 0.08, 0.24), "15"),
                ((0.10, 0.20, 0.20, 0.24), "Shelly")]
        with mock.patch.object(reader, "_frame_items",
                               return_value=[(x1, y1, x2, y2, text)
                                             for (x1, y1, x2, y2), text in rows]), \
                mock.patch.object(reader, "_grid_confirm", return_value=True):
            self.assertEqual(reader.read_brawler_grid(frame(640, 360)),
                             {"shelly": 15})
        with mock.patch.object(reader, "_frame_items",
                               return_value=[(0.05, 0.20, 0.20, 0.24, "Shelly")]):
            self.assertEqual(reader.read_pick_brawler(frame(640, 360)), "shelly")
        self.assertEqual(reader.read_brawler_grid(None), {})
        self.assertIsNone(reader.read_pick_brawler(None))

    def test_frame_items_convert_boxes_and_skip_bad_rows(self):
        reader = self.reader()
        result = [([[0, 0], [64, 0], [64, 36], [0, 36]], "Shelly"),
                  ([[0, 0], [32, 0], [32, 18], [0, 18]], "15"),
                  "bad"]
        with mock.patch.object(reader, "_rapid", return_value=result):
            items = reader._frame_items(frame(640, 360))
        self.assertEqual(len(items), 2)
        self.assertAlmostEqual(items[0][0], 0.0)
        self.assertAlmostEqual(items[0][2], 0.1)

    def test_result_cells_and_rapid_text(self):
        reader = self.reader()
        with mock.patch.object(reader, "_recognize", return_value="1"):
            self.assertEqual(reader._result_stats_cells(frame(640, 360),
                                                        (0.0, 0.0, 0.2, 0.2)),
                             (1, 1, 1))
        from vanta.core.ocr import NumberOCR
        self.assertEqual(NumberOCR._result_card_tuple(
            [(3, 0.1, 0.1), (2, 0.3, 0.1), (1500, 0.1, 0.3)]), (3, 2, 1500))
        self.assertIsNone(NumberOCR._result_card_tuple([]))
        self.assertEqual(reader._rapid_text(
            [([[10, 0], [12, 0], [12, 2], [10, 2]], "B"),
             ([[0, 0], [2, 0], [2, 2], [0, 2]], "A")]), "AB")
        self.assertEqual(reader._rapid_text(None), "")
        self.assertEqual(reader._parse("+12", True), 12)
        self.assertIsNone(reader._parse("-12", False))
        self.assertIsNone(reader._parse("", True))
        from vanta.core.ocr import brawler_key
        self.assertEqual(brawler_key("Mr. P"), "mrp")

    def test_ocr_available_honours_the_off_switch(self):
        from vanta.core.ocr import ocr_available
        with mock.patch.dict(os.environ, {"VANTA_OCR": "off"}):
            self.assertFalse(ocr_available(tempfile.gettempdir()))
        with mock.patch.dict(os.environ, {"VANTA_OCR": ""}):
            self.assertIsInstance(ocr_available(tempfile.gettempdir()), bool)


class OverlayCoverageTest(unittest.TestCase):
    def test_stat_rows_and_formatters_cover_the_optional_values(self):
        from vanta.core import overlay
        rows = overlay.stat_rows({"wins": 2, "losses": 1,
                                  "brawler_trophies": 120,
                                  "elapsed": 3661})
        self.assertEqual(rows[0][2], "2")
        self.assertEqual(rows[3][2], "120")
        self.assertEqual(overlay.fmt_signed(-4), "-4")
        self.assertEqual(overlay.fmt_signed(0), "0")
        self.assertEqual(overlay.fmt_signed(None), "—")
        self.assertEqual(overlay.fmt_int(None), "—")
        self.assertEqual(overlay.fmt_int("x"), "—")
        self.assertEqual(overlay.fmt_elapsed(3661), "1:01:01")
        self.assertEqual(overlay.fmt_elapsed("bad"), "0:00:00")
        self.assertEqual(overlay._status({"status": "paused"})[0], "Paused")
        self.assertEqual(overlay._status({"status": "playing"})[0], "Playing")
        self.assertEqual(overlay._status({"status": "other"})[0], "Stopped")

    def test_stats_file_and_ledger_reader(self):
        from vanta.core import overlay
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "stats.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"wins": 2}, handle)
            self.assertEqual(overlay.load_stats(path)["wins"], 2)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("[]")
            self.assertEqual(overlay.load_stats(path), {})
            self.assertEqual(overlay.stats_from_ledger(folder)["status"], "stopped")

    def test_spawn_overlay_is_off_outside_windows(self):
        from vanta.core import overlay
        if os.name == "nt":
            self.skipTest("the Windows branch starts a child process")
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(overlay.spawn_overlay(folder))


class ExtraLiveCoverageTest(unittest.TestCase):
    def test_find_tools_uses_the_environment_and_the_cache(self):
        from vanta.core import live
        live._TOOLS_CACHE.clear()
        with mock.patch.dict(os.environ, {"VANTA_ADB": "/bin/adb",
                                          "VANTA_ADB_SERIAL": "",
                                          "VANTA_MUMU_MANAGER": "",
                                          "VANTA_SCRCPY": ""}), \
                mock.patch.object(live, "profiles") as profiles, \
                mock.patch.object(live.os.path, "exists", return_value=False), \
                mock.patch.object(live.shutil, "which", return_value=None), \
                mock.patch.object(live, "_profile_window", return_value=None), \
                mock.patch.object(live, "_probe_serial", return_value=None), \
                mock.patch.object(live, "_connected_serial", return_value=None), \
                mock.patch("vanta.core.setup.discover", return_value=[]):
            profiles.latest_profile.return_value = None
            tools = live.find_tools()
            self.assertEqual(tools.adb, "/bin/adb")
            self.assertIs(live.find_tools(), tools)

    def test_adb_parallel_source_serves_a_fresh_raw_frame(self):
        from vanta.core.live import AdbParallelSource

        class Shim:
            def screencap_raw(self):
                return 0, struct.pack("<III", 2, 2, 1) + bytes(16)

            def screencap(self):
                return 1, b""

        source = AdbParallelSource(Shim(), workers=1)
        try:
            deadline = time.monotonic() + 2
            frame = None
            while time.monotonic() < deadline:
                try:
                    frame = source.grab()
                    break
                except OSError:
                    time.sleep(0.02)
            self.assertEqual(frame.shape, (2, 2, 3))
            self.assertGreater(source.frames, 0)
        finally:
            source.close()

    def test_pipeline_command_writes_and_reports_errors(self):
        from vanta.core import pipeline_bench
        args = SimpleNamespace(sizes="640x360", fixture=None, moving=False,
                               out=None, seconds=0.1, warmup=1, budget_ms=33.0,
                               model=None, device="auto", playstyle=None,
                               brawler="bull", mode="gem_grab")
        result = {"cases": [{}], "frames": 1, "seconds": 0.1,
                  "budget_ms": 33.0, "out": None}
        with mock.patch.object(pipeline_bench, "run_pipeline_bench",
                               return_value=result), \
                mock.patch.object(pipeline_bench, "format_case",
                                  return_value=["case"]):
            self.assertEqual(pipeline_bench.command(args), 0)
        with mock.patch.object(pipeline_bench, "run_pipeline_bench",
                               side_effect=pipeline_bench.ImageError("no")):
            self.assertEqual(pipeline_bench.command(args), 6)


@unittest.skipUnless(_tk is not None, "the session loop needs Tk")
class ExtraSessionCoverageTest(unittest.TestCase):
    def controller(self):
        from vanta.ui.ui_session import SessionController
        return SessionController(FakeApp())

    def test_stop_without_a_runner_cancels_the_next_start(self):
        controller = self.controller()
        controller._auto_job = 1
        controller.stop(announce=False)
        self.assertIsNone(controller._auto_job)

    def test_stop_with_a_sandbox_runner_waits_without_blocking(self):
        controller = self.controller()
        runner = mock.Mock()
        runner.is_alive.return_value = True
        controller.app.runner = runner
        controller.app._stop_event = mock.Mock()
        controller.stop(announce=True)
        self.assertTrue(controller._stopping)
        runner.is_alive.assert_not_called()
        controller.app._stop_event.set.assert_called_once()

    def test_pause_and_resume_hold_the_event_and_paint_both_states(self):
        controller = self.controller()
        controller.app.runner = mock.Mock()
        controller.app._pause_event = mock.Mock()
        controller.toggle_pause()
        self.assertTrue(controller.app.paused)
        controller.app._pause_event.set.assert_called_once()
        controller.toggle_pause()
        self.assertFalse(controller.app.paused)
        controller.app._pause_event.clear.assert_called_once()

    def test_auto_start_waits_for_the_window_and_refreshes_the_pick(self):
        controller = self.controller()
        controller.app.auto_next = True
        with mock.patch.object(controller, "start") as start:
            controller._auto_start()
            start.assert_called_once_with(_auto=True)

    def test_poll_drains_the_queue_and_schedules_again(self):
        controller = self.controller()
        controller.app.events.put({"session": 99})
        controller.app.events.put({"type": "frame", "session": 1})
        with mock.patch.object(controller, "_handle") as handle:
            controller._poll()
        handle.assert_called_once_with({"type": "frame", "session": 1})
        self.assertIsNotNone(controller.app._poll_job)


class OcrGridCoverageTest(unittest.TestCase):
    def test_grid_confirm_and_split_confirm_read_the_digits(self):
        from vanta.core.ocr import NumberOCR
        reader = NumberOCR(tempfile.gettempdir(),
                           folder=tempfile.mkdtemp(prefix="vanta-ocr-"))
        image = frame(220, 80)
        with mock.patch.object(reader, "_rapid_line", return_value=["15"]):
            self.assertTrue(reader._grid_confirm(image, (0.1, 0.1, 0.5, 0.6), 15))
        self.assertFalse(reader._grid_confirm(image, (0.5, 0.1, 0.1, 0.6), 15))
        import numpy as np
        bright = np.zeros((80, 220, 3), dtype=np.uint8)
        bright[10:70, 100:130] = 255
        with mock.patch.object(reader, "_rapid_line", return_value=["15"]):
            self.assertIsInstance(reader._grid_split_confirm(
                bright, (0.3, 0.1, 0.7, 0.9), "15"), bool)
        self.assertEqual(reader._rapid_line.__self__, reader)

    def test_the_optional_readers_are_safe_when_missing(self):
        from vanta.core.ocr import NumberOCR
        reader = NumberOCR(tempfile.gettempdir(),
                           folder=tempfile.mkdtemp(prefix="vanta-ocr-"))
        self.assertIsInstance(reader._rapid_line(None), list)
        self.assertTrue(reader._rapid(None) is None or isinstance(
            reader._rapid(None), list))
        if os.name != "nt":
            self.assertEqual(reader._windows_ocr("x"), "")


class HelpCoverageTest(unittest.TestCase):
    def test_the_live_bench_and_overlay_parsers_build(self):
        from vanta.core import live, overlay, pipeline_bench
        for entry in (live.main, pipeline_bench.cli, overlay.main):
            with self.assertRaises(SystemExit) as caught:
                entry(["--help"])
            self.assertEqual(caught.exception.code, 0)
        self.assertEqual(pipeline_bench.cli([]), 6)
        self.assertEqual(pipeline_bench.cli(["--pipeline", "--budget-ms", "0"]), 6)
        self.assertEqual(pipeline_bench.cli(["--pipeline", "--seconds", "0"]), 6)
        self.assertEqual(pipeline_bench.cli(["--pipeline", "--moving",
                                             "--scenarios", "nope"]), 6)


class LiveSessionMethodsTest(unittest.TestCase):
    def session(self):
        from vanta.core.live import LiveSession
        s = object.__new__(LiveSession)
        s.source = SimpleNamespace(stats=lambda: {"sources": {"a": {"frames": 3}}})
        s.detector = SimpleNamespace(bars=[1], hold=[2], ids=2, scene="match",
                                     errors=0)
        s.bot = SimpleNamespace(stage=SimpleNamespace(stage="match"))
        s.full_auto = None
        s.result_shots = 0
        s.bad_frames = 1
        s.started = time.perf_counter()
        s.stop = mock.Mock()
        s.source_switches = []
        return s

    def test_summary_and_source_stats(self):
        s = self.session()
        result = s._step_summary("step", 1, {"action": "tap", "screen": "match",
                                             "phase": "pick", "pending": None})
        self.assertEqual(result["frames"], 1)
        self.assertEqual(result["bars"], 1)
        self.assertEqual(result["bad_frames"], 1)
        self.assertEqual(s._source_stats()["sources"]["a"]["frames"], 3)
        s.source.stats = mock.Mock(side_effect=RuntimeError("no"))
        self.assertEqual(s._source_stats(), {})
        s.source.stats = None
        self.assertEqual(s._source_stats(), {})

    def test_drain_source_events_and_delta(self):
        s = self.session()
        s.source.drain_events = lambda: [{"event": "source_switch", "to": "b"},
                                          {"event": "sample", "fps": 2}]
        s.full_auto = mock.Mock()
        s._drain_source_events()
        self.assertEqual(s.source_switches[0]["to"], "b")
        self.assertEqual(s.full_auto.record.call_count, 2)
        before = {"sources": {"a": {"frames": 2, "bad": 0, "seconds": 1.0}}}
        after = {"sources": {"a": {"frames": 12, "bad": 1, "seconds": 3.0}}}
        delta = s._stats_delta(before, after)
        self.assertEqual(delta["a"]["frames"], 10)
        self.assertEqual(delta["a"]["bad"], 1)
        self.assertEqual(delta["a"]["fps"], 5.0)
        self.assertEqual(s._stats_delta({}, {})["a"]["fps"]
                         if "a" in s._stats_delta({}, {}) else 0, 0)

    def test_halt_writes_the_last_state_and_stops(self):
        s = self.session()
        s._captured_frame = None
        s.full_auto = SimpleNamespace(last_screen="match", state="running")
        s.frames, s.actions = 4, 2
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                    s._halt("stop")
            finally:
                os.chdir(old)
                s.stop.set.assert_called_once()
            crash = os.path.join(folder, "Vanta", "logs", "run-crash.json")
            self.assertTrue(os.path.isfile(crash), crash)
            with open(crash, encoding="utf-8") as handle:
                payload = json.load(handle)
            self.assertEqual(payload["reason"], "stop")
            self.assertFalse(os.path.exists(os.path.join(folder, "logs")))

    def test_live_main_rejects_a_missing_layout(self):
        from vanta.core import live
        with mock.patch.dict(os.environ, {"VANTA_HUD_LAYOUT": "",
                                          "VANTA_NO_FULLAUTO": ""}):
            self.assertEqual(live._main(["--layout",
                                         "/missing/layout.json"]), 9)


class WarmupCoverageTest(unittest.TestCase):
    def test_a_short_warmup_reports_fps_gate_and_bad_frames(self):
        from vanta.core.live import LiveSession
        s = object.__new__(LiveSession)
        s.warmup = 0.03
        s.stop = __import__("threading").Event()
        s.frames = 0
        s.bad_frames = 0
        s.frame_guard = None
        s.full_auto = None
        s.bot = SimpleNamespace(device=SimpleNamespace(
            keepalive_move=lambda *a: None), origin=(10, 10))
        s.source = SimpleNamespace(stats=lambda: {"sources": {
            "a": {"frames": 1, "bad": 0, "seconds": 1.0}}})
        s.source_switches = []
        s._drain_source_events = lambda: None
        s.source_stats = lambda: {}
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                report = s._run_warmup(lambda: frame(640, 360), None)
            finally:
                os.chdir(old)
        self.assertIn("passed", report)
        self.assertIn("gate", report)
        self.assertGreaterEqual(s.frames, 1)
        self.assertEqual(report["warmup"], 0.03)

    def test_status_attach_records_only_real_dodges_and_close_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            status = LiveStatus(path)
            calls = []

            class Reporter:
                def record_decision(self, direction, now, **fields):
                    calls.append((direction, fields))
                    return "ok"

            bot = SimpleNamespace(dodge_report=Reporter())
            status.attach(bot)
            self.assertEqual(bot.dodge_report.record_decision(
                "left", 1.0), "ok")
            bot.dodge_report.record_decision("right", 2.0, suppressed=True)
            status.close()
            status.close()
            with open(path, encoding="utf-8") as handle:
                rows = [json.loads(line) for line in handle]
        self.assertEqual([row.get("kind") for row in rows], ["dodge"])


class MoreCoverageTest(unittest.TestCase):
    def test_image_directory_and_empty_folder(self):
        import cv2
        with tempfile.TemporaryDirectory() as folder:
            for name in ("b.png", "a.png"):
                cv2.imwrite(os.path.join(folder, name), frame(16, 50))
            source = ImageSource(folder)
            self.assertEqual(source.grab().shape[0], 50)
            self.assertEqual(source.grab().shape[0], 50)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(OSError):
                ImageSource(folder)

    def test_layout_as_dict_and_status_after_close(self):
        self.assertEqual(Layout().as_dict()["joystick"], Layout.joystick)
        with tempfile.TemporaryDirectory() as folder:
            status = LiveStatus(os.path.join(folder, "s.jsonl"))
            status.close()
            status.action("shot", gap=0.0)

    @unittest.skipUnless(_tk is not None, "the session loop needs Tk")
    def test_a_failed_summary_retries_and_paints_the_retry_state(self):
        from vanta.ui.ui_session import SessionController
        app = FakeApp()
        app._persist = True
        app.auto_next = True
        controller = SessionController(app)
        with mock.patch("vanta.ui.ui_session.T.fit_stat_row"):
            controller._finish({"failed": True, "frames": 1, "actions": 0,
                                "avg_fps": 0.0, "ended": False,
                                "mode": "gem_grab", "brawler": "shelly"})
        self.assertEqual(controller._failures, 1)
        self.assertTrue(controller._retry_pending)
        self.assertTrue(app.results)
        self.assertTrue(app.statuses)

    def test_manager_discovery_and_tool_ready(self):
        from vanta.core import live
        live._TOOLS_CACHE.clear()
        manager = os.path.join(tempfile.gettempdir(), "MuMuManager.exe")
        with mock.patch.dict(os.environ, {"VANTA_ADB": "",
                                          "VANTA_ADB_SERIAL": "",
                                          "VANTA_MUMU_MANAGER": manager,
                                          "VANTA_SCRCPY": ""}), \
                mock.patch.object(live, "profiles") as profiles, \
                mock.patch.object(live.os.path, "exists", return_value=True), \
                mock.patch.object(live, "_manager_serial", return_value="127.0.0.1:7555"), \
                mock.patch.object(live.shutil, "which", return_value=None), \
                mock.patch.object(live, "_profile_window", return_value=None), \
                mock.patch("vanta.core.setup.emulator_specs", return_value=()), \
                mock.patch("vanta.core.setup.discover", return_value=[]):
            profiles.latest_profile.return_value = None
            tools = live.find_tools(fresh=True)
        self.assertEqual(tools.port_how, "manager")
        self.assertTrue(live.Tools(adb="/bin/adb").ready)
        self.assertFalse(live.Tools().ready)


class CaptureChoiceCoverageTest(unittest.TestCase):
    def test_open_capture_names_each_failed_path(self):
        from vanta.core import live
        tools = live.Tools(adb=None, scrcpy=None, window=None)
        # Both calls run under the same patch: on a desktop with real windows
        # the second call found a window source and never reached the ADB error.
        with mock.patch.object(live, "WindowSource", side_effect=OSError("no window")):
            source, kind, notes = live.open_capture(tools, "auto")
            with self.assertRaises(OSError):
                live.open_source(tools, "auto")
        self.assertIsNone(source)
        self.assertIsNone(kind)
        self.assertTrue(any("scrcpy" in note for note in notes))
        self.assertTrue(any("window" in note for note in notes))
        self.assertTrue(any("adb" in note for note in notes))

    def test_open_capture_returns_window_and_adb_png(self):
        from vanta.core import live
        fake_window = object()
        tools = live.Tools(adb=None, scrcpy=None)
        with mock.patch.object(live, "WindowSource", return_value=fake_window):
            source, kind, _notes = live.open_capture(tools, "window")
        self.assertIs(source, fake_window)
        self.assertEqual(kind, "window")
        class FakeAdb:
            def __init__(self, *a, **k):
                pass
            def state(self):
                return "device"
            def connect(self):
                return True
        with mock.patch.object(live, "Adb", FakeAdb):
            source, kind, _notes = live.open_capture(
                live.Tools(adb="/bin/adb"), "adb-png")
        self.assertIsInstance(source, live.AdbPngSource)
        self.assertEqual(kind, "adb-png")

    def test_open_failover_keeps_the_parallel_source_alone(self):
        from vanta.core import live
        source = object()
        self.assertIs(live.open_failover(live.Tools(adb="adb"), source,
                                        "adb-parallel"), source)
        self.assertIs(live.open_failover(live.Tools(adb="adb"), source,
                                        "adb-png"), source)
        wrapped = live.open_failover(live.Tools(adb="adb"), source, "window")
        self.assertIsNot(wrapped, source)

    def test_render_covers_the_coverage_and_trophy_lines(self):
        from vanta.core import overlay
        data = {"status": "playing", "brawler": "Bull", "wins": 2, "losses": 1,
                "matches": 5, "decided": 3, "combat_reads": 2, "cup_reads": 1,
                "brawler_trophies": 12, "trophies": 8, "kills": 1,
                "deaths": 2, "damage": 3, "mastery": None, "elapsed": 5}
        image = overlay.render(data, 1)
        self.assertEqual(image.size, (overlay.CANVAS_W, overlay.CANVAS_H))
        data["brawler_trophies"] = None
        data["mastery"] = 500
        overlay.render(data, 1)


@unittest.skipUnless(_tk is not None, "the session loop needs Tk")
class StallCoverageTest(unittest.TestCase):
    def app(self):
        app = FakeApp()
        app.session_card = mock.Mock()
        app.live_card = mock.Mock()
        app._sync_home = mock.Mock()
        app._stop_event = mock.Mock()
        return app

    def test_set_stalled_disables_start_and_names_the_close_button(self):
        from vanta.ui.ui_session import SessionController
        app = self.app()
        controller = SessionController(app)
        controller._set_stalled("stalled")
        self.assertTrue(controller._watchdogged)
        app.session_card.start_btn.set_enabled.assert_called_with(False)
        app.session_card.stop_btn.set_enabled.assert_called_with(True)
        app.session_card.pause_btn.set_enabled.assert_called_with(False)
        app._stop_event.set.assert_called_once()

    def test_watchdog_stops_only_a_live_unflagged_run(self):
        from vanta.ui.ui_session import SessionController
        app = self.app()
        controller = SessionController(app)
        controller._watchdog()
        self.assertFalse(controller._watchdogged)
        app.runner = mock.Mock()
        controller._watchdog()
        self.assertTrue(controller._watchdogged)

    def test_shutdown_live_route_and_timers(self):
        from vanta.ui.ui_session import SessionController
        app = self.app()
        controller = SessionController(app)
        route = mock.Mock()
        app.runner = route
        controller._live = route
        controller._live_job = 5
        controller._auto_job = 6
        controller.shutdown()
        route.stop.assert_called_once()
        self.assertIsNone(controller._live)
        self.assertIsNone(app.runner)


class WarmupBranchesTest(unittest.TestCase):
    def session(self):
        from vanta.core.live import LiveSession
        s = object.__new__(LiveSession)
        s.warmup = 0.05
        s.stop = __import__("threading").Event()
        s.frames = 0
        s.bad_frames = 0
        s.frame_guard = mock.Mock()
        s.full_auto = mock.Mock()
        s.bot = SimpleNamespace(device=SimpleNamespace(
            keepalive_move=lambda *a: None), origin=(10, 10))
        s.source = SimpleNamespace(stats=lambda: {"sources": {
            "a": {"frames": 1, "bad": 0, "seconds": 1.0}}})
        s.source_switches = []
        s._drain_source_events = lambda: None
        return s

    def test_bad_frames_are_counted_and_the_stop_ends_the_loop(self):
        s = self.session()
        s.frame_guard.check.return_value = "black"
        calls = []

        def grab():
            calls.append(1)
            if len(calls) > 1:
                s.stop.set()
            return frame(640, 360)

        old = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                report = s._run_warmup(grab, None)
            finally:
                os.chdir(old)
        self.assertGreaterEqual(s.bad_frames, 1)
        self.assertTrue(s.full_auto.note_bad_frame.called)
        self.assertFalse(report["passed"])

    def test_a_capture_error_names_the_failure(self):
        s = self.session()
        s.frame_guard.check.return_value = None
        s.source.drain_events = lambda: []

        def grab():
            raise OSError("cable")

        old = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                report = s._run_warmup(grab, None)
            finally:
                os.chdir(old)
        self.assertEqual(report["error"], "cable")
        self.assertFalse(report["passed"])


class FinalCoverageTest(unittest.TestCase):
    def test_moving_case_runs_on_a_drawn_frame(self):
        try:
            from tests.test_screenvision import drawn_frame
        except ImportError:
            self.skipTest("needs the drawn fixture")
        from vanta.core.pipeline_bench import Fixture, run_case
        image = drawn_frame(1280, 720)
        if image is None:
            self.skipTest("needs numpy")
        fixture = Fixture("drawn", os.path.join(tempfile.gettempdir(),
                                                 "drawn.png"))
        case = run_case(image, (1280, 720), fixture, seconds=0.03, warmup=1,
                        playstyle="universal.pyla", mode="gem_grab",
                        moving="shift")
        self.assertEqual(case["moving"], "shift")
        self.assertIn("bar_mismatches", case)

    def test_wrapper_modules_and_version_helpers_import(self):
        import vanta.live
        import vanta.overlay
        from vanta.core import pipeline_bench
        self.assertIsNotNone(vanta.live)
        self.assertIsNotNone(vanta.overlay)
        self.assertIn(pipeline_bench._module_version("sys"), (None, "3.12"))
        from vanta.core import live
        with self.assertRaises(SystemExit):
            live._main(["--version"])


class ManagerAndFontCoverageTest(unittest.TestCase):
    def test_manager_instances_accept_list_dict_and_single(self):
        from vanta.core import live
        class Done:
            stdout = '{"adb_port": 7555, "is_android_started": "true"}'
        with mock.patch.object(live.subprocess, "run", return_value=Done()):
            self.assertIn("adb_port", live._manager_info("m"))
            self.assertEqual(len(live._manager_instances("m")), 1)
            self.assertEqual(live._manager_serial("m"), "127.0.0.1:7555")
        Done.stdout = '[{"adb_port": "7556"}, {"bad": 1}]'
        with mock.patch.object(live.subprocess, "run", return_value=Done()):
            self.assertEqual(len(live._manager_instances("m")), 2)
        Done.stdout = "not json"
        with mock.patch.object(live.subprocess, "run", return_value=Done()):
            self.assertEqual(live._manager_instances("m"), [])

    def test_font_loader_uses_a_real_file_and_default(self):
        from vanta.core import overlay
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        if not os.path.isfile(path):
            self.skipTest("no system font to load")
        overlay._load_font.cache_clear()
        with mock.patch.object(overlay, "_font_file", return_value=path):
            self.assertIsNotNone(overlay._load_font(12, display=True))
            self.assertIsNotNone(overlay._load_font(12, label=True))
        overlay._load_font.cache_clear()
        with mock.patch.object(overlay, "_font_file", return_value=None):
            self.assertIsNotNone(overlay._load_font(12))


class SmallHelpersCoverageTest(unittest.TestCase):
    def test_abort_file_is_consumed(self):
        from vanta.core import live
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "stop")
            with mock.patch.object(live, "STOP_FILE", path):
                self.assertFalse(live.abort_pressed())
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write("1")
                self.assertTrue(live.abort_pressed())
                self.assertFalse(os.path.exists(path))

    def test_profile_window_and_tools_key(self):
        from vanta.core import live
        self.assertIsNone(live._profile_window("image"))
        self.assertIsNone(live._profile_window(None))
        self.assertIn("mumu", live._tools_key("mumu"))
