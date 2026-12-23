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
from dataclasses import dataclass

from .resources import app_data_dir

SCHEMA = 1
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")

# The frames VANTA has a measured layout for.  Both orientations are listed:
# a phone can report 1080x2400 while the captured game frame is 2400x1080.
# MuMu Player 12 adds its own chrome to the window: a 1920x1080 display has a
# 1920x1120 window, a 1600x900 display a 1600x928 window and a 1280x720
# display a 1280x748 window.  The default MuMu capture is 1297x780 (title bar
# included) and the measured client area is 1297x752.  scrcpy rounds a scaled
# stream to a multiple of 8: 960x540 arrives as 960x536 and a 720-wide stream
# of a 720p display arrives as 720x404 or 720x408.  These are listed so the
# refusal message names them, but any plausible game frame is accepted below.
SUPPORTED_RESOLUTIONS = frozenset({
    (1280, 720), (720, 1280),
    (1297, 752), (752, 1297),
    (1297, 780), (780, 1297),
    (1280, 748), (748, 1280),
    (1366, 768), (768, 1366),
    (1600, 900), (900, 1600),
    (1600, 928), (928, 1600),
    (1920, 1080), (1080, 1920),
    (1920, 1120), (1120, 1920),
    (2560, 1440), (1440, 2560),
    (3840, 2160), (2160, 3840),
    (1024, 768), (768, 1024),
    (1280, 800), (800, 1280),
    (1920, 1200), (1200, 1920),
    (1080, 2340), (2340, 1080),
    (1080, 2400), (2400, 1080),
    (1080, 2520), (2520, 1080),
    (1080, 2160), (2160, 1080),
    (1170, 2532), (2532, 1170),
    (1284, 2778), (2778, 1284),
    (1440, 3040), (3040, 1440),
    (1440, 3200), (3200, 1440),
    (720, 1600), (1600, 720),
    (960, 540), (540, 960),
    (960, 536), (536, 960),
    (720, 404), (404, 720),
    (720, 408), (408, 720),
})
CALIBRATION_TOLERANCE = 0.15

# A game frame is a wide rectangle, not a square and not a strip.  The known
# table above stays the measured set; these bounds accept the other real
# frames an emulator or a scaled stream can produce (a MuMu 12 window with
# chrome, a scrcpy stream capped at 720 or 960 pixels) without accepting a
# thumbnail, a 4:3 desktop or a broken capture.
MIN_LONG_SIDE = 640
MIN_SHORT_SIDE = 360
MIN_ASPECT = 1.5
MAX_ASPECT = 2.4


def _plausible_viewport(width: int, height: int) -> bool:
    long_side, short_side = max(width, height), min(width, height)
    if long_side < MIN_LONG_SIDE or short_side < MIN_SHORT_SIDE:
        return False
    aspect = long_side / float(short_side)
    return MIN_ASPECT <= aspect <= MAX_ASPECT


def resolution_problem(width: int, height: int) -> str | None:
    """Why a detected frame is not one VANTA supports, or None.

    A known measured frame is accepted, and so is any plausible game frame:
    at least 640x360 with an aspect between 1.5 and 2.4.  That covers the
    MuMu Player 12 window with its title bar (1920x1120, 1297x780), the
    scaled scrcpy stream (720x404, 960x536) and the phone orientations
    without needing a new entry for every window size.  A tiny screencap, a
    4:3 desktop or a strip is still refused: a wrong viewport makes every
    normalized tap land somewhere else.
    """
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError):
        return "resolution must be two whole numbers"
    if width <= 0 or height <= 0:
        return "resolution must be positive, got %dx%d" % (width, height)
    if (width, height) in SUPPORTED_RESOLUTIONS or _plausible_viewport(width, height):
        return None
    supported = ", ".join("%dx%d" % pair for pair in sorted(
        SUPPORTED_RESOLUTIONS, key=lambda pair: (pair[0] * pair[1], pair)))
    return ("%dx%d is not a supported viewport; supported: %s "
            "(or any game frame at least %dx%d with aspect %.1f to %.1f)"
            % (width, height, supported, MIN_LONG_SIDE, MIN_SHORT_SIDE,
               MIN_ASPECT, MAX_ASPECT))


def profile_drift(profile: "DeviceProfile | None", width: int, height: int,
                  tolerance: float = CALIBRATION_TOLERANCE) -> str | None:
    """Why a live size is too far from the saved calibration, or None.

    A rotation swaps the pair and is not drift.  The comparison is relative
    to each saved dimension so a 4K phone and a 720p emulator use the same
    threshold instead of one absolute pixel budget.
    """
    if profile is None:
        return None
    pair = (profile.width, profile.height)
    live = (int(width), int(height))
    if live == pair or live == (pair[1], pair[0]):
        return None
    dw = abs(live[0] - pair[0]) / float(pair[0])
    dh = abs(live[1] - pair[1]) / float(pair[1])
    if dw <= tolerance and dh <= tolerance:
        return None
    return ("live %dx%d differs from calibration %dx%d by more than %.0f%%; "
            "rerun vanta setup" % (live[0], live[1], pair[0], pair[1],
                                   tolerance * 100))


def profile_matches(profile: "DeviceProfile | None", width: int,
                    height: int) -> bool:
    """True when the live size is the saved one, in either orientation."""
    if profile is None:
        return True
    pair = (profile.width, profile.height)
    live = (int(width), int(height))
    return live == pair or live == (pair[1], pair[0])


