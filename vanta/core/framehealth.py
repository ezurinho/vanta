"""Reject a capture that is black or is the same old frame.

A black frame means the MuMu renderer dropped the guest surface.  A repeated
digest means scrcpy is serving the last good frame while the game moved on.
Neither frame may reach the menu cycle or the brain: a tap from a blind frame
is exactly how the farm opened the Brawl Pass.  The live loop waits and
recaptures; after three bad frames it reloads the game activity (MuMu stays
open) and starts again.
"""
from __future__ import annotations

import hashlib


class FrameGuard:
    """Stateful frame check: black, empty and repeated frames are bad."""

    def __init__(self, repeats: int = 3, black_mean: float = 3.0,
                 black_share: float = 0.96):
        self.repeats = max(1, int(repeats))
        self.black_mean = float(black_mean)
        self.black_share = float(black_share)
        self.last_digest: str | None = None
        self.same = 0
        self.bad = 0
        self.last_reason: str | None = None

    def check(self, frame) -> str | None:
        """Return `black`, `frozen` or `no_frame`; None means safe."""
        if frame is None:
            self.last_reason = "no_frame"
            self.bad += 1
            return self.last_reason
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.last_reason = None
            return None
        data = np.asarray(frame)
        if data.ndim != 3 or data.shape[0] < 8 or data.shape[1] < 8:
            self.last_reason = "no_frame"
            self.bad += 1
            return self.last_reason
        # MuMu can hand back BGRA while scrcpy hands back BGR. Asking OpenCV to
        # read a four-channel frame as BGR raises, and that exception used to
        # leave the guard with no verdict instead of a bad frame.
        channels = int(data.shape[2])
        if channels == 3:
            code = cv2.COLOR_BGR2GRAY
        elif channels == 4:
            code = cv2.COLOR_BGRA2GRAY
        else:
            self.last_reason = "no_frame"
            self.bad += 1
            return self.last_reason
        gray = cv2.cvtColor(data, code)
        if float(gray.mean()) < self.black_mean:
            self.last_reason = "black"
            self.bad += 1
            return self.last_reason
        dark = float((gray < 8).mean())
        if dark >= self.black_share:
            self.last_reason = "black"
            self.bad += 1
            return self.last_reason
        digest = hashlib.blake2b(gray[::8, ::8].tobytes(),
                                 digest_size=8).hexdigest()
        if digest == self.last_digest:
            self.same += 1
            if self.same >= self.repeats:
                self.last_reason = "frozen"
                self.bad += 1
                return self.last_reason
        else:
            self.last_digest = digest
            self.same = 0
        self.last_reason = None
        return None

    def reset(self) -> None:
        self.last_digest = None
        self.same = 0
        self.last_reason = None
