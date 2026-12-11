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

import functools
import hashlib
import os
import re
import subprocess
import sys
import time
from datetime import datetime

LOBBY_CUPS = (0.610, 0.018, 0.720, 0.060)
# The account trophy total is the pill next to the trophy icon at the top
# left.  The old lobby crop above is the power-point counter: on the real
# 1280x720 lobby it reads 12410 while the account has 15661.  This band is
# the same place on the 960x540, 1280x720 and 1920x1080 layouts.
TOTAL_BAND = (0.130, 0.010, 0.300, 0.100)
# A brawler card prints its trophy count just left of its name plate.  The
# offsets are fractions of the frame, measured from the name's OCR box.
GRID_PLATE_LEFT = 0.19
GRID_PLATE_GAP = 0.004
# A zero is drawn as a ring.  The OCR sometimes returns only the ring
# (`。`) or nothing at all; a token made of these glyphs is a real zero.
ZERO_GLYPHS = frozenset("oO0。〇°º")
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
# Cells inside the first player card, as fractions of that card.  They are
# the fallback when the whole card loses one glyph: the kills sit at the
# left of the weapon row, the deaths at the right, the damage below.
RESULT_CARD_CELLS = (
    ("kills", (0.30, 0.20, 0.55, 0.65)),
    ("deaths", (0.72, 0.20, 0.98, 0.65)),
    ("damage", (0.35, 0.62, 0.95, 0.98)),
)


