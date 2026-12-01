"""Where bundled files live, in development and inside the .exe."""
from __future__ import annotations

import json
import os
import sys

from .modes import DEFAULT_MODE

APP_DIR = "Wraith"
LEGACY_APP_DIR = "BrawlWraith"

SETTINGS_DEFAULTS = {
    "mode": DEFAULT_MODE,
    "playstyle": "universal.pyla",
    "record": True,
    "autopick": True,
    "pinned": "",
}


def base_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def asset_path(*parts) -> str:
    return os.path.join(base_dir(), *parts)


def playstyle_path(name: str = "universal.pyla") -> str:
    return asset_path("playstyles", name)


def app_data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_DIR)
    os.makedirs(path, exist_ok=True)
    return path


def _migrate_legacy_logs(target: str) -> None:
    """A rename, once: sessions recorded before the app was called Wraith."""
    if os.path.isdir(target):
        return
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    old = os.path.join(base, LEGACY_APP_DIR, "logs")
    if os.path.isdir(old):
        try:
            os.replace(old, target)
        except OSError:
            pass


def logs_dir() -> str:
    """Where match recordings go. Not the cwd: that depends on where the exe
    was launched from and is often not writable."""
    path = os.path.join(app_data_dir(), "logs")
    _migrate_legacy_logs(path)
    os.makedirs(path, exist_ok=True)
    return path


def settings_path() -> str:
    return os.path.join(app_data_dir(), "settings.json")


def load_settings() -> dict:
    data = dict(SETTINGS_DEFAULTS)
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            stored = json.load(fh)
    except (OSError, ValueError):
        return data
    if not isinstance(stored, dict):
        return data
    if isinstance(stored.get("mode"), str) and stored["mode"]:
        data["mode"] = stored["mode"]
    if isinstance(stored.get("playstyle"), str) and stored["playstyle"]:
        data["playstyle"] = stored["playstyle"]
    if isinstance(stored.get("record"), bool):
        data["record"] = stored["record"]
    if isinstance(stored.get("autopick"), bool):
        data["autopick"] = stored["autopick"]
    if isinstance(stored.get("pinned"), str):
        data["pinned"] = stored["pinned"]
    return data


def save_settings(data: dict) -> None:
    """Atomic: a crash mid-write must not leave an unreadable settings file."""
    path = settings_path()
    tmp = path + ".tmp"
    payload = {key: data.get(key, default) for key, default in SETTINGS_DEFAULTS.items()}
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def playstyles_dirs() -> list:
    """Bundled first, then the folder a user can drop their own into."""
    user = os.path.join(app_data_dir(), "playstyles")
    try:
        os.makedirs(user, exist_ok=True)
    except OSError:
        pass
    return [playstyle_path(""), user]


def resolve_playstyle(value: str) -> str:
    """Absolute path if it exists, then bundled by name, then the default."""
    if not value:
        value = "universal.pyla"
    if os.path.isabs(value) and os.path.isfile(value):
        return value
    for folder in playstyles_dirs():
        candidate = os.path.join(folder, os.path.basename(value))
        if os.path.isfile(candidate):
            return candidate
    fallback = playstyle_path("universal.pyla")
    if os.path.isfile(fallback):
        return fallback
    for folder in playstyles_dirs():
        for name in sorted(os.listdir(folder)):
            if name.endswith(".pyla"):
                return os.path.join(folder, name)
    return fallback
