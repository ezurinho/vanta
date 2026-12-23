"""Block every touch on a frame that looks like a payment screen.

The farm must never tap a price, a green pay control or a Brawl Pass sheet.
This guard reads the last captured frame before a device action.  A visual
check is cheap and runs on every frame; OCR (when available) runs only on a
frame that already looks like a modal, a pass page or a green action, so a
match frame does not pay for text recognition.

The guard is shared by menu taps and combat input.  When it blocks, the caller
gets False and an `on_block` callback stops and relaunches the game.  The
caller must not send the touch.
"""
from __future__ import annotations

import hashlib
import os
import re

PRICE = re.compile(r"(?:US\s*\$|\$|€|£)\s*\d", re.IGNORECASE)
PASS_WORDS = re.compile(r"BRAWL\s*PASS|PASS\s*PLUS|VAULT|PURCHASE|ADD\s+CARD|"
                        r"ADD\s+PAYPAL|GOOGLE\s+PLAY", re.IGNORECASE)
# Buttons the farm must never press, even on a frame that is not a pay
# sheet: a team invite, a brawler unlock or upgrade, a shop buy, the pass
# vault and anything priced in gems.  The words come from the never-spend
# list brawlfarm enforces in code.
NEVER_TAP = re.compile(
    r"\bACCEPT\b|\bEQUIP\s+NOW\b|\bUPGRADE\b|\bBUY\b|\bVAULT\b|\bGET\b|"
    r"\b\d[\d,]*\s*GEMS?\b", re.IGNORECASE)


def _digest(frame):
    try:
        import cv2
        import numpy as np
        data = np.asarray(frame)
        if data.ndim != 3 or data.shape[0] < 8 or data.shape[1] < 8:
            return "small"
        gray = cv2.cvtColor(data, cv2.COLOR_BGR2GRAY)
        return hashlib.blake2b(gray[::8, ::8].tobytes(),
                               digest_size=8).hexdigest()
    except Exception:
        return "frame-%s" % id(frame)


