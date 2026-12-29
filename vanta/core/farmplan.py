"""Farm plan: a short queue of brawlers with a target for each one.

PylaAI and borabrawl let a player list brawlers with a trophy goal and
switch to the next one when a target is reached. VANTA's full auto already
rotates a list of brawlers; this adds the target: a brawler whose known
grid trophies reached its target is skipped, and the plan is saved in the
settings file as `farm_plan`.

A row may also be a win-streak target: PylaAI's win-streak mode keeps one
brawler until it wins that many matches in a row. A streak row carries
`"kind": "streak"` and is written `bull=w3` in plan text. A row may also
be a wins target (`"kind": "wins"`, `carl=wins10`) or a matches target
(`"kind": "matches"`, `shelly=matches25`), like the farm plans in Alyp and
PylaAI. Trophy rows keep the old shape so older plans and files still
read the same. `ladder_plan` builds a plan that raises every known
brawler one target at a time, like brawlfarm's ladder mode.
"""
from __future__ import annotations

import re

from .brawlers import resolve

TARGETS = (0, 100, 250, 500, 750, 1000)
DEFAULT_TARGET = 0
STREAKS = (0, 2, 3, 5, 10)
DEFAULT_STREAK = 0
WINS = (0, 5, 10, 25, 50)
DEFAULT_WINS = 0
MATCHES = (0, 10, 25, 50, 100)
DEFAULT_MATCHES = 0
MAX_PLAN = 12
# "Push all" queues every known brawler under this count, lowest first.
PUSH_TARGET = 1000
# Ladder raises the whole roster one target at a time, like brawlfarm's
# ladder mode: each brawler gets the next target above its trophies.
LADDER_CAP = PUSH_TARGET


def normalise_target(value):
    """Return a supported trophy target, or off. Never raise."""
    try:
        target = int(value)
    except (TypeError, ValueError):
        return DEFAULT_TARGET
    return target if target in TARGETS else DEFAULT_TARGET


def next_target(value):
    """The next target in the one-button cycle: off, 100, 250, 500, 750, 1000, off."""
    target = normalise_target(value)
    index = TARGETS.index(target)
    return TARGETS[(index + 1) % len(TARGETS)]


def normalise_streak(value):
    """Return a supported win-streak target, or off. Never raise."""
    try:
        target = int(value)
    except (TypeError, ValueError):
        return DEFAULT_STREAK
    return target if target in STREAKS else DEFAULT_STREAK


def next_streak(value):
    """The next streak in the one-button cycle: off, 2, 3, 5, 10, off."""
    target = normalise_streak(value)
    index = STREAKS.index(target)
    return STREAKS[(index + 1) % len(STREAKS)]


def normalise_wins(value):
    """Return a supported wins target, or off. Never raise."""
    try:
        target = int(value)
    except (TypeError, ValueError):
        return DEFAULT_WINS
    return target if target in WINS else DEFAULT_WINS


def next_wins(value):
    """The next wins target in the one-button cycle: off, 5, 10, 25, 50, off."""
    target = normalise_wins(value)
    index = WINS.index(target)
    return WINS[(index + 1) % len(WINS)]


def normalise_matches(value):
    """Return a supported matches target, or off. Never raise."""
    try:
        target = int(value)
    except (TypeError, ValueError):
        return DEFAULT_MATCHES
    return target if target in MATCHES else DEFAULT_MATCHES


def next_matches(value):
    """The next matches target in the one-button cycle: off, 10, 25, 50, 100, off."""
    target = normalise_matches(value)
    index = MATCHES.index(target)
    return MATCHES[(index + 1) % len(MATCHES)]


