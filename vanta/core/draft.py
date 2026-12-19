"""Draft co-pilot: a local meta snapshot on top of the own match history.

The picker already ranks the roster from the mode's weights and a small
learned edge. A draft has two more signals a player can read: a local meta
snapshot and the matches this app recorded. Neither comes from the network.
A snapshot is one JSON file the player edits or imports; when it is absent
the co-pilot says "local fit only" and still ranks from the mode and the own
record.

Scores are the picker's raw fit plus the coach's edge plus at most 0.12 from
the meta score and 0.10 for a map pick. Every component stays in the result
so the card can explain the order. An owned list is an optional filter: when
it is non-empty, only brawlers in that list are ranked.
"""
from __future__ import annotations

import json
import math
import os
import time

from . import mapdata
from .brawlers import BY_ID
from .modes import MODES as MODE_TABLE
from .modes import get as get_mode
from .picker import Picker, reasons_for

VERSION = 1
SNAPSHOT_NAME = "draft-meta.json"
HISTORY_NAME = "draft-history.json"
HISTORY_MAX = 10
HISTORY_RESULTS = ("w", "l")
RANKED_MODES = ("gem_grab", "brawl_ball", "heist", "bounty", "hot_zone",
                "knockout", "wipeout")
RANKED_SLOTS = ((0, 1), (2, 3), (4, 5), (6, 7), (8, 9), (10, 11))
TIERS = ("S", "A", "B", "C", "D")
TIER_SCORE = {"S": 1.0, "A": 0.8, "B": 0.6, "C": 0.4, "D": 0.2}
META_WEIGHT = 0.12
MAP_PICK_BONUS = (0.10, 0.07, 0.04)
OWN_MIN_FINISHED = 2
SYNERGY_BONUS = 0.04
COUNTER_BONUS = 0.04


class DraftError(ValueError):
    """A snapshot file that cannot be read as a local meta snapshot."""


def empty_snapshot() -> dict:
    return {
        "version": VERSION,
        "source": "",
        "updated": "",
        "owned": [],
        "brawlers": {},
        "maps": {},
        "bans": {},
        "modes": {},
    }


def _text(value, limit: int = 80) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())[:limit]


def _known_id(value) -> str:
    key = str(value or "").strip().lower()
    return key if key in BY_ID else ""


def _ids(value, skip: str = "") -> list:
    if not isinstance(value, (list, tuple, set)):
        return []
    out = []
    for item in value:
        bid = _known_id(item)
        if bid and bid != skip and bid not in out:
            out.append(bid)
    return out


