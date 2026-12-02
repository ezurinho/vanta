"""Where bundled files live, in development and inside the .exe."""
from __future__ import annotations

import json
import os
import shutil
import sys

from .modes import DEFAULT_MODE

APP_DIR = "Vanta"
# Every name this folder has had. A rename keeps the settings, the learning
# file and the recorded sessions: dropping them would look like a fresh
# install to someone who has played for months.
LEGACY_APP_DIRS = ("Wraith", "BrawlWraith")

SETTINGS_DEFAULTS = {
    "mode": DEFAULT_MODE,
    "playstyle": "universal.pyla",
    "record": True,
    "auto_next": True,
    "autopick": True,
    "pinned": "",
    "language": "es",
}

# The last settings write that failed, for the Settings page. A failed write
# used to be swallowed: the user changed a setting, the disk said no, and the
# app looked like it had saved.
LAST_SAVE_ERROR: str | None = None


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
    _migrate_legacy(path)
    os.makedirs(path, exist_ok=True)
    return path


def _migrate_legacy(target: str) -> None:
    """Copy a previous install's folder across on first run. Copy, not move:
    if anything goes wrong the old data is still there."""
    if os.path.isdir(target):
        return
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    for name in LEGACY_APP_DIRS:
        old = os.path.join(base, name)
        if not os.path.isdir(old):
            continue
        try:
            shutil.copytree(old, target, dirs_exist_ok=True)
        except OSError:
            continue
        return


def logs_dir() -> str:
    """Where match recordings go. Not the cwd: that depends on where the exe
    was launched from and is often not writable."""
    path = os.path.join(app_data_dir(), "logs")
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
    if isinstance(stored.get("auto_next"), bool):
        data["auto_next"] = stored["auto_next"]
    if isinstance(stored.get("autopick"), bool):
        data["autopick"] = stored["autopick"]
    if isinstance(stored.get("pinned"), str):
        data["pinned"] = stored["pinned"]
    if isinstance(stored.get("language"), str) and stored["language"]:
        data["language"] = stored["language"]
    return data


def save_settings(data: dict) -> bool:
    """Atomic: a crash mid-write must not leave an unreadable settings file.

    Returns False and records LAST_SAVE_ERROR when the write fails. Losing the
    settings silently was worse than a visible warning on the Settings page.
    """
    global LAST_SAVE_ERROR
    payload = {key: data.get(key, default) for key, default in SETTINGS_DEFAULTS.items()}
    tmp = None
    try:
        path = settings_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        os.replace(tmp, path)
    except OSError as exc:
        LAST_SAVE_ERROR = "settings: %s" % exc
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False
    LAST_SAVE_ERROR = None
    return True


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
