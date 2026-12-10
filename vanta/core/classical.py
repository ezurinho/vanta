"""Provisional HSV detections for shells and the ball.

There are no trained weights in this repository yet. This detector exists so
the live route can still dodge *something* on day one: it finds saturated,
compact contours in HSV and a white, dark-patched ball-like disc. It is a
fallback, not a peer of the ONNX model:

* it only knows the palette in `assets/projectiles.toml`;
* a projectile whose colour is not in that palette is invisible;
* two objects close together can merge into one contour;
* it cannot name a brawler, a wall or a bush.

The tracker and the dodge use the same normalized contract as the model path,
so replacing this detector with weights does not change their inputs.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass

from .geometry import Rect
from .projectiles import ClassicalConfig
from .vision import BALL, PROJECTILE, Detection


@dataclass
class ClassicalProjectileDetector:
    name = "hsv fallback"
    config: ClassicalConfig = ClassicalConfig()
    frames: int = 0
    errors: int = 0
    last_error: str | None = None

    def __post_init__(self):
        # One history per kind, not one point: a frame can draw several
        # shells.  Each previous point is consumed by at most one contour so
        # two blobs in one frame cannot both claim the same old shell.
        self._previous: dict[str, list[tuple[float, float, float]]] = {}
        # A grey copy of the last frame: a static barrel top and a shell have
        # the same shape, but only one of them changes pixels.
        self._previous_gray = None

    def detect(self, frame, now: float | None = None) -> list[Detection]:
        """Projectile and ball boxes in frame pixels.

        `now` is optional so a test can drive speed without a clock; the live
        scene calls it once per frame and gets monotonic time.
        """
        self.last_error = None
        try:
            import cv2
            import numpy as np
        except ImportError as error:
            self.errors += 1
            self.last_error = "hsv fallback needs opencv-python and numpy: %s" % error
            return []
        if frame is None or getattr(frame, "shape", None) is None:
            self.errors += 1
            self.last_error = "hsv fallback received no frame"
            return []
        height, width = int(frame.shape[0]), int(frame.shape[1])
        if width < 32 or height < 32:
            return []
        moment = time.monotonic() if now is None else float(now)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        previous = self._previous_gray
        if previous is not None and previous.shape != gray.shape:
            previous = None
        out: list[Detection] = []
        out.extend(self._projectiles(cv2, np, hsv, width, height, moment,
                                     gray, previous))
        out.extend(self._ball(cv2, np, hsv, width, height))
        self._previous_gray = gray
        self.frames += 1
        return out

    def _projectiles(self, cv2, np, hsv, width: int, height: int,
                     now: float, gray=None, previous=None) -> list[Detection]:
        difference = None
        if previous is not None:
            difference = cv2.absdiff(gray, previous)
        mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
        for low, high in self.config.hue_ranges:
            mask = cv2.bitwise_or(
                mask, cv2.inRange(
                    hsv, (low, self.config.min_saturation,
                          self.config.min_value),
                    (high, 255, 255)))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE,
                                np.ones((3, 3), dtype=np.uint8))
        contours, _hierarchy = cv2.findContours(
            mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        smallest = self.config.min_radius * min(width, height)
        largest = self.config.max_radius * min(width, height)
        found = []
        for contour in contours:
            area = float(cv2.contourArea(contour))
            perimeter = float(cv2.arcLength(contour, True))
            if area <= 0.0 or perimeter <= 0.0:
                continue
            (cx, cy), radius = cv2.minEnclosingCircle(contour)
            if radius < smallest or radius > largest:
                continue
            circularity = 4.0 * math.pi * area / (perimeter * perimeter)
            if circularity < self.config.circularity:
                continue
            # A ring, an arc and a thin slash all have a high circularity
            # and a low fill: the contour occupies little of its own disc.
            # A shell is a filled disc, so fill separates it from the
            # player ring and the zone circles.
            fill = area / (math.pi * radius * radius)
            if fill < self.config.min_fill:
                continue
            if not (0.0 <= cx < width and 0.0 <= cy < height):
                continue
            if not (self.config.arena_top <= cy / height
                    <= self.config.arena_bottom):
                # A saturated blob in the top bar or the joystick strip is
                # UI, not a shell.  The bounds live in the config.
                continue
            if not self._moving(PROJECTILE, cx, cy, width, height, now, fill):
                continue
            if difference is not None and not self._moved_pixels(
                    np, difference, cx, cy, radius):
                # A static barrel top can hop between its neighbours and
                # look like a shell for one frame.  The pixels of a shell
                # change; the pixels of a barrel do not.
                continue
            score = min(0.99, 0.35 + 0.50 * circularity + 0.14 * fill)
            found.append(Detection(
                PROJECTILE, Rect(cx - radius, cy - radius,
                                 cx + radius, cy + radius), score))
        return found

    def _ball(self, cv2, np, hsv, width: int, height: int) -> list[Detection]:
        white = cv2.inRange(
            hsv, (0, 0, self.config.ball_min_value),
            (180, self.config.ball_max_saturation, 255))
        contours, _hierarchy = cv2.findContours(
            white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        smallest = self.config.min_radius * min(width, height)
        largest = self.config.max_radius * min(width, height)
        found = []
        for contour in contours:
            area = float(cv2.contourArea(contour))
            perimeter = float(cv2.arcLength(contour, True))
            if area <= 0.0 or perimeter <= 0.0:
                continue
            (cx, cy), radius = cv2.minEnclosingCircle(contour)
            if radius < smallest or radius > largest:
                continue
            circularity = 4.0 * math.pi * area / (perimeter * perimeter)
            if circularity < self.config.circularity:
                continue
            x1 = max(0, int(cx - radius))
            y1 = max(0, int(cy - radius))
            x2 = min(width, int(cx + radius) + 1)
            y2 = min(height, int(cy + radius) + 1)
            if x2 <= x1 or y2 <= y1:
                continue
            # Measure the dark patch inside the disc, not the black scene
            # around the circle's bounding box: the corners made a white ball
            # look mostly dark.
            disk = np.zeros(hsv.shape[:2], dtype=np.uint8)
            cv2.drawContours(disk, [contour], -1, 255, -1)
            inside = disk[y1:y2, x1:x2] > 0
            if not inside.any():
                continue
            dark = (hsv[y1:y2, x1:x2, 2] < 80)[inside].mean()
            if not self.config.ball_dark_min <= dark <= self.config.ball_dark_max:
                continue
            # A ball at rest is still the objective. The speed gate is for
            # shells, where a static saturated blob is usually scenery.
            score = min(0.99, 0.40 + 0.45 * circularity + 0.10 * (1.0 - dark))
            found.append(Detection(
                BALL, Rect(cx - radius, cy - radius, cx + radius, cy + radius),
                score))
        return found

    def _moved_pixels(self, np, difference, x: float, y: float,
                      radius: float) -> bool:
        """Whether the disc showed enough change against the last frame."""
        height, width = difference.shape[:2]
        pad = int(radius) + 1
        x1, x2 = max(0, int(x) - pad), min(width, int(x) + pad + 1)
        y1, y2 = max(0, int(y) - pad), min(height, int(y) + pad + 1)
        if x2 <= x1 or y2 <= y1:
            return False
        yy, xx = np.ogrid[y1:y2, x1:x2]
        inside = ((xx - x) ** 2 + (yy - y) ** 2) <= radius * radius
        if not inside.any():
            return False
        changed = difference[y1:y2, x1:x2] > self.config.motion_threshold
        return float(changed[inside].mean()) >= self.config.min_motion

    def _moving(self, kind: str, x: float, y: float, width: int,
                height: int, now: float, fill: float = 1.0) -> bool:
        """Require a shell speed, and two sightings for a ragged blob.

        The history is per contour point: the nearest point from an earlier
        frame within `match_radius` is this shell, and it is removed so a
        second shell in the same frame gets its own partner.  A static blob
        matches itself with zero speed and is rejected.  A blob that jumps
        faster than `max_speed` is a cut effect, not a shell.  With no
        partner, only a clean disc (`fill >= first_fill`) is trusted on one
        sighting; a ragged one waits for the next frame to prove it moves.
        """
        history = self._previous.setdefault(kind, [])
        window = self.config.history_ms / 1000.0
        # Only earlier frames can be a partner: a point added by this frame
        # is the next frame's business, not this contour's.
        history[:] = [point for point in history
                      if 0.0 <= now - point[2] <= window]
        radius = self.config.match_radius * min(width, height)
        best = None
        for index, (previous_x, previous_y, previous_at) in enumerate(history):
            if previous_at >= now - 1e-6:
                # A point from this frame is another contour, not the
                # previous position of this one.  Keep it for the next
                # frame, never match it here.
                continue
            gap = math.hypot(x - previous_x, y - previous_y)
            if gap <= radius and (best is None or gap < best[0]):
                best = (gap, index)
        moving = True
        if best is not None:
            gap, index = best
            previous_x, previous_y, previous_at = history.pop(index)
            dt = now - previous_at
            if dt <= 1e-6:
                moving = False
            else:
                speed = gap / min(width, height) / dt
                moving = (self.config.min_speed <= speed
                          <= self.config.max_speed)
        else:
            moving = fill >= self.config.first_fill
        history.append((float(x), float(y), float(now)))
        if len(history) > 32:
            del history[:-32]
        return moving
