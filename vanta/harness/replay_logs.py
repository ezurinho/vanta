"""Replay real match logs through the playstyle and grade its decisions.

The match log has everything the engine fed the playstyle: player, enemies,
teammates, walls, the ball and the map row. Rebuilding that context and running
the current playstyle over thousands of real frames shows how the bot would
have played those exact situations, without waiting for a new match.

The engine helpers are approximated (the real ones are compiled into Pyla):
straight-line move_towards, swept-circle path checks against the logged walls,
tiles at 36 px. Decisions are therefore indicative, not bit-exact.

    python replay_logs.py [log_count]
    python replay_logs.py --list log-a.jsonl.gz,log-b.jsonl.gz

Reports per match: frames, still frames, exceptions, and - the number that
matters - how often a free ball more than 3 tiles away is actually chased.
"""
import argparse
import glob
import gzip
import json
import math
import os
import sys

from ..core.sandbox import (
    FrameBudgetExceeded,
    check_source_detail,
    compile_source,
    run_with_budget,
)
from . import bundled_playstyle, check_env, playstyle_chart, roster_path
from .match_log import MatchLogError, open_binary, parse_log, validate_event, validate_frame

HERE = os.path.dirname(os.path.abspath(__file__))
WINDOWS_LOG_DIR = (
    "C:/Games/jsjsjsjs/brawl stars/pyla-stable-v1.1/cfgs_and_internal/"
    "match_logs/default"
)


def _default_log_dir():
    """The author's Windows path is not a default on Linux or macOS."""
    override = os.environ.get("PYLA_MATCH_LOGS")
    if override:
        return override
    if os.name == "nt":
        return WINDOWS_LOG_DIR
    return os.path.join(os.path.expanduser("~"), "pyla", "match_logs")


# Excel, LibreOffice and Sheets run a cell that starts with one of these as a
# formula. The full-width forms are the same characters in a Japanese locale.
_FORMULA_START = "=+-@\t\r\n\uFF1D\uFF0B\uFF0D\uFF20"


def _csv_cell(value):
    """Quote one CSV cell and keep a formula from starting a cell."""
    text = str(value)
    if text and text[0] in _FORMULA_START:
        # OWASP CSV injection guidance: a leading apostrophe makes the
        # spreadsheet read the cell as text.
        text = "'" + text
    if any(char in text for char in '",\n\r'):
        return '"' + text.replace('"', '""') + '"'
    return text


def write_text(path, text):
    """Write a whole text file in one step.

    The bytes go to a temporary name and are moved over the target, so a
    crash or a full disk leaves the previous file instead of half a new one.
    """
    temporary = path + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except OSError:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


def session_trend(results):
    """Compare the older and newer half of the replayed sessions."""
    if len(results) < 2:
        return None
    middle = len(results) // 2
    halves = (results[:middle], results[middle:])
    free_totals = [sum(int(item.get("chased_total", 0)) for item in half) for half in halves]
    metric = "free ball" if all(total > 0 for total in free_totals) else "still frames"
    rates = []
    for index, half in enumerate(halves):
        if metric == "free ball":
            rates.append(100.0 * sum(int(item.get("chased", 0)) for item in half) / free_totals[index])
        else:
            frames = sum(int(item.get("frames", 0)) for item in half)
            if frames <= 0:
                return None
            rates.append(100.0 * sum(int(item.get("still", 0)) for item in half) / frames)
    return {"metric": metric, "older": rates[0], "newer": rates[1], "delta": rates[1] - rates[0]}


def session_trend_reason(results):
    """Say why the trend is absent instead of hiding the section."""
    if len(results) < 2:
        return "needs at least two sessions"
    free_totals = [int(item.get("chased_total", 0)) for item in results]
    frames = sum(int(item.get("frames", 0)) for item in results)
    if not all(total > 0 for total in free_totals) and frames <= 0:
        return "needs free-ball or frame totals"
    return "no comparable halves"


def playstyle_score(result):
    """Score one session from 0 to 100.

    The base is the free-ball chase rate. A session without a free ball uses
the moving-frame share. Exceptions and invalid moves subtract their share of
the frames, so a style cannot hide a crash behind a good average.
    """
    frames = int(result.get("frames", 0) or 0)
    if frames <= 0:
        return None
    chased_total = int(result.get("chased_total", 0) or 0)
    if chased_total > 0:
        base = 100.0 * int(result.get("chased", 0) or 0) / chased_total
    else:
        base = 100.0 - 100.0 * int(result.get("still", 0) or 0) / frames
    bad = int(result.get("exceptions", 0) or 0) + int(result.get("invalid", 0) or 0)
    penalty = 100.0 * bad / frames
    return round(max(0.0, min(100.0, base - penalty)), 1)


def read_result(event):
    """Read the result event from one log line, or None.

    The replay skips non-match lines, so this is the only place that reads the
    outcome. An unknown outcome stays None: a gap, never a win. The score is
    kept when it is a number pair, even if the outcome word is new.
    """
    if not isinstance(event, dict) or event.get("state") != "result":
        return None
    data = event.get("result")
    if not isinstance(data, dict):
        return None
    raw = str(data.get("outcome") or "").strip().lower()
    outcome = {
        "victory": "win", "win": "win",
        "defeat": "loss", "loss": "loss",
        "draw": "draw",
    }.get(raw)
    score = data.get("score")
    goals = None
    if (isinstance(score, (list, tuple)) and len(score) >= 2
            and all(isinstance(part, (int, float)) and not isinstance(part, bool)
                    for part in score[:2])):
        goals = [int(score[0]), int(score[1])]
    if outcome is None and goals is None:
        return None
    return {"outcome": outcome, "score": goals}