def normalise_plan(value):
    """A clean list of {"brawler": id, "target": n} rows, in order.

    A row with `"kind": "streak"`, `"wins"` or `"matches"` keeps its kind;
    every other row is a trophy target. Unknown shapes, repeated brawlers
    and off targets are dropped. The list keeps at most MAX_PLAN rows.
    """
    plan = []
    seen = set()
    if not isinstance(value, (list, tuple)):
        return plan
    for row in value:
        if not isinstance(row, dict):
            continue
        name = str(row.get("brawler") or "").strip().lower()
        kind = str(row.get("kind") or "").strip().lower()
        if kind == "streak":
            target = normalise_streak(row.get("target", 0))
        elif kind == "wins":
            target = normalise_wins(row.get("target", 0))
        elif kind == "matches":
            target = normalise_matches(row.get("target", 0))
        else:
            kind = ""
            target = normalise_target(row.get("target", 0))
        if not name or not target or name in seen:
            continue
        seen.add(name)
        clean = {"brawler": name, "target": target}
        if kind:
            clean["kind"] = kind
        plan.append(clean)
        if len(plan) >= MAX_PLAN:
            break
    return plan


def plan_names(plan):
    """The brawler ids of a plan, in order."""
    return [row["brawler"] for row in normalise_plan(plan)]


def plan_target(plan, brawler):
    """The target for one brawler, or zero when it is not in the plan."""
    name = str(brawler or "").strip().lower()
    for row in normalise_plan(plan):
        if row["brawler"] == name:
            return row["target"]
    return 0


def _set_kind(plan, brawler, target, kind):
    name = str(brawler or "").strip().lower()
    rows = []
    placed = False
    for row in normalise_plan(plan):
        if row["brawler"] != name:
            rows.append(row)
        elif target:
            clean = {"brawler": name, "target": target}
            if kind:
                clean["kind"] = kind
            rows.append(clean)
            placed = True
    if name and target and not placed:
        clean = {"brawler": name, "target": target}
        if kind:
            clean["kind"] = kind
        rows.append(clean)
    return normalise_plan(rows)


def set_target(plan, brawler, target):
    """A new plan with `brawler` at `target`; zero removes it.

    A brawler already in the plan keeps its place; a new one goes last.
    """
    return _set_kind(plan, brawler, normalise_target(target), "")


def _next_for(plan, brawler, kind, next_fn):
    current = (plan_target(plan, brawler)
               if plan_kind(plan, brawler) == kind else 0)
    return next_fn(current)


def next_target_for(plan, brawler):
    """The target the plan button shows next for one brawler."""
    return _next_for(plan, brawler, "trophies", next_target)


def plan_kind(plan, brawler):
    """`streak`, `wins`, `matches` or `trophies` for a plan row, else empty."""
    name = str(brawler or "").strip().lower()
    for row in normalise_plan(plan):
        if row["brawler"] == name:
            return row.get("kind") or "trophies"
    return ""


def set_streak(plan, brawler, streak):
    """A new plan with `brawler` at a win-streak target; zero removes it.

    A brawler already in the plan keeps its place; a new one goes last.
    """
    return _set_kind(plan, brawler, normalise_streak(streak), "streak")


def next_streak_for(plan, brawler):
    """The streak target the button shows next for one brawler."""
    return _next_for(plan, brawler, "streak", next_streak)


def set_wins(plan, brawler, wins):
    """A new plan with `brawler` at a wins target; zero removes it.

    A brawler already in the plan keeps its place; a new one goes last.
    """
    return _set_kind(plan, brawler, normalise_wins(wins), "wins")


def next_wins_for(plan, brawler):
    """The wins target the button shows next for one brawler."""
    return _next_for(plan, brawler, "wins", next_wins)


def set_matches(plan, brawler, matches):
    """A new plan with `brawler` at a matches target; zero removes it.

    A brawler already in the plan keeps its place; a new one goes last.
    """
    return _set_kind(plan, brawler, normalise_matches(matches), "matches")


def next_matches_for(plan, brawler):
    """The matches target the button shows next for one brawler."""
    return _next_for(plan, brawler, "matches", next_matches)


