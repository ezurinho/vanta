"""Trophy stop: end a sitting after losing too many trophies.

The tilt guard warns after a losing run and the session limit stops on the
clock. This adds a trophy floor: after losing 10, 20, 30 or 50 trophies in
one sitting, the chain stops instead of chasing the loss. Zero is off.
Only matches with a real trophy delta count; a missing read is skipped,
never guessed.
"""
from __future__ import annotations

TROPHY_STOPS = (0, 10, 20, 30, 50)
DEFAULT_STOP = 0


def normalise_stop(value):
    """Return a supported trophy stop, or off. Never raise."""
    try:
        stop = int(value)
    except (TypeError, ValueError):
        return DEFAULT_STOP
    return stop if stop in TROPHY_STOPS else DEFAULT_STOP


def next_stop(value):
    """The next stop in the one-button cycle: off, 10, 20, 30, 50, off."""
    stop = normalise_stop(value)
    index = TROPHY_STOPS.index(stop)
    return TROPHY_STOPS[(index + 1) % len(TROPHY_STOPS)]


def _delta(row):
    if isinstance(row, dict):
        value = row.get("trophy_delta")
    else:
        value = getattr(row, "trophy_delta", None)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def net_trophies(rows, start=0):
    """Sum of known trophy deltas from `start` on, or None when none are known."""
    try:
        first = max(0, int(start or 0))
    except (TypeError, ValueError):
        first = 0
    total = 0
    known = False
    for row in list(rows or [])[first:]:
        delta = _delta(row)
        if delta is None:
            continue
        total += delta
        known = True
    return total if known else None


def stop_reached(rows, stop, start=0):
    """True when the known net trophies since `start` reached the stop."""
    limit = normalise_stop(stop)
    if limit == 0:
        return False
    net = net_trophies(rows, start)
    return net is not None and net <= -limit
