"""`vanta setup`: find an emulator or phone and save its geometry.

The order is fixed and visible: MuMu, BlueStacks, LDPlayer, then an Android
over USB. Each emulator is tried with the copy of adb it ships, its live ADB
port is read from the manager or config when that file exists, and the
documented port list is probed only as a fallback. The first serial that
answers `get-state` wins. No emulator is started, no window is opened and no
click is requested.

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

from . import format, profiles
from .adbports import (
    BLUESTACKS_PORTS,
    LDPLAYER_EMULATOR_SERIALS,
    LDPLAYER_TCP_PORTS,
    MUMU_PROBE_TIMEOUT,
    mumu_ports,
)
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


def _env_paths(env=None) -> dict:
    env = env or os.environ
    program_files = (env.get("ProgramFiles") or env.get("PROGRAMFILES")
                     or r"C:\Program Files")
    program_files_x86 = (env.get("ProgramFiles(x86)")
                         or env.get("PROGRAMFILES(X86)")
                         or r"C:\Program Files (x86)")
    program_data = (env.get("ProgramData") or env.get("PROGRAMDATA")
                    or r"C:\ProgramData")
    system_drive = env.get("SystemDrive") or "C:"
    return {
        "pf": program_files,
        "pf86": program_files_x86,
        "data": program_data,
        "drive": system_drive,
    }


def emulator_specs(env=None) -> list[Emulator]:
    """The supported emulators, in the order `setup` tries them."""
    env = env or os.environ
    paths = _env_paths(env)
    mumu_adb = (env.get("VANTA_MUMU_ADB"),)
    mumu = (
        os.path.join(paths["pf"], "Netease", "MuMuPlayer", "nx_main", "adb.exe"),
        os.path.join(paths["pf"], "Netease", "MuMuPlayer-12.0", "shell", "adb.exe"),
        os.path.join(paths["pf"], "Netease", "MuMuPlayer-12.0", "nx_main", "adb.exe"),
        os.path.join(paths["pf86"], "Netease", "MuMuPlayer", "nx_main", "adb.exe"),
    )
    manager = (
        os.path.join(paths["pf"], "Netease", "MuMuPlayer", "nx_main",
                     "MuMuManager.exe"),
        os.path.join(paths["pf"], "Netease", "MuMuPlayer-12.0", "nx_main",
                     "MuMuManager.exe"),
    )
    blue_adb = (
        os.path.join(paths["pf"], "BlueStacks_nxt", "HD-Adb.exe"),
        os.path.join(paths["pf"], "BlueStacks", "HD-Adb.exe"),
        os.path.join(paths["pf"], "BlueStacks_msi5", "HD-Adb.exe"),
    )
    blue_conf = (
        os.path.join(paths["data"], "BlueStacks_nxt", "bluestacks.conf"),
        os.path.join(paths["data"], "BlueStacks_msi5", "bluestacks.conf"),
        os.path.join(paths["pf"], "BlueStacks_nxt", "bluestacks.conf"),
    )
    ld_adb = (
        os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer9", "adb.exe"),
        os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer4.0", "adb.exe"),
        os.path.join(paths["pf"], "LDPlayer", "LDPlayer9", "adb.exe"),
    )
    ld_conf = (
        os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer9", "vms",
                     "config", "leidian0.config"),
        os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer4.0", "vms",
                     "config", "leidian0.config"),
    )
    return [
        Emulator("mumu", "MuMu",
                 tuple(path for path in mumu_adb + mumu if path),
                 manager, (), mumu_ports()),
        Emulator("bluestacks", "BlueStacks", blue_adb, (), blue_conf,
                 BLUESTACKS_PORTS),
        Emulator("ldplayer", "LDPlayer", ld_adb, (), ld_conf,
                 LDPLAYER_TCP_PORTS, LDPLAYER_EMULATOR_SERIALS),
    ]


def find_adb(spec: Emulator, exists=os.path.isfile) -> str | None:
    """The first adb that actually exists for one emulator."""
    for path in spec.adb_paths:
        if path and exists(path):
            return path
    return None


def system_adb(env=None, which=shutil.which, exists=os.path.isfile) -> str | None:
    """An adb the user already has: VANTA_ADB, PATH, or the Android SDK."""
    env = env or os.environ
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
        for manager in spec.manager_paths:
            if not exists(manager):
                continue
            code, text = run([manager, "info", "-v", "all"])
            if code == 0:
                ports.extend(parse_mumu_ports(text))
            break
        if not ports:
            ports.extend(mumu_ports())
    elif spec.key == "bluestacks":
        for path in spec.config_paths:
            text = reader(path)
            if text:
                ports.extend(parse_bluestacks_ports(text))
                if ports:
                    break
        ports.extend(BLUESTACKS_PORTS)
    elif spec.key == "ldplayer":
        for path in spec.config_paths:
            text = reader(path)
            if text:
                ports.extend(parse_ldplayer_ports(text))
                if ports:
                    break
        ports.extend(LDPLAYER_TCP_PORTS)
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


def _save(adb: Adb, source: str, serial: str,
          folder: str | None, lang: str = "es") -> profiles.DeviceProfile:
    size = parse_size(adb.shell(serial, "wm", "size"))
    if size is None:
        raise RuntimeError("wm size no respondió; el dispositivo no dio resolución"
                           if lang == "es" else
                           "wm size did not answer; the device gave no resolution")
    density = parse_density(adb.shell(serial, "wm", "density"))
    if density is None:
        raise RuntimeError("wm density no respondió; el dispositivo no dio dpi"
                           if lang == "es" else
                           "wm density did not answer; the device gave no dpi")
    rotation = parse_rotation(adb.shell(serial, "dumpsys", "input"))
    if rotation is None:
        user = adb.shell(serial, "settings", "get", "system", "user_rotation")
        rotation = parse_rotation(user)
    if rotation is None:
        raise RuntimeError("rotación no respondida; el dispositivo no dio una orientación real"
                           if lang == "es" else
                           "rotation did not answer; the device gave no orientation")
    profile = profiles.DeviceProfile(
        serial=serial, source=source, adb=adb.path,
        width=size[0], height=size[1], dpi=density, rotation=rotation)
    path = profiles.save_profile(profile, folder)
    print("  adb      %s" % adb.path)
    print("  serial   %s" % serial)
    if lang == "es":
        print("  pantalla %s · %d dpi · rotación %d" % (
            profile.resolution, profile.dpi, profile.rotation))
        print("  escala   x=%.6f y=%.6f" % profile.scale)
        print("  perfil   %s" % path)
    else:
        print("  screen   %s · %d dpi · rotation %d" % (
            profile.resolution, profile.dpi, profile.rotation))
        print("  scale    x=%.6f y=%.6f" % profile.scale)
        print("  profile  %s" % path)
    return profile


def detect(env=None, exists=os.path.isfile, which=shutil.which,
           run=run_hidden, reader=read_text, port_open=_open_port,
           folder: str | None = None, lang: str = "es") -> int:
    """Try every supported source once and save the first device found."""
    env = env or os.environ
    specs = emulator_specs(env)
    found_any_adb = False
    profile_error = ""
    profile_hint = ("", "")
    for spec in specs:
        adb_path = find_adb(spec, exists=exists)
        if not adb_path:
            print("%s: adb no encontrado" % spec.label
                  if lang == "es" else "%s: adb not found" % spec.label)
            continue
        found_any_adb = True
        ports = emulator_ports(spec, exists=exists, run=run, reader=reader)
        print("%s: %s" % (spec.label, adb_path))
        serial = first_serial(Adb(adb_path, run=run), ports=ports,
                              serials=spec.serials, port_open=port_open)
        if serial is None:
            print("  sin dispositivo; probados %d puertos y %d seriales"
                  % (len(ports), len(spec.serials)) if lang == "es" else
                  "  no device; tried %d ports and %d serials"
                  % (len(ports), len(spec.serials)))
            continue
        try:
            _save(Adb(adb_path, run=run), spec.key, serial, folder, lang=lang)
        except (OSError, RuntimeError, ValueError) as error:
            profile_error = str(error)
            profile_hint = (
                ("no se pudo escribir el perfil: revisa permisos o "
                 "VANTA_PROFILE_DIR" if isinstance(error, OSError) else
                 "revisa la resolución, el dpi y la rotación con adb shell"),
                ("the profile could not be written: check permissions or "
                 "VANTA_PROFILE_DIR" if isinstance(error, OSError) else
                 "check resolution, dpi and rotation with adb shell"))
            print("  no se pudo leer el perfil: %s" % error
                  if lang == "es" else "  could not read the profile: %s" % error)
            continue
        return 0

    adb_path = system_adb(env, which=which, exists=exists)
    if adb_path:
        found_any_adb = True
        print("USB: %s" % adb_path)
        serial = first_serial(Adb(adb_path, run=run), port_open=port_open,
                              accept=_is_usb)
        if serial is not None:
            try:
                _save(Adb(adb_path, run=run), "usb", serial, folder,
                      lang=lang)
                return 0
            except (OSError, RuntimeError, ValueError) as error:
                profile_error = str(error)
                profile_hint = (
                    ("no se pudo escribir el perfil: revisa permisos o "
                     "VANTA_PROFILE_DIR" if isinstance(error, OSError) else
                     "revisa la resolución, el dpi y la rotación con adb shell"),
                    ("the profile could not be written: check permissions or "
                     "VANTA_PROFILE_DIR" if isinstance(error, OSError) else
                     "check resolution, dpi and rotation with adb shell"))
                print("  no se pudo leer el perfil: %s" % error
                      if lang == "es" else
                      "  could not read the profile: %s" % error)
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
        print(NO_ADB_HINT[lang if lang in NO_ADB_HINT else "es"])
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
    parser.add_argument("--lang", choices=("es", "en"), default="es")
    parser.add_argument("--profile-dir", default=None,
                        help="write profiles here instead of the local Vanta folder")
    args = parser.parse_args(argv)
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
