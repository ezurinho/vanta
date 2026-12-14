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
