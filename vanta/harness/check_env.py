"""Run the bundled playstyle the way Pyla runs it, then check the answer.

Pyla executes a playstyle with `__builtins__` emptied (see utils.interpret_pyla_code):
only math, random, time and the engine-injected names exist. A NameError anywhere
in the frame makes the engine read `movement = None`, release the joystick and
stand still. That failure is invisible in a normal syntax check, so this harness
reproduces the real globals and fails loudly instead.

    python -m vanta harness check
"""
import argparse
import csv
import json
import math
import os
import random
import re
import sys
import time
import traceback
import urllib.error
import urllib.request

from ..core.sandbox import (
    SAFE_BUILTINS,
    FrameBudgetExceeded,
    check_source_detail,
    compile_source,
    run_with_budget,
)
from . import bundled_playstyle, movement_chart

MAX_JOY = 75.0

# The harness runs a playstyle with the same builtins the live sandbox
# gives it, plus the engine's own helpers. A name that works live must not
# fail here with a NameError, and a name the sandbox refuses must not work
# here either.
SAFE_GLOBALS = {
    **SAFE_BUILTINS,
    "math": math,
    "PI": math.pi,
    "random": random,
    "time_now": lambda: time.time(),
    "random_int": random.randint,
    "time": time,
    "print": lambda *a, **k: None,
}

BULL = {
    "safe_range": 210.0,
    "attack_range": 341.0,
    "super_type": "charge",
    "super_range": 704,
    "ignore_walls_for_attacks": False,
    "ignore_walls_for_supers": True,
    "hold_attack": 0,
    "speed": 800,
    "attack_projectile_speed": 2853,
    "attack_projectile_radius": 0,
}


def metadata_line(line):
    """True when the first line is the JSON object PylaAI reads as metadata.

    The harness drops that line before compiling, because the engine does the
    same. A file without it used to lose its first line of code in silence
    and then fail every scenario with `movement=None`, which names neither
    the cause nor the line.
    """
    try:
        return isinstance(json.loads(line), dict)
    except ValueError:
        return False


def valid_move(mv):
    """A movement the engine can use as it is.

    The harness treats the joystick as a circle of radius MAX_JOY, not a square:
    (75, 75) points past the rim, so it is not a move this model accepts. A bool
    is a subclass of int in Python, so True used to pass as a valid axis.
    """
    if not isinstance(mv, (tuple, list)) or len(mv) != 2:
        return False
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in mv):
        return False
    return math.hypot(mv[0], mv[1]) <= MAX_JOY + 0.5


