"""One saved device profile per adb serial: geometry and pixel scale.

The profile is local data, not a bundled asset. It lives under
`%LOCALAPPDATA%\\Vanta\\profiles` by default and can be redirected with
`VANTA_PROFILE_DIR` for tests or a portable install. Nothing here touches
adb, Tk or the registry.

The scale is the whole point of the JSON: `x = 1 / width` and
`y = 1 / height`, so a point in captured pixels can be converted to the
0..1 coordinates the live route uses without guessing the device.
"""
from __future__ import annotations

import json
import math
import os
import re

from .resources import app_data_dir

SCHEMA = 1
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


class ProfileError(ValueError):
    """A profile that exists but cannot be trusted."""


def profile_dir() -> str:
    """The local profile folder, created on first use."""
    override = os.environ.get("VANTA_PROFILE_DIR", "").strip()
    path = override or os.path.join(app_data_dir(), "profiles")
    os.makedirs(path, exist_ok=True)
    return path


def profile_name(serial: str) -> str:
    """A stable filename for a serial: `127.0.0.1:16384` has a colon."""
    value = _SAFE.sub("_", (serial or "").strip()).strip("._")
    if not value:
        raise ValueError("a profile needs a serial")
    return value + ".json"


def profile_path(serial: str, folder: str | None = None) -> str:
    return os.path.join(folder or profile_dir(), profile_name(serial))


def _positive_int(data, key: str) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProfileError("%s must be a positive whole number" % key)
    number = int(value)
    if number != value or number <= 0:
        raise ProfileError("%s must be a positive whole number" % key)
    return number


def _resolution(data) -> tuple[int, int]:
    value = data.get("resolution")
    if isinstance(value, dict):
        width, height = value.get("width"), value.get("height")
    elif isinstance(value, str) and "x" in value.lower():
        width, height = value.lower().split("x", 1)
    else:
        width, height = data.get("width"), data.get("height")
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError):
        raise ProfileError("resolution must be width x height") from None
    if width <= 0 or height <= 0:
        raise ProfileError("resolution must be width x height")
    return width, height


def _scale(data, width: int, height: int) -> tuple[float, float]:
    value = data.get("scale")
    if isinstance(value, dict):
        x, y = value.get("x"), value.get("y")
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        x, y = value
    elif value is None:
        x, y = 1.0 / width, 1.0 / height
    else:
        raise ProfileError("scale must be {x, y} or 1 / resolution")
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        raise ProfileError("scale must be numeric") from None
    if not (math.isfinite(x) and math.isfinite(y) and x > 0 and y > 0):
        raise ProfileError("scale must be positive and finite")
    return x, y


class DeviceProfile:
    """The geometry `vanta setup` measured, kept with its source."""

    def __init__(self, serial: str, source: str, adb: str,
                 width: int, height: int, dpi: int, rotation: int,
                 scale: tuple[float, float] | None = None):
        self.serial = str(serial).strip()
        if not self.serial:
            raise ValueError("a profile needs a serial")
        self.source = str(source or "unknown")
        self.adb = str(adb or "")
        self.width = int(width)
        self.height = int(height)
        self.dpi = int(dpi)
        self.rotation = int(rotation)
        if self.width <= 0 or self.height <= 0:
            raise ValueError("resolution must be positive")
        if self.dpi <= 0:
            raise ValueError("dpi must be positive")
        if self.rotation not in (0, 1, 2, 3):
            raise ValueError("rotation must be 0, 1, 2 or 3")
        self._scale = scale or (1.0 / self.width, 1.0 / self.height)
        if not (math.isfinite(self._scale[0]) and math.isfinite(self._scale[1])
                and self._scale[0] > 0 and self._scale[1] > 0):
            raise ValueError("scale must be positive and finite")

    @property
    def scale(self) -> tuple[float, float]:
        return self._scale

    @property
    def resolution(self) -> str:
        return "%dx%d" % (self.width, self.height)

    def as_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "serial": self.serial,
            "source": self.source,
            "adb": self.adb,
            "resolution": {"width": self.width, "height": self.height},
            "dpi": self.dpi,
            "rotation": self.rotation,
            "scale": {"x": self.scale[0], "y": self.scale[1]},
        }

    def to_line(self, lang: str = "en") -> str:
        if lang == "es":
            return ("%s · %s · %d dpi · rotación %d · escala %.6f, %.6f"
                    % (self.serial, self.resolution, self.dpi, self.rotation,
                       self.scale[0], self.scale[1]))
        return ("%s · %s · %d dpi · rotation %d · scale %.6f, %.6f"
                % (self.serial, self.resolution, self.dpi, self.rotation,
                   self.scale[0], self.scale[1]))

    @classmethod
    def from_dict(cls, data) -> "DeviceProfile":
        if not isinstance(data, dict):
            raise ProfileError("profile is not a JSON object")
        serial = data.get("serial")
        if not isinstance(serial, str) or not serial.strip():
            raise ProfileError("profile has no serial")
        width, height = _resolution(data)
        return cls(
            serial=serial,
            source=str(data.get("source") or "unknown"),
            adb=str(data.get("adb") or ""),
            width=width,
            height=height,
            dpi=_positive_int(data, "dpi"),
            rotation=int(data.get("rotation", 0)),
            scale=_scale(data, width, height),
        )


def save_profile(profile: DeviceProfile, folder: str | None = None) -> str:
    """Write one profile atomically; returns the path actually written."""
    path = profile_path(profile.serial, folder)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(profile.as_dict(), handle, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return path


def load_profile(serial: str, folder: str | None = None) -> DeviceProfile | None:
    """Read one serial's profile. A corrupt file raises ProfileError."""
    path = profile_path(serial, folder)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise ProfileError("%s: %s" % (os.path.basename(path), error)) from error
    try:
        return DeviceProfile.from_dict(data)
    except (TypeError, ValueError) as error:
        raise ProfileError("%s: %s" % (os.path.basename(path), error)) from error


def latest_profile(folder: str | None = None) -> DeviceProfile | None:
    """The newest readable profile, used when no serial was named.

    `vanta setup` writes one profile per device. A checkout with one emulator
    has one file, so the newest is the right default; a corrupt newest file
    is ignored rather than making `--check` crash. An unreadable profile
    folder is likewise no profile, not a traceback.
    """
    try:
        directory = folder or profile_dir()
        names = [name for name in os.listdir(directory) if name.endswith(".json")]
    except OSError:
        return None
    found = []
    for name in names:
        path = os.path.join(directory, name)
        try:
            with open(path, encoding="utf-8") as handle:
                profile = DeviceProfile.from_dict(json.load(handle))
            found.append((os.path.getmtime(path), profile))
        except (OSError, ValueError):
            continue
    return max(found, key=lambda item: item[0])[1] if found else None


def active_profile(serial: str | None = None,
                   folder: str | None = None) -> DeviceProfile | None:
    """A serial's profile if given, otherwise the newest saved one."""
    if serial:
        try:
            return load_profile(serial, folder)
        except (OSError, ProfileError):
            return None
    return latest_profile(folder)
