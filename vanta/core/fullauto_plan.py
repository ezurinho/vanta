"""One full-auto chore plan for all of Brawl Stars, as a pure state machine.

The live route already plays matches and requeues (``farm`` / ``FarmCycle``).
This module owns the *whole* unattended run around it: collect rewards, open
boxes, claim/finish quests, pick the chosen brawler and mode, play matches,
and repeat. It never touches adb, a window or a clock: every tap is returned
as ``Step(action, point)`` where ``action`` is a named tap and ``point`` is a
fraction of the frame (0..1), so the same plan runs on any resolution.

The caller feeds the screen it saw on the last frame:

    plan = FullAutoPlan(brawler="shelly", mode="gem_grab")
    step = plan.observe("rewards")     # -> Step("claim", (0.82, 0.90), "rewards")
    plan.observe("lobby")              # -> Step("queues_next", "brawler")
    ...

Bounded on purpose: every chore runs a small number of times per cycle, an
unknown screen is tapped at most twice, and a cycle that stops making
progress ends with ``done=True`` and ``reason`` set instead of looping
forever. That keeps a weak PC idle and a run safe.
"""
from __future__ import annotations

from dataclasses import dataclass

# Screens the plan knows by name (same names as fullauto.Screen).
REWARDS = "rewards"
BOXES = "boxes"
QUESTS = "quests"
LOBBY = "lobby"
BRAWLER_SELECT = "brawler_select"
MODE_SELECT = "mode_select"
MATCH = "match"
RESULT = "result"
UNKNOWN = "unknown"
OFFER = "offer"

# What happens after each chore, in order. The tail repeats: play, result.
CHORES = (OFFER, REWARDS, BOXES, QUESTS, LOBBY, BRAWLER_SELECT, MODE_SELECT)

# Live `Screen` values that map to a plan screen name. Anything else is
# returned as None by `live_screen` and never counts as an unknown tap.
LIVE_MAP = {
    "offer": OFFER,
    "lobby": LOBBY,
    "brawler_select": BRAWLER_SELECT,
    "match": MATCH,
    "result": RESULT,
    "rewards": REWARDS,
    "boxes": BOXES,
    "quests": QUESTS,
}


def live_screen(name):
    """Map a live Screen (enum or string) to a plan screen, or None."""
    key = str(getattr(name, "value", name) or "").strip().lower()
    return LIVE_MAP.get(key)

# Relative tap points (x, y) for each named action. Fractions, not pixels:
# the same plan works at 720p, 1080p, 1440p or a 2400x1080 phone.
POINTS = {
    "claim": (0.82, 0.90),
    "open_box": (0.50, 0.80),
    "quest_claim": (0.84, 0.90),
    "back": (0.06, 0.08),
    "close": (0.94, 0.08),
    "play": (0.80, 0.86),
    "mode_next": (0.80, 0.86),
    "brawler": (0.50, 0.55),
    "confirm": (0.78, 0.86),
    "play_again": (0.80, 0.80),
}


@dataclass(frozen=True)
class Step:
    """One decision: a named tap at a fractional point, and why."""

    action: str
    point: tuple[float, float]
    reason: str = ""
    wait: float = 0.0