def base_context(scenario):
    ctx = {
        "player_data": [600.0, 400.0, 680.0, 480.0],
        "enemy_data": [],
        "teammate_data": [],
        "brawler": "bull",
        "current_brawler": "bull",
        "walls": [[100.0, 100.0, 200.0, 200.0]],
        "bushes": [[300.0, 300.0, 420.0, 420.0]],
        "brawlers_info": {"bull": dict(BULL)},
        "persistent_data": {},
        "is_gadget_ready": False,
        "is_hypercharge_ready": False,
        "is_super_ready": False,
        "TILE_SIZE": 36.0,
        "JOYSTICK_RADIUS": 100,
        "width_ratio": 2.0 / 3.0,
        "height_ratio": 2.0 / 3.0,
        "debug": False,
        "last_movement": "",
        "last_movement_change_time": 0.0,
        "seconds_to_hold_attack_after_reaching_max": 0.0,
        "width": 1920,
        "height": 1080,
        "options": {},
        "true": True,
        "false": False,
        "null": None,
    }

    def entity_pos(box):
        return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)

    def closest(boxes, origin):
        """Nearest box by ground distance, in tiles, like the engine does."""
        best_pos = None
        best_gap = None
        for box in boxes or ():
            pos = entity_pos(box)
            gap = math.hypot(pos[0] - origin[0], pos[1] - origin[1]) / 36.0
            if best_gap is None or gap < best_gap:
                best_pos, best_gap = pos, gap
        return best_pos, best_gap

    calls = {"move": [], "attack": 0, "super": 0, "gadget": 0, "last": None}

    ctx.update({
        "get_entity_pos": entity_pos,
        "get_distance": lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]),
        "get_actual_player_box": lambda b: list(b),
        # 1.1 documents ranges in TILES (the skeleton says so). A build that
        # answers pixels is covered by the px_build scenario below.
        "get_brawler_range": lambda name: [3.5, 5.68, 11.73],
        "is_there_enemy": lambda e: bool(e),
        "attack": lambda *a, **k: (calls.__setitem__("attack", calls["attack"] + 1),
                                   calls.__setitem__("last", (a, k))),
        "use_super": lambda *a, **k: calls.__setitem__("super", calls["super"] + 1),
        "use_gadget": lambda *a, **k: calls.__setitem__("gadget", calls["gadget"] + 1),
        "use_hypercharge": lambda *a, **k: None,
        "get_random_movement": lambda: (75.0, 0.0),
        "find_closest_enemy": lambda enemies, pp, w, skill: closest(enemies, pp),
        "find_closest_teammate": lambda mates, pp, w: closest(mates, pp),
        "is_there_poison_gas": lambda *a, **k: {"up": 0, "down": 0, "left": 0, "right": 0},
        "is_path_blocked": lambda *a, **k: False,
        "is_enemy_hittable": lambda *a, **k: True,
        "rotate_movement": lambda mv, ang: mv,
        "normalize_move": lambda x, y, r=100: (x, y),
        "must_brawler_hold_attack": lambda *a, **k: False,
        "move_towards": lambda *a, **k: (0.0, -75.0),
        "find_path": lambda *a, **k: [(600.0, 400.0), (600.0, 300.0), (600.0, 200.0)],
        "point_at_tiles": lambda p, dx, dy: (p[0] + dx * 36.0, p[1] - dy * 36.0),
        "screen_to_joystick": lambda o, p: (0.0, -75.0),
        "map_position": lambda: {"col": None, "row": None, "map_size": None},
        "map_center_point": lambda: (640.0, 360.0),
        "find_ball": lambda: None,
        "ball_kick_point": lambda: None,
        "is_in_bush": lambda p: False,
        "nearest_bush": lambda p: (None, None),
        "find_bushes": lambda *a, **k: [],
        "find_closest_box": lambda *a, **k: (None, None),
        "power_cube_to_collect": lambda *a, **k: None,
        "teammate_indicator_point": lambda: None,
        "find_teammate_indicators": lambda: [],
        "is_in_brawlball_goal": lambda *a, **k: None,
        "tiles_between": lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]) / 60.0,
        "world_point": lambda p: p,
        "screen_point": lambda p: p,
        "future_position": lambda *a, **k: (0.0, 0.0),
        "can_escape_auto_aim": lambda *a, **k: True,
        "calculate_intercept_point": lambda *a, **k: (0.0, 0.0),
        "compute_enemy_movement": lambda *a, **k: (0.0, 0.0),
        "constrain_enemy_prediction": lambda *a, **k: (0.0, 0.0),
        "is_there_enemy_spawnable": lambda *a, **k: False,
        "find_closest_enemy_spawnable": lambda *a, **k: (None, None),
        "is_enemy_spawnable": lambda *a, **k: False,
        "save_screenshot": lambda *a, **k: None,
        "find_power_cubes": lambda *a, **k: [],
        "find_boxes": lambda *a, **k: [],
        "escape_poison_gas": lambda *a, **k: None,
        "poison_gas_info": lambda *a, **k: {},
        "predict_attack_launch": lambda *a, **k: (0.0, 0.0),
        "get_hittable_aim_point": lambda *a, **k: (0.0, 0.0),
    })

    if scenario == "ball_free":
        ctx["find_ball"] = lambda: (700.0, 250.0)
        ctx["enemy_data"] = [[900.0, 200.0, 980.0, 280.0]]
    elif scenario == "ball_free_no_enemy":
        ctx["find_ball"] = lambda: (700.0, 250.0)
    elif scenario == "ball_carried_by_mate":
        ctx["find_ball"] = lambda: (760.0, 330.0)
        ctx["teammate_data"] = [[700.0, 280.0, 780.0, 360.0]]
    elif scenario == "ball_carried_by_enemy":
        ctx["find_ball"] = lambda: (700.0, 250.0)
        ctx["enemy_data"] = [[660.0, 210.0, 740.0, 290.0]]
    elif scenario == "enemy_close":
        ctx["enemy_data"] = [[620.0, 300.0, 700.0, 380.0]]
    elif scenario == "enemy_behind_wall":
        # A wall sits exactly on the line to the enemy: firing is burning a
        # reload into terrain. It must not fire.
        ctx["enemy_data"] = [[900.0, 400.0, 980.0, 480.0]]
        ctx["walls"] = [[690.0, 390.0, 790.0, 490.0]]
    elif scenario == "enemy_with_ally_on_line":
        # Enemy straight to the right at the same height, ally exactly on the
        # line between you and him: firing is a wasted shot, so it must not
        # fire at all (it steps sideways instead).
        ctx["enemy_data"] = [[900.0, 400.0, 980.0, 480.0]]
        ctx["teammate_data"] = [[750.0, 400.0, 810.0, 480.0]]
    elif scenario == "holding_ball":
        ctx["ball_kick_point"] = lambda: (640.0, 120.0)
        ctx["find_ball"] = lambda: (660.0, 420.0)
    elif scenario == "map_known":
        ctx["map_position"] = lambda: {"col": 9, "row": 12, "map_size": [21, 33]}
    elif scenario == "map_raises":
        def boom():
            raise RuntimeError("no map")
        ctx["map_position"] = boom
    elif scenario == "last_man":
        ctx["teammate_data"] = [[600.0, 150.0, 680.0, 230.0], [640.0, 120.0, 720.0, 200.0]]
        ctx["find_ball"] = lambda: (640.0, 200.0)
    elif scenario == "no_enemies_no_ball":
        pass
    elif scenario == "unknown_brawler":
        ctx["brawler"] = "nosuchbrawler"
        ctx["current_brawler"] = "nosuchbrawler"
        ctx["brawlers_info"] = {}
    elif scenario == "px_build":
        # Same fight, but the engine answers in pixels on both sides: ranges and
        # distances. The UNIT detection in the playstyle has to normalise them.
        ctx["get_brawler_range"] = lambda name: [210.0, 341.0, 704.0]
        ctx["tiles_between"] = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
        ctx["find_ball"] = lambda: (700.0, 250.0)
        ctx["enemy_data"] = [[900.0, 200.0, 980.0, 280.0]]
    elif scenario == "carry_strict_engine":
        # ball_kick_point() says nothing, but the ball sits at your feet and the
        # goal is a kick away: the fallback must claim possession and kick.
        ctx["player_data"] = [600.0, 700.0, 680.0, 780.0]
        ctx["find_ball"] = lambda: (640.0, 690.0)
        ctx["ball_kick_point"] = lambda: None
        ctx["is_in_brawlball_goal"] = lambda *a, **k: "enemy"
    elif scenario == "carry_dribble":
        # Same possession, but the goal is not close: keep the ball, do not kick
        # it away. A kick is the only attack a carrier has, and Bull needs it.
        ctx["player_data"] = [600.0, 500.0, 680.0, 580.0]
        ctx["find_ball"] = lambda: (640.0, 490.0)
        ctx["ball_kick_point"] = lambda: None
    elif scenario == "carry_long_hold_far_goal":
        # Carrying for 1.5 s with the goal out of reach. The old 1.2 s timer
        # kicked the ball straight to the enemy keeper from twenty tiles out.
        ctx["player_data"] = [600.0, 500.0, 680.0, 580.0]
        ctx["find_ball"] = lambda: (640.0, 522.0)
        ctx["ball_kick_point"] = lambda: None
        ctx["persistent_data"]["bb_hold_since"] = time.time() - 1.5
    elif scenario == "carry_escape_blocked":
        # 2.5 s carrying with an enemy body across the line to the goal: the
        # escape kick must not fire, holding the ball is the lesser evil.
        ctx["player_data"] = [600.0, 500.0, 680.0, 580.0]
        ctx["find_ball"] = lambda: (640.0, 522.0)
        ctx["ball_kick_point"] = lambda: None
        ctx["enemy_data"] = [[620.0, 380.0, 660.0, 420.0]]
        ctx["persistent_data"]["bb_hold_since"] = time.time() - 2.5
    elif scenario == "carry_escape_wall":
        # Same escape, but the lane is closed by terrain instead of a body.
        # v2.28 only looked for enemies here and kicked the ball into the wall,
        # which is a pass to whoever waits on the other side.
        ctx["player_data"] = [600.0, 500.0, 680.0, 580.0]
        ctx["find_ball"] = lambda: (640.0, 522.0)
        ctx["ball_kick_point"] = lambda: None
        ctx["walls"] = [[100.0, 100.0, 200.0, 200.0], [560.0, 300.0, 720.0, 380.0]]
        ctx["persistent_data"]["bb_hold_since"] = time.time() - 2.5
    elif scenario == "carry_escape_reset":
        # Lane blocked and a teammate behind: reset to him, never kick forward.
        ctx["player_data"] = [600.0, 500.0, 680.0, 580.0]
        ctx["find_ball"] = lambda: (640.0, 522.0)
        ctx["ball_kick_point"] = lambda: None
        ctx["enemy_data"] = [[620.0, 380.0, 660.0, 420.0]]
        ctx["teammate_data"] = [[600.0, 680.0, 680.0, 760.0]]
        ctx["persistent_data"]["bb_hold_since"] = time.time() - 2.5
    elif scenario == "carry_escape_clear":
        # Nobody and nothing on the lane: the escape kick is allowed.
        ctx["player_data"] = [600.0, 500.0, 680.0, 580.0]
        ctx["find_ball"] = lambda: (640.0, 522.0)
        ctx["ball_kick_point"] = lambda: None
        ctx["persistent_data"]["bb_hold_since"] = time.time() - 2.5
    elif scenario == "engine_returns_none":
        # A helper that answers None must never become the movement.
        ctx["move_towards"] = lambda *a, **k: None
        ctx["screen_to_joystick"] = lambda *a, **k: None
        ctx["find_ball"] = lambda: (700.0, 250.0)
    elif scenario == "screen_to_joystick_none":
        ctx["move_towards"] = lambda *a, **k: (0.0, 0.0)
        ctx["screen_to_joystick"] = lambda *a, **k: None
        ctx["find_ball"] = lambda: (900.0, 120.0)
    elif scenario == "ball_far_and_none_helpers":
        ctx["move_towards"] = lambda *a, **k: None
        ctx["screen_to_joystick"] = lambda *a, **k: None
        ctx["find_ball"] = lambda: (1200.0, 40.0)
        ctx["enemy_data"] = [[1180.0, 20.0, 1260.0, 100.0]]
    elif scenario == "towards_zero":
        # move_towards may answer (0, 0) while the goal is still far away.
        # Accepting that as "arrived" is what froze the bot in the logs.
        ctx["move_towards"] = lambda *a, **k: (0.0, 0.0)
        ctx["find_ball"] = lambda: (900.0, 120.0)
    elif scenario == "walls_everywhere":
        ctx["is_path_blocked"] = lambda *a, **k: True
        ctx["move_towards"] = lambda *a, **k: (0.0, 0.0)
        ctx["find_ball"] = lambda: (700.0, 250.0)
    elif scenario == "nothing_visible":
        for name in ("find_ball", "ball_kick_point", "map_center_point", "map_position"):
            ctx[name] = lambda: None
    elif scenario == "helpers_raise":
        # An engine helper that raises must cost its answer, never the frame.
        def _boom(*a, **k):
            raise RuntimeError("helper failed")
        ctx["must_brawler_hold_attack"] = _boom
        ctx["is_path_blocked"] = _boom
        ctx["find_ball"] = _boom
        ctx["enemy_data"] = [[900.0, 200.0, 980.0, 280.0]]
    elif scenario == "teammate_helper_raises":
        # The closest-teammate read is one frame of information too: a helper
        # that raises must not take the frame down with an enemy in sight.
        def _mate_boom(*a, **k):
            raise RuntimeError("teammate helper failed")
        ctx["find_closest_teammate"] = _mate_boom
        ctx["enemy_data"] = [[620.0, 380.0, 660.0, 420.0]]
        ctx["teammate_data"] = [[700.0, 280.0, 780.0, 360.0]]

    return ctx, calls


