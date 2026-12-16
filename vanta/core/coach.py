"""Decision help built only from the sessions this app actually played.

Two questions a player asks before a match: which brawler is working for me,
and which playstyle file is winning in this mode. Both answers read the same
Learning file the auto pick already uses, keep the sample visible, and refuse
to crown a winner from one lucky result. The report export writes that same
data to a small Markdown file so it can be read outside the app.
"""
from __future__ import annotations

import csv
import html
import os
import time

from .brawlers import BY_ID

TRACK_BLOCK = 5
MIN_PLAYSTYLE_FINISHED = 2
CONFIDENT_PLAYSTYLE_FINISHED = 4
CONFIDENT_PLAYSTYLE_RATE = 0.55
TILT_STREAK = 3
TIME_BANDS = ((0, 6, "night 00-06"), (6, 12, "morning 06-12"),
              (12, 18, "afternoon 12-18"), (18, 24, "evening 18-24"))
TIME_MIN_DECIDED = 6
TIME_MIN_BAND = 3
STREAK_MIN_BEST = 3
STREAK_MIN_DECIDED = 3


def _rate(wins: int, finished: int) -> float:
    return (wins / finished) if finished else 0.0


def _pct(rate) -> str:
    return "%d%%" % int(round(float(rate) * 100.0))


def playstyle_report(learning, mode_id: str, current: str = "",
                     available=None) -> dict:
    """Rank the playstyles used in one mode by decided results.

    Only a playstyle with at least two finished matches can be recommended.
    `available` is an optional set of names on disk: a gone file is never
    suggested. Rows without enough decided matches stay listed as evidence
    of sessions played, never as a win rate.
    """
    current = os.path.basename(str(current or "")).strip().lower()
    rows = []
    if learning is not None:
        try:
            rows = list(learning.playstyle_rows(mode_id or None))
        except (AttributeError, TypeError, ValueError):
            rows = []
    allowed = None
    if available is not None:
        allowed = {os.path.basename(str(name or "")).strip().lower()
                   for name in available}
    for row in rows:
        row["active"] = bool(current and row["id"] == current)
        row["available"] = allowed is None or row["id"] in allowed
    ranked = [row for row in rows if row["available"]]
    eligible = [row for row in ranked
                if row["finished"] >= MIN_PLAYSTYLE_FINISHED]
    eligible.sort(key=lambda row: (-row["win_rate"], -row["finished"],
                                   -row["rate"], row["id"]))
    pick = eligible[0] if eligible else None
    for row in rows:
        row["best"] = bool(pick is not None and row["id"] == pick["id"])
    confident = bool(pick is not None
                     and pick["finished"] >= CONFIDENT_PLAYSTYLE_FINISHED
                     and pick["win_rate"] >= CONFIDENT_PLAYSTYLE_RATE)
    return {
        "mode": mode_id,
        "current": current,
        "rows": rows,
        "pick": dict(pick) if pick is not None else None,
        "recommended": pick["id"] if pick is not None else "",
        "confident": confident,
        "basis": "wins" if pick is not None else "none",
    }


def brawler_progress(learning, limit: int | None = None) -> dict:
    """Per-brawler win rate and progress in five-decided-match blocks.

    `progress` is 1..5 inside the current block for a brawler with decided
    matches, and 0 with a pending label when it has only open sessions.
    Rows are ordered by win rate (best first) once there is a decided match;
    open-only brawlers follow in session order instead of inventing a 0% rate.
    """
    rows = []
    if learning is not None:
        try:
            rows = list(learning.aggregate())
        except (AttributeError, TypeError, ValueError):
            rows = []
    out = []
    for row in rows:
        finished = int(row.get("finished") or 0)
        wins = int(row.get("wins") or 0)
        losses = int(row.get("losses") or 0)
        sessions = int(row.get("sessions") or 0)
        goals = int(row.get("goals") or 0)
        if finished:
            tier = (finished + TRACK_BLOCK - 1) // TRACK_BLOCK
            done = ((finished - 1) % TRACK_BLOCK) + 1
        else:
            tier, done = 1, 0
        known = BY_ID.get(row["id"])
        out.append({
            "id": row["id"],
            "name": known.name if known is not None else row["id"],
            "sessions": sessions,
            "finished": finished,
            "wins": wins,
            "losses": losses,
            "win_rate": _rate(wins, finished) if finished else None,
            "goals": goals,
            "rate": (goals / sessions) if sessions else 0.0,
            "tier": tier,
            "done": done,
            "block_size": TRACK_BLOCK,
            "next_at": tier * TRACK_BLOCK if finished else TRACK_BLOCK,
            "has_rate": bool(finished),
        })
    out.sort(key=lambda row: (
        0 if row["finished"] else 1,
        -(row["win_rate"] or 0.0),
        -row["finished"],
        -row["sessions"],
        -row["rate"],
        row["id"],
    ))
    eligible = [row for row in out if row["finished"] >= 2]
    best = None
    if eligible:
        best = sorted(eligible, key=lambda row: (
            -row["win_rate"], -row["finished"], row["id"]))[0]
    total = len(out)
    if limit is not None and limit >= 0:
        out = out[:int(limit)]
    return {
        "rows": out,
        "best": dict(best) if best is not None else None,
        "total": total,
        "shown": len(out),
        "block_size": TRACK_BLOCK,
    }