def _score(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return max(0.0, min(1.0, number))


def _rate(value):
    """A win rate as a 0..1 fraction, or None when it is not a real number.

    Accepts a fraction (0.55), a percentage (55 or 55%) and a string with a
    percent sign; a value below 0 or above 1.0 is read as a percentage.
    """
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    percent = text.endswith("%")
    if percent:
        text = text[:-1].strip()
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    if percent or number > 1.0:
        number = number / 100.0
    if number > 1.0:
        return None
    return round(number, 4)


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalise_snapshot(raw) -> dict:
    """Return a clean snapshot or raise DraftError on a broken root."""
    if not isinstance(raw, dict):
        raise DraftError("the snapshot must be a JSON object")
    if raw.get("version", VERSION) != VERSION:
        raise DraftError("unsupported snapshot version")
    snapshot = empty_snapshot()
    snapshot["source"] = _text(raw.get("source"))
    snapshot["updated"] = _text(raw.get("updated"), 24)
    snapshot["owned"] = _ids(raw.get("owned"))
    rows = raw.get("brawlers")
    if isinstance(rows, dict):
        for key, row in rows.items():
            bid = _known_id(key)
            if not bid or not isinstance(row, dict):
                continue
            tier = str(row.get("tier") or "").strip().upper()
            if tier not in TIER_SCORE:
                tier = ""
            score = _score(row.get("score"))
            counters = _ids(row.get("counters"), skip=bid)
            synergy = _ids(row.get("synergy"), skip=bid)
            winrate = _rate(row.get("winrate"))
            if not (tier or score is not None or counters or synergy
                    or winrate is not None):
                continue
            snapshot["brawlers"][bid] = {
                "tier": tier,
                "score": score,
                "counters": counters,
                "synergy": synergy,
                "winrate": winrate,
            }
    bans = raw.get("bans")
    if isinstance(bans, dict):
        for key, row in bans.items():
            found = mapdata.by_id(key) or mapdata.by_slug(key)
            if found is None:
                continue
            ids = _ids(row if isinstance(row, (list, tuple)) else
                       (row.get("ids") if isinstance(row, dict) else ()))
            snapshot["bans"][found.id] = ids
    maps = raw.get("maps")
    if isinstance(maps, dict):
        for key, row in maps.items():
            if not isinstance(row, dict):
                continue
            found = mapdata.by_id(key) or mapdata.by_slug(key)
            if found is None:
                continue
            snapshot["maps"][found.id] = {
                "picks": _ids(row.get("picks")),
                "winrate": _rate(row.get("winrate")),
            }
    modes = raw.get("modes")
    if isinstance(modes, dict):
        for key, row in modes.items():
            key_id = str(key or "").strip().lower()
            if key_id not in MODE_TABLE or not isinstance(row, dict):
                continue
            winrate = _rate(row.get("winrate"))
            if winrate is None:
                continue
            snapshot["modes"][key_id] = {"winrate": winrate}
    return snapshot


def path_in(directory: str) -> str:
    return os.path.join(directory, SNAPSHOT_NAME)


def load_snapshot(path: str) -> tuple:
    """Read one snapshot file: (clean snapshot, error text)."""
    try:
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except FileNotFoundError:
        return empty_snapshot(), "file not found"
    except (OSError, ValueError) as exc:
        return empty_snapshot(), str(exc)
    try:
        return normalise_snapshot(raw), ""
    except DraftError as exc:
        return empty_snapshot(), str(exc)


def load_from_dir(directory: str) -> tuple:
    return load_snapshot(path_in(directory))


def save_snapshot(path: str, snapshot) -> dict:
    clean = normalise_snapshot(snapshot)
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(clean, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return clean


def export_snapshot(snapshot, directory: str) -> dict:
    """Write the current snapshot to `draft-meta.json` under directory."""
    clean = save_snapshot(path_in(directory), snapshot)
    return {
        "path": path_in(directory),
        "brawlers": len(clean["brawlers"]),
        "maps": len(clean["maps"]),
        "template": False,
    }


def history_path(directory: str) -> str:
    return os.path.join(directory, HISTORY_NAME)


def _clean_result(value) -> str:
    text = str(value or "").strip().lower()
    return text if text in HISTORY_RESULTS else ""


def load_history(path: str) -> list:
    """Read the saved draft briefs, newest first. Bad or missing JSON is []."""
    try:
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    rows = raw.get("entries") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        entry = {
            "mode": _text(row.get("mode"), 32),
            "map_id": _text(row.get("map_id"), 40),
            "map_name": _text(row.get("map_name")),
            "ban": _text(row.get("ban"), 32),
            "pick": _text(row.get("pick"), 32),
            "answer": _text(row.get("answer"), 32),
            "foes": [_text(foe, 32) for foe in (row.get("foes") or []) if _text(foe, 32)],
            "line": _text(row.get("line"), 200),
            "result": _clean_result(row.get("result")),
            "at": _text(row.get("at"), 32),
        }
        if not entry["mode"]:
            continue
        out.append(entry)
    return out[:HISTORY_MAX]


def _brief_entry(brief, result: str = "", now=None) -> dict:
    stamp = time.strftime(
        "%Y-%m-%d %H:%M",
        time.localtime(now if now is not None else time.time()),
    )
    return {
        "mode": _text(brief.get("mode"), 32),
        "map_id": _text(brief.get("map_id"), 40),
        "map_name": _text(brief.get("map_name")),
        "ban": ((brief.get("ban") or {}).get("name") or ""),
        "pick": ((brief.get("pick") or {}).get("name") or ""),
        "answer": ((brief.get("answer") or {}).get("name") or ""),
        "foes": [_text(foe, 32) for foe in (brief.get("foes") or [])],
        "line": _text(brief.get("line"), 200),
        "result": _clean_result(result),
        "at": stamp,
    }


def history_add(directory: str, brief, result: str = "", now=None) -> dict:
    """Prepend one brief to `draft-history.json`, keeping the last HISTORY_MAX."""
    path = history_path(directory)
    entry = _brief_entry(brief or {}, result, now)
    if not entry["mode"]:
        return {}
    rows = [entry] + [row for row in load_history(path)
                      if (row["mode"], row["map_id"], row["line"])
                      != (entry["mode"], entry["map_id"], entry["line"])]
    rows = rows[:HISTORY_MAX]
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"version": VERSION, "entries": rows}, handle,
                  indent=2, ensure_ascii=False)
        handle.write("\n")
    return entry


def history_record(entries) -> str:
    """Wins and losses of the saved drafts: `2W-1L`, or empty when none."""
    wins = sum(1 for row in entries or () if (row or {}).get("result") == "w")
    losses = sum(1 for row in entries or () if (row or {}).get("result") == "l")
    if not wins and not losses:
        return ""
    return "%dW-%dL" % (wins, losses)


def history_line(entries) -> str:
    if not entries:
        return "no drafts yet"
    top = entries[0]
    parts = [top.get("mode") or "draft"]
    if top.get("ban"):
        parts.append("ban " + top["ban"])
    if top.get("pick"):
        parts.append("pick " + top["pick"])
    elif top.get("line"):
        parts.append(top["line"])
    if top.get("result"):
        parts.append(top["result"])
    record = history_record(entries)
    if record:
        parts.append(record)
    return "last: " + " \u00b7 ".join(parts)


