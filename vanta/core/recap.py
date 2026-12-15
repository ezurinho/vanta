"""A short plain-text recap of the last seven days, for the clipboard.

It reads the same summaries the Home and History pages show, so the copied
card never disagrees with the screen. A week without decided matches still
prints an honest recap with dashes, never a false zero.
"""
from __future__ import annotations

import os
import time

from .goal import goal_week, normalise_goal
from .history_week import (
    summarize_brawlers,
    summarize_modes,
    week_brief,
)
from .streaks import streak_stats

DASH = "\u2014"


def _pct(rate):
    if rate is None:
        return DASH
    return "%d%%" % int(round(float(rate) * 100))


def _net(value):
    if value is None:
        return DASH
    return "%+d" % int(value)


def week_recap(entries=None, now=None, goal=0):
    """The numbers behind the recap: week brief, best brawler, mode, goal, streak."""
    brief = week_brief(entries=entries, now=now)
    best_brawler = (summarize_brawlers(entries, now=now, days=7, limit=1) or [None])[0]
    best_mode = (summarize_modes(entries, now=now, days=7, limit=1) or [None])[0]
    goal_now = normalise_goal(goal)
    week = goal_week(brief.get("days") or [], goal_now)
    streak = streak_stats(entries or [])
    return {
        "wins": int(brief.get("wins") or 0),
        "losses": int(brief.get("losses") or 0),
        "matches": int(brief.get("matches") or 0),
        "rate": brief.get("rate"),
        "net": brief.get("net"),
        "best_brawler": best_brawler,
        "best_mode": best_mode,
        "goal": goal_now,
        "goal_met": week["met"] if goal_now else 0,
        "goal_days": len(week["cells"]) if goal_now else 0,
        "best_streak": streak["best_win"],
        "streak_known": bool(streak["matches"]),
    }


def format_week_recap(data):
    """Render the recap data as a compact multi-line plain-text card."""
    data = data if isinstance(data, dict) else {}
    matches = int(data.get("matches") or 0)
    lines = ["vanta \u00b7 last 7 days"]
    if not matches:
        lines.append("no decided matches this week")
    else:
        lines.append("record %dW %dL \u00b7 %s" % (
            int(data.get("wins") or 0), int(data.get("losses") or 0),
            _pct(data.get("rate"))))
    lines.append("net trophies %s" % _net(data.get("net")))
    brawler = data.get("best_brawler")
    if isinstance(brawler, dict) and brawler.get("brawler"):
        lines.append("best brawler %s (%d matches, %s)" % (
            brawler["brawler"], int(brawler.get("matches") or 0),
            _pct(brawler.get("rate"))))
    else:
        lines.append("best brawler %s" % DASH)
    mode = data.get("best_mode")
    if isinstance(mode, dict) and mode.get("mode"):
        lines.append("best mode %s (%d matches, %s)" % (
            mode["mode"], int(mode.get("matches") or 0),
            _pct(mode.get("rate"))))
    else:
        lines.append("best mode %s" % DASH)
    goal = int(data.get("goal") or 0)
    if goal:
        lines.append("goal %d: %d of %d days" % (
            goal, int(data.get("goal_met") or 0), int(data.get("goal_days") or 0)))
    else:
        lines.append("goal off")
    if data.get("streak_known"):
        lines.append("best win streak %d" % int(data.get("best_streak") or 0))
    else:
        lines.append("best win streak %s" % DASH)
    return "\n".join(lines)


def write_week_recap(entries=None, goal=0, directory=None, now=None):
    """Write the recap to a text file and return its path and text.

    The caller copies `text` to the clipboard; tests pass a temp folder.
    """
    data = week_recap(entries, now=now, goal=goal)
    text = format_week_recap(data)
    folder = directory or "."
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now if now is not None
                                                          else time.time()))
    path = os.path.join(folder, "recap-%s.txt" % stamp)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text + "\n")
    return {"path": path, "text": text, "known": bool(data.get("matches"))}
