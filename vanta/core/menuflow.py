"""The small menu graph the farm cycle follows.

Each node names the screen, the evidence that identifies it, the one action
that may leave it, and the node that action should produce.  A node with
``action=None`` is a waiting room: the game owns the timer, so a tap would
cancel it.  The cycle never taps a point that the frame did not prove.

The graph is deliberately data, not a second state machine.  ``FarmCycle``
still owns deadlines, confirmation and recovery; this module only answers
"what is this screen and what is the next safe step".
"""
from __future__ import annotations

from dataclasses import dataclass

from .fullauto import Screen


@dataclass(frozen=True)
class MenuNode:
    screen: Screen
    name: str
    evidence: str
    action: str | None
    next_screen: Screen | None


MENU_GRAPH = (
    MenuNode(Screen.LOBBY, "lobby",
             "lobby template + yellow PLAY control", "play",
             Screen.BRAWLER_SELECT),
    MenuNode(Screen.EVENT_SELECT, "event_select",
             "wide event card with a measured Continue/Play control",
             "event_continue", Screen.BRAWLER_SELECT),
    MenuNode(Screen.BRAWLER_SELECT, "brawler_select",
             "measured SELECT button under the portrait grid",
             "pick_confirm", Screen.COUNTDOWN),
    MenuNode(Screen.MATCHMAKING, "matchmaking",
             "Players found N/6 template", None, Screen.COUNTDOWN),
    MenuNode(Screen.COUNTDOWN, "countdown",
             "six portraits, VS and the starts-in label", None,
             Screen.MATCH),
    MenuNode(Screen.MATCH, "in_match",
             "player bar or the measured match HUD", None, Screen.RESULT),
    MenuNode(Screen.RESULT, "result",
             "VICTORY/DEFEAT title with a wide Continue control",
             "continue_result", Screen.LOBBY),
    MenuNode(Screen.OFFER, "offer",
             "shop/pass/battle-card page: no combat input", "back_to_lobby",
             Screen.LOBBY),
)

_BY_SCREEN = {node.screen: node for node in MENU_GRAPH}


def node_for(screen: Screen) -> MenuNode | None:
    """The graph node for a screen, or None when the screen is not a menu."""
    return _BY_SCREEN.get(screen)


def action_for(screen: Screen) -> str | None:
    """The only graph action for a screen; None means wait or no menu tap."""
    node = node_for(screen)
    return None if node is None else node.action


def next_screen(screen: Screen) -> Screen | None:
    node = node_for(screen)
    return None if node is None else node.next_screen


def evidence(screen: Screen) -> str:
    node = node_for(screen)
    return "" if node is None else node.evidence


RANKED_REQUIRED_LEVEL = 11


def mode_guard(text: str, brawler_level: int | None = None,
               required: int = RANKED_REQUIRED_LEVEL) -> str:
    """Whether the lobby mode can be played with this account.

    Ranked needs a level 11 brawler.  The lobby does not show the chosen
    brawler's level, so an unknown level must not be trusted for Ranked: the
    cycle would otherwise press PLAY and loop through a draft it cannot
    finish.  Any mode whose label is not Ranked passes; an empty label passes,
    because a failed OCR must not stop a normal match.
    """
    lowered = (text or "").lower()
    if "ranked" not in lowered:
        return "play"
    if brawler_level is not None and brawler_level >= required:
        return "play"
    return "blocked"