FOCUS_MIN_FINISHED = 2
FORM_WINDOW = 5


def training_plan(learning, mode_id: str, min_finished: int = FOCUS_MIN_FINISHED) -> dict:
    """Pick the brawler that most needs practice, from decided matches only.

    A brawler is a focus candidate when it has at least two finished matches
    and at least one loss; the lowest win rate wins, with a larger sample
    breaking ties. A brawler that only wins is never flagged. The suggested
    playstyle comes from the same own-data playstyle report, or is empty
    when there are not enough finished playstyle matches yet.
    """
    min_finished = max(FOCUS_MIN_FINISHED, int(min_finished))
    progress = brawler_progress(learning)
    styles = playstyle_report(learning, mode_id)
    rows = progress["rows"]
    candidates = [row for row in rows
                  if row["finished"] >= min_finished
                  and row["losses"] > 0 and row["win_rate"] is not None]
    focus = None
    if candidates:
        focus = sorted(candidates, key=lambda row: (
            row["win_rate"], -row["finished"], row["id"]))[0]
    top_sample = max((row["finished"] for row in rows), default=0)
    need = max(0, min_finished - top_sample)
    style = styles.get("pick")
    if focus is None:
        if top_sample < min_finished:
            text = "need %d more decided matches on one brawler" % need
        else:
            text = "no losing brawler to focus yet"
    else:
        text = "focus %s (%d-%d, %s)" % (
            focus["name"], focus["wins"], focus["losses"],
            _pct(focus["win_rate"]))
        if style is not None:
            text += " · practice %s (%s)" % (
                style["id"], _pct(style["win_rate"]))
        else:
            text += " · no playstyle sample yet"
    return {
        "mode": mode_id,
        "focus": dict(focus) if focus is not None else None,
        "style": dict(style) if style is not None else None,
        "has_plan": focus is not None,
        "need": need,
        "text": text,
    }


def form_comparison(learning, window: int = FORM_WINDOW) -> dict:
    """Compare the newest window of decided matches with the one before it.

    Both windows need `window` decided matches; below that `enough` is False
    and `need` says how many more decided matches the history needs.
    """
    window = max(1, int(window))
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows(decided_only=True))
        except (AttributeError, TypeError, ValueError):
            rows = []
    recent = rows[:window]
    prior = rows[window:window * 2]
    if len(recent) < window or len(prior) < window:
        need = max(0, window * 2 - len(rows))
        return {
            "enough": False, "need": need, "window": window,
            "recent": None, "prior": None, "delta_rate": None,
            "delta_goals": None, "text": "need %d more decided matches" % need,
        }

    def stats(chunk):
        wins = sum(1 for row in chunk if row.get("result") == "win")
        n = len(chunk)
        goals = sum(float(row.get("goals") or 0) for row in chunk) / n
        seconds = sum(float(row.get("seconds") or 0) for row in chunk) / n
        return {"wins": wins, "losses": n - wins, "finished": n,
                "rate": wins / n, "goals": goals, "seconds": seconds}

    new, old = stats(recent), stats(prior)
    delta_rate = new["rate"] - old["rate"]
    delta_goals = new["goals"] - old["goals"]
    sign_rate = "+" if delta_rate > 0 else ""
    text = "last %d %s (%d-%d) · previous %d %s (%d-%d) · win rate %s%s" % (
        window, _pct(new["rate"]), new["wins"], new["losses"],
        window, _pct(old["rate"]), old["wins"], old["losses"],
        sign_rate, _pct(delta_rate))
    return {
        "enough": True, "need": 0, "window": window,
        "recent": new, "prior": old, "delta_rate": delta_rate,
        "delta_goals": delta_goals, "text": text,
    }


