"""Vision: detections in, World out.

The detector is an interface, not an implementation. Any ONNX YOLO model that
answers boxes works; the post-processing and the world assembly are here.
"""
from __future__ import annotations

from dataclasses import dataclass

from .geometry import Rect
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
    """YOLO on ONNX Runtime. Imports are lazy so the core never needs them."""

    def __init__(self, model_path: str, classes: list[str], conf: float = 0.35,
                 size: tuple[int, int] = (640, 640)):
        import onnxruntime as ort  # noqa: F401  (optional dependency)

        self.path = model_path
        self.classes = classes
        self.conf = conf
        self.size = size
        self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])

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
        # detection was decoded from an image the model never saw.
        rows = np.minimum((np.arange(new_h) / scale).astype(np.intp), h - 1)
        cols = np.minimum((np.arange(new_w) / scale).astype(np.intp), w - 1)
        resized[:new_h, :new_w] = frame[rows][:, cols]
        return resized, scale

    def detect(self, frame) -> list[Detection]:  # pragma: no cover - needs a model
        import numpy as np

        img, scale = self.preprocess(frame)
        blob = img.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        name = self.session.get_inputs()[0].name
        out = self.session.run(None, {name: blob})[0]
        return decode_yolo(out, self.classes, self.conf, scale)


def decode_yolo(output, classes, conf, scale, iou_threshold=0.45) -> list[Detection]:
    """Decode a [1, 4+nc, N] YOLOv8 output into detections."""
    import numpy as np

    preds = np.squeeze(output)
    if preds.ndim != 2:
        return []
    if preds.shape[0] < preds.shape[1]:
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
        elif det.cls == TROPHY:
            world.trophy = det.box.center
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
