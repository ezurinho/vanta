"""Weekly History totals, kept apart from the file scan and its cache."""
from __future__ import annotations

import json
import math
import os
import time

from .brawlers import BY_ID
from .resources import base_dir, logs_dir
from .trophygoal import day_net

HOUR_BANDS = (("00-05", 0, 5), ("06-11", 6, 11),
              ("12-17", 12, 17), ("18-23", 18, 23))
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_ENTRY_CACHE = None
_ENTRY_CACHE_KEY = None
# None means "use the live cache in history". Tests replace it with a dict.
_CACHE = None


def _load_index():
    """Load the history index without importing history at module load."""
    from .history import _load_index as load

    return load()


def _entry(path, data):
    """Build one History row through the history module's parser."""
    from .history import _entry as entry

    return entry(path, data)


def index_state():
    """Read the history index stamp without importing it at module load."""
    from .history import index_state as history_state

    return history_state()


def _cache():
    """The test cache when one is set, else the live history cache."""
    if _CACHE is not None:
        return _CACHE
    from .history import _CACHE as live

    return live


def today_week_seconds(entries, now: float | None = None) -> tuple[float, float | None]:
    """Recorded seconds today and the mean on active days this week."""
    end = time.time() if now is None else float(now)
    local = time.localtime(end)
    today_start = time.mktime((local.tm_year, local.tm_mon, local.tm_mday,
                               0, 0, 0, 0, 0, -1))
    cutoff = end - 7 * 86400
    today = 0.0
    by_day: dict[str, float] = {}
    for entry in entries or []:
        when = entry.get("when")
        if when is None:
            continue
        try:
            stamp = time.mktime(when) if isinstance(when, time.struct_time) else float(when)
            seconds = max(0.0, float(entry.get("seconds") or 0.0))
        except (TypeError, ValueError, OverflowError):
            continue
        if stamp < cutoff:
            continue
        day = time.strftime("%Y-%m-%d", time.localtime(stamp))
        by_day[day] = by_day.get(day, 0.0) + seconds
        if stamp >= today_start:
            today += seconds
    average = sum(by_day.values()) / len(by_day) if by_day else None
    return today, average


def week_win_weekday_rows_cached(entries, now: float | None = None,
                                 days: int = 7) -> list:
    """Win rate for decided matches on each local weekday.

    A draw, a failed run or a missing stamp is not a match. Every weekday is
    returned, so the chart keeps the same seven rows on a quiet week.
    """
    end = time.time() if now is None else float(now)
    cutoff = end - max(1, int(days)) * 86400
    rows = {label: {"label": label, "wins": 0, "losses": 0}
            for label in WEEKDAYS}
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
        label = WEEKDAYS[time.localtime(stamp).tm_wday]
        rows[label]["wins" if result == "win" else "losses"] += 1
    out = []
    for label in WEEKDAYS:
        row = rows[label]
        decided = row["wins"] + row["losses"]
        out.append({**row, "matches": decided,
                    "rate": row["wins"] / decided if decided else None})
    return out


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
    # json.loads accepts Infinity and NaN by default (parse_constant=None), so a
    # hand-edited ledger can reach int(inf). That raises OverflowError, which is
    # not a ValueError: an unreadable row used to crash the weekly cards.
    if isinstance(raw, float) and not math.isfinite(raw):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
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


def summarize_trophy_drawdown(rows, now: float | None = None,
                              days: int = 28) -> dict:
    """Cumulative net trophies and the drawdown from the running peak.

    Every day in the window is returned, so a quiet day is a gap, not a
    zero. The peak starts at zero: a ledger that only loses money has a
    drawdown from the starting point, not from an invented winning day.
    """
    daily = summarize_trophies(rows, now=now, days=days)
    points = []
    cumulative = 0
    peak = 0
    peak_day = None
    max_drawdown = 0
    current = None
    known_days = 0
    for row in daily:
        if row.get("known"):
            cumulative += int(row.get("trophies") or 0)
            known_days += 1
            if cumulative > peak:
                peak = cumulative
                peak_day = row.get("date")
            current = cumulative - peak
            if current < max_drawdown:
                max_drawdown = current
            value = cumulative
            drawdown = current
        else:
            value = None
            drawdown = None
        points.append({**row, "cumulative": value, "drawdown": drawdown})
    return {
        "points": points,
        "peak": peak,
        "peak_day": peak_day,
        "max_drawdown": max_drawdown,
        "current_drawdown": current,
        "net": cumulative,
        "known_days": known_days,
        "days": max(1, int(days)),
    }