def session_record(results):
    """Wins, draws, losses and goals over the replayed sessions, or None.

    Only a result with a known outcome counts. A style with no result line has
    no record: the report draws a gap instead of a 0-0. The goal difference
    needs a score on every counted result; one missing score makes it None so
    a partial total cannot look complete.
    """
    wins = losses = draws = with_goals = 0
    goals_for = goals_against = 0
    for item in results:
        outcome = item.get("outcome")
        if outcome not in ("win", "loss", "draw"):
            continue
        if outcome == "win":
            wins += 1
        elif outcome == "loss":
            losses += 1
        else:
            draws += 1
        score = item.get("score")
        if (isinstance(score, (list, tuple)) and len(score) >= 2
                and all(isinstance(part, int) for part in score[:2])):
            goals_for += score[0]
            goals_against += score[1]
            with_goals += 1
    decided = wins + losses + draws
    if not decided:
        return None
    return {
        "wins": wins, "losses": losses, "draws": draws,
        "decided": decided, "with_goals": with_goals,
        "goals_for": goals_for, "goals_against": goals_against,
        "goal_diff": goals_for - goals_against if with_goals == decided else None,
        "win_rate": round(100.0 * wins / decided, 1),
    }


def minimum_score(results):
    """Return the worst session score, or None when no session can be scored."""
    scores = [playstyle_score(item) for item in results]
    scores = [score for score in scores if score is not None]
    return min(scores) if scores else None


def best_playstyle_indexes(scores):
    """Return every index with the highest score; ties share the mark.

    A style with no scored session stays out. The mark ranks styles on the
    same logs, so a good average cannot hide a bad session.
    """
    values = [(index, score) for index, score in enumerate(scores) if score is not None]
    if not values:
        return []
    top = max(score for _index, score in values)
    return [index for index, score in values if score == top]


CSV_HEADER = ("playstyle,frames,still_pct,exceptions,invalid,free_ball_pct,"
              "min_score,best,wins,losses,draws,goal_diff")


def playstyle_csv(rows, records=None):
    """Build the compared playstyle table as portable CSV text.

    `records` runs parallel to `rows`. A None record leaves the four result
    cells empty, so a style without a result line is not written as 0-0-0.
    """
    lines = [CSV_HEADER]
    for index, row in enumerate(rows):
        record = None
        if records is not None and index < len(records):
            record = records[index]
        elif len(row) > 8:
            record = row[8]
        values = list(row[:8])
        if record is None:
            values += ["", "", "", ""]
        else:
            values += [
                record["wins"], record["losses"], record["draws"],
                "" if record["goal_diff"] is None else record["goal_diff"],
            ]
        lines.append(",".join(_csv_cell(cell) for cell in values))
    return "\n".join(lines) + "\n"


def _json_style(row, scores=None, log_labels=None):
    """One table row as JSON values, not as display strings."""
    label, frames, still_pct, exceptions, invalid, chase, worst, best = row
    free = None
    if isinstance(chase, str) and chase.endswith("%"):
        try:
            free = float(chase[:-1])
        except ValueError:
            free = None
    scored = [score for score in (scores or []) if score is not None]
    # One entry per replayed log, in the order the files were read. A log that
    # produced no scored session stays as a null score, so the array lines up
    # with log_files and a CI diff names the exact match that regressed.
    labels = list(log_labels or [])
    session_scores = [
        {"log": labels[index] if index < len(labels) else "log %d" % (index + 1),
         "score": score}
        for index, score in enumerate(scores or [])
    ]
    return {
        "playstyle": label,
        "frames": frames,
        "still_pct": still_pct,
        "exceptions": exceptions,
        "invalid": invalid,
        "free_ball_pct": free,
        "worst_session": None if worst == "" else worst,
        "sessions": len(scored),
        "best_session": max(scored) if scored else None,
        "spread": round(max(scored) - min(scored), 1) if scored else None,
        "strong_session_pct": playstyle_chart.strong_rate(scored),
        "median_session": playstyle_chart.median_score(scored),
        "consistency": playstyle_chart.consistency(scored),
        "retention": playstyle_chart.retention(scored),
        "session_scores": session_scores,
        "best": best == "yes",
    }


def brawler_summary(frames):
    """Name the brawlers a log replays with.

    The replay carries one brawler into every frame; a log that mixes two is
    not the match the reader thinks it is. The validator says so instead of
    reporting a clean frame count.
    """
    names = sorted({str(frame.get("_brawler")) for frame in frames
                    if frame.get("_brawler")})
    if not names:
        return "brawler unknown"
    if len(names) == 1:
        return "brawler %s" % names[0]
    shown = ", ".join(names[:4])
    if len(names) > 4:
        shown += ", ..."
    return "mixed brawlers: %s" % shown


def style_labels(paths):
    """Short file names, with the parent folder when two files share a name.

    Two versions of `attack.pyla` from different folders would print two
    identical rows, and the CSV, JSON and chart could not tell them apart.
    The parent folder keeps both readable; a numeric suffix covers the rare
    case where the parents are named the same too. The source logs need the
    same rule: `a/match.jsonl.gz` and `b/match.jsonl.gz` are not one file.
    """
    names = [os.path.basename(path) for path in paths]
    if len(set(names)) == len(names):
        return names
    labels = []
    used = set()
    for path in paths:
        parent = os.path.basename(os.path.dirname(os.path.abspath(path)))
        base = (parent + "/" + os.path.basename(path)) if parent else os.path.basename(path)
        label = base
        count = 2
        while label in used:
            label = "%s (%d)" % (base, count)
            count += 1
        used.add(label)
        labels.append(label)
    return labels


