"""The live route: a real frame in, real touches out, and guards around both.

Capture is replaceable on its own:

* `ScrcpySource` starts headless scrcpy and reads its growing recording.
* `WindowSource` captures the MuMu window's client area with `mss`.
* `AdbSource` captures the device framebuffer (`screencap`), which is exact
  but too slow to be the live default; it is the measured last resort.

`SceneReader` reads the map from the same frame (floor, walls, bushes and
the objective the mode names), so a playstyle can use cover and walk around
a wall instead of into it.
* `AdbDevice` (already in `input.py`) keeps one `adb shell` open and streams
  swipes and taps down it.

The safety is not a warning in a file: a live run is *shadow* by default, the
brain only sends input while `StageManager` says a match is on screen, the
device is wrapped in an `InputPolicy` that can be told to allow only attacks,
and the session ends on its own when the player bar is lost for two seconds.

    python -m vanta.live --check
    python -m vanta.live --shot frame.png
    python -m vanta.live --shadow 20
    python -m vanta.live --live 20 --arm --allow attack

Nothing here reads or writes the game's memory or files. It is a screen and a
finger, which is why `HACKING.AGENTS.md` applies to the tooling around it and
not to a client patch.

Every preflight line also carries the next step for it: `NOT READY` on its own
is a verdict, and the day a run fails at the capture the only useful thing is
which knob to turn. The checks name the failure, the hint names the fix, and
`--json` carries both.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass

from . import brawler_styles, format, profiles, report
from . import playstyle_options as option_store
from .adbports import MUMU_PROBE_TIMEOUT, mumu_serials
from .adbports import mumu_ports as _mumu_ports
from .classical import ClassicalProjectileDetector
from .dpi import aware as _dpi_aware
from .farm import FarmCycle
from .framehealth import (
    CAPTURE_MIN_SHORT_SIDE,
    FrameGuard,
    FrozenScreen,
    black_reason,
    min_short_side_for_device,
    parse_foreground_package,
    relaunch_decision,
    trim_letterbox,
)
from .fullauto import (
    CycleState,
    MenuActions,
    MenuLayout,
    NodeHysteresis,
    RotatingEventLog,
    Screen,
    ScreenVision,
)
from .gate import GEOMETRY_MISMATCH, OK, is_match
from .hud import HudLayout, HudReader, match_signals
from .input import AdbDevice, hidden_kwargs
from .livebench import dump_bench, measure_input, parse_duration, run_live_bench
from .loop import Bot, GeometryError
from .match_gate import consecutive as gate_frames
from .model import MODEL_DIR, CompositeDetector, load_into, load_model, model_classes, resolve_model
from .projectiles import load_config
from .purchaseguard import TapGuard
from .pyla import apply_dodge_config, apply_playstyle_options, resolve_path
from .recovery import SessionRecovery
from .resources import app_data_dir, asset_path, load_settings, logs_dir
from .runtime import available_devices
from .sandbox import load
from .scene import SceneDetector
from .scrcpy import scrcpy_argv
from .scrcpy_control import ScrcpyControl, ScrcpyControlError
from .screenvision import Bar, BarDetector, describe, find_bars, find_enemy_bars, pick_player
from .session_lock import SessionLock, active_session, describe_session
from .sourcehealth import (
    WARMUP_MAX_BAD_PCT,
    WARMUP_MIN_FPS,
    SwitchingSource,
    WatchdogSource,
    warmup_verdict,
)
from .stage import Stage, StageManager
from .vision import LIVE_CLASSES
from .vision_pipeline import VisionPipeline

# Kept as a public name for the live contract tests and callers that imported
# the search list from this module before it moved next to the other ports.
mumu_ports = _mumu_ports

PACKAGE = "com.supercell.brawlstars"
DEFAULT_MANAGER = r"C:\Program Files\Netease\MuMuPlayer\nx_main\MuMuManager.exe"
# Auto by default: Brawl Ball and Gem Grab are the two modes the scene
# reader actually sees, and anything else falls back to a fight-first mode.
# A safe or a zone is still invisible, so Heist and Hot Zone are never
# guessed from a pixel.
LIVE_MODE = "auto"

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PLAYSTYLE = os.path.join(HERE, "..", "..", "playstyles", "universal.pyla")

# Two player candidates within this many pixels are the same object.
ANCHOR_TOLERANCE = 20.0


def anchor_choice(anchor, raw):
    """The camera anchor always wins; the raw pick is only a witness.

    `anchor` is the bar the camera-band check accepted (a Rect) and `raw` is
    `pick_player` on the unfiltered bar list (a Bar, often a bottom HUD
    button).  Returns `(winner, disagreed)`: the winner is the anchor or
    None, never the raw pick.  A raw pick the anchor rejected counts as a
    disagreement, because the two candidates are different objects.
    """
    if anchor is None:
        return None, raw is not None
    if raw is None:
        return anchor, False
    dx = abs(anchor.center[0] - raw.rect.center[0])
    dy = abs(anchor.center[1] - raw.rect.center[1])
    return anchor, bool(dx > ANCHOR_TOLERANCE or dy > ANCHOR_TOLERANCE)

# One `find_tools` result per manager, kept for a moment (see `find_tools`).
_TOOLS_CACHE: dict = {}
_TOOLS_TTL = 2.0


def _tools_key(manager: str | None) -> tuple:
    """What a cached `find_tools` answer belongs to: the manager and the env."""
    return (manager or "", os.environ.get("VANTA_ADB", ""),
            os.environ.get("VANTA_ADB_SERIAL", ""),
            os.environ.get("VANTA_MUMU_MANAGER", ""),
            os.environ.get("VANTA_SCRCPY", ""))


def tools_cached(manager: str | None = None) -> Tools | None:
    """The last `find_tools` answer, or None when nothing is cached.

    A page that paints must not run the manager query: it paints with this
    and asks `find_tools` from a worker.
    """
    cached = _TOOLS_CACHE.get(_tools_key(manager))
    return cached[1] if cached is not None else None


# ---------------------------------------------------------------- tooling
@dataclass
class Tools:
    """Where adb and the MuMu manager are, and which serial to talk to."""

    manager: str | None = None
    adb: str | None = None
    serial: str | None = None
    how: str = "missing"
    scrcpy: str | None = None
    port_how: str = "unknown"
    profile: profiles.DeviceProfile | None = None
    window: str | None = None

    @property
    def ready(self) -> bool:
        return bool(self.adb)


def _manager_info(manager: str, index: int = 0, timeout: float = 8.0) -> dict:
    try:
        done = subprocess.run([manager, "info", "-v", str(index)],
                              capture_output=True, text=True, timeout=timeout,
                              errors="replace", **hidden_kwargs())
        data = json.loads(done.stdout or "{}")
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def _manager_instances(manager: str, timeout: float = 8.0) -> list[dict]:
    """Every instance the manager knows, including one that is not index 0.

    `info -v all` is the documented multi-instance query. A manager that only
    answers for one index still gives the single dict the old code read.
    """
    try:
        done = subprocess.run([manager, "info", "-v", "all"],
                              capture_output=True, text=True, timeout=timeout,
                              errors="replace", **hidden_kwargs())
        data = json.loads(done.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        data = None
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        if any(key in data for key in ("adb_port", "index", "is_android_started")):
            return [data]
        nested = [item for item in data.values() if isinstance(item, dict)]
        if nested:
            return nested
    single = _manager_info(manager, 0, timeout)
    return [single] if single else []


def _manager_serial(manager: str) -> str | None:
    """The running instance's adb serial, from the manager, or None."""
    instances = _manager_instances(manager)
    # A stopped instance can still publish its old adb_port. Selecting it
    # would make --check race a socket that no Android is listening on.
    candidates = [item for item in instances
                  if str(item.get("is_android_started", "")).lower() != "false"]
    candidates.sort(
        key=lambda item: str(item.get("is_android_started", "")).lower() != "true")
    for info in candidates:
        port = info.get("adb_port")
        if isinstance(port, str) and port.isdigit():
            port = int(port)
        if isinstance(port, int) and 1 <= port <= 65535:
            host = str(info.get("adb_host_ip") or "127.0.0.1")
            if host in ("0.0.0.0", "::"):
                host = "127.0.0.1"
            return "%s:%d" % (host, port)
    return None


def _run_hidden(argv, timeout: float = 8.0) -> tuple[int, str]:
    try:
        done = subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout, errors="replace",
                              **hidden_kwargs())
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.SubprocessError) as error:
        return 1, "%s: %s" % (type(error).__name__, error)


def _profile_window(source: str | None) -> str | None:
    """The preferred window title for a profile, when it declares one.

    `open_source` still accepts an explicit `--window`; this only fills the
    default from the same TOML that supplied the adb path and ports.
    """
    if not source:
        return None
    try:
        from . import emulators

        for profile in emulators.load_profiles():
            if profile.key == source:
                return profile.window_title
    except (OSError, ValueError):
        return None
    return None


def _loopback_open(port: int, timeout: float = MUMU_PROBE_TIMEOUT) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _adb_state(adb: str, serial: str, timeout: float = 3.0) -> str:
    _code, out = _run_hidden([adb, "-s", serial, "get-state"], timeout=timeout)
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    state = lines[-1] if lines else ""
    return state if state in ("device", "offline", "unauthorized", "bootloader") else "absent"


def _connected_serial(adb: str) -> str | None:
    """An already connected loopback device, so a custom port still works."""
    _code, out = _run_hidden([adb, "devices"], timeout=5.0)
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device" and ":" in parts[0]:
            return parts[0]
    return None


def _probe_serial(adb: str) -> str | None:
    """Probe MuMu's known ports and keep the first one that is a device.

    A TCP connect filters the list before adb is started for each candidate;
    adb connect plus get-state then rejects a listener that is not Android.
    """
    for serial in mumu_serials():
        port = int(serial.rsplit(":", 1)[1])
        if not _loopback_open(port):
            continue
        _run_hidden([adb, "connect", serial], timeout=4.0)
        if _adb_state(adb, serial) == "device":
            return serial
    return None


def find_tools(manager: str | None = None, *, fresh: bool = False) -> Tools:
    """Resolve adb the way this machine actually has it.

    MuMu ships its own adb and its own port; looking for `adb` on PATH first
    would either find nothing or find a different Android install.
    """
    # `find_tools` runs a MuMu manager query (a subprocess) and the Settings
    # page asks for it on every show. One result is kept for a couple of
    # seconds so moving between pages is instant, and an emulator started
    # after that window is picked up by the next show.
    # The environment is part of the key: pointing VANTA at another adb has
    # to be seen at once, not after the cache's two seconds.
    key = _tools_key(manager)
    now = time.monotonic()
    cached = _TOOLS_CACHE.get(key)
    if not fresh and cached is not None and now - cached[0] < _TOOLS_TTL:
        return cached[1]
    manager = manager or os.environ.get("VANTA_MUMU_MANAGER") or DEFAULT_MANAGER
    if not os.path.exists(manager):
        manager = None
    profile = profiles.latest_profile()
    adb = os.environ.get("VANTA_ADB") or None
    how = "env"
    if not adb and profile and os.path.isfile(profile.adb):
        adb, how = profile.adb, "profile"
    specs = ()
    if not adb:
        # The supported emulators ship their own adb. A profile whose process
        # is running wins over an installed-but-idle manager: otherwise MuMu
        # installed on the machine would hand doctor the MuMu window title
        # while LDPlayer is the emulator actually on screen.
        from .setup import emulator_specs, find_adb, running_processes
        try:
            specs = emulator_specs()
        except (OSError, ValueError):
            # A missing profile file must not take the whole live command
            # down: PATH and VANTA_ADB still work. `vanta doctor` reports
            # the missing table separately.
            specs = ()
        live = running_processes(
            [name for spec in specs for name in spec.processes]) or set()
        running = [spec for spec in specs
                   if any(name.lower() in live for name in spec.processes)]
        for spec in running:
            candidate = find_adb(spec)
            if candidate:
                adb, how = candidate, spec.key
                break
    if not adb and manager:
        candidate = os.path.join(os.path.dirname(manager), "adb.exe")
        if os.path.exists(candidate):
            adb, how = candidate, "mumu"
    if not adb:
        for spec in specs:
            candidate = find_adb(spec)
            if candidate:
                adb, how = candidate, spec.key
                break
    if not adb:
        adb = shutil.which("adb")
        how = "path" if adb else "missing"
    serial = os.environ.get("VANTA_ADB_SERIAL") or None
    port_how = "env" if serial else "unknown"
    # A saved profile is the operator's explicit choice for this machine.
    # Ask it before the manager or a port probe can select another instance;
    # if that serial is no longer online, the live discovery below still gets
    # a chance to find the replacement.
    if not serial and adb and profile:
        if _adb_state(adb, profile.serial) == "device":
            serial, port_how = profile.serial, "profile"
    if not serial:
        # Reuse the same read-only inventory as `vanta setup`, on the adb
        # already chosen above: `adb devices` first, no geometry reads and no
        # port probing, so the UI path stays quick. The fallback below still
        # probes when the inventory has no online device.
        from . import setup as setup_inventory
        try:
            inventory = setup_inventory.discover(probe_ports=False,
                                                 light=True,
                                                 adb_path=adb)
        except (OSError, ValueError):
            inventory = []
        if inventory:
            chosen = inventory[0]
            serial = chosen.serial
            port_how = "inventory"
            if chosen.adb and os.path.exists(chosen.adb):
                adb = chosen.adb
            how = (chosen.source if chosen.source in
                   ("mumu", "bluestacks", "ldplayer", "profile", "path")
                   else "path")
            matched = profiles.active_profile(serial)
            if matched is not None:
                profile = matched
    if not serial and manager:
        serial = _manager_serial(manager)
        if serial:
            port_how = "manager"
    if not serial and adb:
        serial = _probe_serial(adb)
        if serial:
            port_how = "probe"
    if not serial and adb:
        serial = _connected_serial(adb)
        if serial:
            port_how = "connected"
    if not serial and profile:
        serial, port_how = profile.serial, "profile"
    if serial:
        matched = profiles.active_profile(serial)
        if matched is not None:
            profile = matched
        elif profile is not None and profile.serial != serial:
            profile = None
    scrcpy = os.environ.get("VANTA_SCRCPY") or shutil.which("scrcpy")
    window = _profile_window(profile.source if profile is not None else how)
    tools = Tools(manager=manager, adb=adb, serial=serial, how=how,
                  scrcpy=scrcpy, port_how=port_how, profile=profile,
                  window=window)
    _TOOLS_CACHE[key] = (now, tools)
    return tools


class Adb:
    """One-shot adb calls, for state, size, the game pid and screencap."""

    def __init__(self, path: str, serial: str | None = None, timeout: float = 8.0):
        self.path = path
        self.serial = serial
        self.timeout = timeout
        self.last_error = ""

    def argv(self, *args) -> list[str]:
        cmd = [self.path]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd + list(args)

    def run(self, *args, timeout: float | None = None) -> tuple[int, str]:
        self.last_error = ""
        try:
            done = subprocess.run(self.argv(*args), capture_output=True, text=True,
                                  timeout=timeout or self.timeout, errors="replace",
                                  **hidden_kwargs())
            return done.returncode, (done.stdout or "") + (done.stderr or "")
        except (OSError, subprocess.SubprocessError) as error:
            self.last_error = "%s: %s" % (type(error).__name__, error)
            return 1, self.last_error

    def raw(self, *args, timeout: float | None = None) -> tuple[int, bytes]:
        try:
            done = subprocess.run(self.argv(*args), capture_output=True,
                                  timeout=timeout or self.timeout,
                                  **hidden_kwargs())
            return done.returncode, done.stdout or b""
        except (OSError, subprocess.SubprocessError):
            return 1, b""

    def connect(self) -> bool:
        if not self.serial:
            return False
        # `connect` is a host command, not a device command: a leading
        # `-s` makes adb select a transport that does not exist yet.
        try:
            done = subprocess.run([self.path, "connect", self.serial],
                                  capture_output=True, text=True, timeout=10,
                                  errors="replace", **hidden_kwargs())
            return done.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def state(self) -> str:
        code, out = self.run("get-state", timeout=6)
        if code != 0:
            return "error"
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        state = lines[-1] if lines else ""
        return state if state in ("device", "offline", "unauthorized", "bootloader") else "absent"

    def size(self) -> tuple[int, int] | None:
        """The drawable screen: an override wins, because that is what is drawn."""
        from .setup import parse_size

        _code, out = self.run("shell", "wm", "size", timeout=6)
        return parse_size(out)

    def density(self) -> int | None:
        """The live display density, preferring the override."""
        from .setup import parse_density

        _code, out = self.run("shell", "wm", "density", timeout=6)
        return parse_density(out)

    def rotation(self) -> int | None:
        """The live Android rotation, with the settings fallback setup uses."""
        from .setup import parse_rotation

        _code, out = self.run("shell", "dumpsys", "input", timeout=6)
        rotation = parse_rotation(out)
        if rotation is None:
            _code, out = self.run(
                "shell", "settings", "get", "system", "user_rotation",
                timeout=6)
            rotation = parse_rotation(out)
        return rotation

    def model(self) -> str | None:
        """The device model, or its manufacturer when model is empty."""
        _code, out = self.run("shell", "getprop", "ro.product.model", timeout=6)
        text = (out or "").strip()
        if not text:
            _code, out = self.run(
                "shell", "getprop", "ro.product.manufacturer", timeout=6)
            text = (out or "").strip()
        return text or None

    def game_pid(self) -> int | None:
        code, out = self.run("shell", "pidof", PACKAGE, timeout=6)
        text = out.strip().split()
        if code == 0 and text:
            try:
                return int(text[0])
            except ValueError:
                pass
        # pidof is restricted on some Android builds; ps -A still lists apps.
        code, out = self.run("shell", "ps", "-A", timeout=8)
        if code != 0:
            return None
        for line in out.splitlines():
            if PACKAGE in line:
                parts = line.split()
                if len(parts) > 1 and parts[1].isdigit():
                    return int(parts[1])
        return None

    def launch_game(self, wait: float = 25.0, note=None) -> bool:
        """Start Brawl Stars through the launcher intent and wait for its pid.

        A full-auto run starts in the lobby; if the game was closed (a crash,
        an update or a fresh emulator boot) the old preflight refused to arm
        and waited for a person to open it.  The launch is the same hidden
        `monkey` call the bad-frame recovery already uses.  No touch is sent.
        `note` is called every five seconds while waiting, so a window that
        watches the log for progress does not call a slow boot a stall.
        """
        self.run("shell", "monkey", "-p", PACKAGE,
                 "-c", "android.intent.category.LAUNCHER", "1", timeout=15)
        deadline = time.monotonic() + max(0.0, float(wait))
        last_note = time.monotonic()
        while True:
            if self.game_pid():
                return True
            now = time.monotonic()
            if now >= deadline:
                return False
            if note is not None and now - last_note >= 5.0:
                note()
                last_note = now
            time.sleep(1.0)

    def screencap(self) -> tuple[int, bytes]:
        return self.raw("exec-out", "screencap", "-p", timeout=10)

    def screencap_raw(self) -> tuple[int, bytes]:
        """The framebuffer without the PNG step, for the live route's pace.

        `screencap -p` encodes PNG on the device and `grab` decodes it: about
        0.6 s a frame, so the live route runs at ~1.5 fps. The raw form is
        the same pixels with a header and no encoder: the decode measured
        0.0-2 ms against the PNG's 33 ms, and the transfer is unmeasured.
        Older devices answer it empty, and `AdbSource` falls back once.
        """
        return self.raw("exec-out", "screencap", timeout=15)


# ---------------------------------------------------------------- capture
def match_stage(stage, node):
    """The HUD stage, or MATCH when the screen reader saw a live match.

    The HUD stage stays UNKNOWN for a whole match at ~6 fps while the screen
    reader names MATCH at 0.95.  The warmup must not skip the match for that
    disagreement; a non-match screen never upgrades the stage.
    """
    if stage == Stage.MATCH or node == Screen.MATCH:
        return Stage.MATCH
    return stage


def decode_png(data: bytes):
    """PNG bytes to a BGR numpy frame, with OpenCV or Pillow."""
    if not data:
        return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        cv2 = None
    if cv2 is not None:
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
        return image
    try:
        import io

        import numpy as np
        from PIL import Image
    except ImportError:      # pragma: no cover - live extras are optional
        return None
    with Image.open(io.BytesIO(data)) as handle:
        rgb = np.asarray(handle.convert("RGB"), dtype=np.uint8)
    return rgb[:, :, ::-1].copy()


_PIXEL_BPP = {1: 4, 2: 4, 3: 3}


def decode_raw(data: bytes):
    """The device's raw `screencap` to a BGR numpy frame, with numpy only.

    The header is three little-endian uint32 (width, height, format), then
    the pixmap. RGBA_8888 (1) and RGBX_8888 (2) are 4 bytes a pixel,
    RGB_888 (3) is 3. Anything else answers `None`, and the caller takes
    the PNG path, so a 565 device is slow instead of wrong.
    """
    import struct

    import numpy as np

    if len(data) < 12:
        return None
    width, height, fmt = struct.unpack_from("<III", data)
    if not width or not height or width > 20000 or height > 20000:
        return None
    bpp = _PIXEL_BPP.get(fmt, 0)
    if not bpp:
        return None
    pixels = width * height * bpp
    if len(data) < 12 + pixels:
        return None
    # The header is 12 bytes on Android 8 and 16 on 9+ (a pixmap offset):
    # reading it from the end fits both and any future field.
    offset = len(data) - pixels
    plane = np.frombuffer(data, dtype=np.uint8, count=pixels, offset=offset)
    if bpp == 3:
        return plane.reshape(height, width, 3)[:, :, ::-1]
    return plane.reshape(height, width, 4)[:, :, :3][:, :, ::-1]


def png_bytes(frame) -> bytes:
    """A frame back to PNG, for --shot and for calibration captures."""
    try:
        import cv2
    except ImportError:
        cv2 = None
    if cv2 is not None:
        ok, buffer = cv2.imencode(".png", frame)
        return buffer.tobytes() if ok else b""
    import io

    from PIL import Image
    image = Image.fromarray(frame[:, :, ::-1])
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


class AdbSource:
    """Exact frames from the device framebuffer. Slower than a window grab."""

    name = "adb screencap"

    def __init__(self, adb: Adb):
        self.adb = adb
        self.frames = 0
        self.errors = 0
        self.raw = True
        self.last_error: str | None = None

    def close(self) -> None:
        return None

    def grab(self):
        raw = getattr(self.adb, "screencap_raw", None)
        if self.raw and raw is not None:
            frame = None
            for _attempt in range(2):
                # An adb hiccup is transient, so a failed raw is retried
                # once before the slower path is taken; the rest of the
                # project retries the same way.
                code, data = raw()
                frame = decode_raw(data) if code == 0 else None
                if frame is not None:
                    break
            if frame is not None:
                self.frames += 1
                return frame
            # A device or shim that only answers PNG: one slower path, kept.
            self.raw = False
        code, data = self.adb.screencap()
        if code != 0 or not data:
            self.errors += 1
            self.last_error = "screencap failed (adb exit %d)" % code
            raise OSError(self.last_error)
        frame = decode_png(data)
        if frame is None:
            self.errors += 1
            self.last_error = "screencap did not decode (install numpy + opencv or Pillow)"
            raise OSError(self.last_error)
        self.frames += 1
        return frame


class AdbParallelSource:
    """Two raw ADB grabs in parallel, with one newest-frame cache.

    One `screencap` is ~130-155 ms at 720p.  Two independent grabs overlap
    the transfer and decode, and the workers keep only the newest frame.  A
    caller never receives a frame older than 250 ms: it waits for a newer
    sequence number, then discards the older copy.
    """

    name = "adb raw x2"
    MAX_AGE = 0.250

    def __init__(self, adb: Adb, workers: int = 2):
        self.adb = adb
        self.frames = 0
        self.errors = 0
        self.last_error: str | None = None
        self.last_age_ms = 0.0
        self._workers = max(1, int(workers))
        self._stop = threading.Event()
        self._lock = threading.Condition()
        self._latest = None
        self._latest_at = 0.0
        self._sequence = 0
        self._served = 0
        self._threads = [threading.Thread(target=self._pump, daemon=True)
                         for _ in range(self._workers)]
        for thread in self._threads:
            thread.start()

    def _pump(self) -> None:
        source = AdbSource(self.adb)
        while not self._stop.is_set():
            try:
                frame = source.grab()
            except Exception as error:
                with self._lock:
                    self.errors += 1
                    self.last_error = str(error) or type(error).__name__
                time.sleep(0.02)
                continue
            with self._lock:
                self._latest = frame
                self._latest_at = time.monotonic()
                self._sequence += 1
                self._lock.notify_all()

    def grab(self):
        with self._lock:
            if self._latest is None:
                self._lock.wait(timeout=2.0)
            if self._latest is None:
                self.errors += 1
                self.last_error = "no raw ADB frame in 2 s"
                raise OSError(self.last_error)
            deadline = time.monotonic() + self.MAX_AGE
            while self._sequence == self._served:
                left = deadline - time.monotonic()
                if left <= 0:
                    self.errors += 1
                    self.last_error = "no fresh raw ADB frame in 250 ms"
                    raise OSError(self.last_error)
                self._lock.wait(timeout=left)
            frame = self._latest
            self._served = self._sequence
            self.frames += 1
            self.last_age_ms = max(0.0, (time.monotonic()
                                        - self._latest_at) * 1000.0)
            return frame

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            self._lock.notify_all()
        for thread in self._threads:
            thread.join(timeout=1.0)