def summarize_trophy_underwater(data) -> dict:
    """How often, how long and how deep the ledger sat below its peak.

    A day counts when it has a recorded drawdown below zero. A missing day
    breaks a run because there is no evidence for it; a day at zero is a new
    peak and also ends the run. The current run ends at the last recorded
    day. Trailing quiet days do not hide a run that is still open.
    """
    points = list((data or {}).get("points") or [])
    bars = []
    runs = []
    run = 0
    underwater_days = 0
    known_days = 0
    deepest = 0
    deepest_label = None
    last_known = -1
    for index, point in enumerate(points):
        if not isinstance(point, dict):
            point = {}
        known = bool(point.get("known"))
        drawdown = point.get("drawdown") if known else None
        if not isinstance(drawdown, (int, float)) or isinstance(drawdown, bool):
            drawdown = None
        if known and drawdown is not None:
            known_days += 1
            last_known = index
            if drawdown < 0:
                underwater_days += 1
                run += 1
                if drawdown < deepest:
                    deepest = int(drawdown)
                    deepest_label = point.get("label")
            else:
                if run:
                    runs.append(run)
                run = 0
        else:
            if run:
                runs.append(run)
            run = 0
        bars.append({"label": point.get("label", ""),
                     "known": known,
                     "drawdown": drawdown})
    if run:
        runs.append(run)
    current_days = 0
    for point in reversed(points[:last_known + 1] if last_known >= 0 else []):
        drawdown = point.get("drawdown") if isinstance(point, dict) else None
        if not isinstance(drawdown, (int, float)) or isinstance(drawdown, bool):
            break
        if drawdown >= 0:
            break
        current_days += 1
    return {
        "bars": bars,
        "known_days": known_days,
        "underwater_days": underwater_days,
        "longest_days": max(runs or [0]),
        "current_days": current_days,
        "deepest": deepest,
        "deepest_label": deepest_label,
        "days": len(points),
    }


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


def summarize_modes(entries, now: float | None = None, days: int = 7,
                    limit: int = 5) -> list:
    """Decided matches by mode for the last whole days.

    A missing mode or an unknown result is not counted. The list is sorted
    by matches, then wins, so the mode played most comes first. The bar
    chart needs the zero baseline: a mode with no decided match is absent,
    not a zero-rate bar.
    """
    end = time.time() if now is None else float(now)
    cutoff = end - max(1, int(days)) * 86400
    rows = {}
    for entry in entries or []:
        mode = entry.get("mode")
        result = entry.get("result")
        when = entry.get("when")
        if not isinstance(mode, str) or not mode.strip():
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
        key = mode.strip().casefold()
        row = rows.setdefault(key, {"mode": mode.strip(),
                                    "wins": 0, "losses": 0})
        row["wins" if result == "win" else "losses"] += 1
    out = []
    for row in rows.values():
        decided = row["wins"] + row["losses"]
        out.append({**row, "matches": decided,
                    "rate": row["wins"] / decided if decided else None})
    out.sort(key=lambda row: (-row["matches"], -row["wins"],
                              row["mode"].casefold()))
    return out[:max(1, int(limit))]


def _cached_entries() -> list:
    """Every parsed log as a History row, once per open.

    The page reads five summaries from the same index in one paint. Building
    the row list again for each card was thousands of dict copies on a full
    folder; this keeps one snapshot until the index or its state changes.
    """
    global _ENTRY_CACHE, _ENTRY_CACHE_KEY
    _load_index()
    cache = _cache()
    key = (len(cache), index_state())
    if _ENTRY_CACHE is not None and key == _ENTRY_CACHE_KEY:
        return list(_ENTRY_CACHE)
    entries = []
    for path, (_key, data) in cache.items():
        try:
            entries.append(_entry(path, data))
        except (KeyError, TypeError, ValueError):
            continue
    _ENTRY_CACHE = tuple(entries)
    _ENTRY_CACHE_KEY = key
    return entries