def playstyle_json(rows, logs, scores_by_style=None, passed=None, min_score=None,
                   log_files=None, below_minimum=None, trends=None,
                   unreadable_logs=None):
    """The compared table as JSON, for a script instead of a reader."""
    rows = list(rows)
    scores_by_style = list(scores_by_style or [])
    styles = [
        _json_style(row, scores_by_style[index] if index < len(scores_by_style) else None,
                    log_files)
        for index, row in enumerate(rows)
    ]
    if trends is not None:
        # The console prints older half -> newer half; a CI artifact that only
        # carries scores cannot answer whether the style is getting better.
        trends = list(trends)
        for index, style in enumerate(styles):
            style["trend"] = trends[index] if index < len(trends) else None
    payload = {"version": 1, "logs": logs, "styles": styles}
    if log_files is not None:
        payload["log_files"] = list(log_files)
    if passed is not None:
        payload["passed"] = bool(passed)
    if min_score is not None:
        payload["min_score"] = min_score
        payload["below_minimum"] = list(below_minimum or [])
    if unreadable_logs:
        # `passed: false` did not say which log could not be read; a CI reader
        # saw a null score with no cause.
        payload["unreadable_logs"] = list(unreadable_logs)
    return payload


LOG_DIR = _default_log_dir()
TILE = 36.0


def centre(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def segment_hits_wall(p1, p2, wall, steps=14):
    x1, y1, x2, y2 = wall[0], wall[1], wall[2], wall[3]
    for i in range(1, steps):
        t = i / float(steps)
        x = p1[0] + (p2[0] - p1[0]) * t
        y = p1[1] + (p2[1] - p1[1]) * t
        if x1 <= x <= x2 and y1 <= y <= y2:
            return True
    return False


class _Clock(object):
    """Virtual engine clock: one frame is 1/60 s.

    The playstyle measures every cooldown (kick, dribble, super, gadget) with
    time.time(). Replaying at wall-clock speed compressed a whole match into a
    couple of real seconds, so the first super started a 1.2 s cooldown that
    swallowed the rest of the log and the replay under-reported every gated
    action. A virtual clock makes those timers behave like the real game."""

    def __init__(self, start=1000.0):
        self.t = start

    def time(self):
        return self.t

    def monotonic(self):
        return self.t

    def perf_counter(self):
        return self.t


def _closest(boxes, origin):
    best = (None, None)
    for box in boxes or ():
        p = centre(box)
        d = math.hypot(p[0] - origin[0], p[1] - origin[1]) / TILE
        if best[1] is None or d < best[1]:
            best = (p, d)
    return best


# These helpers never change between frames. Building them once keeps the
# replay loop from allocating the same lambdas sixty times a second.
EMPTY_BUILTINS = {}

STATIC_CONTEXT = {
    "true": True,
    "false": False,
    "null": None,
    "get_entity_pos": centre,
    "get_distance": lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]),
    "get_actual_player_box": lambda b: list(b),
    "is_there_enemy": lambda e: bool(e),
    "use_hypercharge": lambda *a, **k: None,
    "get_random_movement": lambda: (0.0, -75.0),
    "find_closest_enemy": lambda enemies_, pp, w, skill: _closest(enemies_, pp),
    "find_closest_teammate": lambda mates_, pp, w: _closest(mates_, pp),
    "is_there_poison_gas": lambda *a, **k: {"up": 0, "down": 0, "left": 0, "right": 0},
    "is_enemy_hittable": lambda pp, ep, w, skill: not any(
        segment_hits_wall(pp, ep, wall) for wall in w),
    "rotate_movement": lambda mv, ang: mv,
    "normalize_move": lambda x, y, r=100: (x, y),
    "point_at_tiles": lambda p, dx, dy: (p[0] + dx * TILE, p[1] - dy * TILE),
    "map_center_point": lambda: (640.0, 360.0),
    "nearest_bush": lambda p: (None, None),
    "find_bushes": lambda *a, **k: [],
    "find_closest_box": lambda *a, **k: (None, None),
    "power_cube_to_collect": lambda *a, **k: None,
    "teammate_indicator_point": lambda: None,
    "find_teammate_indicators": lambda: [],
    "is_in_brawlball_goal": lambda *a, **k: False,
    "tiles_between": lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]) / TILE,
    "world_point": lambda p: p,
    "screen_point": lambda p: p,
    "can_escape_auto_aim": lambda *a, **k: True,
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
}


_BASE_CTX = dict(check_env.SAFE_GLOBALS)
_BASE_CTX.update(STATIC_CONTEXT)


class _ConstantReader(object):
    """A callable that returns one saved value.

    The brawler range and the hold flag do not change between frames. One
    reader per brawler replaces two closures and a small list on every frame.
    """

    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value

    def __call__(self, *args, **kwargs):
        return self.value


