"""One sitting's numbers: decided matches today, the record and the span.

The Home page already answers how the week went. A player pressing Start
also wants the smaller question: how is this sitting going? These stats read
the same session entries the week brief uses, so the two lines can never
disagree. A day with no decided match is unknown, never a false zero, and
the span is the time between the first and last decided match of the day.
"""
from __future__ import annotations

import time

from .history_week import _when_stamp

DASH = "\u2014"


def session_stats(entries, now: float | None = None) -> dict:
    """Decided matches for the local day: wins, losses, rate and minutes."""
    end = time.time() if now is None else float(now)
    today = time.localtime(end)
    day_key = time.strftime("%Y-%m-%d", today)
    wins = losses = 0
    stamps = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        result = entry.get("result")
        if result not in ("win", "loss"):
            continue
        stamp = _when_stamp(entry)
        if stamp is None:
            continue
        if time.strftime("%Y-%m-%d", time.localtime(stamp)) != day_key:
            continue
        stamps.append(stamp)
        if result == "win":
            wins += 1
        else:
            losses += 1
    matches = wins + losses
    minutes = 0
    if matches:
        span = max(stamps) - min(stamps)
        minutes = max(1, int(round(span / 60.0)))
    return {
        "date": day_key,
        "wins": wins,
        "losses": losses,
        "matches": matches,
        "rate": wins / matches if matches else None,
        "minutes": minutes,
        "known": bool(matches),
    }


def session_line(stats) -> str:
    """A compact plain-text line for the session card and the clipboard."""
    stats = stats if isinstance(stats, dict) else {}
    matches = int(stats.get("matches") or 0)
    if not matches:
        return "today \u00b7 no decided matches yet"
    rate = int(round((stats.get("rate") or 0.0) * 100))
    minutes = int(stats.get("minutes") or 0)
    return "today \u00b7 %dW %dL \u00b7 %d%% \u00b7 %d min" % (
        int(stats.get("wins") or 0), int(stats.get("losses") or 0), rate, minutes)
