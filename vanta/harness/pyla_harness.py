"""Run the ball_hawk checks, fuzzer and log replay from one command."""

import argparse
import sys

from . import VERSION, check_env, doctor, fuzz_env, replay_logs


def build_parser():
    parser = argparse.ArgumentParser(
        prog="vanta harness",
        description="Check, fuzz or replay the bundled playstyle without the game.",
        epilog="made by ezur",
    )
    parser.add_argument(
        "--version", action="version", version="vanta harness " + VERSION
    )
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="Run the 29 named engine scenarios.")
    check.add_argument(
        "playstyle",
        nargs="?",
        help="Playstyle file to check; defaults to the bundled pyla_ball_hawk.pyla.",
    )
    check.add_argument(
        "--chart",
        metavar="PATH",
        default=None,
        help="write the flat movement chart here",
    )

    fuzz = commands.add_parser("fuzz", help="Run random hostile match states.")
    fuzz.add_argument("iterations", nargs="?", type=int, default=400)
    fuzz.add_argument("--seed", type=int, default=1000)
    fuzz.add_argument(
        "--playstyle",
        metavar="PATH",
        default=None,
        help="Playstyle file to fuzz; defaults to the bundled pyla_ball_hawk.pyla.",
    )
    fuzz.add_argument(
        "--all",
        action="store_true",
        help="Fuzz every bundled .pyla file with a summary per file.",
    )

    replay = commands.add_parser("replay", help="Replay local Pyla match logs.")
    replay.add_argument("count", nargs="?", type=int, default=6)
    replay.add_argument("--list", dest="paths", help="Comma-separated log paths.")
    replay.add_argument(
        "--playstyles",
        dest="playstyles",
        help="Compare these playstyle files on the same logs.",
    )
    replay.add_argument(
        "--playstyles-csv",
        dest="playstyles_csv",
        help="Write the playstyle comparison to this CSV file.",
    )
    replay.add_argument(
        "--playstyles-chart",
        dest="playstyles_chart",
        help="Write the worst-session chart to this HTML file.",
    )
    replay.add_argument(
        "--playstyles-json",
        dest="playstyles_json",
        help="Write the playstyle comparison as JSON.",
    )
    replay.add_argument(
        "--min-score",
        dest="min_score",
        type=float,
        help="Exit 1 when a style's worst session is below this score.",
    )
    validate = commands.add_parser("validate", help="Check one match log.")
    validate.add_argument("path", help="Plain or gzip JSONL match log.")
    setup = commands.add_parser("doctor", help="Check this setup. It changes nothing.")
    setup.add_argument(
        "--offline",
        action="store_true",
        help="Do not ask GitHub for the latest release.",
    )
    setup.add_argument(
        "--latest", default="", help="Use this latest version instead of asking GitHub."
    )
    setup.add_argument(
        "--strict", action="store_true", help="Exit 1 when the setup needs a fix."
    )
    update = commands.add_parser(
        "update", help="Check for a newer release. It installs nothing by itself."
    )
    update.add_argument(
        "--apply", action="store_true", help="Run git pull in a matching checkout."
    )
    update.add_argument(
        "--offline", action="store_true", help="Read the six-hour cache only."
    )
    update.add_argument(
        "--latest",
        default="",
        help="Use this latest version instead of asking GitHub.",
    )
    return parser


def print_rows(rows):
    for label, value in rows:
        print(f"{label}: {value}")


def update_main(args):
    """Print the update answer and return its exit code: 0, 1 or 2."""
    if args.latest:
        info = {
            "tag": args.latest,
            "url": doctor.release_page(args.latest),
            "state": "known",
            "source": "flag",
        }
    else:
        info = doctor.resolve_release(offline=args.offline)
    print(f"VANTA HARNESS {VERSION} - UPDATE CHECK")
    print("-" * 48)
    print_rows(doctor.update_rows(VERSION, info))
    state = doctor.update_state(VERSION, info.get("tag"))
    print("")
    if args.apply:
        if state not in ("newer", "same", "older"):
            print("Result: no update to apply. The release state is unknown.")
            return 2
        if state != "newer":
            print("Result: no update to apply.")
            return 0
        ok, message = doctor.apply_update()
        if ok:
            print("Result: source updated. Run vanta harness --version again.")
            return 0
        print("Result: cannot update this copy - " + message)
        print("Release page: " + str(info.get("url") or doctor.RELEASES))
        for line in doctor.upgrade_commands(info.get("tag")):
            print(line)
        return 2
    if state == "newer":
        print("Result: update available.")
        print("Git checkout: vanta harness update --apply")
        for line in doctor.upgrade_commands(info.get("tag")):
            print(line)
        return 1
    if state in ("same", "older"):
        print("Result: up to date.")
        return 0
    print("Result: update state unknown. Try again online.")
    print("Release page: " + doctor.RELEASES)
    return 2


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "check":
        argv = [] if args.playstyle is None else [args.playstyle]
        if args.chart is not None:
            argv += ["--chart", args.chart]
        return check_env.main(argv)
    if args.command == "fuzz":
        argv = [str(args.iterations), "--seed", str(args.seed)]
        if args.playstyle is not None:
            argv += ["--playstyle", args.playstyle]
        if args.all:
            argv += ["--all"]
        return fuzz_env.main(argv)
    if args.command == "validate":
        return replay_logs.main(["vanta harness replay", "--validate", args.path])
    if args.command == "update":
        return update_main(args)
    if args.command == "doctor":
        facts = doctor.local_facts(log_dir=replay_logs.LOG_DIR)
        facts["version"] = VERSION
        if args.latest:
            facts["latest"] = args.latest
            facts["latest_state"] = "known"
            facts["release_url"] = doctor.release_page(args.latest)
            facts["notes"] = []
        else:
            info = doctor.resolve_release(offline=args.offline)
            facts["latest"] = info["tag"]
            facts["latest_state"] = info["state"]
            facts["release_url"] = info["url"]
            facts["notes"] = info.get("notes") or []
        rows = doctor.doctor_report(facts)
        print(f"VANTA HARNESS {VERSION} - CHECK MY SETUP")
        print("-" * 48)
        print_rows(rows)
        ready = rows[0][1] == "Ready"
        print("")
        print(
            "Result: %s"
            % (
                "Ready. No action needed."
                if ready
                else "Fix one item, then run doctor again."
            )
        )
        if args.strict and not ready:
            return 1
        return 0
    replay_argv = ["vanta harness replay", str(args.count)]
    # An empty --list is still a list: pass it through so replay_logs.py
    # says what is wrong instead of falling back to the default folder.
    if args.paths is not None:
        replay_argv += ["--list", args.paths]
    if args.playstyles is not None:
        replay_argv += ["--playstyles", args.playstyles]
    if args.playstyles_csv is not None:
        replay_argv += ["--playstyles-csv", args.playstyles_csv]
    if args.playstyles_chart is not None:
        replay_argv += ["--playstyles-chart", args.playstyles_chart]
    if args.playstyles_json is not None:
        replay_argv += ["--playstyles-json", args.playstyles_json]
    if args.min_score is not None:
        replay_argv += ["--min-score", str(args.min_score)]
    return replay_logs.main(replay_argv)


if __name__ == "__main__":
    sys.exit(main())