class AdbPngSource:
    """ADB `screencap -p` decoded in memory, with no temporary file.

    This is the deliberate second path for a source that turns black.  It
    uses the PNG encoder on the device and decodes in the host process; a
    failed or empty answer raises OSError so the health wrapper can report
    it as a bad frame instead of a valid black screen.
    """

    name = "adb png"

    def __init__(self, adb: Adb):
        self.adb = adb
        self.frames = 0
        self.errors = 0
        self.bad = 0
        self.started = time.monotonic()
        self.last_error: str | None = None

    def grab(self):
        code, data = self.adb.screencap()
        if code != 0 or not data:
            self.errors += 1
            self.last_error = "screencap -p failed (adb exit %d)" % code
            raise OSError(self.last_error)
        frame = decode_png(data)
        if frame is None:
            self.errors += 1
            self.last_error = "screencap -p did not decode"
            raise OSError(self.last_error)
        self.frames += 1
        # One rule for every caller: a four-channel frame used to raise here and
        # the error was swallowed, so a black frame went uncounted.
        if black_reason(frame) is not None:
            self.bad += 1
        return frame

    def stats(self) -> dict:
        seconds = max(1e-6, time.monotonic() - self.started)
        return {"active": self.name, "switches": 0,
                "sources": {self.name: {
                    "frames": self.frames, "bad": self.bad,
                    "seconds": round(seconds, 3),
                    "fps": round(self.frames / seconds, 2)}}}

    def close(self) -> None:
        return None


class ScrcpySource:
    """Headless scrcpy frames, decoded from its recording.

    scrcpy has no supported stdout video stream. The supported headless path
    is `--no-window --no-playback --record=...`; OpenCV reads the growing
    Matroska file and hands back BGR frames. The process has no display, and
    the console is hidden with `hidden_kwargs`. If scrcpy or its FFmpeg
    backend is absent, `open_source` falls through to the window.

    scrcpy 5.0.1 is installed on this machine. The capture path has been
    covered by command construction and a fake process, not by a live game
    capture; the new control path is covered by its wire tests.
    """

    name = "scrcpy (headless)"
    START_TIMEOUT = 8.0

    def __init__(self, scrcpy: str, serial: str | None = None,
                 adb: str | None = None, max_size: int | None = 720,
                 max_fps: int | None = 60, bit_rate: str | None = "4M"):
        try:
            import cv2
        except ImportError as error:
            raise OSError(
                "scrcpy capture needs opencv-python for its video decoder") from error
        self.cv2 = cv2
        self.frames = 0
        self.errors = 0
        self.last_error: str | None = None
        self.folder = tempfile.mkdtemp(prefix="vanta-scrcpy-")
        self.path = os.path.join(self.folder, "capture.mkv")
        self.log_path = os.path.join(self.folder, "scrcpy.log")
        self._log = open(self.log_path, "w+b")
        self.argv = scrcpy_argv(scrcpy, self.path, serial=serial,
                                max_size=max_size, max_fps=max_fps,
                                bit_rate=bit_rate)
        env = dict(os.environ)
        if adb:
            env["ADB"] = adb
        try:
            self._proc = subprocess.Popen(
                self.argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=self._log, env=env, **hidden_kwargs())
        except OSError as error:
            self._cleanup_folder()
            raise OSError("scrcpy could not start: %s" % error) from error
        self._cap = None
        self._pending = None
        try:
            self._wait_for_video()
            self._first_frame()
        except OSError:
            self.close()
            raise

    def _tail(self) -> str:
        try:
            self._log.flush()
            with open(self.log_path, "rb") as handle:
                data = handle.read()[-600:]
            return data.decode("utf-8", "replace").strip()
        except OSError:
            return ""

    def _wait_for_video(self) -> None:
        deadline = time.monotonic() + self.START_TIMEOUT
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                detail = self._tail()
                raise OSError("scrcpy exited before recording: %s"
                              % (detail or "exit %s" % self._proc.returncode))
            try:
                if os.path.getsize(self.path) > 0:
                    return
            except OSError:
                pass
            time.sleep(0.05)
        raise OSError("scrcpy produced no video in %.1f s" % self.START_TIMEOUT)

    def _open_capture(self):
        cap = self.cv2.VideoCapture(self.path)
        if not cap.isOpened():
            cap.release()
            return None
        try:
            cap.set(getattr(self.cv2, "CAP_PROP_BUFFERSIZE", 38), 1)
        except Exception:
            pass
        return cap

    def _first_frame(self) -> None:
        """Do not report a source that cannot decode its own recording.

        A file exists before FFmpeg can read a frame from it. Waiting here
        keeps `auto` honest: a broken scrcpy falls through to the window
        instead of failing the first `--check` capture.
        """
        deadline = time.monotonic() + self.START_TIMEOUT
        last = "no frame"
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise OSError("scrcpy exited before its first frame: %s"
                              % (self._tail() or "exit %s" % self._proc.returncode))
            try:
                self._pending = self.grab()
                return
            except OSError as error:
                last = str(error)
                time.sleep(0.05)
        raise OSError("scrcpy recording did not decode: %s" % last)

    def grab(self):
        if self._pending is not None:
            frame, self._pending = self._pending, None
            return frame
        if self._cap is None:
            self._cap = self._open_capture()
            if self._cap is None:
                self.errors += 1
                self.last_error = "scrcpy recording is not readable (no FFmpeg backend)"
                raise OSError(self.last_error)
        # Read the newest decodable frame, not a backlog: a growing
        # Matroska file exposes no reliable live position, so a seek to its
        # last frame is the closest thing to a live capture. If the
        # container reports no count, read sequentially.
        total = self._cap.get(getattr(self.cv2, "CAP_PROP_FRAME_COUNT", 7))
        if total and total > 2:
            self._cap.set(getattr(self.cv2, "CAP_PROP_POS_FRAMES", 1),
                          total - 1)
        ok, frame = self._cap.read()
        if not ok:
            # Matroska keeps growing. Reopen at the end instead of reading
            # the whole recording again when the reader catches EOF.
            self._cap.release()
            self._cap = self._open_capture()
            if self._cap is not None:
                total = self._cap.get(getattr(self.cv2, "CAP_PROP_FRAME_COUNT", 7))
                if total and total > 1:
                    self._cap.set(getattr(self.cv2, "CAP_PROP_POS_FRAMES", 1),
                                  total - 1)
                ok, frame = self._cap.read()
        if not ok or frame is None:
            self.errors += 1
            detail = self._tail()
            self.last_error = "scrcpy frame not readable%s" % (
                ": " + detail if detail else "")
            raise OSError(self.last_error)
        self.frames += 1
        return frame

    def _cleanup_folder(self) -> None:
        log = getattr(self, "_log", None)
        if log is not None:
            try:
                log.close()
            except OSError:
                pass
        shutil.rmtree(getattr(self, "folder", ""), ignore_errors=True)

    def close(self) -> None:
        proc = getattr(self, "_proc", None)
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass
        cap = getattr(self, "_cap", None)
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
        self._cleanup_folder()


def _windows():
    try:
        import ctypes.wintypes  # noqa: F401
        return ctypes.windll.user32
    except (AttributeError, ImportError):   # pragma: no cover - non-Windows
        return None


def dpi_aware() -> None:
    """Match GetClientRect to mss pixels: one policy for the process.

    A scaled desktop virtualises every window coordinate for a DPI-unaware
    process, and mss grabs in physical pixels: the client rect then points at
    a different part of the screen and a capture of "the emulator" is a
    picture of whatever sits there. The overlay, the recorder and the window
    share one policy (vanta/dpi.py) instead of two that raced, so the first
    one to run no longer decides what the rest of the process gets.
    """
    _dpi_aware()


# MuMu's player window is titled "Android Device" by default; older builds
# say MuMu. Both exist in the wild, so both are accepted, and VANTA_WINDOW
# overrides the search when a build uses something else.
WINDOW_TITLES = ("Android Device", "MuMu")
# The window route needs a known emulator process behind the title, so a page
# that happens to be called "MuMu" cannot be captured and tapped by mistake.
# The TOML profile table is the single source: `processes` per emulator.
WINDOW_PROCESS_FALLBACK = ("mumuplayer", "mumunxmain", "mumunxdevice",
                           "hd-player", "bluestacks", "dnplayer",
                           "ldplayer")


def window_processes() -> tuple[str, ...]:
    """Lowercased executable names an emulator window may belong to."""
    names: list[str] = []
    try:
        from . import emulators

        for profile in emulators.load_profiles():
            names.extend(name.lower() for name in profile.processes if name)
    except (OSError, ValueError):
        pass
    if not names:
        names = list(WINDOW_PROCESS_FALLBACK)
    return tuple(names)


def _process_image(hwnd) -> str | None:
    """The executable behind a window, so a title collision cannot pass."""
    user32 = _windows()
    if user32 is None:
        return None
    wintypes = ctypes.wintypes
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid.value)   # QUERY_LIMITED
    if not handle:
        return None
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return None
    finally:
        kernel32.CloseHandle(handle)


def _window_on_top(hwnd) -> bool:
    """True when the emulator is what is actually visible at its own centre.

    mss reads the composited screen, not a window's backing store: if another
    window covers MuMu, a capture is a picture of that window. Detecting a
    green bar in it and sending the tap to the game behind is exactly the
    failure this prevents.
    """
    user32 = _windows()
    if user32 is None or not hwnd:
        return True
    wintypes = ctypes.wintypes
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return False
    origin = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return False
    point = wintypes.POINT(origin.x + (rect.right - rect.left) // 2,
                           origin.y + (rect.bottom - rect.top) // 2)
    top = user32.WindowFromPoint(point)
    if not top:
        return False
    return user32.GetAncestor(top, 2) == hwnd or top == hwnd


def find_window_region(title: str | None = None,
                       exclude: tuple[str, ...] = ()) -> dict | None:
    """The client rect of the emulator window, so chrome is never in the frame."""
    dpi_aware()
    user32 = _windows()
    if user32 is None:
        return None
    wanted = [title] if title else [
        os.environ.get("VANTA_WINDOW") or ""] + list(WINDOW_TITLES)
    wanted = [part for part in wanted if part]
    processes = window_processes()
    found: list[dict] = []
    wintypes = ctypes.wintypes

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        text = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, text, length + 1)
        name = text.value
        if not any(part.lower() in name.lower() for part in wanted):
            return True
        if any(part.lower() in name.lower() for part in exclude):
            return True
        image = (_process_image(hwnd) or "").lower()
        # Only an emulator's own window is capturable: a real phone over
        # scrcpy has no such process and belongs on --source adb, and a
        # browser tab titled "MuMu" is not a game.
        if not any(name in image for name in processes):
            return True
        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return True
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width < 320 or height < 240:
            return True
        origin = wintypes.POINT(0, 0)
        if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
            return True
        found.append({"left": int(origin.x), "top": int(origin.y),
                      "width": int(width), "height": int(height),
                      "title": name, "hwnd": int(hwnd),
                      "process": image,
                      "minimized": bool(user32.IsIconic(hwnd))})
        return True

    user32.EnumWindows(callback, 0)
    if not found:
        return None
    region = max(found, key=lambda item: item["width"] * item["height"])
    return None if region["minimized"] else region


class WindowSource:
    """Fast frames from the emulator window, cropped to its client area.

    `sct` and `on_top` exist so the frame contract can be tested on a machine
    with no visible window: the real path is the same `grab()` that returns a
    BGR array, and a failing grab is an `OSError` with the reason in
    `last_error`. The source never sends input.
    """

    name = "window (mss)"

    def __init__(self, region: dict | None = None, title: str | None = None,
                 sct=None, on_top=None, region_finder=None):
        if sct is None:
            try:
                import mss
            except ImportError as error:
                raise OSError(
                    "window capture needs mss: pip install -e .[live]") from error
            dpi_aware()
        self._find_region = region_finder or find_window_region
        self._title = title
        # A caller that passed an explicit region owns it (tests, a pinned
        # crop). The real source follows the live window: an emulator that is
        # moved or resized must not keep being read through the old rect.
        self._follow = region is None
        self.region = region or self._find_region(title)
        if not self.region:
            raise OSError("no emulator window found: start MuMu or use --source adb")
        if sct is None:
            # mss.MSS is the modern name; mss.mss is deprecated but still
            # what older installs ship.
            opener = getattr(mss, "MSS", None) or mss.mss
            sct = opener()
        self._sct = sct
        self._on_top = on_top or _window_on_top
        self.frames = 0
        self.errors = 0
        self.last_error: str | None = None
        self._hwnd = self.region.get("hwnd")

    def close(self) -> None:
        try:
            self._sct.close()
        except Exception:
            pass

    def grab(self):
        # A moved or resized emulator window keeps the same process; the old
        # client rect would silently capture whatever is now under it. Follow
        # the window every frame. A rotation changes the size, which the
        # geometry gate sees; a move only changes the rect.
        if self._follow:
            fresh = self._find_region(self._title)
            if not fresh:
                self.errors += 1
                self.last_error = "no emulator window found (closed or moved)"
                raise OSError(self.last_error)
            self.region = fresh
            self._hwnd = fresh.get("hwnd")
        # Cheap enough per frame, and the only thing that notices the user
        # pulling another window over the game mid-run.
        if self._hwnd and not self._on_top(self._hwnd):
            self.errors += 1
            self.last_error = "the emulator window is covered or not in front"
            raise OSError(self.last_error)
        try:
            shot = self._sct.grab(self.region)
        except Exception as error:
            self.errors += 1
            self.last_error = "window grab failed: %s" % error
            raise OSError(self.last_error) from error
        import numpy as np
        # mss hands back BGRA; the engine reads BGR. Reading the raw BGRA
        # bytes directly avoids NumPy 2's deprecated `__array__(copy=...)`
        # path on mss's Screenshot; a test double without `raw` still works
        # through asarray.
        self.frames += 1
        raw = getattr(shot, "raw", None)
        if raw is None:
            raw = getattr(shot, "bgra", None)
        height = int(getattr(shot, "height", 0) or 0)
        width = int(getattr(shot, "width", 0) or 0)
        if raw is not None and height > 0 and width > 0 and len(raw) >= height * width * 4:
            frame = np.frombuffer(raw, dtype=np.uint8,
                                  count=height * width * 4).reshape(
                height, width, 4)[:, :, :3].copy()
        else:
            frame = np.asarray(shot)[:, :, :3].copy()
        # A 1920x1080 window can carry pillarbox or letterbox bars when the
        # guest aspect differs from the window aspect.  Bars are not game:
        # trimming them keeps normalised taps and the HUD reader on content.
        return trim_letterbox(frame)


_IMAGE_SUFFIXES = (".png", ".webp", ".jpg", ".jpeg", ".bmp")


def _bgr_frame(image) -> "object":
    """PIL image to the BGR array the detector expects."""
    import numpy as np

    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return rgb[:, :, ::-1].copy()


def _image_frames(path: str) -> list:
    """Every frame in a file (animated WebP) or directory, in name order."""
    if os.path.isdir(path):
        names = sorted(
            name for name in os.listdir(path)
            if name.lower().endswith(_IMAGE_SUFFIXES))
        if not names:
            raise OSError("no image frames in %s" % path)
        frames = []
        for name in names:
            with open(os.path.join(path, name), "rb") as handle:
                frame = decode_png(handle.read())
            if frame is None:
                raise OSError("cannot read %s" % os.path.join(path, name))
            frames.append(frame)
        return frames
    if path.lower().endswith(".webp"):
        # OpenCV reads an animated WebP through VideoCapture; imdecode would
        # silently return only its first frame. A static WebP yields one.
        try:
            import cv2
            capture = cv2.VideoCapture(path)
            frames = []
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                frames.append(frame)
            capture.release()
            if frames:
                return frames
        except Exception:
            pass
    with open(path, "rb") as handle:
        data = handle.read()
    frame = decode_png(data)
    if frame is not None:
        return [frame]
    try:
        from PIL import Image
        with Image.open(path) as image:
            count = int(getattr(image, "n_frames", 1) or 1)
            frames = []
            for index in range(count):
                image.seek(index)
                frames.append(_bgr_frame(image))
            return frames
    except Exception as error:
        raise OSError("cannot read %s: %s" % (path, error)) from error


class ImageSource:
    """A saved image, directory of frames or animated WebP, with no device.

    A capture from the real game replayed through the real detector, HUD
    reader and brain is the strongest safe test there is: every stage runs,
    nothing is sent. A directory is read in sorted filename order and an
    animated WebP frame by frame, so a short calibration sequence can carry
    moving projectiles. The final frame is held after the sequence ends.
    `crop_top` removes a window's title bar from a screenshot that still has
    one.
    """

    name = "image replay"

    def __init__(self, path: str, crop_top: int = 0):
        sequence = _image_frames(path)
        if crop_top:
            sequence = [frame[max(0, int(crop_top)):] for frame in sequence]
        if not sequence or any(frame.shape[0] < 40 for frame in sequence):
            raise OSError("%s is not a usable frame" % path)
        self.sequence = sequence
        self.frame = sequence[0]
        self._index = 0
        self.frames = 0

    def close(self) -> None:
        return None

    def grab(self):
        self.frames += 1
        frame = self.sequence[min(self._index, len(self.sequence) - 1)]
        self._index += 1
        return frame


def open_capture(tools: Tools, kind: str = "auto", window: str | None = None,
                 max_size: int | None = 720, max_fps: int | None = 60,
                 bit_rate: str | None = "4M"):
    """Try every capture path in order: `(source, kind, notes)`.

    `notes` keeps the reason each rejected path gave, so a caller can show
    the fallback instead of a bare "no source". `source` is None when none
    of the paths worked. No path sends input.
    """
    window = window or getattr(tools, "window", None)
    notes = []
    if kind in ("auto", "scrcpy"):
        if tools.scrcpy and tools.adb:
            try:
                return (ScrcpySource(tools.scrcpy, tools.serial, tools.adb,
                                     max_size=max_size, max_fps=max_fps,
                                     bit_rate=bit_rate),
                        "scrcpy", notes)
            except OSError as error:
                notes.append("scrcpy: %s" % error)
        elif kind in ("auto", "scrcpy"):
            notes.append("scrcpy: %s" % (
                "not found: set VANTA_SCRCPY or put it on PATH"
                if not tools.scrcpy else
                "needs adb: set VANTA_ADB or install MuMu"))
    if kind in ("auto", "window"):
        try:
            return WindowSource(title=window), "window", notes
        except OSError as error:
            notes.append("window: %s" % error)
    if kind in ("auto", "adb", "adb-png", "adb-parallel"):
        if not tools.adb:
            notes.append("adb: no adb binary: set VANTA_ADB or start MuMu")
        else:
            adb = Adb(tools.adb, tools.serial)
            if adb.state() != "device" and not adb.connect():
                notes.append("adb: device is %s" % adb.state())
            elif adb.state() == "device":
                if kind == "adb-png":
                    return AdbPngSource(adb), "adb-png", notes
                if kind == "adb-parallel":
                    return (WatchdogSource(
                        lambda: AdbParallelSource(adb),
                        lambda: AdbSource(adb),
                        primary_name="adb raw x2",
                        fallback_name="adb screencap"),
                        "adb-parallel", notes)
                return AdbSource(adb), "adb", notes
    return None, None, notes


def open_source(tools: Tools, kind: str = "auto", window: str | None = None,
                max_size: int | None = 720, max_fps: int | None = 60,
                bit_rate: str | None = "4M"):
    """Pick a capture path and say which one, instead of failing mysteriously."""
    source, kind_out, notes = open_capture(tools, kind, window, max_size,
                                           max_fps, bit_rate)
    if source is not None:
        return source, kind_out
    raise OSError("; ".join(notes) or "no capture source")


def open_failover(tools: Tools, source, kind: str):
    """Wrap a live source with the in-memory ADB PNG alternative.

    The alternative is opened only when the primary source proves black or
    stale.  `adb-png` is already the alternative, so it stays unwrapped.
    """
    if (source is None or kind in ("adb-png", "adb-parallel")
            or not getattr(tools, "adb", None)):
        # `adb-parallel` already owns its watchdog and its 30 s retry.  A
        # second SwitchingSource would replace it with `adb png` forever and
        # hide the parallel source's per-mode stats and recovery.
        return source
    adb_path = tools.adb
    serial = getattr(tools, "serial", None)

    def fallback():
        adb = Adb(adb_path, serial)
        if adb.state() != "device":
            adb.connect()
        return AdbPngSource(adb)

    return SwitchingSource(source, fallback, fallback_name="adb png")


# ---------------------------------------------------------------- layout
@dataclass(frozen=True)
class Layout:
    """Touch targets as fractions of the captured viewport.

    Measured on a real 1297x752 MuMu viewport: joystick at (0.085, 0.780),
    attack at (0.889, 0.747), super at (0.848, 0.894). A different in-game
    layout or a different emulator window will move them: `--layout` loads a
    JSON with these three pairs and every target is checked against the frame
    before a live run is allowed.
    """

    joystick: tuple[float, float] = (0.085, 0.780)
    attack: tuple[float, float] = (0.889, 0.747)
    super_: tuple[float, float] = (0.848, 0.894)
    gadget: tuple[float, float] | None = None
    hypercharge: tuple[float, float] | None = None

    @classmethod
    def load(cls, path: str | None) -> "Layout":
        if not path:
            return cls()
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except ValueError as error:
            raise ValueError("%s is not readable JSON: %s"
                             % (path, error)) from error
        if not isinstance(data, dict):
            raise ValueError("%s: layout must be a JSON object" % path)

        def pair(name, default=None):
            value = data.get(name, default)
            if value is None:
                return None
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                raise ValueError("%s: %s must be [x, y]" % (path, name))
            try:
                x, y = float(value[0]), float(value[1])
            except (TypeError, ValueError):
                raise ValueError("%s: %s must be two numbers"
                                 % (path, name)) from None
            if not (math.isfinite(x) and math.isfinite(y)):
                raise ValueError("%s: %s must be finite numbers"
                                 % (path, name))
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError("%s: %s is outside the frame"
                                 % (path, name))
            return (x, y)

        return cls(joystick=pair("joystick", cls.joystick),
                   attack=pair("attack", cls.attack),
                   super_=pair("super", cls.super_),
                   gadget=pair("gadget"), hypercharge=pair("hypercharge"))

    def point(self, pair: tuple[float, float], width: int, height: int):
        return (pair[0] * width, pair[1] * height)

    def origin(self, width: int, height: int):
        return self.point(self.joystick, width, height)

    def buttons(self, width: int, height: int) -> dict:
        out = {"attack": self.point(self.attack, width, height),
               "super": self.point(self.super_, width, height)}
        if self.gadget:
            out["gadget"] = self.point(self.gadget, width, height)
        if self.hypercharge:
            out["hypercharge"] = self.point(self.hypercharge, width, height)
        return out

    def validate(self, width: int, height: int) -> list[str]:
        problems = []
        if width < 320 or height < 240:
            problems.append("frame is %dx%d: too small to hold a HUD" % (width, height))
        for name, pair in (("joystick", self.joystick), ("attack", self.attack),
                           ("super", self.super_), ("gadget", self.gadget),
                           ("hypercharge", self.hypercharge)):
            if pair and not (0.0 <= pair[0] <= 1.0 and 0.0 <= pair[1] <= 1.0):
                problems.append("%s is outside the frame" % name)
        # Two targets inside the classifier's radius would make the allow-list
        # decide by dictionary order: a super 10 px from attack would pass as
        # an attack. Separate them or refuse the layout.
        targets = [(name, pair) for name, pair in (
            ("attack", self.attack), ("super", self.super_),
            ("gadget", self.gadget), ("hypercharge", self.hypercharge)) if pair]
        for i, (name, pair) in enumerate(targets):
            for other_name, other in targets[i + 1:]:
                dx = (pair[0] - other[0]) * width
                dy = (pair[1] - other[1]) * height
                if (dx * dx + dy * dy) ** 0.5 < 2 * KIND_RADIUS:
                    problems.append("%s and %s are on top of each other"
                                    % (name, other_name))
        return problems

    def as_dict(self) -> dict:
        return {"joystick": self.joystick, "attack": self.attack,
                "super": self.super_, "gadget": self.gadget,
                "hypercharge": self.hypercharge}


# ---------------------------------------------------------------- input
KIND_RADIUS = 24.0     # px around a button's centre that still counts as it


