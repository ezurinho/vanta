"""Stage machine: lobby, match, result.

The bot spends most of its life outside a match. A stage machine keeps that
separate from the brain: the playstyle only runs in MATCH, and the menu actions
(play again, queue) come from here.

Detection of the stage itself is a model question; the inputs here are the
signals a detector would provide.
"""
from __future__ import annotations

from enum import Enum


class Stage(str, Enum):
    UNKNOWN = "unknown"
    LOBBY = "lobby"
    MATCH = "match"
    RESULT = "result"


class StageManager:
    def __init__(self, lobby_after: int = 30, leave_after: int | None = None):
        # `lobby_after` counts frames without a player before the *first*
        # conclusion (startup). Leaving a running match needs `leave_after`:
        # a death hides the player for seconds, and treating that as "back to
        # the lobby" froze the bot for the rest of the match.
        self.lobby_after = lobby_after
        self.leave_after = leave_after if leave_after is not None else lobby_after * 10
        self.stage = Stage.UNKNOWN
        self._no_player = 0
        self._was_in_match = False

    @property
    def was_in_match(self) -> bool:
        """A match ran and its result has not been concluded yet.

        The clock probe needs this after the stage leaves `MATCH`: during a
        respawn the bar is gone for a few frames, and the clock still running
        is what tells a respawn from a result.
        """
        return self._was_in_match

    def observe(self, has_player: bool, result_seen: bool = False) -> Stage:
        if has_player:
            self._no_player = 0
            self._was_in_match = True
            self.stage = Stage.MATCH
            return self.stage

        self._no_player += 1
        if result_seen and self._was_in_match:
            self.stage = Stage.RESULT
            return self.stage
        if self.stage == Stage.UNKNOWN and self._no_player >= self.lobby_after:
            self.stage = Stage.LOBBY
        elif self._no_player >= self.leave_after:
            self.stage = Stage.LOBBY
            self._was_in_match = False
        return self.stage

    def command(self) -> str | None:
        """What to press next, if anything."""
        if self.stage == Stage.RESULT:
            return "play_again"
        if self.stage == Stage.LOBBY:
            return "queue"
        return None

    def reset(self) -> None:
        self.stage = Stage.UNKNOWN
        self._no_player = 0
        self._was_in_match = False
