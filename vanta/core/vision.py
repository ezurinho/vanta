"""Vision: detections in, World out.

The detector is an interface, not an implementation. Any ONNX YOLO model that
answers boxes works; the post-processing and the world assembly are here.
"""
from __future__ import annotations

from dataclasses import dataclass

from .geometry import Rect
from .runtime import CPU, RuntimeChoice, choose_device, device_for_provider, normalize_device
from .world import World

# Class names the models are expected to answer. Extend as models grow.
PLAYER = "player"
ENEMY = "enemy"
TEAMMATE = "teammate"
WALL = "wall"
BUSH = "bush"
BALL = "ball"
GEM = "gem"
SAFE = "safe"
ZONE = "zone"
TROPHY = "trophy"
AMMO = "ammo"
PLAYER_HP = "player_health_bar"
ENEMY_HP = "enemy_health_bar"
# What a good player watches and an old detector never reported: the shells
# already in the air, the ground a super covers, and the pets (turrets, bears,
# drones) that keep shooting after their owner is gone.
PROJECTILE = "projectile"
SUPER_AREA = "super_area"
PET = "pet"

# The seven classes the live model contract is allowed to promise. The
# detector can read more when a model has more, but these are the names the
# brain and the scene assembler depend on.
LIVE_CLASSES = (PLAYER, ENEMY, TEAMMATE, WALL, BUSH, BALL, GEM)
# YOLOv8's export shape and colour order. The capture is BGR; preprocess flips
# it to RGB before the blob is built, because a model trained on RGB sees the
# red and blue channels swapped otherwise.
MODEL_INPUT = "[1, 3, H, W] float32 RGB in 0..1, letterboxed to 640x640"
MODEL_OUTPUT = "[1, 4+classes, N] cx,cy,w,h in input pixels + class scores"


@dataclass
class Detection:
    cls: str
    box: Rect
    score: float = 1.0
    # Filled by a detector that also measured the body's health bar, so the
    # HUD does not read the same pixels a second time and get a second
    # answer: on one real enemy the bar said 0.404 and the HUD 0.417.
    fill: float | None = None

    @property
    def area(self) -> float:
        return max(0.0, self.box.width) * max(0.0, self.box.height)


def iou(a: Rect, b: Rect) -> float:
    x1 = max(a.x1, b.x1)
    y1 = max(a.y1, b.y1)
    x2 = min(a.x2, b.x2)
    y2 = min(a.y2, b.y2)
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    union = a.width * a.height + b.width * b.height - inter
    return inter / union if union > 0 else 0.0


def nms(detections: list[Detection], threshold: float = 0.45) -> list[Detection]:
    """Class-wise non-maximum suppression."""
    kept: list[Detection] = []
    by_class: dict[str, list[Detection]] = {}
    for det in detections:
        by_class.setdefault(det.cls, []).append(det)
    for items in by_class.values():
        items.sort(key=lambda d: d.score, reverse=True)
        while items:
            best = items.pop(0)
            kept.append(best)
            items = [d for d in items if iou(best.box, d.box) < threshold]
    return kept


class Detector:
    """Protocol: anything with .detect(frame) -> list[Detection]."""

    def detect(self, frame) -> list[Detection]:  # pragma: no cover - interface
        raise NotImplementedError


