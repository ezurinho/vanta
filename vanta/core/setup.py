"""`vanta setup`: find an emulator or phone and save its geometry.

Discovery is one inventory on one adb: `adb devices` first, then every online
serial is classified (exact emulator serial first, then a loopback
declared/live port, then a running process or model hint, then generic), and a
profile only probes its manager/config port or documented fallbacks when no
online serial matched it. Every complete device is saved; one emulator cannot
hide a phone, and a TCP phone on any host is kept as generic. No emulator is
started, no window is opened and no click is requested.

The result is one JSON profile per serial in the local Vanta data folder, or
in `VANTA_PROFILE_DIR` when that is set. `--check` reads the profile through
`vanta.core.profiles`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass

from . import emulators, format, profiles
from .adbports import MUMU_PROBE_TIMEOUT, mumu_ports
from .input import hidden_kwargs

ADB_INSTALL = "winget install --id Google.PlatformTools -e"
ADB_DOWNLOAD = "https://developer.android.com/tools/releases/platform-tools"
NO_ADB_HINT = {
    "es": ("instala Android platform-tools con: %s\n"
           "  o descarga %s, descomprime platform-tools y abre una terminal nueva"
           % (ADB_INSTALL, ADB_DOWNLOAD)),
    "en": ("install Android platform-tools with: %s\n"
           "  or download %s, unzip platform-tools and open a new terminal"
           % (ADB_INSTALL, ADB_DOWNLOAD)),
}


@dataclass(frozen=True)
class Emulator:
    """One emulator's adb, optional manager/config and known port list."""

    key: str
    label: str
    adb_paths: tuple[str, ...]
    manager_paths: tuple[str, ...] = ()
    config_paths: tuple[str, ...] = ()
    ports: tuple[int, ...] = ()
    serials: tuple[str, ...] = ()
    processes: tuple[str, ...] = ()
    windows: tuple[str, ...] = ()


def emulator_specs(env=None) -> list[Emulator]:
    """The supported emulators, in the order `setup` tries them.

    The table lives in `config/emulators.toml`; this function only adapts it
    to the small dataclass the probe code and the older callers use.  A custom
    `VANTA_MUMU_ADB` still wins over the bundled path list.
    """
    env = os.environ if env is None else env
    found = emulators.load_profiles(env=env)
    specs = []
    for profile in found:
        if profile.usb:
            continue
        adb_paths = list(profile.adb_paths)
        if profile.key == "mumu" and env.get("VANTA_MUMU_ADB"):
            adb_paths.insert(0, env["VANTA_MUMU_ADB"])
        specs.append(Emulator(
            profile.key, profile.label, tuple(path for path in adb_paths if path),
            profile.manager_paths, profile.config_paths, profile.ports,
            profile.serials, profile.processes, profile.windows))
    return specs


def find_adb(spec: Emulator, exists=os.path.isfile) -> str | None:
    """The first adb that actually exists for one emulator."""
    for path in spec.adb_paths:
        if path and exists(path):
            return path
    return None


def system_adb(env=None, which=shutil.which, exists=os.path.isfile) -> str | None:
    """An adb the user already has: VANTA_ADB, PATH, or the Android SDK."""
    env = os.environ if env is None else env
    configured = env.get("VANTA_ADB", "").strip()
    if configured and exists(configured):
        return configured
    found = which("adb")
    if found:
        return found
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = env.get(key, "").strip()
        if not root:
            continue
        candidate = os.path.join(root, "platform-tools", "adb.exe")
        if exists(candidate):
            return candidate
    local = env.get("LOCALAPPDATA", "")
    if local:
        candidate = os.path.join(local, "Android", "Sdk", "platform-tools", "adb.exe")
        if exists(candidate):
            return candidate
    return None


def parse_devices(text: str) -> list[tuple[str, str]]:
    """`adb devices` rows, without the heading or blank lines."""
    rows = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in (
                "device", "offline", "unauthorized", "bootloader"):
            rows.append((parts[0], parts[1]))
    return rows


def parse_port(serial: str) -> int | None:
    """The TCP port in `127.0.0.1:16416`, or None for a USB serial."""
    text = str(serial or "").strip()
    if ":" not in text:
        return None
    tail = text.rsplit(":", 1)[1]
    return int(tail) if tail.isdigit() and 1 <= int(tail) <= 65535 else None