def brawler_key(text) -> str:
    """The roster id behind an OCR name: letters and digits only."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


@functools.lru_cache(maxsize=1)
def _brawler_keys() -> dict:
    """Every roster id and display name, keyed by `brawler_key`."""
    from .brawlers import ROSTER

    keys: dict = {}
    for unit in ROSTER:
        keys[brawler_key(unit.id)] = unit.id
        keys[brawler_key(unit.name)] = unit.id
    return keys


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
        self._grid_cache: dict[tuple, dict] = {}

    def read_lobby(self, frame) -> int | None:
        return self._read(frame, LOBBY_CUPS, "lobby")

    def read_total(self, frame) -> int | None:
        """The account trophy total, from the lobby's top-left pill.

        Two different images of the same pill must give the same number.
        A reading with a letter, a sign or a decimal point is not a trophy
        total; the frame's own debug overlay (`dX: 0.0`) was read as a number
        by the old loose parser.
        """
        crop = self._crop(frame, TOTAL_BAND)
        if crop is None:
            self.last_reason = "empty trophy crop"
            return None
        digest = hashlib.blake2b(crop.tobytes(), digest_size=8).hexdigest()
        key = ("total", TOTAL_BAND, digest)
        if key in self._cache:
            return self._cache[key]
        self.last_error = None
        self.last_reason = None
        self.last_crops = []
        values = []
        for index, image in enumerate(self._total_images(crop)):
            path = self._save(image, "total", index)
            if path is None:
                values.append(None)
                continue
            self.last_crops.append(path)
            values.append(self._total_value(path))
        value = (values[0] if values[0] is not None and values[0] == values[1]
                 else None)
        if value is None:
            self.last_reason = "no total agreement: %s" % values
        self._cache[key] = value
        return value

    def read_brawler_grid(self, frame) -> dict:
        """Every visible brawler's trophy count, `{id: count}`.

        The grid prints each count on a dark plate left of the brawler's
        name.  The frame pass finds the pair; a tight second read of that
        number's own box must print the same digits.  A styled digit that
        one read drops is a missing entry, never a guessed count.
        """
        if frame is None or not hasattr(frame, "shape"):
            return {}
        names, numbers = [], []
        for x1, y1, x2, y2, text in self._frame_items(frame):
            unit = _brawler_keys().get(brawler_key(text))
            if unit is not None:
                names.append((x1, y1, x2, y2, unit))
                continue
            if re.fullmatch(r"\d{1,5}", text):
                value = int(text)
                if 0 <= value <= 100000:
                    numbers.append((x1, y1, x2, y2, value))
        found: dict = {}
        for x1, y1, _x2, y2, unit in names:
            hits = [item for item in numbers
                    if y1 - 0.01 <= item[1] <= y2 + 0.045
                    and item[2] <= x1 - GRID_PLATE_GAP
                    and x1 - item[0] <= GRID_PLATE_LEFT]
            if len(hits) != 1:
                continue
            nx1, ny1, nx2, ny2, value = hits[0]
            if self._grid_confirm(frame, (nx1, ny1, nx2, ny2), value):
                found.setdefault(unit, value)
        return found

    def read_pick_brawler(self, frame) -> str | None:
        """The picked brawler's id, from the name on its detail card.

        The card prints the name in large type on the left; the biography
        below it is small and is not a single name.  The grid has many
        names, so this is only called on the card page, and one clean name
        is the only accepted answer.
        """
        if frame is None or not hasattr(frame, "shape"):
            return None
        names = []
        for _x1, y1, x2, _y2, text in self._frame_items(frame):
            if y1 < 0.12 or x2 > 0.35:
                continue
            unit = _brawler_keys().get(brawler_key(text))
            if unit is not None:
                names.append(unit)
        return names[0] if len(set(names)) == 1 else None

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
        # One dropped glyph must not cost the whole row.  The three cells are
        # read alone, and a ring-only token is the zero the card printed.
        cells = self._result_stats_cells(frame, box)
        if cells is not None:
            self._card_cache[key] = cells
            return cells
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

    def _total_images(self, crop):
        from PIL import ImageOps

        raw = crop.convert("RGB")
        gray = ImageOps.autocontrast(crop.convert("L"))
        size = (crop.width * 3, crop.height * 3)
        return [raw.resize(size), gray.resize(size)]

    def _total_value(self, path: str) -> int | None:
        """The one pure number in the pill; the trophy icon reads as `O`."""
        result = self._rapid(path)
        if result is None:
            return self._parse_total(self._windows_ocr(path))
        values = set()
        for item in result:
            try:
                value = self._parse_total(item[1])
            except (IndexError, TypeError, ValueError):
                continue
            if value is not None:
                values.add(value)
        return values.pop() if len(values) == 1 else None

    @staticmethod
    def _parse_total(text) -> int | None:
        """A trophy total is digits only, with at most a thousands comma."""
        clean = re.sub(r"[\s,.]", "", str(text or ""))
        if not re.fullmatch(r"\d{1,6}", clean):
            return None
        value = int(clean)
        return value if 0 < value <= 100000 else None

    @staticmethod
    def _cell_value(text) -> int | None:
        """One cell's number; a ring glyph alone is the zero it prints."""
        clean = str(text or "").strip()
        if not clean:
            return None
        digits = re.sub(r"[^0-9]", "", clean)
        if digits:
            if re.search(r"[A-Za-z]", clean):
                return None
            value = int(digits)
            return value if 0 <= value <= 2_000_000 else None
        if set(clean) <= ZERO_GLYPHS:
            return 0
        return None

    def _result_stats_cells(self, frame, box):
        """The three numbers read from their own cells, not the card."""
        readings = []
        for kind, cell in RESULT_CARD_CELLS:
            region = (box[0] + cell[0] * (box[2] - box[0]),
                      box[1] + cell[1] * (box[3] - box[1]),
                      box[0] + cell[2] * (box[2] - box[0]),
                      box[1] + cell[3] * (box[3] - box[1]))
            crop = self._crop(frame, region)
            if crop is None:
                return None
            values = []
            for index, image in enumerate(self._card_images(crop)):
                path = self._save(image, "result_%s" % kind, index)
                if path is None:
                    values.append(None)
                    continue
                values.append(self._cell_value(
                    self._recognize(path, "result_" + kind)))
            if values[0] is None or values[0] != values[1]:
                return None
            readings.append(values[0])
        kills, deaths, damage = readings
        if not 0 <= kills <= 99 or not 0 <= deaths <= 99:
            return None
        if not 0 <= damage <= 2_000_000:
            return None
        return (kills, deaths, damage)

    def _frame_items(self, frame):
        """Every OCR box of a frame, in frame fractions."""
        try:
            from PIL import Image
        except ImportError:
            return []
        height, width = frame.shape[:2]
        digest = hashlib.blake2b(frame.tobytes(), digest_size=8).hexdigest()
        key = ("items", digest)
        if key in self._grid_cache:
            return self._grid_cache[key]
        path = self._save(Image.fromarray(frame[:, :, ::-1]), "grid", 0)
        items = []
        if path is not None:
            for item in self._rapid(path) or []:
                try:
                    box, text = item[0], str(item[1]).strip()
                except (IndexError, TypeError, ValueError):
                    continue
                try:
                    xs = [float(point[0]) for point in box]
                    ys = [float(point[1]) for point in box]
                except (TypeError, ValueError):
                    continue
                items.append((min(xs) / width, min(ys) / height,
                              max(xs) / width, max(ys) / height, text))
        self._grid_cache[key] = items
        if len(self._grid_cache) > 16:
            self._grid_cache.pop(next(iter(self._grid_cache)))
        return items

    def _grid_confirm(self, frame, box, value: int) -> bool:
        """A tight read of the number's own box must print the same digits."""
        try:
            from PIL import Image, ImageOps
        except ImportError:
            return False
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = box
        pad_x = 0.05 * (x2 - x1)
        pad_y = 0.15 * (y2 - y1)
        left = int(max(0.0, x1) * width)
        top = int(max(0.0, y1 - pad_y) * height)
        right = int(min(1.0, x2 + pad_x) * width)
        bottom = int(min(1.0, y2 + pad_y) * height)
        if right <= left or bottom <= top:
            return False
        crop = Image.fromarray(frame[top:bottom, left:right][:, :, ::-1])
        target = str(int(value))
        for image in (crop, ImageOps.autocontrast(crop.convert("L"))):
            for text in self._rapid_line(image):
                if re.sub(r"[^0-9]", "", text) == target:
                    return True
        if self._grid_split_confirm(frame, box, target):
            return True
        self.last_reason = "grid crop did not confirm %s" % target
        return False

    def _grid_split_confirm(self, frame, box, target: str) -> bool:
        """Split the cup from the digits by their column gap, then confirm.

        The trophy cup sits left of the count and can touch the first digit,
        so a fixed crop either cuts the glyph or feeds the cup to the
        recognizer (BEA's `115` read as `i5`).  The digits are the rightmost
        group of bright columns; the crop starts a little before it and stops
        at the number's own right edge, and the read must print the same
        digits.  No gap, no digits, no value.
        """
        try:
            import numpy as np
            from PIL import Image, ImageOps
        except ImportError:
            return False
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = box
        pad_y = 0.15 * (y2 - y1)
        top = int(max(0.0, y1 - pad_y) * height)
        bottom = int(min(1.0, y2 + pad_y) * height)
        left = int(max(0.0, x1 - 0.04) * width)
        right = int(min(1.0, x2 + 0.02) * width)
        if right - left < 8 or bottom - top < 6:
            return False
        pixels = np.asarray(frame[top:bottom, left:right], dtype=np.int32)
        gray = (pixels[:, :, 0] * 114 + pixels[:, :, 1] * 587
                + pixels[:, :, 2] * 299) // 1000
        for level in (150, 120):
            columns = (gray > level).sum(axis=0)
            floor = max(2, int(0.10 * gray.shape[0]))
            runs = []
            start = None
            for index, on in enumerate(columns >= floor):
                if on and start is None:
                    start = index
                elif not on and start is not None:
                    runs.append([start, index])
                    start = None
            if start is not None:
                runs.append([start, len(columns)])
            merged = []
            for run in runs:
                if merged and run[0] - merged[-1][1] < 3:
                    merged[-1][1] = run[1]
                else:
                    merged.append(run)
            if len(merged) < 2:
                continue
            start, end = merged[-1]
            start = max(0, start - 2)
            end = min(end, int(min(1.0, x2 + 0.01) * width) - left)
            if end - start < 6:
                continue
            crop = Image.fromarray(frame[top:bottom, left + start:left + end]
                                   [:, :, ::-1])
            size = (crop.width * 3, crop.height * 3)
            for image in (crop.resize(size),
                          ImageOps.autocontrast(crop.convert("L")).resize(size)):
                for text in self._rapid_line(image):
                    if re.sub(r"[^0-9]", "", text) == target:
                        return True
        return False

    def _rapid_line(self, image):
        """Recognizer-only text for one line; no detector, no guessing."""
        try:
            from rapidocr_onnxruntime import RapidOCR
            if NumberOCR._engine is None:
                NumberOCR._engine = RapidOCR()
            result, _score = NumberOCR._engine(
                image, use_det=False, use_cls=False, use_rec=True)
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return []
        texts = []
        for item in result or []:
            try:
                texts.append(str(item[0]))
            except (IndexError, TypeError, ValueError):
                continue
        return texts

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
            try:
                left = min(float(point[0]) for point in box)
                top = min(float(point[1]) for point in box)
            except (TypeError, ValueError):
                # A recognizer can return a text item without a usable box.
                # One bad row must not stop the rest of the card.
                continue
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
