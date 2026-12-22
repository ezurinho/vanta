"""Run a `.pyla` playstyle against Pyla's own API stub, without the game.

A playstyle is a Python body executed once per frame with a context injected;
the only output is the `movement` global. Pyla catches exceptions and keeps
going, so a broken playstyle looks like a passive bot instead of an error.
This harness executes the body frame by frame against `playstyles/skeleton.py`
(the API stub that ships with Pyla) so those exceptions are visible, and
checks that `movement` is a joystick vector.

Usage:
    python scripts/pyla_lint.py <playstyle.pyla> --api <skeleton.py> [--frames 60]

The API stub is not vendored: pass the one from your Pyla install, e.g.
`C:/Games/.../cfgs_and_internal/playstyles/skeleton.py`.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import sys
import traceback
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core.sandbox import (  # noqa: E402
    FrameBudgetExceeded,
    check_source_detail,
    compile_source,
    run_with_budget,
)

PLAYER = [860.0, 470.0, 940.0, 550.0]
ENEMY_NEAR = [1020.0, 470.0, 1090.0, 550.0]
ENEMY_FAR = [1500.0, 300.0, 1570.0, 380.0]
ENEMY_CLUMP_A = [1010.0, 470.0, 1080.0, 550.0]
ENEMY_CLUMP_B = [1000.0, 350.0, 1070.0, 430.0]
# A power cube two tiles to the right of the player. The legacy finders answer
# in pixels, which is exactly the mix the harvester got wrong.
CUBE_PX = [[985.0, 505.0, 1015.0, 535.0]]
# A cube to the LEFT of the player, sitting inside the poison gas.
CUBE_GAS_PX = [[760.0, 480.0, 800.0, 520.0]]
CUBE_GAS_ZONE = [[740.0, 460.0, 820.0, 540.0]]
# 160 px up: farther than the gas cube, so "nearest cube" and "safe cube" are
# different answers and the scenario can tell which one the bot took.
CUBE_UP_PX = [[880.0, 330.0, 920.0, 370.0]]
# The native path returns a ground point, not a box, and it is the first path
# the playstyle tries: it needs its own gas case.
NATIVE_CUBE_GAS_PX = (780.0, 500.0)
# The ball, two tiles to the right of the player, in pixels like every box.
BALL_PX = (1000.0, 520.0)     # a ground point, not a box


@dataclass
class Scenario:
    name: str
    context: dict = field(default_factory=dict)


def load_api(path: str):
    spec = importlib.util.spec_from_file_location("pyla_api", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def split_playstyle(text: str):
    """(metadata, body). The first line is a one-line JSON header."""
    lines = text.splitlines(keepends=True)
    if not lines:
        raise ValueError("empty file")
    try:
        metadata = json.loads(lines[0])
    except json.JSONDecodeError as exc:
        raise ValueError("line 1 is not a JSON metadata header: %s" % exc) from exc
    if not isinstance(metadata, dict):
        raise ValueError("the metadata header is not an object")
    return metadata, "".join(lines[1:])


TILES_PER_PX = 1.0 / 60.0        # one tile of ground is ~60 px in these frames
BULL_RANGE = [3.0, 5.3, 11.0]    # safe, attack, super, in tiles
# The archetype gate in a playstyle reads ranges, so one brawler cannot prove
# it: a thrower, a sniper and an assassin have to be run too.
BROWSER_RANGES = {              # safe, attack, super, in tiles
    "bull": BULL_RANGE,
    "dynamike": [3.0, 8.0, 9.0],
    "piper": [6.0, 10.0, 9.0],
    "mortis": [1.0, 2.0, 7.0],
}


def realistic_api(calls: dict, brawler: str = "bull") -> dict:
    """A working stub of the API, so the playstyle's logic actually runs.

    The shipped skeleton returns zeros everywhere: a script that is obviously
    broken still looks healthy against it. These return what the real calls
    mean (boxes to centres, pixels to tiles, a joystick vector to a point).

    Every stub keeps the real API's argument names even where the browser
    model ignores one: a Pyla file may pass `need_actual`, `skill_type`,
    `search_tiles`, `min_tiles` or `player_data`, and refusing them would
    fail a healthy file.
    """
    ranges = BROWSER_RANGES.get(str(brawler).lower(), BULL_RANGE)
    def centre(box, need_actual=True):
        return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)

    def tiles_between(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1]) * TILES_PER_PX

    def closest(boxes, player, walls, skill_type="attack"):
        if not boxes:
            return None, None
        best = min(boxes, key=lambda b: tiles_between(centre(b), player))
        return centre(best), tiles_between(centre(best), player)

    def toward(goal, start=None, **kwargs):
        if start is None:
            start = calls.get("last_player", centre(PLAYER))
        dx, dy = goal[0] - start[0], goal[1] - start[1]
        mag = math.hypot(dx, dy)
        if mag < 1e-6:
            return None
        return (dx / mag * 100.0, dy / mag * 100.0)

    def gas_info(point=None, search_tiles=12.0):
        inside = False
        if point is not None:
            # The real API answers None - no front inside the observed search
            # area, or an unobservable query - and that is not proof of safety.
            for box in calls.get("gas_unknown") or []:
                if box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]:
                    return {"in_gas": None,
                            "distances": {"up": None, "down": None,
                                          "left": None, "right": None}}
            for box in calls.get("gas_zones") or []:
                if box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]:
                    inside = True
                    break
        return {"in_gas": inside if point is not None else False,
                "distances": {"up": None, "down": None, "left": None, "right": None}}

    def attack(**kwargs):
        calls["attacks"] += 1

    def use_super(**kwargs):
        calls["supers"] += 1

    return {
        "get_entity_pos": centre,
        "get_entity_hit_circle": lambda box: (centre(box), 30.0),
        "tiles_between": tiles_between,
        "get_brawler_range": lambda name: list(ranges),
        "is_there_enemy": lambda enemies: bool(enemies),
        "is_there_enemy_spawnable": lambda data: bool(data),
        "is_enemy_spawnable": lambda box: False,
        "find_closest_enemy": closest,
        "find_closest_enemy_spawnable": lambda data, p, w: (None, None),
        "find_closest_teammate": lambda mates, p, w: closest(mates, p, w),
        # Ground points: the real contract of find_power_cubes, so the
        # playstyle's distance and gas checks see the cube, not a corner.
        "find_power_cubes": lambda: [list(centre_of(c)) for c in (calls.get("cubes") or [])],
        "power_cube_to_collect": lambda e, t, r: (
            tuple(calls["native_cube"]) if calls.get("native_cube") else None),
        "find_ball": lambda: calls.get("ball"),
        "is_ball_owner": lambda *a, **k: True,
        "is_enemy_hittable": lambda p, e, walls, skill="attack": True,
        "is_path_blocked": lambda box, move, walls, tiles=1.0: False,
        "get_hittable_aim_point": lambda p, e, walls, skill="attack": tuple(e),
        "must_brawler_hold_attack": lambda name, info=None: False,
        "move_towards": toward,
        "move_toward": toward,
        "screen_to_joystick": lambda origin, point: toward(point, origin),
        "rotate_movement": lambda move, angle: (
            move[0] * math.cos(angle) - move[1] * math.sin(angle),
            move[0] * math.sin(angle) + move[1] * math.cos(angle)),
        "normalize_move": lambda x, y, radius=100.0: toward((x, y), (0.0, 0.0)),
        "attack": attack,
        "use_super": use_super,
        "use_gadget": lambda **kwargs: calls.__setitem__("gadgets", calls["gadgets"] + 1),
        "use_hypercharge": lambda **kwargs: None,
        "is_there_poison_gas": lambda *a, **k: {"up": 0, "down": 0, "left": 0, "right": 0},
        "escape_poison_gas": lambda **kwargs: None,
        "poison_gas_info": gas_info,
        # Far to the right of the spawn on purpose: the explore fallback then
        # walks right every frame instead of picking a random direction, so a
        # scenario can tell "walked to the thing" from "walked somewhere".
        "map_center_point": lambda: (1400.0, 510.0),
        "map_position": lambda: {"col": 30, "row": 30, "side": "center",
                                 "map_size": (60, 60)},
        "world_point": lambda point: tuple(point),
        "screen_point": lambda world: tuple(world),
        "point_at_tiles": lambda point, dx, dy: (point[0] + dx * 60.0, point[1] + dy * 60.0),
        "find_boxes": lambda: [],
        "find_closest_box": lambda player, walls: (None, None),
        "find_teammate_indicators": lambda: [],
        "teammate_indicator_point": lambda: None,
        "is_in_bush": lambda point: False,
        "nearest_bush": lambda point: (None, None),
        "find_bushes": lambda min_tiles=1.0: [],
        "compute_enemy_movement": lambda *a, **k: (0.0, 0.0),
        "calculate_intercept_point": lambda p, e, *a, **k: tuple(e),
        "can_escape_auto_aim": lambda *a, **k: False,
        "constrain_enemy_prediction": lambda point: tuple(point),
        "predict_attack_launch": lambda p, e, *a, **k: (tuple(p), tuple(e)),
        "future_position": lambda pos, t, move, speed=None: tuple(pos),
        "is_in_brawlball_goal": lambda *a, **k: False,
        "time_now": lambda: api_time(calls),
    }


def api_time(calls: dict) -> float:
    """A clock that advances 1/60 s per frame, like the game tick."""
    return 1000.0 + calls.get("frame", 0) / 60.0


class FakeTime:
    """The `time` module as a playstyle sees it, but on the harness clock."""

    def __init__(self, calls):
        self.calls = calls

    def time(self):
        return api_time(self.calls)

    def perf_counter(self):
        return api_time(self.calls)

    def sleep(self, seconds):
        return None


def api_namespace(api, scenario: Scenario, calls: dict | None = None,
                  brawler: str = "bull") -> dict:
    namespace = {k: v for k, v in vars(api).items() if not k.startswith("__")}
    if calls is None:
        calls = {"attacks": 0, "supers": 0, "gadgets": 0}
    ranges = BROWSER_RANGES.get(str(brawler).lower(), BULL_RANGE)
    namespace.update(realistic_api(calls, brawler))
    namespace["time"] = FakeTime(calls)
    namespace["player_data"] = list(PLAYER)
    namespace["enemy_data"] = []
    namespace["enemy_brawler_data"] = []
    namespace["enemy_spawnable_data"] = []
    namespace["teammate_data"] = []
    namespace["brawler"] = str(brawler).lower()
    namespace["current_brawler"] = str(brawler).lower()
    namespace["persistent_data"] = {"time_since_holding_attack": None}
    namespace["is_super_ready"] = True
    namespace["is_gadget_ready"] = True
    namespace["is_hypercharge_ready"] = False
    namespace.update(scenario.context)
    namespace["brawlers_info"] = {str(brawler).lower(): {
        "attack_range": ranges[1],
        "safe_range": ranges[0],
        "super_range": ranges[2],
        "super_type": "charge",
        "speed": 800.0}}
    namespace["brawler_info"] = namespace["brawlers_info"][str(brawler).lower()]
    return namespace


SCENARIOS = (
    Scenario("idle", {}),
    Scenario("enemy_near", {"enemy_data": [list(ENEMY_NEAR)],
                            "enemy_brawler_data": [list(ENEMY_NEAR)]}),
    Scenario("enemy_far", {"enemy_data": [list(ENEMY_FAR)],
                           "enemy_brawler_data": [list(ENEMY_FAR)]}),
    Scenario("two_enemies", {"enemy_data": [list(ENEMY_NEAR), list(ENEMY_FAR)],
                             "enemy_brawler_data": [list(ENEMY_NEAR), list(ENEMY_FAR)]}),
    Scenario("clump", {"enemy_data": [list(ENEMY_CLUMP_A), list(ENEMY_CLUMP_B)],
                       "enemy_brawler_data": [list(ENEMY_CLUMP_A), list(ENEMY_CLUMP_B)]}),
    Scenario("with_teammates", {"enemy_data": [list(ENEMY_FAR)],
                                "teammate_data": [[600.0, 400.0, 670.0, 470.0]],
                                "enemy_brawler_data": [list(ENEMY_FAR)]}),
    Scenario("cube_near", {"cubes": [list(c) for c in CUBE_PX]}),
    Scenario("cube_in_gas", {"cubes": [list(c) for c in CUBE_GAS_PX],
                            "gas_zones": [list(b) for b in CUBE_GAS_ZONE]}),
    Scenario("cube_safe_beats_gas", {"cubes": [list(c) for c in CUBE_GAS_PX] +
                                              [list(c) for c in CUBE_UP_PX],
                                    "gas_zones": [list(b) for b in CUBE_GAS_ZONE]}),
    Scenario("native_cube_in_gas", {"native_cube": list(NATIVE_CUBE_GAS_PX),
                                   "gas_zones": [list(b) for b in CUBE_GAS_ZONE]}),
    Scenario("cube_unknown_gas", {"cubes": [list(c) for c in CUBE_GAS_PX],
                                  "gas_unknown": [list(b) for b in CUBE_GAS_ZONE]}),
    Scenario("ball_near", {"ball": BALL_PX}),
)

# A scenario that only makes sense in one mode: a ball playstyle has no cubes
# and a showdown one has no ball, and a FAIL for the other mode is noise.
SPECIAL_MODES = {"cube_near": "showdown", "cube_in_gas": "showdown",
                 "cube_safe_beats_gas": "showdown",
                 "native_cube_in_gas": "showdown",
                 "cube_unknown_gas": "showdown", "ball_near": "ball"}

# Counts alone pass a bot that walks away from what it was sent for: a scenario
# can name what the last frame's vector has to do.
EXPECT = {
    "cube_near": lambda move: (
        move[0] > 0.1,
        "the cube is two tiles to the right, the bot should walk right: got %r" % (move,),
    ),
    "ball_near": lambda move: (
        move[0] > 0.1,
        "the ball is two tiles to the right, the bot should walk right: got %r" % (move,),
    ),
    # The cube is to the left and the map centre is to the right: walking left
    # means the bot dived into the gas for a cube.
    "cube_in_gas": lambda move: (
        move[0] > 0.1,
        "the only cube is inside the gas: the bot should not walk into it: got %r" % (move,),
    ),
    # The gas cube is the nearest one; the safe one is up and the map centre is
    # right, so up proves the bot compared the two and took the right one.
    "cube_safe_beats_gas": lambda move: (
        move[1] < -0.1 and abs(move[1]) > abs(move[0]),
        "the nearest cube is in the gas and the safe one is up (mostly up, "
        "not a leftward drift with a bit of up): got %r" % (move,),
    ),
    "native_cube_in_gas": lambda move: (
        move[0] > 0.1,
        "the native path's only cube is inside the gas: got %r" % (move,),
    ),
    # in_gas None means "no front in view", not "safe": the rule is to harvest
    # anyway, so a cube to the left must be walked to. Turning the fail-open
    # into a fail-closed "fix" would fail here.
    "cube_unknown_gas": lambda move: (
        move[0] < -0.1,
        "an unreadable gas mask must not stop the harvest (fail open): got %r" % (move,),
    ),
}


def gas_context(api) -> dict:
    """Every side reported as gas: the script must move somewhere sane."""
    def gas(player_data, threshold=7000, area_from_player_checked=1.5):
        return {"up": 900, "down": 900, "left": 900, "right": 900}
    return {"is_there_poison_gas": gas}


def centre_of(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def check_movement(value):
    if value is None:
        return "movement is None (joystick released)"
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return "movement is not a 2-item sequence: %r" % (value,)
    for part in value:
        if not isinstance(part, (int, float)) or not math.isfinite(part):
            return "movement has a non-finite part: %r" % (value,)
    return None


def run(playstyle: str, api_path: str, frames: int = 30,
        brawler: str = "bull") -> int:
    text = open(playstyle, encoding="utf-8", errors="replace").read()
    try:
        metadata, body = split_playstyle(text)
    except ValueError as exc:
        print("header: FAIL %s" % exc)
        return 1
    print("file: %s" % playstyle)
    print("name: %s" % metadata.get("name", "?"))
    print("gamemodes: %s" % (metadata.get("gamemodes"),))
    print("brawler: %s (%s)" % (brawler, BROWSER_RANGES.get(str(brawler).lower(), BULL_RANGE)))
    safe, why, line = check_source_detail(body, playstyle)
    if not safe:
        if why.startswith("syntax error"):
            print("syntax: FAIL %s" % why)
        else:
            print("safety: FAIL line %d: %s" % (line + 1, why))
        return 1
    try:
        code = compile_source(body, playstyle)
    except SyntaxError as exc:
        print("syntax: FAIL line %s: %s" % (exc.lineno, exc.msg))
        return 1
    print("syntax: ok")

    api = load_api(api_path)
    modes = " ".join(str(m) for m in (metadata.get("gamemodes") or [])).lower()
    scenarios = [
        s for s in list(SCENARIOS) + [Scenario("in_gas", gas_context(api))]
        if not (s.name in SPECIAL_MODES and SPECIAL_MODES[s.name] not in modes)
    ]
    failures = 0
    for scenario in scenarios:
        calls = {"attacks": 0, "supers": 0, "gadgets": 0, "moves": [],
                 "cubes": scenario.context.get("cubes"),
                 "native_cube": scenario.context.get("native_cube"),
                 "gas_zones": scenario.context.get("gas_zones"),
                 "gas_unknown": scenario.context.get("gas_unknown"),
                 "ball": scenario.context.get("ball")}
        namespace = api_namespace(api, scenario, calls, brawler)
        errors = []
        movements = []
        for frame in range(frames):
            namespace["frame"] = frame
            calls["frame"] = frame
            try:
                run_with_budget(code, namespace)
            except FrameBudgetExceeded as exc:
                errors.append((frame, "FrameBudgetExceeded: %s" % exc, ""))
                if len(errors) >= 3:
                    break
            except Exception:                      # noqa: BLE001 - it is the report
                tb = traceback.format_exc(limit=4).strip().splitlines()
                errors.append((frame, tb[-1], tb[-4] if len(tb) > 3 else ""))
                if len(errors) >= 3:
                    break
            problem = check_movement(namespace.get("movement"))
            if problem:
                errors.append((frame, problem, ""))
                break
            movements.append(tuple(namespace["movement"]))
            calls["last_player"] = centre_of(namespace["player_data"])
        # A scenario can name what the last frame's vector has to do: counts
        # alone pass a bot that walks away from the thing it was sent for.
        expectation = EXPECT.get(scenario.name)
        if expectation is not None and movements:
            verdict, detail = expectation(movements[-1])
            if not verdict:
                errors.append((len(movements) - 1, detail, ""))

        status = "ok" if not errors else "FAIL"
        moved = sum(1 for m in movements if any(abs(v) > 0.01 for v in m))
        print("  %-14s %-4s frames=%d moved=%d attacks=%d supers=%d"
              % (scenario.name, status, len(movements), moved,
                 calls["attacks"], calls["supers"]))
        for frame, message, where in errors:
            print("      frame %d: %s" % (frame, message))
            if where:
                print("      %s" % where.strip())
        if errors:
            failures += 1
    print("scenarios failed: %d/%d" % (failures, len(scenarios)))
    return 0 if failures == 0 else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="pyla_lint", description=__doc__)
    parser.add_argument("playstyle")
    parser.add_argument("--api", required=True,
                        help="path to Pyla's playstyles/skeleton.py")
    parser.add_argument("--frames", type=int, default=30)
    parser.add_argument("--brawler", default="bull",
                        help="bull, dynamike, piper or mortis: the archetype gate"
                             " reads ranges, so more than one brawler is the point")
    args = parser.parse_args(argv)
    return run(args.playstyle, args.api, args.frames, args.brawler)


if __name__ == "__main__":
    sys.exit(main())