def build_ctx(frame, persistent, shots, abilities=(0, 0), validated=False,
              globals_ready=False, ranges=None, holds=None, actions=None):
    det = frame.get("det")
    if det is None:
        det = {}
    elif not isinstance(det, dict):
        raise ValueError("det is not an object")
    player = (det.get("player") or [None])[0]
    if not player:
        return None
    # replay() already ran validate_frame, which checks this exact box. The
    # second check was a measurable part of every replayed frame.
    if not validated and not (isinstance(player, (list, tuple)) and len(player) >= 4
                              and all(isinstance(value, (int, float))
                                      for value in player[:4])):
        raise ValueError("det.player is not a box")
    enemies = det.get("enemy") or []
    mates = det.get("teammate") or []
    walls = frame.get("walls") or []
    bushes = frame.get("bushes") or []
    balls = (frame.get("elements_view") or {}).get("ball") or []
    ball = balls[0].get("point") if balls else None
    player_pos = centre(player)

    raw_map = frame.get("map_position")
    if isinstance(raw_map, list) and len(raw_map) >= 2:
        map_col, map_row = raw_map[0], raw_map[1]
    elif isinstance(raw_map, dict):
        map_col, map_row = raw_map.get("col"), raw_map.get("row")
    else:
        map_col, map_row = None, None

    info = frame.get("_brawler_info") or {}

    def to_joystick(origin, goal):
        dx = goal[0] - origin[0]
        dy = goal[1] - origin[1]
        n = math.hypot(dx, dy)
        if n < TILE * 0.5:  # the engine stands still once it is on the goal
            return (0.0, 0.0)
        return (dx / n * 75.0, dy / n * 75.0)

    def path_blocked(box, move, walls_list, distance=None):
        if not walls_list:
            return False
        n = math.hypot(move[0], move[1])
        if n < 1:
            return False
        step = distance or TILE
        start = centre(box)
        end = (start[0] + move[0] / n * step, start[1] + move[1] / n * step)
        for wall in walls_list:
            if segment_hits_wall(start, end, wall):
                return True
        return False

    def kick_point():
        if ball is None:
            return None
        mine = math.hypot(player_pos[0] - ball[0], player_pos[1] - ball[1]) / TILE
        if mine > 1.2:
            return None
        for other in list(enemies) + list(mates):
            p = centre(other)
            if math.hypot(p[0] - ball[0], p[1] - ball[1]) / TILE < mine:
                return None
        return (ball[0], ball[1] - 8.0 * TILE)

    dynamic = {
        "player_data": player,
        "enemy_data": enemies,
        "teammate_data": mates,
        "walls": walls,
        "bushes": bushes,
        "brawler": frame.get("_brawler") or "bull",
        "current_brawler": frame.get("_brawler") or "bull",
        "brawlers_info": {frame.get("_brawler") or "bull": info},
        "persistent_data": persistent,
        "is_gadget_ready": abilities[0],
        "is_hypercharge_ready": False,
        "is_super_ready": abilities[1],
        "TILE_SIZE": TILE,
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
        "get_brawler_range": ranges if ranges else (lambda name: [
            float(info.get("safe_range") or 200.0) / 60.0,
            float(info.get("attack_range") or 340.0) / 60.0,
            float(info.get("super_range") or 500.0) / 60.0,
        ]),
        "attack": actions[0] if actions else (
            lambda *a, **k: shots.__setitem__(0, shots[0] + 1)),
        "use_super": actions[1] if actions else (
            lambda *a, **k: shots.__setitem__(1, shots[1] + 1)),
        "use_gadget": actions[2] if actions else (
            lambda *a, **k: shots.__setitem__(2, shots[2] + 1)),
        "must_brawler_hold_attack": holds if holds else (
            lambda *a, **k: (info.get("hold_attack") or 0) > 0),
        "is_path_blocked": path_blocked,
        "move_towards": lambda goal, start=None, **k: to_joystick(player_pos, goal),
        "find_path": lambda *a, **k: [player_pos, (player_pos[0], player_pos[1] - 50.0)],
        "screen_to_joystick": to_joystick,
        "map_position": lambda: {"col": map_col, "row": map_row, "map_size": None},
        "find_ball": lambda: ball,
        "ball_kick_point": kick_point,
        "is_in_bush": lambda p: any(w[0] <= p[0] <= w[2] and w[1] <= p[1] <= w[3] for w in bushes),
        "future_position": lambda *a, **k: player_pos,
        "calculate_intercept_point": lambda *a, **k: ball or player_pos,
    }
    if globals_ready:
        # The safe globals and the static helpers never change. One merged
        # base copy saves a full dict copy and update on every frame.
        ctx = dict(_BASE_CTX)
    else:
        ctx = dict(STATIC_CONTEXT)
    ctx.update(dynamic)
    return ctx, player_pos, ball, enemies, mates


