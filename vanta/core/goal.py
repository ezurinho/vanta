"""Daily match goal rules, kept apart from Tk and the settings file."""
from __future__ import annotations

GOAL_STEPS = (0, 5, 10, 20, 50)
# A match count is a whole number. A saved value outside this list is off.
DEFAULT_GOAL = 0


def normalise_goal(value):
    """Return a supported goal, or off. Never raise on a damaged setting."""
    try:
        goal = int(value)
    except (TypeError, ValueError):
        return DEFAULT_GOAL
    return goal if goal in GOAL_STEPS else DEFAULT_GOAL


def next_goal(value):
    """The next goal in the one-button cycle: off, 5, 10, 20, 50, off."""
    goal = normalise_goal(value)
    index = GOAL_STEPS.index(goal)
    return GOAL_STEPS[(index + 1) % len(GOAL_STEPS)]


def goal_streak(days, goal):
    """How many recent days met the goal, ending with today.

    The last row is today. A day under the target or a gap stops the run.
    An off goal has no streak, and a missing list is unknown, not zero.
    """
    goal = normalise_goal(goal)
    rows = list(days or [])
    if goal == 0:
        return {"goal": 0, "days": 0, "known": bool(rows)}
    count = 0
    for row in reversed(rows):
        matches = row.get("matches") if isinstance(row, dict) else None
        try:
            matches = int(matches)
        except (TypeError, ValueError):
            break
        if matches < goal:
            break
        count += 1
    return {"goal": goal, "days": count, "known": bool(rows)}


def goal_pace(matches, goal, minutes_left):
    """The matches per hour still needed before the local day ends.

    This is a required rate, not a forecast. A missing read is unknown, a
    met goal is done, and a closed day is late. An off goal has no pace.
    """
    goal = normalise_goal(goal)
    if goal == 0:
        return {"state": "off", "per_hour": 0.0, "left": 0}
    if matches is None:
        return {"state": "unknown", "per_hour": 0.0, "left": 0}
    try:
        left = max(0, goal - int(matches or 0))
    except (TypeError, ValueError):
        return {"state": "unknown", "per_hour": 0.0, "left": 0}
    if left == 0:
        return {"state": "done", "per_hour": 0.0, "left": 0}
    try:
        minutes = int(minutes_left)
    except (TypeError, ValueError):
        minutes = 0
    if minutes <= 0:
        return {"state": "late", "per_hour": 0.0, "left": left}
    return {"state": "open", "per_hour": left / (minutes / 60.0),
            "left": left}


def goal_state(matches, goal):
    """The words and the bar value for today's matches.

    A missing read is not zero: `matches=None` keeps `missing` true and the
    caller prints a dash. A goal of zero is off and has no bar.
    """
    goal = normalise_goal(goal)
    missing = matches is None
    count = 0 if missing else max(0, int(matches or 0))
    if goal == 0:
        return {
            "goal": 0,
            "matches": matches,
            "count": count,
            "ratio": 0.0,
            "left": 0,
            "reached": False,
            "missing": missing,
        }
    left = max(0, goal - count)
    return {
        "goal": goal,
        "matches": matches,
        "count": count,
        "ratio": min(1.0, count / float(goal)) if not missing else 0.0,
        "left": left,
        "reached": (not missing) and count >= goal,
        "missing": missing,
    }

def goal_week(days, goal):
    """The last seven saved days and whether each met the goal.

    The last row is today. A day with no readable count is a gap, not zero.
    An off goal has no cells. A missing list is unknown, not an empty week.
    """
    goal = normalise_goal(goal)
    rows = list(days or [])[-7:]
    if goal == 0:
        return {"goal": 0, "cells": [], "met": 0, "known": bool(rows),
                "label": "goal off"}
    if not rows:
        return {"goal": goal, "cells": [], "met": 0, "known": False,
                "label": "not read yet"}
    cells = []
    for row in rows:
        matches = row.get("matches") if isinstance(row, dict) else None
        try:
            count = int(matches)
        except (TypeError, ValueError):
            cells.append({"state": "gap", "count": None})
            continue
        cells.append({"state": "met" if count >= goal else "under",
                      "count": count})
    met = sum(1 for cell in cells if cell["state"] == "met")
    return {"goal": goal, "cells": cells, "met": met, "known": True,
            "label": "%d of %d at goal" % (met, len(cells))}



def goal_forecast(matches, goal, minutes_left, minutes_elapsed):
    """When today's own pace reaches the goal, not the rate still needed.

    The forecast divides the matches already logged today by the minutes
    that have passed. An off goal, a missing read or a day without matches
    has no forecast; a finish after midnight is ``out`` and is not promised.
    """
    goal = normalise_goal(goal)
    if goal == 0:
        return {"state": "off", "minutes": 0}
    if matches is None:
        return {"state": "unknown", "minutes": 0}
    try:
        count = max(0, int(matches or 0))
        elapsed = int(minutes_elapsed)
    except (TypeError, ValueError):
        return {"state": "unknown", "minutes": 0}
    if count >= goal:
        return {"state": "done", "minutes": 0}
    if count == 0 or elapsed <= 0:
        return {"state": "none", "minutes": 0}
    left = goal - count
    minutes = -(-left * elapsed // count)
    try:
        room = int(minutes_left)
    except (TypeError, ValueError):
        room = 0
    if minutes > room:
        return {"state": "out", "minutes": minutes}
    return {"state": "eta", "minutes": minutes}


def goal_minutes_text(minutes):
    """A short duration: 45m, 2h or 2h 6m. A damaged value reads 0m."""
    try:
        total = max(0, int(minutes))
    except (TypeError, ValueError):
        total = 0
    hours, rest = divmod(total, 60)
    if hours and rest:
        return "%dh %dm" % (hours, rest)
    if hours:
        return "%dh" % hours
    return "%dm" % rest


def goal_stop_reached(goal, matches, enabled=True):
    """True when a session should stop: the daily goal is on, the option is
    on and today's decided matches (this one included) reached the goal.

    A missing or damaged read never stops a session on its own.
    """
    if not enabled:
        return False
    goal = normalise_goal(goal)
    if goal == 0 or matches is None:
        return False
    try:
        count = max(0, int(matches))
    except (TypeError, ValueError):
        return False
    return count >= goal


def brief_today_matches(brief):
    """Today's decided matches from a week brief, or None when unreadable.

    The last day row is today; a missing row is unknown, not zero.
    """
    if not isinstance(brief, dict):
        return None
    days = brief.get("days")
    if not isinstance(days, (list, tuple)) or not days:
        return None
    last = days[-1]
    if not isinstance(last, dict):
        return None
    try:
        return max(0, int(last.get("matches")))
    except (TypeError, ValueError):
        return None
