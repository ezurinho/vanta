"""The real route behind Home's Start button.

The packaged app used to start the in-process sandbox match even when a user
had MuMu and Brawl Stars ready. This module starts the live engine in a
hidden child process instead: real frames in, guarded touches out, no second
window and no console.

The child writes to one log file (`logs/live-ui.log`), which the window tails
on its own thread and drains on Tk's thread. That keeps the interface able to
name a failure even when the child was built as a windowed executable and has
no console to print to.

The sandbox engine is still the only route for tests and for a launch
without persistence; `simulation_only` is the one switch that decides.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections import deque

from ..core.farmplan import normalise_plan
from ..core.input import hidden_kwargs
from ..core.resources import app_data_dir

SIM_ENV = "VANTA_SIM"
LOG_NAME = "live-ui.log"
STATUS_NAME = "live-status.jsonl"
ACTION_KINDS = ("shot", "dodge", "super", "objective")


class LiveStartError(RuntimeError):
    """The child could not be created, with a sentence for the window."""


def simulation_only(app) -> bool:
    """True when this window must not touch a device.

    Tests and the selftest build the app with persistence off; the Tk suite
    also exports `VANTA_TK=1`. The explicit environment switch covers a
    developer who wants the sandbox on a real profile. Everything else is
    the real route.
    """
    if os.environ.get(SIM_ENV, "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    if os.environ.get("VANTA_TK") == "1":
        return True
    return not bool(getattr(app, "_persist", False))


def live_log_path(data_dir: str | None = None) -> str:
    folder = os.path.join(data_dir or app_data_dir(), "logs")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, LOG_NAME)


def _launcher() -> list[str]:
    """The command prefix that runs `run_gui.py` before it imports Tk."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--live-run"]
    from ..core.updates import install_root
    return [sys.executable, os.path.join(install_root(), "run_gui.py"),
            "--live-run"]


def live_command(app, *, seconds: float = 86400.0) -> list[str]:
    """Build the real route's argv from what the window already knows.

    A long `--live` is the session's lifetime: Stop ends it, not the clock.
    `--no-overlay` is deliberate, because Start must not open a second window
    on a machine that is already in use.
    """
    playstyle = str(getattr(app, "playstyle_file", "") or "")
    brawler = getattr(getattr(app, "pick", None), "id", "") or "bull"
    mode = str(getattr(app, "mode_id", "") or "auto")
    plan = normalise_plan(
        (getattr(app, "settings", None) or {}).get("farm_plan"))
    if plan:
        # The plan is the queue: the first brawler opens the run and full
        # auto walks the list, skipping a brawler that reached its target.
        brawler = plan[0]["brawler"]
    logs = os.path.dirname(live_log_path())
    auto_log = os.path.join(logs, "fullauto.jsonl")
    status_log = os.path.join(logs, STATUS_NAME)
    command = _launcher() + [
        "--live", str(max(1.0, float(seconds))),
        "--arm",
        "--mode", mode,
        "--brawler", brawler,
        "--brawlers", ",".join(row["brawler"] for row in plan) if plan
        else brawler,
        "--no-overlay",
        "--max-actions", "1000000",
        "--auto-log", auto_log,
        "--ui-status", status_log,
    ]
    if plan:
        command += ["--brawler-targets", ",".join(
            "%s=w%d" % (row["brawler"], row["target"])
            if row.get("kind") == "streak" else
            "%s=%d" % (row["brawler"], row["target"])
            for row in plan)]
    settings = getattr(app, "settings", None) or {}
    try:
        from ..core.trophystop import normalise_stop
        stop = normalise_stop(settings.get("trophy_stop", 0))
    except Exception:
        stop = 0
    if stop:
        command += ["--trophy-stop", str(stop)]
    flow = getattr(app, "auto_next_mode", None)
    if flow is None:
        flow = "next" if getattr(app, "auto_next", True) else "off"
    if flow == "off":
        # Auto next off means one match: the live child may play combat but
        # must not tap menus to requeue on its own.
        command += ["--no-fullauto"]
    elif flow == "rematch":
        command += ["--rematch"]
    if playstyle:
        command += ["--playstyle", playstyle]
        command += ["--playstyle-dir", os.path.dirname(playstyle)]
    return command


class TelemetryReader:
    """The child's JSONL, read by byte offset; a partial line waits."""

    def __init__(self, path: str):
        self.path = path
        self.offset = 0
        self.pending = b""
        self._lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._state = {"fps": 0.0, "match_s": 0.0, "frames": 0,
                       "state": "", "objective": "", "outcome": None,
                       "reason": ""}
        self._actions: deque = deque(maxlen=8)

    def poll(self) -> None:
        """Read the new bytes once, even if two threads poll together.

        The route's reader thread and an explicit poll can meet on the same
        file.  Without this lock both could read the same line from the same
        offset and append the action twice; the offset moves with the read.
        """
        records = []
        with self._io_lock:
            try:
                size = os.path.getsize(self.path)
            except OSError:
                return
            if size < self.offset:
                self.offset = 0
                self.pending = b""
            if size == self.offset:
                return
            try:
                with open(self.path, "rb") as handle:
                    handle.seek(self.offset)
                    data = handle.read(min(65536, size - self.offset))
                    self.offset = handle.tell()
            except OSError:
                return
            self.pending += data
            lines = self.pending.split(b"\n")
            self.pending = lines.pop()
            for raw in lines:
                if not raw.strip():
                    continue
                try:
                    record = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                if isinstance(record, dict):
                    records.append(record)
        for record in records:
            self._apply(record)

    def _apply(self, record: dict) -> None:
        kind = record.get("event")
        with self._lock:
            if kind == "status":
                for name in ("fps", "match_s", "frames", "state", "objective"):
                    if name in record:
                        self._state[name] = record[name]
                outcome = record.get("outcome")
                if outcome in ("victory", "defeat", "draw"):
                    self._state["outcome"] = outcome
            elif kind == "action":
                action = record.get("kind")
                if action in ACTION_KINDS:
                    self._actions.append({"kind": action, "t": record.get("t")})
            elif kind == "result":
                self._state["reason"] = str(record.get("reason") or "")
                outcome = record.get("outcome")
                if outcome:
                    self._state["outcome"] = str(outcome)

    def snapshot(self) -> dict:
        with self._lock:
            data = dict(self._state)
            data["actions"] = list(self._actions)[-4:]
        return data