def replay(path, code, info_by_brawler):
    brawler = "bull"
    persistent = {}
    frames = still = exceptions = invalid = 0
    malformed = 0
    first_bad = None
    chased = chased_total = 0
    reasons = {"carrying": 0, "near_ball": 0, "enemy_pressure": 0, "rival_closer": 0,
               "keeper": 0, "other": 0}
    samples = []
    shots = [0, 0, 0]  # attacks, supers, gadgets
    errs = []
    match_result = None
    readers = {}

    def readers_for(name):
        """One constant reader pair per brawler, built once."""
        if name not in readers:
            data = info_by_brawler.get(name) or {}
            readers[name] = (
                _ConstantReader((
                    float(data.get("safe_range") or 200.0) / 60.0,
                    float(data.get("attack_range") or 340.0) / 60.0,
                    float(data.get("super_range") or 500.0) / 60.0,
                )),
                _ConstantReader((data.get("hold_attack") or 0) > 0),
            )
        return readers[name]

    def count_attack(*_args, **_kwargs):
        shots[0] += 1

    def count_super(*_args, **_kwargs):
        shots[1] += 1

    def count_gadget(*_args, **_kwargs):
        shots[2] += 1

    actions = (count_attack, count_super, count_gadget)
    idx = 0
    clock = _Clock()
    # Realistic charge model: after a use the ability is gone for a while,
    # like a real recharge. "Ready 35% of frames" fired every 1.2 s and said
    # nothing about whether the bot uses the window when it opens.
    SUPER_RECHARGE = 22.0
    GADGET_RECHARGE = 40.0
    super_free_at = gadget_free_at = 0.0
    super_ready_since = gadget_ready_since = None
    super_wait = [0.0, 0]
    gadget_wait = [0.0, 0]
    # A plain JSONL log is as valid as a gzip one; the validator already
    # opens both, so the replay should not reject one of them.
    decoded_ok = 0
    with open_binary(path) as fh:
        for line_no, raw in enumerate(fh, 1):
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError as error:
                # errors="ignore" used to turn a damaged line into a valid
                # frame. One bad byte is named here and the rest still replays.
                malformed += 1
                if first_bad is None:
                    first_bad = ("line %d: the log is not UTF-8: %s"
                                 % (line_no, error.reason))
                continue
            decoded_ok += 1
            try:
                o = json.loads(line)
            except Exception:
                malformed += 1
                if first_bad is None:
                    first_bad = "line %d: %s" % (line_no, (line.strip() or "<blank>")[:120])
                continue
            if not isinstance(o, dict):
                malformed += 1
                if first_bad is None:
                    first_bad = "line %d: %s" % (line_no, line.strip()[:120])
                continue
            if o.get("state") == "result":
                # The result line is validated and read in the same pass as
                # the frames. A second read of the log is not needed.
                try:
                    validate_event(o, line_no)
                except MatchLogError as exc:
                    malformed += 1
                    if first_bad is None:
                        first_bad = str(exc)
                    continue
                found = read_result(o)
                if found is not None:
                    match_result = found
                continue
            if "det" not in o or o.get("state") != "match":
                continue
            try:
                validate_frame(o, line_no)
            except MatchLogError as exc:
                malformed += 1
                if first_bad is None:
                    first_bad = str(exc)
                continue
            raw_brawler = o.get("_brawler")
            if raw_brawler is not None and not isinstance(raw_brawler, str):
                malformed += 1
                if first_bad is None:
                    first_bad = "line %d: _brawler is not text" % line_no
                continue
            brawler = raw_brawler or brawler
            o["_brawler"] = brawler
            o["_brawler_info"] = info_by_brawler.get(brawler) or {}
            idx += 1
            abilities = (clock.t >= gadget_free_at, clock.t >= super_free_at)
            if abilities[1] and super_ready_since is None:
                super_ready_since = clock.t
            if abilities[0] and gadget_ready_since is None:
                gadget_ready_since = clock.t
            ranges, holds = readers_for(brawler)
            try:
                built = build_ctx(o, persistent, shots, abilities, validated=True,
                                  globals_ready=True, ranges=ranges, holds=holds,
                                  actions=actions)
            except (TypeError, ValueError, IndexError, KeyError) as exc:
                malformed += 1
                if first_bad is None:
                    first_bad = "line %d: %s" % (line_no, exc)
                continue
            if built is None:
                continue
            clock.t += 1.0 / 60.0
            built[0]["time"] = clock
            ctx, player_pos, ball, enemies, mates = built
            frames += 1
            g = ctx
            g["__builtins__"] = EMPTY_BUILTINS
            before_super, before_gadget = shots[1], shots[2]
            raised = False
            try:
                run_with_budget(code, g)
            except FrameBudgetExceeded as exc:
                raised = True
                exceptions += 1
                if len(errs) < 5:
                    errs.append("FrameBudgetExceeded: %s" % exc)
            except Exception as exc:
                raised = True
                exceptions += 1
                if len(errs) < 5:
                    errs.append("%s: %s" % (type(exc).__name__, exc))
            # A style can call use_super and then fail. The use still happened,
            # so its cooldown is charged before the failed frame is dropped;
            # this used to leave the ability free for the whole replay.
            if shots[1] != before_super:
                if super_ready_since is not None:
                    super_wait[0] += clock.t - super_ready_since
                    super_wait[1] += 1
                super_ready_since = None
                super_free_at = clock.t + SUPER_RECHARGE
            if shots[2] != before_gadget:
                if gadget_ready_since is not None:
                    gadget_wait[0] += clock.t - gadget_ready_since
                    gadget_wait[1] += 1
                gadget_ready_since = None
                gadget_free_at = clock.t + GADGET_RECHARGE
            if raised:
                continue
            mv = g.get("movement")
            # NaN and infinity pass an isinstance check but break every
            # comparison below, so the frame looked like a choice not to
            # chase. A value the engine cannot use is an invalid frame.
            if not (isinstance(mv, (tuple, list)) and len(mv) == 2
                    and all(isinstance(value, (int, float)) and not isinstance(value, bool)
                            and math.isfinite(value) for value in mv)):
                invalid += 1
                continue
            if abs(mv[0]) < 1.0 and abs(mv[1]) < 1.0:
                still += 1
                continue
            # Does it go for a free ball that is not within reach?
            if ball is None:
                continue
            gap = math.hypot(ball[0] - player_pos[0], ball[1] - player_pos[1]) / TILE
            if gap <= 1.2:
                reasons["carrying"] += 1
                continue
            others = list(enemies) + list(mates)
            near = False
            rival_closer = False
            for other in others:
                p = centre(other)
                d_other = math.hypot(p[0] - ball[0], p[1] - ball[1]) / TILE
                if d_other < 1.6:
                    near = True
                    break
                if other in enemies and d_other < gap:
                    rival_closer = True
            if near:
                # Someone else is on the ball: not our carry. Labelling this
                # "carrying" inflated the bucket and hid the frames that were
                # really undecided.
                reasons["near_ball"] += 1
                continue
            if gap <= 3.0:
                continue
            chased_total += 1
            deepest = (not mates) or all(centre(m)[1] <= player_pos[1] + 1.5 * TILE for m in mates)
            label = None
            if rival_closer:
                label = "rival_closer"
            elif enemies and min(math.hypot(centre(e)[0] - player_pos[0],
                                            centre(e)[1] - player_pos[1]) / TILE for e in enemies) <= 5.7:
                label = "enemy_pressure"
            elif deepest:
                label = "keeper"
            dx, dy = ball[0] - player_pos[0], ball[1] - player_pos[1]
            n1 = math.hypot(mv[0], mv[1])
            n2 = math.hypot(dx, dy)
            if n1 > 1 and n2 > 1:
                cos = (mv[0] * dx + mv[1] * dy) / (n1 * n2)
                if cos > 0.5:
                    chased += 1
                elif label is None:
                    reasons["other"] += 1
                    if len(samples) < 4:
                        samples.append({
                            "gap": round(gap),
                            "mv": (round(mv[0]), round(mv[1])),
                            "ball_dx": round(dx), "ball_dy": round(dy),
                            "enemies": len(enemies), "mates": len(mates),
                            "deepest": deepest, "still": abs(mv[0]) < 1 and abs(mv[1]) < 1,
                        })
                if label is not None:
                    reasons[label] += 1
    if frames == 0 and malformed and not decoded_ok:
        # The whole file is binary: that is a read failure, not a log with
        # damaged lines, and the caller reports it as one.
        raise MatchLogError("cannot read %s: the log is not UTF-8" % path)
    return {
        "brawler": brawler,
        "frames": frames,
        "still": still,
        "invalid": invalid,
        "exceptions": exceptions,
        "malformed": malformed,
        "first_bad": first_bad,
        "chased": chased,
        "chased_total": chased_total,
        "reasons": reasons,
        "samples": samples,
        "shots": shots[0],
        "supers": shots[1],
        "gadgets": shots[2],
        "super_wait": super_wait[0],
        "super_n": super_wait[1],
        "gadget_wait": gadget_wait[0],
        "gadget_n": gadget_wait[1],
        "errs": errs,
        "outcome": match_result["outcome"] if match_result else None,
        "score": match_result["score"] if match_result else None,
    }