def parse_size(text: str) -> tuple[int, int] | None:
    """The drawable size: an override wins, because that is what is drawn."""
    override = physical = None
    for line in (text or "").splitlines():
        if ":" not in line:
            continue
        label, value = line.split(":", 1)
        try:
            width, height = value.strip().lower().split("x", 1)
            pair = (int(width), int(height))
        except ValueError:
            continue
        if label.strip().lower().startswith("override"):
            override = pair
        elif label.strip().lower().startswith("physical"):
            physical = pair
    return override or physical


def parse_density(text: str) -> int | None:
    """`wm density`, preferring an override over the physical value."""
    override = physical = None
    for line in (text or "").splitlines():
        match = re.search(r"(\d{2,4})", line)
        if match is None:
            continue
        value = int(match.group(1))
        if "override" in line.lower():
            override = value
        elif "physical" in line.lower():
            physical = value
        elif "density" in line.lower():
            physical = value
    return override or physical


def parse_rotation(text: str) -> int | None:
    """A rotation in 0..3, or None when the device did not answer."""
    text = text or ""
    match = re.search(r"SurfaceOrientation\s*[:=]\s*([0-3])", text, re.I)
    if match:
        return int(match.group(1))
    match = re.search(r"mRotation\s*[:=]\s*([0-3])", text, re.I)
    if match:
        return int(match.group(1))
    match = re.search(r"ROTATION_(0|90|180|270)", text)
    if match:
        return {"0": 0, "90": 1, "180": 2, "270": 3}[match.group(1)]
    match = re.search(r"^\s*([0-3])\s*$", text.strip())
    return int(match.group(1)) if match else None


def parse_mumu_config_ports(text: str) -> list[int]:
    """Forwarded host ports from MuMu's `vm_config.json` (`port_forward`).

    MuMu 12 / Nx do not report `adb_port` in `MuMuManager info`: the adb port
    lives in each instance's `configs/vm_config.json` as
    `port_forward.<name>.host_port` (16384 for instance 0, 17422, 19480...).
    """
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return []
    ports: list[int] = []

    def add(value):
        if isinstance(value, str) and value.isdigit():
            value = int(value)
        if isinstance(value, int) and not isinstance(value, bool)                 and 1 <= value <= 65535 and value not in ports:
            ports.append(value)

    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "host_port":
                    add(child)
                else:
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(data)
    return ports


def parse_mumu_ports(text: str) -> list[int]:
    """adb_port values from `MuMuManager info -v all`, running first."""
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return []
    rows = []

    def walk(value):
        if isinstance(value, dict):
            port = value.get("adb_port")
            if isinstance(port, str) and port.isdigit():
                port = int(port)
            if isinstance(port, int) and 1 <= port <= 65535:
                started = str(value.get("is_android_started", "")).lower()
                rows.append((started != "false", port))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(data)
    rows.sort(key=lambda row: not row[0])
    ports = []
    for _started, port in rows:
        if port not in ports:
            ports.append(port)
    return ports


def parse_bluestacks_ports(text: str) -> list[int]:
    """ADB ports from bluestacks.conf, status first when both are present."""
    found = []
    for line in (text or "").splitlines():
        match = re.search(r"bst\.instance\.[^.]+\.(?:status\.)?adb_port\s*=\s*\"?(\d{2,5})",
                          line, re.I)
        if match:
            found.append((bool(re.search(r"\.status\.adb_port", line, re.I)),
                          int(match.group(1))))
    found.sort(key=lambda row: not row[0])
    ports = []
    for _live, port in found:
        if 1 <= port <= 65535 and port not in ports:
            ports.append(port)
    return ports


def parse_ldplayer_ports(text: str) -> list[int]:
    """ADB ports from an LDPlayer VM config, if the file has one."""
    ports = []
    for match in re.finditer(r"(?im)^\s*\"?adb_port\"?\s*[:=]\s*\"?(\d{2,5})", text or ""):
        port = int(match.group(1))
        if 1 <= port <= 65535 and port not in ports:
            ports.append(port)
    return ports


def read_text(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def run_hidden(argv, timeout: float = 8.0) -> tuple[int, str]:
    try:
        done = subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout, errors="replace",
                              **hidden_kwargs())
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.SubprocessError) as error:
        return 1, "%s: %s" % (type(error).__name__, error)


