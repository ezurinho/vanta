"""Read the two numbers the farm must not guess: lobby cups and result cups.

The game uses a thick display font.  Windows OCR read `15757` as `15751` on
one pass and nothing on the next, so it cannot be the only reader.  RapidOCR
(on ONNX Runtime) reads both the yellow trophy strip and the white `+10`
reliably.  The reader still makes two different images of the same region and
accepts a value only when both answers agree.  A mismatch is `None` and the
report says `n/d`; it never averages or picks the prettier answer.

The crops are kept under `captures/ocr/` so the owner can look at exactly what
the engine saw.  `rapidocr-onnxruntime` is an optional dependency: without it
the reader falls back to the Windows engine, and without either it returns
`None` instead of a guessed number.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import time
from datetime import datetime

LOBBY_CUPS = (0.610, 0.018, 0.720, 0.060)
# The trophy delta sits at a different height on each result layout.
RESULT_BANDS = ((0.064, 0.162, 0.133, 0.236),)
# The pick screen prints the selected brawler's mastery as `157 / 1000`.
MASTERY_BAND = (0.10, 0.40, 0.32, 0.49)
# Our row of the 3v3 result panel: the gun's kills, the skull's deaths, and
# the fist's damage.  The icons are left of each crop, so only digits remain.
RESULT_KILLS = (0.050, 0.795, 0.095, 0.855)
RESULT_DEATHS = (0.125, 0.795, 0.175, 0.855)
RESULT_DAMAGE = (0.085, 0.860, 0.175, 0.930)
# The first player card, not three tight digit boxes.  The 1080p and 720p
# panels put the same card at different heights; the whole card lets the OCR
# keep the kills/deaths row together and the damage below it.
RESULT_CARD_1080 = (0.015, 0.735, 0.190, 0.900)
RESULT_CARD_720 = (0.010, 0.750, 0.190, 0.925)


class NumberOCR:
    """Two-pass number reader with a saved crop for every attempt."""

    _engine = None

    def __init__(self, root: str, runner=None, folder: str | None = None):
        self.root = root
        self.folder = folder or os.path.join(root, "captures", "ocr")
        self.runner = runner
        self.script = os.path.join(root, "scripts", "ocr_windows.ps1")
        self.last_error: str | None = None
        self.last_reason: str | None = None
        self.last_crops: list[str] = []
        self._cache: dict[tuple[str, tuple, str], int | None] = {}
        self._card_cache: dict[tuple, tuple[int, int, int] | None] = {}

    def read_lobby(self, frame) -> int | None:
        return self._read(frame, LOBBY_CUPS, "lobby")

    def read_result_delta(self, frame) -> int | None:
        last = None
        for index, band in enumerate(RESULT_BANDS):
            last = self._read(frame, band, "result%d" % index)
            if last is not None:
                return last
        self.last_reason = last or self.last_reason
        return None

    def read_mastery(self, frame) -> int | None:
        """The selected brawler's mastery points, from the pick screen.

        The panel also carries the brawler's power text, so the value is only
        accepted when it is printed as `N / 1000`.  One image with a valid
        slash is enough: the other variant exists to rescue a dropped digit,
        not to veto a well-formed reading.
        """
        self.last_error = None
        self.last_reason = None
        self.last_crops = []
        crop = self._crop(frame, MASTERY_BAND)
        if crop is None:
            self.last_reason = "empty crop"
            return None
        for index, image in enumerate(self._images(crop, "mastery")):
            path = self._save(image, "mastery", index)
            if path is None:
                continue
            self.last_crops.append(path)
            text = self._recognize(path, "mastery")
            match = re.search(r"(\d{1,4})\s*/\s*1000", text or "")
            if match is not None:
                value = int(match.group(1))
                if 0 <= value <= 1000:
                    return value
        self.last_reason = "no N/1000 reading"
        return None

    def read_result_stats(self, frame):
        """(kills, deaths, damage) from the first player card.

        The card is read as one crop, twice (colour and contrast), and both
        passes must produce the same three numbers.  That is more robust than
        three tight digit boxes: the old boxes were measured only for 720p and
        read nothing on the 1080p panels.  A missing zero or a waiting-for-
        others panel stays `None`; the caller then keeps the whole combat
        block `n/d` instead of filling it with a guess.
        """
        if frame is None or not hasattr(frame, "shape"):
            return None
        height = int(frame.shape[0])
        if self.runner is None and not self._rapid_available():
            # The old 720p digit boxes still work through Tesseract/Windows
            # OCR.  Keep that path when RapidOCR is absent; without either
            # engine the result stays None.
            return self._result_stats_regions(frame)
        box = RESULT_CARD_1080 if height >= 900 else RESULT_CARD_720
        crop = self._crop(frame, box)
        if crop is None:
            self.last_reason = "empty result card"
            return None
        digest = hashlib.blake2b(crop.tobytes(), digest_size=8).hexdigest()
        key = (height >= 900, digest)
        if key in self._card_cache:
            return self._card_cache[key]
        self.last_error = None
        self.last_reason = None
        self.last_crops = []
        candidates = []
        for index, image in enumerate(self._card_images(crop)):
            path = self._save(image, "result_card", index)
            if path is None:
                candidates.append(None)
                continue
            self.last_crops.append(path)
            if self.runner is not None:
                text = self.runner(path)
                values = [(int(value), 0.0, 0.0)
                          for value in re.findall(r"\d+", text or "")]
            else:
                values = self._rapid_card_values(path)
            candidates.append(self._result_card_tuple(values))
        if (candidates[0] is not None
                and candidates[0] == candidates[1]):
            self._card_cache[key] = candidates[0]
            return candidates[0]
        self.last_reason = "result card did not agree: %s" % candidates
        self._card_cache[key] = None
        return None

    # --------------------------------------------------------------- internals
    @staticmethod
    def _rapid_available() -> bool:
        try:
            import importlib.util

            return importlib.util.find_spec("rapidocr_onnxruntime") is not None
        except Exception:
            return False

    def _result_stats_regions(self, frame):
        if int(frame.shape[0]) >= 900:
            return None
        readings = []
        for region, kind in ((RESULT_KILLS, "result_kills"),
                             (RESULT_DEATHS, "result_deaths"),
                             (RESULT_DAMAGE, "result_damage")):
            value = self._read(frame, region, kind)
            if value is None or value < 0:
                return None
            readings.append(value)
        return tuple(readings)

    def _card_images(self, crop):
        from PIL import ImageOps

        raw = crop.convert("RGB")
        gray = ImageOps.autocontrast(crop.convert("L"))
        size = (crop.width * 3, crop.height * 3)
        return [raw.resize(size), gray.resize(size)]

    def _rapid_card_values(self, path: str):
        result = self._rapid(path)
        values = []
        for item in result or []:
            try:
                box, text = item[0], str(item[1])
            except (IndexError, TypeError, ValueError):
                continue
            digits = re.findall(r"\d+", text)
            if not digits:
                continue
            left = min(float(point[0]) for point in box)
            top = min(float(point[1]) for point in box)
            values.append((int("".join(digits)), left, top))
        return values

    @staticmethod
    def _result_card_tuple(values):
        """Order the two top numbers by x, then the lower damage number."""
        if len(values) != 3:
            return None
        ordered = sorted(values, key=lambda item: item[2])
        top = sorted(ordered[:2], key=lambda item: item[1])
        bottom = ordered[2]
        kills, deaths, damage = top[0][0], top[1][0], bottom[0]
        if not 0 <= kills <= 99 or not 0 <= deaths <= 99:
            return None
        if not 0 <= damage <= 2_000_000:
            return None
        return (kills, deaths, damage)

    def _read(self, frame, region, kind: str) -> int | None:
        self.last_error = None
        self.last_reason = None
        self.last_crops = []
        crop = self._crop(frame, region)
        if crop is None:
            self.last_reason = "empty crop"
            return None
        digest = hashlib.blake2b(crop.tobytes(), digest_size=8).hexdigest()
        key = (kind, tuple(region), digest)
        if key in self._cache:
            return self._cache[key]
        values = []
        for index, image in enumerate(self._images(crop, kind)):
            path = self._save(image, kind, index)
            if path is None:
                values.append(None)
                continue
            self.last_crops.append(path)
            text = ""
            for _attempt in range(2):
                text = self._recognize(path, kind)
                if text.strip():
                    break
                time.sleep(0.15)
            values.append(self._parse(text, signed=kind.startswith("result")))
        votes: dict[int, int] = {}
        for value in values:
            if value is not None:
                votes[value] = votes.get(value, 0) + 1
        for value, count in votes.items():
            if count >= 2:
                self._cache[key] = value
                return value
        self.last_reason = "no agreement: %s" % " / ".join(
            str(value) for value in values)
        self._cache[key] = None
        return None

    def _crop(self, frame, region):
        if frame is None:
            return None
        try:
            from PIL import Image
        except ImportError:
            return None
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = region
        left = max(0, min(width - 1, int(round(x1 * width))))
        top = max(0, min(height - 1, int(round(y1 * height))))
        right = max(left + 1, min(width, int(round(x2 * width))))
        bottom = max(top + 1, min(height, int(round(y2 * height))))
        # `frame` is BGR from OpenCV; PIL wants RGB.
        image = Image.fromarray(frame[top:bottom, left:right][:, :, ::-1])
        return image if image.width and image.height else None

    def _images(self, crop, kind: str):
        from PIL import ImageOps

        if kind == "lobby":
            raw = crop.convert("RGB")
            gray = ImageOps.autocontrast(crop.convert("L"))
            # Three readings, two must agree: one RapidOCR pass can drop a
            # digit, and a single miss must not turn a real lobby into n/d.
            return [raw.resize((904, 416)), gray.resize((904, 416)),
                    raw.resize((820, 380))]
        if kind == "mastery":
            raw = crop.convert("RGB")
            gray = ImageOps.autocontrast(crop.convert("L"))
            # The pick screen is a bright, painted panel: the white digits
            # survive contrast, but a hard threshold ate the slash and one
            # of the four digits in the real 1920 capture.
            return [raw.resize((crop.width * 3, crop.height * 3)),
                    gray.resize((crop.width * 3, crop.height * 3))]
        if kind.startswith("result_kills") or kind.startswith("result_deaths") \
                or kind.startswith("result_damage"):
            raw = crop.convert("RGB")
            gray = ImageOps.autocontrast(crop.convert("L"))
            # These are 30-80 px game digits on a blue panel.  Scaling up
            # keeps the rounded stroke; binarising dropped their centres.
            return [raw.resize((crop.width * 6, crop.height * 6)),
                    gray.resize((crop.width * 6, crop.height * 6))]
        gray = crop.convert("L")
        # Two different scales, not the same image twice: a glyph that the
        # first pass drops must have a chance to survive the second pass.
        return [gray.point(lambda pixel: 0 if pixel > 165 else 255)
                .resize((760, 520)),
                gray.point(lambda pixel: 0 if pixel > 175 else 255)
                .resize((640, 440))]

    def _save(self, image, kind: str, index: int) -> str | None:
        try:
            os.makedirs(self.folder, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            path = os.path.join(self.folder, "%s-%s-p%d.png"
                                % (kind, stamp, index + 1))
            image.save(path)
            return path
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return None

    def _parse(self, text, signed: bool) -> int | None:
        if not text:
            return None
        cleaned = re.sub(r"[^0-9+\-]", "", text)
        match = re.search(r"[+-]?\d+", cleaned)
        if match is None:
            return None
        try:
            value = int(match.group(0))
        except ValueError:
            return None
        if not signed and value < 0:
            return None
        return value

    def _recognize(self, path: str, kind: str) -> str:
        if self.runner is not None:
            return self.runner(path)
        if kind.startswith("result"):
            text = self._tesseract(path)
            if text:
                return text
        result = self._rapid(path)
        if result is not None:
            return self._rapid_text(result)
        return self._windows_ocr(path)

    def _tesseract(self, path: str) -> str:
        try:
            import pytesseract
            from PIL import Image
        except ImportError:
            self.last_error = "pytesseract is not installed"
            return ""
        binary = os.environ.get("VANTA_TESSERACT")
        if binary:
            pytesseract.pytesseract.tesseract_cmd = binary
        elif os.path.isfile(r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
            pytesseract.pytesseract.tesseract_cmd = \
                r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        try:
            return pytesseract.image_to_string(
                Image.open(path), config="--psm 6 -c "
                "tessedit_char_whitelist=0123456789+-").strip()
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return ""

    def _rapid(self, path: str):
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            self.last_error = "rapidocr-onnxruntime is not installed"
            return None
        try:
            if NumberOCR._engine is None:
                NumberOCR._engine = RapidOCR()
            result, _ = NumberOCR._engine(path)
            return result
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return None

    def _rapid_text(self, result) -> str:
        if not result:
            return ""
        boxes = []
        for item in result:
            try:
                box, text = item[0], item[1]
                boxes.append((min(point[0] for point in box), str(text)))
            except (IndexError, TypeError, ValueError):
                continue
        boxes.sort(key=lambda pair: pair[0])
        return "".join(text for _left, text in boxes)

    def _windows_ocr(self, path: str) -> str:
        if os.name != "nt":
            return ""
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = subprocess.SW_HIDE
        try:
            done = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", self.script, "-Path", path],
                capture_output=True, text=True, timeout=25, errors="replace",
                startupinfo=info,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as error:
            self.last_error = str(error) or type(error).__name__
            return ""
        if done.returncode != 0:
            self.last_error = (done.stderr or done.stdout or "").strip()[-300:]
            return ""
        return (done.stdout or "").strip()


def ocr_available(root: str) -> bool:
    """True when RapidOCR or the Windows helper can read a crop."""
    if os.environ.get("VANTA_OCR", "").strip().lower() in (
            "0", "false", "no", "off"):
        return False
    try:
        import importlib.util

        if importlib.util.find_spec("rapidocr_onnxruntime") is not None:
            return True
    except Exception:
        pass
    if os.name != "nt" or not os.path.isfile(os.path.join(root, "scripts",
                                                          "ocr_windows.ps1")):
        return False
    return bool(sys.platform == "win32")