class InputPolicy:
    """The one gate between the brain and the device.

    It counts what it sends, refuses kinds that were not allowed, and can be
    stopped by the session. Both taps and drags are classified by coordinates:
    a hypercharge tap that the brain aimed at the legacy button offset matches
    nothing here and is refused, and a super cannot slip through a run that
    only allowed attacks.
    """

    KEEP = 40

    def __init__(self, device, layout: Layout, width: int, height: int,
                 allow=("attack",), max_actions: int = 5000, tap_guard=None,
                 touch_limit: int = 8):
        self.device = device
        self.buttons = layout.buttons(width, height)
        self.width = int(width)
        self.height = int(height)
        # The geometry object is the single place that turns a normalized
        # point into a pixel; `width`/`height` stay as the public fields the
        # existing protocol and tests already use.
        from .profiles import ScreenGeometry

        self.geometry = ScreenGeometry(self.width, self.height)
        self.allow = set(allow)
        self.max_actions = max(0, int(max_actions))
        self.tap_guard = tap_guard
        self.moves = 0
        self.actions = 0
        self.blocked = 0
        # Warmup keepalives: small joystick pushes sent while the route
        # samples frames.  They keep the game from kicking an idle player
        # before the playstyle is armed.  They are not playstyle moves.
        self.keepalives = 0
        self.sent: list[str] = []
        # The live loop turns this off outside MATCH.  Menu taps use their
        # own bypass, so PLAY and Continue still work while combat is off.
        self.combat_enabled = True
        # The node and frame age behind the last decision.  A combat input is
        # valid only for a MATCH node from a frame younger than 200 ms; a
        # menu frame and a stale frame both refuse it.
        self.node: str | None = None
        self.frame_at = 0.0
        self.frame_id = 0
        self._seen = False
        self.kinds: dict[str, int] = {}
        # The game drops a battle when one process floods it with touch
        # commands.  Eight per second is the measured safe ceiling; a tap
        # over the ceiling is refused, not queued, so menu retries stay cheap.
        self.touch_limit = max(1, int(touch_limit))
        self._touch_times: deque = deque()
        self.touch_total = 0
        self.touch_peak = 0
        self.rate_limited = 0
        # The anti-idle owner reads these stamps.  They are set only when a
        # touch really leaves through this gate, not when an action is refused.
        self.last_touch_at = 0.0
        self.last_attack_at = 0.0

    def _allow_touch(self) -> bool:
        now = time.monotonic()
        while self._touch_times and now - self._touch_times[0] >= 1.0:
            self._touch_times.popleft()
        if len(self._touch_times) >= self.touch_limit:
            self.rate_limited += 1
            return False
        self._touch_times.append(now)
        self.touch_total += 1
        self.touch_peak = max(self.touch_peak, len(self._touch_times))
        self.last_touch_at = now
        return True

    def touch_stats(self) -> dict:
        return {"limit": self.touch_limit, "total": self.touch_total,
                "rate_limited": self.rate_limited,
                "peak_per_second": self.touch_peak}

    def see(self, frame, screen=None, seen_at=None, live=None) -> None:
        """Record the node that owns this frame, before any action.

        `seen_at` is the capture time, not the time the classifier finished.
        A slow classifier therefore cannot make an old frame look fresh.
        `live` is the HUD proof from this same frame.  When the route passes
        it, the proof owns the gate: the reader called seven of eleven real
        match frames brawler_select, and the label rule closed combat for a
        match the player was already in.  Without the proof the label rule
        stays for menu taps and the older callers.
        """
        self._seen = True
        self.node = (getattr(screen, "value", screen) or "unknown")
        self.frame_at = (time.monotonic() if seen_at is None
                         else float(seen_at))
        self.frame_id += 1
        if live is None:
            self.combat_enabled = str(self.node).lower() == "match"
        else:
            self.combat_enabled = bool(live)

    def fresh(self, max_age: float = 0.200) -> bool:
        """True only for a fresh frame with the combat gate open."""
        if not self._seen:
            return bool(self.combat_enabled)
        if not self.combat_enabled:
            return False
        return (time.monotonic() - self.frame_at) <= max_age

    def _note(self, text: str) -> None:
        if len(self.sent) < self.KEEP:
            self.sent.append(text)

    def _normalized(self, pair):
        """A 0..1 point as pixels, or None. Outside the frame is refused."""
        try:
            x, y = (float(pair[0]), float(pair[1]))
        except (TypeError, ValueError, IndexError):
            return None
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            return None
        return self.geometry.point(x, y)

    def _kind_at(self, center) -> str:
        best, gap = "unknown", KIND_RADIUS
        for kind, point in self.buttons.items():
            distance = ((point[0] - center[0]) ** 2 + (point[1] - center[1]) ** 2) ** 0.5
            if distance <= gap:
                best, gap = kind, distance
        return best

    def _check_channel(self) -> None:
        """A dead adb pipe must stop the run, not play silently.

        `AdbChannel` records its failure instead of raising, so every frame
        would otherwise keep "playing" with nothing reaching the game.
        """
        channel = getattr(self.device, "channel", None)
        if channel is None:
            return
        if not channel.alive:
            raise OSError("input channel closed: %s" % (channel.error or "no shell"))

    def swipe(self, x1, y1, x2, y2, ms: int = 60) -> bool:
        """A soft joystick push through the touch budget.

        MenuActions.nudge uses this path so the 8/s ceiling and the fresh
        MATCH check also cover the anti-idle joystick touch.
        """
        self._check_channel()
        if not self.fresh():
            self.blocked += 1
            return False
        if self.tap_guard is not None and not self.tap_guard.allow("move"):
            self.blocked += 1
            return False
        if not self._allow_touch():
            self.blocked += 1
            return False
        swipe = getattr(self.device, "swipe", None)
        if swipe is None:
            self.blocked += 1
            return False
        self._note("swipe %d,%d -> %d,%d" % (x1, y1, x2, y2))
        swipe(x1, y1, x2, y2, ms=ms)
        return True

    def move(self, origin, movement, radius: float = 100.0):
        self._check_channel()
        if not self.fresh():
            self.blocked += 1
            return
        if self.tap_guard is not None and not self.tap_guard.allow("move"):
            self.blocked += 1
            return
        if self.moves == 0 and self.actions == 0:
            self._note("move %s" % (tuple(round(v, 1) for v in movement),))
        self.moves += 1
        # The ledger reads per-kind deltas; a move that never counts its kind
        # read as zero even when the playstyle walked the whole match.
        self.kinds["move"] = self.kinds.get("move", 0) + 1
        self.device.move(origin, movement, radius)

    def keepalive_move(self, origin, movement, radius: float = 100.0) -> bool:
        """A small joystick push while the warmup samples, counted apart.

        The twenty-second prewarm blocks the brain, and the game kicked an
        idle player before the first armed frame.  This goes through the same
        device but never touches `moves` or `kinds`: it is not a playstyle
        move and the ledger must not see it as one.
        """
        self._check_channel()
        if not self._allow_touch():
            self.blocked += 1
            return False
        self.keepalives += 1
        self.device.move(origin, movement, radius)
        return True

    def release(self):
        """Release a held joystick through the same gate."""
        release = getattr(self.device, "release", None)
        if release is not None:
            release()

    def menu_tap_normalized(self, x, y):
        """A menu tap is not a combat action: it bypasses the allow-list."""
        if self.tap_guard is not None and not self.tap_guard.allow("menu"):
            self.blocked += 1
            return
        point = self._normalized((x, y))
        if point is None:
            self.blocked += 1
            return
        if not self._allow_touch():
            self.blocked += 1
            return
        self._note("menu %.0f,%.0f" % point)
        self.device.tap(*point)

    def tap(self, x, y):
        if not self.fresh():
            self.blocked += 1
            return
        if self.tap_guard is not None and not self.tap_guard.allow("combat"):
            self.blocked += 1
            return
        kind = self._kind_at((x, y))
        if kind == "unknown":
            self.blocked += 1        # a tap on no known button is not an attack
            return
        if kind not in self.allow or self.actions >= self.max_actions:
            self.blocked += 1
            return
        if not self._allow_touch():
            self.blocked += 1
            return
        self.device.tap(x, y)
        # Count after the send: a failing device did not shoot, and the
        # dashboard must not report a touch that never left the gate.
        self.actions += 1
        self.kinds[kind] = self.kinds.get(kind, 0) + 1
        if kind in ("attack", "super"):
            self.last_attack_at = time.monotonic()
        self._note("tap %s %.0f,%.0f" % (kind, x, y))

    def tap_normalized(self, x, y):
        """A tap addressed as fractions of the captured frame.

        The same gate as `tap`: an out-of-frame point is refused and counted,
        never clamped onto a button.
        """
        point = self._normalized((x, y))
        if point is None:
            self.blocked += 1
            return
        self.tap(*point)

    def ability(self, center, angle=None, rng=None, reach: float = 120.0):
        if not self.fresh():
            self.blocked += 1
            return
        if self.tap_guard is not None and not self.tap_guard.allow("ability"):
            self.blocked += 1
            return
        kind = self._kind_at(center)
        if kind not in self.allow or self.actions >= self.max_actions:
            self.blocked += 1
            return
        if not self._allow_touch():
            self.blocked += 1
            return
        self.device.ability(center, angle=angle, rng=rng, reach=reach)
        self.actions += 1
        self.kinds[kind] = self.kinds.get(kind, 0) + 1
        if kind in ("attack", "super"):
            self.last_attack_at = time.monotonic()
        self._note("%s %s" % (kind, "aim" if angle is not None else "tap"))

    def ability_normalized(self, center, angle=None, rng=None,
                           reach: float = 120.0):
        """The ability gate with a 0..1 button centre."""
        point = self._normalized(center)
        if point is None:
            self.blocked += 1
            return
        self.ability(point, angle=angle, rng=rng, reach=reach)

    def resize(self, width: int, height: int,
               layout: Layout | None = None) -> None:
        """Recompute the pixel buttons after the captured frame changed.

        Normalized playstyle output has no stale pixels to keep; the gate's
        classifier and the allow-list do.  A rotation swaps width/height and
        this is the one place that has to notice before the next tap.
        """
        from .profiles import ScreenGeometry

        self.width, self.height = int(width), int(height)
        self.geometry = ScreenGeometry(self.width, self.height)
        if layout is not None:
            self.buttons = layout.buttons(self.width, self.height)

    def close(self) -> None:
        closer = getattr(self.device, "close", None)
        if closer is not None:
            closer()

    def summary(self) -> dict:
        return {"moves": self.moves, "actions": self.actions,
                "blocked": self.blocked, "allow": sorted(self.allow),
                "kinds": dict(self.kinds), "node": self.node,
                "frame_id": self.frame_id}


# ---------------------------------------------------------------- fight tap
FIGHT_INTERVAL = 0.40   # s between physical attack taps, the weapon cadence


def fight_plan(*, armed: bool, node, gate, now: float, last_at: float,
               super_ready: bool, enemy_count: int | None,
               player=None, target=None, width: float = 0.0,
               layout=None) -> dict:
    """The physical fight tap's decision, with the reason it stopped.

    One owner for the rule `LiveSession._fight_tap` applies.  The live route
    sends this plan, and the offline bench asks the same function on saved
    frames, so a measured "no shot" cannot come from a copy that drifted.

    `enemy_count=None` means the cheap checks passed and the caller still owes
    the enemy scan: the plan asks for it with action `scan` before it can name
    a shot.  The scan is the expensive part, and a menu frame must not pay it.
    """
    if gate is None:
        return {"action": None, "reason": "no_device"}
    if node != Screen.MATCH:
        return {"action": None, "reason": "not_match"}
    if not gate.fresh():
        return {"action": None, "reason": "stale_frame"}
    if not armed:
        return {"action": None, "reason": "not_armed"}
    if now - last_at < FIGHT_INTERVAL:
        return {"action": None, "reason": "cadence"}
    if enemy_count is None:
        return {"action": "scan", "reason": "enemy_scan"}
    if enemy_count <= 0:
        return {"action": None, "reason": "no_enemy"}
    if (super_ready and layout is not None and player is not None
            and target is not None and width):
        distance = math.hypot(target[0] - player[0], target[1] - player[1])
        if distance <= width * 0.50:
            return {"action": "super", "reason": "super"}
    return {"action": "attack", "reason": "attack"}


class ShadowDevice:
    """A device that records the command it would have sent and sends nothing.

    This is what makes a rehearsal honest: the same brain, the same frames,
    the same decisions, zero touches.
    """

    KEEP = 40

    def __init__(self, layout: Layout, width: int, height: int):
        self.buttons = layout.buttons(width, height)
        self.moves = 0
        self.actions = 0
        self.total = 0
        self.commands: list[str] = []
        self.last_command: str | None = None

    def resize(self, width: int, height: int,
               layout: Layout | None = None) -> None:
        if layout is not None:
            self.buttons = layout.buttons(int(width), int(height))

    def _record(self, command: str) -> None:
        self.total += 1
        # The last command regardless of dedup: a capture replay prints what
        # this frame would have sent, and a repeated swipe is still a command.
        self.last_command = command
        if len(self.commands) < self.KEEP and (not self.commands
                                               or self.commands[-1] != command):
            self.commands.append(command)

    def move(self, origin, movement, radius: float = 100.0):
        self.moves += 1
        mag = (movement[0] ** 2 + movement[1] ** 2) ** 0.5
        if mag < 1e-6:
            return
        scale = min(1.0, mag / 75.0) * radius
        tx = origin[0] + movement[0] / mag * scale
        ty = origin[1] + movement[1] / mag * scale
        self._record("swipe %d,%d -> %d,%d"
                     % (origin[0], origin[1], round(tx), round(ty)))

    def tap(self, x, y):
        self.actions += 1
        self._record("tap %d,%d" % (x, y))

    def ability(self, center, angle=None, rng=None, reach: float = 120.0):
        self.actions += 1
        self._record("ability %.0f,%.0f %s" % (
            center[0], center[1], "aimed" if angle is not None else "tap"))

    def summary(self) -> dict:
        return {"moves": self.moves, "actions": self.actions,
                "would_send": self.total, "shown": len(self.commands)}


# ---------------------------------------------------------------- session
STOP_FILE = os.path.join(tempfile.gettempdir(), "vanta.stop")


def abort_pressed() -> bool:
    """A stop that does not need console focus.

    ESC is read from the console when it has focus. During a live run the
    user is watching the emulator, so focus is usually elsewhere and a
    console-only key is not a deadman switch. Creating the stop file works
    from any window:

        echo stop > %TEMP%\\vanta.stop
    """
    if os.path.exists(STOP_FILE):
        try:
            os.remove(STOP_FILE)
        except OSError:
            pass
        return True
    if os.name != "nt":
        return False
    try:
        import msvcrt
    except ImportError:                      # pragma: no cover - non-Windows
        return False
    while msvcrt.kbhit():
        if msvcrt.getwch() == "\x1b":
            return True
    return False