class OnnxDetector(Detector):
    """YOLO on ONNX Runtime. Imports are lazy so the core never needs them.

    `session` is injectable so the pre/post-processing contract can be tested
    with a fake model. It must answer `get_inputs()` and `run()` like an
    onnxruntime `InferenceSession`.
    """

    def __init__(self, model_path: str, classes: list[str], conf: float = 0.35,
                 size: tuple[int, int] = (640, 640), session=None,
                 device: str = "auto", session_factory=None):
        if not classes:
            raise ValueError("the model's class order is required")
        self.path = model_path
        self.classes = list(classes)
        self.conf = conf
        self.size = size
        self.requested_device = normalize_device(device)
        self.choice: RuntimeChoice | None = None
        self.fallback_reason = ""
        self._fell_back = False
        self._session_factory = session_factory
        if session is None:
            choice = choose_device(device)
            try:
                session = self._make_session(model_path, choice.providers)
            except Exception as error:
                if choice.device == "cpu":
                    raise
                self.fallback_reason = (
                    "%s could not start: %s; using CPU"
                    % (choice.provider, error))
                cpu = choose_device("cpu")
                try:
                    session = self._make_session(model_path, cpu.providers)
                except Exception as cpu_error:
                    raise error from cpu_error
                choice = cpu
                self._fell_back = True
            self.choice = choice
            if choice.fallback and choice.reason:
                self.fallback_reason = choice.reason

        self.session = session
        if session is not None and self.choice is not None:
            self._reconcile_session_provider()
        self._check_session_shapes()

    @property
    def provider(self) -> str:
        """The provider the current session actually uses."""
        if self.choice is not None:
            return self.choice.provider
        try:
            names = tuple(self.session.get_providers())
        except (AttributeError, TypeError):
            return "custom"
        return str(names[0]) if names else "custom"

    @property
    def device(self) -> str:
        """The short device name (`cpu`, `dml`, `cuda`) for reports."""
        return device_for_provider(self.provider)

    @property
    def providers(self) -> tuple[str, ...]:
        if self.choice is not None:
            return self.choice.providers
        try:
            return tuple(str(name) for name in self.session.get_providers())
        except (AttributeError, TypeError):
            return ()

    @property
    def fallback(self) -> bool:
        return bool(self._fell_back or (self.choice and self.choice.fallback))

    def _make_session(self, model_path: str, providers):
        """Build the runtime session, or the seam a test can replace."""
        if self._session_factory is not None:
            return self._session_factory(model_path, list(providers))
        import onnxruntime as ort
        return ort.InferenceSession(model_path, providers=list(providers))

    def _reconcile_session_provider(self) -> None:
        """Trust the session over the request when a runtime ignores the EP."""
        if self.choice is None:
            return
        try:
            names = tuple(str(name) for name in self.session.get_providers())
        except (AttributeError, TypeError):
            return
        if not names:
            return
        actual = names[0]
        actual_device = device_for_provider(actual)
        if actual_device == self.choice.device:
            return
        reason = ("%s was requested but the session reports %s; using %s"
                  % (self.choice.requested, actual, actual_device))
        self.choice = RuntimeChoice(
            self.choice.requested, actual_device, actual, names, True, reason)
        self._fell_back = True
        self.fallback_reason = reason

    def _fallback_to_cpu(self, error) -> bool:
        """Reload the model on CPU after a provider fails on a real frame."""
        if self.choice is None or self.choice.device == "cpu":
            return False
        failed_provider = self.provider
        try:
            session = self._make_session(self.path, (CPU,))
        except Exception:
            return False
        self.session = session
        self.choice = choose_device("cpu")
        self._fell_back = True
        self.fallback_reason = (
            "%s failed on a frame: %s; using CPU" % (failed_provider, error))
        return True

    def _check_session_shapes(self) -> None:
        """Reject a model whose metadata cannot satisfy this contract.

        A fake session may expose only `get_inputs`/`run`; metadata is
        checked when it is there. Dynamic ONNX dimensions are left alone,
        but a fixed 320x320 input or an output without 4+nc channels is a
        setup error now, not a decoder failure after the first frame.
        """
        inputs = getattr(self.session, "get_inputs", None)
        if callable(inputs):
            try:
                first = inputs()[0]
            except (AttributeError, IndexError, TypeError):
                first = None
            shape = getattr(first, "shape", None) if first is not None else None
            if shape:
                dims = list(shape)
                if len(dims) != 4:
                    raise ValueError(
                        "model input must be [1, 3, H, W], got %r" % (dims,))
                if dims[1] not in (3, -1, None):
                    raise ValueError(
                        "model input needs three RGB channels, got %r" % (dims,))
                target_h, target_w = self.size[1], self.size[0]
                for value, target in ((dims[2], target_h), (dims[3], target_w)):
                    if isinstance(value, int) and value > 0 and value != target:
                        raise ValueError(
                            "model input is %r, but this detector resizes to "
                            "%dx%d" % (dims, target_w, target_h))
        outputs = getattr(self.session, "get_outputs", None)
        if not callable(outputs):
            return
        try:
            nodes = outputs()
        except (AttributeError, TypeError):
            return
        expected = 4 + len(self.classes)
        for node in nodes:
            shape = getattr(node, "shape", None)
            if not shape:
                continue
            dims = list(shape)
            if len(dims) == 3:
                fixed = [value for value in dims[1:] if isinstance(value, int)
                         and value > 0]
                if len(fixed) == 2 and expected not in fixed:
                    raise ValueError(
                        "model output must have 4+classes=%d channels, got %r"
                        % (expected, dims))
            elif len(dims) == 2:
                last = dims[-1]
                if isinstance(last, int) and last > 0 and last != expected:
                    raise ValueError(
                        "model output must have 4+classes=%d values, got %r"
                        % (expected, dims))

    def preprocess(self, frame):  # pragma: no cover - needs numpy
        import numpy as np

        h, w = frame.shape[:2]
        target_w, target_h = self.size
        resized = np.zeros((target_h, target_w, 3), dtype=np.uint8)
        if not h or not w:
            return resized, 1.0
        scale = min(target_w / w, target_h / h)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        # Resize the whole frame, then pad it into a square. Slicing the
        # source (the old code) kept only its top-left corner, so every
        # detection was decoded from an image the model never saw. The
        # capture is BGR and YOLO is trained on RGB: flip before resizing.
        rgb = frame[:, :, ::-1]
        rows = np.minimum((np.arange(new_h) / scale).astype(np.intp), h - 1)
        cols = np.minimum((np.arange(new_w) / scale).astype(np.intp), w - 1)
        resized[:new_h, :new_w] = rgb[rows][:, cols]
        return resized, scale

    def detect(self, frame) -> list[Detection]:  # pragma: no cover - needs a model
        import numpy as np

        img, scale = self.preprocess(frame)
        blob = img.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        name = self.session.get_inputs()[0].name
        try:
            out = self.session.run(None, {name: blob})[0]
        except Exception as error:
            if not self._fallback_to_cpu(error):
                raise
            name = self.session.get_inputs()[0].name
            out = self.session.run(None, {name: blob})[0]
        return decode_yolo(out, self.classes, self.conf, scale)


