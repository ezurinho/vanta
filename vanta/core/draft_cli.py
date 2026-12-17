"""`python -m vanta draft`: the draft plan on stdout, no window.

Builds the same six-slot Ranked plan the History card shows: the local
snapshot from the logs folder, the saved own record, the mode and map.
Writes nothing. An unknown mode or a map from another mode is a usage
error (exit 2). `--json` prints the plan as one JSON object.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import draft, mapdata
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
    result = draft.team_plan(learning, mode_id, map_id, snapshot)
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(format_plan(result, snapshot), end="")
    return 0
