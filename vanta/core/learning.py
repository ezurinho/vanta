"""What the bot learned from the sessions it actually played.

The sandbox has a real finish: a match ends on its win condition or the clock,
and that is a win or a loss. An early **Stop** is an open session, not a fake
loss. From that it produces two honest things:

* a coach view: sessions, goals, wins, win rate and recent form per brawler;
* a small edge for the auto pick, plus a ±8% risk tune for the playstyle.

The edge is deliberately small, gated on a sample and recent. It compares a
brawler's newest results in one mode with that mode's own, and it is scaled
by the sample: `FULL_SAMPLE` decided matches earn the whole +6%, half of them
earn half, and two lucky matches earn a tenth. That is the same thing as
pulling the rate back toward the mode's average by the sessions still
missing, so a two-match streak cannot bench the brawler the mode needs, and
a mode where every brawler wins as often has no edge to give. An open session
teaches goals per session instead, because a stopped match never decided a
win, and only after fifteen seconds: three seconds of a match is not a lesson.
The percentage shown on the Brawlers page remains the absolute mode match,
and the edge can only break a near-tie.

Version 2 adds the decayed counters the recency needs. They are additive: a
version 1 row has no decayed counters and is read as evenly weighted
sessions, which is what it was, and every version 1 field is still written,
so an older build can still read this file. The next save writes version 2.
"""
from __future__ import annotations

import os
import time

from .resources import app_data_dir
from .safefile import STATUS_CORRUPT, STATUS_RECOVERED, read_json, write_json

VERSION = 3
MIN_SESSIONS = 2
MIN_SECONDS = 3.0
MIN_EDGE_SECONDS = 15.0
RECENT_LIMIT = 25
# The enemy's reload rhythm, averaged across matches. A value outside this
# range is a broken read, not a tempo worth carrying into the next match.
TEMPO_MIN = 0.20
TEMPO_MAX = 4.00
TEMPO_ALPHA = 0.4
EDGE_MAX = 0.06
EDGE_MIN = -0.04
# A full sample is this many decided matches in one mode: twenty earn the
# whole cap, ten earn half of it, two earn a tenth.
FULL_SAMPLE = 20.0
# Every session played in a mode ages the mode's other results by this
# factor, so the newest three sessions weigh more than a win from last
# week. 0.95 is a half-life of thirteen sessions.
DECAY = 0.95
# How many of the newest results a card may count: "3 of 4 recent".
EVIDENCE_RECENT = 5

# The counters a row carries: lifetime totals for the coach view, and the
# decayed ones the edge reads.
DECAYED = (("wins", "rwins"), ("finished", "rfinished"),
           ("goals", "rgoals"), ("sessions", "rsessions"))


