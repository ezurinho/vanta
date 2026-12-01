"""Auto pick: the brawler the mode asks for, with no dead ends.

The other bots walk a screen and try to tap a card; when the list does not
open, the search is ignored or the grid moves, they stall or lock the wrong
one. This layer never looks at a screen: it ranks the roster against the
mode's needs, and every choice is a valid roster id. Auto off is the only
override; otherwise a pin wins, and an unknown pin falls back to the best fit
instead of leaving the bot stuck.
The displayed percentage is absolute: it is the share of the mode's weights the
brawler covers, not its rank against the other 35. A low number is said out loud
instead of being stretched to 100%.

The score is a dot product, so the card can say why: the same weights that
ranked the brawler are printed as its reasons.
"""
from __future__ import annotations

from dataclasses import dataclass

from .brawlers import ROSTER, TRAIT_LABEL, Brawler, fit_score, needs_for

DEFAULT_BRAWLER = "bull"


@dataclass(frozen=True)
class Pick:
    brawler: Brawler
    match: int
    reasons: tuple = ()
    pinned: bool = False
    manual: bool = False

    @property
    def confident(self) -> bool:
        return self.match >= 50

    @property
    def id(self) -> str:
        return self.brawler.id

    @property
    def name(self) -> str:
        return self.brawler.name

    @property
    def why(self) -> str:
        return "  \u00b7  ".join(self.reasons)


def reasons_for(brawler: Brawler, mode_id: str, limit: int = 2) -> tuple:
    needs = needs_for(mode_id)
    scored = []
    for trait, weight in needs.items():
        value = weight * brawler.trait(trait)
        if value > 0.02:
            scored.append((value, TRAIT_LABEL.get(trait, trait)))
    scored.sort(key=lambda row: -row[0])
    out = []
    for _, label in scored:
        if label not in out:
            out.append(label)
        if len(out) >= limit:
            break
    return tuple(out)


class Picker:
    """Rank once per mode; every pick is a valid roster entry."""

    def __init__(self, roster=ROSTER):
        self.roster = tuple(roster)
        self.by_id = {b.id: b for b in self.roster}
        self._rank: dict = {}
        self._fit: dict = {}

    def ranked(self, mode_id: str) -> list:
        """[(match %, raw score, brawler)] best first. The % is absolute."""
        if mode_id not in self._rank:
            rows = sorted(((fit_score(b, mode_id), b) for b in self.roster),
                          key=lambda row: (-row[0], row[1].name.lower()))
            self._rank[mode_id] = [(round(100.0 * score), score, brawler)
                                   for score, brawler in rows]
            self._fit[mode_id] = {b.id: match for match, _score, b in self._rank[mode_id]}
        return self._rank[mode_id]

    def best(self, mode_id: str):
        rows = self.ranked(mode_id)
        return rows[0] if rows else None

    def match_for(self, brawler_id: str, mode_id: str) -> int:
        self.ranked(mode_id)
        return self._fit.get(mode_id, {}).get(brawler_id, 0)

    def alternatives(self, mode_id: str, limit: int = 3, skip: str = "") -> list:
        return [row for row in self.ranked(mode_id) if row[2].id != skip][:limit]

    def choose(self, mode_id: str, *, pinned: str = "", auto: bool = True) -> Pick:
        """The pick for this mode. Auto off means Bull; a pin only applies on."""
        if not auto:
            brawler = self.by_id.get(DEFAULT_BRAWLER) or self.roster[0]
            return Pick(brawler, self.match_for(brawler.id, mode_id),
                        ("manual pick",), manual=True)
        if pinned and pinned in self.by_id:
            brawler = self.by_id[pinned]
            return Pick(brawler, self.match_for(pinned, mode_id),
                        ("pinned by you",), pinned=True)
        match, _score, brawler = self.best(mode_id)
        return Pick(brawler, match, reasons_for(brawler, mode_id))
