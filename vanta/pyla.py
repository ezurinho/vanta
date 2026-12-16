"""Console editor for .pyla playstyles. No Tk, no capture, no game.

    python -m vanta.pyla list --dir playstyles
    python -m vanta.pyla validate playstyles/universal.pyla
    python -m vanta.pyla create --id mine --name "Mine" --from playstyles/universal.pyla
    python -m vanta.pyla duplicate ball_hawk --as hawk_copy
    python -m vanta.pyla edit mine --set aggression=1.2 --set dodge.threat_priority=soonest
    python -m vanta.pyla export --out playstyles/current.pyla

The UI can call the same data layer (``vanta.core.pyla``) later: this command
only paints the operations in a terminal.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

from .core.projectiles import load_config
from .core.pyla import (
    HP_PARAMETERS,
    PylaDocument,
    PylaError,
    discover,
    parse_file,
    parse_text,
    parse_value,
    resolve,
    save_document,
    set_field,
)
from .core.resources import playstyle_path


def _folder(value: str | None) -> str:
    return value or os.environ.get("VANTA_PLAYSTYLE_DIR") or playstyle_path("")


def _target(folder: str, playstyle_id: str) -> str:
    return os.path.join(folder, playstyle_id + ".pyla")


def _create(args) -> int:
    folder = _folder(args.dir)
    if "id" not in args or not args.id:
        print("create: --id is required", file=sys.stderr)
        return 2
    target = _target(folder, args.id)
    if os.path.exists(target) and not args.force:
        print("create: %s already exists; use --force" % target, file=sys.stderr)
        return 2
    template = None
    source = args.from_file
    if source:
        template = parse_file(source)
    else:
        bundled = os.path.join(folder, "universal.pyla")
        if os.path.isfile(bundled):
            template = parse_file(bundled)
    if template is None:
        template = PylaDocument(
            id=args.id,
            name=args.name,
            author=args.author or "unknown",
            date=date.today().isoformat(),
            body="movement = (0.0, 0.0)\n",
        )
    document = replace(
        template, id=args.id,
        name=args.name or template.name,
        description=(args.description if args.description is not None
                     else template.description),
        author=(args.author if args.author is not None else template.author),
        date=(args.date if args.date is not None else date.today().isoformat()),
        path=target,
    )
    written = save_document(target, document)
    print("wrote %s (%s)" % (target, written.id))
    return 0


def _duplicate(args) -> int:
    folder = _folder(args.dir)
    source = resolve(args.source, folder)
    target = _target(folder, args.as_id)
    if os.path.exists(target) and not args.force:
        print("duplicate: %s already exists; use --force" % target, file=sys.stderr)
        return 2
    document = replace(
        source, id=args.as_id,
        name=args.name or ("%s copy" % source.name),
        date=date.today().isoformat(),
        path=target,
    )
    written = save_document(target, document)
    print("wrote %s (%s)" % (target, written.id))
    return 0


def _edit(args) -> int:
    folder = _folder(args.dir)
    document = resolve(args.id, folder)
    for assignment in args.set or []:
        if "=" not in assignment:
            raise PylaError(document.path, "set",
                            "FIELD=VALUE, for example aggression=1.2",
                            got=assignment)
        field_name, value = assignment.split("=", 1)
        document = set_field(document, field_name, parse_value(value))
    written = save_document(document.path, document)
    print("wrote %s (%s)" % (written.path, written.id))
    return 0


def _export(args) -> int:
    folder = _folder(args.dir)
    source = args.template or os.path.join(folder, "universal.pyla")
    if os.path.isfile(source):
        template = parse_file(source)
    else:
        template = PylaDocument(
            id=args.id or "exported",
            name=args.name or "Exported playstyle",
            body="movement = (0.0, 0.0)\n",
        )
    config = load_config()
    output_id = args.id or (Path(args.out).stem if args.out else template.id)
    parameters = {
        "aggression": template.parameters.get("aggression", 1.0),
        "dodge": asdict(config.dodge),
    }
    # A template that already chooses a health threshold keeps it: the
    # export is a complete snapshot of what was in effect, not a reset.
    for key in HP_PARAMETERS:
        if key in template.parameters:
            parameters[key] = template.parameters[key]
    # The weave angle and the hold distance are playstyle choices too, not
    # projectile settings: a template that declares them keeps them across
    # the export.
    for key in ("strafe", "engage"):
        if key in template.parameters:
            parameters[key] = template.parameters[key]
    document = replace(
        template,
        id=output_id,
        name=args.name or template.name,
        parameters=parameters,
        path=args.out or template.path,
    )
    if not args.out:
        checked = parse_text(document.canonical(), document.path or "<export>")
        print(checked.canonical(), end="")
        return 0
    if os.path.exists(args.out) and not args.force:
        print("export: %s already exists; use --force" % args.out,
              file=sys.stderr)
        return 2
    written = save_document(args.out, document)
    print("wrote %s (%s)" % (args.out, written.id))
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dir", default=None,
                        help="playstyle folder (default: VANTA_PLAYSTYLE_DIR "
                             "or the bundled playstyles/)")
    parser = argparse.ArgumentParser(
        prog="vanta pyla", description="Create, inspect and validate .pyla playstyles.")
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list", parents=[common],
                             help="list id, name, brawler and author")
    listing.add_argument("--json", action="store_true", help="one JSON array")
    listing.set_defaults(func=_list)

    validate = sub.add_parser("validate", parents=[common],
                              help="parse and validate one file without executing it")
    validate.add_argument("path")
    validate.set_defaults(func=_validate)

    create = sub.add_parser("create", parents=[common], help="create a new playstyle")
    create.add_argument("--id", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--author", default=None)
    create.add_argument("--description", default=None)
    create.add_argument("--date", default=None)
    create.add_argument("--from", dest="from_file", default=None,
                        help="template .pyla (default: universal.pyla if present)")
    create.add_argument("--force", action="store_true")
    create.set_defaults(func=_create)

    duplicate = sub.add_parser("duplicate", parents=[common],
                               help="copy an existing playstyle under a new id")
    duplicate.add_argument("source", help="id, filename or path")
    duplicate.add_argument("--as", dest="as_id", required=True)
    duplicate.add_argument("--name", default=None)
    duplicate.add_argument("--force", action="store_true")
    duplicate.set_defaults(func=_duplicate)

    edit = sub.add_parser("edit", parents=[common],
                          help="change one or more dotted fields")
    edit.add_argument("id", help="id, filename or path")
    edit.add_argument("--set", action="append", default=[], metavar="FIELD=VALUE",
                      help="repeatable; for example aggression=1.2")
    edit.set_defaults(func=_edit)

    export = sub.add_parser("export", parents=[common],
                            help="write the current projectile config as a canonical .pyla")
    export.add_argument("--out", default=None,
                        help="output path; omit to print the document")
    export.add_argument("--template", default=None,
                        help="body template (default: universal.pyla if present)")
    export.add_argument("--id", default=None)
    export.add_argument("--name", default=None)
    export.add_argument("--force", action="store_true")
    export.set_defaults(func=_export)
    return parser


def _list(args) -> int:
    documents = discover(_folder(args.dir))
    rows = [{
        "id": document.id,
        "name": document.name,
        "brawler": ", ".join(document.brawlers),
        "author": document.author,
        "path": document.path,
    } for document in documents]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("no .pyla playstyles in %s" % _folder(args.dir))
        return 0
    print("%-24s %-36s %-18s %s" % ("ID", "NAME", "BRAWLER", "AUTHOR"))
    for row in rows:
        print("%-24s %-36s %-18s %s" % (
            row["id"], row["name"], row["brawler"], row["author"]))
    return 0


def _validate(args) -> int:
    document = parse_file(args.path)
    controls = ""
    if document.options:
        controls = " · %d option%s: %s" % (
            len(document.options),
            "" if len(document.options) == 1 else "s",
            ", ".join(str(option.get("key")) for option in document.options))
    print("ok %s: %s (brawler %s, author %s)%s" % (
        document.id, document.name, ", ".join(document.brawlers),
        document.author, controls))
    return 0


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except PylaError as error:
        print(str(error), file=sys.stderr)
        return 2
    except OSError as error:
        print("playstyle: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