def _option(command: list[str], flag: str) -> str:
    try:
        return str(command[command.index(flag) + 1])
    except (ValueError, IndexError):
        return ""


class LiveRoute:
    """One hidden live child, its log tail and the state Home reads."""

    def __init__(self, command: list[str], *, log_path: str,
                 cwd: str | None = None, popen=None):
        self.command = list(command)
        self.log_path = log_path
        self.status_path = _option(self.command, "--ui-status")
        self.cwd = cwd
        self._popen = popen or subprocess.Popen
        self._process = None
        self._lines: deque[str] = deque(maxlen=400)
        self._lock = threading.Lock()
        self._reader: threading.Thread | None = None
        self._done = threading.Event()
        self._telemetry: TelemetryReader | None = None
        self.returncode: int | None = None
        self.last_progress = time.monotonic()

    # ---------- lifetime ----------
    def start(self) -> "LiveRoute":
        # A stale file from the previous run must not paint this one.
        if self.status_path:
            try:
                os.remove(self.status_path)
            except OSError:
                pass
            self._telemetry = TelemetryReader(self.status_path)
        env = dict(os.environ)
        env["VANTA_LIVE_LOG"] = self.log_path
        try:
            handle = open(self.log_path, "a", encoding="utf-8")
        except OSError as exc:
            raise LiveStartError("could not open the live log: %s" % exc) from exc
        handle.write("\n--- start %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
        handle.flush()
        try:
            self._process = self._popen(
                self.command, cwd=self.cwd, env=env,
                stdout=handle, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, close_fds=True, **hidden_kwargs())
        except OSError as exc:
            handle.close()
            raise LiveStartError("could not start the live route: %s" % exc) from exc
        finally:
            try:
                handle.close()
            except OSError:
                pass
        self._reader = threading.Thread(target=self._follow, daemon=True,
                                        name="vanta-live-log")
        self._reader.start()
        return self

    def _follow(self) -> None:
        """Read the log while the child lives; keep the last lines for Tk."""
        try:
            with open(self.log_path, "r", encoding="utf-8",
                      errors="replace") as handle:
                handle.seek(0, os.SEEK_END)
                while True:
                    if self._telemetry is not None:
                        self._telemetry.poll()
                    line = handle.readline()
                    if line:
                        self._push(line)
                        continue
                    if self._process is None or self._process.poll() is not None:
                        for rest in handle.readlines():
                            self._push(rest)
                        break
                    time.sleep(0.12)
        except OSError:
            pass
        finally:
            if self._telemetry is not None:
                # The last status and the result can land as the child exits.
                for _ in range(3):
                    self._telemetry.poll()
                    time.sleep(0.05)
            if self._process is not None:
                try:
                    self.returncode = self._process.poll()
                except Exception:
                    self.returncode = None
            self._done.set()

    def _push(self, line: str) -> None:
        text = line.rstrip("\r\n")
        if not text:
            return
        with self._lock:
            self._lines.append(text)
        self.last_progress = time.monotonic()

    def drain(self) -> list[str]:
        with self._lock:
            lines = list(self._lines)
            self._lines.clear()
        return lines

    def telemetry(self) -> dict:
        """A copy for Tk: fps, clock, last four actions and the outcome."""
        if self._telemetry is None:
            return {"fps": 0.0, "match_s": 0.0, "frames": 0, "state": "",
                    "objective": "", "outcome": None, "reason": "",
                    "actions": []}
        return self._telemetry.snapshot()

    def is_alive(self) -> bool:
        if self._process is None:
            return False
        return self._process.poll() is None

    def wait_done(self, timeout: float = 0.0) -> bool:
        return self._done.wait(max(0.0, timeout))

    def exit_code(self) -> int | None:
        if self._process is None:
            return None
        code = self._process.poll()
        if code is None:
            return None
        self.returncode = code
        return code

    def stop(self, timeout: float = 5.0) -> None:
        """End the route and its children; Stop must not leave a capture behind."""
        process = self._process
        if process is None or process.poll() is not None:
            return
        pid = getattr(process, "pid", 0)
        try:
            if os.name == "nt" and pid:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)],
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,
                               timeout=timeout, **hidden_kwargs())
            else:
                process.terminate()
        except (OSError, subprocess.SubprocessError):
            try:
                process.terminate()
            except OSError:
                pass
        try:
            process.wait(timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
            except OSError:
                pass


__all__ = [
    "LiveRoute",
    "LiveStartError",
    "SIM_ENV",
    "STATUS_NAME",
    "TelemetryReader",
    "live_command",
    "live_log_path",
    "simulation_only",
]