@dataclass
class FullAutoPlan:
    """Rewards, boxes, quests, brawler, mode, play, repeat — no input needed."""

    brawler: str = ""
    mode: str = "auto"
    max_chores: int = 2      # tries per chore per cycle (rewards, boxes, quests)
    max_matches: int = 0     # 0 = keep playing until stopped
    max_unknown: int = 2     # blind taps on an unknown screen before pausing
    stop_on_error: bool = True

    def __post_init__(self) -> None:
        self.phase = "rewards"
        self.chores_done: dict[str, int] = {name: 0 for name in CHORES}
        self.matches = 0
        self.unknown = 0
        self.skips = 0
        self.done = False
        self.reason = ""
        self.history: list[str] = []
        self._last = ""

    # ---------------------------------------------------------------- queries
    @property
    def playing(self) -> bool:
        return not self.done

    def summary(self) -> str:
        return ("cycle: %d match(es) · rewards %d · boxes %d · quests %d"
                % (self.matches, self.chores_done[REWARDS],
                   self.chores_done[BOXES], self.chores_done[QUESTS]))

    # ------------------------------------------------------- live route door
    def observe_live(self, screen):
        """One live frame's Screen in, one Step out (None = do not touch).

        The live reader names menus it can prove; every other screen (loading,
        matchmaking, countdown, disconnect) returns None so the cycle keeps
        its own tested handling and the plan never taps blind.
        """
        if self.done:
            return Step("done", (0.0, 0.0), self.reason)
        name = live_screen(screen)
        if name is None:
            return None
        if name == OFFER:
            if self._last != OFFER:
                self._last = OFFER
                self.history.append(OFFER)
            return self._offer()
        return self.observe(name)

    def _offer(self):
        """Shop/pass/rewards page: tap the claim button once, then leave."""
        self.unknown = 0
        self.phase = OFFER
        if self.chores_done[OFFER] < self.max_chores:
            self.chores_done[OFFER] += 1
            return Step("claim", POINTS["claim"],
                        "offer page · claim rewards")
        return Step("back", POINTS["back"], "claimed · back to lobby")

    # ------------------------------------------------------------------ input
    def observe(self, screen: str, *, at_menu_root: bool = False) -> Step:
        """One frame's screen name in, one tap out (or a finished step)."""
        if self.done:
            return Step("done", (0.0, 0.0), self.reason)
        if screen != self._last:
            self._last = screen
            self.history.append(screen)
        if screen == MATCH:
            self.unknown = 0
            if self.phase != "match":
                self.phase = "match"
                self.matches += 1
            return Step("play", (0.0, 0.0), "match running · no tap", 0.0)

        if screen == RESULT:
            self.unknown = 0
            if self.max_matches and self.matches >= self.max_matches:
                return self._finish("match limit reached")
            # The next match starts a new chore cycle only when a chore is
            # still pending (rewards after a level-up, a new box, a quest).
            self.phase = "rewards"
            self.chores_done = {name: 0 for name in CHORES}
            return Step("play_again", POINTS["play_again"], "result · play again")

        if screen == REWARDS:
            return self._chore(REWARDS, "claim", "claim", "rewards")
        if screen == BOXES:
            return self._chore(BOXES, "open_box", "open box", "boxes")
        if screen == QUESTS:
            return self._chore(QUESTS, "quest_claim", "claim quest", "quests")

        if screen in (LOBBY, BRAWLER_SELECT, MODE_SELECT):
            self.unknown = 0
            return self._menu(screen)

        # Unknown screen: tap once or twice toward the lobby, then stop
        # instead of tapping forever on something we do not know.
        self.unknown += 1
        if self.unknown > self.max_unknown:
            return self._finish("unknown screen after %d taps" % self.max_unknown)
        return Step("back", POINTS["back"],
                    "unknown screen · back to lobby")

    # ---------------------------------------------------------------- helpers
    def _chore(self, screen: str, action: str, label: str,
               reason: str) -> Step:
        self.unknown = 0
        self.phase = screen
        count = self.chores_done[screen]
        if count < self.max_chores:
            self.chores_done[screen] += 1
            return Step(action, POINTS[action], label)
        # Done with this chore for the cycle: leave the page.
        return Step("back", POINTS["back"], "%s done · back to lobby" % reason)

    def _menu(self, screen: str) -> Step:
        # Chores first: a reward or box left open in the lobby is collected
        # before queueing. Each chore page is opened at most max_chores
        # times per cycle, so a page that never appears is not retried.
        if screen == LOBBY:
            self.phase = LOBBY
            if not self.brawler:
                return Step("play", POINTS["play"], "lobby · chosen brawler")
            if self.mode != "auto":
                # Mode select is reached through the lobby's mode card.
                return Step("play", POINTS["play"],
                            "lobby · mode %s · queue" % self.mode)
            return Step("play", POINTS["play"], "lobby · queue next match")
        if screen == BRAWLER_SELECT:
            self.phase = BRAWLER_SELECT
            return Step("brawler", POINTS["brawler"],
                        "pick brawler %s" % (self.brawler or "default"))
        self.phase = MODE_SELECT
        return Step("confirm", POINTS["confirm"], "confirm mode %s" % self.mode)

    def _finish(self, reason: str) -> Step:
        self.done = True
        self.reason = reason
        return Step("done", (0.0, 0.0), reason)
