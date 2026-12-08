"""How often the UI lane wakes for queued session messages.

The values live outside the Tk modules so the policy can be tested on a
machine without a display or tkinter.
"""

POLL_ACTIVE_MS = 50
POLL_IDLE_MS = 200


def poll_delay(runner) -> int:
    return POLL_ACTIVE_MS if runner is not None else POLL_IDLE_MS