def history_summary(entries) -> dict:
    """Win/loss breakdown of saved drafts by mode and by map.

    Only decided drafts (w/l) count; a group with no decided draft is left
    out so an empty history prints nothing instead of zeroes.
    """
    def bucket(rows, key):
        out = {}
        for row in rows:
            result = (row or {}).get("result")
            if result not in ("w", "l"):
                continue
            name = _text((row or {}).get(key), 40)
            if not name:
                continue
            slot = out.setdefault(name, {"name": name, "wins": 0, "losses": 0})
            slot["wins" if result == "w" else "losses"] += 1
        groups = []
        for slot in out.values():
            played = slot["wins"] + slot["losses"]
            slot["played"] = played
            slot["winrate"] = int(round(100.0 * slot["wins"] / played))
            groups.append(slot)
        groups.sort(key=lambda g: (-g["played"], g["name"].lower()))
        return groups

    rows = list(entries or ())
    return {"modes": bucket(rows, "mode"), "maps": bucket(rows, "map_id")}


def history_summary_line(entries) -> str:
    """One line for the mode breakdown: `by mode: bounty 2W-1L (67%)`."""
    summary = history_summary(entries)
    parts = ["%s %dW-%dL (%d%%)" % (g["name"], g["wins"], g["losses"], g["winrate"])
             for g in summary["modes"]]
    return ("by mode: " + " \u00b7 ".join(parts)) if parts else ""


def history_result(directory: str, result: str) -> tuple:
    """Set the w/l result on the newest saved draft. Returns (entry, error)."""
    clean = _clean_result(result)
    if not clean:
        return {}, "result must be w or l"
    path = history_path(directory)
    rows = load_history(path)
    if not rows:
        return {}, "no saved draft"
    rows[0] = dict(rows[0], result=clean)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"version": VERSION, "entries": rows}, handle,
                  indent=2, ensure_ascii=False)
        handle.write("\n")
    return rows[0], ""


def write_template(directory: str, mode_id: str = "", map_id: str = "",
                   now=None) -> dict:
    """Write an editable starter snapshot with the current map's slot."""
    found = resolve_map(mode_id, map_id)
    stamp = time.strftime(
        "%Y-%m-%d",
        time.localtime(now if now is not None else time.time()),
    )
    raw = {
        "version": VERSION,
        "source": "VANTA local meta template",
        "updated": stamp,
        "owned": [],
        "brawlers": {},
        "maps": ({found.id: {"picks": []}} if found is not None else {}),
    }
    clean = save_snapshot(path_in(directory), raw)
    return {
        "path": path_in(directory),
        "brawlers": len(clean["brawlers"]),
        "maps": len(clean["maps"]),
        "template": True,
    }


def resolve_map(mode_id: str, map_id: str = ""):
    """The chosen map of this mode, or the mode's default, or None."""
    mode = mapdata.normalise(mode_id)
    wanted = str(map_id or "").strip()
    if wanted:
        found = mapdata.by_id(wanted) or mapdata.by_slug(wanted)
        if found is not None and found.mode == mode:
            return found
    return mapdata.default(mode)


def _own(learning, mode_id: str, brawler_id: str) -> dict:
    data = {
        "sessions": 0,
        "finished": 0,
        "wins": 0,
        "losses": 0,
        "rate": 0.0,
        "recent": (0, 0),
        "edge": 0.0,
        "basis": "none",
    }
    if learning is None:
        return data
    try:
        raw = learning.evidence(mode_id, brawler_id)
    except (AttributeError, TypeError, ValueError):
        raw = None
    if isinstance(raw, dict):
        for key in data:
            if key in raw:
                data[key] = raw[key]
    data["sessions"] = max(0, _int(data.get("sessions")))
    data["finished"] = max(0, _int(data.get("finished")))
    data["wins"] = max(0, _int(data.get("wins")))
    data["losses"] = max(0, _int(data.get("losses")))
    try:
        edge = float(data.get("edge") or 0.0)
    except (TypeError, ValueError):
        edge = 0.0
    data["edge"] = edge if math.isfinite(edge) else 0.0
    if not isinstance(data.get("recent"), (list, tuple)):
        data["recent"] = (0, 0)
    return data


