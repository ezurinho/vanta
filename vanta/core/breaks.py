"""Session breaks: a short rest after a set time of play, then start again.

The tilt guard suggests a break after a losing run and the session limit
stops the sitting for good. This adds a clock: after 30, 45, 60 or 90
minutes of play the chain rests for BREAK_MINUTES and then starts again by
itself. Zero is off. The break belongs to one sitting, like the limit.
"""
from __future__ import annotations

BREAK_EVERY = (0, 30, 45, 60, 90)
DEFAULT_EVERY = 0
BREAK_MINUTES = 10


def normalise_every(value):
    """Return a supported break interval in minutes, or off. Never raise."""
    try:
        every = int(value)
    except (TypeError, ValueError):
        return DEFAULT_EVERY
    return every if every in BREAK_EVERY else DEFAULT_EVERY


def next_every(value):
    """The next interval in the one-button cycle: off, 30, 45, 60, 90, off."""
    every = normalise_every(value)
    index = BREAK_EVERY.index(every)
    return BREAK_EVERY[(index + 1) % len(BREAK_EVERY)]


def break_state(elapsed, every):
    """The interval, the time left and whether a break is due.

    A missing or damaged elapsed value reads as zero, never as due.
    """
    every = normalise_every(every)
    try:
        spent = max(0.0, float(elapsed or 0.0))
    except (TypeError, ValueError):
        spent = 0.0
    if every == 0:
        return {"every": 0, "total": 0.0, "elapsed": spent, "remaining": 0.0,
                "due": False, "ratio": 0.0}
    total = float(every) * 60.0
    return {
        "every": every,
        "total": total,
        "elapsed": spent,
        "remaining": max(0.0, total - spent),
        "due": spent >= total,
        "ratio": min(1.0, spent / total),
    }