class _CaptureWorker:
    """Grab frames on their own thread and keep only a short recent buffer."""

    def __init__(self, capture, stop=None, keep: int = 8, max_fps: float = 60.0):
        self.capture = capture
        self.stop = stop
        self._stop = threading.Event()
        self._buffer: deque = deque(maxlen=max(2, int(keep)))
        self._condition = threading.Condition()
        self._thread = threading.Thread(target=self._loop, name="vanta-capture",
                                        daemon=True)
        self._started = 0.0
        self._count = 0
        self._error: str | None = None
        self._period = 1.0 / max(1.0, float(max_fps))

    def start(self) -> None:
        self._started = time.perf_counter()
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set() and (self.stop is None
                                           or not self.stop.is_set()):
            tick = time.perf_counter()
            try:
                frame = self.capture()
            except Exception as error:
                # Any failure must reach the decision loop. A silent thread
                # death would leave its last frame in the buffer forever.
                self._error = str(error) or type(error).__name__
                time.sleep(0.10)
                continue
            if frame is None:
                time.sleep(0.05)
                continue
            with self._condition:
                self._buffer.append((time.perf_counter(), frame))
                self._count += 1
                self._condition.notify_all()
            left = self._period - (time.perf_counter() - tick)
            if left > 0:
                time.sleep(left)

    def latest(self) -> tuple[float, object] | None:
        with self._condition:
            if not self._buffer:
                return None
            return self._buffer[-1]

    def stop_worker(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    @property
    def count(self) -> int:
        return self._count

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def fps(self) -> float:
        seconds = time.perf_counter() - self._started if self._started else 0.0
        return self._count / seconds if seconds > 0 else 0.0


# The warmup rate a capture must hold before the route is allowed to fight.
# scrcpy can hold the fast threshold; a 1280x720 ADB PNG pump measures about
# 4.2 fps on this machine, so a fixed 8 fps refused every run on the only
# working source.  The ADB threshold is the measured floor, not a promise.
ADB_WARMUP_MIN_FPS = 3.0


def warmup_min_fps(sources) -> float:
    """The rate the active source can honestly hold."""
    names = " ".join(str(name).lower() for name in (sources or {}))
    return ADB_WARMUP_MIN_FPS if "adb" in names else WARMUP_MIN_FPS


def dominant_source(sources) -> str:
    """The source that delivered the most seconds in the warmup."""
    if not sources:
        return "unknown"
    return max(sources, key=lambda name: float(
        (sources.get(name) or {}).get("seconds", 0.0) or 0.0))


def prewarm_reason(report) -> str:
    """A halt message that names the source and the failed half.

    The old message printed the fps need and the bad percentage even when the
    gate had failed with a healthy rate; the operator could not tell a slow
    capture from a HUD that never showed a player bar.
    """
    source = report.get("source") or "capture"
    if report.get("error"):
        return "prewarm failed on %s: %s" % (source, report["error"])
    fps = float(report.get("fps", 0.0) or 0.0)
    need = float(report.get("min_fps", WARMUP_MIN_FPS) or 0.0)
    if fps < need:
        return "prewarm failed on %s: %.1f fps, need %.1f" % (source, fps, need)
    bad_pct = float(report.get("bad_pct", 0.0) or 0.0)
    if bad_pct >= WARMUP_MAX_BAD_PCT:
        return "prewarm failed on %s: %.1f%% bad frames, need under %.0f" % (
            source, bad_pct, WARMUP_MAX_BAD_PCT)
    gate = report.get("gate") or {}
    readings = gate.get("readings") or []
    player = sum(1 for row in readings if row.get("player"))
    attack = sum(1 for row in readings if row.get("attack"))
    enemy = sum(1 for row in readings if row.get("enemy"))
    return ("prewarm failed on %s: match gate best streak %s of %s frames "
            "(own bar %d, attack %d, enemy %d)"
            % (source, gate.get("best_streak", 0), gate.get("need", 5),
               player, attack, enemy))


class LiveStatus:
    """The window's side of a live run: one JSONL file, one writer.

    The child writes one complete line per event and flushes it. The desktop
    reads the file by byte offset; it never parses the child's stdout, because
    a windowed child has no console and a full pipe would stall the match.
    The records are small: a status once a second, the combat actions the gate
    really sent, and one result when the run closes.
    """

    # The input gate already counts the taps it sent; these are the two that
    # have a name on screen. A move is not a dodge, so it is not guessed here.
    KINDS = (("attack", "shot"), ("super", "super"))

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self._fh = open(self.path, "w", encoding="utf-8")
        self._lock = threading.Lock()
        self._started = time.monotonic()
        self._last_status = 0.0
        self._last_at = self._started
        self._frames = 0
        self._kinds: dict[str, int] = {}
        self._last_action: dict[str, float] = {}
        self._match_s = 0.0
        self._in_match = False
        self._sample_at = self._started
        self._result: str | None = None

    def _write(self, payload: dict) -> None:
        line = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        with self._lock:
            if self._fh is None:
                return
            try:
                self._fh.write(line + "\n")
                self._fh.flush()
            except (OSError, ValueError):
                self._fh = None

    def attach(self, bot) -> None:
        """Name a real dodge decision; the tap gate cannot see it."""
        reporter = getattr(bot, "dodge_report", None)
        if reporter is None:
            return
        original = reporter.record_decision

        def record(direction, now, **fields):
            if direction is not None and not fields.get("suppressed"):
                self.action("dodge")
            return original(direction, now, **fields)

        reporter.record_decision = record

    def action(self, kind: str, *, gap: float = 0.25) -> None:
        """One action, throttled per kind so a held trigger cannot flood."""
        now = time.monotonic()
        if now - self._last_action.get(kind, 0.0) < gap:
            return
        self._last_action[kind] = now
        self._write({"t": round(time.time(), 4), "event": "action",
                     "kind": kind})

    def sample(self, run) -> None:
        """Once a second: fps from real frame deltas, match clock, actions."""
        now = time.monotonic()
        if now - self._last_status < 1.0:
            return
        self._last_status = now
        auto = getattr(run, "full_auto", None)
        state = str(getattr(getattr(auto, "state", None), "value", "") or "")
        seconds = max(1e-6, now - self._last_at)
        frames = int(getattr(run, "frames", 0) or 0)
        fps = ((frames - self._frames) / seconds
               if self._frames else frames / max(1e-6, now - self._started))
        self._frames = frames
        self._last_at = now
        if state == "in_match":
            if not self._in_match:
                self._match_s = 0.0
                self._sample_at = now
            self._in_match = True
            self._match_s += now - self._sample_at
            self._sample_at = now
        else:
            self._in_match = False
        api = getattr(getattr(run, "bot", None), "api", None)
        mode = getattr(api, "mode", None)
        objective = str(getattr(mode, "objective", "") or "")
        outcome = None
        observation = getattr(auto, "last_observation", None)
        if observation is not None:
            outcome = (getattr(observation, "signals", None) or {}).get("outcome")
        if outcome not in ("victory", "defeat", "draw"):
            outcome = None
        self._write({
            "t": round(time.time(), 4), "event": "status",
            "fps": round(max(0.0, fps), 1), "frames": frames,
            "match_s": round(self._match_s, 1), "state": state,
            "objective": objective, "outcome": outcome,
        })
        policy = getattr(getattr(run, "bot", None), "device", None)
        kinds = getattr(policy, "kinds", None) or {}
        for source, kind in self.KINDS:
            count = int(kinds.get(source, 0) or 0)
            delta = max(0, count - self._kinds.get(source, 0))
            self._kinds[source] = count
            for _ in range(min(delta, 3)):
                self.action(kind)
        # The objective is a reading, not a tap: `objective_point` exists
        # before any input, so turning it into an action would claim a touch
        # the device never received.
        if outcome and outcome != self._result:
            self._result = outcome
            self._write({"t": round(time.time(), 4), "event": "result",
                         "outcome": outcome, "reason": "result screen"})

    def finish(self, run, reason: str = "") -> None:
        """One terminal record: a real outcome, or ended with its reason."""
        outcome = self._result
        if outcome is None:
            auto = getattr(run, "full_auto", None)
            observation = getattr(auto, "last_observation", None)
            outcome = (getattr(observation, "signals", None) or {}).get("outcome")
        if outcome not in ("victory", "defeat", "draw"):
            outcome = "ended"
        self._write({"t": round(time.time(), 4), "event": "result",
                     "outcome": outcome, "reason": str(reason or "")})
        self.close()

    def close(self) -> None:
        with self._lock:
            if self._fh is not None:
                try:
                    self._fh.close()
                except OSError:
                    pass
                self._fh = None


class LiveSession:
    """One live run: frames through the brain, with every guard in one place."""

    def __init__(self, source, detector, bot, seconds: float = 20.0,
                 fps: float = 30.0, player_grace: float = 8.0, stop=None,
                 on_report=None, size: tuple[int, int] | None = None,
                 keep_playing: bool = False, full_auto=None,
                 layout: Layout | None = None, result_dir: str | None = None,
                 learning=None, frame_guard=None, on_bad_frame=None,
                 on_good_frame=None, warmup: float = 0.0, tap_guard=None):
        self.source = source
        self.detector = detector
        self.bot = bot
        self.seconds = max(0.5, float(seconds))
        self.fps = max(1.0, float(fps))
        self.player_grace = max(0.5, float(player_grace))
        # A real session can watch the result and the next lobby without
        # sending anything: the player bar coming back starts the next match.
        # Without it, one run is one match, which is the old behaviour.
        # Full auto owns the transitions through menus, so the player bar
        # disappearing is expected and must not end the run. Its own recovery
        # budget is the watchdog now.
        self.full_auto = full_auto
        # One screen reader for the action gate.  Full auto has its own
        # reader; a run without menus still classifies every frame before the
        # brain can move.  A stale node is never a combat node.
        self.screen_vision = ScreenVision()
        self.node_hysteresis = NodeHysteresis(frames=3, result_frames=5)
        self.capture_worker: _CaptureWorker | None = None
        self.last_node: Screen | None = None
        self.fast_reads = 0
        self.full_reads = 0
        # A full read every tenth decision catches menu changes and guards
        # against a stale fast label.  Between those frames, a stable MATCH
        # uses only the bar and result regions.
        self.fast_every = 10
        self.fight_taps = 0
        self.super_taps = 0
        self._last_fight_at = 0.0
        self.keep_playing = bool(keep_playing) or full_auto is not None
        self.stop = stop
        self.on_report = on_report
        self.size = size
        self.layout = layout
        self.result_dir = result_dir
        self.learning = learning
        self.frame_guard = frame_guard
        self.on_bad_frame = on_bad_frame
        self.on_good_frame = on_good_frame
        self.warmup = max(0.0, float(warmup or 0.0))
        self.tap_guard = tap_guard
        self.warmup_report: dict | None = None
        # Without a warmup there is no gate to pass; the explicit `--arm` is
        # the consent.  With one, fighting stays closed until it passes.
        self.armed = self.warmup <= 0.0
        self._warmup_done = self.warmup <= 0.0
        self.source_switches: list[dict] = []
        self.bad_frames = 0
        self.recovery = SessionRecovery()
        self._bad_reload_at = 0.0
        self._bad_reloads = 0
        self._bad_skips = 0
        self._bad_streak = 0
        self._bad_grace = False
        self.result_shots = 0
        self._result_saved = False
        self._match_started: float | None = None
        self._match_frames = 0
        self._match_actions = 0
        self._captured_frame = None
        self._captured_at = 0.0
        self._last_grab_ms = 0.0
        self.capture_reuses = 0
        self.capture_skips = 0
        self.resizes = 0
        # A mismatching frame is not read by the brain and must not reach the
        # menu cycle either: `last_frame` is the rejected pixels and the
        # detector's bars are from the previous geometry.
        self.geometry_skips = 0
        self.seen_player = False
        self.started = 0.0
        self.frames = 0
        self.reason = "time"
        self.lost_at: float | None = None
        self.device_error_frames = 0

    def _fight_tap(self, frame, node, now: float | None = None) -> None:
        """Physical attack taps in a live match, at the weapon cadence.

        The playstyle can miss a target when its bar is hidden by a bush.
        The gate still has the wider enemy-bar pass, so this sends a real tap
        on the attack button (and a super when it is charged and the enemy is
        within half a screen).  The input policy owns the freshness and node
        check; a refused tap is not counted.

        The decision itself is `fight_plan`, the one function the offline
        bench calls as well; this method only sends its answer.
        """
        gate = getattr(self.bot, "device", None)
        moment = time.monotonic() if now is None else now
        world = getattr(self.bot, "last_world", None)

        def plan(enemy_count, target):
            return fight_plan(
                armed=self.armed, node=node, gate=gate, now=moment,
                last_at=self._last_fight_at,
                super_ready=bool(self.bot.actions.get("super_ready")),
                enemy_count=enemy_count,
                player=getattr(world, "player_pos", None), target=target,
                width=getattr(world, "width", 0) or 0, layout=self.layout)

        answer = plan(None, None)
        if answer["action"] == "scan":
            enemies = find_enemy_bars(frame)
            answer = plan(len(enemies),
                          enemies[0].rect.center if enemies else None)
        if answer["action"] is None:
            return
        if answer["action"] == "super":
            before = gate.actions
            gate.ability_normalized(self.layout.super_)
            if gate.actions > before:
                self.super_taps += 1
                self._last_fight_at = moment
                return
        before = gate.actions
        point = self.layout.attack if self.layout is not None else (0.889, 0.747)
        gate.tap_normalized(*point)
        if gate.actions > before:
            self.fight_taps += 1
            self._last_fight_at = moment

    def _halt(self, reason: str) -> None:
        self.reason = reason
        # A stopped run must leave the last frame and the node it was on.
        # Without them a menu or a lost match cannot be reproduced.
        try:
            import json

            import cv2

            folder = logs_dir()
            os.makedirs(folder, exist_ok=True)
            if self._captured_frame is not None:
                cv2.imwrite(os.path.join(folder, "run-crash-last.png"),
                            self._captured_frame)
            node = getattr(self.full_auto, "last_screen", None)
            state = getattr(self.full_auto, "state", None)
            with open(os.path.join(folder, "run-crash.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"reason": reason,
                           "node": getattr(node, "value", str(node)),
                           "state": getattr(state, "value", str(state)),
                           "frames": self.frames,
                           "actions": self.actions}, handle, indent=2)
        except Exception:
            pass
        if self.stop is not None:
            self.stop.set()

    def _capture_step_frame(self):
        """One step capture: three tries, then HOME + relaunch and 20 s."""
        capturer = getattr(self.bot, "capture", None)
        bad = None
        frame = None
        for attempt in range(3):
            frame = capturer() if capturer is not None else getattr(
                self.bot, "last_frame", None)
            bad = (self.frame_guard.check(frame)
                   if self.frame_guard is not None else None)
            if not bad:
                if self.on_good_frame is not None:
                    self.on_good_frame()
                return frame, None
            self.bad_frames += 1
            if self.full_auto is not None:
                note = getattr(self.full_auto, "note_bad_frame", None)
                if note is not None:
                    note()
            if attempt < 2:
                time.sleep(0.5)
        if self.on_bad_frame is not None:
            acted = self.on_bad_frame(bad)
            if acted is not False:
                time.sleep(20.0)
            self.frame_guard.reset()
            frame = capturer() if capturer is not None else frame
            bad = (self.frame_guard.check(frame)
                   if self.frame_guard is not None else None)
            if not bad:
                if self.on_good_frame is not None:
                    self.on_good_frame()
                return frame, None
            self.bad_frames += 1
        return frame, bad

    def step_once(self) -> dict:
        """Capture, decide, touch and confirm exactly one menu step."""
        self.started = time.perf_counter()
        frame, bad = self._capture_step_frame()
        if bad:
            return self._step_summary("renderer: %s" % bad, 0, None)
        try:
            self.bot.step(frame=frame)
        except GeometryError as error:
            return self._step_summary(str(error), 0, None)
        except Exception as error:
            return self._step_summary(
                "engine: %s" % (str(error) or type(error).__name__), 0, None)
        self.frames += 1
        if self.full_auto is None:
            return self._step_summary("step", 1, None)
        report = self.full_auto.step(
            getattr(self.bot, "last_frame", None),
            bars=getattr(self.detector, "bars", []) or [],
            now=time.perf_counter(),
            stage=getattr(getattr(self.bot, "stage", None), "stage", None),
            live=bool(getattr(self.bot, "live_match", False)))
        confirmed = None
        captures = 0
        deadline = time.perf_counter() + max(
            8.0, self.full_auto.policy.pick_step_timeout + 2.0)
        while (self.full_auto.pending_action is not None
               and time.perf_counter() < deadline):
            time.sleep(0.4)
            next_frame, bad = self._capture_step_frame()
            if bad:
                report["capture_error"] = bad
                break
            captures += 1
            confirmed = self.full_auto.confirm(
                next_frame,
                bars=getattr(self.detector, "bars", []) or [],
                now=time.perf_counter())
            if confirmed is not None:
                break
        if self.full_auto.pending_action is not None:
            # A step does not leave an action open for the next invocation.
            self.full_auto.record("step_abandoned",
                                  action=self.full_auto.pending_action)
            self.full_auto._awaiting = None
        result = self._step_summary("step", 1 + captures, report,
                                    confirmed=confirmed)
        self.full_auto.record(
            "step_result", frames=result["frames"], seconds=result["seconds"],
            reason=result["reason"], bad_frames=result["bad_frames"],
            action=result["action"], screen=result["screen"],
            phase=result["phase"], pending=result["pending"],
            confirmed=result["confirmed"])
        return result

    def _step_summary(self, reason, frames, report, confirmed=None) -> dict:
        report = report or {}
        return {
            "frames": frames,
            "seconds": round(time.perf_counter() - self.started, 2),
            "fps": 0.0,
            "reason": reason,
            "seen_match": False,
            "stage": getattr(getattr(self.bot, "stage", None), "stage", None),
            "actions": 0,
            "bars": len(getattr(self.detector, "bars", []) or []),
            "held": len(getattr(self.detector, "hold", []) or []),
            "identified": int(getattr(self.detector, "ids", 0) or 0),
            "scene": getattr(self.detector, "scene", None),
            "model_errors": int(getattr(self.detector, "errors", 0) or 0),
            "resizes": 0,
            "geometry_skips": 0,
            "result_shots": self.result_shots,
            "bad_frames": self.bad_frames,
            "step": report or None,
            "confirmed": confirmed,
            "action": report.get("action"),
            "screen": report.get("screen"),
            "phase": report.get("phase"),
            "pending": report.get("pending"),
            "full_auto": (self.full_auto.summary()
                          if self.full_auto is not None else None),
        }

    def _source_stats(self) -> dict:
        getter = getattr(self.source, "stats", None)
        if getter is None:
            return {}
        try:
            return getter() or {}
        except Exception:
            return {}

    def _drain_source_events(self) -> None:
        drain = getattr(self.source, "drain_events", None)
        if drain is None:
            return
        try:
            events = drain()
        except Exception:
            return
        for event in events:
            if event.get("event") == "source_switch":
                self.source_switches.append(dict(event))
            if self.full_auto is not None:
                name = event.get("event") or "source_event"
                fields = {key: value for key, value in event.items()
                          if key != "event"}
                try:
                    self.full_auto.record(name, **fields)
                except Exception:
                    pass

    @staticmethod
    def _stats_delta(before: dict, after: dict) -> dict:
        old = before.get("sources") or {}
        new = after.get("sources") or {}
        out = {}
        for name, row in new.items():
            previous = old.get(name) or {}
            frames = max(0, int(row.get("frames", 0))
                         - int(previous.get("frames", 0)))
            bad = max(0, int(row.get("bad", 0))
                      - int(previous.get("bad", 0)))
            seconds = max(0.0, float(row.get("seconds", 0.0))
                          - float(previous.get("seconds", 0.0)))
            out[name] = {
                "frames": frames, "bad": bad,
                "seconds": round(seconds, 3),
                "fps": round(frames / seconds, 2) if seconds else 0.0,
            }
        return out

    def _run_warmup(self, capturer, trigger_frame) -> dict:
        """Thirty seconds of MATCH, capture only, with no touch."""
        started = time.monotonic()
        before_stats = self._source_stats()
        before_bad = self.bad_frames
        before_switches = len(self.source_switches)
        frames = 1
        bad = 0
        last = trigger_frame
        error = None
        gate_shots = [trigger_frame] if trigger_frame is not None else []
        proof_hits = 0
        clock_hits = 0
        gate_at = 0.0
        keep_at = 0.0
        gate_every = max(1.0, self.warmup / 12.0)
        while time.monotonic() - started < self.warmup:
            if self.stop is not None and self.stop.is_set():
                break
            try:
                last = capturer()
            except (OSError, RuntimeError) as exc:
                error = str(exc) or type(exc).__name__
                break
            frames += 1
            self.frames += 1
            # Sample the warmup instead of keeping its first five frames:
            # a spawn animation can own those, and the gate then failed on
            # the only frames it saw.  Twelve samples spread over the run
            # give `consecutive` a real five-frame streak to find.
            since = time.monotonic() - started
            if (len(gate_shots) < 12 and since - gate_at >= gate_every
                    and last is not None):
                gate_shots.append(last)
                gate_at = since
                # The proof the state gate already trusts: own bar, match
                # clock and lit attack ring.  A match that shows it three
                # times in the warmup is playable even if the spawn
                # animation broke the five-frame gate streak.
                try:
                    signals = match_signals(last, last.shape[1],
                                            last.shape[0])
                    if signals.get("proven"):
                        proof_hits += 1
                    # The clock pill is match-only; menus and the result
                    # panel never carry it.  A window of it is the proof
                    # when the intro breaks the five-frame streak.
                    if signals.get("match"):
                        clock_hits += 1
                except Exception:
                    pass
            reason = (self.frame_guard.check(last)
                      if self.frame_guard is not None else None)
            if reason:
                bad += 1
                self.bad_frames += 1
                if self.full_auto is not None:
                    note = getattr(self.full_auto, "note_bad_frame", None)
                    if note is not None:
                        note()
            # Keep the player alive while the route samples frames: the
            # game kicks an idle player in about half a minute, and the
            # warmup owns the input for its whole window.
            since = time.monotonic() - started
            if last is not None and since - keep_at >= 3.0:
                keep_at = since
                # Only a proven live frame may get the push.  Without this
                # the keepalive fired on a brawler lobby the gate misread as
                # a match and touched a menu.
                try:
                    proof = bool(match_signals(
                        last, last.shape[1],
                        last.shape[0]).get("proven"))
                except Exception:
                    proof = False
                driver = getattr(getattr(self, "bot", None), "device", None)
                keep = getattr(driver, "keepalive_move", None)
                origin = getattr(getattr(self, "bot", None), "origin", None)
                if proof and keep is not None and origin is not None:
                    try:
                        keep(origin, (12.0, 0.0))
                    except Exception:
                        pass
            self._drain_source_events()
            if self.stop is not None and self.stop.is_set():
                break
        elapsed = max(1e-6, time.monotonic() - started)
        after_stats = self._source_stats()
        sources = self._stats_delta(before_stats, after_stats)
        source_bad = sum(int(row.get("bad", 0)) for row in sources.values())
        bad_total = bad + source_bad
        min_fps = warmup_min_fps(sources)
        verdict = warmup_verdict(frames, elapsed, bad_total, min_fps=min_fps)
        verdict["source"] = dominant_source(sources)
        if error:
            verdict["error"] = error
            verdict["passed"] = False
        if source_bad:
            verdict["source_bad"] = source_bad
        verdict["sources"] = sources
        verdict["switches"] = [dict(event) for event
                               in self.source_switches[before_switches:]]
        verdict["session_bad"] = self.bad_frames - before_bad
        verdict["warmup"] = self.warmup
        # A real match gate: own bar, ready attack and one enemy bar for five
        # consecutive frames.  The old three-bar rule waited for a layout the
        # game does not guarantee; this one is still strict about a live HUD.
        gate = gate_frames(gate_shots)
        if proof_hits >= 3 or clock_hits >= 8:
            # The spawn animation at ~6 fps leaves the strict five-frame
            # streak at 3; the clock pill over the window is the same
            # match-only proof without demanding consecutive frames.
            gate["passed"] = True
            gate["proof_hits"] = proof_hits
            gate["clock_hits"] = clock_hits
        verdict["gate"] = gate
        # The sampling pattern (bar+clock+attack) cannot pass on the Idle
        # Disconnect dialog: the dialog hides the HUD.  Name the real image
        # so the loop can hand control to the farm instead of halting.
        try:
            from .fullauto import Screen as _Screen
            from .fullauto import ScreenVision as _Vision
            if (last is not None
                    and _Vision().read(last).screen == _Screen.DISCONNECT):
                verdict["blocked_by"] = "disconnect"
        except Exception:
            pass
        verdict["proof_hits"] = proof_hits
        if not gate.get("passed"):
            verdict["passed"] = False
            try:
                import cv2
                os.makedirs("logs", exist_ok=True)
                cv2.imwrite("logs/gate-fail-last.png", last)
            except Exception:
                pass
        self.warmup_report = verdict
        if self.full_auto is not None:
            try:
                self.full_auto.record("prewarm", **verdict)
            except Exception:
                pass
        return verdict

    def run(self) -> dict:
        self.started = time.perf_counter()
        period = 1.0 / self.fps
        deadline = self.started + self.seconds
        # Capture and decision are separate on purpose.  A slow classifier
        # may skip frames, but it must not stop the source from producing
        # them.  The warmup owns its own capture loop, so it stays serial.
        _capturer = getattr(self.bot, "capture", None)
        worker = None
        if _capturer is not None and self.warmup <= 0.0:
            worker = _CaptureWorker(_capturer, self.stop, max_fps=self.fps)
            worker.start()
            self.capture_worker = worker
        while time.perf_counter() < deadline:
            if self.stop is not None and self.stop.is_set():
                break
            if abort_pressed():
                self._halt("ESC pressed")
                break
            tick = time.perf_counter()
            now = tick
            # A recoverable failure never ends the run: wait out the backoff
            # (2, 5, 15 s, then every 15 s), then restart the cycle.  Only
            # Stop, ESC and the time limit end the session.
            if self.recovery.active:
                if self.recovery.waiting(now):
                    time.sleep(min(0.1, max(0.01, self.recovery.remaining(now))))
                    continue
                if self.full_auto is not None:
                    self.full_auto.retry_failed(now)
                if self.frame_guard is not None:
                    self.frame_guard.reset()
                self._bad_streak = 0
                self._bad_grace = False
                self._bad_skips = 0
                self._bad_reloads = 0
                print("  retry %d: %s" % (self.recovery.failures,
                                         self.recovery.reason or "recovering"),
                      flush=True)
                if self.full_auto is not None:
                    note = getattr(self.full_auto, "record", None)
                    if note is not None:
                        try:
                            note("retry_begin", reason=self.recovery.reason,
                                 attempt=self.recovery.failures)
                        except Exception:
                            pass
            capturer = getattr(self.bot, "capture", None)
            # Capture only when the cycle has a decision to make.  Menus are
            # static: four fresh decisions a second are enough.  In a match,
            # a recent frame is reused instead of waiting for another one;
            # a frame older than 250 ms is never used to decide a touch.
            in_match = (getattr(self.full_auto, "state", None)
                        == CycleState.IN_MATCH
                        or getattr(self.full_auto, "last_screen", None)
                        == Screen.MATCH)
            cache_age = now - self._captured_at
            reuse = bool(in_match and self._captured_frame is not None
                         and cache_age <= 0.250
                         and self._last_grab_ms >= 80.0)
            # The capture worker already keeps a fresh frame; skipping the
            # decision here would throw away every frame after the first.
            menu_wait = bool(worker is None and not in_match
                             and self._captured_frame is not None
                             and cache_age < 0.250)
            # The stage machine drops out of MATCH after three frames
            # without a player bar. BlueStacks hides that bar behind a bush,
            # so the screen reader's match evidence from the previous frame
            # must hold the stage open before the brain decides to move.
            if (self.full_auto is not None
                    and (getattr(self.full_auto, "last_screen", None) == Screen.MATCH
                         or getattr(self.full_auto, "state", None) == CycleState.IN_MATCH)):
                stage = getattr(getattr(self.bot, "stage", None),
                                "stage", None)
                if (stage is not None
                        and getattr(stage, "value", stage) != "match"):
                    self.bot.stage.observe(True)
            gate = getattr(self.bot, "device", None)
            if gate is not None and hasattr(gate, "combat_enabled"):
                # The farm owns the match state; the live proof owns the
                # screen.  The old rule also demanded last_screen == MATCH,
                # and a menu template flicker during a real match closed the
                # gate for the whole match (0 actions in 87 s).  The proof
                # already rejects the named menus and needs the player bar.
                gate.combat_enabled = (
                    self.full_auto is None
                    or (self.full_auto.state == CycleState.IN_MATCH
                        and bool(getattr(self.bot, "live_match", False))))
            captured = None
            captured_at = None
            if self.frame_guard is not None or worker is not None:
                try:
                    bad = None
                    if worker is not None:
                        if worker.error:
                            self._halt("capture: %s" % worker.error)
                            break
                        pair = worker.latest()
                        if pair is None:
                            time.sleep(0.01)
                            continue
                        captured_at, captured = pair
                        self._last_grab_ms = 0.0
                        self._captured_frame = captured
                        self._captured_at = captured_at
                        if self.frame_guard is not None:
                            bad = self.frame_guard.check(captured)
                    elif reuse:
                        captured = self._captured_frame
                        captured_at = self._captured_at
                        self.capture_reuses += 1
                    elif capturer is not None:
                        grab_at = time.perf_counter()
                        captured = capturer()
                        captured_at = time.perf_counter()
                        self._last_grab_ms = ((captured_at - grab_at)
                                              * 1000.0)
                        self._captured_frame = captured
                        self._captured_at = captured_at
                        bad = self.frame_guard.check(captured)
                except (OSError, RuntimeError) as error:
                    self._halt("capture: %s" % (str(error) or type(error).__name__))
                    break
                if bad:
                    self.bad_frames += 1
                    self._bad_streak += 1
                    if self.full_auto is not None:
                        note = getattr(self.full_auto, "note_bad_frame", None)
                        if note is not None:
                            note()
                    if (self._bad_streak >= 3
                            and self.on_bad_frame is not None
                            and time.monotonic() - self._bad_reload_at >= 20.0):
                        # A match load can be black for more than three adb
                        # frames.  Give it five seconds before the reload;
                        # reloading the activity mid-load turned one normal
                        # transition into a black/reload loop.
                        if not self._bad_grace:
                            self._bad_grace = True
                            time.sleep(5.0)
                            continue
                        acted = self.on_bad_frame(bad)
                        self._bad_reload_at = time.monotonic()
                        self.frame_guard.reset()
                        self._bad_streak = 0
                        self._bad_grace = False
                        self._bad_skips = 0
                        self._bad_reloads = 0
                        if acted is False:
                            # The game is alive in front: nothing was reloaded.
                            # Three skipped rounds mean the capture itself is
                            # unusable (geometry, bars); wait and retry instead
                            # of relaunching the game or giving up.
                            self._bad_skips += 1
                            if self._bad_skips >= 3:
                                reason = (
                                    "capture unreadable while Brawl Stars is "
                                    "already running (%s)" % bad)
                                delay = self.recovery.fail(reason,
                                                           time.monotonic())
                                print("  %s; retrying in %.0fs (attempt %d)"
                                      % (reason, delay, self.recovery.failures),
                                      flush=True)
                                if self.full_auto is not None:
                                    note = getattr(self.full_auto, "record", None)
                                    if note is not None:
                                        note("retry_wait", reason=reason,
                                             delay=delay,
                                             attempt=self.recovery.failures)
                        else:
                            self._bad_skips = 0
                            if self._bad_reloads >= 3:
                                reason = "renderer stayed black after 3 reloads"
                                delay = self.recovery.fail(reason,
                                                           time.monotonic())
                                print("  %s; retrying in %.0fs (attempt %d)"
                                      % (reason, delay, self.recovery.failures),
                                      flush=True)
                                if self.full_auto is not None:
                                    note = getattr(self.full_auto, "record", None)
                                    if note is not None:
                                        note("retry_wait", reason=reason,
                                             delay=delay,
                                             attempt=self.recovery.failures)
                            else:
                                self._bad_reloads += 1
                    time.sleep(0.5)
                    continue
                self._bad_streak = 0
                self._bad_grace = False
                self._bad_skips = 0
                if self.on_good_frame is not None:
                    self.on_good_frame()
            self._drain_source_events()
            if not self._warmup_done and capturer is not None:
                stage_now = match_stage(
                    getattr(getattr(self.bot, "stage", None), "stage", None),
                    getattr(self, "last_node", None))
                if stage_now == Stage.MATCH:
                    since = getattr(self, "_stage_match_since", None)
                    if since is None:
                        self._stage_match_since = time.monotonic()
                else:
                    self._stage_match_since = None
                since = getattr(self, "_stage_match_since", None)
                # A three-frame hold at the end of a match also reads MATCH;
                # a warmup that starts there samples the result screen and
                # fails.  Start only after the match has held MATCH for 3 s,
                # the screen reader still names MATCH, and the farm started
                # this match from its own lobby PLAY.  A reward popup or a
                # match already running at startup never warms.
                auto_ok = bool(
                    self.full_auto is None
                    or (getattr(self.full_auto, "_play_owned", False)
                        and self.full_auto.state == CycleState.IN_MATCH
                        and getattr(self.bot, "live_match", False)))
                if (stage_now == Stage.MATCH
                        and since is not None
                        and time.monotonic() - since >= 3.0
                        and not auto_ok
                        and not self._warmup_done
                        and getattr(self.bot, "live_match", False)):
                    # A battle inherited at startup cannot wait for the
                    # farm's own PLAY: the game kicks an idle player while
                    # the warmup waits.  The clock pill proves it is a live
                    # match, so the brain takes the fight now.
                    try:
                        proven = bool(match_signals(
                            captured, captured.shape[1],
                            captured.shape[0]).get("match"))
                    except Exception:
                        proven = False
                    if proven:
                        self.armed = True
                        self._warmup_done = True
                        continue
                if (stage_now == Stage.MATCH
                        and since is not None
                        and time.monotonic() - since >= 3.0
                        and time.monotonic() >= getattr(
                            self, "_warmup_retry_at", 0.0)
                        and auto_ok):
                    # A colorful menu can pass the structural match rule at
                    # one frame per second.  The player bar is the proof that
                    # the warmup runs in a match, not in a brawler card.
                    report = self._run_warmup(capturer, captured)
                    if not report.get("passed"):
                        # The warmup owns the loop while it samples.  On a
                        # failure it gives the loop back: the farm dismisses
                        # the dialog, requeues and plays, and the next clean
                        # match retries after the cooldown.  No halt here.
                        self._warmup_fails = getattr(
                            self, "_warmup_fails", 0) + 1
                        self._warmup_retry_at = time.monotonic() + 60.0
                        if self.full_auto is not None:
                            try:
                                self.full_auto.record(
                                    "warmup_deferred",
                                    fails=self._warmup_fails,
                                    blocked_by=report.get("blocked_by"),
                                    reason=prewarm_reason(report))
                            except Exception:
                                pass
                        continue
                    self._warmup_done = True
                    self.armed = True
                    # The long run gets its full seconds after the warmup.
                    deadline += self.warmup
                    if self.frame_guard is not None:
                        self.frame_guard.reset()
                    continue
            if menu_wait and self.full_auto is None:
                # The menu cycle needs a fresh frame on every loop: skipping
                # menu frames left it with two reads in thirty seconds and
                # one stale PLAY tap.
                self.capture_skips += 1
                left = period - (time.perf_counter() - tick)
                if left > 0:
                    time.sleep(left)
                continue
            # Classify this frame before the brain can act.  The full-auto
            # cycle reads the same pixels later for its menus; this early
            # pass is what gives the input gate a node and a frame age for
            # every movement, attack and super.  A collection grid must stop
            # combat input on this frame, not after a blind grace.
            gate = getattr(self.bot, "device", None)
            stable_observation = None
            if gate is not None and hasattr(gate, "see"):
                try:
                    frame_for_node = (captured if captured is not None
                                      else self.bot.last_frame)
                    if frame_for_node is None:
                        raw = None
                    else:
                        quick = None
                        if (self.last_node == Screen.MATCH
                                and self.frames % self.fast_every != 0):
                            quick = self.screen_vision.read_quick(
                                frame_for_node,
                                getattr(self.detector, "bars", None) or None)
                        if quick is not None:
                            raw = quick
                            self.fast_reads += 1
                        else:
                            raw = self.screen_vision.read(
                                frame_for_node,
                                bars=getattr(self.detector, "bars", None) or None)
                            self.full_reads += 1
                except Exception:
                    raw = None
                if raw is not None:
                    stable_observation = self.node_hysteresis.update(
                        raw, now=captured_at or time.monotonic())
                    node = stable_observation.screen
                else:
                    node = Screen.UNKNOWN
                self.last_node = node
                # The stage must not trust the player detector alone: menu art
                # fires it.  The frame proof (own bar, clock pill, lit attack
                # ring) is the only way to MATCH in a live run.
                proof = None
                proof_bar = None
                raw_bar = None
                attack = False
                enemy = False
                match_hud = False
                if frame_for_node is not None:
                    try:
                        signals = match_signals(
                            frame_for_node, frame_for_node.shape[1],
                            frame_for_node.shape[0])
                        proof = bool(signals["proven"])
                        match_hud = bool(signals.get("match"))
                        proof_bar = signals.get("bar")
                        attack = bool(signals.get("attack"))
                    except Exception:
                        proof = None
                    try:
                        # The raw picker is the gate's own detector, but the
                        # bottom HUD has green bars too (the joystick and the
                        # super button).  It is only a witness: the camera
                        # anchor, computed by `match_signals`, always wins.
                        fw = frame_for_node.shape[1]
                        fh = frame_for_node.shape[0]
                        bars = find_bars(frame_for_node)
                        raw_bar = pick_player(bars, fw, fh) if bars else None
                        enemy = any(not b.ally and not b.mate for b in bars)
                    except Exception:
                        raw_bar = None
                proof_bar, disagreed = anchor_choice(proof_bar, raw_bar)
                if disagreed:
                    self._anchor_disagreements = (
                        getattr(self, "_anchor_disagreements", 0) + 1)
                    moment = time.monotonic()
                    if moment - getattr(self, "_anchor_log_at", 0.0) >= 5.0:
                        self._anchor_log_at = moment
                        try:
                            if self.full_auto is not None:
                                self.full_auto.record(
                                    "anchor_disagreement",
                                    anchor=(list(proof_bar.center)
                                            if proof_bar is not None else None),
                                    raw=(list(raw_bar.rect.center)
                                         if raw_bar is not None else None))
                        except Exception:
                            pass
                # The clock pill is not readable on every live frame (the
                # prewarm measured proof_hits 0 while its player+attack+enemy
                # gate held for 12 frames).  The enemy bar is the third live
                # signal the user allowed: with the own bar, a lit attack ring
                # and an enemy bar the frame is a match even with the clock
                # unread.  The named menus still reject it below.
                proven = (bool(proof) or bool(proof_bar is not None
                                             and attack and enemy)
                          or match_hud)
                # A result panel or a collection can carry a bar, a clock
                # shape and a bright button; the named menu wins over the
                # pixel proof.  The auditor found result and brawler_select
                # frames passing the proof; this closes that door.
                menu = node in (Screen.LOBBY, Screen.RESULT, Screen.OFFER,
                                Screen.EXIT_DIALOG, Screen.DISCONNECT)
                if node == Screen.BRAWLER_SELECT and not match_hud:
                    # A real pick page never shows the match clock, the score
                    # band or the player bar.  The screen reader named
                    # brawler_select on seven of eleven real match frames
                    # (a respawn hides the bar), so a HUD match wins over the
                    # label; without the HUD it stays a menu.
                    menu = True
                # One source of truth for the player: the bar the proof just
                # read.  `BarDetector`'s incremental stripe scan can miss a
                # live 720p frame; the world then had no player and the
                # playstyle stayed mute.  The body under that same bar is the
                # player the HUD already trusts.
                self.bot.live_player_body = (
                    Bar(rect=proof_bar, ally=True).body
                    if proof_bar is not None and not menu else None)
                # The user's three-frame rule: one missing clock or attack
                # ring must not stop a live match, and one missing player bar
                # must not close the combat gate for the rest of the match.
                # The hold runs five frames after a proven frame; only a
                # named menu cancels it, so a flicker of the reader drops and
                # a result or a collection still cannot inherit the hold.
                hold = getattr(self, "_proof_hold", 0)
                if proven and not menu:
                    hold = 5
                elif hold > 0:
                    hold -= 1
                self._proof_hold = hold
                held = hold > 0 and not menu
                self.bot.live_match = (bool(proven) and not menu) or held
                self.bot.live_lobby = bool(proof is False
                                           and node == Screen.LOBBY)
                gate.see(frame_for_node, node, seen_at=captured_at,
                         live=bool(self.bot.live_match))
                if captured is not None:
                    self._fight_tap(captured, node)
            try:
                if captured is not None:
                    self.bot.step(frame=captured)
                else:
                    self.bot.step()
            except KeyboardInterrupt:
                self._halt("ESC pressed")
                break
            except GeometryError as error:
                # The reason is the whole message: the frame cannot be read
                # or tapped at this viewport, and a blind frame is worse than
                # a stopped run.
                self._halt(str(error))
                break
            except Exception as error:
                self._halt("engine: %s" % (str(error) or type(error).__name__))
                break
            self.frames += 1
            world = self.bot.api.world
            # A resize or a rotation is a new viewport, not a reason to keep
            # tapping the old pixels. With a layout the loop and the input
            # gate recalculate their zones in place; without one (the legacy
            # caller) there is no safe target to move to, so the old refusal
            # stays. An unsupported new size is refused even with a layout.
            if self.size and (world.width, world.height) != self.size:
                width, height = int(world.width), int(world.height)
                problem = profiles.resolution_problem(width, height)
                rescale = getattr(self.bot, "rescale", None)
                if self.layout is None or rescale is None:
                    self._halt("frame size changed")
                    break
                if problem:
                    self._halt(problem)
                    break
                # `Bot` owns the adoption: it already moved the layout, the
                # device and the detector when the gate accepted the size.
                # This block is the legacy path for a bot with no gate.
                if getattr(self.bot, "geometry", None) is None:
                    rescale(self.layout, width, height)
                    resizer = getattr(getattr(self.bot, "device", None),
                                      "resize", None)
                    if resizer is not None:
                        resizer(width, height, self.layout)
                self.size = (width, height)
                self.resizes += 1
            if self.full_auto is not None:
                if getattr(self.bot, "last_geometry_reason", OK) == GEOMETRY_MISMATCH:
                    self.geometry_skips += 1
                else:
                    try:
                        # The observation and this frame must describe the
                        # same capture, or a saved state PNG can show a newer
                        # scene than the node the cycle acted on.
                        cycle_frame = (captured if captured is not None
                                       else getattr(self.bot, "last_frame", None))
                        self.full_auto.observe(
                            cycle_frame,
                            bars=getattr(self.detector, "bars", []) or [],
                            now=time.perf_counter(),
                            stage=getattr(getattr(self.bot, "stage", None),
                                          "stage", None),
                            observation=stable_observation)
                        # The result buttons are already on their way; this
                        # reads our row once the panel has stopped fading.
                        read_stats = getattr(self.full_auto,
                                             "read_result_stats", None)
                        if read_stats is not None:
                            read_stats(cycle_frame,
                                       now=time.perf_counter())
                    except KeyboardInterrupt:
                        self._halt("ESC pressed")
                        break
                    except Exception as error:
                        self._halt("full auto: %s"
                                   % (str(error) or type(error).__name__))
                        break
                    self._watch_result(getattr(self.bot, "last_frame", None),
                                       time.perf_counter())
                    if self.full_auto.done:
                        reason = (self.full_auto.stop_reason
                                  or "full auto stopped")
                        policy = getattr(self.full_auto, "policy", None)
                        if getattr(policy, "retry_failures", True):
                            delay = self.recovery.fail(reason, time.perf_counter())
                            print("  %s; retrying in %.0fs (attempt %d)"
                                  % (reason, delay, self.recovery.failures),
                                  flush=True)
                            note = getattr(self.full_auto, "record", None)
                            if note is not None:
                                note("retry_wait", reason=reason, delay=delay,
                                     attempt=self.recovery.failures)
                        else:
                            self._halt(reason)
                            break
                    elif self.recovery.active and self.full_auto.state not in (
                            CycleState.IDLE, CycleState.STUCK, CycleState.ERROR):
                        # The cycle is moving again: reset the backoff.
                        attempts = self.recovery.failures
                        if self.recovery.succeeded():
                            print("  recovered after %d retry attempts"
                                  % attempts, flush=True)
                            note = getattr(self.full_auto, "record", None)
                            if note is not None:
                                note("recovered", attempts=attempts)
            if world.player is None:
                self.lost_at = self.lost_at or time.perf_counter()
                if (not self.keep_playing and self.seen_player
                        and time.perf_counter() - self.lost_at > self.player_grace):
                    self._halt("player lost")
                    break
            else:
                self.seen_player = True
                self.lost_at = None
            # One frame of a dropped channel is a channel that had worked
            # and can be reopened on the next step; two in a row is a broken
            # adb. Without the first frame, `AdbDevice` never had a chance
            # to reopen, and a transient drop ended the run.
            if self.bot.stats.last_device_error:
                self.device_error_frames += 1
                if self.device_error_frames >= 2:
                    self._halt("device: %s" % self.bot.stats.last_device_error)
                    break
            else:
                self.device_error_frames = 0
            if self.on_report is not None and self.frames % 15 == 0:
                self.on_report(self)
            left = period - (time.perf_counter() - tick)
            if left > 0:
                try:
                    time.sleep(left)
                except KeyboardInterrupt:
                    self._halt("ESC pressed")
                    break
        if worker is not None:
            worker.stop_worker()
        elapsed = max(1e-6, time.perf_counter() - self.started)
        node_summary = self.node_hysteresis.summary()
        history_path = "logs/node-history.json"
        try:
            os.makedirs("logs", exist_ok=True)
            with open(history_path, "w", encoding="utf-8") as handle:
                json.dump(node_summary, handle, indent=2)
        except Exception:
            history_path = None
        return {
            "frames": self.frames,
            "seconds": round(elapsed, 2),
            "fps": round(self.frames / elapsed, 1),
            "capture_fps": (round(worker.fps, 1) if worker is not None
                            else round(self.frames / elapsed, 1)),
            "node_changes": node_summary["changes"],
            "node_changes_per_min": round(
                node_summary["changes"] / max(elapsed / 60.0, 1e-6), 1),
            "node_sequence": list(node_summary["sequence"]),
            "node_history_path": history_path,
            "screen_fast_reads": self.fast_reads,
            "screen_full_reads": self.full_reads,
            "reason": "stopped" if (self.stop is not None and self.stop.is_set()
                                    and self.reason == "time") else self.reason,
            "retries": self.recovery.failures,
            "last_recovery": self.recovery.reason,
            "seen_match": self.seen_player,
            "stage": getattr(getattr(self.bot, "stage", None), "stage", None),
            "actions": int(getattr(self.bot, "stats", None).actions) if self.bot.stats else 0,
            # Warmup-only pushes, kept out of `moves` and the ledger on
            # purpose: they are not playstyle moves.
            "keepalives": int(getattr(getattr(self.bot, "device", None),
                                     "keepalives", 0) or 0),
            # Identity, from the detector the run actually used: two enemies
            # for a whole match should be a handful of ids, and a handful per
            # frame is a detector that is not tracking anything.
            "bars": len(getattr(self.detector, "bars", []) or []),
            "held": len(getattr(self.detector, "hold", []) or []),
            "identified": int(getattr(self.detector, "ids", 0) or 0),
            "scene": getattr(self.detector, "scene", None),
            "model_errors": int(getattr(self.detector, "errors", 0) or 0),
            "resizes": self.resizes,
            "geometry_skips": self.geometry_skips,
            "full_auto": (self.full_auto.summary()
                          if self.full_auto is not None else None),
            "result_shots": self.result_shots,
            "fight_taps": self.fight_taps, "super_taps": self.super_taps,
            "bad_frames": self.bad_frames,
            "armed": self.armed,
            "warmup": self.warmup_report,
            "sources": self._source_stats(),
            "source_switches": len(self.source_switches),
            "source_switch_events": [dict(event)
                                    for event in self.source_switches],
            "tap_guard": {"cancelled": int(getattr(self.tap_guard,
                                                   "cancelled", 0) or 0)},
            "touch_rate": (self.bot.device.touch_stats()
                           if hasattr(getattr(self.bot, "device", None),
                                      "touch_stats") else {}),
            "capture_cache": {
                "reuses": self.capture_reuses,
                "menu_skips": self.capture_skips,
                "last_grab_ms": round(self._last_grab_ms, 1),
                "max_age_ms": 250,
            },
        }

    def _watch_result(self, frame, now: float) -> None:
        """Save one result panel and teach the learning file once per match."""
        if self.full_auto is None:
            return
        screen = getattr(self.full_auto, "last_screen", None)
        if screen == Screen.MATCH:
            if self._match_started is None:
                self._match_started = now
                self._match_frames = self.frames
                self._match_actions = int(getattr(self.bot, "stats", None).actions
                                          if getattr(self.bot, "stats", None) else 0)
            return
        if screen != Screen.RESULT:
            if screen in (Screen.LOBBY, Screen.MATCHMAKING):
                self._result_saved = False
                self._match_started = None
            return
        if self._result_saved:
            return
        self._result_saved = True
        observation = getattr(self.full_auto, "last_observation", None)
        outcome = (observation.signals.get("outcome")
                   if observation is not None else None)
        if frame is not None and self.result_dir:
            try:
                os.makedirs(self.result_dir, exist_ok=True)
                self.result_shots += 1
                name = "result-live-%s-%02d.png" % (
                    time.strftime("%Y%m%d-%H%M%S"), self.result_shots)
                with open(os.path.join(self.result_dir, name), "wb") as handle:
                    handle.write(png_bytes(frame))
            except OSError:
                pass
        if self.learning is None or self._match_started is None:
            return
        mode = str(getattr(self.bot, "mode", "auto") or "auto")
        brawler = str((getattr(self.bot, "actions", {}) or {}).get("brawler")
                      or "bull")
        actions = int(getattr(self.bot, "stats", None).actions
                      if getattr(self.bot, "stats", None) else 0)
        try:
            self.learning.record(
                mode, brawler, 0, max(0.0, now - self._match_started),
                frames=max(0, self.frames - self._match_frames),
                actions=max(0, actions - self._match_actions),
                finished=outcome in ("victory", "defeat", "draw"),
                won=outcome == "victory",
                playstyle=os.path.basename(str(getattr(self.bot, "playstyle_file", "") or "")))
        except (AttributeError, TypeError, ValueError):
            pass
        self._match_started = None


def build_bot(song, source, detector, layout: Layout, width: int, height: int,
              *, brawler: str = "bull", mode: str = LIVE_MODE, device=None,
              humanize: bool = True, humanize_seed: int | None = None,
              clock=None, projectile_config=None, options=None,
              saved=None, enforce_viewport: bool = False):
    """The one Bot wiring for live, shadow and replay.

    Every caller places the joystick, the buttons, the stage machine and the
    HUD the same way. A replay that rebuilt this by hand would drift from the
    live run it is supposed to predict.
    """
    from .brawlers import kit_for

    buttons = layout.buttons(width, height)
    bot = Bot(song, source, detector, device=device, brawler=brawler,
              brawlers_info={brawler: kit_for(brawler)}, humanize=humanize,
              humanize_seed=humanize_seed, mode=mode,
              clock=clock or time.monotonic,
              projectile_config=(projectile_config
                                 if projectile_config is not None
                                 else apply_dodge_config(song)),
              options=(options if options is not None
                       else apply_playstyle_options(song, saved=saved)),
              # Once the player's bar is gone, three frames are enough to know
              # the body is not there: live input stops in ~0.1 s, not after
              # the two seconds a death is given in the sandbox.
              # BlueStacks can hide the player bar behind a bush for more
              # than three frames. Hold MATCH for about a second so a bush
              # does not stop the brain in the middle of a live match.
              stage=StageManager(lobby_after=12, leave_after=30),
              hud_reader=HudReader(),
              joystick_origin=layout.origin(width, height),
              arena={"buttons": buttons}, layout=layout,
              enforce_viewport=enforce_viewport)
    # A button this layout does not define is not somewhere to tap: point it
    # off-screen so InputPolicy classifies it as unknown and refuses it.
    for name in ("gadget", "hypercharge"):
        bot.buttons[name] = buttons.get(name, (-1.0, -1.0))
    return bot


def apply_brawler_style(bot, wanted_path: str, base_config=None):
    """Load one playstyle file and swap it onto a running bot.

    The saved option values of the new file apply, and its dodge settings
    are laid over the engine's own projectile config. Returns the loaded
    playstyle. A file that does not load raises; the caller keeps the old
    playstyle in that case.
    """
    song = load(wanted_path)
    saved = option_store.saved_for(song)
    options = apply_playstyle_options(song, saved=saved)
    base = base_config if base_config is not None else load_config()
    config = apply_dodge_config(song, base)
    bot.use_playstyle(song, options, config, path=wanted_path)
    return song


def find_control(tools, width: int, height: int):
    """Start the standalone scrcpy control server, or return None.

    The control server is optional: a missing scrcpy, a stopped adb or a
    rejected server leaves the AdbDevice fallback in place. It never opens a
    window; the server is `app_process` on the device.
    """
    if not tools.scrcpy or not tools.adb or not tools.serial:
        return None
    rotation = int(getattr(getattr(tools, "profile", None), "rotation", 0) or 0)
    try:
        control = ScrcpyControl(tools.adb, tools.serial, tools.scrcpy,
                                width, height, rotation=rotation).start()
    except (OSError, RuntimeError, ScrcpyControlError) as error:
        print("input: scrcpy control unavailable (%s); using adb input" % error)
        return None
    print("input: scrcpy control socket on display 0")
    return control


def device_frame_size(device_size, frame_size):
    """The device size turned to the frame's orientation, or None.

    `wm size` can answer portrait while the game draws landscape.  Scaling
    the frame to the device only makes sense after both pairs point the same
    way; a swapped pair is the same screen and needs no scaling.
    """
    if not device_size or not frame_size:
        return None
    try:
        dw, dh = int(device_size[0]), int(device_size[1])
        fw, fh = int(frame_size[0]), int(frame_size[1])
    except (TypeError, ValueError, IndexError):
        return None
    if dw <= 0 or dh <= 0 or fw <= 0 or fh <= 0:
        return None
    if (dw > dh) != (fw > fh):
        dw, dh = dh, dw
    return (dw, dh)


def build_session(source, layout: Layout, playstyle_path: str, brawler: str = "bull",
                  mode: str = LIVE_MODE, shadow: bool = True,
                  model: str | None = None, classes=None,
                  device: str = "auto", use_saved: bool = False):
    """Wire a real frame source to the real brain. No simulator anywhere."""
    import time as _time

    try:
        frame = source.grab()
    except Exception as error:
        raise OSError("capture failed: %s" % (error,)) from error
    if not hasattr(frame, "shape") or len(frame.shape) < 2:
        raise OSError("capture returned no pixel array: install numpy + opencv or Pillow")
    width, height = int(frame.shape[1]), int(frame.shape[0])
    song = load(playstyle_path)
    # The bars say where the bodies are; the scene reader adds the map and,
    # when the mode has one, the objective. `--mode` is what tells it which
    # objective to look for: a white round prop on a Showdown map is not a
    # ball, and only the mode can say the difference.
    pipeline = build_pipeline(width, height, mode, model, classes, device=device)
    projectile_config = apply_dodge_config(song, pipeline.projectile_config)
    saved = option_store.saved_for(song) if use_saved else None
    playstyle_options = apply_playstyle_options(song, saved=saved)
    detector = pipeline.as_detector()
    # `auto` is resolved by the first frame that has a player bar, not by
    # the frame the command started on: a run started in the lobby would
    # otherwise lock every Brawl Ball match into the fallback mode.
    adb_device = None
    if not shadow:
        tools = find_tools(fresh=True)
        if not tools.adb:
            raise RuntimeError("no adb binary: install MuMu or set VANTA_ADB")
        # scrcpy's app_process server injects touches the same way the old
        # working batches did. Start it headless; if it cannot start, the
        # AdbDevice keeps the old input path as a fallback.
        control = None
        # MuMu's scrcpy server maps touch through its own display rotation;
        # on this build a landscape point landed on the top-right menu and
        # opened "Exit Brawl Stars?".  The ADB touchscreen path uses the
        # landscape frame directly and is the reliable route here.  Keep the
        # scrcpy control available for hosts where it is calibrated.
        if (tools.scrcpy
                and os.environ.get("VANTA_INPUT", "").strip().lower() != "adb"):
            bits = find_control(tools, width, height)
            if bits is not None:
                control = bits
        # AdbDevice's first parameter is the serial, not the binary.
        # A scaled capture (scrcpy --max-size, a resized window) speaks in
        # frame pixels; the device speaks in its own.  Read the live size
        # once so every tap lands on the same fraction of the screen.
        device_size = None
        try:
            device_size = Adb(tools.adb, tools.serial).size()
        except Exception:
            device_size = None
        if device_size is None and getattr(tools, "profile", None) is not None:
            device_size = (tools.profile.width, tools.profile.height)
        device_size = device_frame_size(device_size, (width, height))
        adb_device = AdbDevice(serial=tools.serial, adb=tools.adb,
                               control=control, height=height,
                               frame_size=(width, height),
                               device_size=device_size)
    bot = build_bot(song, source, detector, layout, width, height,
                    brawler=brawler, mode=mode, device=adb_device,
                    humanize=True, clock=_time.monotonic,
                    projectile_config=projectile_config,
                    options=playstyle_options,
                    enforce_viewport=not shadow)
    bot.playstyle_file = playstyle_path
    return song, detector, bot, adb_device, (width, height)


# ---------------------------------------------------------------- checks
@dataclass
class Check:
    name: str
    state: str          # ok | warn | fail
    detail: str
    # What to do about it, when it is not OK. "NOT READY" without a next
    # step is a wall: every line says which knob to turn, so a failed
    # preflight is a list of things to fix rather than a verdict.
    hint: str = ""
    # The operator-facing Spanish line, when the check has one. English
    # remains the default so existing scripts and JSON keep their shape.
    detail_es: str = ""
    hint_es: str = ""

    @property
    def ok(self) -> bool:
        return self.state != "fail"


# One `adb shell echo` this slow would lag the joystick by most of a frame at
# 30 fps once a fresh process is started for every command.
INPUT_WARN_MS = 120.0


def objective_for(mode: str) -> str | None:
    """The scene reader's objective, from the mode the run was told.

    `modes.get()` already owns what each mode wins on; the scene reader only
    knows how to answer two of those values. A `safe` or a `zone` stays None
    until a detector exists, which is the honest answer for a brain that
    would otherwise march to the middle of the map for nothing.
    """
    from . import modes

    if (mode or "").lower() == "auto":
        return "auto"
    return {"ball": "ball", "gems": "gems"}.get(modes.get(mode).objective)


def auto_mode(scene) -> str:
    """The real mode id from the objective the frame actually shows.

    A ball on the floor is Brawl Ball (the Basket and Volley variants share
    its objective and its weights closely enough), gems are Gem Grab, and no
    objective is the fight-first fallback. A safe or a zone stays invisible,
    so Heist and Hot Zone are never guessed.
    """
    if scene is None:
        return "bounty"
    if getattr(scene, "ball", None) is not None:
        return "brawl_ball"
    if getattr(scene, "gems", None):
        return "gem_grab"
    return "bounty"


def build_detector(width: int, height: int, mode: str = LIVE_MODE,
                   model: str | None = None, classes=None, on_skip=print,
                   device: str = "auto"):
    """Bars and scene, plus a trained model when the operator has one.

    `model` is a path from `--model`; without it `find_model()` looks for the
    first `.onnx` in `models/`. No file means the rule-based route, so
    a checkout with no weights behaves exactly as it did before.
    """
    detector = SceneDetector(width, height, objective=objective_for(mode))
    # A model the operator did not name that cannot load is skipped, and a
    # silent skip looks like a route with no model at all: say it once, at
    # startup, so a half download is visible in the run's own output.
    return load_into(detector, model=model, classes=classes,
                     on_skip=on_skip, device=device)


def build_pipeline(width: int, height: int, mode: str = LIVE_MODE,
                   model: str | None = None, classes=None,
                   fallback: bool = True, on_skip=print,
                   device: str = "auto"):
    """The typed frame contract, with the provisional HSV fallback opt-in.

    The base detector still owns bars, walls, bushes and the mode's objective.
    The fallback only adds projectiles and the ball, and it is explicitly
    worse than a trained model; see `vanta.core.classical`.
    """
    combined = build_detector(width, height, mode, model, classes,
                              on_skip=on_skip, device=device)
    model_detector = None
    if isinstance(combined, CompositeDetector):
        base = combined.primary
        model_detector = combined.extra[0] if combined.extra else None
    else:
        base = combined
    config = load_config()
    extra = ClassicalProjectileDetector(config.classical) if fallback else None
    pipeline = VisionPipeline(model_detector, fallback=extra, base=base)
    pipeline.projectile_config = config
    return pipeline


def model_classes_arg(text: str | None):
    """`--model-classes a,b,c` as a list, or None."""
    if not text:
        return None
    return [name.strip() for name in text.split(",") if name.strip()]


def _empty_capture(source, frame_size) -> dict:
    return {
        "source": (getattr(source, "name", type(source).__name__)
                   if source is not None else "unavailable"),
        "frame_size": frame_size,
        "samples": 0,
        "ms_mean": None,
        "ms_p50": None,
        "ms_p95": None,
        "fps": None,
    }


def _missing_model_bench(seconds, source, model_path, frame_size,
                         adb_path, serial, detail, requested_device="auto") -> dict:
    """A bench that says the weights are absent instead of failing."""
    return {
        "schema": 1,
        "seconds": round(float(seconds), 3),
        "frames": 0,
        "pipeline_fps": None,
        "requested_device": requested_device,
        "model": {"path": model_path, "status": "missing", "error": detail},
        "providers": [],
        "capture": _empty_capture(source, frame_size),
        "inference": {
            "detector": None, "device": None, "provider": None,
            "requested_device": None, "fallback": False,
            "fallback_reason": None,
            "samples": 0, "ms_mean": None, "ms_p50": None,
            "ms_p95": None, "fps": None,
        },
        "input": measure_input(adb_path, serial),
        "error": detail,
    }


def _run_model_bench(seconds, source, model_path, classes, requested,
                     frame_size, adb_path, serial) -> dict:
    """Measure the same model once per available provider.

    The source is deliberately the same object for every run. A saved frame
    repeats identically; a live capture keeps advancing, which is the honest
    comparison an operator can make without copying hundreds of frames into
    memory. `auto` means all providers this wheel exposes, not one guess.
    """
    devices = (available_devices() if requested == "auto" else (requested,))
    runs = []
    first = None
    failures = []
    for candidate in devices:
        try:
            detector = load_model(model_path, classes, device=candidate)
            measured = run_live_bench(
                seconds, source, detector, adb_path=adb_path, serial=serial)
        except Exception as error:  # noqa: BLE001 - a provider is one option
            failures.append({"device": candidate,
                             "error": str(error) or type(error).__name__})
            continue
        inference = dict(measured["inference"])
        inference["requested_device"] = candidate
        runs.append(inference)
        if first is None:
            first = measured
    if first is None:
        result = _missing_model_bench(
            seconds, source, model_path, frame_size, adb_path, serial,
            "no provider could run the model", requested_device=requested)
        result["model"]["status"] = "error"
        result["provider_errors"] = failures
        return result
    result = first
    result["requested_device"] = requested
    result["model"] = {"path": model_path, "status": "ok",
                       "classes": len(classes or ())}
    result["providers"] = runs
    if failures:
        result["provider_errors"] = failures
    return result


def label_bars(bars) -> str:
    """`describe()` with each bar's identity, for --shot and --check.

    The size alone cannot say whether the same two bodies were followed for a
    whole run; the id can, and an id that changes every frame is a detector
    that is not tracking anything.
    """
    if not bars:
        return describe(bars)
    parts = []
    for bar in bars:
        # The kind, not the ally flag: a cyan teammate has ally False, and
        # labelling it "enemy" in --shot and --check was a lie about the one
        # frame the operator uses to judge the detector.
        fill = "" if bar.fill >= 0.99 else " %d%%" % round(bar.fill * 100)
        parts.append("%s#%d %dx%d%s%s" % (
            bar.kind, int(getattr(bar, "id", 0)),
            int(bar.rect.width), int(bar.rect.height), fill,
            " +%dpips" % bar.pips if bar.pips else ""))
    return ", ".join(parts)


def input_latency(adb, rounds: int = 2):
    """One harmless `adb shell echo` round trip, in ms. Sends no touch.

    A tap is one more process on a fresh adb, and on a machine where that
    takes 150 ms the joystick lags the game by most of a second. `echo` is the
    cheapest command that measures the same path without touching the screen,
    which is why `--check` can run it. The fastest round is reported: the
    first pays for starting the process, and the channel starts it once.
    """
    if adb is None:
        return None
    best = None
    for _round in range(max(1, int(rounds))):
        started = time.perf_counter()
        try:
            code, _out = adb.run("shell", "echo", "vanta", timeout=4.0)
        except (OSError, subprocess.SubprocessError):
            return None
        if code != 0:
            return None
        gap = (time.perf_counter() - started) * 1000.0
        if best is None or gap < best:
            best = gap
    return best


def model_check(path: str | None, explicit: bool, classes=None,
                loader=load_model) -> Check:
    """The model line of `--check`, as a function of what is on disk.

    The model is optional and its absence is not a failure: the bars and the
    scene run without it. A file the operator named that cannot load is a
    failure; an auto-discovered one that cannot load is only a warning,
    because `load_into` skips exactly that file and the run goes on. Split
    from `preflight` so both halves are testable without a device.
    """
    folder = asset_path(*MODEL_DIR)
    if not path:
        stale = os.environ.get("VANTA_MODEL", "").strip()
        if stale:
            return Check(
                "model", "warn", "VANTA_MODEL points at %s, which does not exist"
                % stale,
                "fix VANTA_MODEL or drop it; models is %s" % folder,
                detail_es="VANTA_MODEL apunta a %s, que no existe" % stale,
                hint_es="corrige VANTA_MODEL o quítala; models está en %s" % folder)
        return Check(
            "model", "warn", "none in %s: bars + scene only" % folder,
            "put a seven-class .onnx in %s, pass --model PATH, or set "
            "VANTA_MODEL; train one with training/README.md" % folder,
            detail_es="no hay ninguno en %s: solo barras y escena" % folder,
            hint_es="pon un .onnx de siete clases en %s, pasa --model PATH o "
            "define VANTA_MODEL; entrena uno con training/README.md" % folder)
    if not os.path.isfile(path):
        return Check(
            "model", "fail" if explicit else "warn", "no model at %s" % (path,),
            "put the .onnx there, or point --model/VANTA_MODEL at an "
            "existing file; models is %s" % folder if explicit
            else "a stale VANTA_MODEL is ignored: fix it or drop the variable",
            detail_es="no hay modelo en %s" % (path,),
            hint_es=("pon el .onnx ahí o apunta --model/VANTA_MODEL a un "
                      "archivo existente; models está en %s" % folder) if explicit
            else "un VANTA_MODEL obsoleto se ignora: corrígelo o quítalo")
    try:
        probe = loader(path, classes)
    except Exception as error:  # noqa: BLE001 - ONNX Runtime has its own errors
        # Only a model the operator named can block arming: an
        # auto-discovered file that cannot load is skipped by the run, so
        # it is a warning here too. InvalidProtobuf and InvalidGraph are not
        # OSError/RuntimeError/ValueError, and a corrupt download must still
        # print a line instead of a traceback.
        return Check("model", "fail" if explicit else "warn",
                     "%s: %s" % (os.path.basename(path), error),
                     "put a readable .onnx there, install onnxruntime with "
                     "python -m pip install -e \".[live]\", pass "
                     "--model-classes, or delete the broken download",
                     detail_es="%s: %s" % (os.path.basename(path), error),
                     hint_es="pon un .onnx legible, instala onnxruntime con "
                     "python -m pip install -e \".[live]\", pasa "
                     "--model-classes o borra la descarga rota")
    found = set(getattr(probe, "classes", []) or [])
    missing = [name for name in LIVE_CLASSES if name not in found]
    if missing:
        return Check(
            "model", "fail" if explicit else "warn",
            "%s · missing %s" % (os.path.basename(path), ", ".join(missing)),
            "the live contract needs " + ", ".join(LIVE_CLASSES) +
            ": export with those names or pass --model-classes",
            detail_es="%s · faltan %s" % (os.path.basename(path), ", ".join(missing)),
            hint_es="el contrato live necesita " + ", ".join(LIVE_CLASSES) +
            ": exporta con esos nombres o pasa --model-classes")
    return Check(
        "model", "ok", "%s · %d classes · %s"
        % (os.path.basename(path), len(probe.classes),
           ",".join(probe.classes[:4]) +
           ("..." if len(probe.classes) > 4 else "")),
        "",
        detail_es="%s · %d clases · %s"
        % (os.path.basename(path), len(probe.classes),
           ",".join(probe.classes[:4]) +
           ("..." if len(probe.classes) > 4 else "")))


def scrcpy_check(tools: Tools, source_kind: str = "auto") -> Check:
    """Whether headless scrcpy is ready, and how to install it on Windows."""
    configured = tools.scrcpy
    if configured and (os.path.isfile(configured) or shutil.which(configured)):
        return Check("scrcpy", "ok", configured, "")
    required = source_kind == "scrcpy"
    detail = ("%s is not a file" % configured if configured
              else "not installed")
    if source_kind not in ("auto", "scrcpy"):
        detail += " (not needed for --source %s)" % source_kind
    return Check(
        "scrcpy", "fail" if required else "warn", detail,
        "install it with: winget install --exact Genymobile.scrcpy; open a "
        "new terminal, or set VANTA_SCRCPY to the extracted scrcpy.exe",
        detail_es=("%s no es un archivo" % configured if configured
                   else "no instalado" + (
                       " (no hace falta para --source %s)" % source_kind
                       if source_kind not in ("auto", "scrcpy") else "")),
        hint_es="instálalo con: winget install --exact Genymobile.scrcpy; abre "
        "una terminal nueva, o define VANTA_SCRCPY con el scrcpy.exe extraído")


def runtime_check(available: bool | None = None) -> Check:
    """Whether ONNX Runtime is importable; models cannot load without it."""
    if available is None:
        try:
            import onnxruntime  # noqa: F401
        except (ImportError, OSError):
            # A broken DLL can surface as OSError, not ImportError. `--check`
            # must print a WARN either way, not end in a traceback.
            available = False
        else:
            available = True
    if available:
        return Check("onnxruntime", "ok", "installed", "",
                     detail_es="instalado")
    return Check(
        "onnxruntime", "warn", "not installed: weights cannot be read",
        "install the live extra from the repository root with: python -m "
        "pip install -e \".[live]\"; or: python -m pip install onnxruntime",
        detail_es="no instalado: no se pueden leer los pesos",
        hint_es="instala el extra live desde la raíz del repositorio con: "
        "python -m pip install -e \".[live]\"; o: python -m pip install onnxruntime")


def _layout_es(problems, width: int, height: int) -> str:
    """The layout problems in the same words a Spanish operator reads."""
    if not problems:
        return "joystick y habilidades dentro del frame %dx%d" % (width, height)
    out = []
    for problem in problems:
        if problem.startswith("frame is ") and "too small" in problem:
            out.append("el frame es %dx%d: demasiado pequeño para el HUD"
                       % (width, height))
        elif problem.endswith(" is outside the frame"):
            out.append("%s está fuera del frame" % problem[:-len(" is outside the frame")])
        elif " are on top of each other" in problem:
            first, second = problem.split(" and ", 1)
            out.append("%s e %s están uno encima del otro"
                       % (first, second.split(" ", 1)[0]))
        else:
            out.append(problem)
    return " · ".join(out)


def screen_check(tools: Tools, size=None, dpi=None, rotation=None) -> Check:
    """The one verdict on the viewport, shared by --check and `vanta doctor`.

    An implausible size is a failure.  A live size that is plausible but more
    than 15 % away from the saved calibration is not: the profile is moved to
    the live size and the line says so, so a resolution change in MuMu does
    not block a full-auto run until `vanta setup` is run again.  A rotation
    (the swapped pair) is not drift.
    """
    if size is None:
        return Check(
            "screen", "fail", "wm size did not answer",
            "run vanta setup and check adb shell wm size",
            detail_es="wm size no respondió",
            hint_es="ejecuta vanta setup y revisa adb shell wm size")
    problem = profiles.resolution_problem(*size)
    detail = "%dx%d" % tuple(size)
    if problem:
        return Check(
            "screen", "fail", detail, problem,
            detail_es=detail + " · " + problem, hint_es=problem)
    drift = profiles.profile_drift(tools.profile, *size)
    if drift:
        old = (tools.profile.width, tools.profile.height)
        updated = profiles.refresh_profile(
            tools.profile, size[0], size[1], dpi=dpi, rotation=rotation)
        saved = False
        if profiles.profile_exists(updated.serial):
            try:
                profiles.save_profile(updated)
                saved = True
            except OSError:
                saved = False
        tools.profile = updated
        hint = ("profile updated from %dx%d to %dx%d%s"
                % (old[0], old[1], updated.width, updated.height,
                   "" if saved else " (not saved)"))
        hint_es = ("perfil actualizado de %dx%d a %dx%d%s"
                   % (old[0], old[1], updated.width, updated.height,
                      "" if saved else " (no guardado)"))
        return Check(
            "screen", "warn", detail, hint,
            detail_es=detail + " · " + hint_es, hint_es=hint_es)
    return Check("screen", "ok", detail, "", detail_es=detail, hint_es="")


def profile_check(tools: Tools, size=None) -> Check:
    """The saved geometry line, and whether it still matches the device."""
    profile = tools.profile
    if profile is None:
        who = tools.serial or "no serial"
        who_es = tools.serial or "ningún serial"
        return Check(
            "profile", "warn", "no profile for %s" % who,
            "run: vanta setup (it starts nothing and needs no clicks)",
            detail_es="sin perfil para %s" % who_es,
            hint_es="ejecuta: vanta setup (no inicia nada ni pide clics)")
    detail = profile.to_line()
    state, hint = "ok", ""
    if size and not profiles.profile_matches(profile, *size):
        state = "warn"
        hint = "the device now reports %dx%d: run vanta setup again" % tuple(size)
        detail += " · device now %dx%d" % tuple(size)
    return Check(
        "profile", state, detail, hint,
        detail_es=(profile.to_line("es") if state == "ok" else
                   profile.to_line("es") + " · el dispositivo ahora da %dx%d"
                   % tuple(size)),
        hint_es="" if state == "ok" else
        "el dispositivo ahora da %dx%d: ejecuta vanta setup otra vez" % tuple(size))


def hud_layout_path() -> str | None:
    """The HUD file the next run will read, or None for the built-in layout."""
    explicit = os.environ.get("VANTA_HUD_LAYOUT", "").strip()
    if explicit:
        return explicit
    candidate = asset_path("config", "hud-720.json")
    return candidate if os.path.isfile(candidate) else None


def hud_layout_check(path: str | None = None) -> Check:
    """Validate the calibrated HUD JSON the run will read, with a next step."""
    target = path if path is not None else hud_layout_path()
    if not target:
        return Check(
            "hud_layout", "ok", "built-in HUD layout", "",
            detail_es="HUD integrado", hint_es="")
    name = os.path.basename(target)
    try:
        layout = HudLayout.load(target)
    except (OSError, ValueError) as error:
        detail = str(error)
        return Check(
            "hud_layout", "fail", detail,
            "fix or replace %s, or run: python -m vanta calibrate --frames "
            "shot.png --out %s" % (name, target),
            detail_es="archivo HUD no v\u00e1lido: %s" % detail,
            hint_es="corrige o reemplaza %s, o ejecuta: python -m vanta "
            "calibrate --frames shot.png --out %s" % (name, target))
    return Check(
        "hud_layout", "ok", "%s \u00b7 %s" % (name, layout.summary()), "",
        detail_es="%s \u00b7 %s" % (name, layout.summary()), hint_es="")


def environment_checks(tools: Tools, source_kind: str = "auto",
                       model: str | None = None, classes=None,
                       size=None) -> list[Check]:
    """Setup that does not need a device, shown even when adb fails."""
    return [scrcpy_check(tools, source_kind), runtime_check(),
            model_check(*resolve_model(model), classes=classes),
            profile_check(tools, size), hud_layout_check()]


def _live_density_rotation(adb, size, profile):
    """DPI and rotation read only when a stale profile is about to be moved."""
    if size is None or profile is None:
        return None, None
    if (profiles.resolution_problem(*size)
            or not profiles.profile_drift(profile, *size)):
        return None, None
    dpi = rotation = None
    reader = getattr(adb, "density", None)
    if callable(reader):
        try:
            dpi = reader()
        except Exception:
            dpi = None
    reader = getattr(adb, "rotation", None)
    if callable(reader):
        try:
            rotation = reader()
        except Exception:
            rotation = None
    return dpi, rotation


def preflight(tools: Tools | None = None, capture_seconds: float = 0.0,
              window: str | None = None, source_kind: str = "auto",
              layout: Layout | None = None, model: str | None = None,
              classes=None, min_fps: float = 5.0,
              max_size: int | None = 720, max_fps: int | None = 60,
              bit_rate: str | None = "4M",
              launch_game: bool = False) -> list[Check]:
    """Everything a live run needs, in the order it fails.

    It checks the source and the layout the run will actually use, not the
    defaults: a READY from the window while the run captures through adb is a
    READY for a different geometry. The scrcpy, onnxruntime and model lines
    do not need a device, so they are reported even when adb is missing.
    """
    layout = layout or Layout()
    tools = tools or find_tools(fresh=True)
    checks: list[Check] = []
    checks.append(Check(
        "adb", "ok" if tools.adb else "fail",
        tools.adb or "not found (set VANTA_ADB or install MuMu)",
        "" if tools.adb else
        "install MuMu, or point VANTA_ADB at adb.exe; if none is installed: "
        "winget install --id Google.PlatformTools -e",
        detail_es=tools.adb or "no encontrado (define VANTA_ADB o instala MuMu)",
        hint_es="" if tools.adb else
        "instala MuMu o apunta VANTA_ADB a adb.exe; si no hay ninguno: "
        "winget install --id Google.PlatformTools -e"))
    if not tools.adb:
        checks.append(Check("device", "fail", "no adb, so no device",
                            "fix the adb line first: nothing below can run",
                            detail_es="sin adb no hay dispositivo",
                            hint_es="arregla primero la línea de adb: sin ella "
                            "no puede funcionar nada de abajo"))
        checks.append(Check("game", "fail", "no device",
                            "fix the adb line first: nothing below can run",
                            detail_es="sin dispositivo",
                            hint_es="arregla primero la línea de adb: sin ella "
                            "no puede funcionar nada de abajo"))
        checks.extend(environment_checks(tools, source_kind, model, classes))
        return checks
    adb = Adb(tools.adb, tools.serial)
    state = adb.state()
    if state != "device":
        adb.connect()
        state = adb.state()
    detail = "%s · %s" % (state, tools.serial or "auto")
    detail_es = "%s · %s" % (state, tools.serial or "auto")
    if tools.serial and tools.port_how:
        detail += " (%s)" % tools.port_how
        how_es = {"env": "entorno", "manager": "gestor", "probe": "sondeo",
                  "connected": "conectado", "profile": "perfil"}.get(
                      tools.port_how, tools.port_how)
        detail_es += " (%s)" % how_es
    checks.append(Check("device", "ok" if state == "device" else "fail",
                        detail,
                        "" if state == "device" else
                        "start MuMu, read its ADB port from Problem "
                        "Diagnostics (or the multi-instance ADB icon), then "
                        "adb connect 127.0.0.1:<that port> and retry --check",
                        detail_es=detail_es,
                        hint_es="" if state == "device" else
                        "inicia MuMu, lee su puerto ADB en Problem Diagnostics "
                        "(o el icono ADB de multi-instancia), ejecuta "
                        "adb connect 127.0.0.1:<ese puerto> y repite --check"))
    if state != "device":
        checks.append(Check("game", "fail", "the device is not online",
                            "the game needs the device: fix the line above",
                            detail_es="el dispositivo no está en línea",
                            hint_es="el juego necesita el dispositivo: "
                            "arregla la línea de arriba"))
        checks.extend(environment_checks(tools, source_kind, model, classes))
        return checks
    size = adb.size()
    dpi, rotation = _live_density_rotation(adb, size, tools.profile)
    screen = screen_check(tools, size, dpi=dpi, rotation=rotation)
    if size is None:
        # A warning, not a failure, is the old --check contract for a device
        # that answers get-state but not wm size; keep it and add the reason.
        reason = getattr(adb, "last_error", "")
        screen = Check(
            "screen", "warn",
            screen.detail + (": " + reason if reason else ""),
            "pass --layout with the viewport this window really draws",
            detail_es=screen.detail_es + (": " + reason if reason else ""),
            hint_es="pasa --layout con el viewport que dibuja esta ventana")
    checks.append(screen)
    pid = adb.game_pid()
    launched = False
    if not pid and launch_game:
        starter = getattr(adb, "launch_game", None)
        if callable(starter):
            print("  game     launching Brawl Stars ...", flush=True)
            try:
                launched = bool(starter(
                    note=lambda: print("  game     waiting for Brawl Stars ...",
                                       flush=True)))
            except Exception:
                launched = False
            if launched:
                pid = adb.game_pid()
                print("  game     Brawl Stars pid %s" % pid, flush=True)
            else:
                print("  game     Brawl Stars did not start", flush=True)
    if pid:
        game_detail = "pid %d%s" % (pid, " (launched)" if launched else "")
        game_detail_es = "pid %d%s" % (pid, " (iniciado)" if launched else "")
        game_hint = game_hint_es = ""
    elif launch_game:
        game_detail = "%s did not start" % PACKAGE
        game_detail_es = "%s no arrancó" % PACKAGE
        game_hint = ("open Brawl Stars on the emulator (%s) or check "
                     "adb shell monkey" % PACKAGE)
        game_hint_es = ("abre Brawl Stars en el emulador (%s) o revisa "
                        "adb shell monkey" % PACKAGE)
    else:
        game_detail = "%s is not running" % PACKAGE
        game_detail_es = "%s no está en ejecución" % PACKAGE
        game_hint = "open Brawl Stars on the emulator (%s)" % PACKAGE
        game_hint_es = "abre Brawl Stars en el emulador (%s)" % PACKAGE
    checks.append(Check("game", "ok" if pid else "fail",
                        game_detail, game_hint,
                        detail_es=game_detail_es, hint_es=game_hint_es))
    checks.extend(environment_checks(tools, source_kind, model, classes,
                                     size=size))
    # One harmless echo: a tap costs the same process, so this is how slow a
    # fresh command is on this machine. No touch is ever sent by --check.
    latency = input_latency(adb)
    if latency is None:
        checks.append(Check("input", "warn",
                            "one `shell echo` did not answer",
                            "the device answers get-state but not shell: check "
                            "adb devices for this serial",
                            detail_es="un `shell echo` no respondió",
                            hint_es="el dispositivo responde get-state pero no "
                            "shell: revisa adb devices para este serial"))
    else:
        slow = latency > INPUT_WARN_MS
        checks.append(Check(
            "input", "warn" if slow else "ok",
            "%.0f ms for one `shell echo` (no touch is sent)" % latency,
            "commands this slow lag the joystick: use the long-lived shell "
            "the run keeps open, and a shorter adb path" if slow else "",
            detail_es="%.0f ms para un `shell echo` (no se envía ningún toque)"
            % latency,
            hint_es="comandos tan lentos retrasan el joystick: usa el shell "
            "persistente de la ejecución y una ruta de adb más corta"
            if slow else ""))
    width, height = size if size else (0, 0)
    try:
        source, _kind = open_source(tools, source_kind, window,
                                    max_size, max_fps, bit_rate)
    except OSError as error:
        checks.append(Check("capture", "fail", str(error),
                            "install scrcpy headless, start the emulator "
                            "window (--source window), or connect the device "
                            "and use --source adb",
                            detail_es="no se pudo abrir la captura: %s" % error,
                            hint_es="instala scrcpy sin ventana, inicia la "
                            "ventana del emulador (--source window) o conecta "
                            "el dispositivo y usa --source adb"))
        return checks
    started = time.perf_counter()
    frames = 0
    frame = None
    # Identity over the whole burst, not just the last frame: two enemies
    # walking should be two ids after a dozen frames, and an id per frame is
    # a detector that is not tracking anything.
    detector = BarDetector(width, height)
    try:
        while time.perf_counter() - started < (capture_seconds or 0.4):
            frame = source.grab()
            detector.detect(frame)
            frames += 1
    except OSError as error:
        source.close()
        checks.append(Check("capture", "fail", str(error),
                            "the burst stopped: the window may have been "
                            "covered or the device disconnected",
                            detail_es="la captura se detuvo: %s" % error,
                            hint_es="la ventana puede estar tapada o el "
                            "dispositivo desconectado"))
        return checks
    elapsed = max(1e-6, time.perf_counter() - started)
    fps = frames / elapsed
    fw, fh = int(frame.shape[1]), int(frame.shape[0])
    # A capture that cannot keep up is not a live route: the joystick would
    # lag the game by most of a second. The budget is what a session needs,
    # and it is the reason screencap is not the default for a live run.
    capture_state = "ok" if fps >= min_fps else "fail"
    checks.append(Check(
        "capture", capture_state,
        "%s · %dx%d · %.0f fps%s" % (source.name, fw, fh, fps,
                                     "" if fps >= 30 else
                                     " · under 30: prefer scrcpy or window"),
        "" if capture_state == "ok" else
        "the capture cannot keep up: use headless scrcpy or --source window "
        "(mss), not adb screencap",
        detail_es="%s · %dx%d · %.0f fps%s" % (
            source.name, fw, fh, fps,
            "" if fps >= 30 else " · menos de 30: prefiere scrcpy o window"),
        hint_es="" if capture_state == "ok" else
        "la captura no da abasto: usa scrcpy sin ventana o --source window "
        "(mss), no adb screencap"))
    # The layout is validated against the frame the run will actually tap
    # on, not against `wm size`: `build_session` divides the captured
    # width and height, and on this machine the two disagree (a landscape
    # game on a portrait display), so a layout that fits `wm size` can be
    # wrong for every tap the run sends.
    problems = layout.validate(fw, fh)
    checks.append(Check("layout", "ok" if not problems else "fail",
                        " · ".join(problems) or
                        "joystick and abilities inside the %dx%d frame" % (fw, fh),
                        "" if not problems else
                        "re-measure with --shot on a viewport capture, then "
                        "write the fractions to a --layout JSON",
                        detail_es=_layout_es(problems, fw, fh),
                        hint_es="" if not problems else
                        "vuelve a medir con --shot sobre una captura del "
                        "viewport y escribe las fracciones en un JSON --layout"))
    # No `wm size` is not a geometry: the frame above is the only one the
    # run taps on, and it already passed the layout's own checks.
    if width and height:
        if (abs(fh - width) <= width * 0.15
                and abs(fw - height) <= height * 0.15):
            # `wm size` reports the display, the capture is what the game
            # draws. On MuMu here that is portrait against landscape, so
            # saying "window chrome" would send someone to hide a title bar
            # that is not there.
            checks.append(Check(
                "geometry", "warn",
                "captured %dx%d but wm size reports %dx%d: the capture is "
                "the other orientation" % (fw, fh, width, height),
                "the game runs landscape while wm size answers portrait: "
                "the layout is checked against the frame, which is what the "
                "run taps on",
                detail_es="capturado %dx%d pero wm size da %dx%d: la captura "
                "está en la otra orientación" % (fw, fh, width, height),
                hint_es="el juego va en horizontal mientras wm size responde "
                "vertical: el layout se comprueba contra el frame, que es "
                "donde toca la ejecución"))
        elif abs(fw - width) > width * 0.15 or abs(fh - height) > height * 0.15:
            checks.append(Check(
                "geometry", "warn",
                "captured %dx%d but the device reports %dx%d: check "
                "for letterboxing or window chrome" % (fw, fh, width, height),
                "a scaled stream is fine: taps are scaled to the device; a "
                "window capture needs the title bar and key overlay hidden, "
                "or use --source adb",
                detail_es="capturado %dx%d pero el dispositivo da %dx%d: "
                "revisa el letterboxing o los bordes de la ventana"
                % (fw, fh, width, height),
                hint_es="un stream escalado está bien: los toques se escalan "
                "al dispositivo; una ventana necesita ocultar la barra de "
                "título y la superposición de teclas, o usa --source adb"))
    bars = detector.bars
    player = pick_player(bars, fw, fh)
    if player is None:
        checks.append(Check(
            "hud", "warn",
            "no player bar: not in a match, or the player is respawning",
            "a lobby and a respawn both hide the bar: start a match, or "
            "wait for the player to be back",
            detail_es="sin barra de jugador: no estás en una partida o el "
            "jugador está reapareciendo",
            hint_es="el lobby y el respawn ocultan la barra: empieza una "
            "partida o espera a que el jugador vuelva"))
    else:
        # A player bar is the match evidence this check already trusts, so
        # the HUD read is allowed here; everywhere else it is not.
        hud = HudReader().read(frame, player.body, fw, fh, stage=Stage.MATCH)
        # Arming needs the magazine too: a green strip with no pips can be a
        # teammate's bar or a UI line, and a wrong player is worse than a
        # refused arm.
        armed = hud.reason == OK and hud.hp is not None and player.pips >= 2
        if armed:
            hint = ""
        elif hud.hp is None:
            hint = ("the bar over the player cannot be read: an effect over "
                    "it, or a layout that is not 16:9")
        else:
            hint = ("the magazine is nearly empty: that is a reload, not a "
                    "failed check -- run --check again once it is full")
        checks.append(Check("hud", "ok" if armed else "warn",
                            "%s · hp %s · ammo %s · %d ids in %d frames"
                            % (label_bars(bars), _pct(hud.hp), _ammo(hud.ammo),
                               detector.ids, frames), hint,
                            detail_es="barras: %s · hp %s · munición %s · "
                            "%d ids en %d frames"
                            % (label_bars(bars), _pct(hud.hp), _ammo(hud.ammo),
                               detector.ids, frames),
                            hint_es=("" if armed else
                                     "la barra sobre el jugador no se puede "
                                     "leer: hay un efecto encima o el layout "
                                     "no es 16:9") if hud.hp is None else
                            ("" if armed else
                             "el cargador está casi vacío: es una recarga, no "
                             "un fallo -- repite --check cuando esté lleno")))
    source.close()
    return checks


# A status line for the app: probing adb blocks for up to a few seconds, and
# a Tk page must never wait for that. The last answer is returned at once and
# a daemon thread refreshes it.
_DEVICE_STATUS: dict = {"value": None, "at": 0.0, "thread": None,
                        "size": None}


def _probe_device() -> None:
    try:
        tools = find_tools()
        if not tools.adb:
            value = (False, "device.none", ())
        else:
            serial = tools.serial
            if not serial:
                # A saved profile that is stale, or a MuMu started after the
                # last scan: run the real discovery once (adb devices, then
                # adb connect on the config/manager ports) with short
                # timeouts. This is the path that turns "not installed"
                # into the real serial.
                from . import setup as _setup
                try:
                    found = _setup.discover(probe_ports=True, light=False,
                                            adb_path=tools.adb)
                except (OSError, ValueError):
                    found = []
                if found:
                    serial = found[0].serial
                    _DEVICE_STATUS["size"] = found[0].resolution
                    _DEVICE_STATUS["at"] = time.monotonic()
                    value = ((True, "device.live", (serial,))
                             if _adb_game_pid(tools.adb, serial) else
                             (True, "device.closed", (serial,)))
                    _DEVICE_STATUS["value"] = value
                    return
            if not serial:
                # No adb device, but the emulator itself is running (MuMu Nx
                # booting, ADB not forwarded yet). That is "waiting", never
                # "not installed".
                running = None
                try:
                    running = _setup.running_emulator()
                except (OSError, ValueError):
                    running = None
                value = ((False, "device.waiting", (running,))
                         if running else (False, "device.none", ()))
            else:
                adb = Adb(tools.adb, serial, timeout=3.0)
                state = adb.state()
                if state != "device":
                    adb.connect()
                    state = adb.state()
                if state != "device":
                    # A stale profile or a device that was closed: if a
                    # known emulator process is up, this is "waiting for
                    # device", not a dead screen.
                    running = None
                    try:
                        from . import setup as _setup
                        running = _setup.running_emulator()
                    except (OSError, ValueError):
                        running = None
                    value = ((False, "device.waiting", (running,))
                             if running else (False, "device.offline", (state,)))
                else:
                    size = adb.size()
                    if size:
                        _DEVICE_STATUS["size"] = size
                    value = ((True, "device.live", (serial,))
                             if adb.game_pid() else
                             (True, "device.closed", (serial,)))
    except Exception as error:               # a probe must never break the page
        value = (False, "device.failed", (str(error),))
    _DEVICE_STATUS["value"] = value
    _DEVICE_STATUS["at"] = time.monotonic()


def _adb_game_pid(adb_path: str, serial: str) -> bool:
    try:
        adb = Adb(adb_path, serial, timeout=3.0)
        return bool(adb.game_pid())
    except Exception:
        return False


def device_status(max_age: float = 20.0) -> tuple[bool, str, tuple]:
    """Last known device state; refreshes itself in the background."""
    import threading

    now = time.monotonic()
    value = _DEVICE_STATUS["value"]
    if value is not None and now - _DEVICE_STATUS["at"] < max_age:
        return value
    thread = _DEVICE_STATUS["thread"]
    if thread is None or not thread.is_alive():
        thread = threading.Thread(target=_probe_device, name="vanta-device",
                                  daemon=True)
        _DEVICE_STATUS["thread"] = thread
        thread.start()
    if value is None:
        # The probe is one `adb get-state` (3 s cap). Waiting a moment here
        # means the first paint usually gets the real answer instead of a
        # "checking device..." that no repaint would ever replace.
        thread.join(0.9)
        value = _DEVICE_STATUS["value"]
    return value or (False, "device.checking", ())


def device_size():
    """The last real device size read by the probe, or None."""
    return _DEVICE_STATUS.get("size")


def reset_device_status() -> None:
    """Forget the cached probe (tests and a manual refresh)."""
    _DEVICE_STATUS["value"] = None
    _DEVICE_STATUS["at"] = 0.0
    _DEVICE_STATUS["size"] = None


def _pct(value):
    return "n/a" if value is None else "%d%%" % round(value * 100)


def _ammo(value):
    return format.ammo(value)


def _seconds(value):
    return "%ds" % round(value)


def ready_to_arm(checks: list[Check], lang: str = "en",
                 require_match: bool = True) -> tuple[bool, str]:
    """A live run needs the device, the game and, normally, a match HUD.

    A full-auto run starts in the lobby, where there is no player bar to read.
    `require_match=False` skips only the HUD verdict; a failed device, game or
    capture is still a refusal.
    """
    failing = [check for check in checks if check.state == "fail"
               and not (check.name == "hud" and not require_match)]
    if failing:
        return False, "; ".join(
            "%s: %s" % (report.check_name(check, lang),
                         report.check_detail(check, lang))
            for check in failing)
    if require_match:
        hud = next((check for check in checks if check.name == "hud"), None)
        if hud is None or hud.state != "ok":
            return False, ("no estás en una partida: no se encontró la barra de vida "
                           "del jugador" if lang == "es" else
                           "not in a match: the player's health bar was not found")
        return True, ("dispositivo, juego, captura y HUD en vivo" if lang == "es"
                      else "device, game, capture and HUD are live")
    return True, ("dispositivo, juego y captura en vivo; full auto busca la cola"
                  if lang == "es" else
                  "device, game and capture are live; full auto will queue")


# ---------------------------------------------------------------- cli
def _open_report(live: bool, source_name: str, seconds: float, fps: float,
                 allow: tuple, max_actions: int,
                 keep_playing: bool = False) -> None:
    """The banner, and for a live run the input contract, before frame one."""
    print("\n" + format.banner(
        "LIVE INPUT" if live else "SHADOW (no input)", source_name,
        "%.1f s at up to %.0f fps" % (seconds, fps)))
    if live:
        if keep_playing:
            print("  allow   %s · max %d actions · keeps watching the next match"
                  % (", ".join(allow) or "none", max_actions))
        else:
            print("  allow   %s · max %d actions · stops 8 s after the player "
                  "bar is lost" % (", ".join(allow) or "none", max_actions))


def save_frame(frame, path: str) -> int:
    data = png_bytes(frame)
    if not data:
        print("cannot encode a PNG: install opencv-python or Pillow")
        return 1
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    print("saved %s (%d bytes)" % (path, len(data)))
    return 0


def _reading(value, confidence, reason, fmt=_pct) -> str:
    """A number with its confidence, or the reason there is no number."""
    if value is None:
        return "n/a (%s)" % reason
    text = fmt(value)
    if confidence is not None and confidence < 1.0:
        return "%s (%.2f)" % (text, confidence)
    return text


def _frame_report(detector, player, frame, width: int, height: int) -> None:
    """`--shot`'s block: what was seen, what has an identity, what was read."""
    print(format.banner("frame %dx%d" % (width, height)))
    observation = ScreenVision().read(frame, bars=detector.bars,
                                      width=width, height=height)
    in_match = player is not None
    stage = Stage.MATCH if in_match else Stage.UNKNOWN
    print("  stage   %s" % ("match · player bar" if in_match else
                            "no_match · no player bar"))
    if in_match and observation.screen.value == "match":
        # The player bar is the evidence; there is no measured percentage to
        # print, and a constant 95% would look like one.
        print("  screen  match · player bar")
    elif in_match:
        print("  screen  %s (%.0f%%) · %s · tiles %d"
              % (observation.screen.value, observation.confidence * 100,
                 observation.reason,
                 observation.signals.get("tile_cells", 0)))
    else:
        # Outside a match the screen label is evidence for the stage, not a
        # reading: it is shown with its confidence and the reason it did not
        # earn a combat read.
        print("  screen  no_match · %s %.0f%% · %s"
              % (observation.screen.value, observation.confidence * 100,
                 observation.reason))
    print("  bars    %s" % (label_bars(detector.bars) if in_match else
                            "no_match · no health bars"))
    print("  ids     %s" % (("%d handed out · %d held"
                             % (detector.ids, len(detector.hold)))
                            if in_match else "no_match · no identity"))
    scene = getattr(detector, "scene", None)
    if in_match and scene is not None:
        print("  scene   %s" % scene.describe())
    else:
        print("  scene   no_match · map not read")
    if in_match and getattr(detector, "objective", None) == "auto":
        print("  mode    %s (auto)" % auto_mode(scene))
    if not in_match:
        print("  hud     no_match · hp, ammo, super, clock and enemies off")
        print("  player  no_match · not found (not in a match, or not 16:9)")
        return
    hud = HudReader().read(frame, player.body, width, height, stage=stage)
    held = ("held: %s" % ", ".join(hud.stale)) if hud.stale else "fresh"
    print("  player  %dx%d at %d,%d · hp %s · ammo %s · %s"
          % (player.rect.width, player.rect.height, player.rect.x1,
             player.rect.y1,
             _reading(hud.hp, hud.confidence.get("hp"),
                      hud.reasons.get("hp", "")),
             _reading(hud.ammo, hud.confidence.get("ammo"),
                      hud.reasons.get("ammo", ""), _ammo), held))
    print("  hud     super %s · clock %s · enemies %d · %s"
          % (_reading(hud.super_charge, hud.confidence.get("super_charge"),
                      hud.reasons.get("super_charge", "")),
             _reading(hud.time_left, hud.confidence.get("time_left"),
                      hud.reasons.get("time_left", ""), _seconds),
             len(hud.enemy_hp), hud.reason))


def _playstyle_arg(value: str | None, folder: str | None) -> str:
    """Accept a path, a filename or an id from the configured folder."""
    path = value or DEFAULT_PLAYSTYLE
    if os.path.isfile(path):
        return path
    return resolve_path(path, folder)


def _main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="vanta.live",
        description="Run the real route: device frames, real input, guarded.")
    parser.add_argument("--version", action="version", version=format.banner())
    parser.add_argument("--check", action="store_true",
                        help="preflight the device, game, capture and HUD")
    parser.add_argument("--bench", nargs="?", const="10s", default=None,
                        metavar="DURATION",
                        help="measure capture fps, inference ms and input ms, "
                             "as JSON (default 10s; no brain, no touch)")
    parser.add_argument("--bench-out", default=None, metavar="PATH",
                        help="also write the --bench JSON to PATH")
    parser.add_argument("--shot", default=None, metavar="PATH",
                        help="save one real frame and report what was detected")
    parser.add_argument("--step", action="store_true",
                        help="capture, decide, tap and confirm one menu step, "
                             "then exit; requires --arm and runs alone")
    parser.add_argument("--replay", default=None, metavar="PATH",
                        help="run the route on a saved frame, image directory "
                             "or animated WebP (no device, no input)")
    parser.add_argument("--dodge-replay", default=None, metavar="PATH",
                        help="offline dodge trace (JSON/JSONL): tracker + decision, no game")
    parser.add_argument("--dodge-report", default=None, metavar="PATH",
                        help="write the local dodge session summary as JSON")
    parser.add_argument("--crop", type=int, default=0,
                        help="with --replay: rows to drop from the top")
    parser.add_argument("--shadow", type=float, default=None, metavar="SECONDS",
                        help="play the frames through the brain, send no input")
    parser.add_argument("--live", type=float, default=None, metavar="SECONDS",
                        help="send real input; requires --arm")
    parser.add_argument("--arm", action="store_true",
                        help="allow --live to touch the device")
    parser.add_argument("--allow", default="attack",
                        help="comma list of attack, super, gadget (default: attack)")
    parser.add_argument("--max-actions", type=int, default=5000)
    parser.add_argument("--touch-limit", type=int, default=8,
                        help="maximum touches per second (8 or 12)")
    parser.add_argument("--source", choices=("auto", "scrcpy", "window", "adb",
                                             "adb-png", "adb-parallel"),
                        default="auto")
    parser.add_argument("--max-size", type=int, default=720,
                        help="scrcpy video width cap (default: 720)")
    parser.add_argument("--max-fps", type=int, default=60,
                        help="scrcpy encoder frame cap (default: 60)")
    parser.add_argument("--bit-rate", default="4M",
                        help="scrcpy video bit-rate (default: 4M)")
    parser.add_argument("--window", default=None,
                        help="window title to capture (default: Android Device / MuMu)")
    parser.add_argument("--serial", default=None,
                        help="adb serial (default: discovered from MuMuManager "
                             "or the known port list)")
    parser.add_argument("--layout", default=None, help="JSON with joystick/attack/super fractions")
    parser.add_argument("--hud-layout", default=os.environ.get("VANTA_HUD_LAYOUT"),
                        metavar="PATH",
                        help="calibrated HUD JSON; armed runs default to config/hud-720.json")
    parser.add_argument("--playstyle", default=None)
    parser.add_argument("--playstyle-dir", default=os.environ.get("VANTA_PLAYSTYLE_DIR"),
                        help="folder used to resolve --playstyle by id or filename")
    parser.add_argument("--brawler", default="bull")
    parser.add_argument("--mode", default=LIVE_MODE,
                        help="the mode being played, or auto: %s" % LIVE_MODE)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--warmup", type=float, default=None, metavar="SECONDS",
                        help="capture-only match warmup; 30 s when full auto is on")
    parser.add_argument("--slow-capture", action="store_true",
                        help="accept 1-5 fps capture for a menu-only stability "
                             "run (adb screencap); combat will be slow")
    parser.add_argument("--keep-playing", action="store_true",
                        help="keep watching after a match ends; the next one starts when the player bar appears")
    parser.add_argument("--full-auto", action="store_true",
                        help="rehearse the lobby -> brawler -> match -> result -> requeue cycle; an armed --live run enables it anyway")
    parser.add_argument("--rematch", action="store_true",
                        help="after a result, tap PLAY AGAIN and own the new match instead of returning through the lobby")
    parser.add_argument("--no-fullauto", action="store_true",
                        help="play one match without menu taps; the same switch as VANTA_NO_FULLAUTO=1")
    parser.add_argument("--brawlers", default="bull", metavar="A,B",
                        help="brawler candidates in order (default: bull)")
    parser.add_argument("--brawler-targets", default="", metavar="A=500,B=w3",
                        help="target per brawler for --brawlers: a trophy "
                             "count (A=500), a win streak (B=w3), wins "
                             "(C=wins10) or matches (D=matches25); a brawler "
                             "at or above its target is skipped")
    parser.add_argument("--trophy-stop", type=int, default=0, metavar="N",
                        help="stop the sitting after losing N trophies "
                             "(0 is off; choose 10, 20, 30 or 50)")
    parser.add_argument("--auto-pick", action="store_true",
                        help="put the meta pick first in --brawlers, using the learning file")
    parser.add_argument("--menu-layout", default=None, metavar="PATH",
                        help="JSON with normalized menu points and brawler_tiles")
    parser.add_argument("--auto-log", default="logs/fullauto.jsonl",
                        metavar="PATH", help="local rotating full-auto event log")
    parser.add_argument("--ui-status", default=None, metavar="PATH",
                        help="JSONL telemetry for the desktop window: fps, "
                             "match clock, real actions and result")
    parser.add_argument("--no-overlay", action="store_true",
                        help="do not open the click-through farm stats overlay")
    parser.add_argument("--model", default=None, metavar="PATH",
                        help="an ONNX detector to read beside the bars and the scene "
                             "(default: the first .onnx in models)")
    parser.add_argument("--model-classes", default=None, metavar="A,B,C",
                        help="the model's export order (or classes.json beside "
                             "the model); no default is guessed")
    parser.add_argument("--device", choices=("auto", "cpu", "dml", "cuda"),
                        default=None,
                        help="ONNX Runtime device (default: settings, or auto)")
    parser.add_argument("--json", action="store_true", help="machine-readable --check")
    parser.add_argument("--lang", choices=("en", "es"), default="en",
                        help="language for --check (default: en; es is clear Spanish)")
    args = parser.parse_args(argv)
    if (args.mode or "").lower() != "auto":
        from . import modes as _modes
        if not _modes.known(args.mode):
            print("warning: unknown mode %r; using %s"
                  % (args.mode, _modes.MODES[_modes.DEFAULT_MODE].name),
                  file=sys.stderr)
    if args.hud_layout:
        os.environ["VANTA_HUD_LAYOUT"] = args.hud_layout
    elif args.arm and not os.environ.get("VANTA_HUD_LAYOUT"):
        root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        calibrated = os.path.join(root, "config", "hud-720.json")
        if os.path.isfile(calibrated):
            os.environ["VANTA_HUD_LAYOUT"] = calibrated
    try:
        # The same UTF-8 contract as `vanta doctor` and `vanta setup`: a
        # redirected --check on Windows must not print replacement characters.
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    if args.device is None:
        args.device = load_settings().get("device", "auto")
    # An armed live run is the explicit full-auto switch; --full-auto is how
    # the same cycle is rehearsed in shadow. A bare --shadow keeps the old
    # one-match behaviour.
    # A combat-only run is useful when the menu cycle is being calibrated:
    # the brain still plays the match, but no menu tap can leave it.
    no_menu = bool(getattr(args, "no_fullauto", False)) or (
        os.environ.get("VANTA_NO_FULLAUTO", "").strip().lower() in (
            "1", "true", "yes", "on"))
    full_auto_enabled = bool((args.full_auto or args.step
                              or (args.live is not None and args.arm))
                             and not no_menu)
    warmup_seconds = args.warmup
    if warmup_seconds is None:
        warmup_seconds = (30.0 if full_auto_enabled
                          and args.live is not None else 0.0)
    try:
        layout = Layout.load(args.layout)
    except (OSError, ValueError) as error:
        print("layout: %s" % error)
        return 9
    try:
        menu_layout = MenuLayout.load(args.menu_layout)
    except (OSError, ValueError) as error:
        print("menu layout: %s" % error)
        return 9
    hud_path = os.environ.get("VANTA_HUD_LAYOUT", "").strip()
    if hud_path:
        try:
            HudLayout.load(hud_path)
        except (OSError, ValueError) as error:
            print("hud layout: %s" % error)
            return 9

    from .brawlers import kit_for as brawler_kit
    from .brawlers import known as brawler_known

    learning = None
    if full_auto_enabled:
        from .learning import Learning
        learning = Learning()
    brawler_names = tuple(part.strip().lower()
                          for part in args.brawlers.split(",")
                          if part.strip())
    if args.auto_pick:
        from .picker import Picker
        pick = Picker().choose(args.mode, learning=learning)
        brawler_names = (pick.id,) + tuple(name for name in brawler_names
                                           if name != pick.id)
        args.brawler = pick.id
        print("auto pick: %s (%d%% fit)" % (pick.name, pick.match))
    unknown = [name for name in brawler_names if not brawler_known(name)]
    if unknown:
        print("unknown brawler: %s" % ", ".join(unknown))
        return 4
    if not brawler_names:
        print("--brawlers needs at least one name")
        return 6
    try:
        (brawler_targets, brawler_streaks, brawler_wins,
         brawler_matches) = parse_brawler_targets(
            args.brawler_targets, brawler_known)
    except ValueError as error:
        print(str(error))
        return 4 if str(error).startswith("unknown") else 6
    from .trophystop import TROPHY_STOPS, normalise_stop
    if normalise_stop(args.trophy_stop) != args.trophy_stop:
        print("bad trophy stop: %s (choose %s)" % (
            args.trophy_stop, ", ".join(str(value) for value in TROPHY_STOPS)))
        return 6

    # A model bench is about inference, not capture. Say the weights are
    # missing before asking MuMu or adb for a frame: the clean answer does not
    # need a device, and an absent model is not a bench failure.
    if args.bench is not None:
        if (args.check or args.shot or args.shadow is not None
                or args.live is not None):
            print("--bench runs alone: it measures, it does not play")
            return 6
        try:
            bench_seconds = parse_duration(args.bench)
        except ValueError as error:
            print("bench: %s" % error)
            return 9
        model_for_bench, _explicit = resolve_model(args.model)
        if not model_for_bench or not os.path.isfile(model_for_bench):
            detail = (
                "no model at %s: put PylaSpecificBrawlerDetectorV1.onnx "
                "in models, pass --model, or run scripts/fetch_model.py "
                "--preset pyla-specific --accept-license --classes"
                % (model_for_bench or asset_path(*MODEL_DIR)))
            result = _missing_model_bench(
                bench_seconds, None, model_for_bench, None, None, None, detail,
                requested_device=args.device)
            try:
                text = dump_bench(result, args.bench_out)
            except OSError as error:
                print("bench: cannot write %s: %s" % (args.bench_out, error))
                return 9
            print(text)
            return 0

    if args.dodge_replay:
        if (args.check or args.shot or args.bench is not None
                or args.shadow is not None or args.live is not None
                or args.replay):
            print("--dodge-replay runs alone: it is the offline dodge trace, not a match")
            return 6
        from .dodge_replay import run_trace
        try:
            run_trace(args.dodge_replay, write_report=args.dodge_report)
        except (OSError, ValueError) as error:
            print("dodge replay: %s" % error)
            return 4
        return 0

    # A replay reads a saved frame, so it asks the machine for nothing: no
    # adb, no MuMuManager. Only a route that can capture needs the tools.
    tools = None
    if not args.replay:
        # A command is a one-shot check: do not answer from the Settings
        # page's two-second cache after the operator has just started MuMu.
        # A live/shadow run needs the same resolved binaries as its preflight;
        # leaving `tools` empty here made every scrcpy run crash after a clean
        # check, and a rejected arm hid the bug on the adb route.
        tools = find_tools(fresh=True)
        if args.serial:
            tools.serial = args.serial

    tap_guard = None
    if full_auto_enabled and tools is not None and getattr(tools, "adb", None):
        def stop_purchase(reason: str) -> None:
            print("  tap_guard: %s; stopping and relaunching Brawl Stars"
                  % reason, flush=True)
            command = [tools.adb]
            if getattr(tools, "serial", None):
                command += ["-s", tools.serial]
            _run_hidden(command + ["shell", "am", "force-stop", PACKAGE], 15)
            time.sleep(1.0)
            _run_hidden(command + ["shell", "monkey", "-p", PACKAGE,
                                   "-c", "android.intent.category.LAUNCHER",
                                   "1"], 15)
        tap_guard = TapGuard(on_block=stop_purchase)

    if args.bench is not None:
        if (args.check or args.shot or args.shadow is not None
                or args.live is not None):
            print("--bench runs alone: it measures, it does not play")
            return 6
        try:
            seconds = parse_duration(args.bench)
        except ValueError as error:
            print("bench: %s" % error)
            return 9
        source = None
        try:
            if args.replay:
                source = ImageSource(args.replay, crop_top=args.crop)
            else:
                source, _kind = open_source(tools, args.source, args.window,
                                            args.max_size, args.max_fps,
                                            args.bit_rate)
            frame = source.grab()
            height, width = int(frame.shape[0]), int(frame.shape[1])
            frame_size = [width, height]
            adb_path = getattr(tools, "adb", None)
            serial = getattr(tools, "serial", None)
            path, _explicit = resolve_model(args.model)
            if not path or not os.path.isfile(path):
                detail = (
                    "no model at %s: put PylaSpecificBrawlerDetectorV1.onnx "
                    "in models, pass --model, or run scripts/fetch_model.py "
                    "--preset pyla-specific --accept-license --classes"
                    % (path or asset_path(*MODEL_DIR)))
                result = _missing_model_bench(
                    seconds, source, path, frame_size, adb_path, serial, detail,
                    requested_device=args.device)
            else:
                classes = (model_classes_arg(args.model_classes)
                           or model_classes(None, path))
                result = _run_model_bench(
                    seconds, source, path, classes, args.device, frame_size,
                    adb_path, serial)
        except (OSError, RuntimeError, ValueError) as error:
            result = {
                "schema": 1,
                "seconds": seconds,
                "frames": 0,
                "pipeline_fps": None,
                "requested_device": args.device,
                "capture": {"source": getattr(source, "name", "unavailable"),
                            "fps": None, "frame_size": None, "samples": 0,
                            "ms_mean": None, "ms_p50": None, "ms_p95": None,
                            "error": str(error) or type(error).__name__},
                "model": {"path": args.model, "status": "error",
                          "error": str(error) or type(error).__name__},
                "providers": [],
                "inference": {"detector": None, "device": None,
                              "provider": None, "requested_device": None,
                              "fallback": False, "samples": 0,
                              "fallback_reason": None,
                              "ms_mean": None, "ms_p50": None,
                              "ms_p95": None, "fps": None},
                "input": measure_input(getattr(tools, "adb", None),
                                       getattr(tools, "serial", None)),
                "error": str(error) or type(error).__name__,
            }
        finally:
            if source is not None:
                source.close()
        try:
            text = dump_bench(result, args.bench_out)
        except OSError as error:
            print("bench: cannot write %s: %s" % (args.bench_out, error))
            return 9
        print(text)
        if (result.get("model") or {}).get("status") == "missing":
            return 0
        if result.get("providers"):
            # The GPU bench is about inference; an absent adb echo is not a
            # failure of the model measurement.
            failed = not result["frames"] or bool(result.get("error"))
        else:
            failed = (not result["frames"] or result.get("error")
                      or (result.get("input") or {}).get("error"))
        return 4 if failed else 0

    if args.check:
        checks = preflight(tools, window=args.window, source_kind=args.source,
                           layout=layout, model=args.model,
                           classes=model_classes_arg(args.model_classes),
                           max_size=args.max_size, max_fps=args.max_fps,
                           bit_rate=args.bit_rate)
        if args.json:
            print(json.dumps([check.__dict__ for check in checks], indent=2))
        else:
            print(format.banner("preflight"))
            report.print_checks(checks, lang=args.lang)
            ok, why = ready_to_arm(checks, lang=args.lang,
                                   require_match=not full_auto_enabled)
            if args.lang == "es":
                print("\n%s: %s" % ("LISTO" if ok else "NO LISTO", why))
            else:
                print("\n%s: %s" % ("READY" if ok else "NOT READY", why))
        # A warning is useful advice, but a warning-only preflight that says
        # NOT READY must not return success: install.ps1 and scripts read this
        # code, and a false success is worse than a missing answer.
        return 0 if ready_to_arm(checks, lang=args.lang,
                                 require_match=not full_auto_enabled)[0] else 5

    if not brawler_known(args.brawler):
        print("unknown brawler: %s" % args.brawler)
        return 4
    if args.shot:
        try:
            # A replay reads a saved frame: asking the machine for a capture
            # would crash on a host with no adb (tools is None).
            source = (ImageSource(args.replay, crop_top=args.crop)
                      if args.replay else
                      open_source(tools, args.source, args.window,
                                  args.max_size, args.max_fps,
                                  args.bit_rate)[0])
        except OSError as error:
            print("capture: %s" % error)
            return 4
        try:
            frame = source.grab()
        except OSError as error:
            closer = getattr(source, "close", None)
            if closer is not None:
                closer()
            print("capture: %s" % error)
            return 4
        height, width = int(frame.shape[0]), int(frame.shape[1])
        # Identity comes from a detector, not from `find_bars`: one frame has
        # no history, and the ids are what says whether the same bodies were
        # followed from one capture to the next.
        try:
            detector = build_detector(
                width, height, args.mode, args.model,
                model_classes_arg(args.model_classes), device=args.device)
        except (OSError, RuntimeError, ValueError) as error:
            # A bad --model is a setup error, not a traceback in the report.
            closer = getattr(source, "close", None)
            if closer is not None:
                closer()
            print("cannot start: %s" % error)
            return 4
        detector.detect(frame)
        player = pick_player(detector.bars, width, height)
        _frame_report(detector, player, frame, width, height)
        result = save_frame(frame, args.shot)
        closer = getattr(source, "close", None)
        if closer is not None:
            closer()
        return result

    if args.replay and args.full_auto:
        print("--full-auto needs a live or shadow run, not a still replay")
        return 6
    if args.replay and (args.shadow is None and args.live is None):
        args.shadow = 5.0
    if args.replay and args.live is not None:
        print("--replay never sends input: use --shadow")
        return 6
    if args.shadow is not None and args.live is not None:
        print("--shadow and --live at once is ambiguous: pick one")
        return 6
    if args.step and (args.replay or args.shadow is not None
                      or args.live is not None):
        print("--step runs alone: it is one armed menu step, not a timed run")
        return 6

    if args.shadow is None and args.live is None and not args.step:
        parser.print_help()
        return 0

    if args.live is not None and not args.arm:
        print("--live needs --arm. The safe rehearsal is:\n"
              "  python -m vanta.live --shadow 20")
        return 6
    if args.step and not args.arm:
        print("--step needs --arm: it captures, decides and taps once")
        return 6

    checks = []
    if args.replay:
        # A replay reads a saved frame. The device checks are about the live
        # source and would report a capture failure for a route that never
        # captures; the run still goes through every other guard.
        print("\nreplaying %s · no device is touched" % args.replay)
    else:
        checks = preflight(tools, window=args.window, source_kind=args.source,
                           layout=layout, model=args.model,
                           classes=model_classes_arg(args.model_classes),
                           # adb png is the only source that delivers frames
                           # on this machine; 5 fps is its honest ceiling and
                           # the arm gate already accepts 3. scrcpy and the
                           # window keep the stricter budget.
                           min_fps=(1.0 if (args.step or args.slow_capture)
                                    else (3.0 if str(args.source).startswith("adb")
                                          else 5.0)),
                           max_size=args.max_size, max_fps=args.max_fps,
                           bit_rate=args.bit_rate,
                           launch_game=full_auto_enabled and args.live is not None)
        report.print_checks(checks)
    if args.live is not None or args.step:
        # A combat-only run may start on the countdown frame, before the
        # player bar is drawn.  It sends no menu tap, so waiting for the bar
        # inside the session is safe; the full-auto route still requires it.
        ok, why = ready_to_arm(checks,
                               require_match=not full_auto_enabled and not no_menu)
        if not ok:
            print("\nrefusing to arm: %s" % why)
            return 7
    try:
        if args.replay:
            source = ImageSource(args.replay, crop_top=args.crop)
        else:
            source, _kind = open_source(tools, args.source, args.window,
                                        args.max_size, args.max_fps,
                                        args.bit_rate)
            if args.live is not None or args.step:
                source = open_failover(tools, source, _kind)
    except OSError as error:
        print("\ncapture: %s" % error)
        return 4

    if (tap_guard is not None and tools is not None
            and getattr(tools, "adb", None)
            and "scrcpy" in getattr(source, "name", "").lower()):
        # scrcpy can lag its recording.  Every menu/nudge touch is checked
        # against this independent ADB PNG frame before it leaves.
        fresh_source = AdbPngSource(Adb(tools.adb, tools.serial))
        tap_guard.fresh_frame = fresh_source.grab

        def stale_source(reason: str) -> None:
            switch = getattr(source, "force_switch", None)
            if switch is not None:
                switch(reason)
        tap_guard.on_stale = stale_source

    seconds = args.shadow if args.shadow is not None else args.live
    if args.step:
        seconds = 1.0
    live_route = args.live is not None or args.step
    if args.slow_capture:
        print("  capture slow mode: menu decisions need fresh frames, not fps")
        args.fps = min(float(args.fps), 5.0)
    allow = tuple(part.strip() for part in args.allow.split(",") if part.strip())
    try:
        global_playstyle = _playstyle_arg(args.playstyle, args.playstyle_dir)
        settings_styles = brawler_styles.normalise(
            load_settings().get("brawler_playstyles"))
        style_path = brawler_styles.effective_playstyle(
            settings_styles, args.brawler, global_playstyle)
        song, detector, bot, device, (width, height) = build_session(
            source, layout, style_path,
            brawler=args.brawler,
            mode=args.mode, shadow=args.live is None and not args.step,
            model=args.model,
            classes=model_classes_arg(args.model_classes), device=args.device,
            use_saved=True)
    except (OSError, RuntimeError, SyntaxError, ValueError) as error:
        source.close()
        print("cannot start: %s" % error)
        return 4
    if os.path.abspath(style_path) != os.path.abspath(global_playstyle):
        print("  style   %s -> %s"
              % (args.brawler, os.path.basename(style_path)), flush=True)
    if getattr(detector, "fallback", False):
        reason = getattr(detector, "fallback_reason", None) or "provider unavailable"
        print("inference: CPU fallback (%s)" % reason)
    if live_route:
        policy = InputPolicy(device, layout, width, height,
                             allow=allow, max_actions=args.max_actions,
                             tap_guard=tap_guard,
                             touch_limit=args.touch_limit)
        bot.device = policy
    else:
        shadow = ShadowDevice(layout, width, height)
        bot.device = shadow
    status = LiveStatus(args.ui_status) if args.ui_status else None
    if status is not None:
        status.attach(bot)

    full_auto = None
    auto_log = None
    if full_auto_enabled:
        try:
            auto_log = RotatingEventLog(args.auto_log)
            menu_device = device if live_route else shadow
            saved_pick = None
            if live_route and tools is not None and getattr(tools, "serial", None):
                from . import profiles as _profiles
                try:
                    profile = _profiles.load_profile(tools.serial)
                    saved_pick = (profile.pick_button
                                  if profile is not None else None)
                except _profiles.ProfileError as error:
                    print("profile: %s (pick point not loaded)" % error)
                else:
                    if saved_pick is not None:
                        print("  pick    saved at %.3f, %.3f"
                              % (saved_pick[0], saved_pick[1]))

            def save_pick(point):
                if tools is None or not getattr(tools, "serial", None):
                    return
                from . import profiles as _profiles
                path = _profiles.save_pick_button(tools.serial, point)
                print("  pick    measured at %.3f, %.3f · saved in %s"
                      % (point[0], point[1], path), flush=True)

            active_style = {"path": style_path}

            def use_brawler(name):
                # The playstyle's ranges and projectile speed follow the
                # brawler that was actually selected, not the flag default.
                bot.actions["brawler"] = name
                bot.info.clear()
                bot.info.update({name: brawler_kit(name)})
                mapping = brawler_styles.normalise(
                    load_settings().get("brawler_playstyles"))
                wanted = brawler_styles.effective_playstyle(
                    mapping, name, global_playstyle)
                if os.path.abspath(wanted) == os.path.abspath(
                        active_style["path"]):
                    return
                try:
                    apply_brawler_style(bot, wanted)
                except (OSError, ValueError) as error:
                    print("  style   %s: %s; keeping %s"
                          % (name, error,
                             os.path.basename(active_style["path"])),
                          flush=True)
                    return
                active_style["path"] = wanted
                print("  style   %s -> %s" % (name, os.path.basename(wanted)),
                      flush=True)

            if live_route and tools is not None:
                if getattr(tools, "serial", None):
                    os.environ["VANTA_CUP_SERIAL"] = str(tools.serial)
                if getattr(tools, "adb", None):
                    os.environ["VANTA_CUP_ADB"] = str(tools.adb)
            try:
                full_auto = FarmCycle(
                    MenuActions(menu_device, menu_layout, width, height,
                                humanize=True, tap_guard=tap_guard,
                                combat_device=getattr(bot, "device", None)),
                    brawlers=brawler_names, log=auto_log,
                    targets=brawler_targets, streaks=brawler_streaks,
                    wins=brawler_wins, matches=brawler_matches,
                    trophy_stop=args.trophy_stop,
                    on_brawler=use_brawler, mode=args.mode,
                    pick_point=saved_pick, on_pick_point=save_pick,
                    capture_frame=getattr(bot, "capture", None),
                    combat_source=bot,
                    cup_watcher=live_route,
                    rematch=bool(getattr(args, "rematch", False)),
                    chores=True)
            except (OSError, ValueError):
                auto_log.close()
                raise
        except (OSError, ValueError) as error:
            source.close()
            print("full auto: %s" % error)
            return 4

    overlay_process = None
    if (live_route and full_auto is not None and not args.no_overlay
            and args.replay is None):
        try:
            from .overlay import spawn_overlay
            overlay_process = spawn_overlay(
                getattr(full_auto, "data_root", None)
                or getattr(full_auto, "root", os.getcwd()),
                parent_pid=os.getpid())
            if overlay_process is None:
                print("  overlay no (disabled or unavailable)")
            else:
                print("  overlay click-through card beside the farm")
        except Exception as error:
            print("  overlay no: %s" % (str(error) or type(error).__name__))

    if tap_guard is not None and full_auto is not None:
        def note_tap_guard(event, **fields):
            full_auto.record(event, **fields)
        tap_guard.emit = note_tap_guard

    def progress(run):
        if status is not None:
            status.sample(run)
        auto = getattr(run.full_auto, "state", None)
        suffix = " · auto %s" % getattr(auto, "value", "-") if auto else ""
        print("  %.0fs · %d frames · stage %s · hp %s%s"
              % (time.perf_counter() - run.started, run.frames,
                 report.stage(getattr(bot.stage, "stage", None)),
                 _pct(bot.api.world.player_hp), suffix), flush=True)

    frame_guard = None
    on_bad_frame = None
    on_good_frame = None
    frozen = None
    if full_auto is not None:
        # A menu can be pixel-static for seconds; at 2 fps an adb run hit the
        # old 4-repeat rule on a perfectly good PICK screen and reloaded the
        # game.  Twenty repeats still catches a frozen scrcpy frame in under
        # a second at 30 fps, and gives a static menu 10 s at 2 fps.
        def note_frame_refused(line: str) -> None:
            print("  " + line, flush=True)
            full_auto.record("frame_refused", reason=line)
            if frozen is not None:
                frozen.note(line.rsplit(":", 1)[-1].strip(), time.monotonic())

        # The floor follows the real device: a 1280x720 emulator captured at
        # 720x404 passes; the fixed 1080-class demand refused every 720p frame
        # and relaunched Brawl Stars every 10 seconds.
        device_dims = None
        if tools is not None and getattr(tools, "adb", None):
            try:
                device_dims = Adb(tools.adb, getattr(tools, "serial", None)).size()
            except Exception:
                device_dims = None
        if not device_dims:
            device_dims = device_size()
        guard_floor = (min_short_side_for_device(*device_dims)
                       if device_dims else CAPTURE_MIN_SHORT_SIDE)
        if device_dims and guard_floor < CAPTURE_MIN_SHORT_SIDE:
            print("  capture floor %d px for a %dx%d device"
                  % (guard_floor, device_dims[0], device_dims[1]), flush=True)
        frame_guard = FrameGuard(repeats=20,
                                 min_short_side=guard_floor or CAPTURE_MIN_SHORT_SIDE,
                                 check_bar=True, note=note_frame_refused)
        if tools is not None and getattr(tools, "adb", None):
            frozen = FrozenScreen()
            on_good_frame = frozen.reset

            def reload_brawl(reason: str = "bad frame") -> bool:
                """Recover the game surface without closing a running game.

                Alive and in front: skip (returns False) - a running Brawl
                Stars is never force-closed or relaunched for a bad frame.
                Alive but behind: bring it to the front.  Dead: launch it.
                Frozen for a full minute: restart the stuck game.
                """
                command = [tools.adb]
                if getattr(tools, "serial", None):
                    command += ["-s", tools.serial]
                if frozen.note(reason, time.monotonic()):
                    print("  bad frame: %s; frozen for %.0f s, restarting "
                          "Brawl Stars" % (reason, frozen.seconds), flush=True)
                    _run_hidden(command + ["shell", "am", "force-stop", PACKAGE], 10)
                    time.sleep(2)
                    _run_hidden(command + ["shell", "monkey", "-p", PACKAGE,
                                           "-c", "android.intent.category.LAUNCHER",
                                           "1"], 15)
                    frozen.reset()
                    if full_auto is not None:
                        full_auto.record("reload_restart", reason=reason)
                    return True
                code, pid_out = _run_hidden(command + ["shell", "pidof", PACKAGE], 8)
                alive = code == 0 and bool(pid_out.strip())
                code, focus_out = _run_hidden(
                    command + ["shell", "dumpsys", "activity", "activities"], 10)
                foreground = parse_foreground_package(focus_out)
                action = relaunch_decision(alive, foreground, PACKAGE)
                if action == "skip":
                    print("  bad frame: %s; Brawl Stars is already running in "
                          "front (pid %s), not reloading" % (reason, pid_out.strip()),
                          flush=True)
                    if full_auto is not None:
                        full_auto.record("reload_skipped", reason=reason,
                                         pid=pid_out.strip(), foreground=foreground)
                    return False
                if action == "resume":
                    print("  bad frame: %s; Brawl Stars is behind, bringing it "
                          "back to the front" % reason, flush=True)
                else:
                    print("  bad frame: %s; Brawl Stars is not running, "
                          "launching it" % reason, flush=True)
                _run_hidden(command + ["shell", "monkey", "-p", PACKAGE,
                                       "-c", "android.intent.category.LAUNCHER",
                                       "1"], 15)
                if full_auto is not None:
                    full_auto.record("reload_" + ("resume" if action == "resume" else "launch"),
                                     reason=reason)
                return True
            on_bad_frame = reload_brawl
    session = LiveSession(source, detector, bot, seconds=seconds, fps=args.fps,
                          size=(width, height),
                          keep_playing=args.keep_playing,
                          full_auto=full_auto, on_report=progress,
                          layout=layout,
                          result_dir=os.path.join(app_data_dir(), "captures", "audit"),
                          learning=learning, frame_guard=frame_guard,
                          on_bad_frame=on_bad_frame,
                          on_good_frame=on_good_frame, warmup=warmup_seconds,
                          tap_guard=tap_guard)
    # The contract is read before the first frame, not after the run.
    _open_report(live_route, getattr(source, "name", "?"), seconds,
                 args.fps, allow, args.max_actions,
                 keep_playing=args.keep_playing)
    if full_auto is not None:
        print("  cycle   %s · recoveries max %d · log %s"
              % (" -> ".join(name.value for name in CycleState),
                 full_auto.policy.max_recoveries, args.auto_log))
    # A live or shadow run is a match in progress. The lock lets the desktop
    # updater see that from another process and keep a staged zip staged.
    lock = None
    if args.replay is None:
        lock = SessionLock(kind="live" if live_route else "shadow",
                           armed=live_route)
        if not lock.acquire():
            if auto_log is not None:
                auto_log.close()
            source.close()
            holder = active_session()
            if holder:
                print("another session holds the lock (%s); stop it or wait"
                      % describe_session(holder))
            else:
                print("cannot mark the live session; no update guard would hold")
            return 4
    try:
        summary = session.step_once() if args.step else session.run()
    finally:
        if overlay_process is not None:
            try:
                overlay_process.terminate()
                overlay_process.wait(timeout=2)
            except Exception:
                pass
        if auto_log is not None:
            auto_log.close()
        try:
            closer = getattr(bot.device, "close", None)
            if closer is not None:
                closer()
        finally:
            try:
                source.close()
            finally:
                # Keep the update guard until the device and capture are
                # closed; the match is not over while they are still open.
                if lock is not None:
                    lock.release()
    device_part = bot.device.summary() if hasattr(bot.device, "summary") else {}
    print("  frames  %d · %.1f fps · %.1f s · %s"
          % (summary["frames"], summary["fps"], summary["seconds"], summary["reason"]))
    print("  rate    capture %.1f fps · decision %.1f fps"
          % (summary.get("capture_fps", summary["fps"]), summary["fps"]))
    print("  reads   quick %d · full %d"
          % (summary.get("screen_fast_reads", 0),
             summary.get("screen_full_reads", 0)))
    print("  nodes   %d changes · %.1f/min · history %s"
          % (summary.get("node_changes", 0),
             summary.get("node_changes_per_min", 0.0),
             summary.get("node_history_path") or "not written"))
    sequence = summary.get("node_sequence") or []
    if sequence:
        print("  order   " + " -> ".join(str(node) for _when, node in sequence))
    warm = summary.get("warmup")
    if warm:
        print("  warm    %s · %.1f fps · %d bad / %d frames (%.1f%%) · %s"
              % ("passed" if warm.get("passed") else "FAILED",
                 warm.get("fps", 0.0), warm.get("bad", 0),
                 warm.get("frames", 0), warm.get("bad_pct", 100.0),
                 warm.get("error") or "no error"))
        for name, row in (warm.get("sources") or {}).items():
            print("  source  %-14s %d frames · %.1f fps · %d bad"
                  % (name, row.get("frames", 0), row.get("fps", 0.0),
                     row.get("bad", 0)))
        for event in warm.get("switches") or ():
            print("  switch  %s -> %s · %s"
                  % (event.get("from", "?"), event.get("to", "?"),
                     event.get("reason", "?")))
    sources = summary.get("sources") or {}
    for name, row in (sources.get("sources") or {}).items():
        if warm and name in (warm.get("sources") or {}):
            continue
        print("  source  %-14s %d frames · %.1f fps · %d bad"
              % (name, row.get("frames", 0), row.get("fps", 0.0),
                 row.get("bad", 0)))
    for event in summary.get("source_switch_events") or ():
        print("  switch  %s -> %s · %s"
              % (event.get("from", "?"), event.get("to", "?"),
                 event.get("reason", "?")))
    touch = summary.get("touch_rate") or {}
    if touch:
        print("  touch   max %d/s · sent %d · limited %d"
              % (touch.get("limit", 0), touch.get("total", 0),
                 touch.get("rate_limited", 0)))
    dodge_report = getattr(bot, "dodge_report", None)
    if dodge_report is not None:
        dodge_report.finish()
        print(dodge_report.summary_text())
        if args.dodge_report:
            try:
                target = dodge_report.write(args.dodge_report)
            except OSError as error:
                print("  dodge   cannot write %s: %s" % (args.dodge_report, error))
            else:
                print("  dodge   report written to %s" % target)
    elif args.dodge_report:
        print("  dodge   this session has no dodge reporter; report not written")
    print("  match   %s · stage %s"
          % ("seen" if summary["seen_match"] else "not seen",
             report.stage(summary["stage"])))
    print("  bars    %d in the last frame · %d held · %d ids handed out"
          % (summary["bars"], summary["held"], summary["identified"]))
    scene = summary.get("scene")
    if scene is not None:
        print("  scene   %s" % scene.describe())
    elif not is_match(summary.get("stage")):
        # Outside a match the map reader does not run: saying nothing here
        # looked like a bug, and printing the launcher's shapes looked like a
        # map. Say which one it is.
        print("  scene   no_match · map not read")
    if args.step:
        step = summary.get("step") or {}
        print("  step    %s · %s · action %s · confirmed %s"
              % (step.get("screen", "-"), step.get("phase", "-"),
                 summary.get("action") or "none", summary.get("confirmed")))
        error = getattr(getattr(full_auto, "actions", None), "last_error", None)
        if error:
            print("  input   %s" % error)
        print("  bad     %d frame(s) this run" % summary.get("bad_frames", 0))
    auto = summary.get("full_auto")
    if auto is not None:
        print("  auto    %s · %d recoveries · %d actions"
              % (auto["state"], auto["recoveries"], auto["actions"]))
        if auto.get("reason"):
            print("  stop    %s" % auto["reason"])
    models = getattr(detector, "extra", None)
    if models:
        print("  model   %d loaded · %d errors"
              % (len(models), summary["model_errors"]))
    if args.live is not None:
        print("  fight   %d attacks · %d supers"
              % (summary.get("fight_taps", 0),
                 summary.get("super_taps", 0)))
    print("  device  %s" % report.device_line(device_part))
    if status is not None:
        status.finish(session, summary.get("reason"))
    if args.live is None:
        commands = getattr(bot.device, "commands", [])
        if commands:
            print("  send    first %d of %d:"
                  % (min(12, len(commands)),
                     device_part.get("would_send", len(commands))))
            for command in commands[:12]:
                print("            " + command)
            if len(commands) > 12:
                print("            ... and %d more distinct commands"
                      % (len(commands) - 12))
        else:
            print("  send    none: the brain asked for nothing (or no match "
                  "was seen)")
    return 0 if summary["frames"] else 8


