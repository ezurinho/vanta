"""Decision help built only from the sessions this app actually played.

Two questions a player asks before a match: which brawler is working for me,
and which playstyle file is winning in this mode. Both answers read the same
Learning file the auto pick already uses, keep the sample visible, and refuse
to crown a winner from one lucky result. The report export writes that same
data to a small Markdown file so it can be read outside the app.
"""
from __future__ import annotations

import csv
import os
import time

from .brawlers import BY_ID

TRACK_BLOCK = 5
MIN_PLAYSTYLE_FINISHED = 2
CONFIDENT_PLAYSTYLE_FINISHED = 4
CONFIDENT_PLAYSTYLE_RATE = 0.55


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
    lines += ["", "## focus", "", plan["text"],
              "form: %s" % form["text"]]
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

def export_coach_report(learning, mode_id: str, directory: str,
                        current_playstyle: str = "", now=None) -> dict:
    """Write the report to `coach-YYYYMMDD-HHMMSS.md` and return it."""
    text = coach_report_text(learning, mode_id, current_playstyle)
    os.makedirs(directory, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S",
                          time.localtime(now if now is not None else time.time()))
    path = os.path.join(directory, "coach-%s.md" % stamp)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    csv_result = _write_matches_csv(learning, directory, stamp)
    return {"path": path, "text": text, "csv": csv_result["path"],
            "matched": csv_result["rows"]}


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