def plan_row_text(row, name=None):
    """One plan row as short text: "bull 500", "piper w3", "carl wins 10"."""
    if not isinstance(row, dict):
        return ""
    who = row.get("brawler") if name is None else name
    who = str(who or "").strip()
    kind = str(row.get("kind") or "").strip().lower()
    target = row.get("target", 0)
    if kind == "streak":
        return "%s w%s" % (who, target)
    if kind == "wins":
        return "%s wins %s" % (who, target)
    if kind == "matches":
        return "%s matches %s" % (who, target)
    return "%s %s" % (who, target)


def target_arg(row):
    """One plan row as a --brawler-targets item: "bull=500", "piper=w3"."""
    if not isinstance(row, dict):
        return ""
    name = str(row.get("brawler") or "").strip().lower()
    kind = str(row.get("kind") or "").strip().lower()
    target = row.get("target", 0)
    if kind == "streak":
        return "%s=w%s" % (name, target)
    if kind == "wins":
        return "%s=wins%s" % (name, target)
    if kind == "matches":
        return "%s=matches%s" % (name, target)
    return "%s=%s" % (name, target)


def plan_summary(plan):
    """A short line for the Brawlers page: "bull 500 · piper w3"."""
    rows = normalise_plan(plan)
    if not rows:
        return ""
    return "  \u00b7  ".join(plan_row_text(row) for row in rows)


def _known_counts(values):
    known = {}
    if isinstance(values, dict):
        for name, value in values.items():
            try:
                known[str(name).strip().lower()] = int(value)
            except (TypeError, ValueError):
                continue
    return known


def _row_have(row, known, runs, won, played):
    kind = row.get("kind") or "trophies"
    if kind == "streak":
        return runs.get(row["brawler"])
    if kind == "wins":
        return won.get(row["brawler"])
    if kind == "matches":
        return played.get(row["brawler"])
    return known.get(row["brawler"])


def reached(plan, trophies, streaks=None, wins=None, matches=None):
    """True when every brawler in the plan reached its target.

    `trophies` maps brawler id to its known trophy count; `streaks`, `wins`
    and `matches` map brawler id to its current count for those rows. A
    brawler with no known count is not reached yet, so the plan never ends
    on a guess.
    """
    rows = normalise_plan(plan)
    if not rows:
        return False
    known = _known_counts(trophies)
    runs = _known_counts(streaks)
    won = _known_counts(wins)
    played = _known_counts(matches)
    for row in rows:
        have = _row_have(row, known, runs, won, played)
        if have is None or have < row["target"]:
            return False
    return True


def next_brawler(plan, trophies, fallback=(), streaks=None, wins=None,
                 matches=None):
    """The first brawler in the plan still under its target, or None.

    `fallback` names (the picked brawler) are used when the plan is empty
    or every brawler in it reached its target.
    """
    rows = normalise_plan(plan)
    known = _known_counts(trophies)
    runs = _known_counts(streaks)
    won = _known_counts(wins)
    played = _known_counts(matches)
    for row in rows:
        have = _row_have(row, known, runs, won, played)
        if have is None or have < row["target"]:
            return row["brawler"]
    for name in fallback or ():
        clean = str(name or "").strip().lower()
        if clean:
            return clean
    return None


def plan_progress(plan, trophies, streaks=None, wins=None, matches=None):
    """How many plan rows reached their target and which brawler is next.

    Returns `{"done": n, "total": m, "next": id or None}`. A brawler with
    no known count is not done yet, so the next one is never guessed; the
    next brawler is the same one `next_brawler` picks.
    """
    rows = normalise_plan(plan)
    known = _known_counts(trophies)
    runs = _known_counts(streaks)
    won = _known_counts(wins)
    played = _known_counts(matches)
    done = 0
    next_name = None
    for row in rows:
        have = _row_have(row, known, runs, won, played)
        if have is not None and have >= row["target"]:
            done += 1
        elif next_name is None:
            next_name = row["brawler"]
    return {"done": done, "total": len(rows), "next": next_name}


def plan_needs_trophies(plan):
    """True when at least one plan row is a trophy target."""
    return any((row.get("kind") or "trophies") == "trophies"
               for row in normalise_plan(plan))


