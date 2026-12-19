"""The emulator profiles, loaded from `config/emulators.toml`.

Discovery is data: the file owns the Windows install paths, the adb port
candidates, the process and window names, and which profile is the generic
Android fallback.  Nothing in this module starts an emulator or opens a
window; `setup.py` only asks an existing adb for `devices` and `get-state`.

A profile is a *candidate*, never an assumption.  A port in `ports` is tried
only after `adb devices` came back without a matching serial, and the final
decision is always the device's own `get-state` answer.
"""
from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 with tomli
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

from .resources import asset_path

CONFIG_PATH = ("config", "emulators.toml")
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SCHEMA = 1
_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_ENV_KEYS = ("ProgramFiles", "ProgramFiles(x86)", "ProgramData",
             "SystemDrive", "LOCALAPPDATA", "USERPROFILE")


class EmulatorConfigError(ValueError):
    """The profile file is missing or cannot be trusted."""


def config_path() -> str:
    """The file the source checkout and the private install both ship."""
    return asset_path(*CONFIG_PATH)


def _string_list(data, name: str) -> tuple[str, ...]:
    value = data.get(name, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise EmulatorConfigError("%s must be a list of strings" % name)
    return tuple(item for item in value if item.strip())


def _int_list(data, name: str) -> tuple[int, ...]:
    value = data.get(name, [])
    if not isinstance(value, list) or not all(
            isinstance(item, int) and not isinstance(item, bool) for item in value):
        raise EmulatorConfigError("%s must be a list of integers" % name)
    return tuple(item for item in value if 1 <= item <= 65535)


def _expand(value: str, env) -> str:
    """Expand the small, documented environment vocabulary in a path."""
    for name in _ENV_KEYS:
        value = value.replace("${%s}" % name,
                              str(env.get(name, "") or ""))
    value = value.replace("${HOME}", str(env.get("HOME", "") or ""))
    return os.path.normpath(value)


def _expand_paths(value: str, env) -> tuple[str, ...]:
    """One path template, or every match when it carries a `*` wildcard.

    MuMu ships adb inside `nx_device/<version>/shell/`, and the version
    number changes between releases (12.0, 15.0, ...), so the template is a
    glob: the first existing match (sorted, newest last) wins in find_adb.
    """
    path = _expand(value, env)
    if "*" not in path and "?" not in path:
        return (path,)
    try:
        matches = sorted(glob.glob(path))
    except OSError:
        matches = []
    return tuple(os.path.normpath(match) for match in matches)


def _expand_list(values, env) -> tuple[str, ...]:
    out: list[str] = []
    for item in values:
        for path in _expand_paths(item, env):
            if path not in out:
                out.append(path)
    return tuple(out)



def _ports(data, env) -> tuple[int, ...]:
    found = list(_int_list(data, "ports"))
    base = data.get("port_base")
    if base is not None:
        if not isinstance(base, int) or isinstance(base, bool) or base <= 0:
            raise EmulatorConfigError("port_base must be a positive integer")
        step = data.get("port_step", 1)
        instances = data.get("port_instances", 1)
        offsets = data.get("port_offsets", [0])
        if (not isinstance(step, int) or step <= 0
                or not isinstance(instances, int) or instances <= 0
                or not isinstance(offsets, list)
                or not all(isinstance(offset, int) and offset >= 0
                           for offset in offsets)):
            raise EmulatorConfigError(
                "port_step, port_instances and port_offsets are invalid")
        for instance in range(instances):
            for offset in offsets:
                found.append(base + instance * step + offset)
    found.extend(_int_list(data, "legacy_ports"))
    unique = []
    for port in found:
        if 1 <= port <= 65535 and port not in unique:
            unique.append(port)
    return tuple(unique)


@dataclass(frozen=True)
class EmulatorProfile:
    """One source of Android devices, as the TOML declares it."""

    key: str
    label: str
    adb_paths: tuple[str, ...] = ()
    manager_paths: tuple[str, ...] = ()
    config_paths: tuple[str, ...] = ()
    ports: tuple[int, ...] = ()
    serials: tuple[str, ...] = ()
    processes: tuple[str, ...] = ()
    windows: tuple[str, ...] = ()
    usb: bool = False

    @property
    def known_port_numbers(self) -> frozenset[int]:
        return frozenset(self.ports)

    @property
    def window_title(self) -> str | None:
        return self.windows[0] if self.windows else None


def _profile(key: str, data, env) -> EmulatorProfile:
    if not isinstance(data, dict):
        raise EmulatorConfigError("profiles.%s must be a table" % key)
    label = data.get("label")
    if not isinstance(label, str) or not label.strip():
        raise EmulatorConfigError("profiles.%s.label is required" % key)
    return EmulatorProfile(
        key=key,
        label=label.strip(),
        adb_paths=_expand_list(_string_list(data, "adb_paths"), env),
        manager_paths=_expand_list(_string_list(data, "manager_paths"), env),
        config_paths=_expand_list(_string_list(data, "config_paths"), env),
        ports=_ports(data, env),
        serials=_string_list(data, "serials"),
        processes=_string_list(data, "processes"),
        windows=_string_list(data, "windows"),
        usb=bool(data.get("usb", False)),
    )


def load_profiles(path: str | None = None, env=None) -> list[EmulatorProfile]:
    """Load the ordered profiles; `generic` must be present.

    An explicit `path` wins, then `VANTA_EMULATORS`, then the file bundled by
    the installer.  A bad file is an error, never a silent fallback to a
    different set of paths: discovering the wrong adb is worse than saying
    where the real profile file went.
    """
    env = os.environ if env is None else env
    target = path or env.get("VANTA_EMULATORS") or config_path()
    if tomllib is None:  # pragma: no cover - only Python 3.10 without tomli
        raise EmulatorConfigError(
            "Python 3.10 needs tomli to read %s; run pip install tomli" % target)
    try:
        with open(target, "rb") as handle:
            data = tomllib.load(handle)
    except OSError as error:
        raise EmulatorConfigError("cannot read emulator profiles at %s: %s"
                                  % (target, error)) from error
    except (ValueError, TypeError) as error:
        raise EmulatorConfigError("invalid emulator profiles at %s: %s"
                                  % (target, error)) from error
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise EmulatorConfigError("%s: schema must be %d" % (target, SCHEMA))
    table = data.get("profiles")
    if not isinstance(table, dict) or not table:
        raise EmulatorConfigError("%s: [profiles] is required" % target)
    found = []
    for key, value in table.items():
        if not isinstance(key, str) or not _KEY.match(key):
            raise EmulatorConfigError("%s: invalid profile key %r" % (target, key))
        found.append(_profile(key, value, env))
    if not any(item.usb for item in found):
        raise EmulatorConfigError("%s: a generic [profiles.*] with usb = true is required"
                                  % target)
    return found


def profile_for_serial(serial: str, profile_list) -> EmulatorProfile | None:
    """Map an adb serial to a profile without probing anything.

    A loopback port is compared against the profile's declared candidates.
    An emulator serial (`emulator-5554`) is exact.  Model text is used only
    when it contains the profile's stable key or label words, not as proof:
    the caller decides whether to use the match.
    """
    if not serial:
        return None
    text = str(serial).strip()
    port = None
    if ":" in text:
        host, tail = text.rsplit(":", 1)
        # `192.168.1.50:5555` is a phone over Wi-Fi, not an emulator: the
        # emulator port table only means something on loopback. Accepting it
        # remotely would label a phone as BlueStacks and pick its window.
        if tail.isdigit() and host.strip("[]") in LOOPBACK_HOSTS:
            port = int(tail)
    elif text.startswith("emulator-") and text[9:].isdigit():
        port = int(text[9:])
    # An exact emulator serial is stronger evidence than a shared TCP port:
    # BlueStacks and LDPlayer both use 5554/5555, but LDPlayer declares
    # `emulator-5554` explicitly. Check every exact match first.
    for profile in profile_list:
        if text in profile.serials:
            return profile
    if port is not None:
        # 5555 is the Android emulator default and MuMu 15 keeps it open
        # beside its manager port: a port two profiles declare is not proof
        # of either. Only a port one profile owns names an emulator here.
        owners = [profile for profile in profile_list
                  if port in profile.known_port_numbers]
        if len(owners) == 1:
            return owners[0]
    return None


def profile_for_model(model: str | None, profile_list) -> EmulatorProfile | None:
    """A conservative model-name hint, used only by the doctor's label."""
    text = str(model or "").lower()
    if not text:
        return None
    for profile in profile_list:
        words = [profile.key, profile.label] + list(profile.processes)
        if any(word and word.lower().removesuffix(".exe") in text for word in words):
            return profile
    return None