def team_plan(learning, mode_id: str, map_id: str = "", snapshot=None,
              picker=None, allies=(), foes=()) -> dict:
    """A six-slot Ranked plan from the local snapshot and own record.

    Ranked modes (gem_grab, brawl_ball, heist, bounty, hot_zone, knockout,
    wipeout) get six slots: allies first, then enemies, two brawlers each,
    so every ally slot sees the enemy answers picked before it. Each slot
    comes from recommend() with the earlier slots already taken, plus a
    pick in the same family as a teammate (two roles of the same group go
    together; the second one takes the first still free in that group).
    No Ranked mode gets an empty plan with the reason stated.
    """
    mode = get_mode(mode_id)
    mode_key = mode.id
    if mode_key not in RANKED_MODES:
        return {"mode": mode_key, "plan": False, "reason": "mode has no ranked draft",
                "slots": [], "allies": [], "foes": []}
    taken = list(_ids(allies)) + list(_ids(foes))
    slots = []
    side_allies, side_foes = [], []
    for index, (first, second) in enumerate(RANKED_SLOTS):
        side = "ally" if index % 2 == 0 else "foe"
        # The first ally slot closes on the recorded enemies of this draft:
        # `foes` is the opposing side already known (picked or planned).
        foe_known = list(foes) if index == 0 else []
        result = recommend(learning, mode_key, map_id, snapshot, picker=picker,
                           limit=None, picked=taken, foes=foe_known)
        picks = result["picks"]
        if not picks:
            slots.append({"slot": index + 1, "side": side, "pick": None,
                          "reason": "no brawler left in the pool"})
            continue
        pick = picks[0]
        second_pick = picks[1] if len(picks) > 1 else None
        if second and second_pick is not None and pick["role"]:
            for row in picks[1:]:
                if row["role"] == pick["role"]:
                    second_pick = row
                    break
        chosen = pick if first else (second_pick or pick)
        taken.append(chosen["id"])
        entry = {"slot": index + 1, "side": side, "pick": {
            "id": chosen["id"], "name": chosen["name"], "role": chosen["role"],
            "draft_match": chosen["draft_match"], "why": chosen["why"],
            "synergy_with": chosen.get("synergy_with") or [],
            "counters_foes": chosen.get("counters_foes") or [],
        }}
        slots.append(entry)
        (side_allies if side == "ally" else side_foes).append(chosen["id"])
    return {"mode": mode_key, "plan": True, "reason": "", "slots": slots,
            "allies": side_allies, "foes": side_foes}


def vs_picks(learning, mode_id: str, map_id: str = "", snapshot=None,
             foes=(), limit: int = 3, picker=None) -> dict:
    """Rank the answers to the opposing picks already known.

    `foes` names the brawlers the other side took; the local snapshot says
    which of ours counter them (`counters`). The answer list keeps, first,
    the brawlers that answer at least one foe, ordered by draft score, and
    then the rest of the ranking. A snapshotted counter is a claim by the
    player's own meta file, so the reply states when there is none instead of
    guessing. `recommend` skips the foes themselves and the map bans.
    """
    clean = empty_snapshot()
    if snapshot:
        try:
            clean = normalise_snapshot(snapshot)
        except DraftError:
            clean = empty_snapshot()
    enemy_ids = _ids(foes)
    names = [BY_ID[bid].name for bid in enemy_ids if bid in BY_ID]
    result = recommend(learning, mode_id, map_id, clean, limit=None,
                       foes=enemy_ids, picker=picker)
    rows = list(result.get("picks") or [])
    answers = [row for row in rows if row.get("counters_foes")]
    rest = [row for row in rows if not row.get("counters_foes")]
    cap = max(1, min(10, int(limit) if limit else 3))

    def brief(row):
        return {
            "id": row["id"],
            "name": row["name"],
            "draft_match": row["draft_match"],
            "counters_foes": list(row.get("counters_foes") or []),
            "why": row.get("why", ""),
        }

    covered = []
    for helper_names in (row.get("counters_foes") or [] for row in answers):
        for foe_name in helper_names:
            if foe_name not in covered:
                covered.append(foe_name)
    uncovered = [BY_ID[bid_].name for bid_ in enemy_ids
                 if bid_ in BY_ID and BY_ID[bid_].name not in covered]
    every = bool(enemy_ids) and not uncovered
    return {
        "mode": result.get("mode", mode_id),
        "map_id": result.get("map_id", ""),
        "map_name": result.get("map_name", ""),
        "foes": names,
        "known_foes": bool(enemy_ids),
        "answers": [brief(row) for row in answers[:cap]],
        "rest": [brief(row) for row in rest[:cap]],
        "answer_count": len(answers),
        "covered_foes": covered,
        "uncovered_foes": uncovered,
        "answers_every_foe": every,
        "has_meta": bool(clean["brawlers"]),
    }


