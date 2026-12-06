"""The dark track behind a health bar: one rule, two readers.

A bar is a dark navy track with the coloured fill starting at its left edge,
and only the fill shrinks with damage. Measured on a real damaged 1080p frame
the track is BGR (98, 48, 49) while the pink map right beside it is
(83, 44, 163): dark, blue-led and flat, which the map is not.

The scan walks a numpy row; the HUD walks pixels through a `Frame`. They ask
this module instead of keeping two copies of the thresholds, which had already
started to drift apart.
"""

TRACK_MAX = 132        # brightest channel of a track pixel
TRACK_BLUE_LEAD = 20   # blue leads both other channels by this much
TRACK_TOLERANCE = 28   # every channel stays this close to the track's first pixel


def _brightest(blue, green, red):
    """The brightest channel of a pixel, scalar or element-wise."""
    if hasattr(blue, "shape"):
        import numpy as np

        return np.maximum(np.maximum(blue, green), red)
    return max(blue, green, red)


def track_like(blue, green, red):
    """True where a pixel has the track's dark, blue-led colour.

    Accepts plain ints (the HUD's pixel walk) and numpy arrays (the scan's
    row), so both readers share the rule without sharing a data structure.
    The comparison is written once because it reads the same on both.
    """
    return ((_brightest(blue, green, red) < TRACK_MAX)
            & (blue > red + TRACK_BLUE_LEAD)
            & (blue > green + TRACK_BLUE_LEAD))


def close_to(blue, green, red, reference):
    """True where every channel is within `TRACK_TOLERANCE` of `reference`.

    The reference is the first track pixel, so a track of a slightly different
    navy still reads and the map's red stops the run. Like `track_like`, the
    comparison is written once and reads the same for ints and arrays.
    """
    b0, g0, r0 = reference
    return ((abs(blue - b0) <= TRACK_TOLERANCE)
            & (abs(green - g0) <= TRACK_TOLERANCE)
            & (abs(red - r0) <= TRACK_TOLERANCE))
