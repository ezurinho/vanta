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

# A phone capture is at least 1080 pixels on its short side. The two common
# sizes here are 1920x1080 landscape and 1080x2400 portrait, so the short side
# is the one that tells a real capture from a shrunken window or a thumbnail.
CAPTURE_MIN_SHORT_SIDE = 1080


def size_reason(frame, min_short_side: int = 0) -> str | None:
    """`too_small` message when the frame cannot be a 1080-class capture.

    The guard used to look only at brightness and repeat. A shrunken window
    still has readable pixels, so the OCR ran on a thumbnail and read nothing.
    """
    if not min_short_side:
        return None
    try:
        import numpy as np
    except ImportError:
        return None
    data = np.asarray(frame)
    if data.ndim != 3:
        return None
    height, width = int(data.shape[0]), int(data.shape[1])
    short = min(height, width)
    if short < int(min_short_side):
        return (
            f"frame {width}x{height} is below 1080-class: the short side is "
            f"{short}, needs {min_short_side}"
        )
    return None


def black_reason(frame, black_mean: float = 3.0, black_share: float = 0.96) -> str | None:
    """`black` when the frame is too dark to read, `no_frame` when unusable.

    One rule for every caller: the live capture source used to keep its own
    copy that only handled three channels and swallowed the error.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    data = np.asarray(frame)
    if data.ndim != 3 or data.shape[0] < 8 or data.shape[1] < 8:
        return "no_frame"
    channels = int(data.shape[2])
    if channels == 3:
        gray = cv2.cvtColor(data, cv2.COLOR_BGR2GRAY)
    elif channels == 4:
        gray = cv2.cvtColor(data, cv2.COLOR_BGRA2GRAY)
    else:
        return "no_frame"
    if float(gray.mean()) < black_mean:
        return "black"
    if float((gray < 8).mean()) >= black_share:
        return "black"
    return None


class FrameGuard:
    """Stateful frame check: black, empty and repeated frames are bad."""

    def __init__(self, repeats: int = 3, black_mean: float = 3.0,
                 black_share: float = 0.96, min_short_side: int = 0):
        self.repeats = max(1, int(repeats))
        self.min_short_side = max(0, int(min_short_side))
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
            import cv2  # noqa: F401
            import numpy as np
        except ImportError:
            self.last_reason = None
            return None
        small = size_reason(frame, self.min_short_side)
        if small is not None:
            self.last_reason = small
            self.bad += 1
            return self.last_reason
        reason = black_reason(frame, self.black_mean, self.black_share)
        if reason is not None:
            self.last_reason = reason
            self.bad += 1
            return self.last_reason
        data = np.asarray(frame)
        code = cv2.COLOR_BGR2GRAY if data.shape[2] == 3 else cv2.COLOR_BGRA2GRAY
        gray = cv2.cvtColor(data, code)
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