def live_draft(learning, mode_id: str, map_id: str = "", snapshot=None,
               foes=(), limit: int = 3, picker=None) -> dict:
    """Live draft state: each enemy added updates the answer for that pick.

    `foes` is the enemy team in pick order. Every enemy gets the best
    snapshotted answer that is still free (an earlier answer is not offered
    twice), plus the full ranked answer list so far. A foe with no counter in
    the snapshot says `no counter` instead of guessing. The `line` reads
    `vs Bull: Shelly · vs Piper: no counter` and is empty without enemies.
    """
    clean = empty_snapshot()
    if snapshot:
        try:
            clean = normalise_snapshot(snapshot)
        except DraftError:
            clean = empty_snapshot()
    enemy_ids = _ids(foes)
    pairs = []
    taken: list = []
    for fid in enemy_ids:
        counter = vs_picks(learning, mode_id, map_id, clean, foes=[fid],
                           limit=limit, picker=picker)
        choice = None
        for row in list(counter.get("answers") or []):
            if row["id"] not in taken:
                choice = row
                break
        if choice is None:
            pairs.append({"foe_id": fid, "foe": BY_ID[fid].name,
                          "answer": None, "covered": False, "why": ""})
            continue
        taken.append(choice["id"])
        pairs.append({
            "foe_id": fid,
            "foe": BY_ID[fid].name,
            "covered": bool(choice.get("counters_foes")),
            "answer": {"id": choice["id"], "name": choice["name"],
                       "draft_match": choice.get("draft_match", 0),
                       "counters_foes": list(choice.get("counters_foes") or [])},
            "why": choice.get("why", ""),
        })
    overall = vs_picks(learning, mode_id, map_id, clean, foes=enemy_ids,
                       limit=limit, picker=picker)
    words = []
    for pair in pairs:
        if pair["answer"] is not None:
            words.append("vs %s: %s" % (pair["foe"], pair["answer"]["name"]))
        else:
            words.append("vs %s: no counter" % pair["foe"])
    suggestions = pick_suggestions(overall, limit=limit)
    return {
        "mode": overall.get("mode", mode_id),
        "map_id": overall.get("map_id", ""),
        "map_name": overall.get("map_name", ""),
        "foes": [pair["foe"] for pair in pairs],
        "pairs": pairs,
        "answers": list(overall.get("answers") or []),
        "uncovered_foes": list(overall.get("uncovered_foes") or []),
        "line": " \u00b7 ".join(words),
        "suggest": suggestions,
        "suggest_line": suggest_line(suggestions),
        "has_meta": bool(clean["brawlers"]),
    }


def pick_suggestions(overall, limit: int = 3) -> list:
    """Top picks for the current enemy team, in ranked order.

    Reads the already-ranked `answers` of a `vs_picks` result: each row keeps
    its draft match, the enemies it counters and the reason, so the card can
    say "pick X" with a real number behind it. Empty without answers.
    """
    rows = []
    for row in list((overall or {}).get("answers") or [])[:max(0, int(limit))]:
        try:
            counters = [str(name) for name in (row.get("counters_foes") or [])]
        except (AttributeError, TypeError):
            counters = []
        rows.append({
            "id": row.get("id", ""),
            "name": row.get("name", ""),
            "draft_match": row.get("draft_match", 0),
            "counters_foes": counters,
            "why": row.get("why", ""),
        })
    return rows


def suggest_line(suggestions) -> str:
    """`pick: Shelly (draft 0.82 · counters Bull) · Piper` or empty."""
    parts = []
    for row in suggestions or ():
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        bits = []
        try:
            match = float(row.get("draft_match") or 0)
        except (TypeError, ValueError):
            match = 0.0
        if match > 0:
            bits.append("draft %.2f" % match)
        counters = list(row.get("counters_foes") or [])
        if counters:
            bits.append("counters " + ", ".join(str(c) for c in counters))
        parts.append("%s (%s)" % (name, " \u00b7 ".join(bits)) if bits else name)
    if not parts:
        return ""
    return "pick: " + " \u00b7 ".join(parts)



def winrate_table(learning, mode_id: str, map_id: str = "", snapshot=None) -> dict:
    """Win rate by mode and map from the own record and the snapshot.

    The own learning store has wins and losses per mode and brawler (no map),
    so the mode row is the real own record when there are decided matches, and
    a snapshot `modes` / `maps` win rate is used only when the file carries
    one. A map without snapshot data stays None: the table says `no map data`
    instead of inventing a number.
    """
    clean = empty_snapshot()
    if snapshot:
        try:
            clean = normalise_snapshot(snapshot)
        except DraftError:
            clean = empty_snapshot()
    mode = get_mode(mode_id)
    mode_key = mode.id
    found_map = resolve_map(mode_key, map_id)
    own_wins = 0
    own_finished = 0
    own_map_games = 0
    try:
        rows = learning.mode_rows(mode_key) if learning is not None else []
    except (AttributeError, TypeError, ValueError):
        rows = []
    for row in rows or ():
        try:
            wins = max(0, int(row.get("wins") or 0))
            finished = max(0, int(row.get("finished") or 0))
            games = max(0, int(row.get("games") or 0))
        except (AttributeError, TypeError, ValueError):
            continue
        own_wins += wins
        own_finished += finished
        own_map_games += games
    own_rate = round(own_wins / own_finished, 4) if own_finished else None
    mode_snap = (clean["modes"].get(mode_key) or {}).get("winrate")
    mode_rate = own_rate if own_rate is not None else mode_snap
    mode_games = own_finished or None
    map_row = clean["maps"].get(found_map.id) if found_map is not None else None
    map_rate = (map_row or {}).get("winrate")
    maps = []
    for entry in mapdata.for_mode(mode_key):
        rate = (clean["maps"].get(entry.id) or {}).get("winrate")
        maps.append({"id": entry.id, "name": entry.name, "rate": rate})
    modes = []
    for entry in MODE_TABLE.values():
        row = clean["modes"].get(entry.id) or {}
        rate = row.get("winrate")
        if rate is not None:
            modes.append({"id": entry.id, "name": entry.name, "rate": rate,
                          "source": "snapshot"})
    parts = []
    if mode_rate is not None:
        source = "own" if own_rate is not None else "snapshot"
        head = "mode %s %d%%" % (source, round(mode_rate * 100))
        if mode_games:
            head += " (%d-%d)" % (own_wins, own_finished - own_wins)
        parts.append(head)
    else:
        parts.append("mode no decided games")
    if map_rate is not None:
        parts.append("map %d%%" % round(map_rate * 100))
    else:
        parts.append("map no data")
    return {
        "mode": mode_key,
        "mode_name": mode.name,
        "mode_rate": mode_rate,
        "mode_source": ("own" if own_rate is not None else ("snapshot" if mode_snap is not None else "")),
        "own": {"wins": own_wins, "finished": own_finished, "rate": own_rate,
                "games": own_map_games},
        "map_id": found_map.id if found_map is not None else "",
        "map_name": found_map.name if found_map is not None else "",
        "map_rate": map_rate,
        "maps": maps,
        "modes": modes,
        "has_map_data": any(item["rate"] is not None for item in maps),
        "line": " \u00b7 ".join(parts),
    }


