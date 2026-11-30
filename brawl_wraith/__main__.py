"""CLI: python -m brawl_wraith --selftest

Runs the engine with no game, no model and no emulator: a synthetic world, one
playstyle, a fixed number of frames. If this fails, nothing else will work.
"""
from __future__ import annotations

import argparse
import os
import sys

from .api import PlaystyleAPI
from .geometry import Rect
from .sandbox import load
from .vision import build_world
from .world import World

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PLAYSTYLE = os.path.join(HERE, "..", "playstyles", "ball_hawk.pyla")


def selftest(path: str, frames: int) -> int:
    song = load(path)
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="brawl_wraith")
    parser.add_argument("--selftest", action="store_true", help="run the headless engine check")
    parser.add_argument("--ui", action="store_true", help="open the desktop app")
    parser.add_argument("--playstyle", default=DEFAULT_PLAYSTYLE)
    parser.add_argument("--frames", type=int, default=300)
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest(args.playstyle, args.frames)
    if args.ui:
        from .ui import run_ui
        return run_ui()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