def emulator_ports(spec: Emulator, exists=os.path.isfile,
                   run=run_hidden, reader=read_text) -> list[int]:
    """A live port from the manager/config, then the documented fallbacks."""
    ports: list[int] = []
    if spec.key == "mumu":
        # The instance configs carry the real forwarded ports for MuMu 12 and
        # Nx; they are read first because the Nx manager prints no adb_port.
        for path in spec.config_paths:
            text = reader(path)
            if text:
                ports.extend(parse_mumu_config_ports(text))
        for manager in spec.manager_paths:
            if not exists(manager):
                continue
            code, text = run([manager, "info", "-v", "all"])
            if code == 0:
                ports.extend(parse_mumu_ports(text))
            break
        if not ports:
            # A MuMu instance that is running but has no forwarded port in
            # its config yet still listens on the documented defaults.
            ports.extend(spec.ports or mumu_ports())
    elif spec.key == "bluestacks":
        for path in spec.config_paths:
            text = reader(path)
            if text:
                ports.extend(parse_bluestacks_ports(text))
                if ports:
                    break
        ports.extend(spec.ports)
    elif spec.key == "ldplayer":
        for path in spec.config_paths:
            text = reader(path)
            if text:
                ports.extend(parse_ldplayer_ports(text))
                if ports:
                    break
        ports.extend(spec.ports)
    unique = []
    for port in ports:
        if port not in unique:
            unique.append(port)
    return unique


class Adb:
    """Small one-shot adb wrapper. Every call is hidden and timeout-bounded."""

    def __init__(self, path: str, run=run_hidden, timeout: float = 6.0):
        self.path = path
        self.run_hidden = run
        self.timeout = timeout

    def run(self, *args, timeout: float | None = None) -> tuple[int, str]:
        return self.run_hidden([self.path, *args],
                               timeout=timeout or self.timeout)

    def state(self, serial: str) -> str:
        code, text = self.run("-s", serial, "get-state")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        state = lines[-1] if lines else ""
        return state if state in (
            "device", "offline", "unauthorized", "bootloader") else "absent"

    def connect(self, serial: str) -> bool:
        code, _text = self.run("connect", serial)
        return code == 0

    def devices(self) -> list[tuple[str, str]]:
        _code, text = self.run("devices")
        return parse_devices(text)

    def shell(self, serial: str, *args) -> str:
        code, text = self.run("-s", serial, "shell", *args)
        return text if code == 0 else ""


@dataclass(frozen=True)
class DeviceInfo:
    """Everything one adb serial can say about itself without a game.

    The optional fields let `vanta doctor` report a half-answered device
    instead of turning a missing `wm density` into a traceback. `setup` uses
    `read_device(strict=True)`, so a profile is never saved with a guess.
    """

    serial: str
    state: str
    source: str
    adb: str
    model: str | None = None
    width: int | None = None
    height: int | None = None
    dpi: int | None = None
    rotation: int | None = None
    port: int | None = None

    @property
    def resolution(self) -> tuple[int, int] | None:
        if self.width is None or self.height is None:
            return None
        return (self.width, self.height)

    def as_profile(self, lang: str = "en") -> profiles.DeviceProfile:
        missing = []
        if self.resolution is None:
            missing.append("resolución no respondida" if lang == "es"
                           else "resolution did not answer")
        if self.dpi is None:
            missing.append("dpi no respondido" if lang == "es"
                           else "dpi did not answer")
        if self.rotation is None:
            missing.append("rotación no respondida" if lang == "es"
                           else "rotation did not answer")
        if missing:
            raise RuntimeError("; ".join(missing))
        return profiles.DeviceProfile(
            serial=self.serial, source=self.source, adb=self.adb,
            width=self.width, height=self.height, dpi=self.dpi,
            rotation=self.rotation)


def _rotation(adb: Adb, serial: str) -> int | None:
    rotation = parse_rotation(adb.shell(serial, "dumpsys", "input"))
    if rotation is None:
        rotation = parse_rotation(
            adb.shell(serial, "settings", "get", "system", "user_rotation"))
    return rotation


def read_device(adb: Adb, serial: str, source: str = "generic",
                lang: str = "en", strict: bool = True) -> DeviceInfo:
    """Read model, live geometry and rotation from one serial.

    This is deliberately one adb shell command at a time, all hidden by the
    caller's `run_hidden`; it never connects, focuses or starts anything.
    """
    model = adb.shell(serial, "getprop", "ro.product.model").strip()
    if not model:
        model = adb.shell(serial, "getprop", "ro.product.manufacturer").strip()
    size = parse_size(adb.shell(serial, "wm", "size"))
    density = parse_density(adb.shell(serial, "wm", "density"))
    rotation = _rotation(adb, serial)
    if strict:
        if size is None:
            raise RuntimeError("wm size no respondió; el dispositivo no dio resolución"
                               if lang == "es" else
                               "wm size did not answer; the device gave no resolution")
        if density is None:
            raise RuntimeError("wm density no respondió; el dispositivo no dio dpi"
                               if lang == "es" else
                               "wm density did not answer; the device gave no dpi")
        if rotation is None:
            raise RuntimeError("rotación no respondida; el dispositivo no dio una orientación real"
                               if lang == "es" else
                               "rotation did not answer; the device gave no orientation")
    return DeviceInfo(
        serial=serial, state="device", source=source, adb=adb.path,
        model=model or None,
        width=size[0] if size else None, height=size[1] if size else None,
        dpi=density, rotation=rotation, port=parse_port(serial))