def _when_stamp(entry):
    """The match start as a local timestamp, or None when it is unreadable."""
    when = entry.get("when") or entry.get("started")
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


def _window_summary(rows) -> dict:
    """Wins, losses and rate for one slice of the daily trend."""
    wins = sum(int(row.get("wins") or 0) for row in rows)
    losses = sum(int(row.get("losses") or 0) for row in rows)
    matches = wins + losses
    return {"wins": wins, "losses": losses, "matches": matches,
            "rate": wins / matches if matches else None}


def win_trend(entries, now: float | None = None, days: int = 14) -> dict:
    """Win rate for each local day, plus this week against the one before.

    The chart needs every day in the window, including a quiet day: a gap
    is not a zero-rate day. A draw, a failed run and a row without a
    readable start are not counted. The last seven days and the seven
    before them are summarized from the same one pass, so the header and
    the line cannot disagree.
    """
    end = time.time() if now is None else float(now)
    span = max(2, int(days))
    today = time.localtime(end)
    rows = []
    by_date = {}
    for offset in range(span - 1, -1, -1):
        # `tm_mday - offset` lets mktime roll into the previous month, so
        # every day starts at its own local midnight across a DST change.
        start = time.mktime((today.tm_year, today.tm_mon,
                             today.tm_mday - offset, 0, 0, 0, 0, 0, -1))
        local = time.localtime(start)
        key = time.strftime("%Y-%m-%d", local)
        row = {"date": key,
               "label": time.strftime("%d/%m", local),
               "weekday": WEEKDAYS[local.tm_wday],
               "wins": 0, "losses": 0, "matches": 0, "rate": None}
        rows.append(row)
        by_date[key] = row
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        result = entry.get("result")
        if result not in ("win", "loss"):
            continue
        stamp = _when_stamp(entry)
        if stamp is None:
            continue
        row = by_date.get(time.strftime("%Y-%m-%d", time.localtime(stamp)))
        if row is None:
            continue
        row["wins" if result == "win" else "losses"] += 1
    for row in rows:
        decided = row["wins"] + row["losses"]
        row["matches"] = decided
        row["rate"] = row["wins"] / decided if decided else None
    half = span // 2
    this_rows = rows[-half:]
    last_rows = rows[:-half]
    this_week = _window_summary(this_rows)
    last_week = _window_summary(last_rows)
    rate_delta = None
    if this_week["rate"] is not None and last_week["rate"] is not None:
        rate_delta = this_week["rate"] - last_week["rate"]
    return {
        "rows": rows,
        "this_week": this_week,
        "last_week": last_week,
        "rate_delta": rate_delta,
        "matches_delta": this_week["matches"] - last_week["matches"],
        "known_days": sum(1 for row in rows if row["matches"]),
        "days": span,
    }


def recent_form(entries, limit: int = 10) -> dict:
    """The last decided matches, oldest first in `rows`.

    A draw, a failed run and a row without a readable start are not a match.
    The chart can then show the exact form a player would read: W/L strips,
    the win rate and the current streak. No result is invented for a gap.
    """
    count = max(1, min(50, int(limit)))
    decided = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        result = entry.get("result")
        if result not in ("win", "loss"):
            continue
        stamp = _when_stamp(entry)
        if stamp is None:
            continue
        decided.append((stamp, result))
    decided.sort(key=lambda item: item[0])
    recent = decided[-count:]
    wins = sum(1 for _stamp, result in recent if result == "win")
    losses = len(recent) - wins
    rate = wins / len(recent) if recent else None
    streak = None
    if recent:
        last = recent[-1][1]
        run = 0
        for _stamp, result in reversed(recent):
            if result != last:
                break
            run += 1
        streak = ("W" if last == "win" else "L") + str(run)
    rows = [{"result": result, "when": stamp}
            for stamp, result in reversed(recent)]
    return {"rows": rows, "wins": wins, "losses": losses,
            "matches": len(recent), "rate": rate, "streak": streak}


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


def week_win_weekday_rows(now: float | None = None, days: int = 7) -> list:
    """Win rate by local weekday from the same indexed logs."""
    return week_win_weekday_rows_cached(_cached_entries(), now=now, days=days)