def ban_advice(learning, mode_id: str, map_id: str = "", snapshot=None,
               banned=(), picked=(), limit: int = 3, picker=None) -> dict:
    """Rank the strongest threats to ban from the local snapshot.

    A ban removes a brawler before any pick, so the list is what the other
    side would gain most from: the same draft score as recommend(), over the
    full pool (the owned filter is lifted: a ban target is the enemy's pick,
    not ours). `banned` and `picked` drop what is already off the board. When
    the snapshot has no brawler rows the list is the local fit only and says
    so, like the pick card.
    """
    clean = empty_snapshot()
    if snapshot:
        try:
            clean = normalise_snapshot(snapshot)
        except DraftError:
            clean = empty_snapshot()
    full_pool = dict(clean)
    full_pool["owned"] = []
    result = recommend(learning, mode_id, map_id, full_pool, picker=picker,
                       limit=None, banned=banned, picked=picked)
    cap = max(1, min(10, int(limit) if limit else 3))
    rows = list(result.get("picks") or [])

    def brief(row):
        return {
            "id": row["id"],
            "name": row["name"],
            "role": row.get("role", ""),
            "base_match": row.get("base_match", 0),
            "draft_score": row.get("draft_score", 0),
            "draft_match": row.get("draft_match", 0),
            "map_rank": row.get("map_rank", 0),
            "meta": row.get("meta"),
            "counter_names": list(row.get("counter_names") or []),
            "synergy_names": list(row.get("synergy_names") or []),
            "own": dict(row.get("own") or {}),
            "why": row.get("why", ""),
        }

    return {
        "mode": result.get("mode", mode_id),
        "map_id": result.get("map_id", ""),
        "map_name": result.get("map_name", ""),
        "has_meta": bool(clean["brawlers"]),
        "bans": [brief(row) for row in rows[:cap]],
        "pool_count": len(rows),
    }


def team_brief(learning, mode_id: str, map_id: str = "", snapshot=None,
               banned=(), picked=(), foes=(), picker=None) -> dict:
    """One line for the whole draft: the ban, the first pick and the answer.

    Wraps ban_advice(), recommend() and vs_picks() so a player reads the three
    decisions at once: the top threat to ban (ranked modes only), the best
    first pick (owned filter and bans applied), and the top snapshotted
    answer to the foes already known. Every name comes from those functions;
    when there is no counter in the snapshot the answer stays empty and the
    line says so instead of guessing.
    """
    clean = empty_snapshot()
    if snapshot:
        try:
            clean = normalise_snapshot(snapshot)
        except DraftError:
            clean = empty_snapshot()
    result = recommend(learning, mode_id, map_id, clean, picker=picker,
                       limit=None, banned=banned, picked=picked, foes=foes)
    mode = result.get("mode", mode_id)
    ban = None
    ban_why = ""
    if mode in RANKED_MODES:
        advice = ban_advice(learning, mode, map_id, clean, banned=banned,
                            picked=picked, limit=1, picker=picker)
        if advice.get("bans"):
            top = advice["bans"][0]
            ban = {"id": top["id"], "name": top["name"],
                   "draft_match": top.get("draft_match", 0),
                   "why": top.get("why", "")}
            ban_why = top.get("why", "")
    pick = None
    pick_why = ""
    rows = list(result.get("picks") or [])
    if rows:
        top = rows[0]
        pick = {"id": top["id"], "name": top["name"],
                "draft_match": top.get("draft_match", 0),
                "why": top.get("why", "")}
        pick_why = top.get("why", "")
    answer = None
    answer_why = ""
    foe_names = _ids(foes)
    foe_hunt = [BY_ID[bid].name for bid in foe_names if bid in BY_ID]
    if foe_names:
        counter = vs_picks(learning, mode, map_id, clean, foes=foe_names,
                           limit=1, picker=picker)
        if counter.get("answers"):
            top = counter["answers"][0]
            answer = {"id": top["id"], "name": top["name"],
                      "draft_match": top.get("draft_match", 0),
                      "answers": list(top.get("counters_foes") or []),
                      "why": top.get("why", "")}
            answer_why = top.get("why", "")
    parts = []
    if ban:
        parts.append("ban " + ban["name"])
    if pick:
        parts.append("pick " + pick["name"])
    if foe_names:
        if answer:
            parts.append("answer " + answer["name"] + " to " + ", ".join(foe_hunt))
        else:
            parts.append("no counter for " + ", ".join(foe_hunt))
    return {
        "mode": mode,
        "mode_name": result.get("mode_name", ""),
        "map_id": result.get("map_id", ""),
        "map_name": result.get("map_name", ""),
        "ban": ban,
        "pick": pick,
        "answer": answer,
        "foes": foe_hunt,
        "line": " \u00b7 ".join(parts),
        "why": {"ban": ban_why, "pick": pick_why, "answer": answer_why},
        "has_meta": bool(clean["brawlers"]),
    }


