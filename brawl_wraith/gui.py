"""GUI entry point: python -m brawl_wraith.gui"""
from __future__ import annotations

import argparse
import sys

from . import __version__


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="wraith-gui")
    parser.add_argument("--version", action="version",
                        version="Wraith %s" % __version__)
    parser.add_argument("--selftest", action="store_true",
                        help="build the UI, run a few frames, write ui-selftest.txt")
    parser.add_argument("--out", default="ui-selftest.txt")
    parser.add_argument("--mode", default=None,
                        help="override the saved mode for this launch")
    parser.add_argument("--background", "--minimized", "--silent", action="store_true",
                        dest="background", help="start in the taskbar, do not steal focus")
    args = parser.parse_args(argv)

    from .ui import run_ui, selftest_ui
    if args.selftest:
        return selftest_ui(args.out)
    return run_ui(args.mode, background=args.background)


if __name__ == "__main__":
    sys.exit(main())