def list_devices(adb: Adb, source: str = "generic", accept=None,
                 lang: str = "en") -> list[DeviceInfo]:
    """Every online device adb already lists, with its live geometry.

    `adb devices` is always the first command; no port is guessed here. A
    half-answered device remains in the list with its missing field None, so
    the doctor can say which command failed.
    """
    found = []
    for serial, state in adb.devices():
        if state != "device" or (accept is not None and not accept(serial)):
            continue
        try:
            found.append(read_device(adb, serial, source, lang=lang,
                                     strict=False))
        except (OSError, RuntimeError, ValueError):
            found.append(DeviceInfo(serial=serial, state=state, source=source,
                                    adb=adb.path, port=parse_port(serial)))
    return found


def running_processes(names) -> set[str] | None:
    """Lowercased names from `names` that are running, or None if unknown.

    `psutil` ships with the app environment; when it is absent (a bare source
    checkout on Linux) this returns None instead of guessing, and discovery
    keeps working without it. No process is started or focused.
    """
    wanted = {str(name).lower() for name in names if name}
    if not wanted:
        return None
    try:
        import psutil
    except ImportError:
        return None
    found: set[str] = set()
    try:
        for process in psutil.process_iter(["name"]):
            name = str(process.info.get("name") or "").lower()
            if name in wanted:
                found.add(name)
    except Exception:       # a process that vanishes mid-listing is not fatal
        return None
    return found


def listen_ports_of(names, processes=None) -> list[int]:
    """Localhost TCP ports listened on by the named processes, best effort.

    A MuMu instance that forwards ADB to a port its config does not list
    yet (or a second instance) still owns a listening loopback port on its
    own PID. Reading it gives discovery a real candidate to `adb connect`
    without guessing or scanning the whole range.
    """
    wanted = {str(name).lower() for name in names if name}
    if not wanted:
        return []
    if processes is None:
        try:
            import psutil
        except ImportError:
            return []
        try:
            processes = list(psutil.process_iter(["name"]))
        except Exception:
            return []
    ports: list[int] = []
    for process in processes:
        try:
            name = str(process.info.get("name") or "").lower()
        except Exception:
            continue
        if name not in wanted:
            continue
        connections = getattr(process, "net_connections", None)
        if connections is None:
            continue
        try:
            rows = connections(kind="tcp") or []
        except Exception:
            continue
        for conn in rows:
            try:
                if getattr(conn, "status", "") != "LISTEN":
                    continue
                port = int(conn.laddr.port)
            except (AttributeError, TypeError, ValueError):
                continue
            if port not in ports:
                ports.append(port)
    return ports


def _classify_source(serial: str, model: str | None, hint: str | None,
                     specs, running=None) -> str:
    """The most specific profile that can explain a serial.

    Exact emulator serials beat shared TCP ports (BlueStacks and LDPlayer both
    use 5554/5555). Among profiles that declare the same port, the adb copy
    that found the device wins, then the one whose process is actually running.
    Model text is a conservative hint; anything else is generic. Nothing is
    invoked here: this is a name decision only.
    """
    # `running_processes` lowercases; a caller may not (tests, a report).
    running = {name.lower() for name in running} if running else running
    for spec in specs:
        if serial in spec.serials:
            return spec.key
    port = parse_port(serial)
    if port is not None:
        # The emulator port tables are loopback conventions. A Wi-Fi phone at
        # 192.168.1.50:5555 must stay generic, never become BlueStacks.
        host = serial.rsplit(":", 1)[0].strip("[]") if ":" in serial else ""
        if host not in emulators.LOOPBACK_HOSTS:
            port = None
    if port is not None:
        candidates = [spec for spec in specs if port in spec.ports]
        if len(candidates) == 1:
            # A port only one profile declares is that profile's, no hint or
            # process needed. Two profiles on one port (5555) is the shared
            # case, and the table decides it, not a second list of numbers.
            return candidates[0].key
        if hint:
            for spec in candidates:
                if spec.key == hint:
                    return spec.key
        if running:
            for spec in candidates:
                if any(name.lower() in running for name in spec.processes):
                    return spec.key
            # A port is only evidence for an emulator that is running. MuMu 15
            # answers on 5555 as well as on its manager port, so an idle
            # BlueStacks profile used to claim a running MuMu device.
            active = [spec for spec in specs
                      if any(name.lower() in running
                             for name in spec.processes)]
            if len(active) == 1:
                return active[0].key
        if candidates:
            # 5555 is BlueStacks, LDPlayer and MuMu 15 at once, and nothing
            # says whose device this is: name the transport, not a guess.
            return "usb" if _is_usb(serial) else "generic"
    try:
        found = emulators.profile_for_model(model, emulators.load_profiles())
    except emulators.EmulatorConfigError:
        found = None
    if found is not None:
        return found.key
    return "usb" if _is_usb(serial) else "generic"


