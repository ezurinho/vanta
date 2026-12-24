"""`python -m vanta backup`: save or restore the settings, learning and options.

One file holds the settings, the learning and the playstyle options. The
command writes a backup to the logs folder (or a path) and restores one
from a path or the newest backup in the logs folder. No window is opened.
"""
from __future__ import annotations

import argparse
import sys

from . import backup


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta backup",
        description="Save the settings, learning and playstyle options to one "
                    "file, or restore them from a backup file.")
    parser.add_argument("--export", nargs="?", const="", default=None,
                        metavar="PATH",
                        help="write a backup file (default: the logs folder)")
    parser.add_argument("--import", dest="import_path", default=None,
                        metavar="PATH",
                        help="restore a backup file")
    parser.add_argument("--latest", action="store_true",
                        help="restore the newest backup in the logs folder")
    args = parser.parse_args(argv)
    chosen = sum((args.export is not None, args.import_path is not None,
                  bool(args.latest)))
    if chosen > 1:
        print("choose one of --export, --import or --latest", file=sys.stderr)
        return 2
    if args.latest:
        path = backup.latest_backup()
        if not path:
            print("no backup found", file=sys.stderr)
            return 1
        args.import_path = path
    if args.import_path is not None:
        try:
            written = backup.import_backup(args.import_path)
        except ValueError as error:
            print("bad backup: %s" % error, file=sys.stderr)
            return 2
        parts = [name for name in ("settings", "learning", "playstyle_options")
                 if written.get(name)]
        print("backup restored: %s" % ", ".join(parts))
        return 0
    path = args.export if args.export else None
    try:
        out = backup.export_backup(path=path)
    except OSError as error:
        print("could not write the backup: %s" % error, file=sys.stderr)
        return 1
    print("backup saved: %s" % out)
    return 0