def week_mode_rows(now: float | None = None, days: int = 7,
                   limit: int = 5) -> list:
    """Win rate by mode from the same indexed logs."""
    return summarize_modes(_cached_entries(), now=now, days=days, limit=limit)


def week_recent_form(limit: int = 10) -> dict:
    """The last decided matches from the same indexed logs."""
    return recent_form(_cached_entries(), limit=limit)


def week_streaks() -> dict:
    """Win and loss streaks from the same indexed logs."""
    from .streaks import streak_stats

    return streak_stats(_cached_entries())


def week_records() -> dict:
    """All-time records from the same indexed logs."""
    from .records import record_stats

    return record_stats(_cached_entries())


def week_win_trend(now: float | None = None, days: int = 14) -> dict:
    """The last days' win rate and the two-week comparison."""
    return win_trend(_cached_entries(), now=now, days=days)


def week_brief(entries=None, trophies=None, now: float | None = None) -> dict:
    """A small, honest read of the last seven local days.

    The Home asks one question that the session panels do not answer: how
    did this week go? The answer is seven daily cells, the record and the
    net trophies. A day with no decided match is a gap, not a zero, and a
    missing trophy ledger is not a zero either. The caller can pass the
    parsed entries and trophy rows, so the function stays testable without
    a data folder.
    """
    if entries is None:
        entries = _cached_entries()
    if trophies is None:
        trophies = summarize_trophies(
            _read_trophy_ledger(_trophy_ledger_path()), now=now, days=7)
    trend = win_trend(entries, now=now, days=14)
    days = trend["rows"][-7:]
    summary = _window_summary(days)
    # `summarize_trophies` writes `trophies`; older callers and saved rows
    # may carry `net`. Reading only `net` made every real ledger row count
    # as zero, so the Home net cups and the trophy goal never moved.
    real = [day_net(row) for row in trophies or []
            if isinstance(row, dict) and row.get("known")]
    real = [value for value in real if value is not None]
    net = sum(real) if real else None
    today_row = trophies[-1] if trophies else None
    today_net = day_net(today_row)
    trophy_days = []
    for row in trophies or []:
        if not isinstance(row, dict):
            continue
        value = day_net(row)
        trophy_days.append({
            "date": row.get("date", ""),
            "label": row.get("label", ""),
            "known": value is not None,
            "trophies": value,
        })
    from .session_stats import session_stats

    return {
        "days": days,
        "today": session_stats(entries, now=now),
        "today_trophies": today_net,
        "trophy_days": trophy_days,
        "wins": summary["wins"],
        "losses": summary["losses"],
        "matches": summary["matches"],
        "rate": summary["rate"],
        "net": net,
        "known_days": len(real),
        # The newest decided matches, newest first, so Home can tell a
        # losing run inside one sitting without a second scan.
        "recent": recent_form(entries, limit=20)["rows"],
    }


def trophy_weekday_rows(rows, now: float | None = None,
                        days: int = 28) -> list:
    """Average net trophies per match for each weekday.

    A weekday with matches counts even when the average is zero. A weekday
    with no readable match stays unknown, so the chart does not paint a
    false zero. This normalizes play volume: Tuesday with two matches and
    Sunday with twenty can be compared by their average result.
    """
    end, first = _ledger_days(now, days)
    net = [0] * 7
    matches = [0] * 7
    for entry in rows or []:
        if not isinstance(entry, dict):
            continue
        delta = _ledger_delta(entry)
        stamp = _ledger_stamp(entry)
        if delta is None or stamp is None or stamp < first or stamp > end:
            continue
        day = time.localtime(stamp).tm_wday
        net[day] += delta
        matches[day] += 1
    out = []
    for index, label in enumerate(WEEKDAYS):
        count = matches[index]
        out.append({
            "label": label,
            "trophies": round(net[index] / count) if count else 0,
            "net": net[index],
            "matches": count,
            "known": count > 0,
        })
    return out


