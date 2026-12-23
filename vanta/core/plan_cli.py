"""`python -m vanta plan`: show, set, export or import the farm plan.

The plan built on the Brawlers page lives in settings.json. This command
reads and writes the same key, so a plan can be typed once, copied to another
machine or kept in a text file. No window is opened and nothing else in the
settings file changes.
"""
from __future__ import annotations

import argparse
import sys

from .farmplan import normalise_plan, parse_plan_text, plan_text
from .resources import load_settings, save_settings


def plan_line(plan):
    rows = normalise_plan(plan)
    if not rows:
        return "farm plan: empty"
    return "farm plan: " + ", ".join(
        "%s %d" % (row["brawler"], row["target"]) for row in rows)


def _save(settings, plan) -> int:
    if save_settings(dict(settings, farm_plan=plan)):
        print(plan_line(plan))
        return 0
    print("could not save the settings file", file=sys.stderr)
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta plan",
        description="Show, set, export or import the farm plan "
                    "(the queue full auto plays in order).")
    parser.add_argument("--set", dest="text", default=None, metavar="PLAN",
                        help="set the plan: bull=500,piper=1000 "
                             "(an empty value clears it)")
    parser.add_argument("--clear", action="store_true",
                        help="remove every brawler from the plan")
    parser.add_argument("--export", default=None, metavar="PATH",
                        help="write the plan to a text file")
    parser.add_argument("--import", dest="import_path", default=None,
                        metavar="PATH",
                        help="replace the plan with a saved text file")
    args = parser.parse_args(argv)
    chosen = sum((args.text is not None, bool(args.clear),
                  args.export is not None, args.import_path is not None))
    if chosen > 1:
        print("choose one of --set, --clear, --export or --import",
              file=sys.stderr)
        return 2
    settings = load_settings()
    plan = normalise_plan(settings.get("farm_plan"))
    if args.clear:
        return _save(settings, [])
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
