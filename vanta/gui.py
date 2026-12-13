"""GUI entry point: python -m vanta.gui"""
from __future__ import annotations

import argparse
import sys

from . import __version__


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="vanta-gui")
    parser.add_argument("--version", action="version",
                        version="VANTA %s" % __version__)
    parser.add_argument("--selftest", action="store_true",
                        help="build the UI, run a few frames, write ui-selftest.txt")
    parser.add_argument("--out", default="ui-selftest.txt")
    parser.add_argument("--ui-smoke", action="store_true",
                        help="open the real window, prove Tk mapped it and close it")
    parser.add_argument("--mode", default=None,
                        help="override the saved mode for this launch")
    parser.add_argument("--background", "--minimized", "--silent", action="store_true",
                        dest="background", help="start in the taskbar, do not steal focus")
    # The update helper is the same windowed exe started from a temp copy.
    # It must dispatch before the UI import: no Tk, no window, no focus.
    parser.add_argument("--apply-update", action="store_true",
                        help=argparse.SUPPRESS)
    parser.add_argument("--parent-pid", type=int, default=0,
                        help=argparse.SUPPRESS)
    parser.add_argument("--relaunch", action="store_true",
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.apply_update:
        from .core.update_handoff import apply_after_parent
        return apply_after_parent(args.parent_pid, relaunch=args.relaunch)

    # A fallback swap can leave VANTA.exe.old beside the new exe. The frozen
    # entry point (run_gui.py) repairs before the package is imported; this
    # second call covers `python -m vanta.gui` in a frozen layout.
    if getattr(sys, "frozen", False):
        try:
            from .core.updates import repair_install
            repair_install()
        except Exception:
            # The frozen entry point already repaired; a failure here must
            # not keep a working app from opening.
            pass

    if args.ui_smoke:
        from .ui.ui_smoke import smoke_ui
        return smoke_ui()

    from .ui.app import run_ui, selftest_ui
    if args.selftest:
        return selftest_ui(args.out)
    return run_ui(args.mode, background=args.background)


if __name__ == "__main__":
    sys.exit(main())
