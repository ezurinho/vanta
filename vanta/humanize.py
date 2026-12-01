"""Human hands.

Frame-perfect input is the easiest thing to detect and the easiest thing to
punish (a bot that taps the same pixel every 500 ms looks nothing like a
player). This module adds bounded, seeded imperfection:

* a reaction delay before a new decision is acted on,
* a small tremor on the joystick,
* curved swipe paths instead of straight teleports.
"""
from __future__ import annotations

import math
import random


class ReactionBuffer:
    """Hold each decision for a short, jittered delay.

    The delay is sampled once per decision from a normal distribution clamped
    to [min_ms, max_ms]. A decision that repeats does not reset the timer, so
    the bot does not stutter while it holds a direction.
    """

    def __init__(self, min_ms: float = 120.0, max_ms: float = 220.0, seed: int | None = None):
        self.min_ms = min_ms
        self.max_ms = max_ms
        self._rng = random.Random(seed)
        self._pending = (0.0, 0.0)
        self._emit_at = 0.0
        self._current = (0.0, 0.0)

    def _sample(self) -> float:
        mu = (self.min_ms + self.max_ms) * 0.5
        sigma = (self.max_ms - self.min_ms) / 4.0
        return max(self.min_ms, min(self.max_ms, self._rng.gauss(mu, sigma)))

    def push(self, movement: tuple[float, float], now_ms: float) -> tuple[float, float]:
        if movement != self._pending:
            self._pending = movement
            self._emit_at = now_ms + self._sample()
        if now_ms >= self._emit_at:
            self._current = movement
        return self._current


class Tremor:
    """A few units of noise, changing slowly, so no two frames are identical."""

    def __init__(self, amplitude: float = 1.6, seed: int | None = None):
        self.amplitude = amplitude
        self._rng = random.Random(seed)
        self._phase = self._rng.random() * math.tau
        self._drift = 0.0

    def apply(self, movement: tuple[float, float], dt: float = 1 / 60.0) -> tuple[float, float]:
        self._drift += dt * 0.7
        nx = math.sin(self._drift * 1.3 + self._phase) * self.amplitude
        ny = math.cos(self._drift * 0.9 + self._phase * 2.0) * self.amplitude
        x, y = movement[0] + nx, movement[1] + ny
        mag = math.hypot(x, y)
        limit = max(abs(movement[0]), abs(movement[1]), 1e-9)
        if mag > limit:
            x *= limit / mag
            y *= limit / mag
        return (x, y)


def curved_swipe(start, end, steps: int = 12, bow: float = 0.12, seed: int | None = None):
    """Points along a slightly bowed path, like a thumb dragging on glass."""
    rng = random.Random(seed)
    mx = (start[0] + end[0]) * 0.5
    my = (start[1] + end[1]) * 0.5
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    # Perpendicular offset at the midpoint, scaled to the swipe length.
    bow = bow * (1.0 + rng.random() * 0.4)
    cx = mx - dy * bow
    cy = my + dx * bow
    points = []
    for i in range(steps + 1):
        t = i / float(steps)
        u = 1.0 - t
        x = u * u * start[0] + 2 * u * t * cx + t * t * end[0]
        y = u * u * start[1] + 2 * u * t * cy + t * t * end[1]
        points.append((x, y))
    return points
