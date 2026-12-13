"""A small cross-process mark for a match that is actually running.

The desktop app's sandbox runner lives in its own process and is guarded
directly. The live route is a separate command, so a file in the data folder
is the simplest shared truth: an update helper refuses to copy files while a
live or shadow session owns one. The file has a PID, so a crash does not
block updates forever.

No Tk, no input and no network live here.
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass

LOCK_NAME = "session.lock"
APPLY_NAME = "apply.lock"
APPLY_STALE = 120


def _room(data_dir: str | None = None) -> str:
    if data_dir:
        return os.path.abspath(data_dir)
    from .resources import app_data_dir
    return app_data_dir()


def _path(data_dir: str | None = None) -> str:
    return os.path.join(_room(data_dir), LOCK_NAME)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x00100000, False, int(pid))
            if not handle:
                # ERROR_INVALID_PARAMETER means there is no such process.
                # Access denied (5) is not proof the match ended, so keep
                # the lock and let its age expire if it was a crash.
                return kernel32.GetLastError() != 87
            try:
                # WAIT_OBJECT_0 is exited; any other result (including
                # WAIT_FAILED) does not prove the session ended.
                return kernel32.WaitForSingleObject(handle, 0) != 0
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def active_session(data_dir: str | None = None) -> dict | None:
    """The live/shadow session that owns the lock, if one is still running."""
    path = _path(data_dir)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    try:
        pid = int(payload.get("pid") or 0)
    except (TypeError, ValueError):
        return None
    if not _pid_alive(pid):
        try:
            os.remove(path)
        except OSError:
            pass
        return None
    # A live session can outlast a day. Its PID is the authority; age is not
    # proof that the match ended, and discarding this lock would let an
    # update replace files under a running bot.
    return payload


def _age_since(gap: float) -> str:
    """A short age that stays readable for a session that lasts for hours."""
    if gap < 60:
        return "just now"
    minutes = int(gap // 60)
    if minutes < 60:
        return "%d min ago" % minutes
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        if minutes:
            return "%d h %02d min ago" % (hours, minutes)
        return "%d h ago" % hours
    days, hours = divmod(hours, 24)
    unit = "day" if days == 1 else "days"
    if hours:
        return "%d %s %d h ago" % (days, unit, hours)
    return "%d %s ago" % (days, unit)


def describe_session(payload: dict, now: float | None = None) -> str:
    """One line about the session that owns the lock, for the refusal message.

    A bare "cannot mark the session" leaves the operator guessing which
    window is running. The payload already carries the kind, the pid and the
    start time, so the refusal can name them.
    """
    kind = str(payload.get("kind") or "live")
    try:
        pid = int(payload.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    try:
        started = float(payload.get("started") or 0)
    except (TypeError, ValueError):
        started = 0.0
    who = f"{kind} session pid {pid}" if pid > 0 else f"{kind} session"
    if started <= 0:
        return who
    gap = max(0.0, (time.time() if now is None else float(now)) - started)
    return f"{who}, started {_age_since(gap)}"


@contextmanager
def update_guard(data_dir: str | None = None, timeout: float = 8.0):
    """Reserve the update step so a live start cannot slip into it.

    One short-lived file is the mutex: a live session takes it just long
    enough to publish its session lock, and the updater holds it while it
    checks that lock and replaces files. A process that died while holding
    it is ignored after `APPLY_STALE` seconds.
    """
    path = os.path.join(_room(data_dir), APPLY_NAME)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            owner = 0
            try:
                with open(path, "r", encoding="ascii") as handle:
                    owner = int(handle.read().strip() or 0)
            except (OSError, ValueError):
                owner = 0
            age = 0.0
            try:
                age = time.time() - os.path.getmtime(path)
            except OSError:
                pass
            stale = (owner > 0 and not _pid_alive(owner)) or (
                owner <= 0 and age > APPLY_STALE)
            if stale:
                try:
                    os.remove(path)
                except OSError:
                    pass
            elif time.monotonic() >= deadline:
                raise TimeoutError("another update is already running") from None
            if not stale:
                time.sleep(0.05)
            continue
        try:
            os.write(handle, str(os.getpid()).encode("ascii"))
        finally:
            os.close(handle)
        break
    try:
        yield
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


@dataclass
class SessionLock:
    kind: str = "live"
    armed: bool = False
    data_dir: str | None = None
    pid: int | None = None
    token: str = ""
    acquired: bool = False

    def acquire(self) -> bool:
        self.pid = int(self.pid or os.getpid())
        self.token = uuid.uuid4().hex
        payload = {"pid": self.pid, "kind": self.kind,
                   "armed": bool(self.armed), "started": time.time(),
                   "token": self.token}
        path = _path(self.data_dir)
        try:
            with update_guard(self.data_dir):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                temporary = path + ".new"
                with open(temporary, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle)
                os.replace(temporary, path)
        except (OSError, TimeoutError):
            return False
        self.acquired = True
        return True

    def release(self) -> None:
        if not self.acquired:
            return
        path = _path(self.data_dir)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            if payload.get("token") == self.token:
                os.remove(path)
        except (OSError, ValueError):
            pass
        self.acquired = False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *_exc):
        self.release()
        return False


__all__ = ["APPLY_NAME", "LOCK_NAME", "SessionLock", "active_session",
           "describe_session", "update_guard"]
