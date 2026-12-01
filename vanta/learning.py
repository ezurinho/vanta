"""What the bot learned from the sessions it actually played.

The sandbox has a real finish: a match ends on its win condition or the clock,
and that is a win or a loss. An early **Stop** is an open session, not a fake
loss. From that it produces two honest things:

* a coach view: sessions, goals, wins, win rate and recent form per brawler;
* a small edge for the auto pick, plus a ±8% risk tune for the playstyle. A
  brawler above its mode's win rate gets a nudge only when the base match is
  already close; open sessions fall back to goals after a 15 s sample.

The edge is deliberately small and gated on a sample. A two-session streak
must not bench the brawler the mode needs; it can only break a near-tie. The
percentage shown on the Brawlers page remains the absolute mode match.
"""
from __future__ import annotations

import json
import os
import time

from .resources import app_data_dir

VERSION = 1
MIN_SESSIONS = 2
MIN_SECONDS = 3.0
MIN_EDGE_SECONDS = 15.0
RECENT_LIMIT = 25
# The enemy's reload rhythm, averaged across matches. A value outside this
# range is a broken read, not a tempo worth carrying into the next match.
TEMPO_MIN = 0.20
TEMPO_MAX = 4.00
TEMPO_ALPHA = 0.4
EDGE_PER_GOAL = 0.025
EDGE_PER_WIN = 0.12
EDGE_MAX = 0.06
EDGE_MIN = -0.04


class Learning:
    """Per-mode, per-brawler results, persisted as one small JSON file."""

    def __init__(self, path: str | None = None, enabled: bool = True):
        self.enabled = bool(enabled)
        self.path = path or os.path.join(app_data_dir(), "learning.json")
        self._modes: dict = {}
        self._tempo: dict = {}
        self._recent: list = []
        if self.enabled:
            self._load()

    # ---------- disk ----------
    def _load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as fh:
                stored = json.load(fh)
        except (OSError, ValueError):
            return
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
                if (isinstance(mode_id, str) and isinstance(brawler_id, str)
                        and mode_id and brawler_id and seconds >= MIN_SECONDS):
                    self._recent.append({
                        "mode": mode_id, "brawler": brawler_id,
                        "goals": max(0, goals), "seconds": seconds,
                        "at": self._int(item.get("at")) or int(time.time()),
                        "result": result,
                    })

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
        return {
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

    def _save(self) -> None:
        if not self.enabled:
            return
        tmp = self.path + ".tmp"
        payload = {"version": VERSION, "modes": self._modes,
                   "tempo": self._tempo, "recent": self._recent[:RECENT_LIMIT]}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass

    # ---------- writes ----------
    def record(self, mode_id: str, brawler_id: str, goals: int, seconds: float,
               frames: int = 0, actions: int = 0, *, finished: bool = False,
               won: bool = False) -> bool:
        """Remember a finished session. Too-short sessions teach nothing."""
        if not self.enabled:
            return False
        mode_id = str(mode_id or "").strip().lower()
        brawler_id = str(brawler_id or "").strip().lower()
        seconds = self._float(seconds)
        goals = max(0, self._int(goals))
        if not mode_id or not brawler_id or seconds < MIN_SECONDS:
            return False
        row = self._modes.setdefault(mode_id, {}).setdefault(
            brawler_id, {"sessions": 0, "goals": 0, "seconds": 0.0,
                         "best": 0, "frames": 0, "actions": 0,
                         "wins": 0, "losses": 0, "finished": 0})
        row["sessions"] += 1
        row["goals"] += goals
        row["seconds"] += seconds
        row["best"] = max(row["best"], goals)
        row["frames"] += max(0, self._int(frames))
        row["actions"] += max(0, self._int(actions))
        if finished:
            row["finished"] += 1
            if won:
                row["wins"] += 1
            else:
                row["losses"] += 1
        result = "win" if finished and won else ("loss" if finished else "open")
        self._recent.insert(0, {
            "mode": mode_id, "brawler": brawler_id, "goals": goals,
            "seconds": round(seconds, 1), "at": int(time.time()),
            "result": result,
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
        self._tempo = {}
        self._recent = []
        self._save()

    # ---------- reads ----------
    def bonus(self, mode_id: str, brawler_id: str) -> float:
        """The coach's nudge, in the same 0..1 units as fit_score."""
        rows = self._modes.get(mode_id) or {}
        row = rows.get(brawler_id)
        if not row:
            return 0.0
        # A finished sandbox match is a stronger signal than a stopped one.
        played = sum(int(r.get("finished", 0)) for r in rows.values())
        if row["finished"] >= 2 and played >= 2:
            wins = sum(int(r.get("wins", 0)) for r in rows.values())
            rate = row["wins"] / row["finished"]
            edge = (rate - wins / played) * EDGE_PER_WIN
            return max(EDGE_MIN, min(EDGE_MAX, edge))
        if (row["sessions"] < MIN_SESSIONS
                or row["seconds"] < MIN_EDGE_SECONDS * row["sessions"]):
            return 0.0
        total_sessions = sum(int(r.get("sessions", 0)) for r in rows.values())
        total_goals = sum(int(r.get("goals", 0)) for r in rows.values())
        if total_sessions < MIN_SESSIONS:
            return 0.0
        average = total_goals / total_sessions
        rate = row["goals"] / row["sessions"]
        edge = (rate - average) * EDGE_PER_GOAL
        return max(EDGE_MIN, min(EDGE_MAX, edge))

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

    def aggression(self, mode_id: str, brawler_id: str) -> float:
        """A small risk change for the playstyle, from the same result.

        Winning in a mode earns a little more reach; losing makes the bot
        engage closer. The playstyle's default is 1.0, so no data is a no-op.
        """
        edge = self.bonus(mode_id, brawler_id)
        if abs(edge) < 1e-9:
            return 1.0
        return max(0.92, min(1.08, 1.0 + (edge / EDGE_MAX) * 0.08))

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
            "best": best,
            "recent": [dict(item) for item in self._recent[:RECENT_LIMIT]],
        }
