"""Farm plan: a short queue of brawlers with a target for each one.

PylaAI and borabrawl let a player list brawlers with a trophy goal and
switch to the next one when a target is reached. VANTA's full auto already
rotates a list of brawlers; this adds the target: a brawler whose known
grid trophies reached its target is skipped, and the plan is saved in the
settings file as `farm_plan`.

A row may also be a win-streak target: PylaAI's win-streak mode keeps one
brawler until it wins that many matches in a row. A streak row carries
`"kind": "streak"` and is written `bull=w3` in plan text. Trophy rows keep
the old shape so older plans and files still read the same.
"""
from __future__ import annotations

import re

from .brawlers import resolve

TARGETS = (0, 100, 250, 500, 750, 1000)
DEFAULT_TARGET = 0
STREAKS = (0, 2, 3, 5, 10)
DEFAULT_STREAK = 0
MAX_PLAN = 12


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


def normalise_plan(value):
    """A clean list of {"brawler": id, "target": n} rows, in order.

    A row with `"kind": "streak"` is a win-streak target and keeps its
    kind; every other row is a trophy target. Unknown shapes, repeated
    brawlers and off targets are dropped. The list keeps at most MAX_PLAN
    rows.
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
            if not name or not target or name in seen:
                continue
            seen.add(name)
            plan.append({"brawler": name, "target": target, "kind": "streak"})
        else:
            target = normalise_target(row.get("target", 0))
            if not name or not target or name in seen:
                continue
            seen.add(name)
            plan.append({"brawler": name, "target": target})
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


def set_target(plan, brawler, target):
    """A new plan with `brawler` at `target`; zero removes it.

    A brawler already in the plan keeps its place; a new one goes last.
    """
    name = str(brawler or "").strip().lower()
    target = normalise_target(target)
    rows = []
    placed = False
    for row in normalise_plan(plan):
        if row["brawler"] != name:
            rows.append(row)
        elif target:
            rows.append({"brawler": name, "target": target})
            placed = True
    if name and target and not placed:
        rows.append({"brawler": name, "target": target})
    return normalise_plan(rows)


def next_target_for(plan, brawler):
    """The target the plan button shows next for one brawler."""
    return next_target(plan_target(plan, brawler))


def plan_kind(plan, brawler):
    """`streak` for a win-streak target, `trophies` for a trophy target."""
    name = str(brawler or "").strip().lower()
    for row in normalise_plan(plan):
        if row["brawler"] == name:
            return "streak" if row.get("kind") == "streak" else "trophies"
    return ""


def set_streak(plan, brawler, streak):
    """A new plan with `brawler` at a win-streak target; zero removes it.

    A brawler already in the plan keeps its place; a new one goes last.
    """
    name = str(brawler or "").strip().lower()
    streak = normalise_streak(streak)
    rows = []
    placed = False
    for row in normalise_plan(plan):
        if row["brawler"] != name:
            rows.append(row)
        elif streak:
            rows.append({"brawler": name, "target": streak, "kind": "streak"})
            placed = True
    if name and streak and not placed:
        rows.append({"brawler": name, "target": streak, "kind": "streak"})
    return normalise_plan(rows)


def next_streak_for(plan, brawler):
    """The streak target the button shows next for one brawler."""
    kind = plan_kind(plan, brawler)
    current = plan_target(plan, brawler) if kind == "streak" else 0
    return next_streak(current)


def plan_summary(plan):
    """A short line for the Brawlers page: "bull 500 · piper w3"."""
    rows = normalise_plan(plan)
    if not rows:
        return ""
    return "  \u00b7  ".join(
        "%s w%d" % (row["brawler"], row["target"])
        if row.get("kind") == "streak" else
        "%s %d" % (row["brawler"], row["target"])
        for row in rows)


def _known_trophies(trophies):
    known = {}
    if isinstance(trophies, dict):
        for name, value in trophies.items():
            try:
                known[str(name).strip().lower()] = int(value)
            except (TypeError, ValueError):
                continue
    return known


def reached(plan, trophies, streaks=None):
    """True when every brawler in the plan reached its target.

    `trophies` maps brawler id to its known trophy count; `streaks` maps
    brawler id to its current win streak for streak rows. A brawler with
    no known count is not reached yet, so the plan never ends on a guess.
    """
    rows = normalise_plan(plan)
    if not rows:
        return False
    known = _known_trophies(trophies)
    runs = _known_trophies(streaks)
    for row in rows:
        if row.get("kind") == "streak":
            have = runs.get(row["brawler"])
            if have is None or have < row["target"]:
                return False
            continue
        if row["brawler"] not in known:
            return False
        if known[row["brawler"]] < row["target"]:
            return False
    return True


def next_brawler(plan, trophies, fallback=(), streaks=None):
    """The first brawler in the plan still under its target, or None.

    `fallback` names (the picked brawler) are used when the plan is empty
    or every brawler in it reached its target.
    """
    rows = normalise_plan(plan)
    known = _known_trophies(trophies)
    runs = _known_trophies(streaks)
    for row in rows:
        if row.get("kind") == "streak":
            have = runs.get(row["brawler"])
            if have is None or have < row["target"]:
                return row["brawler"]
            continue
        have = known.get(row["brawler"])
        if have is None or have < row["target"]:
            return row["brawler"]
    for name in fallback or ():
        clean = str(name or "").strip().lower()
        if clean:
            return clean
    return None


def sort_plan(plan, by="target"):
    """A new plan sorted by target (lowest first) or by brawler name."""
    rows = normalise_plan(plan)
    key = str(by or "target").strip().lower()
    if key == "name":
        return sorted(rows, key=lambda row: row["brawler"])
    if key == "target":
        return sorted(rows, key=lambda row: (row["target"], row["brawler"]))
    raise ValueError("unknown sort: %s (choose target or name)" % by)


def plan_text(plan):
    """The plan as one plain line: "bull=500, piper=w3"."""
    rows = normalise_plan(plan)
    return ", ".join(
        "%s=w%d" % (row["brawler"], row["target"])
        if row.get("kind") == "streak" else
        "%s=%d" % (row["brawler"], row["target"])
        for row in rows)


def parse_plan_text(text):
    """Read "bull=500, piper=w3" into a clean plan, or raise ValueError.

    A name may be an id or a display name ("8-Bit"). Rows separate with a
    comma, semicolon or newline; a row uses "=", ":" or one space before its
    target. A target with a leading "w" is a win-streak target ("w3").
    An unknown name, an unsupported target or a full queue is an error,
    never a silent drop.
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
        kind = ""
        if raw_value[:1].lower() == "w":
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
