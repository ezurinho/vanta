"""The stable entry point that owns every update swap.

`VANTA-Launcher.exe` is never replaced by an update. It starts `VANTA.exe`,
waits for it to close, and only then applies a staged update. With the app
gone, the files are not locked, so the swap has no window where the install
has no executable. A failed apply restores the previous exe and keeps the
staged files for a later start.

The launcher is also the first repair step: if the app or the launcher copy
is missing after a crash, the next start fixes it from the verified staged
payload before it opens anything. No Tk and no window live here.

One launcher owns one install at a time. A second start exits without a
window, because two app windows would drive the same emulator and race the
same update swap.
"""
from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass

from .updates import (
    LAUNCHED_ENV,
    LAUNCHER_NAME,
    RepairResult,
    UpdateBlocked,
    UpdateError,
    _retry_io,
    apply_pending_update,
    clear_pending,
    clear_trial,
    compare_versions,
    exe_looks_valid,
    install_root,
    installed_version,
    log_update,
    mark_trial,
    pending_update,
    repair_install,
    sha256_file,
    trial_update,
    update_dir,
)

APP_NAME = "VANTA.exe"
RETRY_DELAYS = (0.2, 0.5, 1.0)
LOCK_NAME = "launcher.lock"
# A new version that closes cleanly or stays open this long has passed its
# first start. A quick non-zero exit puts the previous exe back.
TRIAL_SECONDS = 20.0


def _hidden_kwargs() -> dict:
    """The launcher's own hidden flags, without importing the app's input."""
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": info}


class LauncherError(Exception):
    """The launcher has a sentence for the log, not a traceback."""


@dataclass(frozen=True)
class ApplyOutcome:
    applied: bool
    version: str = ""
    relaunch: bool = False
    error: str = ""


