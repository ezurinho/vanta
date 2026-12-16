"""Start runs the real route; the sandbox is reachable only from tests."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from vanta.ui import ui_live


def fake_app(persist: bool = True):
    app = SimpleNamespace(
        _persist=persist, mode_id="brawl_ball", session=0, paused=False,
        goals=0, trail=[], snaps=[], view={}, runner=None,
        playstyle_file=os.path.join("playstyles", "universal.pyla"),
        pick=SimpleNamespace(id="shelly", name="Shelly"),
        _pause_event=None, _stop_event=None,
    )
    app.logs = []
    app.texts = []
    app.statuses = []

    def log(key, level="txt", **fmt):
        app.logs.append((key, level, fmt))

    def log_text(text, level="txt"):
        app.texts.append((text, level))

    def status(text, tone, **kw):
        app.statuses.append((text, tone))

    app.t = lambda key, **fmt: key
    app._log = log
    app._log_text = log_text
    app._status = status
    app._sync_home = lambda: None
    app._live_ui = lambda live: None
    app.session_card = SimpleNamespace(
        set_goals=lambda n: None, set_clock=lambda *a: None,
        set_state=lambda *a: None, set_badge=lambda *a: None,
        set_stopping=lambda: None, set_pending_next=lambda n: None)
    app.situation_card = SimpleNamespace(set_idle=lambda: None)
    app.live_card = SimpleNamespace(set_live=lambda live: None)

    class Jobs:
        def __init__(self):
            self.jobs = {}
            self.next = 0

        def after(self, ms, callback, *args):
            self.next += 1
            self.jobs[self.next] = callback
            return self.next

        def after_cancel(self, job):
            self.jobs.pop(job, None)

    app.jobs = Jobs()
    app.after = app.jobs.after
    app.after_cancel = app.jobs.after_cancel
    return app


class CommandTests(unittest.TestCase):
    def test_simulation_only_follows_persistence_and_env(self):
        with mock.patch.dict(os.environ, {"VANTA_TK": "", ui_live.SIM_ENV: ""}):
            self.assertTrue(ui_live.simulation_only(fake_app(False)))
            self.assertFalse(ui_live.simulation_only(fake_app(True)))
            with mock.patch.dict(os.environ, {ui_live.SIM_ENV: "1"}):
                self.assertTrue(ui_live.simulation_only(fake_app(True)))
            with mock.patch.dict(os.environ, {ui_live.SIM_ENV: "",
                                              "VANTA_TK": "1"}):
                self.assertTrue(ui_live.simulation_only(fake_app(True)))

    def test_command_arms_the_real_route_and_hides_the_overlay(self):
        command = ui_live.live_command(fake_app())
        self.assertIn("--live", command)
        self.assertIn("--arm", command)
        self.assertIn("--no-overlay", command)
        self.assertNotIn("--shadow", command)
        self.assertEqual(command[command.index("--mode") + 1], "brawl_ball")
        self.assertEqual(command[command.index("--brawler") + 1], "shelly")
        self.assertIn("universal.pyla", command[command.index("--playstyle") + 1])
        self.assertIn("--live-run", command)
        self.assertTrue(
            command[command.index("--ui-status") + 1]
            .endswith(ui_live.STATUS_NAME))

    def test_auto_next_flow_reaches_the_live_command(self):
        app = fake_app()
        app.auto_next = True
        app.auto_next_mode = "next"
        command = ui_live.live_command(app)
        self.assertNotIn("--rematch", command)
        self.assertNotIn("--no-fullauto", command)
        app.auto_next_mode = "rematch"
        self.assertIn("--rematch", ui_live.live_command(app))
        app.auto_next_mode = "off"
        app.auto_next = False
        command = ui_live.live_command(app)
        self.assertIn("--no-fullauto", command)
        self.assertNotIn("--rematch", command)

    def test_frozen_build_reuses_its_own_entry(self):
        import sys
        with mock.patch.object(sys, "frozen", True, create=True):
            command = ui_live.live_command(fake_app())
        self.assertEqual(command[1], "--live-run")
        self.assertEqual(command[0], sys.executable)


class LauncherTests(unittest.TestCase):
    def test_the_launcher_answers_without_a_device(self):
        """The frozen entry must dispatch the live engine before Tk loads."""
        from vanta.core.updates import install_root
        folder = tempfile.mkdtemp(prefix="vanta-live-test-")
        log = os.path.join(folder, "live.log")
        env = dict(os.environ, VANTA_LIVE_LOG=log)
        result = subprocess.run(
            [sys.executable, os.path.join(install_root(), "run_gui.py"),
             "--live-run", "--version"],
            cwd=install_root(), env=env, capture_output=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        with open(log, "r", encoding="utf-8") as handle:
            self.assertIn("VANTA", handle.read())


class FakeProcess:
    def __init__(self, code=None):
        self.pid = 0
        self.code = code
        self.terminated = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 1

    def kill(self):
        self.code = -9

    def wait(self, timeout=None):
        return self.code


class RouteTests(unittest.TestCase):
    def test_route_reads_log_and_reports_the_exit_code(self):
        folder = tempfile.mkdtemp(prefix="vanta-live-test-")
        path = os.path.join(folder, "live.log")
        process = FakeProcess()
        route = ui_live.LiveRoute(["python", "-m", "vanta.live"],
                                  log_path=path,
                                  popen=lambda *a, **k: process)
        route.start()
        route._push("NOT READY: MuMu is not running")
        self.assertTrue(route.is_alive())
        self.assertEqual(route.drain(), ["NOT READY: MuMu is not running"])
        process.code = 7
        self.assertFalse(route.is_alive())
        self.assertEqual(route.exit_code(), 7)

    def test_route_reads_the_telemetry_file_by_offset(self):
        import json
        folder = tempfile.mkdtemp(prefix="vanta-live-test-")
        path = os.path.join(folder, "live.log")
        status = os.path.join(folder, ui_live.STATUS_NAME)
        process = FakeProcess()
        route = ui_live.LiveRoute(["python", "--ui-status", status],
                                  log_path=path,
                                  popen=lambda *a, **k: process)
        route.start()
        with open(status, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": "status", "fps": 29.4,
                                     "match_s": 30.0, "objective": "ball"})
                         + "\n")
            handle.write(json.dumps({"event": "action", "kind": "shot"})
                         + "\n")
        route._telemetry.poll()
        snap = route.telemetry()
        self.assertEqual(snap["fps"], 29.4)
        self.assertEqual(snap["match_s"], 30.0)
        self.assertEqual([a["kind"] for a in snap["actions"]], ["shot"])

    def test_a_stale_status_file_does_not_paint_a_new_run(self):
        folder = tempfile.mkdtemp(prefix="vanta-live-test-")
        path = os.path.join(folder, "live.log")
        status = os.path.join(folder, ui_live.STATUS_NAME)
        with open(status, "w", encoding="utf-8") as handle:
            handle.write('{"event":"status","fps":99.0}\n')
        route = ui_live.LiveRoute(["python", "--ui-status", status],
                                  log_path=path,
                                  popen=lambda *a, **k: FakeProcess())
        route.start()
        self.assertEqual(route.telemetry()["fps"], 0.0)

    def test_route_names_a_missing_launcher(self):
        folder = tempfile.mkdtemp(prefix="vanta-live-test-")
        path = os.path.join(folder, "live.log")

        def broken(*args, **kwargs):
            raise OSError("no such file")

        route = ui_live.LiveRoute(["missing"], log_path=path, popen=broken)
        with self.assertRaises(ui_live.LiveStartError) as caught:
            route.start()
        self.assertIn("could not start the live route", str(caught.exception))


class SessionTests(unittest.TestCase):
    def setUp(self):
        # The windowed suite exports VANTA_TK=1; these tests are about the
        # real branch, so they must not inherit the test-only simulation.
        env = mock.patch.dict(os.environ, {"VANTA_TK": "", ui_live.SIM_ENV: ""})
        env.start()
        self.addCleanup(env.stop)

    def controller(self, app):
        from vanta.ui.ui_session import SessionController
        return SessionController(app)

    def test_real_start_launches_the_child_not_the_sandbox(self):
        app = fake_app(True)
        route = mock.Mock()
        route.is_alive.return_value = True
        with mock.patch("vanta.ui.ui_session.LiveRoute",
                        return_value=route) as factory:
            with mock.patch("vanta.ui.ui_session.Runner") as sandbox:
                self.controller(app).start()
        factory.assert_called_once()
        self.assertIs(app.runner, route)
        sandbox.assert_not_called()

    def test_start_failure_is_a_readable_state(self):
        app = fake_app(True)
        with mock.patch("vanta.ui.ui_session.LiveRoute") as factory:
            factory.return_value.start.side_effect = ui_live.LiveStartError(
                "could not start the live route: no such file")
            self.controller(app).start()
        self.assertIsNone(app.runner)
        self.assertTrue(any("could not start the live route" in text
                            for text, _level in app.texts))
        self.assertTrue(app.statuses)
        from vanta.ui import theme as T
        self.assertEqual(app.statuses[-1][1], T.BAD)

    def test_stop_ends_the_child_and_leaves_no_runner(self):
        app = fake_app(True)
        route = mock.Mock()
        route.is_alive.return_value = True
        route.drain.return_value = []
        with mock.patch("vanta.ui.ui_session.LiveRoute", return_value=route):
            controller = self.controller(app)
            controller.start()
            controller.stop(announce=False)
        route.stop.assert_called_once()
        self.assertIsNone(app.runner)

    def test_stop_requested_is_not_reported_as_a_failure(self):
        app = fake_app(True)
        route = mock.Mock()
        route.is_alive.return_value = True
        route.drain.return_value = []
        with mock.patch("vanta.ui.ui_session.LiveRoute", return_value=route):
            controller = self.controller(app)
            controller.start()
            controller.stop(announce=False)
        self.assertFalse(any("stopped with code" in text for text, _ in app.texts))


if __name__ == "__main__":
    unittest.main()