def mode_brawler_report(learning, mode_id: str,
                        min_finished: int = FOCUS_MIN_FINISHED) -> dict:
    """The brawler with the best own record in one mode, sample kept visible.

    The overall brawler progress pools every mode, which can crown a brawler
    that only wins in one of them. This report reads one mode's own rows: a
    brawler needs at least two decided matches in that mode to be picked, a
    brawler played only in open sessions stays listed without a rate, and an
    empty mode says how many decided matches it still needs.
    """
    min_finished = max(1, int(min_finished))
    mode_key = str(mode_id or "").strip().lower()
    rows = []
    if learning is not None:
        try:
            rows = list(learning.mode_rows(mode_key or None))
        except (AttributeError, TypeError, ValueError):
            rows = []
    decorated = []
    for row in rows:
        finished = int(row.get("finished") or 0)
        wins = int(row.get("wins") or 0)
        losses = int(row.get("losses") or 0)
        known = BY_ID.get(row["id"])
        decorated.append({
            "id": row["id"],
            "name": known.name if known is not None else row["id"],
            "sessions": int(row.get("sessions") or 0),
            "finished": finished,
            "wins": wins,
            "losses": losses,
            "win_rate": _rate(wins, finished) if finished else None,
            "rate": float(row.get("rate") or 0.0),
        })
    eligible = [row for row in decorated
                if row["finished"] >= min_finished
                and row["win_rate"] is not None]
    eligible.sort(key=lambda row: (-row["win_rate"], -row["finished"],
                                   row["id"]))
    pick = eligible[0] if eligible else None
    confident = bool(pick is not None
                     and pick["finished"] >= CONFIDENT_PLAYSTYLE_FINISHED
                     and pick["win_rate"] >= CONFIDENT_PLAYSTYLE_RATE)
    label = mode_key or "all modes"
    if pick is None:
        top = max((row["finished"] for row in decorated), default=0)
        text = "need %d more decided matches in %s" % (
            max(0, min_finished - top), label)
    else:
        text = "best in %s: %s (%d-%d, %s)" % (
            label, pick["name"], pick["wins"], pick["losses"],
            _pct(pick["win_rate"]))
    return {
        "mode": mode_key,
        "rows": decorated,
        "pick": dict(pick) if pick is not None else None,
        "has_pick": pick is not None,
        "confident": confident,
        "text": text,
    }


def weekly_recap(learning, now=None, days: int = 7) -> dict:
    """This week against the week before, from dated saved matches.

    Reads the newest saved rows (the last 25 kept by Learning). A week with
    no decided match has no win rate; the delta needs a decided match in
    both weeks, and rows without a timestamp stay out instead of landing
    in today's bucket.
    """
    days = max(1, int(days))
    now_ts = float(now if now is not None else time.time())
    span = days * 86400
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows())
        except (AttributeError, TypeError, ValueError):
            rows = []
    rows = [row for row in rows if int(row.get("at") or 0) > 0]

    def stats(start, end):
        chunk = [row for row in rows if start <= row["at"] < end]
        wins = sum(1 for row in chunk if row.get("result") == "win")
        losses = sum(1 for row in chunk if row.get("result") == "loss")
        decided = wins + losses
        return {
            "matches": len(chunk),
            "wins": wins,
            "losses": losses,
            "decided": decided,
            "win_rate": (wins / decided) if decided else None,
            "goals": sum(int(row.get("goals") or 0) for row in chunk),
            "seconds": sum(float(row.get("seconds") or 0.0) for row in chunk),
        }

    recent = stats(now_ts - span, now_ts + 1)
    prior = stats(now_ts - 2 * span, now_ts - span)
    enough = bool(recent["decided"] and prior["decided"])
    delta = (recent["win_rate"] - prior["win_rate"]) if enough else None
    parts = ["this week: %d match%s" % (recent["matches"],
                                        "" if recent["matches"] == 1 else "es")]
    if recent["decided"]:
        parts.append("%d-%d (%s)" % (recent["wins"], recent["losses"],
                                     _pct(recent["win_rate"])))
    parts.append("%d goal%s" % (recent["goals"],
                                "" if recent["goals"] == 1 else "s"))
    if enough:
        delta_rate = recent["win_rate"] - prior["win_rate"]
        parts.append("prev week %s (%d-%d) · %s%s" % (
            _pct(prior["win_rate"]), prior["wins"], prior["losses"],
            "+" if delta_rate > 0 else "", _pct(delta_rate)))
    elif recent["matches"]:
        parts.append("prev week: no decided sample")
    return {
        "days": days,
        "rows": len(rows),
        "matches": recent["matches"],
        "wins": recent["wins"],
        "losses": recent["losses"],
        "decided": recent["decided"],
        "win_rate": recent["win_rate"],
        "goals": recent["goals"],
        "seconds": recent["seconds"],
        "recent": recent,
        "prior": prior,
        "enough": enough,
        "delta_rate": delta,
        "text": " · ".join(parts),
    }