def build_parser():
    parser = argparse.ArgumentParser(
        description="Replay Pyla match logs through the bundled playstyle and report its decisions.",
    )
    parser.add_argument(
        "count",
        nargs="?",
        type=int,
        default=6,
        help="Number of most recent logs to use (default: 6).",
    )
    parser.add_argument(
        "--list",
        dest="paths",
        metavar="PATH",
        help="Comma-separated log paths; keeps a before/after run on the same matches.",
    )
    parser.add_argument(
        "--validate",
        metavar="PATH",
        help="Check one match log and print its frame count.",
    )
    parser.add_argument(
        "--playstyles",
        metavar="PATH[,PATH]",
        help="Compare playstyle files on the same logs and print one summary row per style.",
    )
    parser.add_argument(
        "--playstyles-csv",
        metavar="PATH",
        help="Write the playstyle comparison to a CSV file. Use it with --playstyles.",
    )
    parser.add_argument(
        "--playstyles-chart",
        metavar="PATH",
        help="Write the worst-session chart to an HTML file. Use it with --playstyles.",
    )
    parser.add_argument(
        "--playstyles-json",
        metavar="PATH",
        help="Write the playstyle comparison as JSON. Use it with --playstyles.",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        metavar="N",
        help="Exit 1 when a style's worst session is below N (0-100). Use it with --playstyles.",
    )
    return parser