def trophy_brawler_rows(rows, now: float | None = None, days: int = 7,
                        limit: int = 5) -> list:
    """Net trophies by brawler from the farm ledger.

    A row without a readable brawler, delta or start time is left out. The
    list is sorted by the size of the move (biggest first), then by matches,
    so both gainers and losers show. A brawler with no readable row is
    absent, never a zero.
    """
    end, first = _ledger_days(now, days)
    totals = {}
    for entry in rows or []:
        if not isinstance(entry, dict):
            continue
        name = entry.get("brawler")
        if not isinstance(name, str) or not name.strip():
            continue
        delta = _ledger_delta(entry)
        stamp = _ledger_stamp(entry)
        if delta is None or stamp is None or stamp < first or stamp > end:
            continue
        key = name.strip().lower()
        row = totals.setdefault(key, {"brawler": key, "trophies": 0,
                                      "matches": 0})
        row["trophies"] += delta
        row["matches"] += 1
    out = []
    for key, row in totals.items():
        unit = BY_ID.get(key)
        name = unit.name if unit is not None else key.replace("_", " ").title()
        out.append({**row, "name": name})
    out.sort(key=lambda row: (-abs(row["trophies"]), -row["matches"],
                              row["brawler"]))
    return out[:max(1, int(limit))]


def best_brawler(rows, min_matches=3):
    """Brawler with the best win rate, once the sample is large enough."""
    need = max(1, int(min_matches))
    known = [row for row in rows or []
             if isinstance(row, dict) and row.get("rate") is not None
             and int(row.get("matches") or 0) >= need]
    if not known:
        return None
    return max(known, key=lambda row: (row.get("rate") or 0, row.get("matches") or 0,
                                       row.get("brawler") or ""))


def best_trophy_weekday(rows, min_matches=3):
    """Weekday with the best average, once the sample can carry the claim.

    The card named a day "best" from a single lucky match, while the brawler
    card already waited for three. A week is 28 days: a weekday with one or
    two matches is one good game with a label, not a pattern.
    """
    need = max(1, int(min_matches))
    known = [row for row in rows or []
             if isinstance(row, dict) and row.get("known")
             and int(row.get("matches") or 0) >= need]
    if not known:
        return None
    return max(known, key=lambda row: (row.get("trophies", 0), row.get("net", 0), row.get("label", "")))


def worst_trophy_weekday(rows, min_matches=3):
    """Weekday with the lowest average, once the sample can carry the claim."""
    need = max(1, int(min_matches))
    known = [row for row in rows or []
             if isinstance(row, dict) and row.get("known")
             and int(row.get("matches") or 0) >= need]
    if not known:
        return None
    return min(known, key=lambda row: (row.get("trophies", 0), row.get("net", 0),
                                       row.get("label", "")))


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


def farm_ledger_rows(path: str | None = None) -> list:
    """Read the farm match ledger and keep the dict rows.

    The ledger is the same file the farm writes and the History trophy
    cards read. A missing or broken file gives an empty list, never a guess.
    """
    target = path or _trophy_ledger_path()
    return _read_trophy_ledger(target)


def week_trophy_rows(now: float | None = None, days: int = 7,
                     path: str | None = None) -> list:
    """Read the farm ledger and total trophies for each of the last days."""
    target = path or _trophy_ledger_path()
    return summarize_trophies(_read_trophy_ledger(target), now=now, days=days)


def week_trophy_drawdown(now: float | None = None, days: int = 28,
                         path: str | None = None) -> dict:
    """Read the farm ledger and measure the 28-day trophy drawdown."""
    target = path or _trophy_ledger_path()
    return summarize_trophy_drawdown(_read_trophy_ledger(target), now=now, days=days)


def week_trophy_hour_rows(now: float | None = None, days: int = 7,
                          path: str | None = None) -> list:
    """Read the farm ledger and total trophies by hour for each day."""
    target = path or _trophy_ledger_path()
    return trophy_hour_rows(_read_trophy_ledger(target), now=now, days=days)


def week_trophy_weekday_rows(now: float | None = None, days: int = 28,
                             path: str | None = None) -> list:
    """Read the farm ledger and average trophies by weekday."""
    target = path or _trophy_ledger_path()
    return trophy_weekday_rows(_read_trophy_ledger(target), now=now, days=days)


def week_trophy_brawler_rows(now: float | None = None, days: int = 7,
                             limit: int = 5, path: str | None = None) -> list:
    """Read the farm ledger and total net trophies by brawler."""
    target = path or _trophy_ledger_path()
    return trophy_brawler_rows(_read_trophy_ledger(target), now=now,
                               days=days, limit=limit)