SCENARIOS = [
    "ball_free",
    "ball_free_no_enemy",
    "ball_carried_by_mate",
    "ball_carried_by_enemy",
    "enemy_close",
    "enemy_with_ally_on_line",
    "enemy_behind_wall",
    "holding_ball",
    "map_known",
    "map_raises",
    "helpers_raise",
    "teammate_helper_raises",
    "last_man",
    "no_enemies_no_ball",
    "unknown_brawler",
    "towards_zero",
    "px_build",
    "carry_strict_engine",
    "carry_dribble",
    "carry_long_hold_far_goal",
    "carry_escape_blocked",
    "carry_escape_wall",
    "carry_escape_reset",
    "carry_escape_clear",
    "engine_returns_none",
    "screen_to_joystick_none",
    "ball_far_and_none_helpers",
    "walls_everywhere",
    "nothing_visible",
]


# Attack counts that carry meaning. A change here is a change of behaviour:
# The engine answers None in these situations, so standing still is the correct
# move and a movement floor must not fail them.
HOLD_OK = {"engine_returns_none", "screen_to_joystick_none", "ball_far_and_none_helpers"}

# 0 means "this situation must not produce a kick".
EXPECT_KICKS = {
    "enemy_close": 8,
    "enemy_with_ally_on_line": 0,
    "enemy_behind_wall": 0,
    "carry_strict_engine": 1,
    "carry_dribble": 0,
    "carry_long_hold_far_goal": 0,
    "carry_escape_blocked": 0,
    "carry_escape_wall": 0,
    "carry_escape_reset": 1,
    "carry_escape_clear": 1,
}

