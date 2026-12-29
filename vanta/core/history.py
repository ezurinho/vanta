"""The History index: one small, testable scan of the session JSONL files.

The UI only renders these rows. Keeping the parse and its cache here means the
cache has an owner and can be cleared without rebuilding the Tk app.
"""
from __future__ import annotations

import json
import math
import os
import threading
from collections import OrderedDict

from .history_files import log_files, log_names
from .history_rows import history_entry as _entry
from .logger import FRAMES_PER_LINE
from .logger import read as read_log
from .resources import logs_dir

# Parsing a JSONL only once per file keeps History responsive after an
# overnight run. The key is (mtime_ns, size), so a rewritten file is re-read.
# The cache is bounded, but the bound covers the data folder this machine
# keeps (about 7,450 logs): 64 entries made every second scan read every
# file again, so the warm path was no warmer than the cold one.
_CACHE: OrderedDict = OrderedDict()
_CACHE_LIMIT = 8192
# A per-file index on disk: parsing thousands of old logs was paid on every
# app start, and 7,600 logs cost 25 s of CPU even though the page paints off
# the Tk thread. The index is keyed by the same mtime+size as the memory
# cache, so a grown or rewritten log is the only one read again.
_INDEX_DIR_NAME = ".vanta-index"
_INDEX_FILE_NAME = "history.json"
# The first index sat beside the logs; keeping that read means an update
# reuses its 7,600 parses instead of paying the 30 s cold scan again.
_LEGACY_INDEX_NAME = ".vanta-history.json"
_INDEX_VERSION = 1
_INDEX_DIR = None
_INDEX_DIRTY = False
# The folder's own mtime and the newest log's key: when both are unchanged,
# nothing was added, deleted or appended, so the saved totals are still what
# this app wrote and a page open is a cache read instead of 7,600 stat calls.
# The fast path trusts VANTA as the only writer: a log edited by another
# program keeps its old stamp until a scan the folder's change triggers.
_INDEX_STATE = None
# The complete totals and the newest rows' file names: a page open with no
# change reads these instead of walking every cached file again.
_INDEX_TOTALS = None
_INDEX_LATEST = []
# The app's warm-up and the History page's worker both ask for the index at
# startup. One lock means the second one waits for the first and then reads
# the cache, instead of parsing the same thousands of files a second time.
_SCAN_LOCK = threading.Lock()


def index_state():
    """The folder stamp the cached entry snapshot belongs to."""
    return _INDEX_STATE


def clear_cache() -> None:
    """Drop the parse cache (tests and a data-folder switch)."""
    global _INDEX_DIR, _INDEX_DIRTY, _INDEX_STATE, _INDEX_TOTALS, _INDEX_LATEST
    with _SCAN_LOCK:
        _CACHE.clear()
        _INDEX_DIR = None
        _INDEX_DIRTY = False
        _INDEX_STATE = None
        _INDEX_TOTALS = None
        _INDEX_LATEST = []


def _index_path() -> str:
    """The saved index in its own folder under the logs.

    Writing it beside the logs changed the logs folder's own mtime, which
    looked exactly like an added log: the next open scanned 7,600 files and
    called the index stale every time. A file inside its own folder changes
    only that folder.
    """
    return os.path.join(logs_dir(), _INDEX_DIR_NAME, _INDEX_FILE_NAME)


def _make_index_dir() -> None:
    try:
        os.makedirs(os.path.join(logs_dir(), _INDEX_DIR_NAME),
                    exist_ok=True)
    except OSError:
        pass