def decode_yolo(output, classes, conf, scale, iou_threshold=0.45) -> list[Detection]:
    """Decode a [1, 4+nc, N] YOLOv8 output into detections."""
    import numpy as np

    preds = np.squeeze(output)
    single = preds.ndim == 1
    if single:
        # A one-box output loses both singleton axes under squeeze. It is
        # already one row, not a channel-by-detection matrix to transpose.
        preds = preds.reshape(1, -1)
    if preds.ndim != 2:
        return []
    expected = 4 + len(classes)
    # YOLOv8 exports 4+nc rows and N columns, but a one-column test output
    # and the transposed [N, 4+nc] form both appear in the wild. The channel
    # count is the reliable discriminator; the old `rows < columns` heuristic
    # dropped every one-box output.
    if not single and (preds.shape[1] == 1 or preds.shape[0] == expected
                       or preds.shape[0] < preds.shape[1]):
        preds = preds.T
    boxes = []
    for row in preds:
        scores = row[4:]
        cls = int(np.argmax(scores))
        score = float(scores[cls])
        if score < conf:
            continue
        cx, cy, bw, bh = row[:4]
        x1 = (cx - bw / 2) / scale
        y1 = (cy - bh / 2) / scale
        x2 = (cx + bw / 2) / scale
        y2 = (cy + bh / 2) / scale
        boxes.append(Detection(classes[cls] if cls < len(classes) else str(cls),
                               Rect(x1, y1, x2, y2), score))
    return nms(boxes, iou_threshold)


def build_world(detections: list[Detection], width: int, height: int) -> World:
    """Assemble the World the playstyle sees from one frame's detections."""
    world = World(width=width, height=height)
    players, enemies, mates, walls, bushes = [], [], [], [], []
    for det in detections:
        if det.cls == PLAYER:
            players.append(det)
        elif det.cls == ENEMY:
            enemies.append(det)
        elif det.cls == TEAMMATE:
            mates.append(det)
        elif det.cls == WALL:
            walls.append(det)
        elif det.cls == BUSH:
            bushes.append(det)
        elif det.cls == BALL:
            world.ball = det.box.center
        elif det.cls == GEM:
            world.gems.append(det.box)
        elif det.cls == SAFE:
            world.safes.append(det.box)
        elif det.cls == ZONE:
            world.zones.append(det.box)
        elif det.cls == PROJECTILE:
            world.shots.append(det.box)
        elif det.cls == SUPER_AREA:
            world.areas.append(det.box)
        elif det.cls == PET:
            world.pets.append(det.box)
    if players:
        world.player = max(players, key=lambda d: d.score).box
    world.enemies = [d.box for d in enemies]
    world.teammates = [d.box for d in mates]
    world.walls = [d.box for d in walls]
    world.bushes = [d.box for d in bushes]
    return world
