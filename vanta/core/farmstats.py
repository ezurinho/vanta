"""The farm's live session numbers, in one file the overlay can read.

The ledger is the record of finished matches.  This module turns the rows of
the current farm process into the compact snapshot the overlay draws, and
publishes it atomically under `logs/farm-stats.json`.  Nothing is estimated:
a number that the farm did not read is `None` in the snapshot, and the overlay
draws a dash for it.

The tracker also owns the two live values the picker and the HUD read between
matches: the brawler's mastery points and the lobby trophy counter.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

from .brawlers import BY_ID

MASTERY_TARGET = 1000


def brawler_name(value: str | None) -> str:
    """The game's spelling for a ledger id, without guessing a new one."""
    name = str(value or "").strip()
    if not name:
        return ""
    unit = BY_ID.get(name.lower())
    return unit.name if unit is not None else name.replace("_", " ").title()


@dataclass
class FarmSession:
    """One process's farm session, read from its own slice of the ledger."""

    root: str
    ledger: object
    started: float
    start_rows: int | None = None
    brawler: str = ""
    mastery: int | None = None
    mastery_start: int | None = None
    cups: int | None = None
    cups_start: int | None = None
    cups_read: bool = False
    status: str = "playing"
    path: str | None = None
    _last_write: float = -1e9
    _last_payload: str = ""

    def __post_init__(self) -> None:
        self.path = self.path or os.path.join(self.root, "logs", "farm-stats.json")
        rows = list(getattr(self.ledger, "rows", ()))
        if self.start_rows is None:
            # Only this process's matches belong to this session; the ledger
            # may already hold an overnight run's rows.
            self.start_rows = len(rows)
        if rows:
            last = rows[-1]
            self.cups = getattr(last, "trophies_after", None)
            if self.cups is None:
                self.cups = getattr(last, "trophies_before", None)
            self.cups_start = self.cups
            self.brawler = brawler_name(getattr(last, "brawler", ""))

    # ------------------------------------------------------------- live values
    def note_brawler(self, value: str | None) -> None:
        name = brawler_name(value)
        if not name or name == self.brawler:
            return
        self.brawler = name
        # Mastery is per brawler.  A new pick starts a new scale, not the old
        # brawler's number with a new name beside it.
        self.mastery = None
        self.mastery_start = None

    def note_mastery(self, value: int | None) -> None:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return
        if not 0 <= number <= MASTERY_TARGET:
            return
        if self.mastery_start is None:
            self.mastery_start = number
        self.mastery = number

    def note_cups(self, value: int | None) -> None:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return
        if number < 0:
            return
        if self.cups_start is None:
            self.cups_start = number
        self.cups = number
        self.cups_read = True

    def note_status(self, status: str) -> None:
        if status in ("playing", "paused", "stopped"):
            self.status = status

    # --------------------------------------------------------------- snapshot
    def _session_rows(self) -> list:
        rows = list(getattr(self.ledger, "rows", ()))
        return rows[max(0, int(self.start_rows or 0)):]

    def snapshot(self, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else float(now)
        rows = self._session_rows()
        wins = sum(1 for row in rows if getattr(row, "result", "") == "victory")
        losses = sum(1 for row in rows if getattr(row, "result", "") == "defeat")
        decided = wins + losses
        trophies = sum(int(getattr(row, "trophy_delta", 0) or 0)
                       for row in rows)
        kill_rows = [row for row in rows
                     if getattr(row, "kills", None) is not None]
        death_rows = [row for row in rows
                      if getattr(row, "deaths", None) is not None]
        damage_rows = [row for row in rows
                       if getattr(row, "damage", None) is not None]
        kills = sum(int(row.kills) for row in kill_rows)
        deaths = sum(int(row.deaths) for row in death_rows)
        damage = sum(float(row.damage) for row in damage_rows)
        # A panel that has been read but not yet written to the ledger is
        # already on the overlay: the player is looking at that result now.
        current = getattr(self.ledger, "current", None)
        current_panel = bool(current is not None
                             and getattr(current, "panel", False))
        if current_panel:
            kills += int(getattr(current, "kills", 0) or 0)
            deaths += int(getattr(current, "deaths", 0) or 0)
            damage += float(getattr(current, "damage", 0) or 0.0)
        has_kills = bool(kill_rows) or (current_panel
                                        and getattr(current, "kills", None)
                                        is not None)
        has_deaths = bool(death_rows) or (current_panel
                                          and getattr(current, "deaths", None)
                                          is not None)
        has_damage = bool(damage_rows) or (current_panel
                                           and getattr(current, "damage", None)
                                           is not None)
        combat_reads = (len(kill_rows)
                        + (1 if current_panel and has_kills else 0))
        cup_reads = sum(1 for row in rows
                        if getattr(row, "trophy_delta", None) is not None)
        matches = len(rows) + (1 if current is not None else 0)
        session_trophies = None
        if cup_reads:
            session_trophies = trophies
        elif (self.cups_read and self.cups is not None
              and self.cups_start is not None):
            # No completed row carries a delta yet: the lobby counter is the
            # only honest source, and it describes the same session.
            session_trophies = self.cups - self.cups_start
        return {
            "source": "vanta-farm",
            "updated": round(time.time(), 3),
            "started": round(time.time() - max(0.0, now - self.started), 3),
            "status": self.status,
            "brawler": self.brawler,
            "wins": wins,
            "losses": losses,
            "win_rate": (round(100.0 * wins / decided) if decided else 0),
            "trophies": session_trophies,
            "kills": kills if has_kills else None,
            "deaths": deaths if has_deaths else None,
            "damage": round(damage) if has_damage else None,
            "mastery": self.mastery,
            "mastery_start": self.mastery_start,
            "mastery_target": MASTERY_TARGET,
            "cups": self.cups,
            "cups_start": self.cups_start,
            "elapsed": round(max(0.0, now - self.started), 3),
            "matches": matches,
            "combat_reads": combat_reads,
            "cup_reads": cup_reads,
            "decided": decided,
        }

    def write(self, now: float | None = None, *, force: bool = False) -> bool:
        """Publish the snapshot atomically, at most twice a second."""
        now = time.monotonic() if now is None else float(now)
        if not force and now - self._last_write < 0.5:
            return False
        self._last_write = now
        payload = json.dumps(self.snapshot(now), ensure_ascii=False,
                             separators=(",", ":"))
        if payload == self._last_payload and not force:
            return False
        self._last_payload = payload
        folder = os.path.dirname(self.path)
        try:
            os.makedirs(folder, exist_ok=True)
            temporary = self.path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(temporary, self.path)
            return True
        except OSError:
            return False