def mode_breakdown(learning) -> dict:
    """Win rate, goals and time per played mode from the recent rows."""
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows())
        except (AttributeError, TypeError, ValueError):
            rows = []
    modes: dict = {}
    for row in rows:
        mode = str(row.get("mode") or "").strip().lower() or "unknown"
        item = modes.setdefault(mode, {
            "mode": mode, "sessions": 0, "wins": 0, "losses": 0,
            "decided": 0, "goals": 0, "seconds": 0.0,
        })
        item["sessions"] += 1
        item["goals"] += int(row.get("goals") or 0)
        item["seconds"] += float(row.get("seconds") or 0.0)
        if row.get("result") == "win":
            item["wins"] += 1
            item["decided"] += 1
        elif row.get("result") == "loss":
            item["losses"] += 1
            item["decided"] += 1
    ordered = []
    for item in modes.values():
        item["seconds"] = round(item["seconds"], 1)
        item["win_rate"] = ((item["wins"] / item["decided"])
                             if item["decided"] else None)
        ordered.append(item)
    ordered.sort(key=lambda item: (-item["sessions"], item["mode"]))
    return {"rows": ordered, "total": len(rows)}


def export_matches_csv(learning, directory: str, now=None, limit: int | None = None) -> dict:
    """Write the saved recent matches to a CSV file and return it."""
    os.makedirs(directory, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S",
                          time.localtime(now if now is not None else time.time()))
    return _write_matches_csv(learning, directory, stamp, limit=limit)


def _write_matches_csv(learning, directory: str, stamp: str,
                       limit: int | None = None) -> dict:
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows(limit=limit))
        except (AttributeError, TypeError, ValueError):
            rows = []
    path = os.path.join(directory, "matches-%s.csv" % stamp)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["when", "mode", "brawler", "brawler_name", "playstyle",
                         "result", "goals", "seconds"])
        for row in rows:
            known = BY_ID.get(row.get("brawler"))
            name = known.name if known is not None else (row.get("brawler") or "")
            when = (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row["at"]))
                    if row.get("at") else "")
            writer.writerow([
                when, row.get("mode") or "", row.get("brawler") or "", name,
                row.get("playstyle") or "", row.get("result") or "open",
                int(row.get("goals") or 0),
                round(float(row.get("seconds") or 0.0), 1),
            ])
    return {"path": path, "rows": len(rows)}


def _signed(rate) -> str:
    return "\u2014" if rate is None else _pct(rate)