# Sign of the kick's y (relative to the player): -1 is towards the enemy goal,
# +1 is backwards, a reset to the teammate behind.
EXPECT_SIGN = {
    "carry_escape_reset": 1,
    "carry_escape_clear": -1,
}

# Scenarios that only need a legal move. No kick count, no sign, no hold
# exemption. A new scenario must land in one of these four places, or the
# table test fails and names it.
NO_RULE = {
    "ball_free",
    "ball_free_no_enemy",
    "ball_carried_by_mate",
    "ball_carried_by_enemy",
    "holding_ball",
    "map_known",
    "map_raises",
    "helpers_raise",
    "teammate_helper_raises",
    "last_man",
    "no_enemies_no_ball",
    "unknown_brawler",
    "towards_zero",
    "px_build",
    "walls_everywhere",
    "nothing_visible",
}



def table_gaps(scenarios=None):
    """Name the rows that do not match the scenario list.

    Returns (missing, unknown, doubled):
      missing  - scenarios with no row in any table.
      unknown  - rows that name a scenario that no longer exists.
      doubled  - scenarios that claim more than one row kind.
    """
    names = list(SCENARIOS if scenarios is None else scenarios)
    known = set(names)
    missing = []
    doubled = []
    for name in names:
        kinds = []
        if name in EXPECT_KICKS:
            kinds.append("kicks")
        if name in HOLD_OK:
            kinds.append("hold")
        if name in NO_RULE:
            kinds.append("none")
        if name in EXPECT_SIGN and name not in EXPECT_KICKS:
            # A sign without a kick count checks nothing.
            missing.append(name)
        elif not kinds:
            missing.append(name)
        elif len(kinds) > 1:
            doubled.append(name)
    unknown = []
    for table in (EXPECT_KICKS, EXPECT_SIGN, HOLD_OK, NO_RULE):
        for name in table:
            if name not in known and name not in unknown:
                unknown.append(name)
    return missing, unknown, doubled


