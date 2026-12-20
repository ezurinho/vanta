"""ONNX vision entry point for VANTA.

The design follows the screen-only pipeline that PylaAI (CC BY-NC 4.0,
https://github.com/PylaAI/PylaAI) made popular: preprocess one frame, run a
YOLO-style ONNX model, decode boxes into the classes the world model reads.
The code below is VANTA's own; see CREDITS.md.

onnxruntime is optional. Without it, or without a model file, this module
returns `None` so the game loop keeps its existing detector and never invents
a body. A session can be injected, which is how the tests run with no model.
"""
from __future__ import annotations

import os

from .vision import LIVE_CLASSES, OnnxDetector

# Classes the world model consumes, in the order a trained export uses.
DEFAULT_CLASSES = list(LIVE_CLASSES)


def onnx_available() -> bool:
    """True when onnxruntime can be imported in this Python."""
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return True


def model_present(path: str | None) -> bool:
    """True when `path` names a real, non-empty ONNX file."""
    if not path:
        return False
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def create_onnx_detector(
    model_path: str | None,
    classes: list[str] | None = None,
    *,
    conf: float = 0.35,
    size: tuple[int, int] = (640, 640),
    device: str = "auto",
    session=None,
    session_factory=None,
) -> OnnxDetector | None:
    """Build the ONNX detector, or return `None` when it cannot run.

    A passed `session` skips the file and onnxruntime checks, so tests can
    exercise the whole pre/post-processing contract with a fake model.
    """
    names = list(classes or DEFAULT_CLASSES)
    if session is not None:
        return OnnxDetector(
            model_path or "in-memory", names, conf=conf, size=size,
            device=device, session=session, session_factory=session_factory,
        )
    if not model_present(model_path):
        return None
    if session_factory is None and not onnx_available():
        return None
    try:
        return OnnxDetector(
            str(model_path), names, conf=conf, size=size, device=device,
            session_factory=session_factory,
        )
    except Exception:
        return None


def vision_status(model_path: str | None, *, session=None) -> tuple[bool, str]:
    """(usable, one-line English status) for the Settings and doctor output."""
    if session is not None:
        return True, "onnx vision: injected session ready"
    if not model_present(model_path):
        return False, "onnx vision: no model file (placeholder detector in use)"
    if not onnx_available():
        return False, "onnx vision: model found, onnxruntime not installed"
    return True, "onnx vision: %s ready" % os.path.basename(str(model_path))