def parse_brawler_targets(text, known):
    """Read "bull=500,piper=w3,carl=wins10" into four target maps.

    Returns (trophy targets, streak targets, wins targets, matches
    targets). A value with a leading "wins" or "matches" is a wins or
    matches target; a value with a leading "w" is a win-streak target.
    Raises ValueError with the same message the CLI prints: "unknown
    brawler target: ..." or "bad brawler target: ...".
    """
    from .farmplan import normalise_matches, normalise_streak, normalise_target, normalise_wins
    targets = {}
    streaks = {}
    wins = {}
    matches = {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, value = part.partition("=")
        name = name.strip().lower()
        if not sep or not name or not known(name):
            raise ValueError("unknown brawler target: %s" % part)
        raw = value.strip()
        low = raw.lower()
        if low.startswith("wins"):
            try:
                count = int(raw[4:])
            except ValueError:
                count = 0
            if not count or normalise_wins(count) != count:
                raise ValueError("bad brawler target: %s" % part)
            wins[name] = count
            targets.pop(name, None)
            streaks.pop(name, None)
            matches.pop(name, None)
            continue
        if low.startswith("matches"):
            try:
                count = int(raw[7:])
            except ValueError:
                count = 0
            if not count or normalise_matches(count) != count:
                raise ValueError("bad brawler target: %s" % part)
            matches[name] = count
            targets.pop(name, None)
            streaks.pop(name, None)
            wins.pop(name, None)
            continue
        if low[:1] == "w":
            try:
                streak = int(raw[1:])
            except ValueError:
                streak = 0
            if not streak or normalise_streak(streak) != streak:
                raise ValueError("bad brawler target: %s" % part)
            streaks[name] = streak
            targets.pop(name, None)
            wins.pop(name, None)
            matches.pop(name, None)
            continue
        try:
            target = int(raw)
        except ValueError:
            target = 0
        if normalise_target(target) != target:
            raise ValueError("bad brawler target: %s" % part)
        targets[name] = target
        streaks.pop(name, None)
        wins.pop(name, None)
        matches.pop(name, None)
    return targets, streaks, wins, matches


def main(argv=None) -> int:
    """Run the CLI, and leave the HUD environment as it was on entry."""
    previous = os.environ.get("VANTA_HUD_LAYOUT")
    try:
        return _main(argv)
    finally:
        if previous is None:
            os.environ.pop("VANTA_HUD_LAYOUT", None)
        else:
            os.environ["VANTA_HUD_LAYOUT"] = previous


if __name__ == "__main__":
    sys.exit(main())