def plan_needs_ledger(plan):
    """True when a plan row reads wins, matches or a win streak."""
    return any((row.get("kind") or "trophies") != "trophies"
               for row in normalise_plan(plan))


def plan_counts(plan, rows):
    """Current win runs, wins and decided matches for every plan brawler.

    `rows` are the farm ledger rows, oldest first. Every plan brawler gets
    a number, so a brawler with no ledger match reads 0, never a gap. The
    same rules full auto uses apply here: a draw counts as a match, a loss
    resets the win run and an unknown result is skipped.
    """
    from .streaks import brawler_totals, current_win_streak

    streaks = {}
    wins = {}
    matches = {}
    for name in plan_names(plan):
        streaks[name] = current_win_streak(rows, name)
        totals = brawler_totals(rows, name)
        wins[name] = totals["wins"]
        matches[name] = totals["matches"]
    return {"streaks": streaks, "wins": wins, "matches": matches}


def plan_row_progress(plan, trophies, streaks=None, wins=None, matches=None):
    """One row per plan brawler with what it has and whether it is done.

    A row without a known count has `have: None` and `done: False`; a
    wins, matches or streak row without a ledger match has `have: 0`.
    """
    known = _known_counts(trophies)
    runs = _known_counts(streaks)
    won = _known_counts(wins)
    played = _known_counts(matches)
    rows = []
    for row in normalise_plan(plan):
        have = _row_have(row, known, runs, won, played)
        rows.append({
            "brawler": row["brawler"],
            "kind": row.get("kind") or "trophies",
            "target": row["target"],
            "have": have,
            "done": have is not None and have >= row["target"],
        })
    return rows


def sort_plan(plan, by="target"):
    """A new plan sorted by target (lowest first) or by brawler name."""
    rows = normalise_plan(plan)
    key = str(by or "target").strip().lower()
    if key == "name":
        return sorted(rows, key=lambda row: row["brawler"])
    if key == "target":
        return sorted(rows, key=lambda row: (row["target"], row["brawler"]))
    raise ValueError("unknown sort: %s (choose target or name)" % by)


def push_all_plan(trophies, target=PUSH_TARGET, limit=MAX_PLAN):
    """A plan for every known brawler under `target`, lowest trophies first.

    `trophies` maps a brawler id to its known trophy count. Returns
    `(plan, skipped)`: the rows to queue and how many known brawlers under
    the target did not fit. A name that is not a brawler is dropped, and a
    brawler with no known count is never guessed.
    """
    target = normalise_target(target) or PUSH_TARGET
    known = {}
    if isinstance(trophies, dict):
        for name, value in trophies.items():
            unit = resolve(str(name or ""))
            if unit is None or isinstance(value, bool):
                continue
            try:
                count = int(value)
            except (TypeError, ValueError):
                continue
            if count < 0:
                continue
            known[unit.id] = count
    under = sorted((count, name) for name, count in known.items()
                   if count < target)
    try:
        room = max(0, int(limit))
    except (TypeError, ValueError):
        room = MAX_PLAN
    rows = [{"brawler": name, "target": target}
            for _count, name in under[:room]]
    return rows, max(0, len(under) - len(rows))


def ladder_target(trophies, cap=LADDER_CAP):
    """The next plan target above a trophy count, never above the cap.

    0 -> 100, 100 -> 250, 250 -> 500, 500 -> 750, 750 -> 1000. A count
    between two targets takes the next one above it (300 -> 500), and a
    count at or above the cap stays on the cap.
    """
    try:
        count = max(0, int(trophies))
    except (TypeError, ValueError):
        count = 0
    cap = normalise_target(cap) or LADDER_CAP
    for value in TARGETS[1:]:
        if value > cap:
            break
        if count < value:
            return value
    return cap


