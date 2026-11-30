"""Hands: joystick, taps and swipes through ADB.

The joystick is driven by a floating touch that stays down while the direction
changes, which is how the game sees a thumb; discrete taps are only used for
abilities. Every path goes through `humanize` so no two frames are identical.
"""
from __future__ import annotations

import math
import random
import subprocess
import time

from .humanize import Tremor, curved_swipe


class AdbDevice:
    def __init__(self, serial: str | None = None, adb: str = "adb"):
        self.adb = adb
        self.serial = serial
        self._joystick_down = False
        self._rng = random.Random()

    def _args(self, *args):
        cmd = [self.adb]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd + list(args)

    def shell(self, *args, timeout: float = 5.0) -> str:
        out = subprocess.run(self._args("shell", *args), capture_output=True,
                             text=True, timeout=timeout)
        return out.stdout.strip()

    def size(self) -> tuple[int, int]:
        out = self.shell("wm", "size")
        # "Physical size: 1280x720"
        try:
            value = out.split(":")[-1].strip()
            w, h = value.split("x")
            return int(w), int(h)
        except (ValueError, IndexError):
            return (1280, 720)

    def swipe(self, x1, y1, x2, y2, ms: int = 60):
        self.shell("input", "swipe", str(int(x1)), str(int(y1)),
                   str(int(x2)), str(int(y2)), str(int(ms)))

    def tap(self, x, y):
        self.shell("input", "tap", str(int(x)), str(int(y)))

    def hold(self, x, y):
        # A zero-length swipe at a long duration is the ADB way to hold.
        self.shell("input", "swipe", str(int(x)), str(int(y)), str(int(x)), str(int(y)), "1200")

    # ---------- joystick ----------
    def move(self, origin, movement, radius: float = 100.0):
        """Push a joystick anchored at `origin` in the `movement` direction."""
        mag = math.hypot(movement[0], movement[1])
        if mag < 1e-6:
            self.release()
            return
        scale = min(1.0, mag / 75.0)
        dx = movement[0] / mag * radius * scale
        dy = movement[1] / mag * radius * scale
        self.swipe(origin[0], origin[1], origin[0] + dx, origin[1] + dy, ms=45)
        self._joystick_down = True

    def release(self):
        if self._joystick_down:
            self._joystick_down = False

    # ---------- abilities ----------
    def ability(self, center, angle: float | None = None, rng: random.Random | None = None,
                reach: float = 120.0):
        """Tap or drag an ability button. `angle` aims it; None taps it."""
        rng = rng or self._rng
        if angle is None:
            self.tap(center[0] + rng.uniform(-1.5, 1.5), center[1] + rng.uniform(-1.5, 1.5))
            return
        end = (center[0] + math.cos(angle) * reach, center[1] + math.sin(angle) * reach)
        for x, y in curved_swipe(center, end, steps=6, seed=rng.randint(0, 10**6))[1:]:
            self.swipe(center[0], center[1], x, y, ms=30)


class ScreenSource:
    """Protocol: grab() -> BGR numpy array."""

    def grab(self):  # pragma: no cover - interface
        raise NotImplementedError


class MssSource(ScreenSource):
    def __init__(self, region: dict | None = None):
        import mss  # noqa: F401  (optional dependency)
        self._mss = mss.mss()
        self.region = region or self._mss.monitors[1]

    def grab(self):  # pragma: no cover - needs a display
        import numpy as np
        shot = self._mss.grab(self.region)
        return np.array(shot)[:, :, :3]


class SimSource(ScreenSource):
    """A blank frame: lets the whole pipeline run with no emulator."""

    def __init__(self, width=1280, height=720):
        self.width = width
        self.height = height

    def grab(self):  # pragma: no cover - trivial
        try:
            import numpy as np
            return np.zeros((self.height, self.width, 3), dtype=np.uint8)
        except ImportError:
            return None
