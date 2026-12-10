"""A local per-match combat report.

The report answers what a win/loss column cannot: how many dodge decisions
were made, how many cleared the shell that caused them, how many supers were
fired with a real chance to hit, and which deaths were avoidable.

Nothing here captures a frame, reads the game or writes over the network.
The caller feeds one decision per frame; `write` stores a local JSON.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass

VERSION = 1


@dataclass(frozen=True)
class CombatReportConfig:
    """Windows and thresholds the caller cannot tune per call."""

    # A death is avoidable only when a shell was a threat shortly before it.
    grace_ms: float = 800.0
    # The same floor the super policy uses; a shot below it is wasted.
    super_min_chance: float = 0.60


def _number(value, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


class CombatReporter:
    """Counts one match's combat decisions from the caller's events."""

    def __init__(self, config: CombatReportConfig | None = None):
        self.config = config or CombatReportConfig()
        self.events: list[dict] = []
        self.frames = 0
        self.decisions = 0
        self.dodges_clear = 0
        self.dodges_blocked = 0
        self.dodges_late = 0
        self.supers_ready_frames = 0
        self.supers_fired = 0
        self.supers_wasted = 0
        self.deaths = 0
        self.avoidable_deaths = 0
        self.max_threats = 0
        self._threat_total = 0
        self._targets: set = set()
        self._last_target = None
        self._last_threat_at: float | None = None
        self._last_dodge_clear = False
        self._last_hp: float | None = None
        self._dodge_at: float | None = None
        self._awaiting_hp = False
        self.dodges_impact = 0
        self.dodges_clear_impact = 0
        self._now = 0.0
        self._index = 0
        self._finished = False

    # ------------------------------------------------------------- one frame
    def begin_frame(self, now: float, index: int) -> None:
        self._now = _number(now)
        self._index = int(index)
        self.frames += 1

    def observe_threats(self, count: int) -> None:
        count = max(0, int(count))
        self._threat_total += count
        self.max_threats = max(self.max_threats, count)
        if count:
            self._last_threat_at = self._now

    def record_target(self, target_id, score) -> None:
        if target_id is not None:
            self._targets.add(str(target_id))
            self._last_target = target_id
        self._event("target", target=target_id, score=_number(score))

    def record_dodge(self, direction, *, cleared: bool,
                     blocked: bool = False, late: bool = False) -> None:
        """One dodge decision; only a cleared step counts as good."""
        self.decisions += 1
        if cleared:
            self.dodges_clear += 1
            self._last_dodge_clear = True
        else:
            if late:
                self.dodges_late += 1
            else:
                # A blocked step and a search with no safe step are the same
                # outcome for the report: the body did not clear the line.
                self.dodges_blocked += 1
            self._last_dodge_clear = False
        self._dodge_at = self._now
        self._awaiting_hp = True
        self._event(
            "dodge", cleared=bool(cleared), blocked=bool(blocked),
            late=bool(late),
            direction=None if direction is None else [_number(direction[0]),
                                                     _number(direction[1])])

    def record_super(self, fired: bool, chance, era=None) -> None:
        """One frame where the super was ready and the policy answered.

        `chance` is the policy's hit probability for this frame; `fired`
        says whether the super was spent. A spend below `super_min_chance`
        or with no real target is wasted.
        """
        self.supers_ready_frames += 1
        value = None if chance is None else _number(chance)
        wasted = False
        if fired:
            self.supers_fired += 1
            wasted = (value is None or value < self.config.super_min_chance
                      or era in (None, "", "none"))
            if wasted:
                self.supers_wasted += 1
        self._event("super", fired=bool(fired), chance=value, era=era,
                    wasted=wasted)

    def observe_hp(self, hp) -> None:
        """A HP reading in 0..1; None is 'not read' and resets the baseline."""
        if hp is None:
            self._last_hp = None
            return
        value = _number(hp)
        if not 0.0 <= value <= 1.0:
            self._last_hp = None
            return
        if (self._awaiting_hp and self._last_hp is not None
                and self._dodge_at is not None
                and self._now - self._dodge_at <= self.config.grace_ms / 1000.0):
            # The geometric dodge says the step left the line; the HP says
            # whether the body still lost health in the window.  This is the
            # outcome count, separate from the search result.
            if value < self._last_hp - 1e-6:
                self.dodges_impact += 1
                if self._last_dodge_clear:
                    # The step left the line and the body still lost health:
                    # the outcome check for a "good" geometric dodge.
                    self.dodges_clear_impact += 1
                self._event("impact", clear=self._last_dodge_clear,
                            hp_before=self._last_hp, hp_after=value)
            self._awaiting_hp = False
        elif (self._awaiting_hp and self._dodge_at is not None
              and self._now - self._dodge_at > self.config.grace_ms / 1000.0):
            self._awaiting_hp = False
        if self._last_hp is not None and self._last_hp > 0.0 and value <= 0.0:
            avoidable = (self._last_threat_at is not None
                         and self._now - self._last_threat_at
                         <= self.config.grace_ms / 1000.0
                         and not self._last_dodge_clear)
            self.deaths += 1
            if avoidable:
                self.avoidable_deaths += 1
            self._event("death", avoidable=avoidable)
        self._last_hp = value

    def finish(self, now: float | None = None) -> None:
        self._finished = True
        if now is not None:
            self._now = _number(now)
        self._event("finish")

    # --------------------------------------------------------------- summary
    def summary(self) -> dict:
        mean = (self._threat_total / self.frames) if self.frames else 0.0
        return {
            "version": VERSION,
            "frames": self.frames,
            "decisions": self.decisions,
            "dodges_clear": self.dodges_clear,
            "dodges_blocked": self.dodges_blocked,
            "dodges_late": self.dodges_late,
            "dodges_impact": self.dodges_impact,
            "dodges_clear_impact": self.dodges_clear_impact,
            "dodge_good_rate": round(self.dodges_clear / self.decisions, 3)
            if self.decisions else 0.0,
            "dodge_impact_rate": round(self.dodges_impact / self.decisions, 3)
            if self.decisions else 0.0,
            "dodge_clear_impact_rate": round(
                self.dodges_clear_impact / self.dodges_clear, 3)
            if self.dodges_clear else 0.0,
            "supers_ready_frames": self.supers_ready_frames,
            "supers_fired": self.supers_fired,
            "supers_wasted": self.supers_wasted,
            "targets_seen": len(self._targets),
            "deaths": self.deaths,
            "avoidable_deaths": self.avoidable_deaths,
            "max_threats": self.max_threats,
            "mean_threats": round(mean, 3),
            "finished": self._finished,
            "config": asdict(self.config),
        }

    def write(self, path: str) -> str:
        """Replace the report in one step; a half-written file is no report."""
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        data = {
            "version": VERSION,
            "counts": self.summary(),
            "events": list(self.events),
        }
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp, path)
        return path

    def _event(self, kind: str, **fields) -> None:
        record = {"t": round(self._now, 4), "frame": self._index,
                  "kind": kind}
        record.update(fields)
        self.events.append(record)
