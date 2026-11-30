"""The loop: capture -> detect -> decide -> act.

Deliberately small. Everything it needs is injected, so the same loop runs
against a real emulator, a recorded video or a blank simulator.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .api import PlaystyleAPI
from .humanize import ReactionBuffer, Tremor
from .sandbox import Playstyle, load
from .vision import build_world


@dataclass
class LoopStats:
    frames: int = 0
    exceptions: int = 0
    fps: float = 0.0
    last_error: str | None = None
    history: list[float] = field(default_factory=list)

    def record(self, dt: float):
        self.frames += 1
        self.history.append(dt)
        if len(self.history) > 120:
            self.history.pop(0)
        self.fps = 1.0 / (sum(self.history) / len(self.history)) if sum(self.history) else 0.0


class Bot:
    def __init__(self, playstyle: Playstyle, source, detector, device=None,
                 brawler: str = "bull", brawlers_info: dict | None = None,
                 options: dict | None = None, joystick_origin=(250, 600),
                 humanize: bool = True):
        self.playstyle = playstyle
        self.source = source
        self.detector = detector
        self.device = device
        self.brawler = brawler
        self.info = brawlers_info or {}
        self.options = options or {}
        self.origin = joystick_origin
        self.reaction = ReactionBuffer() if humanize else None
        self.tremor = Tremor() if humanize else None
        self.actions = {
            "brawler": brawler,
            "attack": self._attack,
            "super": self._ability,
            "gadget": self._ability,
            "hypercharge": lambda: None,
            "gadget_ready": False,
            "super_ready": False,
            "hypercharge_ready": False,
        }
        self.stats = LoopStats()

    # ---------- actions ----------
    def _attack(self, touch_up=True, touch_down=True):
        self._pending_attack = True

    def _ability(self, x=None, y=None, relative=False):
        self._pending_ability = (x, y, relative)

    # ---------- loop ----------
    def step(self, now_ms: float | None = None) -> tuple[float, float]:
        start = time.time()
        frame = self.source.grab()
        detections = self.detector.detect(frame)
        world = build_world(detections, world_width(frame, 1280), world_height(frame, 720))
        api = PlaystyleAPI(world, self.info, self.actions, options=self.options)
        movement = self.playstyle.run(api.globals())
        if self.reaction:
            movement = self.reaction.push(movement, now_ms or start * 1000.0)
        if self.tremor:
            movement = self.tremor.apply(movement)
        if self.device is not None:
            self.device.move(self.origin, movement)
        self.stats.record(time.time() - start)
        if self.playstyle.last_error:
            self.stats.exceptions = self.playstyle.exceptions
            self.stats.last_error = self.playstyle.last_error
        return movement


def world_width(frame, default):
    return int(frame.shape[1]) if hasattr(frame, "shape") and len(frame.shape) >= 2 else default


def world_height(frame, default):
    return int(frame.shape[0]) if hasattr(frame, "shape") and len(frame.shape) >= 2 else default