def _with_source(info: DeviceInfo, source: str) -> DeviceInfo:
    return DeviceInfo(
        serial=info.serial, state=info.state, source=source, adb=info.adb,
        model=info.model, width=info.width, height=info.height,
        dpi=info.dpi, rotation=info.rotation, port=info.port)


def _same_path(left: str | None, right: str | None) -> bool:
    """Two spellings of one file (`C:\\x` and `/c/x`) are the same binary."""
    if not left or not right:
        return False
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(
        os.path.abspath(right))


def choose_adb(env=None, exists=os.path.isfile, which=shutil.which,
               specs=None, running=None) -> tuple[str | None, str]:
    """One adb binary and the profile key it belongs to.

    Querying every installed adb restarts the adb server whenever two builds
    differ (MuMu 1.0.41 against BlueStacks 1.0.36, measured), which is slow
    and can drop a live session's shell. So one binary is chosen:

    1. `VANTA_ADB` or the system adb, the operator's explicit choice;
    2. the emulator whose declared process is running;
    3. the first installed emulator adb, then any other installed copy.

    Every other source is still reachable through `adb connect` on its port.
    """
    env = os.environ if env is None else env
    specs = list(specs if specs is not None else emulator_specs(env))
    installed = []
    for spec in specs:
        adb_path = find_adb(spec, exists=exists)
        if adb_path:
            installed.append((adb_path, spec))
    if running is None:
        running = running_processes(
            [name for _path, spec in installed for name in spec.processes])
    # The emulator that is actually running ships the adb that talks to it.
    # A system adb (scrcpy, platform-tools, a different emulator's copy)
    # is another build: it restarts the server and does not see MuMu's
    # ports. It is only picked when no running emulator owns an adb.
    if running:
        for adb_path, spec in installed:
            if any(name.lower() in running for name in spec.processes):
                return adb_path, spec.key
    system = system_adb(env, which=which, exists=exists)
    if system:
        return system, "path"
    if installed:
        return installed[0][0], installed[0][1].key
    return None, "missing"


def running_emulator(env=None, specs=None, running=None,
                     which=shutil.which, exists=os.path.isfile):
    """The label of the emulator process that is running, or None.

    MuMu open with the Android instance still booting is not "not
    installed": it is an emulator that is running and has no adb device
    yet. This helper names it for that message.
    """
    env = os.environ if env is None else env
    specs = list(specs if specs is not None else emulator_specs(env))
    if running is None:
        running = running_processes(
            [name for spec in specs for name in spec.processes]) or set()
    if not running:
        return None
    lower = {name.lower() for name in running}
    for spec in specs:
        if any(name.lower() in lower for name in spec.processes):
            return spec.label
    return None