def ladder_plan(trophies, cap=LADDER_CAP, limit=MAX_PLAN):
    """A plan that raises every known brawler one target at a time.

    Each known brawler under the cap gets the next plan target above its
    trophies (0 -> 100, 250 -> 500, 750 -> 1000), lowest trophies first, up
    to `limit` rows. Returns `(plan, skipped)`: the rows to queue and how
    many known brawlers under the cap did not fit. A name that is not a
    brawler is dropped, and a brawler with no known count is never guessed.
    """
    cap = normalise_target(cap) or LADDER_CAP
    known = {}
    if isinstance(trophies, dict):
        for name, value in trophies.items():
            unit = resolve(str(name or ""))
            if unit is None or isinstance(value, bool):
                continue
            try:
                count = int(value)
            except (TypeError, ValueError):
                continue
            if count < 0:
                continue
            known[unit.id] = count
    under = sorted((count, name) for name, count in known.items()
                   if count < cap)
    try:
        room = max(0, int(limit))
    except (TypeError, ValueError):
        room = MAX_PLAN
    rows = [{"brawler": name, "target": ladder_target(count, cap)}
            for count, name in under[:room]]
    return rows, max(0, len(under) - len(rows))


def plan_text(plan):
    """The plan as one plain line: "bull=500, piper=w3"."""
    return ", ".join(target_arg(row) for row in normalise_plan(plan))


def parse_plan_text(text):
    """Read "bull=500, piper=w3, carl=wins10" into a clean plan.

    A name may be an id or a display name ("8-Bit"). Rows separate with a
    comma, semicolon or newline; a row uses "=", ":" or one space before its
    target. A target with a leading "w" is a win-streak target ("w3"); a
    target with a leading "wins" or "matches" is a wins or matches target
    ("wins10", "matches25"). An unknown name, an unsupported target or a
    full queue is an error, never a silent drop.
    """
    if not isinstance(text, str):
        raise ValueError("plan text must be text")
    rows = []
    index = {}
    for raw in re.split(r"[,;\n]+", text):
        part = raw.strip()
        if not part:
            continue
        name, sep, value = part.partition("=")
        if not sep:
            name, sep, value = part.partition(":")
        if not sep:
            pieces = part.rsplit(None, 1)
            if len(pieces) != 2:
                raise ValueError("bad plan row: %s" % part)
            name, value = pieces
        unit = resolve(name)
        if unit is None:
            raise ValueError("unknown brawler: %s" % name.strip())
        raw_value = value.strip()
        low = raw_value.lower()
        kind = ""
        if low.startswith("wins"):
            try:
                target = int(raw_value[4:])
            except ValueError:
                target = 0
            if target not in WINS or target == DEFAULT_WINS:
                raise ValueError("bad wins: %s (choose %s)" % (
                    part, ", ".join(str(value) for value in WINS[1:])))
            kind = "wins"
        elif low.startswith("matches"):
            try:
                target = int(raw_value[7:])
            except ValueError:
                target = 0
            if target not in MATCHES or target == DEFAULT_MATCHES:
                raise ValueError("bad matches: %s (choose %s)" % (
                    part, ", ".join(str(value) for value in MATCHES[1:])))
            kind = "matches"
        elif low[:1] == "w":
            try:
                target = int(raw_value[1:])
            except ValueError:
                raise ValueError("bad streak: %s" % part) from None
            if target not in STREAKS or target == DEFAULT_STREAK:
                raise ValueError("bad streak: %s (choose %s)" % (
                    part, ", ".join("w%d" % value for value in STREAKS[1:])))
            kind = "streak"
        else:
            try:
                target = int(raw_value)
            except ValueError:
                raise ValueError("bad target: %s" % part) from None
            if target not in TARGETS or target == DEFAULT_TARGET:
                raise ValueError("bad target: %s (choose %s)" % (
                    part, ", ".join(str(value) for value in TARGETS[1:])))
        if unit.id in index:
            row = rows[index[unit.id]]
            row["target"] = target
            if kind:
                row["kind"] = kind
            else:
                row.pop("kind", None)
            continue
        if len(rows) >= MAX_PLAN:
            raise ValueError("plan is full: %d brawlers" % MAX_PLAN)
        index[unit.id] = len(rows)
        row = {"brawler": unit.id, "target": target}
        if kind:
            row["kind"] = kind
        rows.append(row)
    return rows
