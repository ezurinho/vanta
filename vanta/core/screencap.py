"""Screen capture for the draft reader: grab a screen region into a PNG.

First capture step of the live draft route. `grab_region(rect)` takes a
rectangle in screen pixels (`x, y, width, height`) or None for the primary
monitor, grabs it with Pillow's `ImageGrab` and saves it as a PNG in a
temporary folder. The path is then read by `draft_ocr.read_draft` exactly
like a screenshot the player saved by hand.

Pillow is imported lazily: without it the call returns an explicit error
instead of raising. Nothing is captured when the rectangle is invalid, and
the caller always gets `(path, error)` so a failed grab is never mistaken
for an empty screen.
"""
from __future__ import annotations

import os
import tempfile


def parse_rect(text):
    """`"x,y,w,h"` -> `(x, y, w, h)` or None when the text is not a rectangle.

    Whole numbers only; a negative origin or a zero size is refused so the
    grabber never receives a box that cannot hold a draft slot.
    """
    parts = [part.strip() for part in str(text or "").split(",")]
    if len(parts) != 4:
        return None
    try:
        x, y, w, h = [int(float(part)) for part in parts]
    except ValueError:
        return None
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        return None
    return (x, y, w, h)


def grab_region(rect=None, path=None):
    """Grab `rect` (`x, y, w, h`) or the primary monitor into a PNG.

    Returns `(path, error)`: the PNG path and an empty error, or an empty
    path and the reason nothing was captured.
    """
    if rect is not None:
        if not isinstance(rect, (tuple, list)) or len(rect) != 4:
            return "", "screen rectangle must be x,y,w,h"
        try:
            x, y, w, h = [int(value) for value in rect]
        except (TypeError, ValueError):
            return "", "screen rectangle must be four whole numbers"
        if x < 0 or y < 0 or w <= 0 or h <= 0:
            return "", "screen rectangle must have x >= 0, y >= 0, w > 0, h > 0"
        bbox = (x, y, x + w, y + h)
    else:
        bbox = None
    try:
        from PIL import ImageGrab  # type: ignore
    except ImportError:
        return "", "Pillow is needed to capture the screen"
    try:
        image = ImageGrab.grab(bbox=bbox)
    except Exception as error:  # Pillow raises OSError on a locked display
        return "", "screen capture failed: %s" % error
    target = path or os.path.join(
        tempfile.mkdtemp(prefix="vanta-shot-"), "screen.png")
    try:
        image.save(target)
    except OSError as error:
        return "", "screenshot not saved: %s" % error
    return target, ""