def discover(env=None, exists=os.path.isfile, which=shutil.which,
             run=run_hidden, reader=read_text, port_open=None,
             specs=None, probe_ports: bool = True,
             running=None, adb_path: str | None = None,
             light: bool = False) -> list[DeviceInfo]:
    """Inventory every currently-online device with one adb.

    `adb devices` is issued before any port guess, on the single adb chosen by
    `choose_adb`. Its connected serials are classified by the profile table,
    read for model/geometry, and kept in one map. Only profiles with no
    matching online serial are allowed to probe their known ports afterwards,
    and every probe goes through the same adb with `adb connect`.
    """
    env = os.environ if env is None else env
    port_open = port_open or _open_port
    specs = list(specs if specs is not None else emulator_specs(env))
    # One process scan, shared with adb selection: a running emulator is the
    # strongest hint for an otherwise ambiguous port such as 5554/5555.
    # `None` means "not computed yet"; an empty set is a real answer.
    if running is None:
        running = running_processes(
            [name for spec in specs for name in spec.processes])
    if adb_path is None:
        adb_path, hint = choose_adb(env, exists=exists, which=which, specs=specs,
                                    running=running)
    else:
        hint = None
    if adb_path is None:
        return []
    # Whose adb this is, however it was chosen: `VANTA_ADB` pointing at MuMu's
    # own adb still says MuMu, and that is the strongest hint a shared port
    # (5555 is MuMu 15 and BlueStacks) can get.
    owners = [spec.key for spec in specs
              if _same_path(find_adb(spec, exists=exists), adb_path)]
    # Two profiles can ship the same adb copy (or tests share one); only a
    # unique owner is evidence for one of them.
    hint = owners[0] if len(owners) == 1 else hint
    adb = Adb(adb_path, run=run)
    found: dict[str, DeviceInfo] = {}
    for serial, state in adb.devices():
        if state != "device":
            continue
        # A light inventory (the interactive path) only needs to know which
        # serial is online and whose it is: model/size/dpi/rotation would cost
        # four more subprocesses per device and are not used there.
        info = (DeviceInfo(serial=serial, state=state, source="generic",
                           adb=adb.path, port=parse_port(serial))
                if light else
                read_device(adb, serial, "generic", strict=False))
        source = _classify_source(serial, info.model, hint, specs, running)
        found[serial] = _with_source(info, source)
    if not probe_ports:
        # Two serials of one boot can still arrive here (a second `adb
        # connect` from an earlier run), and the interactive path must not
        # pick the wrong one. Only pay for the identity read when it matters.
        return _one_per_device(adb, found, specs, running, hint=hint,
                               exists=exists, run=run, reader=reader,
                               light=True)
    for spec in specs:
        if any(info.source == spec.key for info in found.values()):
            continue
        ports = emulator_ports(spec, exists=exists, run=run, reader=reader)
        if spec.key == "mumu" and running:
            lower = {str(name).lower() for name in running}
            if any(name.lower() in lower for name in spec.processes):
                # A live MuMu instance may forward ADB to a port that is not
                # in its config yet. Its own listening loopback ports are the
                # strongest real candidates after the declared ones.
                for port in listen_ports_of(spec.processes):
                    if port not in ports:
                        ports = ports + [port]
        allowed = set(spec.serials)
        allowed.update("127.0.0.1:%d" % port for port in ports)
        serial = first_serial(
            adb, ports=ports, serials=spec.serials,
            accept=lambda value, spec=spec, allowed=allowed: (
                value in allowed or _belongs_to(spec, value)),
            port_open=port_open)
        if serial is None:
            continue
        # A serial `adb devices` already returned has an owner from the first
        # classification. A fallback probing a shared port (5555 is both
        # BlueStacks and LDPlayer) must never relabel it.
        if serial in found:
            continue
        info = read_device(adb, serial, spec.key, strict=False)
        source = _classify_source(serial, info.model, spec.key, specs, running)
        if source != spec.key:
            # A live manager/config port is not necessarily in `spec.ports`
            # (MuMuManager can report 17000, for example). It is still this
            # profile's port if it came from this fallback. Never relabel an
            # exact serial another profile owns (LDPlayer's emulator-5554).
            if any(serial in other.serials for other in specs
                   if other.key != spec.key):
                continue
            if parse_port(serial) not in ports:
                continue
        found[serial] = _with_source(info, spec.key)

    return _one_per_device(adb, found, specs, running, hint=hint,
                           exists=exists, run=run, reader=reader)


def _one_per_device(adb: Adb, found: dict[str, DeviceInfo], specs,
                    running=None, hint: str | None = None,
                    exists=os.path.isfile, run=run_hidden,
                    reader=read_text,
                    light: bool = False) -> list[DeviceInfo]:
    """Collapse several serials that are the same Android boot.

    MuMu 15 listens on both its manager port and 5555. If both were already
    connected, `adb devices` lists them twice and one of them may read as
    BlueStacks because of the shared port. The boot id is the device; which
    serial represents it is decided without relying on `adb devices` order or
    on `psutil` being installed: the chosen emulator's own manager/config
    port wins, then a running process, then the USB spelling over a TCP one.

    The light inventory (the Settings page) gets the same ranking without the
    per-serial shell call: the best serial is first, so its caller picks it.
    """
    if len(found) < 2:
        return list(found.values())
    declared: dict[str, set[int]] = {}
    if light:
        return sorted(
            found.values(), reverse=True,
            key=lambda info: _serial_rank(info, specs, running, hint, declared,
                                          exists, run, reader))
    kept: dict[str, DeviceInfo] = {}
    for info in found.values():
        identity = adb.shell(info.serial, "cat",
                             "/proc/sys/kernel/random/boot_id").strip()
        key = identity or info.serial
        other = kept.get(key)
        if other is None or _better_serial(info, other, specs, running, hint,
                                           declared, exists, run, reader):
            kept[key] = info
    # Sorted, not insertion order: when `boot_id` cannot be read, one serial
    # per device is still not enough to know which spelling is the right one.
    return sorted(kept.values(), reverse=True,
                  key=lambda info: _serial_rank(info, specs, running, hint,
                                                declared, exists, run, reader))