class Learning:
    """Per-mode, per-brawler results, persisted as one small JSON file."""

    def __init__(self, path: str | None = None, enabled: bool = True):
        self.enabled = bool(enabled)
        self.path = path or os.path.join(app_data_dir(), "learning.json")
        self.last_save_error: str | None = None
        self.last_load_status: str | None = None
        self.last_load_notice: str | None = None
        self._modes: dict = {}
        self._playstyles: dict = {}
        self._tempo: dict = {}
        self._recent: list = []
        if self.enabled:
            self._load()

    # ---------- disk ----------
    def _load(self) -> None:
        stored, status = read_json(self.path, expect=dict)
        if status == STATUS_RECOVERED:
            self.last_load_status = "recovered"
            self.last_load_notice = ("learning file was damaged; restored the "
                                     "last good copy")
        elif status == STATUS_CORRUPT:
            self.last_load_status = "corrupt"
            self.last_load_notice = "learning file was damaged; skipped"
        else:
            self.last_load_status = None
            self.last_load_notice = None
        if not isinstance(stored, dict):
            return
        modes = stored.get("modes")
        if isinstance(modes, dict):
            for mode_id, rows in modes.items():
                if not isinstance(mode_id, str) or not isinstance(rows, dict):
                    continue
                clean = {}
                for brawler_id, row in rows.items():
                    parsed = self._clean_row(row)
                    if parsed is not None and isinstance(brawler_id, str):
                        clean[brawler_id] = parsed
                if clean:
                    self._modes[mode_id] = clean
        playstyles = stored.get("playstyles")
        if isinstance(playstyles, dict):
            for mode_id, rows in playstyles.items():
                if not isinstance(mode_id, str) or not isinstance(rows, dict):
                    continue
                clean_styles = {}
                for name, row in rows.items():
                    parsed = self._clean_playstyle_row(row)
                    if parsed is not None and isinstance(name, str) and name:
                        clean_styles[name] = parsed
                if clean_styles:
                    self._playstyles[mode_id] = clean_styles
        tempo = stored.get("tempo")
        if isinstance(tempo, dict):
            for mode_id, seconds in tempo.items():
                value = self._float(seconds)
                if (isinstance(mode_id, str) and mode_id
                        and TEMPO_MIN <= value <= TEMPO_MAX):
                    self._tempo[mode_id] = value
        recent = stored.get("recent")
        if isinstance(recent, list):
            for item in recent[:RECENT_LIMIT]:
                if not isinstance(item, dict):
                    continue
                mode_id = item.get("mode")
                brawler_id = item.get("brawler")
                goals = self._int(item.get("goals"))
                seconds = self._float(item.get("seconds"))
                result = item.get("result")
                if result not in ("win", "loss", "open"):
                    result = "open"
                style = self._clean_style(item.get("playstyle"))
                if (isinstance(mode_id, str) and isinstance(brawler_id, str)
                        and mode_id and brawler_id and seconds >= MIN_SECONDS):
                    self._recent.append({
                        "mode": mode_id, "brawler": brawler_id,
                        "goals": max(0, goals), "seconds": seconds,
                        "at": self._int(item.get("at")) or int(time.time()),
                        "result": result, "playstyle": style,
                    })

    @staticmethod
    def _clean_style(value) -> str:
        """A playstyle name as the coach prints it: basename, lowercase."""
        style = os.path.basename(str(value or "").replace("\\", "/")).strip().lower()
        return style[:120]

    @staticmethod
    def _int(value) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _float(value) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    @classmethod
    def _clean_row(cls, row) -> dict | None:
        if not isinstance(row, dict):
            return None
        sessions = cls._int(row.get("sessions"))
        if sessions <= 0:
            return None
        clean = {
            "sessions": sessions,
            "goals": max(0, cls._int(row.get("goals"))),
            "seconds": max(0.0, cls._float(row.get("seconds"))),
            "best": max(0, cls._int(row.get("best"))),
            "frames": max(0, cls._int(row.get("frames"))),
            "actions": max(0, cls._int(row.get("actions"))),
            "wins": max(0, cls._int(row.get("wins"))),
            "losses": max(0, cls._int(row.get("losses"))),
            "finished": max(0, cls._int(row.get("finished"))),
        }
        for raw_key, decayed_key in DECAYED:
            stored = row.get(decayed_key)
            if stored is None:
                # A version 1 row: read it as evenly weighted sessions,
                # which is what a file without timestamps says.
                clean[decayed_key] = float(clean[raw_key])
                continue
            # A decayed counter can never exceed the total it decays from,
            # so a corrupt file cannot invent a stronger sample than it has.
            clean[decayed_key] = max(0.0, min(float(clean[raw_key]),
                                              cls._float(stored)))
        return clean

    @classmethod
    def _clean_playstyle_row(cls, row) -> dict | None:
        if not isinstance(row, dict):
            return None
        sessions = cls._int(row.get("sessions"))
        if sessions <= 0:
            return None
        finished = max(0, cls._int(row.get("finished")))
        wins = max(0, min(finished, cls._int(row.get("wins"))))
        losses = max(0, min(finished, cls._int(row.get("losses"))))
        return {
            "sessions": sessions,
            "finished": finished,
            "wins": wins,
            "losses": losses,
            "goals": max(0, cls._int(row.get("goals"))),
            "seconds": max(0.0, cls._float(row.get("seconds"))),
            "best": max(0, cls._int(row.get("best"))),
            "last_at": max(0, cls._int(row.get("last_at"))),
        }

    def _save(self) -> bool:
        if not self.enabled:
            return False
        payload = {"version": VERSION, "modes": self._modes,
                   "playstyles": self._playstyles,
                   "tempo": self._tempo, "recent": self._recent[:RECENT_LIMIT]}
        try:
            write_json(self.path, payload, backup=True)
        except OSError as exc:
            self.last_save_error = "learning: %s" % exc
            return False
        self.last_save_error = None
        return True

    # ---------- writes ----------
    def record(self, mode_id: str, brawler_id: str, goals: int, seconds: float,
               frames: int = 0, actions: int = 0, *, finished: bool = False,
               won: bool = False, playstyle: str = "") -> bool:
        """Remember a finished session. Too-short sessions teach nothing."""
        if not self.enabled:
            return False
        mode_id = str(mode_id or "").strip().lower()
        brawler_id = str(brawler_id or "").strip().lower()
        seconds = self._float(seconds)
        goals = max(0, self._int(goals))
        if not mode_id or not brawler_id or seconds < MIN_SECONDS:
            return False
        rows = self._modes.setdefault(mode_id, {})
        # Age every result in this mode by one session, then add this one at
        # full weight. The edge then describes the brawler now, not the
        # first week the mode was played.
        for other in rows.values():
            for _raw, decayed_key in DECAYED:
                other[decayed_key] = round(other.get(decayed_key, 0.0) * DECAY, 6)
        row = rows.setdefault(brawler_id, {
            "sessions": 0, "goals": 0, "seconds": 0.0, "best": 0,
            "frames": 0, "actions": 0, "wins": 0, "losses": 0, "finished": 0,
            "rwins": 0.0, "rfinished": 0.0, "rgoals": 0.0, "rsessions": 0.0,
        })
        row["sessions"] += 1
        row["rsessions"] += 1.0
        row["goals"] += goals
        row["rgoals"] += float(goals)
        row["seconds"] += seconds
        row["best"] = max(row["best"], goals)
        row["frames"] += max(0, self._int(frames))
        row["actions"] += max(0, self._int(actions))
        if finished:
            row["finished"] += 1
            row["rfinished"] += 1.0
            if won:
                row["wins"] += 1
                row["rwins"] += 1.0
            else:
                row["losses"] += 1
        style = self._clean_style(playstyle)
        if style:
            styles = self._playstyles.setdefault(mode_id, {})
            srow = styles.setdefault(style, {
                "sessions": 0, "finished": 0, "wins": 0, "losses": 0,
                "goals": 0, "seconds": 0.0, "best": 0, "last_at": 0,
            })
            srow["sessions"] += 1
            srow["goals"] += goals
            srow["seconds"] += seconds
            srow["best"] = max(srow["best"], goals)
            if finished:
                srow["finished"] += 1
                if won:
                    srow["wins"] += 1
                else:
                    srow["losses"] += 1
            srow["last_at"] = int(time.time())
        result = "win" if finished and won else ("loss" if finished else "open")
        self._recent.insert(0, {
            "mode": mode_id, "brawler": brawler_id, "goals": goals,
            "seconds": round(seconds, 1), "at": int(time.time()),
            "result": result, "playstyle": style,
        })
        del self._recent[RECENT_LIMIT:]
        self._save()
        return True

    def note_cadence(self, mode_id: str, seconds) -> bool:
        """Keep the enemy's reload rhythm for this mode, averaged.

        This is the one lesson a single match teaches about every *other*
        match in the same mode: how long a magazine lasts there. Carrying it
        forward means the first push of the next session is timed, not
        guessed.
        """
        if not self.enabled:
            return False
        mode_id = str(mode_id or "").strip().lower()
        value = self._float(seconds)
        if not mode_id or not (TEMPO_MIN <= value <= TEMPO_MAX):
            return False
        old = self._tempo.get(mode_id)
        self._tempo[mode_id] = (value if old is None
                                else old * (1.0 - TEMPO_ALPHA) + value * TEMPO_ALPHA)
        self._save()
        return True

    def cadence_prior(self, mode_id: str):
        """What earlier matches measured, or None when there is nothing."""
        return self._tempo.get(str(mode_id or "").strip().lower())

    def reset(self) -> None:
        self._modes = {}
        self._playstyles = {}
        self._tempo = {}
        self._recent = []
        self._save()

    # ---------- reads ----------
    def bonus(self, mode_id: str, brawler_id: str) -> float:
        """The coach's nudge, in the same 0..1 units as fit_score.

        One edge, two kinds of evidence. A finished match is a win or a loss,
        so the unit is the win rate; before two decided matches the unit is
        goals per session, which is what an open session still teaches. Both
        compare the brawler's newest results with its mode's, and both are
        scaled by the sample, so neither can come from two lucky sessions.
        """
        rows = self._modes.get(mode_id) or {}
        row = rows.get(brawler_id)
        if not row:
            return 0.0
        finished = sum(int(r.get("finished", 0)) for r in rows.values())
        if row["finished"] >= 2 and finished >= 2:
            played = sum(float(r.get("rfinished", 0.0)) for r in rows.values())
            # Evidence that has faded to nothing says nothing, and a brawler
            # whose recent results are all older than that is not a 0% one.
            if row["rfinished"] < 1e-6 or played < 1e-6:
                return 0.0
            recent = sum(float(r.get("rwins", 0.0)) for r in rows.values())
            return _edge(row["rwins"] / row["rfinished"], recent / played,
                         row["finished"])
        # A stopped session teaches goals per session, not a win, and only
        # after the sample below: a three-second match is not a lesson.
        if (row["sessions"] < MIN_SESSIONS
                or row["seconds"] < MIN_EDGE_SECONDS * row["sessions"]):
            return 0.0
        sessions = sum(float(r.get("rsessions", 0.0)) for r in rows.values())
        if row["rsessions"] < 1e-6 or sessions < MIN_SESSIONS:
            return 0.0
        goals = sum(float(r.get("rgoals", 0.0)) for r in rows.values())
        return _edge(row["rgoals"] / row["rsessions"], goals / sessions,
                     row["sessions"], goals=True)

    def evidence(self, mode_id: str, brawler_id: str) -> dict:
        """What the edge is built on, so a card can say what it knows.

        A sample count is not evidence about direction: "coach +4%" on two
        matches is a guess, while "3 of 4 recent" is something the coach can
        point at. `basis` names which unit produced the edge, and `recent` is
        the newest finished results as (wins, counted).
        """
        mode_id = str(mode_id or "").strip().lower()
        brawler_id = str(brawler_id or "").strip().lower()
        rows = self._modes.get(mode_id) or {}
        row = rows.get(brawler_id)
        if not row:
            return {"sessions": 0, "finished": 0, "wins": 0, "losses": 0,
                    "rate": 0.0, "recent": (0, 0), "edge": 0.0,
                    "basis": "none"}
        finished = sum(int(r.get("finished", 0)) for r in rows.values())
        use_wins = row["finished"] >= 2 and finished >= 2
        if use_wins:
            rate = row["rwins"] / row["rfinished"] if row["rfinished"] > 1e-6 else 0.0
        else:
            rate = (row["rgoals"] / row["rsessions"]
                    if row["rsessions"] > 1e-6 else 0.0)
        closed = [item for item in self._recent
                  if item.get("mode") == mode_id
                  and item.get("brawler") == brawler_id
                  and item.get("result") != "open"]
        counted = closed[:EVIDENCE_RECENT]
        hits = sum(1 for item in counted if item.get("result") == "win")
        return {"sessions": row["sessions"], "finished": row["finished"],
                "wins": row["wins"], "losses": row["losses"],
                "rate": rate, "recent": (hits, len(counted)),
                "edge": self.bonus(mode_id, brawler_id),
                "basis": "wins" if use_wins else "goals"}

    def evidence_text(self, mode_id: str, brawler_id: str) -> str:
        """One short line for a card: what the edge is, and on what."""
        data = self.evidence(mode_id, brawler_id)
        if data["basis"] == "none":
            return "no sessions yet"
        edge = data["edge"]
        if data["basis"] == "wins":
            hits, total = data["recent"]
            head = ("%d of %d recent" % (hits, total) if total
                    else "%d finished" % data["finished"])
            span = "%d finished" % data["finished"]
        else:
            head = (("%.1f goals a session over %d"
                     % (data["rate"], data["sessions"]))
                    if data["sessions"] > 1 else "1 session")
            span = "%d session%s" % (data["sessions"],
                                     "" if data["sessions"] == 1 else "s")
        if abs(edge) < 0.005:
            return head + " \u00b7 no edge yet"
        return "%s \u00b7 coach %s on %s" % (head, _percent(edge), span)

    def aggregate(self) -> list:
        """One row per brawler across every mode, best rate first."""
        totals: dict = {}
        for rows in self._modes.values():
            for brawler_id, row in rows.items():
                agg = totals.setdefault(brawler_id, {
                    "id": brawler_id, "sessions": 0, "goals": 0,
                    "seconds": 0.0, "best": 0, "wins": 0, "losses": 0,
                    "finished": 0,
                })
                agg["sessions"] += row["sessions"]
                agg["goals"] += row["goals"]
                agg["seconds"] += row["seconds"]
                agg["best"] = max(agg["best"], row["best"])
                agg["wins"] += row.get("wins", 0)
                agg["losses"] += row.get("losses", 0)
                agg["finished"] += row.get("finished", 0)
        out = []
        for agg in totals.values():
            sessions = agg["sessions"]
            finished = agg["finished"]
            out.append(dict(agg,
                            rate=(agg["goals"] / sessions) if sessions else 0.0,
                            win_rate=(agg["wins"] / finished) if finished else 0.0))
        if any(row["finished"] for row in out):
            out.sort(key=lambda row: (-row["win_rate"], -row["finished"],
                                      -row["rate"], row["id"]))
        else:
            out.sort(key=lambda row: (-row["rate"], -row["goals"], row["id"]))
        return out

    def mode_rows(self, mode_id: str | None = None) -> list:
        """One row per brawler in one mode, or across every mode.

        Lifetime counters with the two rates the coach cards print; `win_rate`
        is None until the first decided match, so a brawler played only in
        open sessions is never shown as a 0% one. Rows with decided matches
        come first, best rate first; open-only brawlers keep the tail.
        """
        totals: dict = {}
        modes = self._modes
        if mode_id is not None:
            key = str(mode_id or "").strip().lower()
            modes = {key: self._modes.get(key, {})}
        for rows in modes.values():
            for brawler_id, row in rows.items():
                agg = totals.setdefault(brawler_id, {
                    "id": brawler_id, "sessions": 0, "goals": 0,
                    "seconds": 0.0, "best": 0, "wins": 0, "losses": 0,
                    "finished": 0,
                })
                for field in ("sessions", "goals", "seconds", "wins",
                              "losses", "finished"):
                    agg[field] += row.get(field, 0)
                agg["best"] = max(agg["best"], row.get("best", 0))
        out = []
        for agg in totals.values():
            sessions = agg["sessions"]
            finished = agg["finished"]
            out.append(dict(
                agg,
                rate=(agg["goals"] / sessions) if sessions else 0.0,
                win_rate=(agg["wins"] / finished) if finished else None,
            ))
        out.sort(key=lambda row: (
            0 if row["finished"] else 1,
            -(row["win_rate"] or 0.0),
            -row["finished"],
            -row["sessions"],
            -row["rate"],
            row["id"],
        ))
        return out

    def recent_rows(self, mode_id: str | None = None, limit: int | None = None,
                    decided_only: bool = False) -> list:
        """The newest sessions first, clean and ready to print or export."""
        out = []
        wanted = str(mode_id or "").strip().lower() if mode_id else None
        for item in self._recent[:RECENT_LIMIT]:
            if wanted and item.get("mode") != wanted:
                continue
            if decided_only and item.get("result") not in ("win", "loss"):
                continue
            out.append({
                "mode": str(item.get("mode") or ""),
                "brawler": str(item.get("brawler") or ""),
                "goals": max(0, self._int(item.get("goals"))),
                "seconds": max(0.0, self._float(item.get("seconds"))),
                "at": max(0, self._int(item.get("at"))),
                "result": item.get("result")
                if item.get("result") in ("win", "loss", "open") else "open",
                "playstyle": self._clean_style(item.get("playstyle")),
            })
        if limit is not None and limit >= 0:
            out = out[:int(limit)]
        return out

    def aggression(self, mode_id: str, brawler_id: str) -> float:
        """A small risk change for the playstyle, from the same result.

        Winning in a mode earns a little more reach; losing makes the bot
        engage closer. It is the same edge the auto pick uses, scaled by
        each side's own limit, so the two can never disagree: a positive
        edge means more reach in both and a negative one less. The playstyle's
        default is 1.0, so no data is a no-op, and the ends are the
        documented ±8%.
        """
        edge = self.bonus(mode_id, brawler_id)
        if abs(edge) < 1e-9:
            return 1.0
        limit = EDGE_MAX if edge > 0 else -EDGE_MIN
        return max(0.92, min(1.08, 1.0 + (edge / limit) * 0.08))

    def playstyle_rows(self, mode_id: str | None = None) -> list:
        """One row per playstyle in a mode, or across every mode."""
        totals: dict = {}
        modes = self._playstyles
        if mode_id is not None:
            key = str(mode_id or "").strip().lower()
            modes = {key: self._playstyles.get(key, {})}
        for _mode, rows in modes.items():
            for name, row in rows.items():
                agg = totals.setdefault(name, {
                    "id": name, "sessions": 0, "finished": 0, "wins": 0,
                    "losses": 0, "goals": 0, "seconds": 0.0,
                    "best": 0, "last_at": 0,
                })
                for field in ("sessions", "finished", "wins", "losses",
                              "goals", "seconds"):
                    agg[field] += row.get(field, 0)
                agg["best"] = max(agg["best"], row.get("best", 0))
                agg["last_at"] = max(agg["last_at"], row.get("last_at", 0))
        out = []
        for row in totals.values():
            finished = row["finished"]
            sessions = row["sessions"]
            out.append(dict(
                row,
                win_rate=(row["wins"] / finished) if finished else None,
                rate=(row["goals"] / sessions) if sessions else 0.0,
            ))
        out.sort(key=lambda row: (
            0 if row["finished"] else 1,
            -(row["win_rate"] or 0.0),
            -row["finished"],
            -row["sessions"],
            -row["rate"],
            row["id"],
        ))
        return out

    def summary(self) -> dict:
        rows = self.aggregate()
        sessions = sum(row["sessions"] for row in rows)
        goals = sum(row["goals"] for row in rows)
        seconds = sum(row["seconds"] for row in rows)
        finished = sum(row["finished"] for row in rows)
        wins = sum(row["wins"] for row in rows)
        losses = sum(row["losses"] for row in rows)
        eligible = [row for row in rows if row["finished"] >= 2]
        if not eligible:
            eligible = [row for row in rows if row["sessions"] >= MIN_SESSIONS]
        best = max(eligible, key=lambda row: (row["win_rate"], row["rate"],
                                              row["goals"])) if eligible else (
            rows[0] if rows else None)
        streak = 0
        for item in self._recent:
            # An early Stop is an open session, not a loss: it must not break a
            # win streak that happened before it.
            if item.get("result") == "open":
                continue
            if item.get("result") != "win":
                break
            streak += 1
        return {
            "sessions": sessions,
            "goals": goals,
            "seconds": seconds,
            "rate": (goals / sessions) if sessions else 0.0,
            "finished": finished,
            "wins": wins,
            "losses": losses,
            "win_rate": (wins / finished) if finished else 0.0,
            "streak": streak,
            "brawlers": rows,
            "playstyles": self.playstyle_rows(None),
            "best": best,
            "recent": [dict(item) for item in self._recent[:RECENT_LIMIT]],
        }


