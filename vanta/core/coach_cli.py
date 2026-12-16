"""`python -m vanta coach`: the own-data coach report on stdout.

Reads the same `learning.json` the app writes and prints the report
`export_coach_report()` saves to Markdown, with nothing written and no window
opened. `--mode all` (the default) pools every mode for the brawler table and
the playstyle table; a mode id narrows the report to that mode's own sessions.
A mode id the game does not list is a usage error, not an empty report.
"""
from __future__ import annotations

import argparse
import sys

from .coach import coach_report_text
from .learning import Learning
from .modes import MODES


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta coach",
        description="Print the coach report from the sessions this app played. "
                    "Reads learning.json; writes nothing.")
    parser.add_argument("--mode", default="all",
                        help="mode id, or all for every mode")
    args = parser.parse_args(argv)
    mode_id = str(args.mode or "").strip().lower()
    if mode_id and mode_id != "all" and mode_id not in MODES:
        print("unknown mode: %s\nchoose from: %s"
              % (mode_id, ", ".join(sorted(MODES))), file=sys.stderr)
        return 2
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    learning = Learning()
    print(coach_report_text(learning, "" if mode_id == "all" else mode_id),
          end="")
    return 0
