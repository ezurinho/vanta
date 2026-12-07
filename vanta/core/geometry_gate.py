"""One gate for the viewport: no geometry, no read.

The composition and the HUD zones are fractions of the frame, but the touch
targets, the bars' pixel sizes and the input classifier are pixels. A rotated
phone or a resized emulator window therefore makes every read and every tap a
guess, exactly like a frame from a menu makes a combat read a guess.

`GeometryGate` remembers the viewport a run resolved and answers `ok` only
while the frames match it. A different size is `geometry_mismatch` for that
frame: the caller skips its readers, reports the reason, and only after the
new geometry is adopted (and its layout rescaled) does reading resume. An
unsupported size is never adopted by `Bot`: a live run stops with that reason
instead of tapping at a viewport it cannot place.

Rotation is not a special case: `1920x1080` -> `1080x1920` is just a size that
does not match, and the same check catches both.
"""
from __future__ import annotations

from dataclasses import dataclass

from .gate import GEOMETRY_MISMATCH, OK


@dataclass(frozen=True)
class GeometryReading:
    """The viewport of one frame and whether it can be read."""

    width: int
    height: int
    reason: str = OK
    active: tuple[int, int] | None = None
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.reason == OK


class GeometryGate:
    """The active viewport, and the frame that no longer fits it."""

    def __init__(self, width: int | None = None, height: int | None = None):
        self.width = int(width) if width else None
        self.height = int(height) if height else None
        self.pending: tuple[int, int] | None = None
        self.reason = OK
        self.detail = ""

    @property
    def active(self) -> tuple[int, int] | None:
        if self.width is None or self.height is None:
            return None
        return (self.width, self.height)

    def adopt(self, width: int, height: int) -> None:
        """Make `width x height` the geometry every reader uses."""
        self.width, self.height = int(width), int(height)
        self.pending = None
        self.reason = OK
        self.detail = ""

    def check(self, width: int, height: int) -> GeometryReading:
        """The reading for a frame of this size, without changing the gate."""
        width, height = int(width), int(height)
        if self.width is None or self.height is None:
            self.adopt(width, height)
            return GeometryReading(width, height, OK, self.active)
        if (width, height) == (self.width, self.height):
            self.pending = None
            self.reason = OK
            self.detail = ""
            return GeometryReading(width, height, OK, self.active)
        self.pending = (width, height)
        self.reason = GEOMETRY_MISMATCH
        self.detail = "%dx%d while %dx%d is active" % (
            width, height, self.width, self.height)
        return GeometryReading(width, height, GEOMETRY_MISMATCH,
                               self.active, self.detail)

    def resolve(self) -> bool:
        """Adopt the pending size, if any. Returns whether it changed."""
        if self.pending is None:
            return False
        self.adopt(*self.pending)
        return True

