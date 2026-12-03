"""The History index: one small, testable scan of the session JSONL files.

The UI only renders these rows. Keeping the parse and its cache here means the
cache has an owner and can be cleared without rebuilding the Tk app.
"""
from __future__ import annotations

import glob
import os
import time

from .logger import FRAMES_PER_LINE
from .logger import read as read_log
from .modes import get
from .resources import logs_dir

# Parsing a JSONL only once per file keeps History responsive after an
# overnight run. The key is (mtime_ns, size), so a rewritten file is re-read.
_CACHE: dict = {}


def clear_cache() -> None:
    """Drop the parse cache (tests and a data-folder switch)."""
    _CACHE.clear()


def _log_files() -> list:
    """Newest first, tolerating a file deleted while the page is opening."""
    found = []
    for path in glob.glob(os.path.join(logs_dir(), "*.jsonl")):
        try:
            found.append((os.path.getmtime(path), path))
        except OSError:
            continue
    found.sort(reverse=True)
    return [path for _mtime, path in found]


def _scan_log(path: str) -> dict:
    """Read one JSONL once; cache it until the file is rewritten."""
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _CACHE.get(path)
    if cached and cached[0] == key:
        return cached[1]
    frames = 0
    first = last = None
    mode = None
    end = {}
    for record in read_log(path):
        if not isinstance(record, dict):
            continue
        if record.get("end"):
            # The last line is the session's record, not one more frame.
            end = record
            continue
        frames += 1
        stamp = record.get("t")
        if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
            first = stamp if first is None else first
            last = stamp
        if mode is None and isinstance(record.get("mode"), str):
            mode = record["mode"]
    data = {
        "size": stat.st_size,
        "frames": frames,
        "seconds": (last - first) if (first is not None and last is not None) else 0.0,
        "mode": mode or end.get("mode"),
        "mtime": stat.st_mtime,
        "result": end.get("result"),
        "brawler": end.get("brawler") if isinstance(end.get("brawler"), str) else None,
        "goals": int(end.get("goals") or 0),
        "kills": int(end.get("kills") or 0),
        "deaths": int(end.get("deaths") or 0),
        "failed": bool(end.get("failed")),
        "damage": int(round(float(end.get("damage") or 0.0))),
        # The engine counts every frame; a log holds one line in three, and the
        # older ones carry no record: the rate is their length.
        "frames_real": (int(end["frames"]) if end.get("frames")
                        else frames * FRAMES_PER_LINE),
    }
    _CACHE[path] = (key, data)
    return data


def scan_history(limit: int = 8) -> tuple:
    """Sessions on disk, newest first, plus the totals for the header."""
    files = _log_files()
    totals = {"sessions": len(files), "seconds": 0.0, "frames": 0, "size": 0}
    entries = []
    # The cache makes the first scan after a restart the only expensive one;
    # scanning every file keeps the header totals consistent with SESSIONS.
    for path in files:
        try:
            data = _scan_log(path)
        except (OSError, ValueError):
            continue
        totals["frames"] += data["frames_real"]
        totals["size"] += data["size"]
        totals["seconds"] += data["seconds"]
        if len(entries) >= limit:
            continue
        when = time.localtime(data["mtime"])
        mode = data["mode"]
        if not mode:
            stem = os.path.basename(path)[:-6]
            parts = stem.split("_", 3)
            mode = parts[3] if len(parts) > 3 else stem
        entries.append({
            "path": path,
            "mode": get(str(mode)).name,
            "when": when,
            "time": time.strftime("%H:%M", when),
            "seconds": data["seconds"],
            "size": data["size"],
            "result": data["result"],
            "brawler": data["brawler"],
            "goals": data["goals"],
            "kills": data["kills"],
            "deaths": data["deaths"],
            "failed": data["failed"],
            "damage": data["damage"],
            "frames": data["frames_real"],
        })
    return entries, totals
