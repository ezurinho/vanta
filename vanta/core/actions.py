"""Action queue.

A playstyle can call attack() on every frame; a device cannot. The engine
limits how often an input becomes a real action (the paid client uses 0.5 s
for attacks and 1.2 s for abilities), and this queue is where that rule lives.

Keeping it here instead of inside the API means a playstyle cannot bypass it,
and a test can drive the clock instead of waiting on real time.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Action:
    kind: str            # attack | super | gadget | hypercharge
    payload: dict = field(default_factory=dict)


class ActionQueue:
    ATTACK_MIN = 0.5
    ABILITY_MIN = 1.2

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._last: dict[str, float] = {}
        self._pending: list[Action] = []

    def request(self, kind: str, **payload) -> None:
        """Record an intent. Cheap: called every frame by the playstyle."""
        self._pending.append(Action(kind, payload))

    def _min_gap(self, kind: str) -> float:
        return self.ATTACK_MIN if kind == "attack" else self.ABILITY_MIN

    def flush(self) -> list[Action]:
        """Actions that are allowed now, in request order, one per kind."""
        now = self.clock()
        out: list[Action] = []
        used: set[str] = set()
        for action in self._pending:
            if action.kind in used:
                continue
            last = self._last.get(action.kind)
            if last is not None and now - last < self._min_gap(action.kind):
                continue
            self._last[action.kind] = now
            used.add(action.kind)
            out.append(action)
        self._pending.clear()
        return out

    def reset(self) -> None:
        self._last.clear()
        self._pending.clear()
