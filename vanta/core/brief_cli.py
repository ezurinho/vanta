"""`python -m vanta brief`: the daily brief on stdout, no window.

Reads the same saved index, farm ledger, settings and grid trophies the Home
and History pages read. `--json` prints the same object for scripts.
"""
from __future__ import annotations

import argparse
import json
import sys

from .brief import build_brief, format_brief


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta brief",
        description="Print the daily brief: the week, today, the trophy goal "
                    "and the farm plan. Reads the saved data; writes nothing.")
    parser.add_argument("--json", action="store_true",
                        help="print the brief as JSON")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    data = build_brief()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(format_brief(data))
    return 0
