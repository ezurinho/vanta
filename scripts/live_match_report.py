#!/usr/bin/env python3
"""Per-match report from the farm logs. Read-only, no device.

`logs/farm-matches.jsonl` is the ledger. It has one row per match with the
result panel read: brawler, result, trophies, duration, kills, deaths and the
failure case. `logs/farm-auto.jsonl` has menu events with epoch timestamps,
so a match window gets its actions and recoveries. `logs/farm-live.out` has
only a session-level dodge summary at exit; it is reported as such, never
split into matches it cannot prove.

    python scripts/live_match_report.py
    python scripts/live_match_report.py --since "2026-12-09 22:00:00"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SINCE = "2026-12-09 22:00:00"
STAMP = "%Y-%m-%d %H:%M:%S"

DODGE_RE = re.compile(
    r"^\s*dodge\s+(\d+)\s+threats?\s+·\s+(\d+)\s+attempted\s+·\s+"
    r"(\d+)\s+dodged\s+·\s+(\d+)\s+failed\s+·\s+(\d+)\s+unresolved"
    r"(?:\s+·\s+(\S+)\s+success)?", re.MULTILINE)
ALLOW_RE = re.compile(r"^\s*allow\s+(\S+)", re.MULTILINE)


def read_jsonl(path: str) -> list[dict]:
    """Every complete JSON object in the file; a torn last line is skipped."""
    rows: list[dict] = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                rows.append(item)
    return rows


def parse_stamp(value) -> datetime | None:
    text = str(value or "")[:19]
    try:
        return datetime.strptime(text, STAMP)
    except ValueError:
        return None


def event_time(event: dict) -> datetime | None:
    for key in ("t", "timestamp"):
        try:
            moment = float(event[key])
        except (KeyError, TypeError, ValueError):
            continue
        try:
            return datetime.fromtimestamp(moment)
        except (OverflowError, OSError, ValueError):
            continue
    return None


def window(row: dict) -> tuple[datetime | None, datetime | None]:
    start = parse_stamp(row.get("started"))
    end = parse_stamp(row.get("ended"))
    if end is None and start is not None:
        try:
            end = start + timedelta(seconds=float(row.get("seconds") or 0.0))
        except (TypeError, ValueError):
            end = None
    return start, end


def session_tail(path: str) -> dict:
    """The last dodge and allow lines of the live output, as a session fact."""
    result = {"dodge": None, "allow": None}
    if not os.path.exists(path):
        return result
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    matches = list(DODGE_RE.finditer(text))
    if matches:
        found = matches[-1]
        result["dodge"] = {
            "threats": int(found.group(1)),
            "attempted": int(found.group(2)),
            "dodged": int(found.group(3)),
            "failed": int(found.group(4)),
            "unresolved": int(found.group(5)),
            "success": found.group(6),
            "scope": "session",
        }
    allow = ALLOW_RE.findall(text)
    if allow:
        result["allow"] = allow[-1]
    return result


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(
        value, bool) else None


def build(matches_path: str, auto_path: str, live_path: str,
          since: str) -> dict:
    auto_rows = read_jsonl(auto_path)
    events = []
    for event in auto_rows:
        moment = event_time(event)
        if moment is not None:
            events.append((moment, event))
    events.sort(key=lambda pair: pair[0])

    matches = []
    for row in read_jsonl(matches_path):
        started = str(row.get("started") or "")
        if not started or started < since:
            continue
        start, end = window(row)
        actions: dict[str, int] = {}
        recoveries = 0
        joined = 0
        if start is not None:
            for moment, event in events:
                if moment < start:
                    continue
                if end is not None and moment > end:
                    break
                joined += 1
                kind = event.get("event")
                if kind == "action":
                    name = str(event.get("action") or "?")
                    actions[name] = actions.get(name, 0) + 1
                elif kind == "recovery":
                    recoveries += 1
        matches.append({
            "started": started,
            "ended": row.get("ended") or None,
            "brawler": row.get("brawler") or None,
            "mode": row.get("mode") or None,
            "result": row.get("result") or "unknown",
            "panel": bool(row.get("panel")),
            "trophies_before": number(row.get("trophies_before")),
            "trophies_after": number(row.get("trophies_after")),
            "trophy_delta": number(row.get("trophy_delta")),
            "seconds": number(row.get("seconds")),
            "kills": number(row.get("kills")),
            "deaths": number(row.get("deaths")),
            "damage": number(row.get("damage")),
            "failure_state": row.get("failure_state") or "",
            "reason": row.get("reason") or "",
            "bad_frames": number(row.get("bad_frames")) or 0,
            "auto": {"events": joined, "actions": actions,
                     "recoveries": recoveries},
            "dodges_clear": None,
            "dodges_late": None,
            "dodges_blocked": None,
            "supers_proposed": None,
            "supers_fired": None,
            "avoidable_deaths": None,
        })

    missing = []
    if matches:
        if all(row["deaths"] is None for row in matches):
            missing.append({
                "field": "deaths",
                "why": "the result panel did not read the combat row",
            })
        if all(row["kills"] is None for row in matches):
            missing.append({
                "field": "kills",
                "why": "the result panel did not read the combat row",
            })
        if all(row["damage"] is None for row in matches):
            missing.append({
                "field": "damage",
                "why": "the result panel did not read the combat row",
            })
    missing.extend([
        {"field": "avoidable_deaths",
         "why": "the live route has no death cause; the video harness only "
                "models it"},
        {"field": "dodges_clear/dodges_late/dodges_blocked",
         "why": "the live route prints one dodge summary at exit, not a "
                "per-match event; farm-auto.jsonl has no dodge event"},
        {"field": "supers_proposed/supers_fired",
         "why": "no super event is logged; the daemon arms --allow attack "
                "only, so the super is blocked even when the engine says fire"},
    ])

    results = [row["result"] for row in matches]
    totals = {
        "matches": len(matches),
        "victories": results.count("victory"),
        "defeats": results.count("defeat"),
        "draws": results.count("draw"),
        "unknown": results.count("unknown"),
        "panel": sum(1 for row in matches if row["panel"]),
        "failed": sum(1 for row in matches if row["failure_state"]),
        "trophy_delta": sum(row["trophy_delta"] or 0 for row in matches)
        if any(row["trophy_delta"] is not None for row in matches) else None,
    }
    return {
        "schema": 1,
        "generated": datetime.now().strftime(STAMP),
        "since": since,
        "sources": {"matches": matches_path, "auto": auto_path,
                    "live": live_path},
        "matches": matches,
        "totals": totals,
        "session": session_tail(live_path),
        "missing": missing,
    }


def cell(value) -> str:
    if value is None:
        return "n/d"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return "%.1f" % value
    return str(value)


def markdown(report: dict) -> str:
    lines = ["# Live match report", "",
             "Since `%s`. Generated `%s`." % (report["since"],
                                              report["generated"]),
             ""]
    matches = report["matches"]
    if not matches:
        lines.append("No match rows in the window.")
    else:
        lines.append("| # | start | brawler | result | trophies | deaths | "
                     "secs | panel | dodges good/total | supers fired |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|")
        for index, row in enumerate(matches, 1):
            trophies = "n/d"
            if row["trophies_before"] is not None:
                trophies = str(row["trophies_before"])
                if row["trophies_after"] is not None:
                    delta = row["trophy_delta"]
                    trophies += " -> %s (%+d)" % (row["trophies_after"],
                                                  delta or 0)
            lines.append("| %d | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                         % (index, row["started"][11:19],
                            cell(row["brawler"]), cell(row["result"]),
                            trophies, cell(row["deaths"]),
                            cell(row["seconds"]), cell(row["panel"]),
                            "n/d", "n/d"))
    lines += ["", "## Totals", ""]
    for key in ("matches", "victories", "defeats", "draws", "unknown",
                "panel", "failed", "trophy_delta"):
        lines.append("- %s: %s" % (key, cell(report["totals"][key])))
    lines += ["", "## Missing counters", ""]
    for item in report["missing"]:
        lines.append("- `%s`: %s" % (item["field"], item["why"]))
    lines += ["", "## Session (not per match)", ""]
    dodge = report["session"].get("dodge")
    if dodge:
        lines.append("- dodges: %d threats, %d attempted, %d dodged, "
                     "%d failed, %d unresolved, success %s"
                     % (dodge["threats"], dodge["attempted"], dodge["dodged"],
                        dodge["failed"], dodge["unresolved"],
                        dodge["success"] or "n/d"))
    else:
        lines.append("- dodges: no session summary in farm-live.out yet")
    lines.append("- allow list: %s" % (report["session"].get("allow")
                                       or "n/d"))
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="live_match_report")
    parser.add_argument("--matches", default=os.path.join(
        ROOT, "logs", "farm-matches.jsonl"))
    parser.add_argument("--auto", default=os.path.join(
        ROOT, "logs", "farm-auto.jsonl"))
    parser.add_argument("--live-out", default=os.path.join(
        ROOT, "logs", "farm-live.out"))
    parser.add_argument("--since", default=DEFAULT_SINCE)
    parser.add_argument("--json-out", default=os.path.join(
        ROOT, "logs", "live-match-report.json"))
    parser.add_argument("--md-out", default=os.path.join(
        ROOT, "logs", "live-match-report.md"))
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    report = build(args.matches, args.auto, args.live_out, args.since)
    text = markdown(report)
    with open(args.json_out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    with open(args.md_out, "w", encoding="utf-8") as handle:
        handle.write(text)
    if not args.quiet:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
