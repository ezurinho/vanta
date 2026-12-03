"""A trained detector, when one is on disk, next to the two that always run.

`BarDetector` and `SceneReader` read a frame with rules, and rules are all VANTA
ships. They know a health bar, a floor, a wall and a bush; they do not know a
brawler's sprite from a turret's. A YOLO model does, and the community has
exported them: PylaAI's models (CC BY-NC 4.0) and the list in
`AngelFireLA/BrawlStarsBotMaking` answer `enemy`, `teammate`, `player`, and
some of them `wall`, `bush`, `ball`, `gem`, `safe`, `zone`, `projectile`,
`super_area` and `pet`.

This module is the socket those models plug into. It loads one ONNX file from
`models/` (or `VANTA_MODEL`), and merges its boxes with the rule-based
detections: the bars keep their identity, a model box that lands on a bar's
body is the same body and is dropped, and a model that fails on a frame is
counted and skipped instead of ending the run.

The weights are never in this repository: VANTA is MIT, the community models
are CC BY-NC, and shipping them would both break their licence and put a
third party's binary in an MIT release. The operator points VANTA at a model
they obtained themselves.
"""
from __future__ import annotations

import json
import math
import os

from .resources import asset_path
from .vision import ENEMY, PLAYER, TEAMMATE, Detection, Detector, OnnxDetector, nms

# The entity model's export order. PylaEntityDetector (V1 and V2) answers
# these three in this order, and they are the three classes every run needs.
DEFAULT_MODEL_CLASSES = [ENEMY, TEAMMATE, PLAYER]

# A model box and a bar's body are the same brawler; their centres are within
# this share of the body's width. NMS alone would not merge them, because a
# bar's body is a square around the sprite and a model's box is a tight fit.
SAME_BODY = 0.55

# `models/` at the repository root is where `.gitignore` already expects a
# model (`models/*.onnx`), and it is what the Settings page looks at.
MODEL_DIR = ("models",)


def model_classes(classes=None, path: str | None = None) -> list[str]:
    """The model's class order: argument, classes.json, env, then the default.

    A class list is not optional in practice: an ONNX output channel is an
    index, and reading index 2 as `player` when the model exported
    `player, enemy, teammate` would hand the brain its own body as an enemy.
    """
    if classes:
        return [str(name).strip() for name in classes if str(name).strip()]
    folder = (os.path.dirname(os.path.abspath(path)) if path
              else asset_path(*MODEL_DIR))
    sidecar = os.path.join(folder, "classes.json")
    if os.path.exists(sidecar):
        try:
            with open(sidecar, "r", encoding="utf-8") as handle:
                names = json.load(handle)
            if isinstance(names, list) and names:
                return [str(name) for name in names]
        except (OSError, ValueError):
            pass
    env = os.environ.get("VANTA_MODEL_CLASSES", "")
    if env.strip():
        return [name.strip() for name in env.split(",") if name.strip()]
    return list(DEFAULT_MODEL_CLASSES)


def find_model(folder: str | None = None) -> str | None:
    """The model this run should load, or None.

    `VANTA_MODEL` names one explicitly; without it, the first `.onnx` in
    `models/` is used. A path that does not exist is ignored rather
    than turned into a run that cannot start: the rule-based route still
    works, and `--check` is where a misconfigured model is reported.
    """
    explicit = os.environ.get("VANTA_MODEL", "").strip()
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    directory = folder or asset_path(*MODEL_DIR)
    try:
        names = sorted(name for name in os.listdir(directory)
                       if name.lower().endswith(".onnx"))
    except OSError:
        return None
    if not names:
        return None
    return os.path.join(directory, names[0])


def load_model(path: str, classes=None, conf: float = 0.35) -> OnnxDetector:
    """An `OnnxDetector` for one file, with a readable error when it cannot.

    Every failure here is a setup failure, and each one names the fix:
    onnxruntime is the `[live]` extra, and a missing file means the operator
    pointed at the wrong folder.
    """
    if not path or not os.path.isfile(path):
        raise FileNotFoundError("no model at %r: put an .onnx in models "
                                "or set VANTA_MODEL" % (path,))
    try:
        import onnxruntime  # noqa: F401
    except ImportError as error:
        raise RuntimeError(
            "onnxruntime is not installed: pip install -e .[live]") from error
    return OnnxDetector(path, model_classes(classes, path), conf=conf)


def same_body(a: Detection, b: Detection) -> bool:
    """True when two entity boxes are the same brawler."""
    if a.cls != b.cls or a.cls not in (PLAYER, ENEMY, TEAMMATE):
        return False
    ca, cb = a.box.center, b.box.center
    reach = max(a.box.width, a.box.height, b.box.width, b.box.height) * SAME_BODY
    return math.hypot(ca[0] - cb[0], ca[1] - cb[1]) <= reach


def merge(base: list[Detection], extra: list[Detection]) -> list[Detection]:
    """The rule-based boxes first, then a model's, without doubles.

    Order is priority: the bar detector's entity keeps its id and its fill,
    and a model box on the same body is dropped. Everything else still goes
    through class-wise NMS, so two walls the model drew twice become one.
    """
    out = list(base)
    for det in extra:
        if any(same_body(det, kept) for kept in out):
            continue
        out.append(det)
    return nms(out, 0.5)


class CompositeDetector(Detector):
    """One `detect()` over the rule-based route and any model beside it.

    The primary detector owns identity (`bars`, `ids`, `hold`) and the scene;
    this wrapper only forwards them, so every report and the HUD pairing keep
    reading exactly what they read before. A model error is counted, not
    raised: one bad frame from an optional detector must not stop a live run,
    and `errors`/`last_error` are what a report shows.
    """

    def __init__(self, primary, extra=()):
        self.primary = primary
        self.extra = [detector for detector in extra if detector is not None]
        self.errors = 0
        self.last_error = ""

    @property
    def bars(self):
        return getattr(self.primary, "bars", [])

    @property
    def ids(self) -> int:
        return int(getattr(self.primary, "ids", 0) or 0)

    @property
    def hold(self):
        return getattr(self.primary, "hold", [])

    @property
    def frames(self) -> int:
        return int(getattr(self.primary, "frames", 0) or 0)

    @property
    def scene(self):
        return getattr(self.primary, "scene", None)

    def detect(self, frame) -> list[Detection]:
        base = list(self.primary.detect(frame))
        extra: list[Detection] = []
        for detector in self.extra:
            try:
                extra.extend(detector.detect(frame))
            except Exception as error:  # noqa: BLE001 - one model, one frame
                self.errors += 1
                self.last_error = str(error) or type(error).__name__
        return merge(base, extra)

    def summary(self) -> dict:
        """What the model contributed, for the run report."""
        return {"model": len(self.extra), "errors": self.errors,
                "last_error": self.last_error}


def load_into(primary, model: str | None = None, classes=None):
    """`primary`, wrapped around a model when one is available.

    Used by `live.build_session`: with no model on disk the return value is
    the same `SceneDetector` the run had before, so nothing changes until the
    operator drops a file in.
    """
    if model:
        if not os.path.isfile(model):
            raise FileNotFoundError(
                "no model at %r: put an .onnx there or drop --model" % (model,))
        path = model
    else:
        path = find_model()
    if not path:
        return primary
    return CompositeDetector(primary, [load_model(path, classes)])
