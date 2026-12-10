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

    def observe(self, has_player: bool, result_seen: bool = False,
                lobby_seen: bool = False,
                match_seen: bool | None = None) -> Stage:
        # A lobby that is actually on screen wins over any frame counter.  A
        # live run at 1.4 fps counted 300 frames as ten seconds; it was 3.5
        # minutes, and the bot stayed "in a match" in the lobby.  The caller
        # that can name the lobby must pass it, not wait for a timeout.
        # A named lobby wins when the caller also proved that this is not a
        # match (match_seen is False).  With no proof argument this keeps the
        # old rule: a player bar beats a lobby label, because a real match can
        # read as the lobby at one frame.
        if lobby_seen and (not has_player or match_seen is False):
            self._no_player = 0
            self._was_in_match = False
            self.stage = Stage.LOBBY
            return self.stage
        if match_seen is not None:
            # The live route can prove a match from several frame signals.
            # When it cannot, a player detector hit is not a match: menu art
            # fires it, and the HUD then invents health from a menu bar.
            if match_seen:
                self._no_player = 0
                self._was_in_match = True
                self.stage = Stage.MATCH
                return self.stage
            self._no_player += 1
            if result_seen and self._was_in_match:
                self.stage = Stage.RESULT
                return self.stage
            self.stage = Stage.UNKNOWN
            return self.stage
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
