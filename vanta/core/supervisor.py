"""Supervisor: keep MuMu and Brawl Stars alive, and record why they died.

The emulator dies on its own every one or two minutes in this machine
(`nvoglv64.dll` / `libGLESv2_nemu.dll`), and nothing else in the project can be
tested while that is true. This process does the boring part:

* asks MuMuManager whether the instance and Android are up, then ADB whether
  the game is running;
* relaunches an emulator that actually exited, with budgets so neither a crash
  loop nor a broken game install can spin forever; a failed ADB is repaired in
  place, so a live match is never killed or opened a second time;
* on every unexpected death writes a forensic bundle - driver version, MuMu
  build, Windows error events and any minidump left on disk - before the
  relaunch overwrites the evidence.

It never reads or writes the game: manager, process and ADB queries only.

    python -m vanta.supervisor --check          # status, JSON
    python -m vanta.supervisor --check --strict # exit 2 unless everything is up
    python -m vanta.supervisor --once           # one repair pass
    python -m vanta.supervisor --watch          # keep it alive
    python -m vanta.supervisor --watch --dry-run
    python -m vanta.supervisor --install-dumps  # needs an elevated shell

Exit codes: 0 fine, 1 a repair step failed, 2 --strict found the session down,
3 needs administrator, 4 gave up (a budget ran out).
"""
from __future__ import annotations

import argparse
import ctypes
import glob
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime

from . import resources
from .input import hidden_kwargs

try:                                        # psutil ships with the app env
    import psutil
except Exception:                           # pragma: no cover - optional
    psutil = None

MUMU_MANAGER = os.environ.get(
    "VANTA_MUMU_MANAGER", r"C:\Program Files\Netease\MuMuPlayer\nx_main\MuMuManager.exe")
