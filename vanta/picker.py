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

A learned edge can break a close call after a brawler has scored above the
mode's average; it never changes the percentage on the card. The edge carries
its own evidence (`Pick.evidence`, from the coach), so the card can say
"3 of 4 recent" next to what it moved.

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
    learned: int = 0
    # What the learned edge is built on: "3 of 4 recent · coach +4% on 4
    # finished". Empty without a coach or without evidence, so the card can
    # leave it out instead of printing "0 of 0".
    evidence: str = ""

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
        parts = list(self.reasons)
        if self.evidence:
            parts.append(self.evidence)
        return "  \u00b7  ".join(parts)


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
    """Rank the roster; every pick is a valid roster entry."""

    def __init__(self, roster=ROSTER):
        self.roster = tuple(roster)
        self.by_id = {b.id: b for b in self.roster}

    def ranked(self, mode_id: str, learning=None) -> list:
        """[(match %, raw score, brawler)] best first. The % is absolute."""
        rows = []
        for brawler in self.roster:
            score = fit_score(brawler, mode_id)
            edge = _bonus(learning, mode_id, brawler.id)
            rows.append((score, edge, brawler))
        # The edge only reorders; the percentage returned is still the match.
        rows.sort(key=lambda row: (-(row[0] + row[1]), -row[0],
                                   row[2].name.lower()))
        return [(round(100.0 * score), score, brawler)
                for score, _edge, brawler in rows]

    def best(self, mode_id: str, learning=None):
        rows = self.ranked(mode_id, learning)
        return rows[0] if rows else None

    def match_for(self, brawler_id: str, mode_id: str, learning=None) -> int:
        for match, _score, brawler in self.ranked(mode_id, learning):
            if brawler.id == brawler_id:
                return match
        return 0

    def alternatives(self, mode_id: str, limit: int = 3, skip: str = "",
                     learning=None) -> list:
        return [row for row in self.ranked(mode_id, learning)
                if row[2].id != skip][:limit]

    def choose(self, mode_id: str, *, pinned: str = "", auto: bool = True,
               learning=None) -> Pick:
        """The pick for this mode. Auto off means Bull; a pin only applies on."""
        if not auto:
            brawler = self.by_id.get(DEFAULT_BRAWLER) or self.roster[0]
            return Pick(brawler, self.match_for(brawler.id, mode_id),
                        ("manual pick",), manual=True)
        if pinned and pinned in self.by_id:
            brawler = self.by_id[pinned]
            return Pick(brawler, self.match_for(pinned, mode_id),
                        ("pinned by you",), pinned=True,
                        learned=round(100.0 * _bonus(learning, mode_id, pinned)),
                        evidence=_evidence(learning, mode_id, pinned))
        match, _score, brawler = self.best(mode_id, learning)
        return Pick(brawler, match, reasons_for(brawler, mode_id),
                    learned=round(100.0 * _bonus(learning, mode_id, brawler.id)),
                    evidence=_evidence(learning, mode_id, brawler.id))


def _bonus(learning, mode_id: str, brawler_id: str) -> float:
    """The coach's edge, or zero when there is no learning layer."""
    if learning is None:
        return 0.0
    try:
        return float(learning.bonus(mode_id, brawler_id))
    except (AttributeError, TypeError, ValueError):
        return 0.0


def _evidence(learning, mode_id: str, brawler_id: str) -> str:
    """The coach's one-line evidence, or '' when it has none to give.

    The evidence is optional on purpose: a learning layer written before it
    existed has no `evidence_text`, and a pick must still work with it. A
    coach that has never seen this brawler has nothing to say, and "no
    sessions yet" under the reasons is noise, not evidence.
    """
    reader = getattr(learning, "evidence_text", None)
    if reader is None:
        return ""
    basis = getattr(learning, "evidence", None)
    try:
        if basis is not None and str(basis(mode_id, brawler_id).get("basis")) == "none":
            return ""
    except (AttributeError, TypeError, ValueError):
        pass
    try:
        return str(reader(mode_id, brawler_id) or "").strip()
    except (AttributeError, TypeError, ValueError):
        return ""
