"""The in-place fallback for an install whose helper cannot start.

Windows allows the running image to be renamed inside its volume, so a
one-file app can put the new exe beside it without a second process. These
checks use fake executables; none of them starts one.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from vanta.core import update_handoff, updates
from vanta.core.update_worker import UpdateController


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _install(folder: str, text: str = "old") -> str:
    target = os.path.join(folder, "install")
    _write(os.path.join(target, "VANTA.exe"), text)
    _write(os.path.join(target, "settings.json"), "keep")
    return target


def _payload(folder: str, text: str = "new") -> str:
    payload = os.path.join(folder, "payload")
    _write(os.path.join(payload, "VANTA.exe"), text)
    _write(os.path.join(payload, "LICENSE"), "mit")
    return payload


def _staged(folder: str, target: str) -> str:
    """A real pending manifest, built with the same staging code."""
    data = os.path.join(folder, "data")
    payload = _payload(folder)
    check = updates.UpdateCheck(current="0.5.12", version="0.5.13",
                                available=True, published="",
                                changelog="", release_url="")
    downloaded = updates.Downloaded(check=check, archive="", root=payload,
                                    sha256="x" * 64, temp_dir=folder)
    updates.stage_update(downloaded, data_dir=data, target=target)
    return data


class SwapTest(unittest.TestCase):
    def test_a_swap_replaces_the_exe_and_keeps_user_files(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            payload = _payload(folder)
            data = os.path.join(folder, "data")
            result = updates.swap_in_place(payload, target, data_dir=data)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.exe, os.path.join(target, "VANTA.exe"))
            with open(result.exe, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "new")
            with open(result.exe + ".old", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "old")
            with open(os.path.join(target, "settings.json"),
                      encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "keep")
            with open(os.path.join(target, "LICENSE"),
                      encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "mit")

    def test_cleanup_drops_the_old_exe_after_a_good_swap(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            payload = _payload(folder)
            data = os.path.join(folder, "data")
            self.assertTrue(updates.swap_in_place(
                payload, target, data_dir=data).ok)
            actions = updates.cleanup_swap(target, data_dir=data)
            self.assertFalse(os.path.exists(os.path.join(target,
                                                         "VANTA.exe.old")))
            self.assertIn("removed VANTA.exe.old", " ".join(actions))

    def test_cleanup_restores_the_old_exe_when_the_new_name_is_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            exe = os.path.join(target, "VANTA.exe")
            os.replace(exe, exe + ".old")
            actions = updates.cleanup_swap(target,
                                           data_dir=os.path.join(folder, "data"))
            self.assertTrue(os.path.isfile(exe))
            with open(exe, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "old")
            self.assertIn("restored VANTA.exe", " ".join(actions))

    def test_a_locked_exe_leaves_the_old_one_runnable(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            payload = _payload(folder)
            real = os.replace

            def blocked(source, destination, *args, **kwargs):
                if str(destination).endswith("VANTA.exe.old"):
                    raise PermissionError(13, "the file is in use")
                return real(source, destination, *args, **kwargs)

            with mock.patch("vanta.core.updates.os.replace",
                            side_effect=blocked):
                result = updates.swap_in_place(
                    payload, target, data_dir=os.path.join(folder, "data"))
            self.assertFalse(result.ok)
            self.assertIn("in use", result.error)
            exe = os.path.join(target, "VANTA.exe")
            with open(exe, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "old")
            self.assertFalse(os.path.exists(exe + ".new"))

    def test_a_failed_swap_keeps_the_pending_update(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            pending = os.path.join(data, "updates", "pending")
            with open(os.path.join(pending, "pending.json"),
                      encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["version"], "0.5.13")
            # The staged payload is valid; only the rename is made to fail.
            real = os.replace

            def blocked(source, destination, *args, **kwargs):
                if str(destination).endswith("VANTA.exe.old"):
                    raise PermissionError(13, "locked")
                return real(source, destination, *args, **kwargs)

            with mock.patch("vanta.core.updates.os.replace",
                            side_effect=blocked):
                result = updates.swap_in_place(
                    os.path.join(pending, "payload"), target, data_dir=data)
            self.assertFalse(result.ok)
            self.assertIsNotNone(updates.pending_update(data))


class ControllerFallbackTest(unittest.TestCase):
    def test_the_helper_is_tried_twice_then_the_app_swaps(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(
                        update_handoff, "launch_helper_result",
                        return_value=update_handoff.Handoff(
                            False, error="no helper")) as launch, \
                    mock.patch.object(
                        updates, "swap_in_place",
                        return_value=updates.SwapResult(True, target,
                                                        os.path.join(
                                                            target,
                                                            "VANTA.exe"))):
                controller = UpdateController(current="0.5.12",
                                              repo="owner/repo",
                                              data_dir=data)
                result = controller.apply_staged(relaunch=True)
            self.assertTrue(result.ok)
            self.assertTrue(result.in_place)
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(controller.state.error, "")

    def test_the_fallback_swaps_real_files_after_two_failed_helpers(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(
                        update_handoff, "launch_helper_result",
                        return_value=update_handoff.Handoff(
                            False, error="no helper")):
                controller = UpdateController(current="0.5.12",
                                              repo="owner/repo",
                                              data_dir=data)
                result = controller.apply_staged(relaunch=True)
            self.assertTrue(result.ok, result.error)
            self.assertTrue(result.in_place)
            with open(os.path.join(target, "VANTA.exe"),
                      encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "new")
            with open(os.path.join(target, "VANTA.exe.old"),
                      encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "old")
            self.assertIsNone(updates.pending_update(data))

    def test_a_working_helper_is_not_replaced_by_a_swap(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(
                        update_handoff, "launch_helper_result",
                        return_value=update_handoff.Handoff(True,
                                                            helper="h")) as launch, \
                    mock.patch.object(updates, "swap_in_place") as swap:
                controller = UpdateController(current="0.5.12",
                                              repo="owner/repo",
                                              data_dir=data)
                result = controller.apply_staged(relaunch=True)
            self.assertTrue(result.ok)
            self.assertFalse(result.in_place)
            self.assertEqual(launch.call_count, 1)
            swap.assert_not_called()

    def test_two_failed_paths_are_named_in_the_state(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(
                        update_handoff, "launch_helper_result",
                        return_value=update_handoff.Handoff(
                            False, error="no helper")), \
                    mock.patch.object(
                        updates, "swap_in_place",
                        return_value=updates.SwapResult(
                            False, target, error="locked exe")):
                controller = UpdateController(current="0.5.12",
                                              repo="owner/repo",
                                              data_dir=data)
                result = controller.apply_staged(relaunch=True)
            self.assertFalse(result.ok)
            self.assertIn("no helper", controller.state.error)
            self.assertIn("locked exe", controller.state.error)
            self.assertEqual(controller.state.phase, "error")
            self.assertIsNotNone(updates.pending_update(data))


class RelaunchTest(unittest.TestCase):
    def test_the_new_exe_starts_without_the_old_pyinstaller_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            with mock.patch.object(update_handoff.subprocess, "Popen") as popen:
                ok = update_handoff.relaunch_in_place(
                    target, data_dir=os.path.join(folder, "data"))
            self.assertTrue(ok)
            command = popen.call_args.args[0]
            self.assertEqual(command, [os.path.join(target, "VANTA.exe")])
            env = popen.call_args.kwargs["env"]
            self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
            flags = popen.call_args.kwargs["creationflags"]
            if os.name == "nt":
                self.assertTrue(flags & 0x00000008)   # DETACHED_PROCESS


if __name__ == "__main__":
    unittest.main()
