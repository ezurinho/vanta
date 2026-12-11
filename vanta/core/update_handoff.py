"""The tiny process that applies a staged update after VANTA has closed.

Windows will not let a running ``VANTA.exe`` replace its own file. The app
therefore starts a copy of itself from the temp folder with
``--apply-update``; that copy waits for the parent process to leave, applies
the staged files, and exits. The child is created with no console and no
focus. It never runs anything downloaded: the zip has already been verified
and extracted by `updates.py`.

A copied executable is only useful when its runtime files travel with it.
A PyInstaller one-file build is one file; a one-folder build needs its
``_internal`` folder beside the copy, so that folder is copied too.

This module is deliberately free of Tk and of the app's page code.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass

from .input import hidden_kwargs
from .updates import (
    REQUEST_TIMEOUT,
    UpdateError,
    apply_pending_update,
    install_root,
    pending_update,
    update_dir,
)

# How long the parent is given to leave before the helper gives up. An update
# waits in the data folder; it is never lost, only left for the next start.
PARENT_TIMEOUT = REQUEST_TIMEOUT * 8
# A helper that dies this soon did not wait for the parent: the copy is not
# runnable (a missing runtime folder or a blocked executable). The launch then
# fails with a sentence instead of leaving the user with a window that closes
# and an app that stays on the old version.
STARTUP_GRACE = 0.4


@dataclass(frozen=True)
class Handoff:
    """The result of asking a helper to apply a staged update."""

    ok: bool
    helper: str = ""
    error: str = ""
    # True when the app replaced its own executable instead of starting a
    # helper. The caller must then start the new exe and close this process.
    in_place: bool = False
    # True when the stable launcher owns the apply: this process only has to
    # close, and the launcher swaps the files and starts the new version.
    deferred: bool = False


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


def wait_for_parent(pid: int, timeout: float = PARENT_TIMEOUT) -> bool:
    """Wait until the parent is gone; False means it outlived the timeout."""
    if not pid or pid <= 0:
        return True
    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline:
        if not _parent_alive(pid):
            return True
        time.sleep(0.1)
    return False


def _log(message: str, data_dir: str | None = None) -> None:
    """The helper's only voice: a line in the data folder, never a console."""
    try:
        folder = update_dir(data_dir)
        with open(os.path.join(folder, "apply.log"), "a",
                  encoding="utf-8") as handle:
            handle.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                      message))
    except OSError:
        pass


def _error_text(exc: BaseException) -> str:
    """Every field a Windows process error carries, for the log and the UI."""
    parts = [type(exc).__name__, str(exc)]
    winerror = getattr(exc, "winerror", None)
    if winerror is not None:
        parts.append("winerror=%s" % winerror)
    errno = getattr(exc, "errno", None)
    if errno is not None:
        parts.append("errno=%s" % errno)
    return " | ".join(part for part in parts if part)


def _forget_old_helpers() -> None:
    """Remove copies from launches whose process is gone (about 90 MB each)."""
    base = tempfile.gettempdir()
    try:
        names = os.listdir(base)
    except OSError:
        return
    for name in names:
        if not name.startswith("VANTA-update-"):
            continue
        tail = name[len("VANTA-update-"):]
        if tail.lower().endswith(".exe"):
            # Older builds copied the executable itself, not a folder.
            tail = tail[:-4]
        try:
            pid = int(tail)
        except ValueError:
            continue
        if pid == os.getpid() or _parent_alive(pid):
            continue
        path = os.path.join(base, name)
        try:
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                os.remove(path)
        except OSError:
            pass


def _helper_folders(data_dir: str | None = None) -> list[str]:
    """Where a copy can run: the temp folder first, then the data folder."""
    return [os.path.join(tempfile.gettempdir(), "VANTA-update-%d" % os.getpid()),
            os.path.join(update_dir(data_dir), "helper")]


def _copy_helper(folder: str) -> str:
    """Copy this executable (and a one-folder runtime) out of the install."""
    os.makedirs(folder, exist_ok=True)
    helper = os.path.join(folder, "VANTA.exe")
    shutil.copy2(sys.executable, helper)
    beside = os.path.join(os.path.dirname(os.path.abspath(sys.executable)),
                          "_internal")
    if os.path.isdir(beside):
        target = os.path.join(folder, "_internal")
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(beside, target)
    return helper


def _command(helper: str, pid: int, relaunch: bool) -> list[str]:
    # A checkout has no frozen entry point: the interpreter needs `-m vanta`
    # before the flag, or Python exits at once with "unknown option".
    if getattr(sys, "frozen", False):
        command = [helper, "--apply-update", "--parent-pid", str(pid)]
    else:
        command = [sys.executable, "-m", "vanta", "--apply-update",
                   "--parent-pid", str(pid)]
    if relaunch:
        command.append("--relaunch")
    return command


