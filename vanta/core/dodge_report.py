"""Local dodge events and the session summary.

The decision in `dodge.py` is pure; this module is the memory around it. One
event is kept per predicted shell that can reach the body, from the frame it
was first a threat until it is no longer one. A session then answers the
question a win/loss column cannot: how many dodges were attempted, how many
actually avoided damage, how long the decision took, and why the rest failed.

Nothing here captures frames, talks to the game or writes over the network.
The optional JSON is a local report, written on request by `--dodge-report`.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from statistics import mean

from .dodge import dodge_threats
from .projectiles import DodgeConfig

# The five reasons the operator asked for, plus `impact`: a detected threat
# with a timely, executed dodge that still took damage. Pretending the last
# case is "not detected" would make the report lie; keeping it separate keeps
# the five causes honest and gives the unexpected one its own bucket.
FAILURE_REASONS = (
    "no_decision",
    "late_decision",
    "blocked_direction",
    "movement_conflict",
    "threat_missed",
    "impact",
)

# `world.player_hp` is the HUD's fraction (0.0..1.0), not a 0..100 bar. Half
# a percentage point is already generous against a bar drawn in whole percent.
HP_EPSILON = 0.005
# A shell that is still unresolved this long after it became a threat is no
# longer useful to attribute damage to: prediction has moved on.
OUTCOME_GRACE_MS = 500.0


def _rounded(value, digits: int = 3):
    if value is None:
        return None
    return round(float(value), digits)


def _p95(values: list[float]) -> float | None:
    """Nearest-rank p95, the same simple definition the bench report uses."""
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


def _pair(value):
    try:
        return (float(value[0]), float(value[1]))
    except (TypeError, ValueError, IndexError):
        return None


def _movement_agrees(movement, direction) -> bool:
    """Whether the final joystick command still contains the dodge.

    A playstyle may blend the dodge with a walk, so the dot product is the
    useful test: the command must point into the same half-plane and have a
    real magnitude. A zero joystick is standing still, not an executed dodge.
    """
    movement = _pair(movement)
    direction = _pair(direction)
    if movement is None or direction is None:
        return False
    mx, my = movement
    dx, dy = direction
    if math.hypot(mx, my) < 1e-6 or math.hypot(dx, dy) < 1e-9:
        return False
    return (mx * dx + my * dy) / (math.hypot(mx, my) * math.hypot(dx, dy)) >= 0.5


@dataclass
class DodgeEvent:
    """One threat's journey from detected to resolved."""

    event_id: int
    threat_id: int | str | None
    source_frame: int
    source_ms: float
    detected_ms: float
    impact_ms: float | None = None
    predicted_impact_ms: float | None = None
    direction: tuple[float, float] | None = None
    decision_ms: float | None = None
    requested: bool = False
    executed: bool | None = None
    outcome: str = "pending"
    failure: str | None = None
    damage_taken: bool | None = None
    suppressed: str | None = None
    detected: bool = True
    track_age_ms: float | None = None
    decided: bool = False
    # The real clock of the frame and of the decision. `source_ms` and the
    # game clock are kept for replay; this pair is what makes live latency
    # measurable instead of always zero.
    detected_wall: float | None = None
    hp_known: bool = False

    def as_dict(self) -> dict:
        return {
            "id": self.event_id,
            "threat_id": self.threat_id,
            "source_frame": self.source_frame,
            "source_ms": _rounded(self.source_ms, 1),
            "detected_ms": _rounded(self.detected_ms, 1),
            "impact_ms": _rounded(self.impact_ms, 1),
            "predicted_impact_ms": _rounded(self.predicted_impact_ms, 1),
            "direction": (None if self.direction is None
                          else [_rounded(self.direction[0]),
                                _rounded(self.direction[1])]),
            "decision_ms": _rounded(self.decision_ms, 1),
            "requested": self.requested,
            "executed": self.executed,
            "outcome": self.outcome,
            "failure": self.failure,
            "damage_taken": self.damage_taken,
            "damage_known": self.hp_known,
            "suppressed": self.suppressed,
            "detected": self.detected,
            "track_age_ms": _rounded(self.track_age_ms, 1),
        }


