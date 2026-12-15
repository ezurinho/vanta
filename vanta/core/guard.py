"""Tilt guard rules: a short break after a losing run in one sitting.

Pure logic over decided matches, kept apart from Tk and the settings file.
A sitting ends at a win or after a gap longer than thirty minutes, so losses
from two different sessions are never added together. A row without a
readable result or time is skipped, never counted as a loss.
"""
from __future__ import annotations

import time

TILT_STEPS = (0, 2, 3, 5)
DEFAULT_TILT = 0
GAP_SECONDS = 30 * 60
BREAK_MINUTES = 10


def normalise_tilt(value):
    """Return a supported threshold, or off. Never raise on a damaged value."""
    try:
        threshold = int(value)
    except (TypeError, ValueError):
        return DEFAULT_TILT
    return threshold if threshold in TILT_STEPS else DEFAULT_TILT


def next_tilt(value):
    """The next threshold in the one-button cycle: off, 2, 3, 5, off."""
    threshold = normalise_tilt(value)
    index = TILT_STEPS.index(threshold)
    return TILT_STEPS[(index + 1) % len(TILT_STEPS)]


def _stamp(value):
    """An entry time as a local epoch float, or None when unreadable."""
    if isinstance(value, time.struct_time):
        try:
            return float(time.mktime(value))
        except (OverflowError, ValueError):
            return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def tilt_state(rows, threshold):
    """Consecutive losses in the current sitting against the chosen cap.

    `rows` are decided matches with `result` ("win" or "loss") and `when`.
    The state is `off` when the guard is off, `unknown` when no decided match
    is readable, `clear` when the run is under the cap and `break` when the
    player reached it. A break suggestion lasts BREAK_MINUTES.
    """
    limit = normalise_tilt(threshold)
    if limit == 0:
        return {"threshold": 0, "losses": 0, "state": "off", "minutes": 0}
    decided = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        result = row.get("result")
        if result not in ("win", "loss"):
            continue
        stamp = _stamp(row.get("when"))
        if stamp is None:
            continue
        decided.append((stamp, result))
    if not decided:
        return {"threshold": limit, "losses": 0, "state": "unknown", "minutes": 0}
    decided.sort(key=lambda item: item[0])
    losses = 0
    last_stamp = None
    for stamp, result in reversed(decided):
        if result == "win":
            break
        if last_stamp is not None and last_stamp - stamp > GAP_SECONDS:
            break
        losses += 1
        last_stamp = stamp
    state = "break" if losses >= limit else "clear"
    return {"threshold": limit, "losses": losses, "state": state,
            "minutes": BREAK_MINUTES if state == "break" else 0}
