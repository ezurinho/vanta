"""One file with the settings, the learning and the playstyle options.

Alyp and PylaAI keep a profile the user can move between machines. VANTA
keeps its data in three small JSON files under the app data folder; this
module packs them into one backup file and restores them from it. Nothing
here touches the network, Tk or a device.
"""
from __future__ import annotations

import json
import os
import time

from .. import __version__
from . import resources
from .playstyle_options import options_path

MARKER = "vanta_backup"
VERSION = 1
PREFIX = "vanta-backup-"


def learning_path() -> str:
    """Where the learning file lives, beside the settings."""
    return os.path.join(resources.app_data_dir(), "learning.json")


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def collect() -> dict:
    """The settings, the learning and the playstyle options as one dict."""
    return {
        MARKER: VERSION,
        "version": __version__,
        "created": time.time(),
        "settings": resources.load_settings(),
        "learning": _read_json(learning_path()),
        "playstyle_options": _read_json(options_path()),
    }


def backup_name(stamp=None) -> str:
    """`vanta-backup-YYYYMMDD-HHMMSS.json` for a timestamp."""
    when = time.localtime(time.time() if stamp is None else stamp)
    return PREFIX + time.strftime("%Y%m%d-%H%M%S", when) + ".json"


def export_backup(path: str | None = None, directory: str | None = None) -> str:
    """Write one backup file and return its path.

    With no path the file lands in the logs folder under a timestamped
    name. The write is atomic: a crash never leaves half a backup.
    """
    if path is None:
        folder = directory or resources.logs_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, backup_name())
    data = collect()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    os.replace(tmp, path)
    return path


def read_backup(path: str) -> dict:
    """Read and check a backup file; raise ValueError with a plain reason."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as error:
        raise ValueError("cannot read %s: %s" % (path, error)) from error
    except ValueError as error:
        raise ValueError("not a VANTA backup: %s" % path) from error
    if not isinstance(data, dict) or data.get(MARKER) != VERSION:
        raise ValueError("not a VANTA backup: %s" % path)
    if not isinstance(data.get("settings"), dict):
        raise ValueError("bad backup: no settings")
    return data


def apply_backup(data: dict) -> dict:
    """Write the backup's settings, learning and options back to disk."""
    if not isinstance(data, dict) or data.get(MARKER) != VERSION:
        raise ValueError("not a VANTA backup")
    settings = data.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("bad backup: no settings")
    if not resources.save_settings(dict(settings)):
        raise ValueError("could not save the settings file")
    written = {"settings": True, "learning": False, "playstyle_options": False}
    for key, path in (("learning", learning_path()),
                      ("playstyle_options", options_path())):
        value = data.get(key)
        if not isinstance(value, dict):
            continue
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(value, handle, indent=2)
            os.replace(tmp, path)
        except OSError as error:
            raise ValueError("could not write %s: %s" % (key, error)) from error
        written[key] = True
    return written


def import_backup(path: str) -> dict:
    """Read a backup file and apply it; returns what was written."""
    return apply_backup(read_backup(path))


def latest_backup(directory: str | None = None) -> str | None:
    """The newest backup file in the logs folder, or None."""
    folder = directory or resources.logs_dir()
    try:
        names = [name for name in os.listdir(folder)
                 if name.startswith(PREFIX) and name.endswith(".json")]
    except OSError:
        return None
    if not names:
        return None
    paths = [os.path.join(folder, name) for name in names]
    return max(paths, key=lambda path: (os.path.getmtime(path), path))
