"""Measure the one wide button at the bottom of the brawler select screen.

The select screen moves with the viewport and the game update, so a fixed
point is a guess.  This reader finds the large bright, saturated control in
the bottom band and returns its centre in pixels and as a frame fraction.
It deliberately rejects small icons and tall panels: a button is one wide
horizontal run, not a portrait or a dock icon.
"""
from __future__ import annotations

from dataclasses import dataclass

BAND_TOP = 0.85
MIN_WIDTH = 0.15          # share of the full frame width
MIN_ASPECT = 1.8
MAX_ASPECT = 12.0
MIN_FILL = 0.45           # share of the bounding box that is lit
MIN_BRIGHT = 110
MIN_SATURATION = 100
# Brawl Stars paints the primary action yellow (SELECT, PLAY).  A green
# button is accepted too; the blue TRY control and gray icons are not.
MIN_HUE = 15
MAX_HUE = 95


@dataclass(frozen=True)
class PickButton:
    """One measured control, in frame fractions and in pixels."""

    center: tuple[float, float]
    pixels: tuple[int, int]
    box: tuple[int, int, int, int]
    area: int
    confidence: float = 0.0

    def as_dict(self) -> dict:
        return {
            "center": [round(self.center[0], 6), round(self.center[1], 6)],
            "pixels": list(self.pixels),
            "box": list(self.box),
            "area": self.area,
            "confidence": round(self.confidence, 3),
        }


def find_pick_button(frame, band_top: float = BAND_TOP) -> PickButton | None:
    """The widest bright control in the bottom band, or None.

    `frame` is BGR, as OpenCV and the live route deliver it.  The function
    returns None when OpenCV is absent or the frame is too small; a caller
    never treats a guess as a measurement.
    """
    if frame is None or not hasattr(frame, "shape"):
        return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    height, width = frame.shape[:2]
    if width < 320 or height < 180:
        return None
    top = max(0, min(height - 2, int(round(float(band_top) * height))))
    crop = frame[top:height]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    mask = ((hsv[:, :, 0] >= MIN_HUE)
            & (hsv[:, :, 0] <= MAX_HUE)
            & (hsv[:, :, 1] >= MIN_SATURATION)
            & (hsv[:, :, 2] >= MIN_BRIGHT)).astype(np.uint8) * 255
    # The button has text and icons on it; close the holes so one contour is
    # the whole control, not its glyphs.
    kernel = np.ones((9, 9), dtype=np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _hierarchy = cv2.findContours(
        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    best_score = 0.0
    for contour in contours:
        x, y, box_width, box_height = cv2.boundingRect(contour)
        if box_width < MIN_WIDTH * width or box_height < 0.06 * height:
            continue
        if box_height > 0.85 * crop.shape[0]:
            continue
        aspect = box_width / float(box_height)
        if not (MIN_ASPECT <= aspect <= MAX_ASPECT):
            continue
        area = int(cv2.contourArea(contour))
        if area <= 0:
            continue
        fill = area / float(box_width * box_height)
        if fill < MIN_FILL:
            continue
        # Prefer the largest control: the select button dwarfs the small
        # secondary buttons that share the same band.
        score = float(area)
        if score > best_score:
            best_score = score
            best = (x, y + top, box_width, box_height, area)
    if best is None:
        return None
    x, y, box_width, box_height, area = best
    pixel_x = int(round(x + box_width / 2.0))
    pixel_y = int(round(y + box_height / 2.0))
    # Stay inside the frame even after a one-pixel rounding.
    pixel_x = max(0, min(width - 1, pixel_x))
    pixel_y = max(0, min(height - 1, pixel_y))
    # Confidence is shape evidence, not a coin flip: a filled wide rectangle
    # scores high, a thin or ragged strip scores low.  Keep it below certainty
    # because this is a colour/shape measurement, not a trained classifier.
    fill_score = min(1.0, fill / 0.70)
    aspect_score = max(0.0, 1.0 - abs(aspect - 3.5) / 6.0)
    confidence = max(0.50, min(0.99, 0.65 * fill_score
                                   + 0.35 * aspect_score))
    return PickButton(
        center=(pixel_x / float(width), pixel_y / float(height)),
        pixels=(pixel_x, pixel_y),
        box=(int(x), int(y), int(box_width), int(box_height)),
        area=area,
        confidence=confidence,
    )


def annotate_pick(frame, button: PickButton | None, index: int):
    """Return a copy with the measured box and confidence drawn on it.

    A frame without a button is still kept: it is the evidence of what the
    game showed at that instant, and the label says `none` instead of making
    up a rectangle.
    """
    try:
        import cv2
    except ImportError:
        return frame
    image = frame.copy()
    if button is None:
        cv2.putText(image, "PICK %02d none" % index, (24, 48),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2,
                    cv2.LINE_AA)
        return image
    x, y, width, height = button.box
    cv2.rectangle(image, (x, y), (x + width, y + height),
                  (0, 255, 0), 3)
    label = "PICK %02d %.3f" % (index, button.confidence)
    cv2.putText(image, label, (max(4, x), max(26, y - 10)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2,
                cv2.LINE_AA)
    return image