def _load_index() -> None:
    """Read the last run's per-file index once for this folder."""
    global _INDEX_DIR, _INDEX_DIRTY, _INDEX_STATE, _INDEX_TOTALS, _INDEX_LATEST
    directory = logs_dir()
    if directory == _INDEX_DIR:
        return
    _CACHE.clear()
    _INDEX_DIR = directory
    _INDEX_DIRTY = False
    _INDEX_STATE = None
    _INDEX_TOTALS = None
    _INDEX_LATEST = []
    saved = None
    for path in (_index_path(),
                 os.path.join(directory, _LEGACY_INDEX_NAME)):
        try:
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(saved, dict) and saved.get("version") == _INDEX_VERSION:
            break
        saved = None
    _make_index_dir()
    if saved is None:
        return
    files = saved.get("files")
    if not isinstance(files, dict):
        return
    state = saved.get("state")
    if (isinstance(state, list) and len(state) == 4
            and isinstance(state[0], int) and isinstance(state[1], str)):
        _INDEX_STATE = tuple(state)
    totals = saved.get("totals")
    if isinstance(totals, dict) and set(totals) == {
            "sessions", "seconds", "frames", "size", "damaged"}:
        _INDEX_TOTALS = totals
    latest = saved.get("latest")
    if (isinstance(latest, list)
            and all(isinstance(name, str) for name in latest)):
        _INDEX_LATEST = latest
    for name, item in files.items():
        if not isinstance(name, str) or not isinstance(item, list):
            continue
        if len(item) != 3 or not isinstance(item[2], dict):
            continue
        path = os.path.join(directory, name)
        _CACHE[path] = ((item[0], item[1]), item[2])


def _write_index() -> None:
    """Store every parsed log for the next start; a full disk is no error."""
    global _INDEX_DIRTY
    if not _INDEX_DIRTY:
        return
    files = {}
    for path, (key, data) in _CACHE.items():
        files[os.path.basename(path)] = [key[0], key[1], data]
    _make_index_dir()
    target = _index_path()
    temporary = target + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as fh:
            json.dump({"version": _INDEX_VERSION,
                       "state": list(_INDEX_STATE) if _INDEX_STATE else None,
                       "totals": _INDEX_TOTALS,
                       "latest": _INDEX_LATEST,
                       "files": files}, fh, separators=(",", ":"))
        os.replace(temporary, target)
    except OSError:
        try:
            os.remove(temporary)
        except OSError:
            pass
        return
    _INDEX_DIRTY = False


def _scan_log(path: str, stat=None) -> dict:
    """Read one JSONL once; cache it until the file is rewritten."""
    if stat is None:
        stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _CACHE.get(path)
    if cached and cached[0] == key:
        _CACHE.move_to_end(path)
        return cached[1]
    # The page is off the Tk thread, so one exact scan is the only owner
    # of the parse: a second, faster scanner could drop or invent a torn
    # line and show totals the full scan would not.
    return _scan_full(path, stat)