def _shares(frame):
    """Bright and dark shares, and a green control in the lower half."""
    import cv2
    import numpy as np
    data = np.asarray(frame)
    # Shares and a green control are scale-free.  A quarter-size frame keeps
    # the same fractions and runs this check on every frame without turning
    # a 720p capture into a 450 ms stop.
    if data.shape[0] > 360 or data.shape[1] > 640:
        data = cv2.resize(data, None, fx=0.25, fy=0.25,
                          interpolation=cv2.INTER_AREA)
    height, width = data.shape[:2]
    gray = cv2.cvtColor(data, cv2.COLOR_BGR2GRAY)
    dark = float((gray < 20).mean())
    top = data[0:max(1, int(0.14 * height)), int(0.80 * width):]
    top_bright = float((cv2.cvtColor(top, cv2.COLOR_BGR2GRAY) > 175).mean())
    bottom = data[int(0.55 * height):]
    hsv = cv2.cvtColor(bottom, cv2.COLOR_BGR2HSV)
    green = (((hsv[:, :, 0] >= 35) & (hsv[:, :, 0] <= 85)
              & (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 130))
             .astype(np.uint8) * 255)
    green = cv2.morphologyEx(green, cv2.MORPH_CLOSE,
                             np.ones((9, 9), dtype=np.uint8))
    contours, _ = cv2.findContours(green, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    green_button = False
    for contour in contours:
        x, y, box_w, box_h = cv2.boundingRect(contour)
        if box_w < 0.12 * width or box_h < 0.035 * height:
            continue
        area = cv2.contourArea(contour)
        if area / float(max(1, box_w * box_h)) >= 0.50:
            green_button = True
            break
    return {"dark": dark, "top_bright": top_bright,
            "green": green_button, "width": width, "height": height}


def read_text(frame) -> str:
    """OCR the top-right and bottom bands in memory, with no temp file."""
    try:
        import numpy as np
        import pytesseract
        from PIL import Image
    except ImportError:
        return ""
    binary = os.environ.get("VANTA_TESSERACT")
    if binary:
        pytesseract.pytesseract.tesseract_cmd = binary
    elif os.path.isfile(r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        pytesseract.pytesseract.tesseract_cmd = \
            r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    data = np.asarray(frame)
    height, width = data.shape[:2]
    crops = [data[0:int(0.32 * height), :],
             data[int(0.70 * height):, :]]
    text = []
    for crop in crops:
        try:
            image = Image.fromarray(crop[:, :, ::-1])
            text.append(pytesseract.image_to_string(image, config="--psm 6"))
        except Exception:
            continue
    return " ".join(text)


class PurchaseGuard:
    """Visual and, only when needed, OCR proof that a frame is a pay screen."""

    def __init__(self, reader=None):
        self.reader = reader or read_text
        self._digest = None
        self._blocked = False
        self._reason = ""
        self._evidence = ""

    @property
    def blocked(self) -> bool:
        return self._blocked

    @property
    def reason(self) -> str:
        return self._reason

    def inspect(self, frame, screen=None) -> tuple[bool, str]:
        if frame is None:
            return False, ""
        digest = _digest(frame)
        if digest == self._digest:
            return self._blocked, self._reason
        self._digest = digest
        self._blocked = False
        self._reason = ""
        self._evidence = ""
        try:
            shares = _shares(frame)
        except Exception:
            return False, ""
        # A Brawl Pass sheet is bright at the top right and has a lit lower
        # band.  A real lobby has dark NEWS/FRIENDS cards there.
        pass_sheet = (shares["top_bright"] >= 0.72
                      and shares["dark"] < 0.55)
        # The Google Play sheet is very dark and is not a pass header.  A
        # touch on it is never safe, even when OCR is unavailable.
        dark_sheet = shares["dark"] >= 0.45
        modal = shares["dark"] >= 0.20
        suspect = pass_sheet or dark_sheet or modal or shares["green"]
        if not suspect:
            return False, ""
        text = ""
        try:
            text = self.reader(frame) or ""
        except Exception:
            text = ""
        self._evidence = text.strip()[-180:]
        never = NEVER_TAP.search(text)
        if PRICE.search(text):
            self._blocked = True
            self._reason = "price symbol on a pay-like frame"
        elif pass_sheet and PASS_WORDS.search(text):
            self._blocked = True
            self._reason = "Brawl Pass sheet"
        elif never:
            self._blocked = True
            self._reason = "never-tap word: %s" % never.group(0).upper()
        elif pass_sheet and not text:
            # No OCR is not proof of safety on a full pass sheet.
            self._blocked = True
            self._reason = "Brawl Pass sheet (unreadable text)"
        elif shares["green"] and modal:
            self._blocked = True
            self._reason = "green pay control under a dark modal"
        elif dark_sheet:
            self._blocked = True
            self._reason = "dark purchase sheet"
        return self._blocked, self._reason


def _difference(left, right) -> float:
    """Mean grey difference at 32x18, or 1.0 when the shapes differ."""
    try:
        import cv2
        import numpy as np
        if left is None or right is None:
            return 1.0
        a = np.asarray(left)
        b = np.asarray(right)
        if a.shape[:2] != b.shape[:2]:
            return 1.0
        ga = cv2.resize(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (32, 18))
        gb = cv2.resize(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (32, 18))
        return float(np.abs(ga.astype(float) - gb.astype(float)).mean() / 255.0)
    except Exception:
        return 1.0


class TapGuard:
    """One shared gate for menu and combat touches.

    `fresh_frame` is an independent ADB PNG capture.  Menu and nudge touches
    are compared with it before they leave: a stale scrcpy frame cannot
    authorize a tap on a real payment sheet.  A different fresh scene blocks
    the touch and asks the source to fail over; a purchase scene stops the
    app.
    """

    FRESH_KINDS = ("menu", "nudge")
    STALE_DIFFERENCE = 0.18

    def __init__(self, detector=None, on_block=None, emit=None,
                 fresh_frame=None, on_stale=None):
        self.detector = detector or PurchaseGuard()
        self.on_block = on_block
        self.emit = emit
        self.fresh_frame = fresh_frame
        self.on_stale = on_stale
        self.seen = 0
        self.cancelled = 0
        self._blocked = False
        self._reason = ""
        self._frame = None
        self._frame_digest = None
        self._handled = False
        self._fresh_digest = None
        self._fresh_blocked = False
        self._fresh_reason = ""

    def see(self, frame, screen=None):
        if frame is None:
            return
        self.seen += 1
        self._frame = frame
        digest = _digest(frame)
        if digest != self._frame_digest:
            self._handled = False
            self._frame_digest = digest
        if screen in ("match", "disconnect", "result"):
            # A purchase sheet cannot open over the match HUD.  The Idle
            # Disconnect card is also a dark modal; its only action is RELOAD,
            # and the dark-sheet rule would block that recovery.  Inspecting a
            # changing 720p frame every pass costs ~450 ms and starves the
            # capture cycle; other menu screens still get the full check.
            self._blocked = False
            self._reason = ""
            return
        try:
            blocked, reason = self.detector.inspect(frame, screen=screen)
        except Exception:
            return
        self._blocked = bool(blocked)
        self._reason = reason

    def _fresh(self) -> bool:
        """Verify the scene with a new ADB PNG; False means do not touch."""
        if self.fresh_frame is None:
            return True
        try:
            fresh = self.fresh_frame()
        except Exception as error:
            self._blocked = True
            self._reason = "fresh capture failed: %s" % (
                str(error) or type(error).__name__)
            return False
        if fresh is None:
            self._blocked = True
            self._reason = "fresh capture returned no frame"
            return False
        digest = _digest(fresh)
        if digest != self._fresh_digest:
            self._fresh_digest = digest
            try:
                self._fresh_blocked, self._fresh_reason = \
                    self.detector.inspect(fresh)
            except Exception:
                self._fresh_blocked = True
                self._fresh_reason = "fresh frame inspection failed"
        if self._fresh_blocked:
            self._blocked = True
            self._reason = self._fresh_reason or "purchase screen"
            return False
        difference = _difference(self._frame, fresh)
        if difference >= self.STALE_DIFFERENCE:
            self._blocked = True
            self._reason = "stale source frame (diff %.2f)" % difference
            if self.on_stale is not None:
                try:
                    self.on_stale(self._reason)
                except Exception:
                    pass
            return False
        return True

    def allow(self, kind: str = "tap") -> bool:
        if not self._blocked and kind in self.FRESH_KINDS:
            if not self._fresh():
                # `_fresh` may have blocked the frame and called no kill yet.
                pass
        if not self._blocked:
            return True
        self.cancelled += 1
        if self.emit is not None:
            try:
                self.emit("tap_guard", kind=kind, reason=self._reason,
                          cancelled=self.cancelled)
            except Exception:
                pass
        purchase = any(word in self._reason.lower() for word in (
            "price", "pay", "purchase", "brawl pass", "sheet", "vault",
            "gem"))
        if not self._handled and purchase:
            self._handled = True
            if self.on_block is not None:
                try:
                    self.on_block(self._reason)
                except Exception:
                    pass
        return False