def _better_serial(info: DeviceInfo, other: DeviceInfo, specs, running,
                   hint, declared, exists, run, reader) -> bool:
    """True when `info` is the better spelling of the same device."""
    mine = _serial_rank(info, specs, running, hint, declared, exists, run,
                        reader)
    theirs = _serial_rank(other, specs, running, hint, declared, exists, run,
                          reader)
    return mine > theirs


def _serial_rank(info: DeviceInfo, specs, running, hint, declared, exists,
                 run, reader) -> tuple:
    """Bigger is better; every component is independent of adb's order."""
    own_port = unique_port = False
    if info.port is not None:
        owners = []
        for spec in specs:
            if spec.key not in declared:
                declared[spec.key] = set(
                    emulator_ports(spec, exists=exists, run=run, reader=reader))
            if info.port in declared[spec.key]:
                owners.append(spec.key)
        # MuMu 15 answers on its own 16384 and on the shared 5555; the serial
        # only one profile declares is the better spelling of that boot.
        unique_port = len(owners) == 1
        own_port = bool(hint) and owners == [hint]
    return (own_port, unique_port, _source_runs(info.source, specs, running),
            _is_usb(info.serial))


def _source_runs(source: str, specs, running) -> bool:
    if not running:
        return False
    running = {name.lower() for name in running}
    for spec in specs:
        if spec.key == source:
            return any(name.lower() in running for name in spec.processes)
    return False


def first_serial(adb: Adb, ports=(), serials=(), accept=None,
                 port_open=None) -> str | None:
    """The first serial that answers, without assuming one port."""
    for serial in serials:
        if not accept or accept(serial):
            if adb.state(serial) == "device":
                return serial
    for port in ports:
        if port_open is not None and not port_open(port):
            continue
        serial = "127.0.0.1:%d" % int(port)
        if not accept or accept(serial):
            adb.connect(serial)
            if adb.state(serial) == "device":
                return serial
    for serial, state in adb.devices():
        if state == "device" and (accept is None or accept(serial)):
            return serial
    return None


def _open_port(port: int, timeout: float = MUMU_PROBE_TIMEOUT) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _is_usb(serial: str) -> bool:
    return ":" not in serial and not serial.startswith("emulator-")


def _belongs_to(spec: Emulator, serial: str) -> bool:
    """A serial the profile already names, or a port it declares."""
    if serial in spec.serials:
        return True
    if ":" in serial:
        host = serial.rsplit(":", 1)[0].strip("[]")
        if host not in emulators.LOOPBACK_HOSTS:
            # A phone at 192.168.1.50:5555 shares the number, not the owner.
            return False
    port = parse_port(serial)
    return port is not None and port in spec.ports


def _save_info(info: DeviceInfo, folder: str | None,
               lang: str = "en") -> profiles.DeviceProfile:
    profile = info.as_profile(lang)
    path = profiles.save_profile(profile, folder)
    print("  adb      %s" % info.adb)
    print("  serial   %s" % profile.serial)
    if lang == "es":
        print("  modelo   %s" % (info.model or "sin modelo"))
        print("  puerto   %s" % (str(info.port) if info.port else "USB"))
        print("  pantalla %s · %d dpi · rotación %d" % (
            profile.resolution, profile.dpi, profile.rotation))
        print("  escala   x=%.6f y=%.6f" % profile.scale)
        print("  perfil   %s" % path)
        problem = profiles.resolution_problem(profile.width, profile.height)
        if problem:
            print("  AVISO    %s" % problem)
    else:
        print("  model    %s" % (info.model or "no model"))
        print("  port     %s" % (str(info.port) if info.port else "USB"))
        print("  screen   %s · %d dpi · rotation %d" % (
            profile.resolution, profile.dpi, profile.rotation))
        print("  scale    x=%.6f y=%.6f" % profile.scale)
        print("  profile  %s" % path)
        problem = profiles.resolution_problem(profile.width, profile.height)
        if problem:
            print("  WARNING  %s" % problem)
    return profile


