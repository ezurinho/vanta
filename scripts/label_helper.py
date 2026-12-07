"""Pre-label captured frames in YOLO format using the rule/HSV detectors.

This is a starter, not ground truth. The detector finds health bars, the map,
the ball and gems without weights; it cannot name a brawler, and its colour
rules miss things a model has to learn. The output is meant to be opened in a
YOLO labelling tool and corrected, not trained on unread.

    python scripts/label_helper.py --frames training/raw --out training/dataset

The dataset is split into `images/train`, `images/val`, `labels/train` and
`labels/val`, and gets `classes.txt`, `classes.json` and `data.yaml`. The class
order is the seven-name live contract, fixed here so a label file cannot drift
from what `vanta.live` expects.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import sys
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core.classical import ClassicalProjectileDetector  # noqa: E402
from vanta.core.geometry import Rect  # noqa: E402
from vanta.core.scene import SceneReader  # noqa: E402
from vanta.core.screenvision import BarDetector  # noqa: E402
from vanta.core.vision import (  # noqa: E402
    BALL,
    BUSH,
    ENEMY,
    GEM,
    PLAYER,
    TEAMMATE,
    WALL,
    Detection,
)

CLASSES = (PLAYER, ENEMY, TEAMMATE, WALL, BUSH, BALL, GEM)
CLASS_IDS = {name: index for index, name in enumerate(CLASSES)}
FRAME_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
OBJECTIVES = ("auto", "ball", "gems", "none")


def _cv2():
    try:
        import cv2
    except ImportError as error:
        raise OSError(
            'labelling needs opencv-python: python -m pip install -e ".[live]"'
        ) from error
    return cv2


def yolo_line(cls: str, box: Rect, width: int, height: int) -> str | None:
    """One `class cx cy w h` line, normalized and clipped, or None."""
    if cls not in CLASS_IDS or width <= 0 or height <= 0:
        return None
    x1 = max(0.0, min(float(width), float(box.x1)))
    y1 = max(0.0, min(float(height), float(box.y1)))
    x2 = max(0.0, min(float(width), float(box.x2)))
    y2 = max(0.0, min(float(height), float(box.y2)))
    if x2 <= x1 or y2 <= y1:
        return None
    cx = (x1 + x2) / 2.0 / width
    cy = (y1 + y2) / 2.0 / height
    bw = (x2 - x1) / width
    bh = (y2 - y1) / height
    return "%d %.6f %.6f %.6f %.6f" % (CLASS_IDS[cls], cx, cy, bw, bh)


def boxes_for_frame(frame, objective: str = "auto", bar_detector=None,
                    scene_reader=None, classical=None,
                    now: float | None = None) -> list[tuple[str, Rect]]:
    """The pre-labelled boxes for one frame.

    Bodies come from `BarDetector` (the same health-bar colours the live route
    uses), walls and bushes from `SceneReader`, gems from its gem objective and
    the ball from the HSV fallback. Projectiles are not one of the seven YOLO
    classes, so they are deliberately not written.
    """
    if objective not in OBJECTIVES:
        raise ValueError("objective must be one of %s" % ", ".join(OBJECTIVES))
    height, width = int(frame.shape[0]), int(frame.shape[1])
    bars = bar_detector or BarDetector(width, height)
    found: list[tuple[str, Rect]] = []
    for item in bars.detect(frame):
        if isinstance(item, Detection) and item.cls in CLASS_IDS:
            found.append((item.cls, item.box))

    reader = scene_reader or SceneReader()
    bar_list = getattr(bars, "bars", ())
    target = None
    if objective == "auto":
        # Read for the map and gems, then once more for the ball. The old code
        # read three full scenes for every frame; two is the minimum for two
        # objectives, and a single-objective run needs only one.
        scene = reader.read(frame, bars=bar_list, objective="gems")
        found.extend((WALL, rect) for rect in scene.walls)
        found.extend((BUSH, rect) for rect in scene.bushes)
        found.extend((GEM, rect) for rect in scene.gems)
        target = reader.read(frame, bars=bar_list, objective="ball").ball
    elif objective == "gems":
        scene = reader.read(frame, bars=bar_list, objective="gems")
        found.extend((WALL, rect) for rect in scene.walls)
        found.extend((BUSH, rect) for rect in scene.bushes)
        found.extend((GEM, rect) for rect in scene.gems)
    else:
        scene = reader.read(frame, bars=bar_list,
                            objective="ball" if objective == "ball" else None)
        found.extend((WALL, rect) for rect in scene.walls)
        found.extend((BUSH, rect) for rect in scene.bushes)
        if objective == "ball":
            target = scene.ball
    if target is not None:
        # The HSV ball rule is deliberately permissive and sees white UI as
        # well. Keep only a ball the scene reader also places on the floor;
        # a genuine ball is then one box, not eight white props.
        hsv = classical or ClassicalProjectileDetector()
        reach = 0.08 * width
        for item in hsv.detect(
                frame, now=time.monotonic() if now is None else now):
            if item.cls != BALL:
                continue
            center = item.box.center
            if math.hypot(center[0] - target[0],
                          center[1] - target[1]) <= reach:
                found.append((BALL, item.box))
    return found


def _frames(folder: str) -> list[Path]:
    root = Path(folder)
    if not root.is_dir():
        raise OSError("no frames folder at %s" % folder)
    paths = sorted(path for path in root.rglob("*")
                   if path.is_file() and path.suffix.lower() in FRAME_EXTENSIONS)
    if not paths:
        raise OSError("no images in %s" % folder)
    return paths


def _stem(path: Path, root: Path) -> str:
    relative = path.relative_to(root).with_suffix("")
    return "__".join(relative.parts)


def _write_metadata(out: Path) -> None:
    classes_txt = "\n".join(CLASSES) + "\n"
    (out / "classes.txt").write_text(classes_txt, encoding="utf-8")
    (out / "classes.json").write_text(
        json.dumps(list(CLASSES), indent=2) + "\n", encoding="utf-8")
    names = "\n".join("  %d: %s" % (index, name)
                      for index, name in enumerate(CLASSES))
    # No `path:` on purpose: Ultralytics resolves a relative path from the
    # working directory (or its datasets_dir), not from this YAML. Omitting it
    # makes the YAML's own folder the root, so `yolo train` works from repo
    # root and from anywhere else.
    (out / "data.yaml").write_text(
        "train: images/train\nval: images/val\n"
        "nc: %d\nnames:\n%s\n" % (len(CLASSES), names), encoding="utf-8")


def write_dataset(frames: str, out: str, val: float = 0.2, seed: int = 0,
                  objective: str = "auto") -> dict:
    """Write a YOLO dataset from `frames`; return counts for the report."""
    if objective not in OBJECTIVES:
        raise ValueError("objective must be one of %s" % ", ".join(OBJECTIVES))
    if not 0.0 < val < 1.0:
        raise ValueError("--val must be above 0 and below 1")
    cv2 = _cv2()
    paths = _frames(frames)
    if len(paths) < 2:
        raise ValueError("need at least two frames for a train/val split")
    root = Path(out)
    for name in ("images", "labels"):
        folder = root / name
        if folder.exists() and any(folder.rglob("*")):
            raise OSError("%s already has files; use a new --out" % folder)
    for name in ("images/train", "images/val", "labels/train", "labels/val"):
        (root / name).mkdir(parents=True, exist_ok=True)
    _write_metadata(root)

    order = list(paths)
    random.Random(seed).shuffle(order)
    # Always leave one image for training and one for validation; an empty
    # val split makes `yolo train` fail before it starts.
    val_count = min(len(order) - 1, max(1, round(len(order) * val)))
    validation = set(order[:val_count])
    counts = {name: 0 for name in CLASSES}
    saved = 0
    for path in order:
        frame = cv2.imread(str(path))
        if frame is None:
            raise OSError("cannot read %s" % path)
        height, width = int(frame.shape[0]), int(frame.shape[1])
        lines = []
        for cls, box in boxes_for_frame(frame, objective=objective):
            line = yolo_line(cls, box, width, height)
            if line is None:
                continue
            lines.append(line)
            counts[cls] += 1
        split = "val" if path in validation else "train"
        stem = _stem(path, Path(frames))
        target = root / "images" / split / (stem + path.suffix.lower())
        if target.exists():
            raise OSError("duplicate frame name: %s" % target)
        shutil.copy2(path, target)
        (root / "labels" / split / (stem + ".txt")).write_text(
            "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        saved += 1
    return {"frames": saved, "train": saved - len(validation),
            "val": len(validation), "boxes": sum(counts.values()),
            "classes": counts, "out": str(root)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="label_helper.py",
        description="Pre-label frames as a YOLO dataset with the rule/HSV detectors.")
    parser.add_argument("--frames", required=True, help="folder of captured images")
    parser.add_argument("--out", required=True, help="dataset folder to create")
    parser.add_argument("--val", type=float, default=0.2,
                        help="validation share, above 0 and below 1 (default 0.2)")
    parser.add_argument("--seed", type=int, default=0, help="split seed")
    parser.add_argument("--objective", choices=OBJECTIVES, default="auto",
                        help="objective boxes to pre-label (default auto)")
    args = parser.parse_args(argv)
    try:
        result = write_dataset(args.frames, args.out, val=args.val,
                               seed=args.seed, objective=args.objective)
    except (OSError, ValueError) as error:
        print("label_helper: %s" % error)
        return 1
    print("frames: %d train · %d val · %d boxes -> %s"
          % (result["train"], result["val"], result["boxes"], result["out"]))
    print("classes: " + ", ".join(CLASSES))
    print("boxes:   " + " · ".join("%s %d" % (name, result["classes"][name])
                                   for name in CLASSES))
    print("review:  pre-labels are not ground truth; open the labels in a YOLO editor")
    print("next:    correct the labels, then train with training/README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
