"""One typed frame contract for the model and the provisional fallback.

The rest of the engine uses `Detection` in frame pixels because the bars, the
HUD and the world are pixel measurements. This module is the boundary that
makes vision explicit: every box leaves it in normalized frame coordinates,
with its class name, confidence and centre, or it does not leave at all.

The model is optional. With no detector the model half returns an empty list
and `VisionResult.model_status` says exactly why; it never invents a body.
`ClassicalProjectileDetector` is the separate, provisional fallback for
projectiles and the ball, and its output is marked `source="hsv"` so a caller
cannot mistake it for a trained model.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .geometry import Rect
from .vision import LIVE_CLASSES, PROJECTILE, Detection, iou

PIPELINE_CLASSES = LIVE_CLASSES + (PROJECTILE,)


@dataclass(frozen=True)
class TypedDetection:
    """A class, a normalized box, a confidence and a normalized centre."""

    cls: str
    box: Rect
    confidence: float
    source: str = "model"
    # `BarDetector` already measured this body's bar. Keeping the number on
    # the typed box stops the HUD reading the same pixels again and arriving
    # at the 0.404/0.417 disagreement documented in `vision.Detection`.
    fill: float | None = None

    @property
    def center(self) -> tuple[float, float]:
        return self.box.center

    def to_detection(self, width: int, height: int) -> Detection:
        """The pixel `Detection` the existing world assembler reads."""
        return Detection(
            self.cls,
            Rect(self.box.x1 * width, self.box.y1 * height,
                 self.box.x2 * width, self.box.y2 * height),
            self.confidence, fill=self.fill)


@dataclass
class VisionResult:
    detections: list[TypedDetection] = field(default_factory=list)
    model_status: str = "missing"
    fallback_status: str | None = None
    note: str = ""
    base_detections: list[TypedDetection] = field(default_factory=list)
    model_detections: list[TypedDetection] = field(default_factory=list)
    fallback_detections: list[TypedDetection] = field(default_factory=list)


class VisionPipeline:
    """Normalize a detector's frame and add the opt-in HSV fallback."""

    def __init__(self, detector=None, fallback=None, classes=PIPELINE_CLASSES,
                 base=None):
        # `detector` is the optional model, not the rule-based scene detector.
        # Keeping the names separate is what lets `model_status="missing"` be
        # true while bars, walls and bushes still come from the safe route.
        self.detector = detector
        self.model = detector
        self.base = base
        self.fallback = fallback
        self.classes = tuple(classes)
        self.last_result: VisionResult | None = None
        # Filled by `live.build_pipeline`; the pipeline does not read it, but
        # declaring it keeps the live runner from attaching a surprise.
        self.projectile_config = None

    @property
    def model_status(self) -> str:
        return "missing" if self.model is None else "ok"

    def detect(self, frame) -> VisionResult:
        height, width = _frame_size(frame)
        return self._detect(frame, width, height)

    def _detect(self, frame, width: int, height: int) -> VisionResult:
        base: list[TypedDetection] = []
        notes = []
        if self.base is not None:
            try:
                raw = self.base.detect(frame)
            except Exception as error:
                notes.append("scene detector error: %s" % (error,))
            else:
                base = self._typed(raw, width, height, "rules")
        model: list[TypedDetection] = []
        model_status = "missing"
        if self.model is None:
            notes.append("no model weights: model detections are empty")
        else:
            try:
                raw = self.model.detect(frame)
            except Exception as error:  # a bad model is a status, not a crash
                model_status = "error"
                notes.append("model error: %s" % (error,))
            else:
                model_status = "ok"
                model = self._typed(raw, width, height, "model")
        fallback: list[TypedDetection] = []
        fallback_status = None if self.fallback is None else "ok"
        if self.fallback is not None:
            try:
                raw = self.fallback.detect(frame)
            except Exception as error:
                fallback_status = "error"
                notes.append("fallback error: %s" % (error,))
            else:
                fallback = self._typed(raw, width, height, "hsv")
                error = getattr(self.fallback, "last_error", None)
                if error:
                    fallback_status = "error"
                    notes.append("fallback error: %s" % (error,))
        # `detections` is the model/fallback half only. Rule detections stay in
        # `base_detections`; the live pixel adapter joins them explicitly. A
        # caller that asks a modelless pipeline for detections gets an empty
        # list, not the rule route under a misleading name.
        detections = _merge_sources(model, fallback)
        if getattr(self.base, "scene_reason", "ok") != "ok":
            # No player bar, no match: the rule route stopped reading the
            # map, and a model or the HSV fallback may not add a wall, a
            # ball or a body to a menu frame. This covers both `detect()`
            # and `detect_pixels()`.
            detections = []
        result = VisionResult(
            detections=detections, model_status=model_status,
            fallback_status=fallback_status,
            note="; ".join(notes), base_detections=base,
            model_detections=model,
            fallback_detections=fallback)
        self.last_result = result
        return result

    def detect_pixels(self, frame) -> list[Detection]:
        """The same result in frame pixels, for `Bot` and `build_world`."""
        height, width = _frame_size(frame)
        result = self._detect(frame, width, height)
        # The live world needs bars and scene boxes too; the typed result
        # itself keeps those separate so no caller can mistake them for a
        # model output.
        everything = _merge_sources(result.base_detections, result.detections)
        return [item.to_detection(width, height) for item in everything]

    def as_detector(self):
        """A pixel detector with the base detector's bar/scene attributes."""
        return PipelineDetector(self)

    def _typed(self, raw, width: int, height: int,
               source: str) -> list[TypedDetection]:
        out = []
        for item in raw or []:
            if isinstance(item, TypedDetection):
                typed = TypedDetection(
                    item.cls, item.box, item.confidence, source, fill=item.fill)
            else:
                box = getattr(item, "box", None)
                cls = getattr(item, "cls", None)
                if box is None or cls is None:
                    continue
                typed = TypedDetection(
                    str(cls), _normalize(box, width, height),
                    float(getattr(item, "confidence",
                                  getattr(item, "score", 1.0))), source,
                    fill=getattr(item, "fill", None))
            if typed.cls not in self.classes:
                continue
            if not _valid(typed):
                continue
            out.append(typed)
        return out


