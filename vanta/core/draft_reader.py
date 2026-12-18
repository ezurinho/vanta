"""Live draft reader: turn brawler names seen on the draft screen into a state.

Other draft tools read the live board by screen capture or by hand entry. This
module is the local first step of that route: it takes the names the player
(or a capture reader) already has as text and builds the draft state the
co-pilot uses, so the same `vs_picks` and `recommend` answers follow the board
as it changes. It reads no pixels and no network: the caller passes the text.

The input is one line per side or one line of comma separated names:

    bans: bull, piper
    allies: shelly
    foes: edgar

    "foes=edgar, bull"

Every name is matched against the roster id or the display name, case
insensitive; unknown names are kept in `unknown` instead of being dropped
silently. A name that appears on both sides is kept on the side it was read
first and reported in `conflicts`.
"""
from __future__ import annotations

import re

from . import draft
from .brawlers import BY_ID, ROSTER

SIDES = ("bans", "allies", "foes")
_LOOKUP = {}
for _brawler in ROSTER:
    _LOOKUP[_brawler.id.lower()] = _brawler.id
    _LOOKUP[_brawler.name.lower()] = _brawler.id
_LINE = re.compile(r"^\s*(bans?|allies|ally|foes|foe|enemies|enemy|picks?)\s*[:=]\s*(.*)$", re.I)
_SIDE_KEY = {"ban": "bans", "bans": "bans", "ally": "allies", "allies": "allies",
             "foe": "foes", "foes": "foes", "enemy": "foes", "enemies": "foes",
             "pick": "foes", "picks": "foes"}


def _resolve(name: str) -> str:
    key = str(name or "").strip().lower()
    if not key:
        return ""
    if key in _LOOKUP:
        return _LOOKUP[key]
    key = key.replace("_", " ").replace("-", " ").strip()
    return _LOOKUP.get(key, "")


def _names(text: str) -> list:
    parts = re.split(r"[,;/|]+|\s{2,}|\band\b", str(text or ""))
    out = []
    for part in parts:
        name = part.strip(" .\t")
        if name:
            out.append(name)
    return out


def draft_state(text) -> dict:
    """Parse the draft text into ids on each side."""
    state = {"bans": [], "allies": [], "foes": [], "unknown": [], "conflicts": []}
    seen = {}
    lines = str(text or "").replace("\r", "\n").split("\n")
    for line in lines:
        if not line.strip():
            continue
        match = _LINE.match(line)
        if match:
            side = _SIDE_KEY[match.group(1).lower()]
            names = _names(match.group(2))
        else:
            side = "foes"
            names = _names(line)
        for name in names:
            bid = _resolve(name)
            if not bid:
                if name not in state["unknown"]:
                    state["unknown"].append(name)
                continue
            if bid in seen:
                if seen[bid] != side and bid not in state["conflicts"]:
                    state["conflicts"].append(bid)
                continue
            seen[bid] = side
            state[side].append(bid)
    return state


def whose_turn(state: dict, first: str = "ally") -> str:
    """Which side picks next in the ranked order (bans, then alternating)."""
    s = state or {}
    allies = len(s.get("allies") or [])
    foes = len(s.get("foes") or [])
    if len(s.get("bans") or []) < 6:
        return "bans"
    first = first if first in ("ally", "foe") else "ally"
    other = "foe" if first == "ally" else "ally"
    count = {"ally": allies, "foe": foes}
    return first if count[first] <= count[other] else other


def live_advice(learning, mode_id: str, snapshot, text, map_id: str = "",
                first: str = "ally") -> dict:
    """Read the draft text and answer for the side whose turn it is."""
    state = draft_state(text)
    turn = whose_turn(state, first)
    foes = list(state["foes"])
    allies = list(state["allies"])
    kind = "pick"
    if turn == "bans":
        # Bans come before any pick: answer the ban phase with the strongest
        # threats on the board, not a pick that cannot be taken yet.
        kind = "ban"
        result = draft.ban_advice(learning, mode_id, map_id, snapshot,
                                  banned=state["bans"], picked=allies + foes,
                                  limit=3)
        picks = list(result.get("bans") or [])
    elif turn == "ally":
        if foes:
            result = draft.vs_picks(learning, mode_id, map_id, snapshot, foes=foes)
        else:
            result = draft.recommend(learning, mode_id, map_id, snapshot,
                                     banned=state["bans"], picked=allies,
                                     foes=foes, limit=3)
        picks = list(result.get("answers") or result.get("picks") or [])
    else:
        result = draft.recommend(learning, mode_id, map_id, snapshot,
                                 banned=state["bans"], picked=allies + foes,
                                 foes=allies, limit=3)
        picks = list(result.get("picks") or [])
    return {
        "mode": result.get("mode", mode_id),
        "map_id": result.get("map_id", ""),
        "turn": turn,
        "kind": kind,
        "bans": [BY_ID[bid].name for bid in state["bans"] if bid in BY_ID],
        "allies": [BY_ID[bid].name for bid in allies if bid in BY_ID],
        "foes": [BY_ID[bid].name for bid in foes if bid in BY_ID],
        "unknown": state["unknown"],
        "conflicts": [BY_ID[bid].name for bid in state["conflicts"] if bid in BY_ID],
        "picks": [{"id": row["id"], "name": row["name"],
                   "draft_match": row["draft_match"], "why": row.get("why", "")}
                  for row in picks[:3]],
        "covered_foes": result.get("covered_foes") or [],
        "uncovered_foes": result.get("uncovered_foes") or [],
    }


def format_live(result: dict) -> str:
    turn = result.get("turn")
    turn_name = "bans" if turn == "bans" else ("you" if turn == "ally" else "them")
    lines = ["live draft \u00b7 %s \u00b7 turn: %s" % (result.get("mode", ""), turn_name)]
    for key, label in (("bans", "bans"), ("allies", "allies"), ("foes", "foes")):
        if result.get(key):
            lines.append("%s: %s" % (label, ", ".join(result[key])))
    if result.get("unknown"):
        lines.append("not a roster name: " + ", ".join(result["unknown"]))
    if result.get("conflicts"):
        lines.append("on both sides, kept the first: " + ", ".join(result["conflicts"]))
    picks = result.get("picks") or []
    if not picks:
        lines.append("no pick to suggest")
        return "\n".join(lines) + "\n"
    for index, row in enumerate(picks, 1):
        side = "ban " if result.get("kind") == "ban" else ""
        lines.append("%d %s%s %d%%" % (index, side, row["name"], row["draft_match"]))
    if result.get("foes"):
        covered = result.get("covered_foes") or []
        open_foes = result.get("uncovered_foes") or []
        if open_foes:
            lines.append("answers %d of %d foes; open: %s"
                         % (len(covered), len(result["foes"]), ", ".join(open_foes)))
        elif covered:
            lines.append("answers %d of %d foes" % (len(covered), len(result["foes"])))
    return "\n".join(lines) + "\n"