ADB = os.environ.get(
    "VANTA_ADB", r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe")
# No fixed port: the manager reports the running instance's port, and an
# explicit VANTA_ADB_SERIAL is the only override.
SERIAL = os.environ.get("VANTA_ADB_SERIAL") or None
PACKAGE = "com.supercell.brawlstars"
ACTIVITY = "com.supercell.brawlstars/.GameApp"
# Fallback liveness when MuMuManager cannot answer; the manager is authoritative.
EMULATOR_NAMES = ("mumunxdevice.exe", "mumunxmain.exe", "mumunxheadless.exe")

# A crash loop must not hammer the machine: six relaunches an hour is already a
# broken emulator, not a bad minute.
RESTART_LIMIT = 6
RESTART_WINDOW = 3600.0
# A broken game install is not a crash loop either: `am start` is cheap but ten
# attempts without a process is an installation problem.
GAME_LIMIT = 10
BOOT_TIMEOUT = 120.0
GAME_TIMEOUT = 45.0
# Mini dumps (DumpType=1): a full emulator dump is several GB and would not be
# copied inside the wait window. Mini keeps the faulting module and the stack.
DUMP_TYPE = 1
DUMP_COUNT = 3
DUMP_WAIT = 30.0
MAX_DUMP_BYTES = 1024 ** 3
# A persisted "up" older than this is not evidence of a crash: the machine may
# have rebooted, or the emulator was closed by hand hours ago.
STATE_TTL = 900.0


def _run(command, timeout: float = 20.0) -> tuple[int, str]:
    try:
        done = subprocess.run(command, capture_output=True, text=True,
                              timeout=timeout, errors="replace",
                              **hidden_kwargs())
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except Exception as error:              # a missing binary is an answer too
        return 1, "%s: %s" % (type(error).__name__, error)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:                       # pragma: no cover - non-Windows
        return False


class System:
    """The machine, behind an interface the tests can replace."""

    def __init__(self, manager: str = MUMU_MANAGER, adb: str = ADB,
                 serial: str | None = SERIAL, package: str = PACKAGE,
                 activity: str = ACTIVITY, index: int = 0,
                 dump_dirs: list[str] | None = None):
        self.manager = manager
        self.adb = adb
        self.serial = serial
        self.package = package
        self.activity = activity
        self.index = index
        self._dump_dirs = dump_dirs
        self._state_cache: tuple[float, dict | None] = (0.0, None)
        self._version_cache: tuple[float, str | None] = (0.0, None)

    # ---------- clock ----------
    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(max(0.0, seconds))

    # ---------- process ----------
    def emulator_pids(self) -> list[int]:
        if psutil is None:
            return []
        pids = []
        for process in psutil.process_iter(["pid", "name"]):
            try:
                if (process.info.get("name") or "").lower() in EMULATOR_NAMES:
                    pids.append(int(process.info["pid"]))
            except Exception:
                continue
        return pids

    def mumu_state(self) -> dict | None:
        """The manager's own answer: is the instance up, is Android up."""
        now = self.now()
        if now - self._state_cache[0] <= 2.0 and self._state_cache[1] is not None:
            return self._state_cache[1]
        _code, out = _run([self.manager, "info", "-v", str(self.index)], timeout=20)
        data = None
        # The manager exits with -200 as an unsigned code when the instance does
        # not exist, but still answers with JSON: parse the answer, not the code.
        if out.strip():
            try:
                data = json.loads(out)
            except ValueError:
                data = None
            if isinstance(data, list):
                data = data[0] if data else None
            if isinstance(data, dict) and "is_process_started" not in data:
                # A real answer about a missing instance (errcode -200): this is
                # authoritative, not a reason to fall back to global processes.
                data = {}
            elif not isinstance(data, dict):
                if "player index not found" in out.lower():
                    data = {}
                else:
                    data = None
        self._state_cache = (now, data)
        return data

    def mumu_info(self) -> str | None:
        state = self.mumu_state()
        return json.dumps(state, ensure_ascii=False)[:2000] if state else None

    def mumu_version(self) -> str | None:
        """The player build (e.g. 6.8.15.0), not the Android image version."""
        now = self.now()
        if now - self._version_cache[0] <= 60.0:
            return self._version_cache[1]
        code, out = _run([self.manager, "version", "-v", str(self.index)], timeout=20)
        version = None
        if code == 0 and out.strip():
            try:
                data = json.loads(out)
                version = str(data.get("version") or "") or None
            except (ValueError, AttributeError):
                version = None
        self._version_cache = (now, version)
        return version

    # ---------- device ----------
    def _adb(self, command: str, timeout: float = 15.0) -> tuple[int, str]:
        """ADB through the manager: it knows this instance's port, so --instance
        is honest and there is no fixed serial to get wrong."""
        return _run([self.manager, "adb", "-v", str(self.index), "--cmd", command],
                    timeout=timeout)

    def adb_state(self) -> str:
        return self._adb("get-state")[1].strip()

    def device_state(self) -> str:
        """online, offline, absent, or error when adb itself failed."""
        code, out = self._adb("get-state")
        if code != 0:
            return "error"
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        state = lines[-1] if lines else ""
        if state in ("device", "offline", "unauthorized", "bootloader"):
            return state
        return "absent"

    def restart_adb(self) -> None:
        """Only the shared server of instance 0 is safe to bounce."""
        if self.index == 0:
            _run([self.adb, "kill-server"], timeout=20)
            _run([self.adb, "start-server"], timeout=30)

    def connect(self) -> bool:
        if self.device_state() == "device":
            return True
        serial = self.serial
        if not serial and self.index == 0:
            state = self.mumu_state() or {}
            port = state.get("adb_port")
            if port:
                host = state.get("adb_host_ip") or "127.0.0.1"
                serial = "%s:%s" % (host, port)
        if self.index == 0 and serial:
            _run([self.adb, "connect", serial], timeout=15)
        return self.device_state() == "device"

    def game_pid(self) -> int | None:
        code, out = self._adb("shell pidof %s" % self.package, timeout=10)
        text = out.strip().split()
        if code == 0 and text:
            try:
                return int(text[0])
            except ValueError:
                pass
        # pidof is restricted on some Android builds; ps -A still lists apps.
        code, out = self._adb("shell ps -A", timeout=15)
        if code != 0:
            return None
        for line in out.splitlines():
            if self.package in line:
                parts = line.split()
                if len(parts) > 1 and parts[1].isdigit():
                    return int(parts[1])
        return None

    def start_game(self) -> bool:
        code, _out = self._adb("shell am start -n %s" % self.activity, timeout=25)
        return code == 0

    # ---------- emulator ----------
    def launch_emulator(self) -> bool:
        code, _out = _run([self.manager, "control", "-v", str(self.index), "launch"],
                          timeout=90)
        return code == 0

    def shutdown_emulator(self) -> bool:
        code, _out = _run([self.manager, "control", "-v", str(self.index), "shutdown"],
                          timeout=90)
        return code == 0

    # ---------- forensics ----------
    def driver(self) -> str | None:
        code, out = _run(["nvidia-smi", "--query-gpu=driver_version,name",
                          "--format=csv,noheader"], timeout=10)
        line = out.strip().splitlines()[0].strip() if code == 0 and out.strip() else ""
        return line or None

    def wer_events(self, minutes: float = 30.0) -> list[dict]:
        """Application Error / WER events, so the faulting module is on record."""
        script = (
            "$since=(Get-Date).AddMinutes(-%d);"
            "Get-WinEvent -FilterHashtable @{LogName='Application';"
            "Id=1000,1001,1002;StartTime=$since} -MaxEvents 60 -ErrorAction SilentlyContinue |"
            "ForEach-Object { $m=[string]$_.Message; [pscustomobject]@{"
            "time=$_.TimeCreated.ToString('o');id=$_.Id;source=$_.ProviderName;"
            "text=$m.Substring(0,[Math]::Min(700,$m.Length));"
            # Event 1000 keeps the faulting app/module in its properties, and
            # Message is empty for many providers: without these, a native
            # crash would be recorded with nothing to read.
            "props=@($_.Properties | ForEach-Object { [string]$_.Value })"
            "} } | ConvertTo-Json -Depth 3"
        ) % int(max(1, minutes))
        code, out = _run(["powershell.exe", "-NoProfile", "-Command", script], timeout=60)
        if code != 0 or not out.strip():
            return []
        try:
            data = json.loads(out)
        except ValueError:
            return []
        return data if isinstance(data, list) else [data]

    def crashpad_dirs(self) -> list[str]:
        """MuMu's own crash dumps (Crashpad/Sentry). These are the real ones:
        the emulator intercepts the crash before WER sees it."""
        if self._dump_dirs is not None:
            return list(self._dump_dirs)
        root = os.path.dirname(os.path.dirname(self.manager))
        patterns = [
            os.path.join(root, "nx_device", "*", "shell", "crash-files", "reports"),
            os.path.join(root, "nx_device", "*", "shell", "cef-crash-files",
                         "sentry", "*", "reports"),
            os.path.join(root, "nx_main", "cef-crash-files", "sentry", "*", "reports"),
            os.path.join(root, "nx_main", "log", "*", "Sentry", "reports"),
        ]
        dirs = []
        for pattern in patterns:
            dirs += [path for path in glob.glob(pattern) if os.path.isdir(path)]
        return sorted(set(dirs))

    def dump_files(self, since: float, mumu_only: bool = False) -> list[str]:
        # WER names dumps after the executable; MuMu's crashpad uses UUIDs and
        # only writes inside its own folders, so provenance there is the folder.
        roots = [(os.path.join(os.environ.get("LOCALAPPDATA", ""), "CrashDumps"), True),
                 (os.path.join(os.environ.get("TEMP", ""), "CrashDumps"), True),
                 (localdump_folder(), True)]
        roots += [(path, False) for path in self.crashpad_dirs()]
        found, seen = [], set()
        for root, named in roots:
            if not root or not os.path.isdir(root):
                continue
            for name in os.listdir(root):
                path = os.path.join(root, name)
                try:
                    if not name.lower().endswith((".dmp", ".mdmp")):
                        continue
                    if mumu_only and named and not is_mumu_dump(name):
                        continue
                    if os.path.getmtime(path) >= since and path not in seen:
                        seen.add(path)
                        found.append(path)
                except OSError:
                    continue
        # Listdir order is not stable across systems. A report that names the
        # newest dump first must not depend on which file the filesystem
        # happened to return first.
        found.sort()
        return found


def is_mumu_dump(name: str) -> bool:
    """WER names dumps <image>.<pid>.dmp; anything else belongs to another app."""
    return name.lower().startswith(("mumunx", "mumuplayer"))


def localdump_folder() -> str:
    """Next to the recordings, not inside the project: an installed app may sit
    in a read-only folder and dumps must outlive it."""
    return os.path.join(resources.logs_dir(), "crashes", "dumps")


def dump_targets(root: str | None = None) -> list[str]:
    """Every MuMu executable that is actually installed, so the policy cannot
    name a process this machine does not have. The renderer lives outside
    nx_main (nx_device/<version>/shell), so the whole tree is scanned."""
    root = root or os.path.dirname(os.path.dirname(MUMU_MANAGER))
    names = set()
    base_depth = root.rstrip("\\/").count(os.sep)
    for folder, dirs, files in os.walk(root):
        if folder.count(os.sep) - base_depth >= 4:
            dirs[:] = []                     # do not descend into packages
        for name in files:
            low = name.lower()
            if low.startswith("mumunx") and low.endswith(".exe"):
                names.add(name)
    return sorted(names) or ["MuMuNxDevice.exe", "MuMuNxMain.exe"]


@dataclass
class Status:
    emulator: bool
    android: bool | None
    device: str
    game: int | None
    at: float = 0.0

    @property
    def game_alive(self) -> bool:
        return self.game is not None

    @property
    def healthy(self) -> bool:
        return self.emulator and self.device == "device" and self.game_alive

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Supervisor:
    system: System = field(default_factory=System)
    crashes_dir: str = ""
    interval: float = 5.0
    dry_run: bool = False
    limit: int = RESTART_LIMIT
    game_limit: int = GAME_LIMIT
    window: float = RESTART_WINDOW
    _restarts: list[float] = field(default_factory=list)
    _game_starts: list[float] = field(default_factory=list)
    _last: Status | None = None
    _fatal: str = ""
    _bundled: tuple[str, str] | None = None
    log_lines: list[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.crashes_dir:
            self.crashes_dir = os.path.join(resources.logs_dir(), "crashes")
        self._last = self._load_state()

    # ---------- reporting ----------
    def log(self, message: str) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = "%s %s" % (stamp, message)
        self.log_lines.append(line)
        self.log_lines = self.log_lines[-400:]
        print(line, flush=True)

    def _state_path(self) -> str:
        return os.path.join(self.crashes_dir, "state.json")

    def _load_state(self) -> Status | None:
        """A supervisor started after the crash still has to know there was one."""
        try:
            with open(self._state_path(), encoding="utf-8") as handle:
                data = json.load(handle)
            status = Status(bool(data["emulator"]), data.get("android"),
                            data.get("device", "absent"), data.get("game"),
                            float(data.get("at", 0.0)))
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if self.system.now() - status.at > STATE_TTL:
            return None
        return status

    def _remember(self, status: Status) -> None:
        self._last = status
        if self.dry_run:
            return
        try:
            os.makedirs(self.crashes_dir, exist_ok=True)
            tmp = self._state_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(status.as_dict(), handle)
            os.replace(tmp, self._state_path())
        except OSError:
            pass

    def status(self) -> Status:
        state = self.system.mumu_state()
        if state is not None:
            emulator = bool(state.get("is_process_started"))
            android = bool(state.get("is_android_started")) if state else None
        else:
            emulator = bool(self.system.emulator_pids())
            android = None
        # A missing instance is not a reason to ask ADB about another one.
        device = self.system.device_state() if emulator else "absent"
        game = self.system.game_pid() if device == "device" else None
        return Status(emulator, android, device, game, self.system.now())

    # ---------- budgets ----------
    def _budget(self, stamps: list[float], limit: int) -> tuple[bool, list[float]]:
        now = self.system.now()
        kept = [stamp for stamp in stamps if now - stamp <= self.window]
        return len(kept) < limit, kept

    # ---------- forensics ----------
    def _bundle_once(self, reason: str, device: str) -> None:
        """One bundle per failure state, not one per watch pass."""
        key = (reason, device)
        if self._bundled == key:
            return
        self._bundled = key
        self.bundle(reason, "device state: %s" % device)

    def _await_dump(self, since: float, seconds: float = DUMP_WAIT) -> bool:
        """Windows writes the dump after the process is gone, so the bundle is
        not allowed to run until *the emulator's* dump exists (or time is up).
        Another app's dump must not stand in for it."""
        deadline = self.system.now() + seconds
        while self.system.now() < deadline:
            if self.system.dump_files(since, mumu_only=True):
                return True
            self.system.sleep(1.0)
        return bool(self.system.dump_files(since, mumu_only=True))

    def bundle(self, reason: str, detail: str = "", since: float | None = None) -> str | None:
        """Write what the machine looked like at the moment it died."""
        if self.dry_run:
            self.log("[dry-run] would write a crash bundle: %s" % reason)
            return None
        # The state uses the injectable clock, so the bundle does too: two
        # failures in a scripted session must not share a folder.
        stamp = datetime.fromtimestamp(self.system.now()).strftime("%Y%m%d-%H%M%S")
        path = os.path.join(self.crashes_dir, "%s-%s" % (stamp, reason))
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as error:
            self.log("cannot create the crash folder: %s" % error)
            return None
        data = {
            "reason": reason,
            "detail": detail,
            "at": datetime.fromtimestamp(self.system.now()).isoformat(
                timespec="seconds"),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "driver": self.system.driver(),
            "mumu_version": self.system.mumu_version(),
            "mumu": self.system.mumu_info(),
            "adb_state": self.system.adb_state(),
            "processes": self._process_snapshot(),
            "wer": self.system.wer_events(),
            "dumps": [],
        }
        scan_since = self.system.now() - 120 if since is None else since
        for source in self.system.dump_files(scan_since, mumu_only=True):
            try:
                if os.path.getsize(source) > MAX_DUMP_BYTES:
                    data["dumps"].append({"source": source, "copied": False,
                                          "why": "larger than the copy limit"})
                    continue
                target = os.path.join(path, os.path.basename(source))
                shutil.copy2(source, target)
                data["dumps"].append({"source": source,
                                      "origin": os.path.basename(os.path.dirname(source)),
                                      "copied": True,
                                      "file": os.path.basename(target)})
            except OSError as error:
                data["dumps"].append({"source": source, "copied": False,
                                      "why": str(error)})
        try:
            with open(os.path.join(path, "crash.json"), "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
            with open(os.path.join(path, "supervisor.log"), "w", encoding="utf-8") as handle:
                handle.write("\n".join(self.log_lines))
        except OSError as error:
            self.log("cannot write the crash bundle: %s" % error)
            return None
        self._prune_bundles()
        self.log("crash bundle: %s" % path)
        return path

    def _prune_bundles(self, keep: int = 20) -> None:
        """A 30 MB dump every two minutes fills a disk; keep the newest few."""
        try:
            names = [name for name in os.listdir(self.crashes_dir)
                     if os.path.isdir(os.path.join(self.crashes_dir, name))]
        except OSError:
            return
        names.sort(key=lambda name: os.path.getmtime(
            os.path.join(self.crashes_dir, name)), reverse=True)
        for name in names[keep:]:
            try:
                shutil.rmtree(os.path.join(self.crashes_dir, name))
            except OSError:
                continue

    def _process_snapshot(self) -> list[dict]:
        if psutil is None:
            return []
        rows = []
        for process in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                info = process.info
                memory = getattr(info.get("memory_info"), "rss", 0) or 0
                if memory > 200 * 1024 ** 2:
                    rows.append({"pid": info["pid"], "name": info.get("name"),
                                 "rss_mb": round(memory / 1024 ** 2)})
            except Exception:
                continue
        rows.sort(key=lambda row: row["rss_mb"], reverse=True)
        return rows[:15]

    # ---------- actions ----------
    def _wait(self, wanted, timeout: float) -> bool:
        deadline = self.system.now() + timeout
        while self.system.now() < deadline:
            if wanted():
                return True
            self.system.sleep(2.0)
        return wanted()

    def _wait_session(self, timeout: float) -> bool:
        """Boot is ADB registration, not just a process. Retry the connect while
        the instance is up, so a slow boot is not a failed relaunch."""
        deadline = self.system.now() + timeout
        last_connect = 0.0
        while self.system.now() < deadline:
            if self.system.emulator_pids() and self.system.device_state() == "device":
                return True
            if self.system.emulator_pids() and \
                    self.system.now() - last_connect >= 10.0:
                self.system.connect()
                last_connect = self.system.now()
            self.system.sleep(2.0)
        return self.system.device_state() == "device"

    def _restart_emulator(self, why: str) -> bool:
        allowed, self._restarts = self._budget(self._restarts, self.limit)
        if not allowed:
            self.log("restart budget exhausted (%d in %.0f s): giving up"
                     % (self.limit, self.window))
            self.bundle("budget-exhausted", why)
            self._fatal = "emulator"
            return False
        self._restarts.append(self.system.now())
        if self.dry_run:
            self.log("[dry-run] would relaunch MuMu (%s)" % why)
            return True
        self.log("relaunching MuMu (%s)" % why)
        self.system.shutdown_emulator()
        self.system.sleep(2.0)
        if not self.system.launch_emulator():
            self.log("MuMuManager could not launch the instance")
            return False
        return self._wait_session(BOOT_TIMEOUT)

    def _repair_adb(self, state: str) -> bool:
        if state == "error":
            self.log("adb is broken: restarting its server")
            self.system.restart_adb()
            if self.system.device_state() == "device":
                return True
        for _ in range(5):
            if self.system.connect():
                return True
            self.system.sleep(2.0)
        return self.system.device_state() == "device"

    def _start_game(self) -> bool:
        allowed, self._game_starts = self._budget(self._game_starts, self.game_limit)
        if not allowed:
            self.log("Brawl Stars did not start in %d attempts: giving up"
                     % self.game_limit)
            self.bundle("game-unstartable", "am start never produced a process")
            self._fatal = "game"
            return False
        self._game_starts.append(self.system.now())
        if self.dry_run:
            self.log("[dry-run] would start Brawl Stars")
            return True
        if not self.system.start_game():
            self.log("could not start Brawl Stars")
            return False
        self.log("Brawl Stars was not running: started it")
        self._wait(lambda: self.system.game_pid() is not None, GAME_TIMEOUT)
        return self.system.game_pid() is not None

    def step(self) -> list[str]:
        """One repair pass, including the game, so --once leaves a whole session."""
        actions: list[str] = []
        status = self.status()
        if self._last is not None and self._last.emulator and not status.emulator:
            # Evidence first: relaunching overwrites the state that killed it.
            self.log("emulator is gone")
            self._await_dump(self._last.at)
            self.bundle("emulator-exit", "last seen up at %s" % datetime.fromtimestamp(
                self._last.at).strftime("%H:%M:%S"), since=self._last.at)
        if not status.emulator:
            if not self._restart_emulator("emulator not running"):
                self._remember(self.status())
                return actions
            actions.append("launch-emulator")
            status = self.status()
        if status.android is False:
            # Booting is not a fault: the manager says Android is not up yet.
            self.log("waiting for Android to boot")
            self._remember(status)
            return actions
        if status.device != "device":
            self.log("device is %s" % status.device)
            repaired = self._repair_adb(status.device)
            actions.append("repair-adb" if repaired else "adb-unreachable")
            status = self.status()
            if not repaired:
                # One bundle per failure, not one per pass: an outage that
                # lasts minutes is the same outage, and copying the dump
                # every five seconds is a disk-filling loop.
                self._bundle_once("adb-unreachable", status.device)
                # MuMu is up: an ADB hiccup is not a dead emulator, and
                # relaunching it would kill (or re-open) a live match. The
                # next pass repairs the connection in place instead.
                self.log("adb is unreachable but MuMu is up: keeping the game")
        if status.device == "device":
            self._bundled = None
        if status.emulator and status.device == "device" and not status.game_alive:
            if self._start_game():
                actions.append("start-game")
                status = self.status()
        if self._last is not None and status.emulator != self._last.emulator:
            self.log("emulator: %s" % ("up" if status.emulator else "down"))
        self._remember(status)
        return actions

    def watch(self) -> int:
        self.log("supervisor: watching MuMu (serial %s), budget %d/%.0fs"
                 % (self.system.serial, self.limit, self.window))
        while True:
            try:
                self.step()
                if self._fatal:
                    self.log("nothing left to try (%s); the bundle is the deliverable"
                             % self._fatal)
                    return 4
                self.system.sleep(self.interval)
            except KeyboardInterrupt:
                self.log("stopped by hand")
                return 0
            except Exception as error:
                self.log("supervisor error: %s: %s" % (type(error).__name__, error))
                self.system.sleep(self.interval)


def install_dumps(target: str | None = None) -> int:
    """Enable Windows LocalDumps for MuMu, so the next crash has a dump.

    WER writes dumps only where the policy says; without this the supervisor
    can copy a dump but there will not be one. One elevated run is enough.
    """
    target = target or localdump_folder()
    os.makedirs(target, exist_ok=True)
    names = dump_targets()
    base = r"HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps"
    reg_file = os.path.join(os.path.dirname(target), "enable-dumps.reg")
    lines = ["Windows Registry Editor Version 5.00", ""]
    for name in names:
        lines += ["[HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Windows\\Windows Error "
                  "Reporting\\LocalDumps\\%s]" % name,
                  '"DumpFolder"=hex(2):%s' % _reg_expand(target),
                  '"DumpType"=dword:%08x' % DUMP_TYPE,
                  '"DumpCount"=dword:%08x' % DUMP_COUNT, ""]
    try:
        with open(reg_file, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines))
    except OSError:
        reg_file = ""
    if not is_admin():
        print("Needs an elevated shell (one time). Either run this same command as "
              "administrator, or double-click:\n  %s" % (reg_file or "enable-dumps.reg"))
        return 3
    failures = []
    # The first version of this tool named MuMuPlayer.exe, which does not exist.
    _run(["reg", "delete", os.path.join(base, "MuMuPlayer.exe"), "/f"])
    for name in names:
        key = base + "\\" + name
        for value, kind, data in (("DumpFolder", "REG_EXPAND_SZ", target),
                                  ("DumpType", "REG_DWORD", str(DUMP_TYPE)),
                                  ("DumpCount", "REG_DWORD", str(DUMP_COUNT))):
            code, out = _run(["reg", "add", key, "/v", value, "/t", kind,
                              "/d", data, "/f"])
            if code != 0:
                failures.append("%s\\%s: %s" % (name, value, out.strip()))
    if failures:
        print("LocalDumps was only partly written:\n  " + "\n  ".join(failures))
        return 1
    print("LocalDumps enabled (type %d, %d kept) for: %s\n  folder: %s"
          % (DUMP_TYPE, DUMP_COUNT, ", ".join(names), target))
    return 0


def _reg_expand(path: str) -> str:
    """UTF-16LE hex, comma separated, the way .reg encodes REG_EXPAND_SZ."""
    raw = (path + "\x00").encode("utf-16le")
    return ",".join("%02x" % byte for byte in raw)


def main(argv=None, system: System | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vanta.supervisor")
    parser.add_argument("--check", action="store_true", help="print status and exit")
    parser.add_argument("--strict", action="store_true",
                        help="with --check: exit 2 unless the session is up")
    parser.add_argument("--once", action="store_true", help="one repair pass")
    parser.add_argument("--watch", action="store_true", help="keep the session alive")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--dry-run", action="store_true", help="report, never act")
    parser.add_argument("--install-dumps", action="store_true",
                        help="enable Windows LocalDumps for MuMu (needs admin)")
    parser.add_argument("--crashes", default="", help="where bundles go")
    parser.add_argument("--limit", type=int, default=RESTART_LIMIT)
    parser.add_argument("--instance", type=int,
                        default=int(os.environ.get("VANTA_MUMU_INDEX", "0")))
    args = parser.parse_args(argv)

    if args.install_dumps:
        return install_dumps()
    system = system or System(index=args.instance)
    supervisor = Supervisor(system=system, crashes_dir=args.crashes,
                            interval=args.interval, dry_run=args.dry_run,
                            limit=args.limit)
    if args.check or not (args.once or args.watch):
        status = supervisor.status()
        payload = status.as_dict()
        payload["driver"] = system.driver()
        payload["mumu_version"] = (system.mumu_version()
                                   if hasattr(system, "mumu_version") else None)
        payload["dumps_enabled"] = os.path.isdir(localdump_folder())
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        if args.strict and not status.healthy:
            return 2
        return 0
    if args.once:
        actions = supervisor.step()
        status = supervisor.status()
        print(json.dumps({"actions": actions, "status": status.as_dict()},
                         ensure_ascii=False))
        if supervisor._fatal:
            return 4
        if args.dry_run:
            return 0
        # A repair that ran and left the session down is a failure, not a win.
        return 0 if status.healthy else 1
    return supervisor.watch()


if __name__ == "__main__":
    sys.exit(main())
