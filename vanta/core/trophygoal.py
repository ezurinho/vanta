"""Trophy goal: a net trophy target for today.

The daily goal counts matches; this counts trophies. The farm ledger stores
`started` and `trophy_delta` per match, so today's net trophies are known
without a new read. Off, 50, 100, 200 or 300 net trophies. Only matches with
a real trophy delta count; a missing read is skipped, never guessed.
"""
from __future__ import annotations

import math
import time

GOALS = (0, 50, 100, 200, 300)
DEFAULT_GOAL = 0


def normalise_goal(value):
    """Return a supported trophy goal, or off. Never raise."""
    try:
        goal = int(value)
    except (TypeError, ValueError):
        return DEFAULT_GOAL
    return goal if goal in GOALS else DEFAULT_GOAL


def next_goal(value):
    """The next goal in the one-button cycle: off, 50, 100, 200, 300, off."""
    goal = normalise_goal(value)
    index = GOALS.index(goal)
    return GOALS[(index + 1) % len(GOALS)]


def _delta(row):
    if isinstance(row, dict):
        raw = row.get("trophy_delta")
    else:
        raw = getattr(row, "trophy_delta", None)
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, float) and not math.isfinite(raw):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return None


def _stamp(row):
    if isinstance(row, dict):
        when = row.get("started") or row.get("when")
    else:
        when = getattr(row, "started", None) or getattr(row, "when", None)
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


def today_trophies(rows, now=None):
    """Net trophies from today's rows with a real delta, or None when none."""
    end = time.time() if now is None else float(now)
    local = time.localtime(end)
    first = time.mktime((local.tm_year, local.tm_mon, local.tm_mday,
                         0, 0, 0, 0, 0, -1))
    total = 0
    known = False
    for row in rows or []:
        delta = _delta(row)
        stamp = _stamp(row)
        if delta is None or stamp is None or stamp < first or stamp > end:
            continue
        total += delta
        known = True
    return total if known else None


def progress_from_net(net, goal):
    """Progress toward today's goal from a known net (or None)."""
    limit = normalise_goal(goal)
    if limit == 0:
        return {"goal": 0, "trophies": net, "remaining": None,
                "reached": False, "known": net is not None}
    if net is None:
        return {"goal": limit, "trophies": None, "remaining": limit,
                "reached": False, "known": False}
    remaining = max(0, limit - net)
    return {"goal": limit, "trophies": net, "remaining": remaining,
            "reached": net >= limit, "known": True}


def goal_progress(rows, goal, now=None):
    """Progress toward today's goal from the farm ledger rows."""
    return progress_from_net(today_trophies(rows, now=now), goal)


def goal_line(progress):
    """Plain line for scripts and tests: 'trophy goal: +45 of 100'."""
    goal = int(progress.get("goal") or 0)
    if goal <= 0:
        return ""
    net = progress.get("trophies")
    if net is None:
        return "trophy goal: no trophies read yet"
    if progress.get("reached"):
        return "trophy goal: %d reached" % goal
    return "trophy goal: %+d of %d" % (net, goal)
