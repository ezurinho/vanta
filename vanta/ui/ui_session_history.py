"""Small in-memory history of the live route.

The match child reports one summary at the end. The window keeps the numbers
it already read: result, average FPS and the time spent before the first
frame. Nothing here invents a match reading from the lobby.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

LOBBY_STUCK_SECONDS = 90


def lobby_alert_seconds(history, now: float,
                        threshold: int = LOBBY_STUCK_SECONDS) -> int | None:
    """The whole seconds to warn about, only while a lobby is still waiting."""
    if history is None or not history.waiting:
        return None
    seconds = history.clock(now)
    return seconds if seconds >= threshold else None


def record_text(translate, wins: int, losses: int,
                rate: float | None) -> str:
    """The card's record line, or its empty state, in the open language."""
    if rate is None:
        return translate("history.live.score.none")
    return translate("history.live.score", wins=wins, losses=losses,
                     rate=round(rate * 100))


def _number(value) -> float:
    """Read a telemetry number without trusting its type."""
    try:
        return max(0.0, float(value or 0.0))
    except (TypeError, ValueError):
        return 0.0


@dataclass(frozen=True)
class LiveSessionEntry:
    at: float
    result: str
    fps: float
    lobby_seconds: float | None
    match_seconds: float


class LiveSessionHistory:
    """Record one live session at a time, newest first.

    The first frame is counted once. A late poll cannot move it, and a
    repeated finish cannot add the same session twice.
    """

    def __init__(self, limit: int = 7):
        self.limit = max(1, int(limit))
        self._rows = []
        self._started_at = None
        self._first_frame_at = None

    @property
    def active(self) -> bool:
        return self._started_at is not None

    @property
    def waiting(self) -> bool:
        """True only before the first frame: a match is not a lobby."""
        return self._started_at is not None and self._first_frame_at is None

    @property
    def rows(self):
        return list(self._rows)

    def start(self, now: float) -> bool:
        if self._started_at is not None:
            return False
        self._started_at = float(now)
        self._first_frame_at = None
        return True

    def first_frame(self, now: float) -> bool:
        """Count the first real frame once. An early frame is ignored."""
        if self._started_at is None or self._first_frame_at is not None:
            return False
        if float(now) < self._started_at:
            return False
        self._first_frame_at = float(now)
        return True

    def clock(self, now: float) -> int:
        """Whole seconds since start, independent of how late a poll runs."""
        if self._started_at is None:
            return 0
        return max(0, int(float(now) - self._started_at))

    def finish(self, now: float, *, result: str, fps: float,
               match_seconds: float = 0.0, at: float | None = None):
        """Close the session. `now` is monotonic; `at` is the wall clock.

        The row shows a clock time, so it needs a wall-clock stamp: the
        monotonic clock has no defined reference point and formatting it
        reads as a 1970 date. The intervals keep using `now`.
        """
        if self._started_at is None:
            return None
        lobby = (max(0.0, self._first_frame_at - self._started_at)
                 if self._first_frame_at is not None else None)
        entry = LiveSessionEntry(
            at=float(time.time() if at is None else at),
            result=str(result or "open"),
            fps=_number(fps),
            lobby_seconds=lobby,
            match_seconds=_number(match_seconds),
        )
        self._rows.insert(0, entry)
        del self._rows[self.limit:]
        self._started_at = None
        self._first_frame_at = None
        return entry

    def average_lobby(self) -> float | None:
        values = [row.lobby_seconds for row in self._rows
                  if row.lobby_seconds is not None]
        return sum(values) / len(values) if values else None

    def record(self):
        """Wins, losses and the rate over decided matches only.

        A failed launch or a manual stop is not a loss: it has no opponent
        result. The card says "no closed results" until a match decides one.
        """
        wins = sum(1 for row in self._rows if row.result == "win")
        losses = sum(1 for row in self._rows if row.result == "loss")
        decided = wins + losses
        return wins, losses, (wins / decided if decided else None)
