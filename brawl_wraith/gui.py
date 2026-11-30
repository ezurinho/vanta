"""GUI entry point: python -m brawl_wraith.gui"""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="brawl-wraith-gui")
    parser.add_argument("--selftest", action="store_true",
                        help="build the UI, run a few frames, write ui-selftest.txt")
    parser.add_argument("--out", default="ui-selftest.txt")
    parser.add_argument("--mode", default="brawl_ball")
    args = parser.parse_args(argv)

    from .ui import run_ui, selftest_ui
    if args.selftest:
        return selftest_ui(args.out)
    return run_ui(args.mode)


if __name__ == "__main__":
    sys.exit(main())
