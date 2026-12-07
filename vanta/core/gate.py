"""One gate for every combat read: no match, no numbers.

The stage machine owns the answer to "is this a match". Everything that turns
pixels into a combat number consults it: outside `Stage.MATCH`, health, ammo,
the super ring, the clock, the enemies, the walls and the bushes are silent
(`None` or an empty list) and say `no_match`, instead of reporting whatever a
launcher wallpaper happened to look like.

The screen labels (`brawler_select`, `result`, `lobby`) are *evidence* for the
stage, not combat readings, so they keep working outside a match. They have to
earn their name: a label that only scrapes past its thresholds comes back as
`unknown` with `below_threshold`, and the caller can see the confidence and the
numbers that failed.

Readings carry three things: the value, the confidence of the read that
produced it (1.0 read this frame, decays with the age of a hold, 0.0 not
read) and the reason when there is no value (`no_match`, `unreadable`,
`no_ring`, `held`, `geometry_mismatch`). A report that prints only the number
is a report that lies about how much it knows.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# A reading that was made on this frame.
OK = "ok"
# The frame is not a match; the reader did not run.
NO_MATCH = "no_match"
# The reader ran and the pixels did not meet its threshold.
UNREADABLE = "unreadable"
# The evidence was there but under the threshold that would name a screen.
BELOW_THRESHOLD = "below_threshold"
# The super button's ring is not drawn at all (not the same as an empty ring).
NO_RING = "no_ring"
# A field served from the last good read, not from this frame.
HELD = "held"
# The clock probe the stage machine uses to tell a respawn from a result.
STAGE_PROBE = "stage_probe"
# A screen with no evidence for any known menu.
NO_EVIDENCE = "no_evidence"
# The frame does not fit the geometry the run resolved (rotation or resize).
GEOMETRY_MISMATCH = "geometry_mismatch"


def is_match(stage: Any) -> bool:
    """True only for the match stage, however it is spelled.

    `Stage.MATCH`, its `"match"` value, or a literal True. Everything else
    (UNKNOWN, LOBBY, RESULT, None) is not a match, so the combat readers stay
    silent.
    """
    if stage is True:
        return True
    if stage is None:
        return False
    return getattr(stage, "value", stage) == "match"


@dataclass(frozen=True)
class Reading:
    """A value plus how much the reader knows about it."""

    value: float | int | None = None
    confidence: float = 0.0
    reason: str = OK

    @property
    def ok(self) -> bool:
        return self.reason == OK and self.value is not None
