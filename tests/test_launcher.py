"""The stable launcher, its retries, and the startup repair.

All checks use temporary folders and fake `MZ` files. No real app is started
and no user data folder is touched.
"""
from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import launcher, updates
from vanta.core.update_worker import UpdateController


def _pe(path: str, marker: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(b"MZ" + b"\0" * 2048 + marker.encode("ascii"))


def _marker(path: str) -> str:
    with open(path, "rb") as handle:
        return handle.read().rsplit(b"\0", 1)[-1].decode("ascii")


def _install(folder: str, marker: str = "old") -> str:
    target = os.path.join(folder, "install")
    _pe(os.path.join(target, "VANTA.exe"), marker)
    _pe(os.path.join(target, "VANTA-Launcher.exe"), "stable-launcher")
    return target


def _staged(folder: str, target: str, marker: str = "new") -> tuple[str, str]:
    data = os.path.join(folder, "data")
    payload = os.path.join(folder, "payload")
    _pe(os.path.join(payload, "VANTA.exe"), marker)
    _pe(os.path.join(payload, "VANTA-Launcher.exe"), "payload-launcher")
    _pe(os.path.join(payload, "launcher", "VANTA-Launcher.exe"),
        "repair-launcher")
    with open(os.path.join(payload, "LICENSE"), "w", encoding="utf-8") as handle:
        handle.write("mit")
    check = updates.UpdateCheck(current="0.5.12", version="0.5.13",
                                available=True, published="",
                                changelog="", release_url="")
    downloaded = updates.Downloaded(check=check, archive="", root=payload,
                                    sha256="x" * 64, temp_dir=folder)
    updates.stage_update(downloaded, data_dir=data, target=target)
    updates.mark_pending(approved=True, relaunch=True, data_dir=data)
    return data, payload


class RepairTest(unittest.TestCase):
    def test_a_healthy_install_is_not_written(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = os.path.join(folder, "data")
            before = sorted(os.listdir(target))
            result = updates.repair_install(target, data_dir=data)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.action, "healthy")
            self.assertEqual(sorted(os.listdir(target)), before)
            self.assertFalse(os.path.exists(os.path.join(data, "updates")))

    def test_the_old_exe_is_restored_when_the_name_is_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            exe = os.path.join(target, "VANTA.exe")
            os.replace(exe, exe + ".old")
            result = updates.repair_install(
                target, data_dir=os.path.join(folder, "data"))
            self.assertTrue(result.ok, result.error)
            self.assertEqual(_marker(exe), "old")
            self.assertIn("restored VANTA.exe.old", result.action)

    def test_the_pending_payload_repairs_a_missing_exe_and_launcher(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            os.remove(os.path.join(target, "VANTA.exe"))
            os.remove(os.path.join(target, "VANTA-Launcher.exe"))
            result = updates.repair_install(target, data_dir=data)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "new")
            self.assertEqual(
                _marker(os.path.join(target, "VANTA-Launcher.exe")),
                "repair-launcher")
            self.assertIsNone(updates.pending_update(data))

    def test_a_corrupt_payload_falls_back_to_the_old_exe(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            pending = os.path.join(data, "updates", "pending", "payload")
            _pe(os.path.join(pending, "VANTA.exe"), "corrupt")
            exe = os.path.join(target, "VANTA.exe")
            os.replace(exe, exe + ".old")
            result = updates.repair_install(target, data_dir=data)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(_marker(exe), "old")
            self.assertIn("restored VANTA.exe.old", result.action)

    def test_a_busy_name_is_retried(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            exe = os.path.join(target, "VANTA.exe")
            os.replace(exe, exe + ".old")
            real = os.replace
            calls = {"n": 0}

            def busy(source, destination, *args, **kwargs):
                if str(destination) == exe:
                    calls["n"] += 1
                    if calls["n"] < 3:
                        raise PermissionError(13, "the file is busy")
                return real(source, destination, *args, **kwargs)

            with mock.patch("vanta.core.updates.os.replace", side_effect=busy), \
                    mock.patch("vanta.core.updates.time.sleep"):
                result = updates.repair_install(
                    target, data_dir=os.path.join(folder, "data"))
            self.assertTrue(result.ok, result.error)
            self.assertGreaterEqual(calls["n"], 3)
            self.assertEqual(_marker(exe), "old")

    def test_a_missing_launcher_is_restored_from_the_repair_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            os.remove(os.path.join(target, "VANTA-Launcher.exe"))
            _pe(os.path.join(target, "launcher", "VANTA-Launcher.exe"),
                "repair-launcher")
            result = updates.repair_install(
                target, data_dir=os.path.join(folder, "data"))
            self.assertTrue(result.ok, result.error)
            self.assertIn("restored VANTA-Launcher.exe", result.action)
            self.assertEqual(
                _marker(os.path.join(target, "VANTA-Launcher.exe")),
                "repair-launcher")

    def test_a_missing_launcher_is_restored_from_the_pending_payload(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            os.remove(os.path.join(target, "VANTA-Launcher.exe"))
            result = updates.repair_install(target, data_dir=data)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(
                _marker(os.path.join(target, "VANTA-Launcher.exe")),
                "repair-launcher")

    def test_a_stale_pending_is_discarded_and_never_downgrades(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder, "newer")
            data, _payload = _staged(folder, target)
            # The marker, not the staged manifest, is the installed truth.
            updates.mark_installed("0.6.0", data_dir=data)
            os.remove(os.path.join(target, "VANTA.exe"))
            result = updates.repair_install(target, data_dir=data)
            self.assertFalse(result.ok)
            self.assertFalse(os.path.exists(os.path.join(target, "VANTA.exe")))
            self.assertIsNone(updates.pending_update(data))


class ExtractTest(unittest.TestCase):
    def test_the_root_launcher_is_never_replaced_but_the_copy_moves(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder, "old-app")
            _pe(os.path.join(target, "VANTA-Launcher.exe"), "stable-launcher")
            payload = os.path.join(folder, "payload")
            _pe(os.path.join(payload, "VANTA.exe"), "new-app")
            _pe(os.path.join(payload, "VANTA-Launcher.exe"), "new-launcher")
            _pe(os.path.join(payload, "launcher", "VANTA-Launcher.exe"),
                "new-repair")
            updates.apply_extracted(payload, target, data_dir="")
            self.assertEqual(
                _marker(os.path.join(target, "VANTA-Launcher.exe")),
                "stable-launcher")
            self.assertEqual(
                _marker(os.path.join(target, "launcher", "VANTA-Launcher.exe")),
                "new-repair")

    def test_swap_in_place_skips_the_root_launcher(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            payload = os.path.join(folder, "payload")
            _pe(os.path.join(payload, "VANTA.exe"), "new-app")
            _pe(os.path.join(payload, "VANTA-Launcher.exe"), "new-launcher")
            result = updates.swap_in_place(
                payload, target, data_dir=os.path.join(folder, "data"))
            self.assertTrue(result.ok, result.error)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")),
                             "new-app")
            self.assertEqual(
                _marker(os.path.join(target, "VANTA-Launcher.exe")),
                "stable-launcher")


def _run_gui_module():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "run_gui.py")
    spec = importlib.util.spec_from_file_location("vanta_run_gui_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.gui = _run_gui_module()

    def test_the_frozen_entry_repairs_before_the_window(self):
        with mock.patch.object(self.gui.sys, "frozen", True, create=True), \
                mock.patch("vanta.core.updates.repair_install") as repair:
            self.gui._repair_update()
        repair.assert_called_once_with()

    def test_a_normal_start_hands_off_to_the_launcher(self):
        env = dict(os.environ)
        env.pop("VANTA_LAUNCHED", None)
        with mock.patch.dict(self.gui.os.environ, env, clear=True), \
                mock.patch.object(self.gui.sys, "frozen", True, create=True), \
                mock.patch("vanta.core.launcher.launcher_exe",
                           return_value="VANTA-Launcher.exe"), \
                mock.patch("vanta.core.updates.exe_looks_valid",
                           return_value=True), \
                mock.patch.object(self.gui.subprocess, "Popen") as popen:
            self.assertTrue(self.gui._hand_to_launcher(["--background"]))
        self.assertEqual(popen.call_args.args[0],
                         ["VANTA-Launcher.exe", "--background"])

    def test_release_checks_and_the_helper_do_not_hand_off(self):
        env = dict(os.environ)
        env.pop("VANTA_LAUNCHED", None)
        with mock.patch.dict(self.gui.os.environ, env, clear=True), \
                mock.patch.object(self.gui.sys, "frozen", True, create=True), \
                mock.patch.object(self.gui.subprocess, "Popen") as popen:
            for flag in ("--version", "--selftest", "--live-run",
                         "--apply-update"):
                self.assertFalse(self.gui._hand_to_launcher([flag]))
        popen.assert_not_called()

    def test_a_managed_child_does_not_hand_off_again(self):
        with mock.patch.dict(self.gui.os.environ,
                             {"VANTA_LAUNCHED": "1"}, clear=True), \
                mock.patch.object(self.gui.sys, "frozen", True, create=True), \
                mock.patch.object(self.gui.subprocess, "Popen") as popen:
            self.assertFalse(self.gui._hand_to_launcher([]))
        popen.assert_not_called()


class LauncherTest(unittest.TestCase):
    def test_launch_waits_and_marks_the_child(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            process = mock.Mock()
            process.wait.return_value = 7
            with mock.patch.object(launcher.subprocess, "Popen",
                                   return_value=process) as popen:
                code = launcher.launch(target, ["--flag"])
            self.assertEqual(code, 7)
            command = popen.call_args.args[0]
            self.assertEqual(command, [os.path.join(target, "VANTA.exe"),
                                       "--flag"])
            self.assertEqual(popen.call_args.kwargs["env"][updates.LAUNCHED_ENV],
                             "1")
            self.assertEqual(popen.call_args.kwargs["env"]
                             ["PYINSTALLER_RESET_ENVIRONMENT"], "1")

    def test_apply_after_exit_installs_the_pending_version(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertTrue(outcome.applied, outcome.error)
            self.assertTrue(outcome.relaunch)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "new")
            self.assertEqual(
                _marker(os.path.join(target, "VANTA-Launcher.exe")),
                "stable-launcher")
            self.assertEqual(
                _marker(os.path.join(target, "launcher", "VANTA-Launcher.exe")),
                "repair-launcher")
            self.assertIsNone(updates.pending_update(data))
            self.assertTrue(os.path.exists(
                os.path.join(target, "VANTA.exe.old")))
            self.assertIsNotNone(updates.trial_update(data))

    def test_apply_after_exit_ignores_an_unapproved_update(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            updates.mark_pending(approved=False, data_dir=data)
            outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertFalse(outcome.applied)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "old")
            self.assertIsNotNone(updates.pending_update(data))

    def test_a_busy_apply_is_retried_before_it_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            real = launcher.apply_pending_update
            calls = {"n": 0}

            def flaky(*args, **kwargs):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise updates.UpdateBlocked("a session is closing")
                return real(*args, **kwargs)

            with mock.patch.object(launcher, "apply_pending_update",
                                   side_effect=flaky), \
                    mock.patch.object(launcher.time, "sleep"):
                outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertTrue(outcome.applied, outcome.error)
            self.assertEqual(calls["n"], 2)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "new")

    def test_a_failed_apply_restores_the_previous_exe(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            with mock.patch.object(launcher, "apply_pending_update",
                                   side_effect=updates.UpdateError("locked")), \
                    mock.patch.object(launcher.time, "sleep"):
                outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertFalse(outcome.applied)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "old")
            self.assertIsNotNone(updates.pending_update(data))

    def test_run_repairs_then_waits_for_the_app(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            repair = updates.RepairResult(True, target,
                                          os.path.join(target, "VANTA.exe"),
                                          "healthy")
            with mock.patch.object(launcher, "repair_install",
                                   return_value=repair) as fixed, \
                    mock.patch.object(launcher, "launch",
                                      side_effect=[0, 0]) as start, \
                    mock.patch.object(
                        launcher, "apply_after_exit",
                        side_effect=[launcher.ApplyOutcome(
                            True, "0.5.13", True), launcher.ApplyOutcome(False)]):
                code = launcher.run(target, data_dir=os.path.join(folder, "d"))
            self.assertEqual(code, 0)
            fixed.assert_called_once()
            self.assertEqual(start.call_count, 2)

    def test_a_stale_pending_is_never_applied(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            updates.mark_installed("0.6.0", data_dir=data)
            outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertFalse(outcome.applied)
            self.assertIn("not newer", outcome.error)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "old")
            self.assertIsNone(updates.pending_update(data))

    def test_a_failed_backup_stops_the_apply(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            with mock.patch.object(launcher, "_backup_exe", return_value=""):
                outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertFalse(outcome.applied)
            self.assertIn("back up", outcome.error)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "old")
            self.assertIsNotNone(updates.pending_update(data))

    def test_a_missing_apply_result_restores_the_exe(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            with mock.patch.object(launcher, "apply_pending_update",
                                   return_value=None), \
                    mock.patch.object(launcher.time, "sleep"):
                outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertFalse(outcome.applied)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "old")
            self.assertFalse(os.path.exists(
                os.path.join(target, "VANTA.exe.old")))

    def test_repair_restores_the_old_exe_over_a_stale_pending(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            updates.mark_installed("0.6.0", data_dir=data)
            exe = os.path.join(target, "VANTA.exe")
            os.replace(exe, exe + ".old")
            result = updates.repair_install(target, data_dir=data)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(_marker(exe), "old")
            self.assertIsNone(updates.pending_update(data))

    def test_the_worker_defers_to_the_launcher_when_it_owns_the_app(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data, _payload = _staged(folder, target)
            with mock.patch.object(updates, "launched_by_launcher",
                                   return_value=True):
                controller = UpdateController(current="0.5.12",
                                              repo="owner/repo",
                                              data_dir=data)
                result = controller.apply_staged(relaunch=True)
            self.assertTrue(result.ok, result.error)
            self.assertTrue(result.deferred)
            self.assertEqual(result.helper, "launcher")
            manifest = updates.pending_update(data)
            self.assertTrue(manifest["approved"])
            self.assertTrue(manifest["relaunch"])


class LockTest(unittest.TestCase):
    """One launcher owns one install; a second start does not open a window."""

    def test_a_second_launcher_does_not_take_the_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            data = os.path.join(folder, "data")
            first = launcher.acquire_launcher_lock(data)
            self.assertTrue(first)
            try:
                self.assertIsNone(launcher.acquire_launcher_lock(data))
            finally:
                launcher.release_launcher_lock(first)
            self.assertFalse(os.path.exists(first))
            again = launcher.acquire_launcher_lock(data)
            self.assertTrue(again)
            launcher.release_launcher_lock(again)

    def test_a_lock_left_by_a_dead_launcher_is_taken_over(self):
        with tempfile.TemporaryDirectory() as folder:
            data = os.path.join(folder, "data")
            lock = os.path.join(updates.update_dir(data), launcher.LOCK_NAME)
            with open(lock, "w", encoding="ascii") as handle:
                handle.write("999999")
            with mock.patch.object(launcher, "_pid_alive", return_value=False):
                taken = launcher.acquire_launcher_lock(data)
            self.assertTrue(taken)
            launcher.release_launcher_lock(taken)

    def test_run_does_not_start_a_second_window(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            with mock.patch.object(launcher, "acquire_launcher_lock",
                                   return_value=None), \
                    mock.patch.object(launcher, "launch") as start:
                code = launcher.run(target,
                                    data_dir=os.path.join(folder, "data"))
            self.assertEqual(code, 0)
            start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