def _lock_owner(path: str) -> int:
    """The pid written in a lock file, or 0 when it cannot be read."""
    try:
        with open(path, "r", encoding="ascii") as handle:
            return int(handle.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def _pid_alive(pid: int) -> bool:
    """True while another process owns this pid.

    `psutil` is a declared dependency; if it is missing, the lock is treated
    as live rather than risk a second window on the same install.
    """
    if pid <= 0:
        return False
    try:
        import psutil
    except ImportError:
        return True
    try:
        return bool(psutil.pid_exists(pid))
    except Exception:
        return True


def acquire_launcher_lock(data_dir: str | None = None) -> str | None:
    """Take the one-launcher lock, or None when another launcher is live.

    A pid file is enough: the launcher holds it for the whole app session, a
    file left by a crashed process is taken over, and a file that cannot be
    written at all returns `""` so a locked folder never stops the app from
    starting.
    """
    try:
        folder = update_dir(data_dir)
    except OSError as exc:
        log_update("could not take the launcher lock: %s" % exc, data_dir)
        return ""
    path = os.path.join(folder, LOCK_NAME)
    for _attempt in range(2):
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            owner = _lock_owner(path)
            if owner and _pid_alive(owner):
                return None
            try:
                os.remove(path)
            except OSError:
                return None
            continue
        except OSError as exc:
            log_update("could not take the launcher lock: %s" % exc, data_dir)
            return ""
        try:
            os.write(handle, str(os.getpid()).encode("ascii"))
        finally:
            os.close(handle)
        return path
    return None


def release_launcher_lock(path: str | None) -> None:
    """Drop the lock this launcher took; `""` and None are no-ops."""
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


def app_exe(root: str | None = None) -> str:
    return os.path.join(os.path.abspath(root or install_root()), APP_NAME)


def launcher_exe(root: str | None = None) -> str:
    return os.path.join(os.path.abspath(root or install_root()), LAUNCHER_NAME)


def child_env() -> dict:
    env = dict(os.environ)
    env[LAUNCHED_ENV] = "1"
    # A new one-file process must not reuse the launcher's `_MEI` folder.
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def launch(root: str | None = None, argv: list[str] | None = None,
           *, wait: bool = True, environment: dict | None = None):
    """Start the app without a console and, by default, wait for it."""
    folder = os.path.abspath(root or install_root())
    exe = app_exe(folder)
    if not exe_looks_valid(exe):
        raise LauncherError("there is no usable %s in %s" % (APP_NAME, folder))
    try:
        process = subprocess.Popen(
            [exe] + list(argv or []), cwd=folder,
            env=dict(environment or child_env()), close_fds=True,
            **_hidden_kwargs())
    except OSError as exc:
        raise LauncherError("could not start %s: %s" % (APP_NAME, exc)) from exc
    if not wait:
        return process
    return process.wait()


def _backup_exe(exe: str, data_dir: str | None) -> str:
    """Keep the running version beside the new one until the apply is good."""
    old = exe + ".old"
    if not os.path.isfile(exe):
        return ""
    import shutil
    try:
        if os.path.isfile(old):
            _retry_io(lambda: os.remove(old), data_dir=data_dir,
                      what="remove the old backup")
        _retry_io(lambda: shutil.copy2(exe, old), data_dir=data_dir,
                  what="back up VANTA.exe")
        if os.path.getsize(old) != os.path.getsize(exe):
            raise OSError("the backup was copied short")
    except OSError as exc:
        log_update("could not back up VANTA.exe: %s" % exc, data_dir)
        return ""
    return old


def _restore(exe: str, old: str, data_dir: str | None) -> bool:
    if not os.path.isfile(old):
        return False
    try:
        _retry_io(lambda: os.replace(old, exe), data_dir=data_dir,
                  what="restore the previous VANTA.exe")
        log_update("restored the previous VANTA.exe", data_dir)
        return True
    except OSError as exc:
        log_update("could not restore the previous VANTA.exe: %s" % exc,
                   data_dir)
        return False


def apply_after_exit(root: str | None = None, *,
                     data_dir: str | None = None) -> ApplyOutcome:
    """Apply an approved pending update now that the app has closed."""
    folder = os.path.abspath(root or install_root())
    pending = pending_update(data_dir)
    if pending is None:
        return ApplyOutcome(False)
    if not pending.get("approved"):
        log_update("staged %s was not approved; left for the next start"
                   % pending.get("version"), data_dir)
        return ApplyOutcome(False, version=str(pending.get("version")))
    version = str(pending.get("version"))
    relaunch = bool(pending.get("relaunch"))
    expected = str(pending.get("exe_sha256") or "")
    exe = app_exe(folder)
    # Forward only: an old download can outlive the build that staged it.
    # Without this, a pending 0.5.13 could replace an installed 0.6.0.
    baseline = installed_version(data_dir) or str(pending.get("current") or "")
    try:
        stale = bool(baseline) and compare_versions(version, baseline) <= 0
    except UpdateError:
        stale = False
    if stale:
        clear_pending(data_dir)
        message = ("staged %s is not newer than the installed %s; left it alone"
                   % (version, baseline))
        log_update(message, data_dir)
        return ApplyOutcome(False, version=version, error=message)
    old = ""
    if os.path.isfile(exe):
        old = _backup_exe(exe, data_dir)
        if not old:
            message = "could not back up VANTA.exe; the update was not applied"
            log_update(message, data_dir)
            return ApplyOutcome(False, version=version, error=message)
    last = ""
    for attempt, delay in enumerate((0.0,) + RETRY_DELAYS[:2]):
        if delay:
            time.sleep(delay)
        try:
            result = apply_pending_update(data_dir=data_dir, target=folder)
        except (UpdateBlocked, UpdateError, OSError) as exc:
            last = str(exc)
            log_update("apply attempt %d failed: %s" % (attempt + 1, exc),
                       data_dir)
            continue
        if result is None:
            _restore(exe, old, data_dir)
            return ApplyOutcome(False, version=version,
                                error="the staged update was not usable")
        if expected:
            if not os.path.isfile(exe) or sha256_file(exe) != expected:
                last = "the installed VANTA.exe does not match its SHA-256"
                log_update(last, data_dir)
                continue
        if old and os.path.isfile(old):
            if mark_trial(version, exe_sha256=expected, data_dir=data_dir):
                log_update("kept VANTA.exe.old for the trial start", data_dir)
            else:
                try:
                    _retry_io(lambda: os.remove(old), data_dir=data_dir,
                              what="remove VANTA.exe.old")
                except OSError as exc:
                    log_update("kept VANTA.exe.old for the next start: %s" % exc,
                               data_dir)
        # The apply already drops the staged folder; this second call is
        # cheap insurance if Windows kept a handle on one of its files.
        clear_pending(data_dir)
        log_update("applied %s to %s" % (version, folder), data_dir)
        return ApplyOutcome(True, version=version, relaunch=relaunch)
    if not _restore(exe, old, data_dir):
        repair_install(folder, data_dir=data_dir)
    return ApplyOutcome(False, version=version, error=last or
                        "the staged update could not be applied")


def restore_trial(root: str | None = None, *,
                  data_dir: str | None = None) -> bool:
    """Put the previous exe back when the new version failed its first start."""
    folder = os.path.abspath(root or install_root())
    exe = app_exe(folder)
    old = exe + ".old"
    if not os.path.isfile(old):
        return False
    try:
        _retry_io(lambda: os.replace(old, exe), data_dir=data_dir,
                  what="restore the previous VANTA.exe")
    except OSError as exc:
        log_update("could not restore the previous VANTA.exe: %s" % exc,
                   data_dir)
        return False
    if not exe_looks_valid(exe):
        log_update("the restored VANTA.exe is not a program", data_dir)
        return False
    log_update("restored the previous VANTA.exe after a failed start",
               data_dir)
    return True


def run(root: str | None = None, *, data_dir: str | None = None,
        argv: list[str] | None = None, max_updates: int = 2) -> int:
    """Repair, start the app, wait, apply once, and relaunch if asked.

    A second launcher leaves the running one alone: the app it supervises is
    the only window, and two of them would fight over the same emulator and
    the same pending update.
    """
    lock = acquire_launcher_lock(data_dir)
    if lock is None:
        log_update("another launcher owns this install; not opening a second "
                   "window", data_dir)
        return 0
    try:
        return _run_locked(root, data_dir=data_dir, argv=argv,
                           max_updates=max_updates)
    finally:
        release_launcher_lock(lock)


def _run_locked(root: str | None, *, data_dir: str | None,
                argv: list[str] | None, max_updates: int) -> int:
    """The start, wait and apply loop; `run` owns the launcher lock."""
    folder = os.path.abspath(root or install_root())
    repair: RepairResult = repair_install(folder, data_dir=data_dir)
    if not repair.ok and not exe_looks_valid(app_exe(folder)):
        log_update("no usable app to launch in %s: %s"
                   % (folder, repair.error), data_dir)
        return 2
    applied = 0
    code = 0
    rolled_back = False
    while True:
        trial = trial_update(data_dir)
        started = time.monotonic()
        try:
            code = int(launch(folder, argv) or 0)
        except LauncherError as exc:
            log_update(str(exc), data_dir)
            if trial is not None and not rolled_back and restore_trial(
                    folder, data_dir=data_dir):
                rolled_back = True
                clear_trial(data_dir, target=folder, remove_old=False)
                log_update("rolled back %s after a failed start"
                           % trial.get("version"), data_dir)
                continue
            return 2
        elapsed = time.monotonic() - started
        if trial is not None:
            if code == 0 or elapsed >= TRIAL_SECONDS:
                clear_trial(data_dir, target=folder)
                log_update("trial start of %s passed" % trial.get("version"),
                           data_dir)
            elif not rolled_back and restore_trial(folder, data_dir=data_dir):
                rolled_back = True
                clear_trial(data_dir, target=folder, remove_old=False)
                log_update("rolled back %s after a failed start"
                           % trial.get("version"), data_dir)
                continue
            else:
                clear_trial(data_dir, target=folder)
        outcome = apply_after_exit(folder, data_dir=data_dir)
        if outcome.applied and outcome.relaunch and applied < max_updates:
            applied += 1
            continue
        if not outcome.applied and outcome.error:
            log_update(outcome.error, data_dir)
        if outcome.applied and outcome.relaunch:
            # The cap was reached. Open the app but do not supervise another
            # update in this process; the next start owns it.
            try:
                launch(folder, argv, wait=False)
            except LauncherError as exc:
                log_update(str(exc), data_dir)
                return 2
            return 0
        return code


__all__ = [
    "APP_NAME",
    "ApplyOutcome",
    "LauncherError",
    "TRIAL_SECONDS",
    "acquire_launcher_lock",
    "app_exe",
    "apply_after_exit",
    "child_env",
    "launch",
    "launcher_exe",
    "release_launcher_lock",
    "restore_trial",
    "run",
]