def _stored_int(value):
    """A stored whole number, or None when the field is not one.

    `json.loads` accepts `Infinity` and `NaN` outside the JSON spec, and
    `int(inf)` raises OverflowError. A text or non-finite count in one end
    record must not take the whole History scan with it.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or not float(value).is_integer():
        return None
    return int(value)


def _scan_full(path: str, stat: os.stat_result) -> dict:
    """The one exact scan: every line, every skipped torn record."""
    key = (stat.st_mtime_ns, stat.st_size)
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
    damaged: list[str] = []
    counts = {}
    for name in ("goals", "kills", "deaths"):
        raw = end.get(name)
        if raw is None:
            counts[name] = 0
            continue
        value = _stored_int(raw)
        if value is None:
            damaged.append(name)
            value = 0
        counts[name] = value
    raw_damage = end.get("damage")
    damage = 0
    if raw_damage is not None:
        if (isinstance(raw_damage, bool)
                or not isinstance(raw_damage, (int, float))
                or not math.isfinite(raw_damage)):
            damaged.append("damage")
        else:
            damage = int(round(float(raw_damage)))
    frames_real = frames * FRAMES_PER_LINE
    raw_frames = end.get("frames")
    if raw_frames not in (None, 0):
        value = _stored_int(raw_frames)
        if value is None or value < 0:
            damaged.append("frames")
        else:
            frames_real = value
    data = {
        "size": stat.st_size,
        "frames": frames,
        "seconds": (last - first) if (first is not None and last is not None) else 0.0,
        "mode": mode or end.get("mode"),
        "mtime": stat.st_mtime,
        "result": end.get("result"),
        "brawler": end.get("brawler") if isinstance(end.get("brawler"), str) else None,
        "goals": counts["goals"],
        "kills": counts["kills"],
        "deaths": counts["deaths"],
        "failed": bool(end.get("failed")),
        "damage": damage,
        # The engine counts every frame; a log holds one line in three, and the
        # older ones carry no record: the rate is their length.
        "frames_real": frames_real,
        "damaged": damaged,
    }
    global _INDEX_DIRTY
    _CACHE[path] = (key, data)
    _CACHE.move_to_end(path)
    _INDEX_DIRTY = True
    while len(_CACHE) > _CACHE_LIMIT:
        _CACHE.popitem(last=False)
    return data


def _stored_summary(limit: int):
    """The saved totals and newest rows, when they can answer a page."""
    if _INDEX_TOTALS is None or len(_INDEX_LATEST) < limit:
        return None
    directory = logs_dir()
    entries = []
    for name in _INDEX_LATEST[:limit]:
        cached = _CACHE.get(os.path.join(directory, name))
        if cached is None:
            return None
        entries.append(_entry(os.path.join(directory, name), cached[1]))
    return entries, dict(_INDEX_TOTALS)


def _forget_summary() -> None:
    """A partial or changed scan must not leave an old header behind."""
    global _INDEX_TOTALS, _INDEX_LATEST
    _INDEX_TOTALS = None
    _INDEX_LATEST = []


def _remember_summary(totals: dict, entries: list) -> None:
    """Save what a page reads most, so the next open need not walk files."""
    global _INDEX_TOTALS, _INDEX_LATEST, _INDEX_DIRTY
    names = [os.path.basename(entry["path"]) for entry in entries]
    if _INDEX_TOTALS != totals or _INDEX_LATEST != names:
        _INDEX_TOTALS = dict(totals)
        _INDEX_LATEST = names
        _INDEX_DIRTY = True


def _summary(limit: int) -> tuple:
    """Header totals and newest rows from the completed cached index."""
    stored = _stored_summary(limit)
    if stored is not None:
        return stored
    totals = {"sessions": 0, "seconds": 0.0, "frames": 0, "size": 0,
              "damaged": 0}
    ordered = []
    for path, (_key, data) in _CACHE.items():
        totals["sessions"] += 1
        totals["frames"] += data["frames_real"]
        totals["size"] += data["size"]
        totals["seconds"] += data["seconds"]
        if data.get("damaged"):
            totals["damaged"] += 1
        ordered.append((data["mtime"], path, data))
    ordered.sort(reverse=True)
    entries = [_entry(path, data) for _mtime, path, data in ordered[:limit]]
    _remember_summary(totals, entries)
    return entries, totals


def scan_history(limit: int = 8, cancel=None) -> tuple:
    """Sessions on disk, newest first, plus the totals for the header.

    `cancel` lets the History page stop the scan when it hides: the page is
    one section of the app, and reading thousands of files must not keep the
    CPU busy in every other section. Completed files stay in the index, so
    the next open resumes where this one stopped instead of starting over.
    """
    global _INDEX_DIRTY, _INDEX_STATE
    with _SCAN_LOCK:
        _load_index()
        directory = logs_dir()
        try:
            folder_mtime = os.stat(directory).st_mtime_ns
        except OSError:
            folder_mtime = None
        # The folder and its newest log are the two things a new open can
        # change. When neither moved, the saved index is still the disk,
        # and reading 7,600 stats or 7,600 JSONL files would say nothing
        # the index does not already say.
        cached_names = {os.path.basename(path) for path in _CACHE}
        if (_INDEX_STATE is not None
                and folder_mtime == _INDEX_STATE[0]
                and log_names(directory) == cached_names):
            newest_name = _INDEX_STATE[1]
            if newest_name is None:
                return _summary(limit)
            newest_path = os.path.join(directory, newest_name)
            try:
                newest = os.stat(newest_path)
            except OSError:
                pass
            else:
                if (newest.st_mtime_ns, newest.st_size) == (
                        _INDEX_STATE[2], _INDEX_STATE[3]):
                    return _summary(limit)
                # A live match appends to the newest log while History stays
                # open. The folder did not add a file: only this one has
                # changed, so scan it instead of all 7,600.
                try:
                    _scan_log(newest_path, newest)
                except (OSError, ValueError):
                    pass
                else:
                    _INDEX_STATE = (folder_mtime, newest_name,
                                    newest.st_mtime_ns, newest.st_size)
                    _INDEX_DIRTY = True
                    _forget_summary()
                    entries, totals = _summary(limit)
                    _write_index()
                    return entries, totals
        state, files = log_files(directory)
        totals = {"sessions": 0, "seconds": 0.0, "frames": 0, "size": 0,
                  "damaged": 0}
        entries = []
        keep = set()
        # The header counts the files that were actually read, not the ones
        # that disappeared or failed mid-scan.
        for path, stat in files:
            if cancel is not None and cancel():
                # The index stays usable but incomplete: it must not claim
                # its totals are the whole folder's on the next open.
                _INDEX_STATE = None
                _forget_summary()
                _INDEX_DIRTY = True
                _write_index()
                return entries, totals
            try:
                data = _scan_log(path, stat)
            except (OSError, ValueError):
                continue
            keep.add(path)
            totals["sessions"] += 1
            totals["frames"] += data["frames_real"]
            totals["size"] += data["size"]
            totals["seconds"] += data["seconds"]
            if data.get("damaged"):
                totals["damaged"] += 1
            if len(entries) < limit:
                entries.append(_entry(path, data))
        # A deleted log must leave the totals with it, not only the folder
        # list: the index is the folder, not a history of every file ever
        # seen.
        for stale in set(_CACHE) - keep:
            _CACHE.pop(stale, None)
            _INDEX_DIRTY = True
        if _INDEX_STATE != state:
            _INDEX_DIRTY = True
        _INDEX_STATE = state
        _remember_summary(totals, entries)
        _write_index()
        return entries, totals


from .history_week import (  # noqa: E402  (the week helpers read this module's cache)
    best_brawler,
    best_trophy_weekday,
    farm_ledger_rows,
    recent_form,
    summarize_brawlers,
    summarize_hours,
    summarize_modes,
    summarize_trophies,
    summarize_trophy_drawdown,
    summarize_trophy_underwater,
    today_week_seconds,
    trophy_brawler_rows,
    trophy_hour_rows,
    trophy_weekday_rows,
    week_brawler_rows,
    week_brief,
    week_hour_rows,
    week_mode_rows,
    week_recent_form,
    week_records,
    week_streaks,
    week_trophy_brawler_rows,
    week_trophy_drawdown,
    week_trophy_hour_rows,
    week_trophy_rows,
    week_trophy_weekday_rows,
    week_win_trend,
    week_win_weekday_rows,
    win_trend,
    worst_trophy_weekday,
)

__all__ = [
    "clear_cache", "scan_history", "summarize_brawlers", "summarize_hours",
    "summarize_modes", "summarize_trophies", "summarize_trophy_drawdown",
    "summarize_trophy_underwater", "today_week_seconds",
    "trophy_brawler_rows", "trophy_hour_rows", "trophy_weekday_rows",
    "best_brawler", "farm_ledger_rows",
    "best_trophy_weekday", "worst_trophy_weekday", "recent_form",
    "week_brawler_rows", "week_brief", "week_hour_rows", "week_mode_rows",
    "week_recent_form", "week_records", "week_streaks", "week_trophy_drawdown",
    "week_trophy_brawler_rows", "week_trophy_hour_rows", "week_trophy_rows",
    "week_trophy_weekday_rows", "week_win_trend", "week_win_weekday_rows",
    "win_trend",
]
