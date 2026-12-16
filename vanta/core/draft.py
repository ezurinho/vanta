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
from .modes import get as get_mode
from .picker import Picker, reasons_for

VERSION = 1
SNAPSHOT_NAME = "draft-meta.json"
TIERS = ("S", "A", "B", "C", "D")
TIER_SCORE = {"S": 1.0, "A": 0.8, "B": 0.6, "C": 0.4, "D": 0.2}
META_WEIGHT = 0.12
MAP_PICK_BONUS = (0.10, 0.07, 0.04)
OWN_MIN_FINISHED = 2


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
            if not (tier or score is not None or counters or synergy):
                continue
            snapshot["brawlers"][bid] = {
                "tier": tier,
                "score": score,
                "counters": counters,
                "synergy": synergy,
            }
    maps = raw.get("maps")
    if isinstance(maps, dict):
        for key, row in maps.items():
            if not isinstance(row, dict):
                continue
            found = mapdata.by_id(key) or mapdata.by_slug(key)
            if found is None:
                continue
            snapshot["maps"][found.id] = {"picks": _ids(row.get("picks"))}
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


def recommend(learning, mode_id: str, map_id: str = "", snapshot=None,
              picker=None, limit: int | None = 3) -> dict:
    """Rank the roster for one mode and map using own data and the snapshot."""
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
    ranker = picker if picker is not None else Picker()
    rows = []
    for match, fit, brawler in ranker.ranked(mode_key, learning):
        bid = brawler.id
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
        total = float(fit) + edge + META_WEIGHT * meta_score + map_bonus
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
        if counters:
            why.append("counters " + ", ".join(counters))
        if synergy:
            why.append("synergy " + ", ".join(synergy))
        if not clean["brawlers"] and not clean["maps"]:
            why.append("local fit only")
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
            "own": dict(own, enough=own["finished"] >= OWN_MIN_FINISHED),
            "reasons": reasons_for(brawler, mode_key, limit=2),
            "why": " · ".join(why),
        })
    rows.sort(key=lambda row: (-row["draft_score"], -row["base_score"],
                               row["name"].lower(), row["id"]))
    if limit is not None and limit >= 0:
        rows = rows[:int(limit)]
    has_meta = bool(clean["brawlers"] or clean["maps"])
    return {
        "mode": mode_key,
        "mode_name": mode.name,
        "map_id": found_map.id if found_map is not None else "",
        "map_name": found_map.name if found_map is not None else "",
        "map_count": len(mapdata.for_mode(mode_key)),
        "has_meta": has_meta,
        "snapshot": {
            "loaded": has_meta,
            "source": clean["source"],
            "updated": clean["updated"],
            "brawlers": len(clean["brawlers"]),
            "maps": len(clean["maps"]),
            "owned": len(clean["owned"]),
        },
        "min_finished": OWN_MIN_FINISHED,
        "picks": rows,
    }
