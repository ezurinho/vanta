"""The farm's live session numbers, in one file the overlay can read.

The ledger is the record of finished matches.  This module turns the rows of
the current farm process into the compact snapshot the overlay draws, and
publishes it atomically under `logs/farm-stats.json`.  Nothing is estimated:
a number that the farm did not read is `None` in the snapshot, and the overlay
draws a dash for it.

The tracker also owns the live values the picker and the HUD read between
matches: the account's trophy total, each brawler's trophy count and the
picked brawler's mastery points.  The trophy total and the brawler counts are
separate fields on purpose: they come from different screens and neither may
stand in for the other.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from .brawlers import BY_ID
from .ocr import brawler_key

MASTERY_TARGET = 1000


def brawler_name(value: str | None) -> str:
    """The game's spelling for a ledger id, without guessing a new one."""
    name = str(value or "").strip()
    if not name:
        return ""
    unit = BY_ID.get(name.lower())
    return unit.name if unit is not None else name.replace("_", " ").title()


def stats_paths() -> list:
    """Where the live farm writes its stats: app data, then a checkout."""
    from .resources import base_dir, logs_dir

    return [os.path.join(logs_dir(), "farm-stats.json"),
            os.path.join(base_dir(), "logs", "farm-stats.json")]


def read_grid_trophies(paths=None) -> dict:
    """The last known grid trophies from the newest readable stats file.

    The live farm writes `brawler_trophies_map` into `farm-stats.json`.
    A missing or broken file is skipped, never guessed.
    """
    candidates = []
    for path in (stats_paths() if paths is None else paths) or ():
        try:
            stamp = os.path.getmtime(path)
        except OSError:
            continue
        candidates.append((stamp, str(path)))
    for _stamp, path in sorted(candidates, reverse=True):
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        values = data.get("brawler_trophies_map")
        if not isinstance(values, dict):
            continue
        known = {}
        for name, value in values.items():
            if isinstance(value, bool):
                continue
            try:
                count = int(value)
            except (TypeError, ValueError):
                continue
            clean = str(name or "").strip().lower()
            if clean and count >= 0:
                known[clean] = count
        if known:
            return known
    return {}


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
    # The collection grid's per-brawler counts, `{roster id: trophies}`.
    grid_trophies: dict = field(default_factory=dict)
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
            # The name is safe to carry over; the cups are not.  Older rows
            # stored the power-point counter in that column, so seeding the
            # session start from them would print one fake jump.
            self.brawler = brawler_name(getattr(rows[-1], "brawler", ""))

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

    def note_grid_trophies(self, values) -> None:
        """Keep the grid counts that a full pass agreed on."""
        if not isinstance(values, dict):
            return
        clean = {}
        for name, value in values.items():
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            key = brawler_key(name)
            if key and 0 <= number <= 100000:
                clean[key] = number
        if clean:
            self.grid_trophies.update(clean)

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
        # The session's trophies are one subtraction, not a sum of per-match
        # readings: the total at the start and the total now.  A fall of the
        # account total is a negative number and the card shows it that way.
        session_trophies = None
        if (self.cups_read and self.cups is not None
                and self.cups_start is not None):
            session_trophies = self.cups - self.cups_start
        brawler_trophies = None
        if self.grid_trophies and self.brawler:
            brawler_trophies = self.grid_trophies.get(
                brawler_key(self.brawler))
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
            "trophies_total": self.cups,
            "trophies_total_start": self.cups_start,
            "brawler_trophies": brawler_trophies,
            "brawler_trophies_map": dict(self.grid_trophies),
            # `cups` is the older name for the same account total; both
            # keys carry one value, never a second reading.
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
