"""The tiny process that applies a staged update after VANTA has closed.

Windows will not let a running ``VANTA.exe`` replace its own file. The app
therefore starts a copy of itself from the temp folder with
``--apply-update``; that copy waits for the parent process to leave, applies
the staged files, and exits. The child is created with no console and no
focus. It never runs anything downloaded: the zip has already been verified
and extracted by `updates.py`.

This module is deliberately free of Tk and of the app's page code.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time

from .input import hidden_kwargs
from .updates import REQUEST_TIMEOUT, UpdateError, apply_pending_update, pending_update, update_dir


def _parent_alive(pid: int) -> bool:
    """True while the parent process still exists; no window or signal."""
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x00100000, False, int(pid))
            if not handle:
                # ERROR_INVALID_PARAMETER means there is no such process.
                # Any other failure (usually access denied) cannot prove the
                # parent left; waiting is safer than applying beside it.
                return kernel32.GetLastError() != 87
            try:
                code = kernel32.WaitForSingleObject(handle, 250)
                # WAIT_OBJECT_0 means it exited. WAIT_TIMEOUT means it is
                # alive. WAIT_FAILED (or an unknown code) is not proof either
                # way, so treat the parent as alive and let the timeout keep
                # the update staged.
                return code != 0x00000000
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def wait_for_parent(pid: int, timeout: float = 60.0) -> bool:
    """Wait until the parent is gone; False means it outlived the timeout."""
    if not pid or pid <= 0:
        return True
    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline:
        if not _parent_alive(pid):
            return True
        time.sleep(0.1)
    return False


def _log(message: str) -> None:
    """The helper's only voice: a line in the data folder, never a console."""
    try:
        folder = update_dir()
        with open(os.path.join(folder, "apply.log"), "a",
                  encoding="utf-8") as handle:
            handle.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                      message))
    except OSError:
        pass


def launch_helper(*, parent_pid: int | None = None,
                  relaunch: bool = False) -> bool:
    """Start the hidden copy that will apply a staged update.

    In a frozen build the helper is copied out of the install folder first:
    otherwise it would hold the same `VANTA.exe` lock the parent is holding.
    A source checkout runs the current interpreter, so no copy is needed.
    """
    if pending_update() is None:
        return False
    pid = int(parent_pid if parent_pid is not None else os.getpid())
    if getattr(sys, "frozen", False):
        helper = os.path.join(tempfile.gettempdir(),
                              "VANTA-update-%d.exe" % os.getpid())
        try:
            shutil.copy2(sys.executable, helper)
        except OSError as exc:
            _log("could not copy the update helper: %s" % exc)
            return False
        command = [helper, "--apply-update", "--parent-pid", str(pid)]
    else:
        command = [sys.executable, "-m", "vanta", "--apply-update",
                   "--parent-pid", str(pid)]
    if relaunch:
        command.append("--relaunch")
    try:
        # A checkout's helper has to find the package; a frozen copy already
        # carries it. `cwd` is not a window and does not change the parent.
        cwd = (None if getattr(sys, "frozen", False)
               else os.path.dirname(os.path.dirname(os.path.dirname(
                   os.path.abspath(__file__)))))
        subprocess.Popen(command, close_fds=True, cwd=cwd,
                         **hidden_kwargs())
    except OSError as exc:
        _log("could not start the update helper: %s" % exc)
        return False
    return True


def apply_after_parent(parent_pid: int = 0, *, relaunch: bool = False) -> int:
    """The helper entry point: wait, apply once, optionally relaunch."""
    if not wait_for_parent(int(parent_pid), timeout=REQUEST_TIMEOUT * 8):
        _log("parent still running; update left staged")
        return 4
    try:
        from .session_lock import active_session
        if active_session() is not None:
            _log("a live session is still running; update left staged")
            return 4
        from .. import __version__
        result = apply_pending_update(installed=__version__)
    except (UpdateError, OSError) as exc:
        # The data folder or the apply lock can fail too. A windowed helper
        # must leave a line and an exit code, never die on a traceback.
        _log("update failed: %s" % exc)
        return 4
    if result is None:
        _log("no staged update")
        return 0
    _log("applied %s to %s" % (result.version, result.target))
    if relaunch:
        target = result.target
        candidates = [os.path.join(target, "VANTA.exe"),
                      os.path.join(target, "VANTA")]
        exe = next((path for path in candidates if os.path.isfile(path)), "")
        if not exe:
            _log("no executable to relaunch in %s" % target)
            return 4
        try:
            subprocess.Popen([exe], close_fds=True)
        except OSError as exc:
            _log("could not relaunch: %s" % exc)
            return 4
    return 0


__all__ = ["apply_after_parent", "launch_helper", "wait_for_parent"]