def _profile_hint(error) -> tuple[str, str]:
    return (
        ("no se pudo escribir el perfil: revisa permisos o VANTA_PROFILE_DIR"
         if isinstance(error, OSError) else
         "revisa la resolución, el dpi y la rotación con adb shell"),
        ("the profile could not be written: check permissions or VANTA_PROFILE_DIR"
         if isinstance(error, OSError) else
         "check resolution, dpi and rotation with adb shell"))


def detect(env=None, exists=os.path.isfile, which=shutil.which,
           run=run_hidden, reader=read_text, port_open=_open_port,
           folder: str | None = None, lang: str = "en") -> int:
    """Find every currently-online device and save its profile.

    `adb devices` comes first, on one adb; then the manager/config port and
    the documented fallbacks, for a profile that has no online serial. Every
    complete device is saved, and a resolution outside the supported table is
    reported here instead of being discovered later by `--check`. Nothing is
    launched and no click is requested.
    """
    env = os.environ if env is None else env
    try:
        specs = emulator_specs(env)
    except emulators.EmulatorConfigError as error:
        print("No se pudo cargar config/emulators.toml: %s" % error
              if lang == "es" else
              "Could not load config/emulators.toml: %s" % error)
        return 4
    adb_path, chosen = choose_adb(env, exists=exists, which=which, specs=specs)
    for spec in specs:
        found = find_adb(spec, exists=exists)
        if found and _same_path(found, adb_path):
            print("%s: %s (elegido)" % (spec.label, found) if lang == "es"
                  else "%s: %s (selected)" % (spec.label, found))
        elif found:
            print("%s: %s" % (spec.label, found))
        else:
            print("%s: adb no encontrado" % spec.label
                  if lang == "es" else "%s: adb not found" % spec.label)
    if adb_path and chosen not in [spec.key for spec in specs]:
        # When VANTA_ADB points at one profile's own adb, that profile's line
        # already says "elegido"; do not claim a second, generic owner.
        owned = any(_same_path(find_adb(spec, exists=exists), adb_path)
                    for spec in specs)
        if not owned:
            print("USB/genérico: %s (elegido)" % adb_path if lang == "es"
                  else "USB/generic: %s (selected)" % adb_path)
    found_any_adb = bool(adb_path)

    infos = discover(env=env, exists=exists, which=which, run=run,
                     reader=reader, port_open=port_open, specs=specs,
                     adb_path=adb_path)
    profile_error = ""
    profile_hint = ("", "")
    saved = 0
    for info in infos:
        try:
            _save_info(info, folder, lang)
            saved += 1
        except (OSError, RuntimeError, ValueError) as error:
            profile_error = str(error)
            profile_hint = _profile_hint(error)
            print("  no se pudo guardar el perfil: %s" % error
                  if lang == "es" else
                  "  could not save the profile: %s" % error)
    if saved:
        return 0

    if profile_error:
        print("El dispositivo respondió, pero no se pudo guardar el perfil: %s"
              % profile_error if lang == "es" else
              "The device answered, but the profile could not be saved: %s"
              % profile_error)
        print("  " + profile_hint[0 if lang == "es" else 1])
        return 4
    if not found_any_adb:
        print("No hay adb: ni en los emuladores ni en el sistema." if lang == "es"
              else "No adb found in the emulators or the system.")
        print(NO_ADB_HINT[lang if lang in NO_ADB_HINT else "en"])
        return 4
    print("No respondió ningún dispositivo. Inicia el emulador y activa ADB, "
          "o conecta el teléfono con depuración USB." if lang == "es" else
          "No device answered. Start the emulator with ADB enabled, or connect "
          "the phone with USB debugging.")
    return 4


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta setup",
        description="Find MuMu, BlueStacks, LDPlayer or a USB phone and save "
                    "one profile per device. Starts nothing and opens no window.")
    parser.add_argument("--lang", choices=("es", "en"), default="en")
    parser.add_argument("--profile-dir", default=None,
                        help="write profiles here instead of the local Vanta folder")
    args = parser.parse_args(argv)
    try:
        # Keep the same UTF-8 contract as `vanta doctor` when output is
        # redirected on Windows.
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    print(format.banner("setup"))
    if args.profile_dir:
        os.environ["VANTA_PROFILE_DIR"] = args.profile_dir
    try:
        return detect(folder=args.profile_dir, lang=args.lang)
    except KeyboardInterrupt:
        print("cancelado" if args.lang == "es" else "cancelled")
        return 130


if __name__ == "__main__":
    sys.exit(main())
