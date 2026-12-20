"""Recoverable failures retry with backoff; they never give up by themselves.

The owner saw VANTA close and reopen Brawl Stars every ten seconds and then
sit in a red `failed` state.  A bad frame, a stuck menu or a child process
that exits non-zero is a temporary condition: the game is still there and
the next attempt can succeed.  Only two things end a run: the operator's
Stop and the run's own time limit.  This module holds the shared schedule so
the live loop and the window use the same numbers.
"""
from __future__ import annotations

# Seconds to wait before each retry.  The last value repeats for every later
# attempt, so a long outage is retried every 15 s instead of hammering adb.
RETRY_DELAYS: tuple[float, ...] = (2.0, 5.0, 15.0)


def retry_delay(attempt: int, delays: tuple[float, ...] = RETRY_DELAYS) -> float:
    """Delay for the zero-based `attempt`; never raises on bad input."""
    schedule = tuple(float(value) for value in (delays or RETRY_DELAYS))
    if not schedule:
        schedule = RETRY_DELAYS
    try:
        index = max(0, int(attempt))
    except (TypeError, ValueError):
        index = 0
    return schedule[min(index, len(schedule) - 1)]


class Backoff:
    """Counts attempts and hands out the next delay in the schedule."""

    def __init__(self, delays: tuple[float, ...] = RETRY_DELAYS):
        self.delays = tuple(float(value) for value in (delays or RETRY_DELAYS))
        self.attempts = 0

    def peek(self) -> float:
        """The delay the next `next()` will return."""
        return retry_delay(self.attempts, self.delays)

    def next(self) -> float:
        """Record one attempt and return how long to wait before it."""
        delay = self.peek()
        self.attempts += 1
        return delay

    def reset(self) -> None:
        self.attempts = 0


class SessionRecovery:
    """One recoverable failure at a time: wait, retry, reset on progress.

    `fail()` schedules the next attempt; `waiting(now)` is true while the
    backoff has not elapsed; `ready(now)` is true once it has.  `succeeded()`
    puts the session back to running and resets the schedule.  Nothing here
    stops the run.
    """

    def __init__(self, delays: tuple[float, ...] = RETRY_DELAYS):
        self.backoff = Backoff(delays)
        self.failures = 0
        self.reason: str | None = None
        self.next_at: float | None = None
        self.active = False

    def fail(self, reason: str, now: float) -> float:
        """Record a failure at `now` and return the delay before the retry."""
        delay = self.backoff.next()
        self.failures += 1
        self.reason = str(reason or "unknown failure")
        self.next_at = float(now) + delay
        self.active = True
        return delay

    def waiting(self, now: float) -> bool:
        return bool(self.active and self.next_at is not None
                    and float(now) < self.next_at)

    def ready(self, now: float) -> bool:
        return bool(self.active and self.next_at is not None
                    and float(now) >= self.next_at)

    def remaining(self, now: float) -> float:
        if not self.active or self.next_at is None:
            return 0.0
        return max(0.0, self.next_at - float(now))

    def succeeded(self) -> bool:
        """Back to running after real progress; True when it was recovering."""
        was = bool(self.active)
        self.backoff.reset()
        self.failures = 0
        self.reason = None
        self.next_at = None
        self.active = False
        return was
