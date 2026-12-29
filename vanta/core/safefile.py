"""Crash-safe JSON files: atomic write, last-good backup and recovery.

Small app files (settings, learning, playstyle options) are written on every
change. A crash or a full disk must never leave a half file that reads as an
empty default, and a damaged file must not throw away the last good copy.
Every write goes to a temporary file in the same folder and replaces the real
file in one step; the previous good file is kept as ``<name>.bak``. When the
real file cannot be read, the backup is used and the broken file is copied to
``<name>.corrupt`` so nothing is lost.

Nothing here imports Tk, captures a frame or touches the network.
"""
from __future__ import annotations

import json
import os

STATUS_OK = "ok"
STATUS_MISSING = "missing"
STATUS_RECOVERED = "recovered"
STATUS_CORRUPT = "corrupt"

BACKUP_SUFFIX = ".bak"
CORRUPT_SUFFIX = ".corrupt"


def backup_path(path: str) -> str:
    """The last good copy kept beside `path`."""
    return path + BACKUP_SUFFIX


def corrupt_path(path: str) -> str:
    """Where a damaged file is copied so nothing is lost."""
    return path + CORRUPT_SUFFIX


def _read_bytes(path: str) -> bytes | None:
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def _parse(raw: bytes, expect=None):
    data = json.loads(raw.decode("utf-8"))
    if expect is not None and not isinstance(data, expect):
        raise ValueError("JSON value is not the expected type")
    return data


def _valid(raw: bytes, expect=None) -> bool:
    try:
        _parse(raw, expect)
    except (UnicodeDecodeError, ValueError):
        return False
    return True


def _write_atomic(path: str, payload: bytes) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _keep_corrupt(path: str, raw: bytes) -> None:
    target = corrupt_path(path)
    tmp = target + ".tmp"
    try:
        with open(tmp, "wb") as handle:
            handle.write(raw)
        os.replace(tmp, target)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _recover(path: str, raw: bytes, expect):
    backup_raw = _read_bytes(backup_path(path))
    if backup_raw is None or not _valid(backup_raw, expect):
        if raw:
            _keep_corrupt(path, raw)
        return None, STATUS_CORRUPT
    data = _parse(backup_raw, expect)
    if raw:
        _keep_corrupt(path, raw)
    try:
        _write_atomic(path, backup_raw)
    except OSError:
        pass
    return data, STATUS_RECOVERED


def read_json(path: str, backup: bool = True, expect=None):
    """Read `path` as JSON and return `(data, status)`.

    `status` is `ok`, `missing`, `recovered` (the file was damaged and the
    `.bak` copy was restored) or `corrupt` (no usable copy). With `expect`
    set, a JSON value of another type counts as damaged too.
    """
    if not os.path.exists(path):
        return None, STATUS_MISSING
    raw = _read_bytes(path)
    if raw is not None and _valid(raw, expect):
        return _parse(raw, expect), STATUS_OK
    if backup:
        return _recover(path, raw or b"", expect)
    if raw:
        _keep_corrupt(path, raw)
    return None, STATUS_CORRUPT


def write_json(path: str, data, *, backup: bool = True,
               sort_keys: bool = False) -> None:
    """Write `data` atomically and keep the previous good file as `.bak`.

    The backup is written only from a file that still parses as JSON, so a
    damaged file can never replace the last good copy. Raises OSError when
    the disk refuses the write and leaves no `.tmp` file behind.
    """
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    text = json.dumps(data, indent=2, sort_keys=sort_keys)
    if backup:
        current = _read_bytes(path)
        if current is not None and _valid(current):
            bak = backup_path(path)
            bak_tmp = bak + ".tmp"
            try:
                with open(bak_tmp, "wb") as handle:
                    handle.write(current)
                os.replace(bak_tmp, bak)
            except OSError:
                try:
                    os.remove(bak_tmp)
                except OSError:
                    pass
    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as handle:
            handle.write((text + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
