"""The daily brief: the week, today, the trophy goal and the plan in one read.

`python -m vanta brief` prints the same numbers the Home and History pages
show, with no window and no network. A missing ledger or a quiet day is a
dash, never a false zero.
"""
from __future__ import annotations

import time

from .brawlers import BY_ID, resolve
from .farmplan import (
    normalise_plan,
    plan_counts,
    plan_needs_ledger,
    plan_needs_trophies,
    plan_progress,
    plan_row_progress,
)
from .farmstats import read_grid_trophies, stats_paths
from .history_week import farm_ledger_rows, week_brief
from .resources import load_settings
from .trophygoal import (
    goal_line,
    goal_streak,
    goal_week,
    normalise_goal,
    progress_from_net,
)

DASH = "\u2014"


def _pct(rate):
    if rate is None:
        return DASH
    return "%d%%" % int(round(float(rate) * 100))


def _net(value):
    if value is None:
        return DASH
    return "%+d" % int(value)


def build_brief(entries=None, trophies=None, settings=None, grid=None,
                now=None, rows=None):
    """The numbers behind the brief: week, today, trophy goal and plan.

    `rows` are the farm ledger rows for wins, matches and streak plan rows.
    When they are None and the plan needs them, the saved ledger is read.
    """
    settings = settings if isinstance(settings, dict) else load_settings()
    brief = week_brief(entries=entries, trophies=trophies, now=now)
    goal = normalise_goal(settings.get("trophy_goal", 0))
    progress = progress_from_net(brief.get("today_trophies"), goal)
    days = brief.get("trophy_days") or []
    streak = goal_streak(days, goal)
    week = goal_week(days, goal)
    plan = normalise_plan(settings.get("farm_plan"))
    if grid is None:
        grid = read_grid_trophies(stats_paths())
    grid = grid if isinstance(grid, dict) else {}
    known_grid = any(resolve(str(name)) is not None for name in grid)
    counts = {}
    if plan_needs_ledger(plan):
        if rows is None:
            rows = farm_ledger_rows()
        counts = plan_counts(plan, rows)
    steps = plan_progress(plan, grid, **counts)
    if not plan:
        known = False
    elif plan_needs_trophies(plan):
        known = known_grid
    else:
        known = True
    plan_rows = plan_row_progress(plan, grid, **counts)
    stamp = time.time() if now is None else float(now)
    return {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S",
                                   time.localtime(stamp)),
        "week": {
            "wins": int(brief.get("wins") or 0),
            "losses": int(brief.get("losses") or 0),
            "matches": int(brief.get("matches") or 0),
            "rate": brief.get("rate"),
            "net": brief.get("net"),
            "known_days": int(brief.get("known_days") or 0),
        },
        "today": brief.get("today") or {},
        "today_trophies": brief.get("today_trophies"),
        "trophy_goal": {
            "goal": progress["goal"],
            "trophies": progress["trophies"],
            "remaining": progress["remaining"],
            "reached": progress["reached"],
            "known": progress["known"],
            "streak": streak["days"],
            "streak_known": streak["known"],
            "week_met": week["met"],
            "week_days": len(week["cells"]),
        },
        "plan": {
            "done": steps["done"],
            "total": steps["total"],
            "next": steps["next"],
            "known": known,
        },
        "plan_rows": plan_rows,
    }


def format_brief(data):
    """Render the brief as short plain-text lines."""
    data = data if isinstance(data, dict) else {}
    week = data.get("week") or {}
    lines = ["vanta \u00b7 last 7 days"]
    if not int(week.get("matches") or 0):
        lines.append("no decided matches this week")
    else:
        lines.append("record %dW %dL \u00b7 %s" % (
            int(week.get("wins") or 0), int(week.get("losses") or 0),
            _pct(week.get("rate"))))
    lines.append("net trophies %s" % _net(week.get("net")))
    today = data.get("today") or {}
    if int(today.get("matches") or 0):
        lines.append("today \u00b7 %dW %dL \u00b7 %s \u00b7 %d min" % (
            int(today.get("wins") or 0), int(today.get("losses") or 0),
            _pct(today.get("rate")), int(today.get("minutes") or 0)))
    else:
        lines.append("today \u00b7 no decided matches yet")
    goal = data.get("trophy_goal") or {}
    if int(goal.get("goal") or 0):
        line = goal_line(goal)
        if int(goal.get("streak") or 0):
            line += " \u00b7 %dd at goal" % int(goal["streak"])
        lines.append(line)
    else:
        lines.append("trophy goal off")
    plan = data.get("plan") or {}
    if not int(plan.get("total") or 0):
        lines.append("plan progress: empty")
    elif not plan.get("known") and not int(plan.get("done") or 0):
        lines.append("plan progress: no trophies read yet")
    else:
        line = "plan progress: %d of %d done" % (
            int(plan.get("done") or 0), int(plan.get("total") or 0))
        if plan.get("next"):
            unit = BY_ID.get(plan["next"])
            name = unit.name if unit is not None else plan["next"]
            line += ", next: %s" % name
        lines.append(line)
    return "\n".join(lines)
