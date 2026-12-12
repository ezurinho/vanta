"""The History index: one small, testable scan of the session JSONL files.

The UI only renders these rows. Keeping the parse and its cache here means the
cache has an owner and can be cleared without rebuilding the Tk app.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict

from .logger import FRAMES_PER_LINE
from .logger import read as read_log
from .modes import get
from .resources import base_dir, logs_dir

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
            "sessions", "seconds", "frames", "size"}:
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


def _log_names(directory: str) -> set | None:
    """The log names in the folder, without stat-ing any of them.

    Windows does not always stamp a directory's mtime when a child is
    deleted, so the folder stamp alone cannot prove the cache is the
    folder. Names are cheap to list and catch an add, delete or rename.
    """
    try:
        with os.scandir(directory) as entries:
            return {item.name for item in entries
                    if item.name.endswith(".jsonl")}
    except OSError:
        return None


def _log_files() -> tuple:
    """Newest first, with one stat per file for the whole scan."""
    directory = logs_dir()
    try:
        folder = os.stat(directory)
    except OSError:
        return None, []
    found = []
    try:
        entries = os.scandir(directory)
    except OSError:
        return folder.st_mtime_ns, []
    with entries:
        for item in entries:
            if not item.name.endswith(".jsonl"):
                continue
            try:
                stat = item.stat(follow_symlinks=False)
            except OSError:
                continue
            found.append((stat.st_mtime_ns, item.path, stat))
    found.sort(reverse=True)
    newest = found[0] if found else None
    state = (folder.st_mtime_ns,
             os.path.basename(newest[1]) if newest else None,
             newest[2].st_mtime_ns if newest else 0,
             newest[2].st_size if newest else 0)
    return state, [(path, stat) for _stamp, path, stat in found]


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
    global _INDEX_DIRTY
    _CACHE[path] = (key, data)
    _CACHE.move_to_end(path)
    _INDEX_DIRTY = True
    while len(_CACHE) > _CACHE_LIMIT:
        _CACHE.popitem(last=False)
    return data


def _entry(path: str, data: dict) -> dict:
    """One History row: the file and what its end record says it did."""
    when = time.localtime(data["mtime"])
    mode = data["mode"]
    if not mode:
        stem = os.path.basename(path)[:-6]
        parts = stem.split("_", 3)
        mode = parts[3] if len(parts) > 3 else stem
    return {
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
    }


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
    totals = {"sessions": 0, "seconds": 0.0, "frames": 0, "size": 0}
    ordered = []
    for path, (_key, data) in _CACHE.items():
        totals["sessions"] += 1
        totals["frames"] += data["frames_real"]
        totals["size"] += data["size"]
        totals["seconds"] += data["seconds"]
        ordered.append((data["mtime"], path, data))
    ordered.sort(reverse=True)
    entries = [_entry(path, data) for _mtime, path, data in ordered[:limit]]
    _remember_summary(totals, entries)
    return entries, totals


def week_average_seconds(entries, now: float | None = None,
                         days: int = 7) -> float | None:
    """Average recorded session length for the last whole days."""
    end = time.time() if now is None else float(now)
    cutoff = end - max(1, int(days)) * 86400
    values = []
    for entry in entries or []:
        when = entry.get("when")
        if when is None:
            continue
        try:
            stamp = time.mktime(when) if isinstance(when, time.struct_time) else float(when)
            seconds = float(entry.get("seconds") or 0.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if stamp >= cutoff and seconds > 0:
            values.append(seconds)
    return sum(values) / len(values) if values else None


HOUR_BANDS = (("00-05", 0, 5), ("06-11", 6, 11),
              ("12-17", 12, 17), ("18-23", 18, 23))


def summarize_hours(entries, now: float | None = None, days: int = 7) -> list:
    """Decided matches by local time band for the last whole days.

    Each row is one six-hour band. A missing result, a draw or a stamp that
    cannot be read is not counted. The four bands always come back, so the
    chart keeps the same shape on a quiet week.
    """
    end = time.time() if now is None else float(now)
    cutoff = end - max(1, int(days)) * 86400
    rows = {label: {"band": label, "wins": 0, "losses": 0}
            for label, _start, _stop in HOUR_BANDS}
    for entry in entries or []:
        result = entry.get("result")
        when = entry.get("when")
        if result not in ("win", "loss") or when is None:
            continue
        try:
            stamp = (time.mktime(when) if isinstance(when, time.struct_time)
                     else float(when))
        except (TypeError, ValueError, OverflowError):
            continue
        if stamp < cutoff:
            continue
        hour = time.localtime(stamp).tm_hour
        for label, start, stop in HOUR_BANDS:
            if start <= hour <= stop:
                rows[label]["wins" if result == "win" else "losses"] += 1
                break
    out = []
    for label, _start, _stop in HOUR_BANDS:
        row = rows[label]
        decided = row["wins"] + row["losses"]
        out.append({**row, "matches": decided,
                    "rate": row["wins"] / decided if decided else None})
    return out


def _ledger_delta(entry):
    """The trophy change as an int, or None when the row cannot count."""
    raw = entry.get("trophy_delta")
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _ledger_stamp(entry):
    """The recorded start as a local timestamp, or None when unreadable."""
    when = entry.get("started") or entry.get("when")
    if isinstance(when, time.struct_time):
        return time.mktime(when)
    if isinstance(when, str):
        try:
            return time.mktime(time.strptime(when[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            return None
    if isinstance(when, (int, float)) and not isinstance(when, bool):
        return float(when)
    return None


def _ledger_days(now: float | None, days: int):
    """The first midnight and the list of day keys in the window."""
    end = time.time() if now is None else float(now)
    today = time.localtime(end)
    first = time.mktime((today.tm_year, today.tm_mon, today.tm_mday,
                         0, 0, 0, 0, 0, -1))
    first -= (max(1, int(days)) - 1) * 86400
    return end, first


def summarize_trophies(rows, now: float | None = None,
                       days: int = 7) -> list:
    """Net trophies for each of the last whole days.

    The farm ledger stores `started` and `trophy_delta` per match. A match
    without a readable delta is not a zero; it is left out. Every day comes
    back, so the chart keeps the same seven columns on a quiet week.
    """
    _end, first = _ledger_days(now, days)
    buckets = []
    by_date = {}
    for offset in range(max(1, int(days))):
        day = time.localtime(first + offset * 86400)
        key = time.strftime("%Y-%m-%d", day)
        row = {"date": key, "label": time.strftime("%d/%m", day),
               "trophies": 0, "matches": 0, "known": False}
        buckets.append(row)
        by_date[key] = row
    for entry in rows or []:
        if not isinstance(entry, dict):
            continue
        delta = _ledger_delta(entry)
        stamp = _ledger_stamp(entry)
        if delta is None or stamp is None:
            continue
        key = time.strftime("%Y-%m-%d", time.localtime(stamp))
        row = by_date.get(key)
        if row is None:
            continue
        row["trophies"] += delta
        row["matches"] += 1
        row["known"] = True
    return buckets


def trophy_hour_rows(rows, now: float | None = None, days: int = 7) -> list:
    """Net trophies by local hour for each of the last whole days.

    Each day has 24 cells. The cell keeps the net change and the number of
    matches that moved it. `known` is false when no readable match landed
    there, so the heatmap can paint it as empty instead of zero.
    """
    _end, first = _ledger_days(now, days)
    out = []
    by_date = {}
    for offset in range(max(1, int(days))):
        day = time.localtime(first + offset * 86400)
        key = time.strftime("%Y-%m-%d", day)
        hours = [{"hour": hour, "trophies": 0, "matches": 0,
                  "known": False} for hour in range(24)]
        row = {"date": key, "label": time.strftime("%d/%m", day),
               "hours": hours, "trophies": 0, "known": False}
        out.append(row)
        by_date[key] = row
    for entry in rows or []:
        if not isinstance(entry, dict):
            continue
        delta = _ledger_delta(entry)
        stamp = _ledger_stamp(entry)
        if delta is None or stamp is None:
            continue
        key = time.strftime("%Y-%m-%d", time.localtime(stamp))
        row = by_date.get(key)
        if row is None:
            continue
        cell = row["hours"][time.localtime(stamp).tm_hour]
        cell["trophies"] += delta
        cell["matches"] += 1
        cell["known"] = True
        row["trophies"] += delta
        row["known"] = True
    return out


def summarize_brawlers(entries, now: float | None = None, days: int = 7,
                       limit: int = 5) -> list:
    """Decided matches by brawler for the last whole days.

    A missing brawler or an unknown result is not counted. The list is sorted
    by matches, then wins, so the most played brawler comes first.
    """
    end = time.time() if now is None else float(now)
    cutoff = end - max(1, int(days)) * 86400
    rows = {}
    for entry in entries or []:
        brawler = entry.get("brawler")
        result = entry.get("result")
        when = entry.get("when")
        if not isinstance(brawler, str) or not brawler.strip():
            continue
        if result not in ("win", "loss") or when is None:
            continue
        try:
            stamp = (time.mktime(when) if isinstance(when, time.struct_time)
                     else float(when))
        except (TypeError, ValueError, OverflowError):
            continue
        if stamp < cutoff:
            continue
        row = rows.setdefault(brawler.strip().lower(),
                              {"brawler": brawler.strip().lower(),
                               "wins": 0, "losses": 0})
        row["wins" if result == "win" else "losses"] += 1
    out = []
    for row in rows.values():
        decided = row["wins"] + row["losses"]
        out.append({**row, "matches": decided,
                    "rate": row["wins"] / decided if decided else None})
    out.sort(key=lambda row: (-row["matches"], -row["wins"], row["brawler"]))
    return out[:max(1, int(limit))]


def _cached_entries() -> list:
    """Every parsed log as a History row, once per open."""
    _load_index()
    entries = []
    for path, (_key, data) in _CACHE.items():
        try:
            entries.append(_entry(path, data))
        except (KeyError, TypeError, ValueError):
            continue
    return entries


def week_brawler_rows(now: float | None = None, days: int = 7,
                      limit: int = 5) -> list:
    """Read the indexed session logs and summarize the last days.

    The History page calls this after its scan. The index holds every parsed
    log, so the card does not read the folder again.
    """
    return summarize_brawlers(_cached_entries(), now=now, days=days, limit=limit)


def week_hour_rows(now: float | None = None, days: int = 7) -> list:
    """Decided matches by time band from the same indexed logs."""
    return summarize_hours(_cached_entries(), now=now, days=days)


def _trophy_ledger_path() -> str:
    """The farm ledger, in the data folder or beside a development checkout."""
    candidates = [
        os.path.join(logs_dir(), "farm-matches.jsonl"),
        os.path.join(base_dir(), "logs", "farm-matches.jsonl"),
    ]
    existing = []
    for path in candidates:
        try:
            existing.append((os.stat(path).st_mtime, path))
        except OSError:
            continue
    if existing:
        return max(existing)[1]
    return candidates[0]


def _read_trophy_ledger(path: str) -> list:
    """Read the JSONL farm ledger and keep the dict rows."""
    rows = []
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        return []
    return rows


def week_trophy_rows(now: float | None = None, days: int = 7,
                     path: str | None = None) -> list:
    """Read the farm ledger and total trophies for each of the last days."""
    target = path or _trophy_ledger_path()
    return summarize_trophies(_read_trophy_ledger(target), now=now, days=days)


def week_trophy_hour_rows(now: float | None = None, days: int = 7,
                          path: str | None = None) -> list:
    """Read the farm ledger and total trophies by hour for each day."""
    target = path or _trophy_ledger_path()
    return trophy_hour_rows(_read_trophy_ledger(target), now=now, days=days)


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
                and _log_names(directory) == cached_names):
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
        state, files = _log_files()
        totals = {"sessions": 0, "seconds": 0.0, "frames": 0, "size": 0}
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