def coach_report_text(learning, mode_id: str, current_playstyle: str = "") -> str:
    """The coach's data as a short Markdown report, no invented numbers."""
    progress = brawler_progress(learning)
    styles = playstyle_report(learning, mode_id, current=current_playstyle)
    rows = progress["rows"]
    lines = ["# VANTA coach report", "",
             "mode: %s" % (mode_id or "all modes"),
             "generated: %s" % time.strftime("%Y-%m-%d %H:%M:%S")]
    if rows:
        finished = sum(row["finished"] for row in rows)
        wins = sum(row["wins"] for row in rows)
        lines.append("overall: %dW %dL \u00b7 %s" % (
            wins, finished - wins, _signed(_rate(wins, finished) if finished else None)))
    else:
        lines.append("overall: no sessions yet")
    lines += ["", "## brawlers", ""]
    if rows:
        lines += ["| brawler | sessions | W-L | win rate | goals/session | block |",
                  "| --- | ---: | ---: | ---: | ---: | --- |"]
        for row in rows:
            record = ("%d-%d" % (row["wins"], row["losses"])
                      if row["finished"] else "\u2014")
            block = ("%d/%d" % (row["done"], row["block_size"])
                     if row["finished"] else "no decided matches")
            lines.append("| %s | %d | %s | %s | %.1f | %s |" % (
                row["name"], row["sessions"], record,
                _signed(row["win_rate"]), row["rate"], block))
    else:
        lines.append("no sessions recorded yet")
    lines += ["", "## playstyles in %s" % (mode_id or "all modes"), ""]
    if styles["rows"]:
        lines += ["| playstyle | sessions | W-L | win rate | goals/session |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for row in styles["rows"]:
            record = ("%d-%d" % (row["wins"], row["losses"])
                      if row["finished"] else "\u2014")
            lines.append("| %s%s | %d | %s | %s | %.1f |" % (
                row["id"], " (best)" if row.get("best") else "",
                row["sessions"], record, _signed(row["win_rate"] if row["finished"] else None),
                row["rate"]))
    else:
        lines.append("no playstyle sessions recorded for this mode yet")
    pick = mode_brawler_report(learning, mode_id)
    lines += ["", "## mode pick", "", pick["text"]]
    plan = training_plan(learning, mode_id)
    form = form_comparison(learning)
    week = weekly_recap(learning)
    modes = mode_breakdown(learning)
    tilt = tilt_guard(learning)
    best_time = best_time_report(learning)
    streaks = brawler_streaks(learning)
    lines += ["", "## focus", "", plan["text"],
              "form: %s" % form["text"],
              "week: %s" % week["text"],
              "tilt: %s" % tilt["text"],
              "best time: %s" % best_time["text"],
              "streak: %s" % streaks["text"]]
    lines += ["", "## by mode", ""]
    if modes["rows"]:
        lines += ["| mode | sessions | W-L | win rate | goals | time |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for row in modes["rows"]:
            record = ("%d-%d" % (row["wins"], row["losses"])
                      if row["decided"] else "\u2014")
            seconds = max(0, int(round(row["seconds"])))
            clock = "%d:%02d" % (seconds // 60, seconds % 60)
            lines.append("| %s | %d | %s | %s | %d | %s |" % (
                row["mode"], row["sessions"], record,
                _signed(row["win_rate"]), row["goals"], clock))
    else:
        lines.append("no recent matches recorded yet")
    recent = []
    if learning is not None:
        try:
            recent = list(learning.recent_rows(limit=10))
        except (AttributeError, TypeError, ValueError):
            recent = []
    lines += ["", "## recent matches", ""]
    if recent:
        lines += ["| when | mode | brawler | playstyle | result | goals | time |",
                  "| --- | --- | --- | --- | --- | ---: | ---: |"]
        for row in recent:
            known = BY_ID.get(row["brawler"])
            brawler = known.name if known is not None else (row["brawler"] or "\u2014")
            when = (time.strftime("%Y-%m-%d %H:%M", time.localtime(row["at"]))
                    if row["at"] else "\u2014")
            style = row["playstyle"] or "\u2014"
            seconds = max(0, int(round(row["seconds"])))
            clock = "%d:%02d" % (seconds // 60, seconds % 60)
            lines.append("| %s | %s | %s | %s | %s | %d | %s |" % (
                when, row["mode"] or "\u2014", brawler, style,
                row["result"], row["goals"], clock))
    else:
        lines.append("no recent matches recorded yet")
    return "\n".join(lines) + "\n"

def _html_table(headers, rows) -> str:
    head = "".join("<th>%s</th>" % html.escape(str(item)) for item in headers)
    body = []
    for row in rows:
        body.append("<tr>%s</tr>" % "".join(
            "<td>%s</td>" % html.escape(str(cell)) for cell in row))
    if not body:
        return "<p class=\"empty\">no data yet</p>"
    return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (
        head, "".join(body))


def coach_report_html(learning, mode_id: str, current_playstyle: str = "",
                      now=None) -> str:
    """The same own-data report as one self-contained dark HTML page."""
    progress = brawler_progress(learning)
    styles = playstyle_report(learning, mode_id, current=current_playstyle)
    plan = training_plan(learning, mode_id)
    form = form_comparison(learning)
    week = weekly_recap(learning, now=now)
    modes = mode_breakdown(learning)
    tilt = tilt_guard(learning)
    best_time = best_time_report(learning)
    streaks = brawler_streaks(learning)
    rows = progress["rows"]
    brawler_rows = []
    for row in rows:
        record = ("%d-%d" % (row["wins"], row["losses"])
                  if row["finished"] else "\u2014")
        block = ("%d/%d" % (row["done"], row["block_size"])
                 if row["finished"] else "no decided matches")
        brawler_rows.append((row["name"], row["sessions"], record,
                             _signed(row["win_rate"]), "%.1f" % row["rate"], block))
    style_rows = []
    for row in styles["rows"]:
        record = ("%d-%d" % (row["wins"], row["losses"])
                  if row["finished"] else "\u2014")
        style_rows.append((row["id"] + (" (best)" if row.get("best") else ""),
                           row["sessions"], record,
                           _signed(row["win_rate"] if row["finished"] else None),
                           "%.1f" % row["rate"]))
    mode_rows = []
    for row in modes["rows"]:
        record = ("%d-%d" % (row["wins"], row["losses"])
                  if row["decided"] else "\u2014")
        mode_rows.append((row["mode"], row["sessions"], record,
                          _signed(row["win_rate"]), row["goals"],
                          _clock(row["seconds"])))
    recent_rows = []
    recent = []
    if learning is not None:
        try:
            recent = list(learning.recent_rows(limit=10))
        except (AttributeError, TypeError, ValueError):
            recent = []
    for row in recent:
        known = BY_ID.get(row["brawler"])
        brawler = known.name if known is not None else (row["brawler"] or "\u2014")
        when = (time.strftime("%Y-%m-%d %H:%M", time.localtime(row["at"]))
                if row["at"] else "\u2014")
        recent_rows.append((when, row["mode"] or "\u2014", brawler,
                            row["playstyle"] or "\u2014", row["result"],
                            row["goals"], _clock(row["seconds"])))
    generated = time.strftime("%Y-%m-%d %H:%M:%S",
                              time.localtime(now if now is not None else time.time()))
    overall = ("%dW %dL \u00b7 %s" % (
        sum(row["wins"] for row in rows),
        sum(row["finished"] for row in rows) - sum(row["wins"] for row in rows),
        _signed(_rate(sum(row["wins"] for row in rows),
                      sum(row["finished"] for row in rows))))
        if rows else "no sessions yet")
    parts = [
        "<!doctype html>",
        "<html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
        "<title>VANTA coach report</title>",
        "<style>",
        ":root{color-scheme:dark}body{margin:0;background:#0d1013;color:#e7ecef;"
        "font:14px/1.5 ui-monospace,Consolas,monospace}main{max-width:880px;"
        "margin:0 auto;padding:24px 16px 48px}h1{font-size:20px;margin:0 0 4px}"
        "h2{font-size:13px;text-transform:lowercase;color:#9aa7b1;margin:26px 0 8px;"
        "letter-spacing:.04em}p{margin:6px 0}.meta{color:#9aa7b1;font-size:12px}"
        "table{width:100%;border-collapse:collapse;margin:8px 0;font-size:13px}"
        "th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #232b32}"
        "th{color:#9aa7b1;font-weight:400}td:first-child{color:#f0f3f5}"
        ".card{background:#151a1f;border:1px solid #232b32;border-radius:6px;padding:12px 14px}"
        ".empty{color:#9aa7b1}.note{color:#9aa7b1;font-size:12px;margin-top:24px}"
        "</style></head><body><main>",
        "<h1>vanta coach report</h1>",
        "<p class=\"meta\">mode: %s \u00b7 generated: %s</p>" % (
            html.escape(str(mode_id)), html.escape(generated)),
        "<h2>overall</h2><p>%s</p>" % html.escape(overall),
        "<h2>brawlers</h2>",
        _html_table(("brawler", "sessions", "W-L", "win rate",
                     "goals/session", "block"), brawler_rows),
        "<h2>playstyles in %s</h2>" % html.escape(str(mode_id)),
        _html_table(("playstyle", "sessions", "W-L", "win rate",
                     "goals/session"), style_rows),
        "<h2>focus</h2><div class=\"card\"><p>%s</p><p>form: %s</p>"
        "<p>week: %s</p><p>tilt: %s</p><p>best time: %s</p>"
        "<p>streak: %s</p></div>" % (
            html.escape(plan["text"]), html.escape(form["text"]),
            html.escape(week["text"]), html.escape(tilt["text"]),
            html.escape(best_time["text"]), html.escape(streaks["text"])),
        "<h2>by mode</h2>",
        _html_table(("mode", "sessions", "W-L", "win rate", "goals", "time"),
                    mode_rows),
        "<h2>recent matches</h2>",
        _html_table(("when", "mode", "brawler", "playstyle", "result",
                     "goals", "time"), recent_rows),
        "<p class=\"note\">Local history only \u00b7 W/L from finished "
        "matches \u00b7 the coach reads what happened, it does not invent numbers.</p>",
        "</main></body></html>",
    ]
    return "\n".join(parts) + "\n"


def export_coach_html(learning, mode_id: str, directory: str,
                      current_playstyle: str = "", now=None) -> dict:
    """Write the report to `coach-YYYYMMDD-HHMMSS.html` and return it."""
    text = coach_report_html(learning, mode_id, current_playstyle, now=now)
    os.makedirs(directory, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S",
                          time.localtime(now if now is not None else time.time()))
    path = os.path.join(directory, "coach-%s.html" % stamp)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return {"path": path, "text": text}


def export_coach_report(learning, mode_id: str, directory: str,
                        current_playstyle: str = "", now=None) -> dict:
    """Write the report as Markdown and HTML beside the matches CSV."""
    text = coach_report_text(learning, mode_id, current_playstyle)
    os.makedirs(directory, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S",
                          time.localtime(now if now is not None else time.time()))
    path = os.path.join(directory, "coach-%s.md" % stamp)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    html_result = export_coach_html(learning, mode_id, directory,
                                    current_playstyle, now=now)
    csv_result = _write_matches_csv(learning, directory, stamp)
    return {"path": path, "text": text, "html": html_result["path"],
            "csv": csv_result["path"], "matched": csv_result["rows"]}


def session_summary(rows) -> dict:
    """One run's recorded matches: totals and time per brawler.

    Only rows recorded by this app during this run are counted. A row with
    no result stays an open match, never a win or a loss.
    """
    clean = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        brawler = str(row.get("brawler") or "").strip().lower()
        if not brawler:
            continue
        try:
            goals = max(0, int(row.get("goals") or 0))
        except (TypeError, ValueError):
            goals = 0
        try:
            seconds = max(0.0, float(row.get("seconds") or 0.0))
        except (TypeError, ValueError):
            seconds = 0.0
        result = row.get("result")
        if result not in ("win", "loss", "open"):
            result = "open"
        clean.append({
            "brawler": brawler,
            "goals": goals,
            "seconds": seconds,
            "result": result,
            "mode": str(row.get("mode") or "").strip().lower(),
            "playstyle": os.path.basename(str(row.get("playstyle") or "")),
        })
    matches = len(clean)
    wins = sum(1 for row in clean if row["result"] == "win")
    losses = sum(1 for row in clean if row["result"] == "loss")
    decided = wins + losses
    goals = sum(row["goals"] for row in clean)
    seconds = sum(row["seconds"] for row in clean)
    per_brawler = {}
    for row in clean:
        item = per_brawler.setdefault(row["brawler"], {
            "id": row["brawler"], "matches": 0, "wins": 0, "losses": 0,
            "finished": 0, "goals": 0, "seconds": 0.0,
        })
        item["matches"] += 1
        item["goals"] += row["goals"]
        item["seconds"] += row["seconds"]
        if row["result"] in ("win", "loss"):
            item["finished"] += 1
            if row["result"] == "win":
                item["wins"] += 1
            else:
                item["losses"] += 1
    brawlers = []
    for item in per_brawler.values():
        known = BY_ID.get(item["id"])
        item["name"] = known.name if known is not None else item["id"]
        item["win_rate"] = (item["wins"] / item["finished"]
                             if item["finished"] else None)
        item["seconds"] = round(item["seconds"], 1)
        brawlers.append(item)
    brawlers.sort(key=lambda item: (-item["matches"], -item["seconds"], item["id"]))
    return {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "matches": matches,
        "finished": decided,
        "wins": wins,
        "losses": losses,
        "win_rate": (wins / decided) if decided else None,
        "goals": goals,
        "seconds": round(seconds, 1),
        "brawlers": brawlers,
    }


def _clock(seconds) -> str:
    total = max(0, int(round(float(seconds or 0.0))))
    return "%d:%02d" % (total // 60, total % 60)


def session_summary_markdown(data) -> str:
    data = data if isinstance(data, dict) else {}
    rate = data.get("win_rate")
    lines = [
        "# VANTA session summary",
        "",
        "generated: %s" % data.get("generated", ""),
        "matches: %d" % int(data.get("matches") or 0),
        "record: %dW %dL (%s)" % (
            int(data.get("wins") or 0), int(data.get("losses") or 0),
            _pct(rate) if rate is not None else "\u2014"),
        "goals: %d" % int(data.get("goals") or 0),
        "time: %s" % _clock(data.get("seconds") or 0.0),
        "",
        "## time per brawler",
        "",
    ]
    rows = data.get("brawlers") or []
    if not rows:
        lines.append("no matches recorded in this run")
    else:
        lines += ["| brawler | matches | W-L | win rate | goals | time |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for row in rows:
            record = ("%d-%d" % (row["wins"], row["losses"])
                      if row.get("finished") else "\u2014")
            lines.append("| %s | %d | %s | %s | %d | %s |" % (
                row.get("name") or row.get("id"), int(row["matches"]),
                record, _pct(row["win_rate"]) if row.get("win_rate") is not None
                else "\u2014", int(row["goals"]), _clock(row["seconds"])))
    return "\n".join(lines) + "\n"


def write_session_summary(rows, directory: str, now=None) -> dict:
    """Write this run's summary as markdown+JSON and return both paths."""
    import json
    data = session_summary(rows)
    folder = directory or "."
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S",
                          time.localtime(now if now is not None else time.time()))
    base = os.path.join(folder, "session-%s" % stamp)
    md_path = base + ".md"
    json_path = base + ".json"
    text = session_summary_markdown(data)
    with open(md_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    with open(json_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2)
    return {"markdown": md_path, "json": json_path, "text": text, "data": data}


def win_trend(learning, window: int = 4, max_points: int = 6) -> dict:
    """Decided-match win rate in windows, oldest to newest, for a sparkline.

    Needs two windows (eight decided matches by default) before it calls a
    trend; below that it returns the points it has and `enough=False`.
    """
    window = max(1, int(window))
    max_points = max(1, int(max_points))
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows(decided_only=True))
        except (AttributeError, TypeError, ValueError):
            rows = []
    rows = rows[:window * max_points]
    ordered = list(reversed(rows))
    points = []
    for start in range(0, len(ordered), window):
        chunk = ordered[start:start + window]
        if not chunk:
            continue
        wins = sum(1 for row in chunk if row.get("result") == "win")
        points.append({"wins": wins, "finished": len(chunk),
                       "rate": wins / len(chunk)})
    points = points[-max_points:]
    delta = None
    if len(points) >= 2:
        delta = points[-1]["rate"] - points[-2]["rate"]
    enough = len(ordered) >= 2 * window
    return {
        "points": points,
        "delta": delta,
        "enough": enough,
        "decided": len(ordered),
        "window": window,
        "need": max(0, 2 * window - len(ordered)),
    }


def tilt_guard(learning, streak: int = TILT_STREAK) -> dict:
    """Warn when the newest decided matches are a losing run.

    Counts only finished results from the saved history; open sessions
    neither extend nor break the run. The warning needs `streak` losses in
    a row at the newest end so the advice is about the last games played.
    """
    streak = max(1, int(streak))
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows(decided_only=True))
        except (AttributeError, TypeError, ValueError):
            rows = []
    losing = 0
    for row in rows:
        if row.get("result") == "loss":
            losing += 1
        else:
            break
    tilted = losing >= streak
    if tilted:
        text = "%d losses in a row \u00b7 take a break" % losing
    elif not rows:
        text = "no decided matches yet"
    elif losing:
        text = "%d loss%s, below the %d-loss warning" % (
            losing, "" if losing == 1 else "es", streak)
    else:
        text = "last result win"
    return {
        "losing": losing,
        "streak": streak,
        "tilted": tilted,
        "decided": len(rows),
        "text": text,
    }


def best_time_report(learning, min_decided: int = TIME_MIN_DECIDED,
                     min_band: int = TIME_MIN_BAND) -> dict:
    """Win rate by local time of day in four six-hour bands.

    Uses dated decided matches only. A band needs `min_band` decided games
    and the whole history needs `min_decided` before one is named the best;
    below that the report says how many more games it needs instead of
    crowning a lucky hour.
    """
    min_decided = max(1, int(min_decided))
    min_band = max(1, int(min_band))
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows(decided_only=True))
        except (AttributeError, TypeError, ValueError):
            rows = []
    dated = [row for row in rows if int(row.get("at") or 0) > 0]
    bands = [{"band": label, "start": start, "end": end,
              "wins": 0, "losses": 0, "decided": 0, "win_rate": None}
             for start, end, label in TIME_BANDS]
    for row in dated:
        hour = time.localtime(int(row["at"])).tm_hour
        index = min(len(bands) - 1, max(0, hour // 6))
        band = bands[index]
        if row.get("result") == "win":
            band["wins"] += 1
        else:
            band["losses"] += 1
        band["decided"] += 1
    for band in bands:
        if band["decided"]:
            band["win_rate"] = band["wins"] / band["decided"]
    eligible = [band for band in bands if band["decided"] >= min_band]
    eligible.sort(key=lambda band: (-band["win_rate"], -band["decided"],
                                    band["start"]))
    best = eligible[0] if eligible else None
    enough = bool(best is not None and len(dated) >= min_decided)
    if enough:
        need = 0
        text = "%s (%s, %d-%d)" % (
            best["band"], _pct(best["win_rate"]), best["wins"], best["losses"])
    else:
        best = None
        if len(dated) < min_decided:
            need = min_decided - len(dated)
            text = "need %d more decided matches" % need
        else:
            top_band = max((band["decided"] for band in bands), default=0)
            need = max(1, min_band - top_band)
            text = "need %d more decided matches in one time band" % need
    return {
        "bands": bands,
        "best": dict(best) if best is not None else None,
        "enough": enough,
        "dated": len(dated),
        "need": need,
        "text": text,
    }


def brawler_streaks(learning) -> dict:
    """Current and best win streak per brawler from decided history.

    Rows are read oldest to newest so a loss breaks the run. Only a brawler
    with `STREAK_MIN_DECIDED` decided matches and a best run of at least
    `STREAK_MIN_BEST` wins can be named the top streak.
    """
    rows = []
    if learning is not None:
        try:
            rows = list(learning.recent_rows(decided_only=True))
        except (AttributeError, TypeError, ValueError):
            rows = []
    per: dict = {}
    for row in reversed(rows):
        brawler_id = str(row.get("brawler") or "")
        if not brawler_id:
            continue
        entry = per.setdefault(brawler_id, {
            "id": brawler_id, "decided": 0, "wins": 0,
            "current": 0, "best": 0, "run": 0})
        entry["decided"] += 1
        if row.get("result") == "win":
            entry["wins"] += 1
            entry["run"] += 1
            entry["best"] = max(entry["best"], entry["run"])
        else:
            entry["run"] = 0
        entry["current"] = entry["run"]
    out = []
    for entry in per.values():
        known = BY_ID.get(entry["id"])
        out.append({
            "id": entry["id"],
            "name": known.name if known is not None else entry["id"],
            "decided": entry["decided"],
            "wins": entry["wins"],
            "current": entry["current"],
            "best": entry["best"],
            "win_rate": entry["wins"] / entry["decided"] if entry["decided"] else None,
        })
    out.sort(key=lambda row: (-row["best"], -row["current"],
                              -row["decided"], row["id"]))
    eligible = [row for row in out if row["best"] >= STREAK_MIN_BEST
                and row["decided"] >= STREAK_MIN_DECIDED]
    top = eligible[0] if eligible else None
    if top is not None:
        text = "%s %d wins \u00b7 %d decided" % (
            top["name"], top["best"], top["decided"])
    else:
        text = "no %d-win streak yet" % STREAK_MIN_BEST
    return {
        "rows": out,
        "top": dict(top) if top is not None else None,
        "text": text,
    }
