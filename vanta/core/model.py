"""A trained detector, when one is on disk, next to the two that always run.

`BarDetector` and `SceneReader` read a frame with rules, and rules are all VANTA
ships. They know a health bar, a floor, a wall and a bush; they do not know a
brawler's sprite from a turret's. A YOLO model does, and the community has
exported them: PylaAI's models (CC BY-NC 4.0) and the list in
`AngelFireLA/BrawlStarsBotMaking` answer `enemy`, `teammate`, `player`, and
some of them `wall`, `bush`, `ball`, `gem`, `safe`, `zone`, `projectile`,
`super_area` and `pet`. Their licences do not agree: PylaAI's repository is
CC BY-NC 4.0 while several of its ONNX exports declare AGPL-3.0, and the
AngelFire repository has no LICENSE file.

This module is the socket those models plug into. It loads one ONNX file from
`models/` (or `VANTA_MODEL`), and merges its boxes with the rule-based
detections: the bars keep their identity, a model box that lands on a bar's
body is the same body and is dropped, and a model that fails on a frame is
counted and skipped instead of ending the run.

The weights are never in this repository: VANTA is MIT, shipping a third
party's binary would put it in an MIT release, and the public models' notices
conflict or are missing. The operator points VANTA at a model they obtained
themselves.
"""
from __future__ import annotations

import json
import math
import os
from contextlib import nullcontext

from .resources import asset_path
from .vision import ENEMY, LIVE_CLASSES, PLAYER, TEAMMATE, Detection, Detector, OnnxDetector, nms

# A model box and a bar's body are the same brawler; their centres are within
# this share of the body's width. NMS alone would not merge them, because a
# bar's body is a square around the sprite and a model's box is a tight fit.
SAME_BODY = 0.55

# `models/` at the repository root is where `.gitignore` already expects a
# model (`models/*.onnx`), and it is what the Settings page looks at.
MODEL_DIR = ("models",)

# Some public exports name an entity by its ground-point class instead of the
# body class this project uses. The mapping is deliberately small: only names
# that mean the same live entity are accepted, so a health bar cannot become a
# brawler by accident.
MODEL_ALIASES = {
    "player_position": PLAYER,
    "enemy_position": ENEMY,
    "teammate_position": TEAMMATE,
}


def normalize_model_classes(names) -> list[str]:
    """Map the three `*_position` names onto the live entity names."""
    return [MODEL_ALIASES.get(str(name).strip().lower(), str(name).strip())
            for name in names]


def classes_sidecar(path: str) -> str:
    """The per-model class sidecar: `<model>.classes.json`."""
    return os.path.splitext(path)[0] + ".classes.json"


def model_classes(classes=None, path: str | None = None) -> list[str]:
    """The model's class order: argument, classes.json, then env. No default.

    An ONNX output channel is an index, and the community models disagree on
    the order (`PylaEntityDetector` V1 is documented as enemy/player/teammate,
    the v0.8 `play.py` loads enemy/teammate/player). Guessing would hand the
    brain its own body as an enemy, so a model without a class list refuses
    to load instead of guessing.
    """
    if classes:
        return [str(name).strip() for name in classes if str(name).strip()]
    folder = (os.path.dirname(os.path.abspath(path)) if path
              else asset_path(*MODEL_DIR))
    # A per-model sidecar wins, so downloading a second model with a different
    # class order cannot silently relabel the first one. `classes.json` stays
    # the fallback for a model trained with `training/README.md`.
    sidecars = []
    if path:
        sidecars.append(classes_sidecar(path))
    sidecars.append(os.path.join(folder, "classes.json"))
    for sidecar in sidecars:
        if not os.path.exists(sidecar):
            continue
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
    return []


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


def resolve_model(model: str | None = None) -> tuple[str | None, bool]:
    """(path, explicit). One answer for the runner and for `--check`.

    An explicit path that does not exist is returned as-is so the caller can
    report it; an auto-discovered folder with no model is `(None, False)`.
    """
    if model:
        return model, True
    return find_model(), False


