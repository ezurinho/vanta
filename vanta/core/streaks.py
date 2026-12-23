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


def current_win_streak(rows, brawler):
    """The current win run for one brawler over decided matches, oldest first.

    A row may be a dict or an object with `brawler` and `result`. `win` and
    `victory` count as a win; `loss` and `defeat` break the run; a draw, an
    unknown result or another brawler is skipped. The last decided match
    decides the run.
    """
    name = str(brawler or "").strip().lower()
    if not name:
        return 0
    run = 0
    for row in rows or []:
        if isinstance(row, dict):
            who = row.get("brawler")
            result = row.get("result")
        else:
            who = getattr(row, "brawler", None)
            result = getattr(row, "result", None)
        if str(who or "").strip().lower() != name:
            continue
        text = str(result or "").strip().lower()
        if text in ("win", "victory"):
            run += 1
        elif text in ("loss", "defeat"):
            run = 0
    return run


def brawler_totals(rows, brawler):
    """Total decided matches and wins for one brawler over every row.

    A row may be a dict or an object with `brawler` and `result`. `win` and
    `victory` count as a win and a match; `loss`, `defeat` and `draw` count
    as a match; an unknown result or another brawler is skipped.
    """
    name = str(brawler or "").strip().lower()
    totals = {"matches": 0, "wins": 0}
    if not name:
        return totals
    for row in rows or []:
        if isinstance(row, dict):
            who = row.get("brawler")
            result = row.get("result")
        else:
            who = getattr(row, "brawler", None)
            result = getattr(row, "result", None)
        if str(who or "").strip().lower() != name:
            continue
        text = str(result or "").strip().lower()
        if text in ("win", "victory"):
            totals["wins"] += 1
            totals["matches"] += 1
        elif text in ("loss", "defeat", "draw"):
            totals["matches"] += 1
    return totals
