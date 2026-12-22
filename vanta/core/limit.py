"""Session time limit: stop the chain after a set number of minutes.

The daily goal counts matches and the tilt guard counts losses. This adds a
clock: a player picks 30, 60, 120 or 240 minutes and the sitting stops when
it reaches the limit. Zero is off. The limit belongs to one sitting (a chain
of matches), not to one match, so a rematch does not reset the clock.
"""
from __future__ import annotations

LIMIT_STEPS = (0, 30, 60, 120, 240)
DEFAULT_LIMIT = 0


def normalise_limit(value):
    """Return a supported limit in minutes, or off. Never raise."""
    try:
        limit = int(value)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return limit if limit in LIMIT_STEPS else DEFAULT_LIMIT


def next_limit(value):
    """The next limit in the one-button cycle: off, 30, 60, 120, 240, off."""
    limit = normalise_limit(value)
    index = LIMIT_STEPS.index(limit)
    return LIMIT_STEPS[(index + 1) % len(LIMIT_STEPS)]


def limit_state(elapsed, limit):
    """The limit, the time left and whether the sitting reached it.

    A missing or damaged elapsed value reads as zero, never as reached.
    """
    limit = normalise_limit(limit)
    try:
        spent = max(0.0, float(elapsed or 0.0))
    except (TypeError, ValueError):
        spent = 0.0
    if limit == 0:
        return {"limit": 0, "total": 0.0, "elapsed": spent, "remaining": 0.0,
                "reached": False, "ratio": 0.0}
    total = float(limit) * 60.0
    return {
        "limit": limit,
        "total": total,
        "elapsed": spent,
        "remaining": max(0.0, total - spent),
        "reached": spent >= total,
        "ratio": min(1.0, spent / total),
    }


def limit_reached(limit, elapsed):
    """True when the limit is on and the sitting spent its minutes."""
    return limit_state(elapsed, limit)["reached"]