def recommend(learning, mode_id: str, map_id: str = "", snapshot=None,
              picker=None, limit: int | None = 3,
              banned=(), picked=(), foes=()) -> dict:
    """Rank the roster for one mode and map using own data and the snapshot.

    `picked` names the brawlers already on any side of the current draft;
    they are not offered again. A teammate in `picked` lifts a candidate
    through its local synergy list, an opponent through its counters list
    (the candidate answers them). Neither lift is larger than the map pick
    bonus: the local synergetic or countering answer, never a guess.
    """
    mode = get_mode(mode_id)
    mode_key = mode.id
    clean = empty_snapshot()
    if snapshot:
        try:
            clean = normalise_snapshot(snapshot)
        except DraftError:
            clean = empty_snapshot()
    found_map = resolve_map(mode_key, map_id)
    map_row = clean["maps"].get(found_map.id) if found_map is not None else None
    map_picks = list((map_row or {}).get("picks") or [])
    map_rank = {bid: index + 1 for index, bid in enumerate(map_picks)}
    owned = set(clean["owned"])
    map_banned = set((clean["bans"].get(found_map.id) if found_map is not None else None) or ())
    team = _ids(picked)
    enemies = _ids(foes)
    already = set(team) | set(enemies) | set(_ids(banned)) | map_banned
    ranker = picker if picker is not None else Picker()
    rows = []
    for match, fit, brawler in ranker.ranked(mode_key, learning):
        bid = brawler.id
        if bid in already:
            continue
        if owned and bid not in owned:
            continue
        own = _own(learning, mode_key, bid)
        edge = float(own.get("edge") or 0.0)
        meta_row = clean["brawlers"].get(bid) or {}
        tier = meta_row.get("tier") or ""
        score_value = meta_row.get("score")
        if score_value is None and tier:
            score_value = TIER_SCORE.get(tier, 0.0)
        if score_value is None:
            score_value = 0.0
        meta_score = _score(score_value) or 0.0
        rank = map_rank.get(bid, 0)
        map_bonus = (MAP_PICK_BONUS[rank - 1]
                     if 0 < rank <= len(MAP_PICK_BONUS) else 0.0)
        meta = None
        if meta_row:
            meta = {
                "tier": tier,
                "score": meta_row.get("score"),
                "counters": list(meta_row.get("counters") or []),
                "synergy": list(meta_row.get("synergy") or []),
            }
        counters = list(meta["counters"]) if meta else []
        synergy = list(meta["synergy"]) if meta else []
        # A teammate that lists this brawler as synergy, or an opponent that
        # this brawler counters, lifts it a little (same size as a #3 map pick).
        allies = [bid_ for bid_ in team if bid in (clean["brawlers"].get(bid_) or {}).get("synergy", ())]
        answers = [bid_ for bid_ in team + enemies if bid_ in counters]
        draft_bonus = SYNERGY_BONUS * len(allies) + COUNTER_BONUS * len(answers)
        total = float(fit) + edge + META_WEIGHT * meta_score + map_bonus + draft_bonus
        why = []
        if own["finished"] >= OWN_MIN_FINISHED:
            why.append("own %d-%d in %s" % (own["wins"], own["losses"], mode_key))
        elif own["sessions"]:
            why.append("own sample %d/%d" % (own["finished"], OWN_MIN_FINISHED))
        if tier:
            why.append("meta %s" % tier)
        elif meta_row.get("score") is not None:
            why.append("meta %d%%" % round(float(meta_row["score"]) * 100))
        if rank:
            why.append("map pick #%d" % rank)
        if allies:
            why.append("synergy with " + ", ".join(BY_ID[bid_].name for bid_ in allies if bid_ in BY_ID))
        if answers:
            why.append("counters " + ", ".join(BY_ID[bid_].name for bid_ in answers if bid_ in BY_ID))
        elif counters:
            why.append("counters " + ", ".join(counters))
        if synergy:
            why.append("synergy " + ", ".join(synergy))
        if not clean["brawlers"] and not clean["maps"]:
            why.append("local fit only")
        if not why:
            why.append("local fit")
        rows.append({
            "id": bid,
            "name": brawler.name,
            "role": brawler.role,
            "base_match": int(match),
            "base_score": round(float(fit), 4),
            "edge": round(edge, 4),
            "meta_score": round(meta_score, 4),
            "draft_score": round(total, 4),
            "draft_match": max(0, min(100, round(total * 100))),
            "map_rank": rank,
            "meta": meta,
            "counters": counters,
            "synergy": synergy,
            "counter_names": [BY_ID[item].name for item in counters if item in BY_ID],
            "synergy_names": [BY_ID[item].name for item in synergy if item in BY_ID],
            "synergy_with": [BY_ID[bid_].name for bid_ in allies if bid_ in BY_ID],
            "counters_foes": [BY_ID[bid_].name for bid_ in answers if bid_ in BY_ID],
            "draft_bonus": round(draft_bonus, 4),
            "own": dict(own, enough=own["finished"] >= OWN_MIN_FINISHED),
            "reasons": reasons_for(brawler, mode_key, limit=2),
            "why": " · ".join(why),
        })
    rows.sort(key=lambda row: (-row["draft_score"], -row["base_score"],
                               row["name"].lower(), row["id"]))
    full_rows = list(rows)
    if limit is not None and limit >= 0:
        rows = rows[:int(limit)]
    has_meta = bool(clean["brawlers"] or clean["maps"])
    return {
        "mode": mode_key,
        "mode_name": mode.name,
        "map_id": found_map.id if found_map is not None else "",
        "map_name": found_map.name if found_map is not None else "",
        "map_count": len(mapdata.for_mode(mode_key)),
        "pool_count": len(ranker.ranked(mode_key, learning)),
        "banned_count": len(already),
        "has_meta": has_meta,
        "snapshot": {
            "loaded": has_meta,
            "source": clean["source"],
            "updated": clean["updated"],
            "brawlers": len(clean["brawlers"]),
            "maps": len(clean["maps"]),
            "owned": len(clean["owned"]),
            "bans": len(map_banned),
        },
        "min_finished": OWN_MIN_FINISHED,
        "picks": rows,
        "plan": draft_plan(full_rows, mode_key, found_map, map_picks, clean),
    }