def version_info(path=None):
    """The running version and the bundled playstyle, or an empty dict."""
    if path:
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) and data.get("version") else {}
    from .. import __version__
    info = {
        "version": __version__,
        "changelog": "https://github.com/ezurinho/vanta/blob/main/docs/RELEASES.md",
        "releases": "https://github.com/ezurinho/vanta/releases",
    }
    try:
        with open(bundled_playstyle(), encoding="utf-8") as fh:
            header = json.loads(fh.readline())
        name = str(header.get("name") or "")
        info["playstyle"] = "ball_hawk" if "ball hawk" in name.lower() else (name or "playstyle")
        found = re.search(r"v(\d+(?:\.\d+)*)", name)
        info["playstyle_version"] = str(header.get("version") or (found.group(1) if found else "?"))
    except (OSError, ValueError):
        pass
    return info


def fetch_latest(opener=None, timeout=8):
    """The latest release tag without its v, or None when offline."""
    request = urllib.request.Request(
        "https://api.github.com/repos/ezurinho/vanta/releases/latest",
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "vanta"},
    )
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    return tag.lstrip("v") or None


def _release_key(value):
    return tuple(int(part) for part in re.findall(r"\d+", str(value)))[:3]


def update_text(current, latest):
    """One lowercase verdict for the update check."""
    if latest is None:
        return "update check: offline (current v%s)" % current
    if _release_key(latest) > _release_key(current):
        return "latest v%s · update available" % latest
    return "latest v%s · up to date" % latest


