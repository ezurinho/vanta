"""The helper that applies a staged update after the app leaves."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from vanta.core import update_handoff, updates


def staged(data_dir: str, target: str, *, payload: dict[str, str] | None = None,
           version: str = "0.5.11", current: str = "0.5.0") -> dict:
    folder = os.path.join(data_dir, "source")
    os.makedirs(folder, exist_ok=True)
    for name, text in (payload or {"VANTA.exe": "new"}).items():
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path) or folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    check = updates.UpdateCheck(current=current, version=version,
                                available=True, published="", changelog="",
                                release_url="")
    downloaded = updates.Downloaded(check=check, archive="", root=folder,
                                    sha256="x" * 64, temp_dir=folder)
    return updates.stage_update(downloaded, data_dir=data_dir, target=target)


class LaunchTest(unittest.TestCase):
    def test_no_staged_update_is_a_sentence(self):
        with tempfile.TemporaryDirectory() as data:
            result = update_handoff.launch_helper_result(data_dir=data)
        self.assertFalse(result.ok)
        self.assertIn("no staged update", result.error)

    def test_a_frozen_copy_carries_the_runtime_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            app = os.path.join(folder, "VANTA.exe")
            with open(app, "w", encoding="utf-8") as handle:
                handle.write("stub")
            internal = os.path.join(folder, "_internal")
            os.makedirs(internal)
            with open(os.path.join(internal, "python313.dll"), "w",
                      encoding="utf-8") as handle:
                handle.write("runtime")
            with mock.patch.object(update_handoff.sys, "frozen", True,
                                   create=True), \
                    mock.patch.object(update_handoff.sys, "executable", app), \
                    mock.patch.object(update_handoff.subprocess, "Popen"):
                helper = update_handoff._copy_helper(os.path.join(folder,
                                                                  "helper"))
            self.assertTrue(os.path.isfile(helper))
            self.assertTrue(os.path.isfile(
                os.path.join(os.path.dirname(helper), "_internal",
                             "python313.dll")))

    def test_a_launch_error_names_the_windows_code(self):
        with tempfile.TemporaryDirectory() as data, \
                mock.patch.object(update_handoff, "pending_update",
                                  return_value={"version": "0.5.11"}), \
                mock.patch.object(update_handoff.subprocess, "Popen",
                                  side_effect=OSError(5, "Access is denied")), \
                mock.patch.object(update_handoff, "_log") as log:
            result = update_handoff.launch_helper_result(parent_pid=0,
                                                         data_dir=data)
        self.assertFalse(result.ok)
        self.assertIn("could not start the update helper", result.error)
        self.assertIn("errno=5", result.error)
        self.assertTrue(any("errno=5" in call.args[0]
                            for call in log.call_args_list))

    def test_a_helper_that_dies_at_once_is_reported(self):
        with tempfile.TemporaryDirectory() as data, \
                mock.patch.object(update_handoff, "pending_update",
                                  return_value={"version": "0.5.11"}), \
                mock.patch.object(update_handoff.subprocess, "Popen") as run, \
                mock.patch.object(update_handoff, "_log"):
            dead = mock.Mock()
            dead.poll.return_value = 1
            dead.returncode = 1
            run.return_value = dead
            result = update_handoff.launch_helper_result(parent_pid=0,
                                                         data_dir=data)
        self.assertFalse(result.ok)
        self.assertIn("exit code 1", result.error)

    def test_the_plain_launch_is_tried_when_the_quiet_one_fails(self):
        calls = []

        def spawn(_command, hidden):
            calls.append(hidden)
            if hidden:
                raise OSError("no")
            process = mock.Mock()
            process.poll.return_value = None
            return process

        with tempfile.TemporaryDirectory() as data, \
                mock.patch.object(update_handoff, "pending_update",
                                  return_value={"version": "0.5.11"}), \
                mock.patch.object(update_handoff, "_spawn", side_effect=spawn), \
                mock.patch.object(update_handoff, "_log"):
            result = update_handoff.launch_helper_result(parent_pid=0,
                                                         data_dir=data)
        self.assertTrue(result.ok)
        self.assertEqual(calls, [True, False])


class ApplyTest(unittest.TestCase):
    def install(self, folder: str) -> str:
        target = os.path.join(folder, "install")
        os.makedirs(target)
        with open(os.path.join(target, "VANTA.exe"), "w",
                  encoding="utf-8") as handle:
            handle.write("old")
        with open(os.path.join(target, "settings.json"), "w",
                  encoding="utf-8") as handle:
            handle.write("keep")
        return target

    def test_a_payload_without_the_program_is_refused_and_stays_staged(self):
        with tempfile.TemporaryDirectory() as folder:
            data = os.path.join(folder, "data")
            target = self.install(folder)
            staged(data, target, payload={"README.md": "source only"})
            with self.assertRaises(updates.UpdateError) as caught:
                updates.apply_pending_update(data_dir=data, target=target,
                                             installed="0.5.0")
            self.assertIn("no VANTA.exe", str(caught.exception))
            self.assertIsNotNone(updates.pending_update(data))

    def test_apply_replaces_the_program_and_keeps_user_files(self):
        with tempfile.TemporaryDirectory() as folder:
            data = os.path.join(folder, "data")
            target = self.install(folder)
            staged(data, target)
            result = updates.apply_pending_update(data_dir=data, target=target,
                                                  installed="0.5.0")
            self.assertIsNotNone(result)
            self.assertEqual(result.version, "0.5.11")
            with open(os.path.join(target, "VANTA.exe"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "new")
            with open(os.path.join(target, "settings.json"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "keep")
            self.assertIsNone(updates.pending_update(data))

    def test_apply_after_parent_logs_a_failure_and_leaves_the_stage(self):
        with tempfile.TemporaryDirectory() as folder:
            data = os.path.join(folder, "data")
            target = self.install(folder)
            staged(data, target)
            with mock.patch.object(update_handoff, "wait_for_parent",
                                   return_value=True), \
                    mock.patch("vanta.core.session_lock.active_session",
                               return_value=None), \
                    mock.patch.object(update_handoff, "apply_pending_update",
                                      side_effect=OSError(32, "in use")):
                self.assertEqual(
                    update_handoff.apply_after_parent(0, data_dir=data), 4)
            self.assertIsNotNone(updates.pending_update(data))
            with open(os.path.join(data, "updates", "apply.log"),
                      encoding="utf-8") as handle:
                text = handle.read()
            self.assertIn("errno=32", text)

    def test_the_cli_help_is_the_helper_entry_point(self):
        # The helper runs `-m vanta --apply-update`; the flag must dispatch
        # before any Tk import and be accepted by the GUI parser.
        from vanta import gui
        with mock.patch("vanta.core.update_handoff.apply_after_parent",
                        return_value=7) as apply, \
                mock.patch.dict(sys.modules, {"vanta.ui.app": mock.Mock()}):
            self.assertEqual(gui.main(["--apply-update", "--parent-pid", "0"]), 7)
        apply.assert_called_once()
        self.assertEqual(apply.call_args.args[0], 0)


class ControllerTest(unittest.TestCase):
    def test_a_failed_handoff_is_visible_in_the_state(self):
        from vanta.core.update_worker import UpdateController
        with tempfile.TemporaryDirectory() as data:
            controller = UpdateController(current="0.5.0", repo="owner/repo",
                                          data_dir=data)
            with mock.patch.object(update_handoff, "launch_helper_result",
                                   return_value=update_handoff.Handoff(
                                       False, error="no helper")):
                result = controller.apply_staged(relaunch=True)
        self.assertFalse(result.ok)
        self.assertEqual(controller.state.phase, "error")
        self.assertEqual(controller.state.error, "no helper")


class RealHandoffTest(unittest.TestCase):
    """A real source-mode helper process, no network and no downloaded exe."""

    def test_the_helper_process_applies_a_staged_file(self):
        with tempfile.TemporaryDirectory() as folder:
            local = os.path.join(folder, "local")
            os.makedirs(local)
            data = os.path.join(local, "Vanta")
            target = os.path.join(folder, "install")
            os.makedirs(target)
            with open(os.path.join(target, "VANTA.exe"), "w",
                      encoding="utf-8") as handle:
                handle.write("old")
            # Newer than any checkout, or the helper is right to refuse it
            # as a downgrade before it touches the install. A fixed number
            # here broke every release that reached it.
            new_version = "9.9.9"
            staged(data, target, version=new_version)
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            env = dict(os.environ, LOCALAPPDATA=local)
            done = subprocess.run(
                [sys.executable, "-m", "vanta", "--apply-update",
                 "--parent-pid", "0"], cwd=root, env=env, timeout=30,
                capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.assertEqual(done.returncode, 0, done.stderr)
            with open(os.path.join(target, "VANTA.exe"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "new")
            with open(os.path.join(data, "updates", "apply.log"),
                      encoding="utf-8") as handle:
                self.assertIn("applied %s" % new_version, handle.read())


if __name__ == "__main__":
    unittest.main()
