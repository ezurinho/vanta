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