def refresh_profile(profile: "DeviceProfile", width: int, height: int,
                    dpi: int | None = None,
                    rotation: int | None = None) -> "DeviceProfile":
    """The same profile moved to a new live viewport.

    The serial, source and adb stay; the normalized pick point stays valid
    because it is a fraction of the frame.  The scale is recomputed from the
    new size.  DPI and rotation are replaced only when the caller read them
    live, so a refresh from `wm size` alone never invents a density.
    """
    return DeviceProfile(
        profile.serial, profile.source, profile.adb,
        int(width), int(height),
        int(dpi) if dpi else profile.dpi,
        int(rotation) if rotation is not None else profile.rotation,
        pick_button=profile.pick_button)


@dataclass(frozen=True)
class ScreenGeometry:
    """One live viewport: pixels, density and Android rotation.

    Normalized coordinates are fractions of the *captured frame*, so the
    conversion is width/height after any rotation has already been applied by
    Android.  DPI is carried for the report and the sanity checks; it does not
    change a fraction, which is what makes the same playstyle work on a 240
    dpi emulator and a 420 dpi phone.
    """

    width: int
    height: int
    dpi: int = 0
    rotation: int = 0

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0:
            raise ValueError("viewport must be positive")
        if self.dpi < 0:
            raise ValueError("dpi cannot be negative")
        if self.rotation not in (0, 1, 2, 3):
            raise ValueError("rotation must be 0, 1, 2 or 3")

    @property
    def resolution(self) -> str:
        return "%dx%d" % (self.width, self.height)

    def point(self, nx: float, ny: float) -> tuple[float, float]:
        """A 0..1 point as this frame's pixels, without clamping."""
        return (float(nx) * self.width, float(ny) * self.height)

    def normalized(self, x: float, y: float) -> tuple[float, float]:
        """A pixel point back to 0..1; outside the frame stays outside."""
        return (float(x) / self.width, float(y) / self.height)

    def rotated(self) -> "ScreenGeometry":
        """The same display after a quarter turn, with the pair swapped."""
        return ScreenGeometry(self.height, self.width, self.dpi,
                              (self.rotation + 1) % 4)



class ProfileError(ValueError):
    """A profile that exists but cannot be trusted."""


def profile_folder(folder: str | None = None) -> str:
    """The profile folder without creating it: reads stay side-effect free."""
    override = os.environ.get("VANTA_PROFILE_DIR", "").strip()
    return folder or override or os.path.join(app_data_dir(), "profiles")


def profile_dir() -> str:
    """The local profile folder, created on first use."""
    path = profile_folder()
    os.makedirs(path, exist_ok=True)
    return path


def profile_name(serial: str) -> str:
    """A stable filename for a serial: `127.0.0.1:16384` has a colon."""
    value = _SAFE.sub("_", (serial or "").strip()).strip("._")
    if not value:
        raise ValueError("a profile needs a serial")
    return value + ".json"


def profile_path(serial: str, folder: str | None = None) -> str:
    return os.path.join(profile_folder(folder), profile_name(serial))


def profile_exists(serial: str, folder: str | None = None) -> bool:
    """True when a saved profile file exists for this serial."""
    try:
        return os.path.isfile(profile_path(serial, folder))
    except (OSError, ValueError):
        return False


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
                 scale: tuple[float, float] | None = None,
                 pick_button: tuple[float, float] | None = None):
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
        self._pick_button = None
        if pick_button is not None:
            try:
                x, y = float(pick_button[0]), float(pick_button[1])
            except (TypeError, ValueError):
                raise ValueError("pick_button must be [x, y]") from None
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError("pick_button is outside the frame")
            self._pick_button = (x, y)

    @property
    def scale(self) -> tuple[float, float]:
        return self._scale

    @property
    def resolution(self) -> str:
        return "%dx%d" % (self.width, self.height)

    @property
    def pick_button(self) -> tuple[float, float] | None:
        return self._pick_button

    def as_dict(self) -> dict:
        data = {
            "schema": SCHEMA,
            "serial": self.serial,
            "source": self.source,
            "adb": self.adb,
            "resolution": {"width": self.width, "height": self.height},
            "dpi": self.dpi,
            "rotation": self.rotation,
            "scale": {"x": self.scale[0], "y": self.scale[1]},
        }
        if self._pick_button is not None:
            data["pick_button"] = list(self._pick_button)
        return data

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
            pick_button=_pick_button(data),
        )


def _pick_button(data) -> tuple[float, float] | None:
    value = data.get("pick_button")
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ProfileError("pick_button must be [x, y]")
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError):
        raise ProfileError("pick_button must be [x, y]") from None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        raise ProfileError("pick_button is outside the frame")
    return (x, y)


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


def save_pick_button(serial: str, point, folder: str | None = None) -> str:
    """Remember the measured SELECT centre in this serial's profile.

    The profile is the device's calibration, so the point stays with the
    resolution that produced it.  A missing profile is an error: inventing
    geometry from a bare point would be a guess.
    """
    profile = load_profile(serial, folder)
    if profile is None:
        raise ProfileError("no profile for %s; run vanta setup" % serial)
    try:
        x, y = float(point[0]), float(point[1])
    except (TypeError, ValueError, IndexError):
        raise ProfileError("pick point must be [x, y]") from None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        raise ProfileError("pick point is outside the frame")
    updated = DeviceProfile(
        profile.serial, profile.source, profile.adb,
        profile.width, profile.height, profile.dpi, profile.rotation,
        profile.scale, pick_button=(x, y))
    return save_profile(updated, folder)


def load_pick_button(serial: str,
                     folder: str | None = None) -> tuple[float, float] | None:
    """The saved SELECT centre for a serial, or None."""
    profile = load_profile(serial, folder)
    return None if profile is None else profile.pick_button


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
