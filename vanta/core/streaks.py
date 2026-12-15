"""Win and loss streaks over decided matches, oldest first.

A draw, a failed run and a row without a readable result or time is not a
match and never breaks or extends a run. Kept pure so the History card and
the weekly recap read the same numbers.
"""
from __future__ import annotations

import time


def _stamp(value):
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


def streak_stats(entries):
    """Best win streak, worst loss streak and the current run.

    `current` is written as `W3` or `L2`, empty before any decided match.
    """
    decided = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        result = entry.get("result")
        if result not in ("win", "loss"):
            continue
        stamp = _stamp(entry.get("when"))
        if stamp is None:
            continue
        decided.append((stamp, result))
    decided.sort(key=lambda item: item[0])
    best_win = 0
    worst_loss = 0
    kind = None
    run = 0
    for _stamp_value, result in decided:
        if result == kind:
            run += 1
        else:
            kind, run = result, 1
        if result == "win":
            best_win = max(best_win, run)
        else:
            worst_loss = max(worst_loss, run)
    current = ""
    if kind is not None:
        current = ("W" if kind == "win" else "L") + str(run)
    return {"matches": len(decided), "best_win": best_win,
            "worst_loss": worst_loss, "current_kind": kind,
            "current_len": run, "current": current}