def draft_plan(rows, mode_id: str, found_map=None, map_picks=(),
               snapshot=None) -> dict:
    """A short pick order for the whole draft from the ranked rows.

    The order is the draft score: the player's own record first, the local
    meta snapshot second. `steps` has at most three entries, each one a pick
    with the reason it is there; `fills` names the fallbacks when the top row
    is taken by an opponent. Nothing is invented: every name comes from the
    rows the picker and the snapshot already produced.
    """
    clean = snapshot or empty_snapshot()
    primary = list(map_picks[:3])
    steps = []
    used = set()
    for row in rows:
        if len(steps) >= 3:
            break
        bid = row["id"]
        if bid in used:
            continue
        used.add(bid)
        reasons = []
        if row.get("own", {}).get("enough"):
            reasons.append("own %d-%d" % (row["own"]["wins"], row["own"]["losses"]))
        if (row.get("meta") or {}).get("tier"):
            reasons.append("meta %s" % row["meta"]["tier"])
        if row.get("map_rank"):
            reasons.append("map pick #%d" % row["map_rank"])
        if row.get("synergy_with"):
            reasons.append("with " + ", ".join(row["synergy_with"]))
        if row.get("counters_foes"):
            reasons.append("answers " + ", ".join(row["counters_foes"]))
        if not reasons:
            reasons.append("best local fit" if row.get("base_match") else "fallback")
        steps.append({
            "slot": len(steps) + 1,
            "id": bid,
            "name": row["name"],
            "draft_score": row["draft_score"],
            "draft_match": row.get("draft_match", 0),
            "why": reasons[0],
        })
    fills = []
    for row in rows:
        if row["id"] in used:
            continue
        fills.append({"id": row["id"], "name": row["name"],
                      "draft_score": row["draft_score"]})
        used.add(row["id"])
        if len(fills) >= 3:
            break
    return {
        "mode": mode_id,
        "map_id": found_map.id if found_map is not None else "",
        "map_name": found_map.name if found_map is not None else "",
        "map_picks": primary,
        "steps": steps,
        "fills": fills,
        "has_meta": bool(clean["brawlers"] or clean["maps"]),
    }
