"""CLI: python -m vanta --selftest

Runs the engine with no game, no model and no emulator: a synthetic world, one
playstyle, a fixed number of frames. If this fails, nothing else will work.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from .core.api import PlaystyleAPI
from .core.format import banner
from .core.geometry import Rect
from .core.sandbox import PlaystyleError, load
from .core.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PLAYSTYLE = os.path.join(HERE, "..", "playstyles", "ball_hawk.pyla")
BENCH_PLAYSTYLE = os.path.join(HERE, "..", "playstyles", "universal.pyla")


def _playstyle_path(value, default):
    """A path, a filename or an id from the configured playstyle folder."""
    path = value or default
    if os.path.isfile(path):
        return path
    from .core.pyla import resolve_path
    return resolve_path(path, os.environ.get("VANTA_PLAYSTYLE_DIR"))


def selftest(path: str, frames: int) -> int:
    song = load(path)
    print(banner("selftest"))
    print("playstyle: %s" % song.name)
    world = World(width=1280, height=720)
    world.player = Rect(600, 500, 680, 580)
    world.ball = (930.0, 540.0)
    world.enemies = [Rect(740, 500, 820, 580)]
    world.walls = [Rect(500, 300, 560, 460)]
    calls = {"attack": 0, "super": 0}
    actions = {
        "brawler": "bull",
        "attack": lambda *a, **k: calls.__setitem__("attack", calls["attack"] + 1),
        "super": lambda *a, **k: calls.__setitem__("super", calls["super"] + 1),
        "gadget": lambda *a, **k: None,
        "hypercharge": lambda *a, **k: None,
        "gadget_ready": False, "super_ready": False, "hypercharge_ready": False,
    }
    info = {"bull": {"safe_range": 210, "attack_range": 341, "super_range": 704,
                     "super_type": "charge", "attack_projectile_radius": 0}}
    api = PlaystyleAPI(world, info, actions)
    moved = 0
    for _ in range(frames):
        movement = song.run(api.globals())
        api.last_movement = movement
        if movement != (0.0, 0.0):
            moved += 1
    print("frames: %d | moved: %d | attacks: %d | exceptions: %d"
          % (song.frames, moved, calls["attack"], song.exceptions))
    if song.exceptions:
        print("last error: %s" % song.last_error)
        return 1
    if not moved:
        print("FAIL: the playstyle never moved")
        return 1
    print("OK")
    return 0


# The bench needs a device to measure against, but no emulator and no game:
# this stand-in answers every command after a known cost.
FAKE_SHELL = r'''
import sys, time
delay = float(sys.argv[1])
for line in sys.stdin:
    token = line.rsplit("echo", 1)[-1].strip()
    time.sleep(delay)
    print(token, flush=True)
'''


def input_bench(frames: int = 180, delay_ms: float = 12.0) -> int:
    """Drive the channel at 60 fps and report the measured latency."""
    from .core.input import AdbChannel

    channel = AdbChannel([sys.executable, "-u", "-c", FAKE_SHELL,
                          str(delay_ms / 1000.0)]).start()
    started = time.monotonic()
    for i in range(frames):
        channel.move("input swipe 250 600 %d 600 45" % (250 + i % 60))
        time.sleep(1.0 / 60.0)
        if i % 30 == 29:
            channel.run("input tap 1000 300")
    offered = time.monotonic() - started
    channel.drain(10.0)
    print("frames offered: %d in %.2f s (%.0f fps)" % (frames, offered, frames / offered))
    print("stand-in device: %.1f ms per command, no emulator and no game" % delay_ms)
    print(channel.stats.report())
    channel.close()
    return 0


def update_check(repo=None, language="en") -> int:
    """`vanta --update --check`: no UI, no download, no token."""
    from . import __version__
    from .core import updates

    if repo is None:
        from .core.resources import load_settings
        repo = (os.environ.get("VANTA_UPDATE_REPO")
                or load_settings().get("update_repo"))
    try:
        result = updates.check_for_update(__version__, repo=repo)
    except updates.UpdateNetworkError as exc:
        print("update check failed: %s" % exc, file=sys.stderr)
        return updates.EXIT_NETWORK
    except updates.UpdateError as exc:
        print("update check failed: %s" % exc, file=sys.stderr)
        return updates.EXIT_RELEASE
    print(updates.format_check(result, language))
    return updates.EXIT_UPDATE if result.available else updates.EXIT_UP_TO_DATE


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # The update helper runs without Tk and before every other command.
    if "--apply-update" in argv:
        from .gui import main as gui_main
        return gui_main(argv)
    # `vanta setup` is a small support command, not a GUI flag. Dispatch it
    # before argparse so the installer can call it without importing Tk.
    if argv[:1] == ["setup"]:
        from .core.setup import main as setup_main
        return setup_main(argv[1:])
    if argv[:1] == ["doctor"]:
        from .core.doctor import main as doctor_main
        return doctor_main(argv[1:])
    if argv[:1] == ["calibrate"]:
        from .core.calibrate import main as calibrate_main
        return calibrate_main(argv[1:])
    if argv[:1] == ["pyla"]:
        from .pyla import main as pyla_main
        return pyla_main(argv[1:])
    if argv[:1] == ["harness"]:
        from .harness.pyla_harness import main as harness_main
        return harness_main(argv[1:])
    if argv[:1] == ["capture"]:
        from .core.capture import main as capture_main
        return capture_main(argv[1:])
    if argv[:1] == ["bench"]:
        from .core.pipeline_bench import cli as bench_cli
        return bench_cli(argv[1:])
    if argv[:1] == ["coach"]:
        from .core.coach_cli import main as coach_cli
        return coach_cli(argv[1:])
    if argv[:1] == ["draft"]:
        from .core.draft_cli import main as draft_cli
        return draft_cli(argv[1:])
    if argv[:1] == ["compare"]:
        from .core.compare import main as compare_main
        return compare_main(argv[1:])
    if argv[:1] == ["plan"]:
        from .core.plan_cli import main as plan_cli
        return plan_cli(argv[1:])
    if argv[:1] == ["backup"]:
        from .core.backup_cli import main as backup_cli
        return backup_cli(argv[1:])
    if argv[:1] == ["brief"]:
        from .core.brief_cli import main as brief_cli
        return brief_cli(argv[1:])
    if argv[:1] == ["agent"]:
        from .core.agent_cli import main as agent_cli
        return agent_cli(argv[1:])
    parser = argparse.ArgumentParser(
        prog="vanta",
        epilog="vanta setup: find an emulator or USB phone and save its profile; "
               "vanta doctor: report what is missing to play; "
               "vanta capture: record frames and replay them, no input; "
               "vanta harness: check, fuzz or replay a playstyle; "
               "vanta bench --pipeline: measure one frame per stage; "
               "vanta coach: print the coach report from your own matches; "
               "vanta draft: print the six-slot draft plan; "
               "vanta compare: run the same seeded bench for several playstyles; "
               "vanta plan: show, set, export or import the farm plan; "
               "vanta backup: save or restore the settings, learning and options; "
               "vanta brief: print the week, today, the trophy goal and the plan; "
               "vanta agent: run the repo agent or read its memory")
    parser.add_argument("command", nargs="?",
                        choices=("setup", "doctor", "pyla", "harness",
                                 "capture", "bench", "coach", "draft", "compare",
                                 "plan", "backup", "brief", "agent"),
                        metavar="setup|doctor|pyla|harness|capture|bench|coach|draft|compare|plan|backup|brief|agent",
                        help="setup: find a device; doctor: report setup; "
                             "pyla: edit playstyles; harness: check, fuzz or "
                             "replay a playstyle; capture: record and replay "
                             "frames; bench: measure the pipeline; coach: "
                             "print the coach report; draft: print the draft plan; "
                             "plan: show, set, export or import the farm plan; "
                             "backup: save or restore the settings, learning "
                             "and playstyle options; brief: print the daily "
                             "brief; agent: run the repo agent, read its memory "
                             "or reset it")
    parser.add_argument("--version", action="version", version=banner())
    parser.add_argument("--selftest", action="store_true", help="run the headless engine check")
    parser.add_argument("--ui", action="store_true", help="open the desktop app")
    parser.add_argument("--input-bench", action="store_true",
                        help="measure the input channel against a stand-in device")
    parser.add_argument("--bench", action="store_true",
                        help="run seeded matches and report per mode")
    parser.add_argument("--practice", action="store_true",
                        help="train on real maps and teach the learning file")
    parser.add_argument("--map", default=None,
                        help="practice only: pin one map instead of the pool")
    parser.add_argument("--no-record", action="store_true",
                        help="practice only: do not write the learning file")
    parser.add_argument("--bench-aim", action="store_true",
                        help="score the lead against aiming at the body")
    parser.add_argument("--update", action="store_true",
                        help="check GitHub for a newer VANTA release")
    parser.add_argument("--check", action="store_true",
                        help="with --update: only report, never download")
    parser.add_argument("--repo", default=None,
                        help="update check: owner/repo instead of the saved one")
    parser.add_argument("--lang", choices=("en", "es"), default="en",
                        help="update check: report language")
    parser.add_argument("--matches", type=int, default=5)
    parser.add_argument("--mode", default="all")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--playstyle", default=None)
    parser.add_argument("--no-lead", action="store_true",
                        help="bench only: aim at the body, the baseline for the lead")
    parser.add_argument("--solo", action="store_true",
                        help="bench only: no teammate, so the row is the bot's own work")
    parser.add_argument("--brawler", default="bull",
                        help="bench only: any kit in vanta/brawlers.py, not just Bull")
    parser.add_argument("--json", action="store_true",
                        help="bench only: print one JSON object instead of the table")
    parser.add_argument("--frames", type=int, default=300)
    args = parser.parse_args(argv)
    if args.update or args.check:
        if not (args.update and args.check):
            print("use: vanta --update --check [--repo owner/repo] [--lang en|es]",
                  file=sys.stderr)
            return 2
        return update_check(args.repo, args.lang)
    # A playstyle that cannot be read is a setup error with a next step, not a
    # traceback out of the CLI: the same rule `--arm` follows.
    if args.selftest:
        if args.frames < 1:
            print("frames must be at least 1", file=sys.stderr)
            return 2
        try:
            return selftest(_playstyle_path(args.playstyle, DEFAULT_PLAYSTYLE),
                            args.frames)
        except (PlaystyleError, ValueError) as error:
            print("cannot load: %s" % error)
            return 2
    if args.bench:
        if args.matches < 1:
            print("matches must be at least 1", file=sys.stderr)
            return 2
        from .core.bench import BENCH_MODES, run_bench
        modes = BENCH_MODES if args.mode == "all" else tuple(
            m.strip() for m in args.mode.split(",") if m.strip())
        if not modes:
            print("mode must name at least one mode", file=sys.stderr)
            return 2
        try:
            return run_bench(_playstyle_path(args.playstyle, BENCH_PLAYSTYLE), modes,
                             args.matches, seed=args.seed,
                             lead=not args.no_lead, ally=not args.solo,
                             brawler=args.brawler, json_output=args.json)
        except (PlaystyleError, ValueError) as error:
            print("cannot load: %s" % error)
            return 2
    if args.practice:
        if args.matches < 1:
            print("matches must be at least 1", file=sys.stderr)
            return 2
        from .core.recommend import playstyle_path_for
        from .core.training import PRACTICE_MODES, practice
        modes = PRACTICE_MODES if args.mode == "all" else tuple(
            m.strip() for m in args.mode.split(",") if m.strip())
        if not modes:
            print("mode must name at least one mode", file=sys.stderr)
            return 2
        try:
            path = _playstyle_path(
                args.playstyle, playstyle_path_for(modes[0] if modes else ""))
            return practice(path or BENCH_PLAYSTYLE, modes,
                            args.matches, seed=args.seed,
                            brawler=args.brawler, map_id=args.map,
                            record=not args.no_record)
        except (PlaystyleError, ValueError) as error:
            print("cannot load: %s" % error)
            return 2
    if args.bench_aim:
        from .core.bench import run_aim_bench
        return run_aim_bench()
    if args.input_bench:
        if args.frames < 1:
            print("frames must be at least 1", file=sys.stderr)
            return 2
        return input_bench(args.frames)
    if args.ui:
        from .ui.app import run_ui
        return run_ui()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