def main(argv):
    parser = build_parser()
    try:
        args = parser.parse_args(argv[1:])
    except SystemExit as exc:
        return int(exc.code or 0)
    if args.validate is not None:
        try:
            frames = parse_log(args.validate)
        except MatchLogError as error:
            print(str(error), file=sys.stderr)
            return 2
        print("log OK: %d match frames · %s" % (len(frames), brawler_summary(frames)))
        return 0
    if args.playstyles_csv and not args.playstyles:
        print("error: --playstyles-csv needs --playstyles", file=sys.stderr)
        return 2
    if args.playstyles_chart and not args.playstyles:
        print("error: --playstyles-chart needs --playstyles", file=sys.stderr)
        return 2
    if args.playstyles_json and not args.playstyles:
        print("error: --playstyles-json needs --playstyles", file=sys.stderr)
        return 2
    if args.min_score is not None:
        if not args.playstyles:
            print("error: --min-score needs --playstyles", file=sys.stderr)
            return 2
        if not 0.0 <= args.min_score <= 100.0:
            print("error: --min-score must be between 0 and 100", file=sys.stderr)
            return 2
    count = args.count
    # With --list the positional count selects nothing: the list is the whole
    # input. Rejecting 0 there blocked a valid run on an argument it ignores.
    if args.paths is None and count < 1:
        # parser.error() raises SystemExit, so a caller of main(argv) got an
        # exception instead of the exit code every other bad flag returns.
        print("error: count must be at least 1", file=sys.stderr)
        return 2
    try:
        with open(bundled_playstyle(), encoding="utf-8") as fh:
            fh.readline()
            body = fh.read()
        safe, why, line = check_source_detail(body, bundled_playstyle())
        if not safe:
            print("cannot read the bundled playstyle: unsafe at line %d: %s"
                  % (line + 1, why), file=sys.stderr)
            return 2
        code = compile_source(body, "<ball_hawk>")
    except (OSError, UnicodeDecodeError, SyntaxError) as error:
        print("cannot read the bundled playstyle: %s" % error, file=sys.stderr)
        return 2

    info_by_brawler = {}
    try:
        with open(roster_path(), encoding="utf-8") as fh:
            info_by_brawler = json.load(fh).get("kits") or {}
    except Exception:
        info_by_brawler = {}

    if args.paths is not None:
        # Fixed list, so a before/after comparison runs on the same matches.
        files = []
        seen_logs = set()
        for p in (part.strip() for part in args.paths.split(",")):
            if not p:
                continue
            # The same file can arrive spelled two ways (`a.gz` and `./a.gz`).
            # A literal match would replay it twice and double every count.
            key = os.path.normcase(os.path.realpath(p))
            if key in seen_logs:
                print("note: the same log is listed more than once; measured once: %s" % p,
                      file=sys.stderr)
                continue
            seen_logs.add(key)
            files.append(p)
        problems = False
        for p in files:
            if os.path.isdir(p):
                print(
                    "not a file: %s (pass the .jsonl.gz files inside the folder, not the folder)" % p,
                    file=sys.stderr,
                )
                problems = True
            elif not os.path.isfile(p):
                print("missing log: %s (check the path after --list)" % p, file=sys.stderr)
                problems = True
        if problems:
            return 2
        if not files:
            print("error: --list needs at least one comma-separated log path", file=sys.stderr)
            return 2
    else:
        files = sorted(glob.glob(os.path.join(LOG_DIR, "*.jsonl.gz")), key=os.path.getmtime)[-count:]
    if not files:
        print(
            "no match logs found in %s; set PYLA_MATCH_LOGS to the folder that contains *.jsonl.gz" % LOG_DIR,
            file=sys.stderr,
        )
        return 1

    if args.playstyles:
        log_labels = style_labels(files)
        unreadable_logs = []
        style_paths = [part.strip() for part in args.playstyles.split(",") if part.strip()]
        if not style_paths:
            print("error: --playstyles needs at least one .pyla path", file=sys.stderr)
            return 2
        seen_styles = {}
        for style_path in style_paths:
            key = os.path.normcase(os.path.realpath(style_path))
            if key in seen_styles:
                print("error: the same playstyle file is listed twice: %s" % style_path,
                      file=sys.stderr)
                return 2
            seen_styles[key] = style_path
        # An output path that names an input would destroy the log or the
        # style after the run read it. Refuse before any work starts.
        # The built-in ball_hawk.pyla is read on every run, whether or not it
        # was named on the command line. An output aimed at it would replace
        # the playstyle with an artifact after the run read it.
        builtin = bundled_playstyle()
        inputs = {os.path.normcase(os.path.realpath(path)): path
                  for path in files + style_paths + [builtin]}
        outputs = {}
        for flag, target in (("--playstyles-csv", args.playstyles_csv),
                             ("--playstyles-json", args.playstyles_json),
                             ("--playstyles-chart", args.playstyles_chart)):
            if not target:
                continue
            key = os.path.normcase(os.path.realpath(target))
            if key in inputs:
                print("error: %s cannot replace an input file: %s" % (flag, target),
                      file=sys.stderr)
                return 2
            # Two flags on one path write two artifacts in order and the second
            # silently wins; the first is gone before anyone reads it.
            if key in outputs:
                print("error: %s and %s write the same file: %s" % (
                    outputs[key], flag, target), file=sys.stderr)
                return 2
            outputs[key] = flag
        styles = []
        for label, style_path in zip(style_labels(style_paths), style_paths, strict=False):
            try:
                with open(style_path, encoding="utf-8") as fh:
                    fh.readline()
                    body = fh.read()
                safe, why, line = check_source_detail(body, style_path)
                if not safe:
                    print("cannot read %s: unsafe at line %d: %s"
                          % (style_path, line + 1, why), file=sys.stderr)
                    return 2
                styles.append((label, compile_source(body, style_path)))
            except (OSError, UnicodeDecodeError, SyntaxError) as error:
                print("cannot read %s: %s" % (style_path, error), file=sys.stderr)
                return 2
        failed = False
        rows = []
        trends = []
        scores_by_style = []
        records = []
        for label, style_code in styles:
            sums = {"frames": 0, "still": 0, "exceptions": 0, "invalid": 0, "chased": 0, "chased_total": 0, "malformed": 0}
            sessions = []
            first_bad = None
            for index, path in enumerate(files):
                try:
                    result = replay(path, style_code, info_by_brawler)
                except (OSError, EOFError, UnicodeDecodeError,
                        gzip.BadGzipFile) as error:
                    print("cannot read %s: %s" % (path, error), file=sys.stderr)
                    failed = True
                    if log_labels[index] not in unreadable_logs:
                        unreadable_logs.append(log_labels[index])
                    # One score per log: skipping the unreadable file shifted
                    # every later score onto the wrong log name.
                    sessions.append({key: 0 for key in sums})
                    continue
                for key in sums:
                    sums[key] += result[key]
                if first_bad is None and result.get("first_bad"):
                    first_bad = result["first_bad"]
                sessions.append(result)
                if result["frames"] == 0:
                    failed = True
                if result["invalid"]:
                    print("warning: %d frame(s) in %s returned no numeric movement pair" % (
                        result["invalid"], os.path.basename(path)), file=sys.stderr)
                    failed = True
            chase = ("%.0f%%" % (100.0 * sums["chased"] / sums["chased_total"])
                     if sums["chased_total"] else "-")
            still_pct = round(100.0 * sums["still"] / max(1, sums["frames"]))
            worst = minimum_score(sessions)
            rows.append((label, sums["frames"], still_pct,
                         sums["exceptions"], sums["invalid"], chase,
                         "" if worst is None else worst))
            # The single-log path already warns about a line the replay could
            # not read. The comparison dropped that count, so a half-broken
            # log produced a clean summary with no sign of the damage.
            if sums["malformed"]:
                print("warning: %d malformed line(s) in %s; first at %s"
                      % (sums["malformed"], label, first_bad), file=sys.stderr)
            trend = session_trend(sessions)
            trends.append((label, trend, session_trend_reason(sessions)))
            scores_by_style.append([playstyle_score(item) for item in sessions])
            records.append(session_record(sessions))
        best = set(best_playstyle_indexes([row[6] if row[6] != "" else None for row in rows]))
        rows = [row + ("yes" if index in best else "",)
                for index, row in enumerate(rows)]
        print("PLAYSTYLE MATCH SUMMARY")
        labels = log_labels
        names = ", ".join(labels[:3])
        print("logs        %d file(s): %s%s" % (
            len(files), names, " ..." if len(files) > 3 else ""))
        print("%-28s %7s %7s %6s %6s %9s %8s %4s" % (
            "playstyle", "frames", "still", "exc", "invalid", "free ball", "min", "best"))
        for index, row in enumerate(rows):
            print("%-28s %7d %6d%% %6d %6d %9s %8s %4s" % (
                row[0][:28], row[1], row[2], row[3], row[4], row[5],
                "-" if row[6] == "" else "%.0f%%" % row[6],
                "yes" if index in best else ""))
        print("best: highest worst-session score on the same logs; ties share the mark")
        if any(record is not None for record in records):
            print("MATCH RECORD (from the result line in each log)")
            print("%-28s %3s %3s %3s %12s" % (
                "playstyle", "W", "L", "D", "goals"))
            for index, row in enumerate(rows):
                record = records[index]
                if record is None:
                    print("%-28s %3s %3s %3s %12s" % (
                        row[0], "-", "-", "-", "no result"))
                    continue
                goals = "-"
                if record["goal_diff"] is not None:
                    goals = "%d-%d (%+d)" % (
                        record["goals_for"], record["goals_against"],
                        record["goal_diff"])
                print("%-28s %3d %3d %3d %12s" % (
                    row[0], record["wins"], record["losses"],
                    record["draws"], goals))
        for label, trend, reason in trends:
            if trend is None:
                print("%-28s no trend: %s" % (label[:28], reason))
        if any(trend is not None for _label, trend, _reason in trends):
            print("SESSION TREND (older half -> newer half)")
            for label, trend, _reason in trends:
                if trend is None:
                    continue
                print("%-28s %6.1f%% -> %6.1f%%  %+.1f  %s" % (
                    label[:28], trend["older"], trend["newer"], trend["delta"], trend["metric"]))
        below_minimum = []
        if args.min_score is not None:
            short = []
            for row in rows:
                score = row[6]
                if score == "" or score < args.min_score:
                    short.append((row[0][:28], score))
                    below_minimum.append({
                        "playstyle": row[0],
                        "worst_session": None if score == "" else score,
                    })
            for label, score in short:
                shown = "no scored session" if score == "" else "%.0f%%" % score
                print("below minimum %g%%: %s %s" % (args.min_score, label, shown))
            if short:
                failed = True
            else:
                print("minimum: every scored style meets %g%%" % args.min_score)
        if args.playstyles_csv:
            try:
                write_text(args.playstyles_csv, playstyle_csv(rows, records))
            except OSError as error:
                print("cannot write %s: %s" % (args.playstyles_csv, error), file=sys.stderr)
                return 2
            print("csv: %s" % args.playstyles_csv)
        if args.playstyles_json:
            try:
                write_text(args.playstyles_json,
                           json.dumps(playstyle_json(rows, len(files), scores_by_style,
                                                     passed=not failed,
                                                     min_score=args.min_score,
                                                     below_minimum=below_minimum,
                                                     log_files=labels,
                                                     unreadable_logs=unreadable_logs,
                                                     trends=[trend for _label, trend, _reason in trends]),
                                      indent=2) + "\n")
            except OSError as error:
                print("cannot write %s: %s" % (args.playstyles_json, error), file=sys.stderr)
                return 2
            print("json: %s" % args.playstyles_json)
        if args.playstyles_chart:
            chart_rows = [(row[0], row[6] if row[6] != "" else None, row[7] == "yes",
                           scores_by_style[index], records[index])
                          for index, row in enumerate(rows)]
            try:
                playstyle_chart.write(args.playstyles_chart, chart_rows)
            except OSError as error:
                print("cannot write %s: %s" % (args.playstyles_chart, error), file=sys.stderr)
                return 2
            print("chart: %s" % args.playstyles_chart)
        print("RESULT: %s" % ("FAIL" if failed else "PASS"))
        return 1 if failed else 0

    print("BALL HAWK / log replay")
    print("logs        %d" % len(files))
    print("-" * 72)
    print("%-34s %7s %7s %6s %8s %10s" % ("log", "frames", "still", "exc", "invalid", "free ball"))
    total = {"frames": 0, "still": 0, "invalid": 0, "exceptions": 0, "chased": 0, "chased_total": 0,
             "shots": 0, "supers": 0, "gadgets": 0, "super_wait": 0.0, "super_n": 0,
             "gadget_wait": 0.0, "gadget_n": 0}
    total_reasons = {}
    all_errs = []
    last = None
    failed = False
    for path in files:
        try:
            r = replay(path, code, info_by_brawler)
        except (OSError, EOFError, UnicodeDecodeError, MatchLogError,
                gzip.BadGzipFile) as exc:
            print("cannot read %s: %s (not a valid gzip JSONL log)" % (path, exc), file=sys.stderr)
            failed = True
            continue
        last = r
        for k in total:
            total[k] += r[k]
        for k, v in r["reasons"].items():
            total_reasons[k] = total_reasons.get(k, 0) + v
        all_errs.extend(r["errs"])
        if r["frames"] == 0:
            detail = r["first_bad"] or "no match-state lines"
            print("no match frames in %s (%s); the log has no match-state lines" % (path, detail), file=sys.stderr)
            failed = True
        if r["malformed"]:
            print("warning: %d malformed line(s) in %s; first at %s" % (
                r["malformed"], path, r["first_bad"]), file=sys.stderr)
        if r["invalid"]:
            print("warning: %d frame(s) in %s returned no numeric movement pair" % (
                r["invalid"], path), file=sys.stderr)
            failed = True
        chase = "%.0f%%" % (100.0 * r["chased"] / r["chased_total"]) if r["chased_total"] else "-"
        print("%-34s %7d %6d%% %6d %8d %10s" % (
            os.path.basename(path)[:34], r["frames"],
            round(100.0 * r["still"] / max(1, r["frames"])), r["exceptions"],
            r["invalid"], chase))

    print("-" * 72)
    chased = ("%d%% (%d cases)" % (round(100.0 * total["chased"] / total["chased_total"]), total["chased_total"])
              if total["chased_total"] else "- (0 cases)")
    print("total       %d frames" % total["frames"])
    print("still       %d%%" % round(100.0 * total["still"] / max(1, total["frames"])))
    print("exceptions  %d" % total["exceptions"])
    print("invalid     %d" % total["invalid"])
    print("free ball   %s" % chased)
    super_wait = "%d s" % round(total["super_wait"] / total["super_n"]) if total["super_n"] else "-"
    gadget_wait = "%d s" % round(total["gadget_wait"] / total["gadget_n"]) if total["gadget_n"] else "-"
    print("attacks     %d | supers %d (mean wait %s) | gadgets %d (%s)" % (
        total["shots"], total["supers"], super_wait, total["gadgets"], gadget_wait))
    print("-" * 72)
    print("with a free ball farther than 3 tiles, what it was doing:")
    reasons = [(k, n) for k, n in total_reasons.items() if n]
    if reasons:
        peak = max(n for _, n in reasons)
        for k, n in sorted(reasons, key=lambda item: -item[1]):
            width = max(1, round(28.0 * n / peak))
            print("  %-16s %5d  %s" % (k, n, "#" * width))
    else:
        print("  no free-ball samples")
    for r in (last["samples"] if last else []):
        print("  other sample:", r)
    for e in all_errs[:5]:
        print("  error:", e)
    print("RESULT: %s" % ("FAIL" if failed else "PASS"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