def load_model(path: str, classes=None, conf: float = 0.35,
               device: str = "auto") -> OnnxDetector:
    """An `OnnxDetector` for one file, with a readable error when it cannot.

    Every failure here is a setup failure, and each one names the fix:
    onnxruntime is the `[live]` extra, and a missing file means the operator
    pointed at the wrong folder.
    """
    if not path or not os.path.isfile(path):
        raise FileNotFoundError("no model at %r: put an .onnx in models "
                                "or set VANTA_MODEL" % (path,))
    names = normalize_model_classes(model_classes(classes, path))
    if not names:
        raise ValueError(
            "the model's class order is required: pass --model-classes, put a "
            "classes.json beside the .onnx, or set VANTA_MODEL_CLASSES")
    missing = [name for name in LIVE_CLASSES if name not in names]
    if missing:
        raise ValueError(
            "the model is missing live classes: %s; it needs %s"
            % (", ".join(missing), ", ".join(LIVE_CLASSES)))
    try:
        import onnxruntime  # noqa: F401
    except (ImportError, OSError) as error:
        raise RuntimeError(
            "onnxruntime is not installed or cannot load: pip install -e .[live]") from error
    return OnnxDetector(path, names, conf=conf, device=device)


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
        # Optional pipeline timer for the model pass; None on a live run.
        self.profile = None

    def _profile(self, stage: str):
        profile = getattr(self, "profile", None)
        if profile is None:
            return nullcontext()
        return profile(stage)

    def rescale(self, width: int, height: int) -> None:
        resize = getattr(self.primary, "rescale", None)
        if resize is not None:
            resize(width, height)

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

    @property
    def scene_reason(self):
        return getattr(self.primary, "scene_reason", "ok")

    @property
    def objective(self):
        return getattr(self.primary, "objective", None)

    @property
    def provider(self):
        for detector in self.extra:
            value = getattr(detector, "provider", None)
            if value:
                return value
        return None

    @property
    def device(self):
        for detector in self.extra:
            value = getattr(detector, "device", None)
            if value:
                return value
        return None

    @property
    def requested_device(self):
        for detector in self.extra:
            value = getattr(detector, "requested_device", None)
            if value:
                return value
        return None

    @property
    def fallback(self):
        return any(bool(getattr(detector, "fallback", False))
                   for detector in self.extra)

    @property
    def fallback_reason(self):
        for detector in self.extra:
            value = getattr(detector, "fallback_reason", None)
            if value:
                return value
        return None

    def detect(self, frame) -> list[Detection]:
        base = list(self.primary.detect(frame))
        # No player bar means no match. The primary already refused to read a
        # map; the optional model and the HSV fallback may not put a wall, a
        # bush, a ball or a projectile on a launcher either.
        if getattr(self.primary, "scene_reason", "ok") != "ok":
            return base
        extra: list[Detection] = []
        with self._profile("model"):
            for detector in self.extra:
                try:
                    extra.extend(detector.detect(frame))
                except Exception as error:  # noqa: BLE001 - one model, one frame
                    self.errors += 1
                    self.last_error = str(error) or type(error).__name__
        return merge(base, extra)

def load_into(primary, model: str | None = None, classes=None, on_skip=None,
              device: str = "auto"):
    """`primary`, wrapped around a model when one is available.

    Used by `live.build_session`: with no model on disk the return value is
    the same `SceneDetector` the run had before, so nothing changes until the
    operator drops a file in.
    """
    path, explicit = resolve_model(model)
    if not path:
        return primary
    if not os.path.isfile(path):
        raise FileNotFoundError(
            "no model at %r: put an .onnx there or drop --model" % (path,))
    try:
        return CompositeDetector(primary, [load_model(path, classes,
                                                       device=device)])
    except Exception as error:  # noqa: BLE001 - third-party decoder failures
        # ONNX Runtime can raise its own InvalidProtobuf/InvalidGraph exception,
        # which is not an OSError/RuntimeError/ValueError. Both the optional
        # model and an explicit one must get a readable result instead of a
        # traceback; only the explicit path may stop the run.
        if explicit:
            if isinstance(error, (OSError, RuntimeError, ValueError)):
                raise
            raise RuntimeError(
                "model %s could not load: %s"
                % (os.path.basename(path), error)) from error
        # A file the operator did not name and that cannot load (a half
        # download, a missing runtime) must not stop the rule-based route:
        # `--check` reports it as a warning and the run goes on.
        if on_skip is not None:
            on_skip("model skipped: %s: %s; the bars + scene route goes on"
                    % (os.path.basename(path), error))
        return primary