def _percent(edge: float) -> str:
    """An edge as the card prints it: half a point rounds away from zero.

    `round` would turn +0.5% into "+0%", which reads as no edge at all
    while the pick did move.
    """
    points = int(abs(edge) * 100.0 + 0.5)
    return ("-%d%%" % points) if edge < 0.0 else ("+%d%%" % points)


def _edge(estimate: float, average: float, sample: float,
          goals: bool = False) -> float:
    """One rate against the mode's, as an edge in fit_score units.

    The room between the average and the limit is the scale: a mode where
    every brawler wins as often has no room and no edge, and a mode at 50%
    gives a perfect recent record the whole cap. The sample scales all of it
    down, so two matches earn a tenth of what twenty earn.
    """
    if goals:
        # Goals per session has no ceiling: twice the mode's average is
        # already the whole edge, and a brawler that stopped scoring is
        # measured against the same span below it.
        share = (estimate - average) / max(0.5, abs(average))
    elif estimate > average:
        room = 1.0 - average
        share = (estimate - average) / room if room > 1e-6 else 0.0
    elif estimate < average:
        share = (estimate - average) / average if average > 1e-6 else 0.0
    else:
        share = 0.0
    share = max(-1.0, min(1.0, share))
    ramp = max(0.0, min(1.0, float(sample) / FULL_SAMPLE))
    cap = EDGE_MAX if share >= 0.0 else EDGE_MIN
    return max(EDGE_MIN, min(EDGE_MAX, cap * abs(share) * ramp))
