"""`python -m vanta draft`: the draft plan on stdout, no window.

Builds the same six-slot Ranked plan the History card shows: the local
snapshot from the logs folder, the saved own record, the mode and map.
Writes nothing. An unknown mode or a map from another mode is a usage
error (exit 2). `--json` prints the plan as one JSON object.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import draft, draft_ocr, draft_reader, mapdata, screencap
from .draft import normalise_snapshot
from .learning import Learning
from .modes import MODES
from .resources import logs_dir


def format_plan(result: dict, snapshot: dict | None = None) -> str:
    lines = ["draft plan · %s" % result.get("mode", "")]
    if not result.get("plan"):
        lines.append("no ranked draft for this mode")
        return "\n".join(lines) + "\n"
    meta = normalise_snapshot(snapshot or {})
    lines.append(
        "meta: %s · %d brawlers · %d maps · %d bans"
        % ("local meta" if meta["brawlers"] else "local fit only",
           len(meta["brawlers"]), len(meta["maps"]), len(meta["bans"])))
    for entry in result.get("slots") or []:
        pick = entry.get("pick")
        if not pick:
            lines.append("%d %s: %s"
                         % (entry["slot"], entry["side"], entry["reason"]))
            continue
        parts = ["%d %s: %s %d%%" % (entry["slot"], entry["side"],
                                      pick["name"], pick["draft_match"])]
        if pick.get("why"):
            parts.append(" · ".join(pick["why"].split(" · ")[:3]))
        lines.append("  ".join(parts))
    return "\n".join(lines) + "\n"


def format_bans(result: dict) -> str:
    lines = ["ban these \u00b7 %s \u00b7 %s"
             % (result.get("mode", ""), result.get("map_name", "") or "no map")]
    rows = result.get("bans") or []
    if not rows:
        lines.append("no ban target left in the pool")
        return "\n".join(lines) + "\n"
    if not result.get("has_meta"):
        lines.append("local fit only \u00b7 add a draft-meta.json for meta bans")
    for index, row in enumerate(rows, 1):
        why = " \u00b7 ".join(row["why"].split(" \u00b7 ")[:2]) if row.get("why") else ""
        lines.append("%d %s %d%%%s" % (index, row["name"], row.get("draft_match", 0),
                                      (" \u00b7 " + why) if why else ""))
    return "\n".join(lines) + "\n"


def format_vs(result: dict) -> str:
    foes = ", ".join(result.get("foes") or []) or "none known"
    lines = ["vs picks \u00b7 %s \u00b7 vs %s" % (result.get("mode", ""), foes)]
    answers = result.get("answers") or []
    if not answers:
        lines.append("no snapshotted counter for those picks; best local fits instead:")
        for row in result.get("rest") or []:
            lines.append("  %s %d%%" % (row["name"], row["draft_match"]))
        return "\n".join(lines) + "\n"
    for index, row in enumerate(answers, 1):
        lines.append("%d %s %d%% \u00b7 answers %s"
                     % (index, row["name"], row["draft_match"],
                        ", ".join(row.get("counters_foes") or [])))
    total = len(result.get("foes") or [])
    covered = result.get("covered_foes") or []
    if total:
        lines.append("answers %d of %d foe%s%s"
                     % (len(covered), total, "" if total == 1 else "s",
                        "" if result.get("answers_every_foe")
                        else "; open: " + ", ".join(result.get("uncovered_foes") or [])))
    return "\n".join(lines) + "\n"


def format_brief(result: dict) -> str:
    lines = ["brief \u00b7 %s \u00b7 %s"
             % (result.get("mode", ""), result.get("map_name", "") or "no map")]
    line = result.get("line") or ""
    lines.append(line if line else "no pick in the pool")
    if not result.get("has_meta"):
        lines.append("local fit only \u00b7 add a draft-meta.json for meta bans and counters")
    return "\n".join(lines) + "\n"


def format_history(entries) -> str:
    head = "history \u00b7 %d drafts" % len(entries)
    record = draft.history_record(entries)
    if record:
        head += " \u00b7 " + record
    lines = [head, draft.history_line(entries)]
    by_mode = draft.history_summary_line(entries)
    if by_mode:
        lines.append(by_mode)
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta draft",
        description="Print the six-slot draft plan from the local snapshot "
                    "and saved matches. Reads learning.json and the local "
                    "draft-meta.json; writes nothing.",
        epilog="made by ezur")
    parser.add_argument("--mode", default="gem_grab",
                        help="mode id (default gem_grab)")
    parser.add_argument("--map", dest="map_id", default="",
                        help="map id or slug of that mode; empty uses the default map")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the plan as JSON")
    parser.add_argument("--vs", dest="vs", default="",
                        help="comma-separated brawler ids or names the other "
                             "side already took: print the answers instead "
                             "of the six-slot plan")
    parser.add_argument("--read", dest="read", default="",
                        help="draft text seen on screen (lines like "
                             "'bans: bull' / 'allies: shelly' / 'foes: edgar'): "
                             "print the next pick for the side on turn")
    parser.add_argument("--ban", dest="ban", action="store_true",
                        help="print the strongest threats to ban for this mode "
                             "and map: the full pool draft score, with the "
                             "reason on each row")
    parser.add_argument("--brief", dest="brief", action="store_true",
                        help="print one line for the whole draft: the top ban, "
                             "the first pick and the answer to --vs foes")
    parser.add_argument("--history", dest="history", action="store_true",
                        help="save the draft brief to draft-history.json in the "
                             "logs folder (last 10, newest first) and print the "
                             "history line; add --result w|l to mark the outcome")
    parser.add_argument("--result", dest="result", default="",
                        help="outcome of the draft saved with --history: w or l "
                             "(with no --history, marks the newest saved draft)")
    parser.add_argument("--banned", dest="banned", default="",
                        help="comma-separated brawlers already banned in this "
                             "draft; --ban skips them")
    parser.add_argument("--first", dest="first", default="ally",
                        choices=("ally", "foe"),
                        help="which side picks first in this draft (default ally)")
    parser.add_argument("--shot", dest="shot", default="",
                        help="screenshot of the draft screen: read the brawler "
                             "names from the named slots with a template bank "
                             "and answer like --read; needs draft-layout.json "
                             "and draft-templates/ next to the screenshot or "
                             "given with --layout and --templates")
    parser.add_argument("--layout", dest="layout", default="",
                        help="path to the draft-layout.json used by --shot")
    parser.add_argument("--templates", dest="templates", default="",
                        help="folder of <id>.png templates used by --shot")
    parser.add_argument("--grab", dest="grab", nargs="?", const="", default=None,
                        help="grab the screen into a temporary PNG and read it "
                             "like --shot: X,Y,W,H for one rectangle, or no "
                             "value for the primary monitor")
    args = parser.parse_args(argv)
    mode_id = str(args.mode or "").strip().lower()
    if mode_id not in MODES:
        print("unknown mode: %s\nchoose from: %s"
              % (mode_id, ", ".join(sorted(MODES))), file=sys.stderr)
        return 2
    map_id = str(args.map_id or "").strip()
    if map_id:
        found = mapdata.by_id(map_id) or mapdata.by_slug(map_id)
        if found is None or found.mode != mapdata.normalise(mode_id):
            print("map %s is not in mode %s" % (map_id, mode_id), file=sys.stderr)
            return 2
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    learning = Learning()
    snapshot, _error = draft.load_from_dir(logs_dir())
    shot_path = str(args.shot or "").strip()
    if args.grab is not None:
        rect = None
        if str(args.grab).strip():
            rect = screencap.parse_rect(args.grab)
            if rect is None:
                print("bad --grab rectangle: %s (use X,Y,W,H with whole numbers)"
                      % args.grab, file=sys.stderr)
                return 2
        shot_path, grab_error = screencap.grab_region(rect)
        if grab_error:
            print("screen capture failed: %s" % grab_error, file=sys.stderr)
            return 1
    if shot_path:
        reader = draft_ocr
        layout = args.layout or os.path.join(os.path.dirname(shot_path), draft_ocr.LAYOUT_NAME)
        templates = args.templates or os.path.join(os.path.dirname(shot_path), draft_ocr.TEMPLATES_DIR)
        read = reader.read_draft(shot_path, layout, templates)
        if read["status"] != "ok" or not read.get("text"):
            if args.as_json:
                print(json.dumps(read, ensure_ascii=False))
            else:
                print(reader.format_read(read), end="")
            return 0
        result = draft_reader.live_advice(learning, mode_id, snapshot, read["text"],
                                          map_id=map_id, first=args.first)
        result["read"] = {"status": read["status"], "slots": read["slots"]}
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(reader.format_read(read), end="")
            print(draft_reader.format_live(result), end="")
        return 0
    if str(args.read or "").strip():
        reader = draft_reader
        result = reader.live_advice(learning, mode_id, snapshot, args.read,
                                    map_id=map_id, first=args.first)
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(reader.format_live(result), end="")
        return 0
    banned = [part.strip() for part in str(args.banned or "").split(",") if part.strip()]
    if args.history or (str(args.result or "").strip() and not args.brief):
        logs = logs_dir()
        if args.history:
            foes = [part.strip() for part in str(args.vs or "").split(",") if part.strip()]
            brief = draft.team_brief(learning, mode_id, map_id, snapshot,
                                     banned=banned, foes=foes)
            entry = draft.history_add(logs, brief, args.result)
            if not entry:
                print("could not save the draft history", file=sys.stderr)
                return 1
        else:
            entry, error = draft.history_result(logs, args.result)
            if error:
                print("history: %s" % error, file=sys.stderr)
                return 2
        entries = draft.load_history(draft.history_path(logs))
        if args.as_json:
            print(json.dumps({"entry": entry, "entries": entries,
                              "line": draft.history_line(entries),
                              "record": draft.history_record(entries),
                              "summary": draft.history_summary(entries)},
                             ensure_ascii=False))
        else:
            print(format_history(entries), end="")
        return 0
    if args.brief:
        foes = [part.strip() for part in str(args.vs or "").split(",") if part.strip()]
        result = draft.team_brief(learning, mode_id, map_id, snapshot,
                                  banned=banned, foes=foes)
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(format_brief(result), end="")
        return 0
    if args.ban:
        result = draft.ban_advice(learning, mode_id, map_id, snapshot, banned=banned)
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(format_bans(result), end="")
        return 0
    foes = [part.strip() for part in str(args.vs or "").split(",") if part.strip()]
    if foes:
        result = draft.vs_picks(learning, mode_id, map_id, snapshot, foes=foes)
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(format_vs(result), end="")
        return 0
    result = draft.team_plan(learning, mode_id, map_id, snapshot)
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(format_plan(result, snapshot), end="")
    return 0