def check_update(opener=None):
    """Print the bundled version and the latest release; never installs."""
    info = version_info()
    current = str(info.get("version") or "unknown")
    playstyle = "%s v%s" % (info.get("playstyle", "?"),
                             info.get("playstyle_version", "?"))
    print("vanta harness v%s · %s" % (current, playstyle))
    print(update_text(current, fetch_latest(opener)))
    if info.get("changelog"):
        print("changelog: %s" % info["changelog"])
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run one or more playstyles through the engine's sandbox and check their moves.",
    )
    parser.add_argument(
        "playstyle",
        nargs="*",
        default=None,
        help="Playstyle files to check (default: the bundled pyla_ball_hawk.pyla).",
    )
    parser.add_argument(
        "--chart",
        metavar="PATH",
        default=None,
        help="write a flat HTML chart of the per-scenario movement counts",
    )
    parser.add_argument(
        "--movement-csv",
        metavar="PATH",
        default=None,
        help="write the per-scenario movement counts as CSV",
    )
    parser.add_argument(
        "--summary-json",
        metavar="PATH",
        default=None,
        help="write one validation summary per playstyle as JSON",
    )
    parser.add_argument(
        "--check-update",
        action="store_true",
        help="print the bundled version and the latest release; does not install",
    )
    args = parser.parse_args(argv)
    if args.check_update:
        return check_update()
    paths = list(args.playstyle or [])
    if not paths:
        paths = [bundled_playstyle()]
    # An output can never replace an input or the other output: the run reads
    # the style first, so a write to that path would destroy its input.
    guarded = [(label, value) for label, value in (
        ("--chart", args.chart), ("--movement-csv", args.movement_csv),
        ("--summary-json", args.summary_json)) if value]
    for label, value in guarded:
        key = os.path.normcase(os.path.realpath(value))
        if any(key == os.path.normcase(os.path.realpath(path)) for path in paths):
            print("error: %s cannot replace an input playstyle: %s" % (label, value),
                  file=sys.stderr)
            return 2
    outputs = [(label, value) for label, value in (
        ("--chart", args.chart), ("--movement-csv", args.movement_csv),
        ("--summary-json", args.summary_json)) if value]
    for index, (first_label, first) in enumerate(outputs):
        for second_label, second in outputs[index + 1:]:
            if (os.path.normcase(os.path.realpath(first)) ==
                    os.path.normcase(os.path.realpath(second))):
                print("error: %s and %s must be different files"
                      % (first_label, second_label), file=sys.stderr)
                return 2

    # Every input is checked before the first scenario runs. parser.error()
    # raised SystemExit past pyla_harness.main, and a missing second file left
    # the first file's half-run report on screen.
    for path in paths:
        try:
            with open(path, "rb") as probe:
                probe.read(1)
        except OSError as error:
            print("cannot read %s: %s" % (path, error), file=sys.stderr)
            return 2

    still_total = 0
    frame_total = 0
    failed_total = 0
    allowed_total = 0
    refused_total = 0
    failures = 0
    checked = 0
    chart_rows = []
    csv_rows = []
    summary_rows = []
    failure_lines = []
    for path in paths:
        try:
            with open(path, encoding="utf-8") as fh:
                first = fh.readline()  # metadata header
                body = fh.read()
            safe, why, line = check_source_detail(body, path)
            if not safe:
                if why.startswith("syntax error"):
                    print("cannot read %s: %s" % (path, why), file=sys.stderr)
                else:
                    print("unsafe playstyle %s: line %d: %s"
                          % (path, line + 1, why), file=sys.stderr)
                return 2
            code = compile_source(body, "<ball_hawk>")
        except (OSError, UnicodeDecodeError, SyntaxError) as error:
            print("cannot read %s: %s" % (path, error), file=sys.stderr)
            return 2
        header = "" if metadata_line(first) else "not JSON metadata; the first line was skipped"

        still_file = 0
        frames_file = 0
        failed_file = 0
        allowed_file = 0
        refused_file = 0
        file_failures = 0
        scenario_rows = []
        print("BALL HAWK / engine check")
        print("playstyle   %s" % path)
        if header:
            print("header      %s" % header)
        print("-" * 72)
        print("%-24s %8s %10s %10s %6s  %s" % ("scenario", "frames", "still", "invalid", "kicks", "result"))
        for scenario in SCENARIOS:
            still = invalid = frames = kicks = 0
            last_attack = None
            errors = []
            persistent = {}
            for _ in range(8):
                ctx, calls = base_context(scenario)
                # A scenario may seed persistent state (a hold timer, a
                # cooldown); overwriting it with {} every frame made those
                # scenarios test nothing at all.
                if not persistent and ctx.get("persistent_data"):
                    persistent.update(ctx["persistent_data"])
                ctx["persistent_data"] = persistent
                g = dict(SAFE_GLOBALS)
                g.update(ctx)
                g["__builtins__"] = {}
                frames += 1
                try:
                    run_with_budget(code, g)
                except FrameBudgetExceeded as exc:
                    errors.append("FrameBudgetExceeded: %s" % exc)
                    invalid += 1
                    continue
                except Exception:
                    errors.append(traceback.format_exc().strip().splitlines()[-1])
                    invalid += 1
                    continue
                mv = g.get("movement")
                ok = valid_move(mv)
                kicks += calls["attack"]
                if calls.get("last") is not None:
                    last_attack = calls["last"]
                if not ok:
                    invalid += 1
                    errors.append("movement=%r" % (mv,))
                elif abs(mv[0]) < 1.0 and abs(mv[1]) < 1.0:
                    still += 1
            want = EXPECT_KICKS.get(scenario)
            if want is not None and kicks != want:
                errors.append("kicks=%d (expected %d)" % (kicks, want))
            sign = EXPECT_SIGN.get(scenario)
            if sign is not None:
                kw = last_attack[1] if last_attack else {}
                dy = kw.get("y")
                if dy is None:
                    errors.append("no kick with a direction")
                elif (dy > 0) != (sign > 0) or abs(dy) < 1.0:
                    errors.append("kick y=%d (expected sign %+d)" % (round(dy), sign))
            # A scenario is not a pass when the playstyle never moved: every
            # rule in this file is about choosing a direction, and standing
            # still dodges all of them.
            if still and scenario in HOLD_OK:
                allowed_file += still
            elif still:
                refused_file += still
            if still == frames and scenario not in HOLD_OK:
                errors.append("never moved in %d frames" % frames)
            if errors:
                file_failures += 1
                tail = "FAIL  " + errors[0]
                failure_lines.append("%s %s: %s"
                                     % (os.path.basename(path), scenario, errors[0]))
            else:
                tail = "PASS"
            print("%-24s %8d %10d %10d %6d  %s" % (scenario, frames, still, invalid, kicks, tail))
            scenario_rows.append(
                (scenario, frames, still, still if scenario in HOLD_OK else 0)
            )
            csv_rows.append({
                "playstyle": os.path.basename(path),
                "scenario": scenario,
                "frames": frames,
                "moved": frames - still,
                "held_allowed": still if scenario in HOLD_OK else 0,
                "held_refused": 0 if scenario in HOLD_OK else still,
                "invalid": invalid,
                "kicks": kicks,
                "result": "fail" if errors else "pass",
            })
            still_file += still
            frames_file += frames
            failed_file += invalid

        print("-" * 72)
        # The file line is a total; a reader also needs to know which scenario
        # held, and whether the engine allowed it. A refused hold is a stall.
        movement_lines = []
        for scenario, frames, still, allowed in scenario_rows:
            line = ("MOVEMENT %s: %d held (%d allowed, %d refused) of %d frames."
                    % (scenario, still, allowed, still - allowed, frames))
            print(line)
            movement_lines.append(line)
        # One line per file. Two playstyles can be compared without reading
        # every scenario row, and a file with no kick scenario still gets one.
        print("MOVEMENT %s: %d of %d frames held position, %d frames failed."
              % (os.path.basename(path), still_file, frames_file, failed_file))
        # A held frame is not one thing: on the three scenarios where the
        # engine answers None it is correct, and everywhere else it is a stall.
        # The split lets a reader tell a quiet playstyle from a broken one.
        print("HELD %s: allowed %d, refused %d."
              % (os.path.basename(path), allowed_file, refused_file))
        allowed_total += allowed_file
        refused_total += refused_file
        checked += len(SCENARIOS)
        # The JSON names the one scenario to fix first. Refused holds are
        # stalls; invalid frames are a broken style; still frames break the
        # tie. A clean file has no worst scenario.
        worst = max(scenario_rows,
                    key=lambda row: (row[2] - row[3], row[2], row[1]),
                    default=None)
        worst_name = None
        worst_refused = 0
        if worst is not None:
            name, frames, still, allowed = worst
            refused = still - allowed
            if refused:
                worst_name = name
                worst_refused = refused
        summary_rows.append({
            "playstyle": os.path.basename(path),
            "scenarios": len(SCENARIOS),
            "frames": frames_file,
            "still": still_file,
            "allowed": allowed_file,
            "refused": refused_file,
            "invalid": failed_file,
            "failed_scenarios": file_failures,
            "worst_scenario": worst_name,
            "worst_refused": worst_refused,
            "result": "fail" if file_failures else "pass",
        })
        # The chart reads the same rows the MOVEMENT lines print: one source,
        # so a bar cannot disagree with its line. The parser keeps one slot per
        # scenario, so a dropped line becomes a gap and never a zero bar.
        labels = [name for name, _frames, _still, _allowed in scenario_rows]
        prefix = (os.path.basename(path) + " · ") if len(paths) > 1 else ""
        chart_rows.extend(
            (prefix + name, frames, still, allowed)
            for name, frames, still, allowed in movement_chart.parse_movement_rows(
                movement_lines, labels
            )
        )

        failures += file_failures
        still_total += still_file
        frame_total += frames_file
        failed_total += failed_file

    print("-" * 72)
    # The total across every file checked. The table shows a still count per
    # scenario, but nothing totaled it: a playstyle that never moved looked the
    # same as one that moved all game.
    print("MOVEMENT: %d of %d frames held position, %d frames failed."
          % (still_total, frame_total, failed_total))
    print("HELD: allowed %d, refused %d." % (allowed_total, refused_total))
    if args.chart:
        # A combined chart of two styles looked the same as a single one from
        # the header alone. Name the files the bars came from.
        title = "Movement by scenario"
        if len(paths) > 1:
            shown = ", ".join(os.path.basename(path) for path in paths[:3])
            if len(paths) > 3:
                shown += ", ..."
            title = "Movement by scenario · " + shown
        try:
            movement_chart.write(args.chart, chart_rows, title)
        except OSError as error:
            print("cannot write chart %s: %s" % (args.chart, error), file=sys.stderr)
            return 2
        print("CHART: %s" % args.chart)
    if args.movement_csv:
        fields = ("playstyle", "scenario", "frames", "moved", "held_allowed",
                  "held_refused", "invalid", "kicks", "result")
        temporary = args.movement_csv + ".tmp"
        try:
            with open(temporary, "w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(csv_rows)
            os.replace(temporary, args.movement_csv)
        except OSError as error:
            try:
                os.remove(temporary)
            except OSError:
                pass
            print("cannot write csv %s: %s" % (args.movement_csv, error), file=sys.stderr)
            return 2
        print("CSV: %s" % args.movement_csv)
    if args.summary_json:
        payload = {
            "tool": "check_env",
            "styles": summary_rows,
            "result": "fail" if failures else "pass",
        }
        temporary = args.summary_json + ".tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(temporary, args.summary_json)
        except OSError as error:
            try:
                os.remove(temporary)
            except OSError:
                pass
            print("cannot write summary %s: %s" % (args.summary_json, error),
                  file=sys.stderr)
            return 2
        print("SUMMARY: %s" % args.summary_json)
    if failures:
        # The table already says FAIL on each row, but a 29-row list scrolled
        # past the top leaves only a count. Name the rows to fix, in order.
        print("FAILED (%d):" % failures)
        for line in failure_lines[:12]:
            print("  " + line)
        if len(failure_lines) > 12:
            print("  and %d more" % (len(failure_lines) - 12))
        print("RESULT: FAIL / %d of %d scenarios" % (failures, checked))
        return 1
    print("RESULT: PASS / %d of %d scenarios returned a valid move" % (checked, checked))
    return 0


if __name__ == "__main__":
    sys.exit(main())
