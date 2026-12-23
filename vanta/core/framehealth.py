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

# A 720p emulator (1280x720) captured through the scrcpy stream arrives at
# 720x404: the short side is 404, well under 1080.  The floor follows the
# device it was measured on instead of a fixed 1080-class demand: 35 % of the
# device short side, never under 240 px.  A 1280x720 device accepts 404,
# a 1920x1080 device accepts 404 too.
CAPTURE_FLOOR_SHARE = 0.35
CAPTURE_FLOOR_MIN = 240

# PylaAI restarts Brawl Stars after a minute of frozen screen.  A short
# frozen run is a loading screen or a static menu; a minute is a stuck game.
FROZEN_RESTART_SECONDS = 60.0


def min_short_side_for_device(width, height) -> int:
    """Capture short-side floor for a device of `width` x `height` pixels.

    Zero means the device size is unknown: callers keep the old constant.
    """
    try:
        width, height = int(width or 0), int(height or 0)
    except (TypeError, ValueError):
        return 0
    if width <= 0 or height <= 0:
        return 0
    short = min(width, height)
    return max(CAPTURE_FLOOR_MIN, int(round(short * CAPTURE_FLOOR_SHARE)))


def trim_letterbox(frame, threshold: int = 8, min_width: int = 320,
                   min_height: int = 240):
    """Crop solid black bars on the four edges of a window capture.

    A 1920x1080 MuMu window can carry pillarbox or letterbox bars when the
    guest aspect differs from the window aspect.  The bars are not game:
    normalised taps and the HUD reader assume the frame is all content, so a
    bar on the left shifts every target.  Only uniform, near-black edge
    rows/columns are removed; a picture with content at its edges comes back
    unchanged.  Without numpy the frame is returned as is.
    """
    try:
        import numpy as np
    except ImportError:
        return frame
    data = np.asarray(frame)
    if data.ndim != 3 or data.shape[0] < min_height or data.shape[1] < min_width:
        return frame
    try:
        bright = data[:, :, :3].max(axis=2) > int(threshold)
    except (TypeError, ValueError):
        return frame
    rows = bright.any(axis=1)
    cols = bright.any(axis=0)
    if not rows.any() or not cols.any():
        return frame
    if rows.all() and cols.all():
        return frame
    ys = np.flatnonzero(rows)
    xs = np.flatnonzero(cols)
    top, bottom = int(ys[0]), int(ys[-1]) + 1
    left, right = int(xs[0]), int(xs[-1]) + 1
    if (bottom - top) < int(min_height) or (right - left) < int(min_width):
        return frame
    if top == 0 and left == 0 and bottom == data.shape[0] and right == data.shape[1]:
        return frame
    return data[top:bottom, left:right].copy()