class PipelineDetector:
    """Pixel-facing adapter so the live `Bot` keeps its existing contract."""

    def __init__(self, pipeline: VisionPipeline):
        self.pipeline = pipeline

    def detect(self, frame):
        return self.pipeline.detect_pixels(frame)

    def __getattr__(self, name):
        return getattr(self.pipeline.base or self.pipeline.model, name)


def _frame_size(frame) -> tuple[int, int]:
    try:
        return int(frame.shape[0]), int(frame.shape[1])
    except (AttributeError, IndexError, TypeError):
        return 0, 0


def _normalize(box, width: int, height: int) -> Rect:
    if width <= 0 or height <= 0:
        return Rect(0.0, 0.0, 0.0, 0.0)
    x1 = max(0.0, min(1.0, float(box.x1) / width))
    y1 = max(0.0, min(1.0, float(box.y1) / height))
    x2 = max(0.0, min(1.0, float(box.x2) / width))
    y2 = max(0.0, min(1.0, float(box.y2) / height))
    return Rect(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def _valid(item: TypedDetection) -> bool:
    values = (item.box.x1, item.box.y1, item.box.x2, item.box.y2,
              item.confidence)
    import math
    if not all(math.isfinite(float(value)) for value in values):
        return False
    if item.box.x2 <= item.box.x1 or item.box.y2 <= item.box.y1:
        return False
    return 0.0 <= item.confidence <= 1.0


def _merge_sources(*groups: list[TypedDetection]) -> list[TypedDetection]:
    """Rules keep identity, the model adds bodies, the fallback fills gaps."""
    kept: list[TypedDetection] = []
    for group in groups:
        for item in group:
            if any(_same_box(item, other) for other in kept):
                continue
            kept.append(item)
    return kept


def _same_box(a: TypedDetection, b: TypedDetection) -> bool:
    if a.cls != b.cls:
        return False
    if a.cls in ("player", "enemy", "teammate"):
        reach = 0.55 * max(a.box.width, a.box.height, b.box.width, b.box.height)
        return (abs(a.center[0] - b.center[0]) ** 2
                + abs(a.center[1] - b.center[1]) ** 2) ** 0.5 <= reach
    if a.cls in ("ball", "gem"):
        # A rule detector's ball is a two-pixel marker and the fallback's is
        # the whole disc. IoU calls those different objects; their centres
        # are the same object.
        reach = 0.5 * max(a.box.width, a.box.height, b.box.width, b.box.height)
        return (abs(a.center[0] - b.center[0]) ** 2
                + abs(a.center[1] - b.center[1]) ** 2) ** 0.5 <= reach
    return iou(a.box, b.box) >= 0.35