class DodgeReporter:
    """Session state around the pure decision.

    The reporter owns no capture and sends nothing. It is fed the same
    predicted shells the playstyle reads, the same HP the HUD wrote into the
    world, and the joystick command the loop finally sent.
    """

    def __init__(self, config: DodgeConfig | None = None):
        self.config = config or DodgeConfig()
        self.events: list[DodgeEvent] = []
        self.frames = 0
        self.closed = False
        self.health: float | None = None
        self.damage_events = 0
        self.reaction_ms = 120.0
        self.cooldown_until = 0.0
        self.last_decision_at: float | None = None
        self._active: dict[object, DodgeEvent] = {}
        self._seen: set[object] = set()
        self._next_id = 1
        self._session_start: float | None = None
        self._last_now = 0.0
        self._last_frame = 0

    # ---------- session clock ----------
    def begin_frame(self, now: float, frame: int | None = None) -> int:
        """Start a frame, expire old events, and return its frame number."""
        try:
            now = float(now)
        except (TypeError, ValueError):
            now = self._last_now
        if not math.isfinite(now):
            now = self._last_now
        self._last_now = now
        if self._session_start is None:
            self._session_start = now
        if frame is None:
            frame = self.frames
        self._last_frame = int(frame)
        self.frames += 1
        self._expire(now)
        return self._last_frame

    def _elapsed_ms(self, now: float) -> float:
        start = self._session_start if self._session_start is not None else now
        return max(0.0, (float(now) - start) * 1000.0)

    def _expiry_s(self) -> float:
        window = max(self.config.horizon_ms, self.config.reaction_window_ms)
        return (window + OUTCOME_GRACE_MS) / 1000.0

    def cooling_down(self, now: float) -> bool:
        if self.config.cooldown_ms <= 0.0:
            return False
        try:
            now = float(now)
        except (TypeError, ValueError):
            return False
        # The decision that arms the cooldown must not suppress a second call
        # in that same frame (a playstyle that asks twice still gets one
        # answer). The next frame is inside the cooldown.
        if self.last_decision_at is not None and now <= self.last_decision_at + 1e-9:
            return False
        return now < self.cooldown_until

    # ---------- observations ----------
    def observe_threats(self, shots, now: float, origin, *,
                        width: float | None = None,
                        height: float | None = None,
                        reaction_ms: float = 120.0,
                        wall_now: float | None = None) -> list[DodgeEvent]:
        """Register the predicted shells that can reach the body this frame.

        `shots` may be normalized predictions (the offline replay and the
        decision's own tests), or pixel dictionaries from the live actions
        with `width`/`height` supplied. `origin` is normalized in both cases.
        `wall_now` is the real frame clock; without it the game clock is the
        only latency source, which is what the offline replay wants.
        """
        try:
            now = float(now)
        except (TypeError, ValueError):
            return []
        if self._session_start is None:
            self._session_start = now
        self.reaction_ms = max(0.0, float(reaction_ms))
        origin = _pair(origin)
        if origin is None:
            return []
        normalized = []
        for shot in shots or []:
            item = self._normalized_shot(shot, width, height)
            if item is not None:
                normalized.append(item)
        horizon = min(self.config.horizon_ms, self.config.reaction_window_ms)
        threats = dodge_threats(
            origin, normalized,
            body_radius=self.config.body_radius,
            horizon_ms=horizon, reaction_ms=reaction_ms,
            clearance=self.config.clearance,
            margin=self.config.distance_margin,
            priority=self.config.threat_priority)
        created = []
        for threat in threats:
            key = threat.id
            if key is None:
                # A plain (x, y, vx, vy) prediction has no identity. Its
                # position is the best key available and is stable for the
                # one frame a stationary shell can be relevant.
                key = ("position", round(threat.x, 4), round(threat.y, 4))
            if key in self._active or key in self._seen:
                continue
            age = self._age_ms(normalized, threat.id)
            # `dodge_threats` measures from the position the tracker
            # predicted (180 ms ahead). The report's impact is from the
            # detection frame, so add that prediction horizon back.
            ahead_ms = self._shot_horizon_ms(normalized, threat.id)
            event = DodgeEvent(
                event_id=self._next_id,
                threat_id=threat.id,
                source_frame=self._last_frame,
                source_ms=self._elapsed_ms(now),
                detected_ms=self._elapsed_ms(now),
                impact_ms=(threat.t * 1000.0) + ahead_ms,
                predicted_impact_ms=threat.t * 1000.0,
                track_age_ms=age,
                detected_wall=(None if wall_now is None else float(wall_now)),
                hp_known=self.health is not None)
            self._next_id += 1
            self._active[key] = event
            self._seen.add(key)
            self.events.append(event)
            created.append(event)
        return created

    @staticmethod
    def _normalized_shot(shot, width, height):
        try:
            x, y = float(shot["x"]), float(shot["y"])
            vx, vy = float(shot["vx"]), float(shot["vy"])
            radius = float(shot.get("radius", 0.0) or 0.0)
            item = {"x": x, "y": y, "vx": vx, "vy": vy, "radius": radius}
            if shot.get("id") is not None:
                item["id"] = shot["id"]
            elif shot.get("track_id") is not None:
                item["track_id"] = shot["track_id"]
            if shot.get("age_ms") is not None:
                item["age_ms"] = float(shot["age_ms"])
            if shot.get("t_ms") is not None:
                item["t_ms"] = float(shot["t_ms"])
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
        if width and height:
            width, height = float(width), float(height)
            if width <= 0 or height <= 0:
                return None
            item["x"] /= width
            item["y"] /= height
            item["vx"] /= width
            item["vy"] /= height
            item["radius"] /= min(width, height)
        elif not all(math.isfinite(value) for value in item.values()
                     if isinstance(value, float)):
            return None
        return item

    @staticmethod
    def _age_ms(shots, threat_id) -> float | None:
        if threat_id is None:
            return None
        for shot in shots:
            if shot.get("id") == threat_id or shot.get("track_id") == threat_id:
                if shot.get("age_ms") is not None:
                    return float(shot["age_ms"])
        return None

    @staticmethod
    def _shot_horizon_ms(shots, threat_id) -> float:
        if threat_id is None:
            return 0.0
        for shot in shots:
            if shot.get("id") == threat_id or shot.get("track_id") == threat_id:
                value = shot.get("t_ms")
                if value is not None:
                    try:
                        return max(0.0, float(value))
                    except (TypeError, ValueError):
                        return 0.0
        return 0.0

    def record_decision(self, direction, now: float, *,
                        suppressed: bool = False,
                        wall_now: float | None = None) -> None:
        """Record the decision the playstyle got, once per active threat."""
        try:
            now = float(now)
        except (TypeError, ValueError):
            return
        if self._session_start is None:
            self._session_start = now
        direction = _pair(direction)
        acted = False
        for event in self._active.values():
            if event.decided or event.suppressed is not None:
                continue
            if event.outcome not in ("pending", "hit"):
                continue
            if suppressed:
                event.suppressed = "cooldown"
                event.outcome = "ignored"
                event.decided = True
                event.decision_ms = self._decision_ms(event, now, wall_now)
                continue
            event.direction = direction
            event.decided = True
            event.decision_ms = self._decision_ms(event, now, wall_now)
            acted = True
            if event.outcome == "hit" and direction is not None:
                # The HP drop was observed before this frame's decision. Keep
                # the hit, but replace the provisional "not answered" with
                # what the decision actually was.
                event.failure = self._classify(event) or "impact"
        if suppressed:
            return
        if direction is not None and math.hypot(*direction) > 1e-9:
            # Re-asking for a threat that already has a decision must not
            # extend its cooldown every frame. Only a new decision (or a
            # direct caller with no active events) starts one.
            if acted or not self._active:
                self.last_decision_at = now
                if self.config.cooldown_ms > 0.0:
                    self.cooldown_until = max(
                        self.cooldown_until, now + self.config.cooldown_ms / 1000.0)
        elif not acted:
            # A decision with no active event (a caller driving the API
            # directly) still arms the cooldown when it chose a step.
            self.last_decision_at = now

    def _decision_ms(self, event: DodgeEvent, now: float,
                     wall_now: float | None) -> float:
        if wall_now is not None and event.detected_wall is not None:
            return max(0.0, (float(wall_now) - event.detected_wall) * 1000.0)
        return max(0.0, (now - self._event_start(event)) * 1000.0)

    def observe_request(self, movement, now: float) -> None:
        """Record that the playstyle asked for the dodge, before humanization.

        This is not execution: a `ReactionBuffer` can replace the command
        before the device sees it. It is kept so the report can distinguish
        "asked and lost" from "never asked".
        """
        if not self._active:
            return
        for event in self._active.values():
            if event.direction is None or event.outcome not in ("pending", "hit"):
                continue
            if _movement_agrees(movement, event.direction):
                event.requested = True

    def observe_movement(self, movement, now: float) -> None:
        """Record the joystick that was actually handed to the device.

        A false observation is not final: `ReactionBuffer` can emit a held
        dodge a frame or two later. Only a true observation is sticky, and
        the event is not resolved before its outcome window closes.
        """
        if not self._active:
            return
        try:
            now = float(now)
        except (TypeError, ValueError):
            return
        for event in self._active.values():
            if event.direction is None or event.outcome not in ("pending", "hit"):
                continue
            if not self._before_impact(event, now):
                continue
            agrees = _movement_agrees(movement, event.direction)
            if agrees:
                event.executed = True
                if event.outcome == "hit":
                    event.failure = self._classify(event) or "impact"
            elif event.executed is None:
                event.executed = False

    def _before_impact(self, event: DodgeEvent, now: float) -> bool:
        """A command that arrives after closest approach cannot be the dodge."""
        if event.impact_ms is None:
            return True
        deadline = event.detected_ms + event.impact_ms
        return self._elapsed_ms(now) <= deadline + 1e-6

    def observe_hp(self, hp, now: float) -> bool:
        """Infer one hit from one falling HP reading; return whether it did."""
        try:
            hp = None if hp is None else float(hp)
        except (TypeError, ValueError):
            hp = None
        if hp is None:
            # A missing bar is unknown, not a death. The next real reading
            # starts a new baseline instead of comparing across the gap.
            self.health = None
            for event in self._active.values():
                event.hp_known = False
            return False
        if not math.isfinite(hp):
            self.health = None
            for event in self._active.values():
                event.hp_known = False
            return False
        for event in self._active.values():
            event.hp_known = True
        previous = self.health
        self.health = hp
        if previous is None or previous - hp < HP_EPSILON:
            return False
        self._record_damage(now)
        return True

    # ---------- resolution ----------
    def _event_start(self, event: DodgeEvent) -> float:
        start = self._session_start if self._session_start is not None else 0.0
        return start + event.detected_ms / 1000.0

    def _record_damage(self, now: float) -> None:
        self.damage_events += 1
        candidates = [event for event in self._active.values()
                      if event.damage_taken is None]
        if candidates:
            # One HP drop is one hit. Attribute it to the shell that arrives
            # first, then leave the other events pending: a crossfire can
            # still have a successful second dodge.
            candidates.sort(key=lambda event: (
                event.impact_ms if event.impact_ms is not None else math.inf,
                event.event_id))
            event = candidates[0]
            event.damage_taken = True
            event.hp_known = True
            event.outcome = "hit"
            if event.suppressed:
                return
            event.failure = self._classify(event) or "impact"
            return
        # A falling bar with no tracked shell is what "threat not detected"
        # means in practice. Keep it as a synthetic event so the reason has a
        # count and a frame, but do not pretend a dodge was attempted.
        event = DodgeEvent(
            event_id=self._next_id,
            threat_id=None,
            source_frame=self._last_frame,
            source_ms=self._elapsed_ms(now),
            detected_ms=self._elapsed_ms(now),
            direction=None,
            outcome="hit",
            failure="threat_missed",
            damage_taken=True,
            detected=False,
            hp_known=True)
        self._next_id += 1
        self.events.append(event)

    def _inside_reaction(self, event: DodgeEvent) -> bool:
        if event.impact_ms is None:
            return False
        return event.impact_ms < self.reaction_ms

    def _zero_is_late(self, event: DodgeEvent) -> bool:
        """A `(0, 0)` may mean a wall or a shell already inside reaction."""
        if self._inside_reaction(event):
            return True
        return (event.predicted_impact_ms is not None
                and event.predicted_impact_ms < self.reaction_ms)

    def _classify(self, event: DodgeEvent) -> str | None:
        """The one failure classifier shared by damage and resolution."""
        if event.suppressed:
            return None
        if event.direction is None:
            return "no_decision"
        if math.hypot(*event.direction) < 1e-9:
            return ("late_decision" if self._zero_is_late(event)
                    else "blocked_direction")
        if self._inside_reaction(event):
            return "late_decision"
        if (event.decision_ms is not None
                and event.decision_ms > self.config.reaction_window_ms):
            return "late_decision"
        if event.executed is not True:
            return "movement_conflict"
        return None

    def _resolve(self, event: DodgeEvent) -> None:
        if event.damage_taken is True or event.outcome == "hit":
            if event.damage_taken is None:
                event.damage_taken = True
            return
        if event.suppressed:
            event.damage_taken = False if event.hp_known else None
            event.outcome = "ignored"
            return
        if not event.hp_known:
            # No HUD reading covered this event. A direction is not evidence
            # that no damage landed; leave the outcome unconfirmed.
            event.damage_taken = None
            event.outcome = "unknown"
            event.failure = self._classify(event)
            return
        event.damage_taken = False
        failure = self._classify(event)
        event.failure = failure
        if (event.direction is None
                or math.hypot(*event.direction) < 1e-9
                or event.executed is not True):
            event.outcome = "no_dodge"
        else:
            event.outcome = "dodged"

    def _expire(self, now: float) -> None:
        if not self._active:
            return
        expired = [key for key, event in self._active.items()
                   if now - self._event_start(event) >= self._expiry_s()]
        for key in expired:
            self._resolve(self._active.pop(key))

    def finish(self, now: float | None = None) -> dict:
        """Resolve every live event and freeze the report."""
        if self.closed:
            return self.summary()
        self.closed = True
        if now is None:
            now = self._last_now
        for event in self._active.values():
            self._resolve(event)
        self._active.clear()
        return self.summary()

    # ---------- summary ----------
    def summary(self) -> dict:
        events = self.events
        attempts = [event for event in events if event.direction is not None]
        known = [event for event in attempts if event.damage_taken is not None]
        successful = [event for event in known
                      if event.outcome == "dodged" and event.failure is None
                      and event.damage_taken is False]
        latencies = [event.decision_ms for event in attempts
                     if event.decision_ms is not None]
        failures = {reason: 0 for reason in FAILURE_REASONS}
        for event in events:
            if event.failure in failures:
                failures[event.failure] += 1
        failed_count = max(0, len(known) - len(successful))
        return {
            "threats": len(events),
            "detected_threats": sum(1 for event in events if event.detected),
            "attempted": len(attempts),
            "successful": len(successful),
            "failed": failed_count,
            "unresolved": max(0, len(events) - len(successful) - failed_count),
            "not_attempted": max(0, len(events) - len(attempts)),
            "unconfirmed": sum(1 for event in events
                               if event.damage_taken is None),
            "success_rate": (round(len(successful) / len(known), 4)
                             if known else None),
            "decision_ms_mean": (round(mean(latencies), 1) if latencies else None),
            "decision_ms_p95": (_rounded(_p95(latencies), 1) if latencies else None),
            "damage_events": self.damage_events,
            "executed": sum(1 for event in events if event.executed is True),
            "ignored_by_cooldown": sum(
                1 for event in events if event.suppressed == "cooldown"),
            "failure_reasons": failures,
        }

    def summary_text(self) -> str:
        summary = self.summary()
        if summary["threats"] == 0:
            return "dodge   no threats observed"
        rate = summary["success_rate"]
        rate_text = "n/a" if rate is None else "%.1f%%" % (rate * 100.0)
        lines = [
            "dodge   %d threats · %d attempted · %d dodged · %d failed · "
            "%d unresolved · %s success"
            % (summary["threats"], summary["attempted"], summary["successful"],
               summary["failed"], summary["unresolved"], rate_text),
        ]
        if summary["attempted"]:
            lines.append(
                "dodge   decision %s ms mean · %s ms p95"
                % (summary["decision_ms_mean"], summary["decision_ms_p95"]))
        reasons = ", ".join(
            "%s %d" % (name, count)
            for name, count in summary["failure_reasons"].items() if count)
        lines.append("dodge   failures %s" % (reasons or "none"))
        if summary["ignored_by_cooldown"]:
            lines.append("dodge   ignored by cooldown %d"
                         % summary["ignored_by_cooldown"])
        if summary["unconfirmed"]:
            lines.append("dodge   unconfirmed by missing HP %d"
                         % summary["unconfirmed"])
        if summary["detected_threats"] != summary["threats"]:
            lines.append("dodge   undetected damage events %d"
                         % (summary["threats"] - summary["detected_threats"]))
        return "\n".join(lines)

    def report(self) -> dict:
        summary = self.summary()
        return {
            "schema": "vanta.dodge-report",
            "version": 1,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "config": asdict(self.config),
            "session": {
                "frames": self.frames,
                "duration_ms": _rounded(self._elapsed_ms(self._last_now), 1),
                "closed": self.closed,
            },
            "summary": summary,
            "events": [event.as_dict() for event in self.events],
        }

    def write(self, path: str) -> str:
        """Write the report atomically, creating its folder when needed."""
        target = os.path.abspath(os.path.expanduser(path))
        folder = os.path.dirname(target) or "."
        os.makedirs(folder, exist_ok=True)
        text = json.dumps(self.report(), indent=2, ensure_ascii=False) + "\n"
        handle, temporary = tempfile.mkstemp(
            prefix=".dodge-report-", suffix=".json", dir=folder)
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
            os.replace(temporary, target)
        except Exception:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
        return target


def load_report(path: str) -> dict:
    """Read a saved report and reject a file that is not one."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("not a version 1 dodge report: %s" % path)
    if data.get("schema") != "vanta.dodge-report":
        raise ValueError("not a dodge report: %s" % path)
    summary = data.get("summary")
    events = data.get("events")
    if not isinstance(summary, dict) or not isinstance(events, list):
        raise ValueError("dodge report has no summary/events: %s" % path)
    for key in ("attempted", "successful", "failed", "failure_reasons"):
        if key not in summary:
            raise ValueError("dodge report summary has no %s: %s" % (key, path))
    if not isinstance(summary["failure_reasons"], dict):
        raise ValueError("dodge report failure_reasons is not an object: %s" % path)
    return data