def parse_foreground_package(dumpsys_text: str) -> str | None:
    """Package in front of the screen from `dumpsys activity activities`.

    Reads the resumed activity lines first (`mResumedActivity=ActivityRecord{...
    u0 com.pkg/.Main}`) and falls back to `mCurrentFocus`.  Returns None when
    the dump names no activity.
    """
    import re

    text = str(dumpsys_text or "")
    pattern = re.compile(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/[A-Za-z0-9_.$]+")
    for key in ("mResumedActivity", "topResumedActivity", "ResumedActivity",
                "mFocusedApp", "mCurrentFocus"):
        for line in text.splitlines():
            if key in line:
                found = pattern.search(line)
                if found:
                    return found.group(1)
    return None


def relaunch_decision(pid_alive: bool, foreground: str | None,
                      package: str) -> str:
    """What a bad frame may do to the game: skip, resume or launch.

    `skip`: the game process is alive and already in front; a HOME and a
    monkey launch only close and reopen it (the 10-second restart loop).
    `resume`: alive but behind (HOME pressed): bring it back without
    force-stopping or closing it.  `launch`: the process is really gone.
    """
    if not pid_alive:
        return "launch"
    if foreground == package:
        return "skip"
    return "resume"

# The game bar is the top strip that holds the lobby row and the match clock.
# A window on top of the game can leave the middle of the frame readable, so
# the black and frozen checks pass while the bar is gone.  A flat overlay has
# almost no grey-level spread; a real bar keeps text, icons and a background.
BAR_BAND_FRACTION = 0.08
BAR_MIN_CONTRAST = 12.0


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
        if int(min_short_side) == CAPTURE_MIN_SHORT_SIDE:
            return (
                f"frame {width}x{height} is below 1080-class: the short side is "
                f"{short}, needs {min_short_side}"
            )
        return (
            f"frame {width}x{height} is below the capture floor for this "
            f"device: the short side is {short}, needs {min_short_side}"
        )
    return None


def bar_reason(frame, min_contrast: float = BAR_MIN_CONTRAST,
               band: float = BAR_BAND_FRACTION) -> str | None:
    """`game bar is covered` when the top strip is a flat block.

    The rule reads the grey-level spread of the strip, not one pixel: a real
    bar has text and icons, and an overlay that hides it is close to one
    colour.  The message carries the measured contrast and the limit, so a
    refused frame says what to look at.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    data = np.asarray(frame)
    if data.ndim != 3 or data.shape[0] < 64 or data.shape[1] < 64:
        return None
    height = int(data.shape[0])
    share = min(0.25, max(0.01, float(band)))
    rows = max(8, int(round(height * share)))
    strip = data[:rows]
    channels = int(strip.shape[2])
    if channels == 3:
        gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    elif channels == 4:
        gray = cv2.cvtColor(strip, cv2.COLOR_BGRA2GRAY)
    else:
        return ("game bar is unreadable: the frame has %d channels, "
                "needs 3 or 4" % channels)
    contrast = float(gray.std())
    if contrast < float(min_contrast):
        return ("game bar is covered by another window: contrast %.1f, "
                "needs %g" % (contrast, min_contrast))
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
    """Stateful frame check: black, empty, repeated and covered frames are bad."""

    def __init__(self, repeats: int = 3, black_mean: float = 3.0,
                 black_share: float = 0.96, min_short_side: int = 0,
                 check_bar: bool = False, note=None):
        self.repeats = max(1, int(repeats))
        self.min_short_side = max(0, int(min_short_side))
        self.black_mean = float(black_mean)
        self.black_share = float(black_share)
        self.check_bar = bool(check_bar)
        self.note = note
        self.last_digest: str | None = None
        self.same = 0
        self.bad = 0
        self.last_reason: str | None = None
        self.last_noted: str | None = None

    def _refused(self, reason: str) -> str:
        """One refusal: count it, keep the reason, log a change once."""
        self.last_reason = reason
        self.bad += 1
        if self.note is not None and reason != self.last_noted:
            self.last_noted = reason
            try:
                self.note("frame refused: %s" % reason)
            except Exception:
                # A logger must not turn a bad frame into a crash.
                pass
        return reason

    def check(self, frame) -> str | None:
        """Return a reason (`black`, `frozen`, `no_frame`, `game bar ...`) or None."""
        if frame is None:
            return self._refused("no_frame")
        try:
            import cv2  # noqa: F401
            import numpy as np
        except ImportError:
            self.last_reason = None
            return None
        small = size_reason(frame, self.min_short_side)
        if small is not None:
            return self._refused(small)
        reason = black_reason(frame, self.black_mean, self.black_share)
        if reason is not None:
            return self._refused(reason)
        if self.check_bar:
            covered = bar_reason(frame)
            if covered is not None:
                return self._refused(covered)
        data = np.asarray(frame)
        code = cv2.COLOR_BGR2GRAY if data.shape[2] == 3 else cv2.COLOR_BGRA2GRAY
        gray = cv2.cvtColor(data, code)
        digest = hashlib.blake2b(gray[::8, ::8].tobytes(),
                                 digest_size=8).hexdigest()
        if digest == self.last_digest:
            self.same += 1
            if self.same >= self.repeats:
                return self._refused("frozen")
        else:
            self.last_digest = digest
            self.same = 0
        self.last_reason = None
        return None

    def reset(self) -> None:
        self.last_digest = None
        self.same = 0
        self.last_reason = None
        self.last_noted = None


class FrozenScreen:
    """Restart a game that stays frozen for a minute.

    `note(reason, now)` starts the timer on a frozen reason and returns True
    once the frozen run reaches `seconds`. Any other reason and a good frame
    reset the timer, so a loading screen or a static menu never restarts the
    game.
    """

    def __init__(self, seconds: float = FROZEN_RESTART_SECONDS):
        self.seconds = max(1.0, float(seconds))
        self.since: float | None = None

    def note(self, reason, now: float) -> bool:
        text = str(reason or "").strip().lower()
        if not text.startswith("frozen"):
            self.since = None
            return False
        if self.since is None:
            self.since = float(now)
            return False
        return float(now) - self.since >= self.seconds

    def reset(self) -> None:
        self.since = None
