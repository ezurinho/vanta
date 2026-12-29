"""`python -m vanta plan`: show, set, sort, check, build, export or import the plan.

The plan built on the Brawlers page lives in settings.json. This command
reads and writes the same key, so a plan can be typed once, copied to another
machine or kept in a text file. No window is opened and nothing else in the
settings file changes.
"""
from __future__ import annotations

import argparse
import json
import sys

from .brawlers import BY_ID, resolve
from .farmplan import (
    PUSH_TARGET,
    ladder_plan,
    normalise_plan,
    normalise_target,
    parse_plan_text,
    plan_counts,
    plan_needs_ledger,
    plan_needs_trophies,
    plan_progress,
    plan_row_progress,
    plan_row_text,
    plan_target,
    plan_text,
    push_all_plan,
    set_target,
    sort_plan,
)
from .farmstats import read_grid_trophies, stats_paths
from .history_week import farm_ledger_rows
from .resources import load_settings, save_settings


def plan_line(plan):
    rows = normalise_plan(plan)
    if not rows:
        return "farm plan: empty"
    return "farm plan: " + ", ".join(plan_row_text(row) for row in rows)


def _save(settings, plan) -> int:
    if save_settings(dict(settings, farm_plan=plan)):
        print(plan_line(plan))
        return 0
    print("could not save the settings file", file=sys.stderr)
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta plan",
        description="Show, set, sort, check, build, export or import the farm "
                    "plan (the queue full auto plays in order).")
    parser.add_argument("--set", dest="text", default=None, metavar="PLAN",
                        help="set the plan: bull=500,piper=w3,carl=wins10 "
                             "(an empty value clears it)")
    parser.add_argument("--clear", action="store_true",
                        help="remove every brawler from the plan")
    parser.add_argument("--remove", default=None, metavar="NAME",
                        help="remove one brawler from the plan")
    parser.add_argument("--sort", default=None, choices=("target", "name"),
                        help="sort the plan by target (lowest first) or name")
    parser.add_argument("--push-all", dest="push_all", action="store_true",
                        help="fill the plan with every known brawler under "
                             "1000 trophies from the last grid read")
    parser.add_argument("--ladder", action="store_true",
                        help="fill the plan with the next target above each "
                             "brawler's trophies from the last grid read")
    parser.add_argument("--target", type=int, default=None, metavar="N",
                        help="with --push-all or --ladder: the trophy target "
                             "(100, 250, 500, 750 or 1000)")
    parser.add_argument("--progress", action="store_true",
                        help="show how many plan rows are done and the next "
                             "brawler from the saved data")
    parser.add_argument("--json", action="store_true",
                        help="with --progress: print the progress as JSON")
    parser.add_argument("--export", default=None, metavar="PATH",
                        help="write the plan to a text file")
    parser.add_argument("--import", dest="import_path", default=None,
                        metavar="PATH",
                        help="replace the plan with a saved text file")
    args = parser.parse_args(argv)
    chosen = sum((args.text is not None, bool(args.clear),
                  args.remove is not None, args.sort is not None,
                  bool(args.push_all), bool(args.ladder), bool(args.progress),
                  args.export is not None, args.import_path is not None))
    if chosen > 1:
        print("choose one of --set, --clear, --remove, --sort, --push-all, "
              "--ladder, --progress, --export or --import", file=sys.stderr)
        return 2
    if args.target is not None and not (args.push_all or args.ladder):
        print("choose --target with --push-all or --ladder", file=sys.stderr)
        return 2
    if args.json and not args.progress:
        print("choose --json with --progress", file=sys.stderr)
        return 2
    target = PUSH_TARGET
    if args.target is not None:
        target = normalise_target(args.target)
        if not target:
            print("bad target: %s (choose 100, 250, 500, 750, 1000)"
                  % args.target, file=sys.stderr)
            return 2
    settings = load_settings()
    plan = normalise_plan(settings.get("farm_plan"))
    if args.clear:
        return _save(settings, [])
    if args.remove is not None:
        unit = resolve(args.remove)
        if unit is None:
            print("unknown brawler: %s" % args.remove, file=sys.stderr)
            return 2
        if not plan_target(plan, unit.id):
            print("not in plan: %s" % args.remove, file=sys.stderr)
            return 2
        return _save(settings, set_target(plan, unit.id, 0))
    if args.sort is not None:
        return _save(settings, sort_plan(plan, args.sort))
    if args.push_all:
        trophies = read_grid_trophies(stats_paths())
        plan, skipped = push_all_plan(trophies, target=target)
        if not plan:
            known = [name for name in trophies if resolve(name) is not None]
            if known:
                print("every brawler is at %d or more" % target,
                      file=sys.stderr)
            else:
                print("no trophies read yet", file=sys.stderr)
            return 1
        code = _save(settings, plan)
        if code == 0 and skipped:
            print("%d known brawlers left out" % skipped)
        return code
    if args.ladder:
        trophies = read_grid_trophies(stats_paths())
        plan, skipped = ladder_plan(trophies, cap=target)
        if not plan:
            known = [name for name in trophies if resolve(name) is not None]
            if known:
                print("every brawler is at %d or more" % target,
                      file=sys.stderr)
            else:
                print("no trophies read yet", file=sys.stderr)
            return 1
        code = _save(settings, plan)
        if code == 0 and skipped:
            print("%d known brawlers left out" % skipped)
        return code
    if args.progress:
        if not plan:
            if args.json:
                print(json.dumps({"done": 0, "total": 0, "next": None,
                                  "rows": []}))
            else:
                print("plan progress: empty")
            return 0
        trophies = {}
        if plan_needs_trophies(plan):
            raw = read_grid_trophies(stats_paths())
            trophies = {name: value for name, value in raw.items()
                        if resolve(name) is not None}
            if not trophies:
                print("plan progress: no trophies read yet", file=sys.stderr)
                return 1
        counts = {}
        if plan_needs_ledger(plan):
            counts = plan_counts(plan, farm_ledger_rows())
        progress = plan_progress(plan, trophies, **counts)
        if args.json:
            print(json.dumps({
                "done": progress["done"],
                "total": progress["total"],
                "next": progress["next"],
                "rows": plan_row_progress(plan, trophies, **counts),
            }, ensure_ascii=False))
            return 0
        line = "plan progress: %d of %d done" % (progress["done"],
                                                 progress["total"])
        if progress["next"]:
            unit = BY_ID.get(progress["next"])
            name = unit.name if unit is not None else progress["next"]
            line += ", next: %s" % name
        print(line)
        return 0
    if args.import_path is not None:
        try:
            with open(args.import_path, encoding="utf-8") as handle:
                text = handle.read()
        except OSError as error:
            print("cannot read %s: %s" % (args.import_path, error),
                  file=sys.stderr)
            return 1
        try:
            plan = parse_plan_text(text)
        except ValueError as error:
            print("bad plan: %s" % error, file=sys.stderr)
            return 2
        return _save(settings, plan)
    if args.text is not None:
        if not args.text.strip():
            plan = []
        else:
            try:
                plan = parse_plan_text(args.text)
            except ValueError as error:
                print("bad plan: %s" % error, file=sys.stderr)
                return 2
        return _save(settings, plan)
    if args.export is not None:
        try:
            with open(args.export, "w", encoding="utf-8") as handle:
                handle.write(plan_text(plan) + "\n")
        except OSError as error:
            print("cannot write %s: %s" % (args.export, error),
                  file=sys.stderr)
            return 1
        print("exported %d brawlers to %s" % (len(plan), args.export))
        return 0
    print(plan_line(plan))
    return 0