def _spawn(command: list[str], hidden: bool) -> subprocess.Popen:
    kwargs = hidden_kwargs() if hidden else {}
    cwd = None
    if not getattr(sys, "frozen", False):
        # A checkout's helper has to find the package; a frozen copy already
        # carries it. `cwd` is not a window and does not change the parent.
        cwd = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
    return subprocess.Popen(command, close_fds=True, cwd=cwd,
                            **kwargs)


def launch_helper_result(*, parent_pid: int | None = None,
                         relaunch: bool = False,
                         data_dir: str | None = None,
                         grace: float = STARTUP_GRACE) -> Handoff:
    """Start the hidden copy that will apply a staged update.

    Two launch shapes are tried: the quiet one (no console, no focus) and a
    plain one if that call fails. Each failure is written with its type and
    Windows error code. A helper that stops immediately is reported too: a
    window that closes over an app that never changed is the failure this
    function exists to prevent.
    """
    if pending_update(data_dir) is None:
        return Handoff(False, error="there is no staged update to apply")
    pid = int(parent_pid if parent_pid is not None else os.getpid())
    if getattr(sys, "frozen", False):
        _forget_old_helpers()
        folders: list[str | None] = list(_helper_folders(data_dir))
    else:
        folders = [None]
    last = ""
    for folder in folders:
        if folder is None:
            helper = sys.executable
        else:
            try:
                helper = _copy_helper(folder)
            except OSError as exc:
                _log("could not copy the update helper to %s: %s"
                     % (folder, _error_text(exc)), data_dir)
                continue
        command = _command(helper, pid, relaunch)
        for hidden in (True, False):
            try:
                process = _spawn(command, hidden)
            except OSError as exc:
                last = _error_text(exc)
                _log("could not start the update helper%s: %s"
                     % ("" if hidden else " without hidden flags", last),
                     data_dir)
                continue
            if grace > 0 and isinstance(process.poll(), int) and process.poll():
                last = "the update helper stopped at once (exit code %s)" \
                    % process.returncode
                _log(last + "; helper=%s" % helper, data_dir)
                continue
            return Handoff(True, helper=helper)
    return Handoff(False, error="could not start the update helper: %s" % last)


def launch_helper(*, parent_pid: int | None = None,
                  relaunch: bool = False,
                  data_dir: str | None = None) -> bool:
    """Boolean form kept for existing callers; the detail is in apply.log."""
    return launch_helper_result(parent_pid=parent_pid, relaunch=relaunch,
                                data_dir=data_dir).ok


def relaunch_in_place(target: str | None = None, *,
                      data_dir: str | None = None) -> bool:
    """Start the exe that was just written beside the old one.

    A new PyInstaller one-file process must not inherit the current `_MEI`
    folder, or it can reuse files that the old process is about to delete.
    `DETACHED_PROCESS` starts it without a console; a windowed build creates
    its own window and no console at all.
    """
    folder = os.path.abspath(target or install_root())
    candidates = [os.path.join(folder, "VANTA.exe"),
                  os.path.join(folder, "VANTA")]
    exe = next((path for path in candidates if os.path.isfile(path)), "")
    if not exe:
        _log("no executable to relaunch in %s" % folder, data_dir)
        return False
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    hidden = hidden_kwargs()
    flags = hidden.pop("creationflags", 0)
    if os.name == "nt":
        # DETACHED is what survives this process; SW_HIDE still keeps the
        # console of a console build off the desktop.
        flags |= (getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                  | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200))
    try:
        subprocess.Popen([exe], cwd=folder, env=env, close_fds=True,
                         creationflags=flags, **hidden)
    except OSError as exc:
        _log("could not relaunch the new exe: %s" % _error_text(exc),
             data_dir)
        return False
    _log("relaunched %s" % exe, data_dir)
    return True


def apply_after_parent(parent_pid: int = 0, *, relaunch: bool = False,
                       data_dir: str | None = None) -> int:
    """The helper entry point: wait, apply once, optionally relaunch."""
    if not wait_for_parent(int(parent_pid), timeout=PARENT_TIMEOUT):
        _log("parent still running; update left staged", data_dir)
        return 4
    try:
        from .session_lock import active_session
        if active_session(data_dir) is not None:
            _log("a live session is still running; update left staged",
                 data_dir)
            return 4
        from .. import __version__
        result = apply_pending_update(installed=__version__, data_dir=data_dir)
    except (UpdateError, OSError) as exc:
        # The data folder or the apply lock can fail too. A windowed helper
        # must leave a line and an exit code, never die on a traceback.
        _log("update failed: %s" % _error_text(exc), data_dir)
        return 4
    if result is None:
        _log("no staged update", data_dir)
        return 0
    _log("applied %s to %s" % (result.version, result.target), data_dir)
    if relaunch and not relaunch_in_place(result.target, data_dir=data_dir):
        return 4
    return 0


__all__ = [
    "Handoff",
    "PARENT_TIMEOUT",
    "apply_after_parent",
    "launch_helper",
    "launch_helper_result",
    "relaunch_in_place",
    "wait_for_parent",
]
