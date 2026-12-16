"""All-time records over the decided matches in the indexed logs.

The History charts answer "how is it going" inside a window: seven days,
twenty-eight for the trophy ledger. This module answers the other question a
tracker asks — "what is the best I have done" — over every session the index
holds. A draw, a failed run, a row without a result or without a readable
start time is not a match and never becomes a record; an empty history
returns `None` for every record instead of a invented zero.
"""
from __future__ import annotations

import time

# A win-rate day needs this many decided matches before it may wear the
# record: one lucky match is 100% and is not a record.
MIN_RATE_MATCHES = 3


def _stamp(value):
    """The match start as a local timestamp, or None when unreadable."""
    if isinstance(value, time.struct_time):
        try:
            return float(time.mktime(value))
        except (OverflowError, ValueError):
            return None
    if isinstance(value, str):
        try:
            return float(time.mktime(time.strptime(value[:19],
                                                   "%Y-%m-%d %H:%M:%S")))
        except ValueError:
            return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _number(value):
    """A non-negative finite number, or None when the row did not carry one."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number < 0.0:
        return None
    return number


def _day(stamp: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(stamp))


def _best(current, candidate, key):
    """The higher `key`, ties going to the earlier record."""
    if candidate is None:
        return current
    if current is None or key(candidate) > key(current):
        return candidate
    return current


def record_stats(entries) -> dict:
    """Every all-time record the indexed rows carry, in one bounded pass.

    Returns a dict with `matches` (decided rows read) and one entry per
    record, each `None` when nothing qualified:

    - `longest`: the longest decided session, by seconds.
    - `fastest_win`: the shortest decided win, by seconds.
    - `most_kills` / `most_damage`: the biggest single-match number.
    - `biggest_day`: the local day with the most decided matches.
    - `best_day`: the highest win rate day with at least MIN_RATE_MATCHES.
    """
    decided = 0
    longest = None
    fastest_win = None
    most_kills = None
    most_damage = None
    days: dict[str, dict] = {}
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        result = entry.get("result")
        if result not in ("win", "loss"):
            continue
        stamp = _stamp(entry.get("when"))
        if stamp is None:
            continue
        decided += 1
        date = _day(stamp)
        mode = entry.get("mode") if isinstance(entry.get("mode"), str) else ""
        seconds = _number(entry.get("seconds"))
        day = days.setdefault(date, {"date": date, "matches": 0,
                                     "wins": 0, "losses": 0})
        day["matches"] += 1
        day["wins" if result == "win" else "losses"] += 1
        # A zero-second run is a log that never recorded a clock; it is not
        # a record in either direction.
        if seconds is not None and seconds > 0.0:
            row = {"seconds": seconds, "mode": mode, "date": date}
            longest = _best(longest, row, lambda item: item["seconds"])
            if result == "win":
                # The shortest win: the smaller seconds wins, so the same
                # helper runs on the negated key.
                fastest_win = _best(fastest_win, row,
                                    lambda item: -item["seconds"])
        kills = _number(entry.get("kills"))
        if kills is not None:
            most_kills = _best(
                most_kills,
                {"value": kills, "mode": mode, "date": date},
                lambda item: item["value"])
        damage = _number(entry.get("damage"))
        if damage is not None:
            most_damage = _best(
                most_damage,
                {"value": damage, "mode": mode, "date": date},
                lambda item: item["value"])
    biggest_day = None
    best_day = None
    for day in days.values():
        biggest_day = _best(
            biggest_day, dict(day),
            lambda item: (item["matches"], item["wins"]))
        if day["matches"] < MIN_RATE_MATCHES:
            continue
        rate = day["wins"] / day["matches"]
        candidate = {**day, "rate": rate}
        best_day = _best(
            best_day, candidate,
            lambda item: (item["rate"], item["matches"]))
    return {
        "matches": decided,
        "longest": longest,
        "fastest_win": fastest_win,
        "most_kills": most_kills,
        "most_damage": most_damage,
        "biggest_day": biggest_day,
        "best_day": best_day,
    }
