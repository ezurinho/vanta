"""The loop: capture -> detect -> decide -> act.

Everything it needs is injected, so the same loop runs against a real
emulator, a recorded video or a blank simulator.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .actions import ActionQueue
from .api import PlaystyleAPI
from .humanize import ReactionBuffer, Tremor
from .modes import DEFAULT_MODE
from .sandbox import Playstyle
from .stage import Stage
from .vision import build_world


@dataclass
class LoopStats:
    frames: int = 0
    exceptions: int = 0
    actions: int = 0
    fps: float = 0.0
    last_error: str | None = None
    history: list[float] = field(default_factory=list)

    def record(self, dt: float):
        self.frames += 1
        self.history.append(dt)
        if len(self.history) > 120:
            self.history.pop(0)
        total = sum(self.history)
        self.fps = len(self.history) / total if total > 0 else 0.0


class Bot:
    def __init__(self, playstyle: Playstyle, source, detector, device=None,
                 brawler: str = "bull", brawlers_info: dict | None = None,
                 options: dict | None = None, joystick_origin=(250, 600),
                 humanize: bool = True, mode: str = DEFAULT_MODE,
                 clock=time.monotonic, logger=None, stage=None, hud_reader=None):
        self.playstyle = playstyle
        self.source = source
        self.detector = detector
        self.device = device
        self.mode = mode
        self.info = brawlers_info or {}
        self.options = options or {}
        self.origin = joystick_origin
        self.reaction = ReactionBuffer() if humanize else None
        self.tremor = Tremor() if humanize else None
        self.queue = ActionQueue(clock=clock)
        self.actions = {
            "brawler": brawler,
            "attack": lambda *a, **k: self.queue.request("attack"),
            "super": lambda *a, **k: self.queue.request("super", x=a[0] if a else None),
            "gadget": lambda *a, **k: self.queue.request("gadget", x=a[0] if a else None),
            "hypercharge": lambda *a, **k: self.queue.request("hypercharge"),
            "gadget_ready": False,
            "super_ready": False,
            "hypercharge_ready": False,
        }
        self.api = PlaystyleAPI(build_world([], 1280, 720), self.info, self.actions,
                                options=self.options, mode=mode)
        self.stats = LoopStats()
        self.last_movement = (0.0, 0.0)
        self.logger = logger
        self.stage = stage
        self.hud = hud_reader

    # ---------- one frame ----------
    def step(self, now: float | None = None) -> tuple[float, float]:
        start = now if now is not None else time.monotonic()
        frame = self.source.grab()
        detections = self.detector.detect(frame)
        width, height = frame_size(frame)
        world = build_world(detections, width, height)

        # Outside a match the playstyle must not run: no player, no decision.
        if self.stage is not None:
            self.stage.observe(world.player is not None)
            if self.stage.stage != Stage.MATCH:
                self.stats.record(time.monotonic() - start)
                return (0.0, 0.0)

        if self.hud is not None:
            hud = self.hud.read(frame, world.player, width, height)
            world.player_hp = hud.hp
            world.ammo = hud.ammo
            world.super_charge = hud.super_charge
            self.api.time_left = hud.time_left

        self.api.set_world(world)
        movement = self.playstyle.run(self.api.globals())
        self.last_movement = movement
        self.api.last_movement = movement

        if self.reaction:
            movement = self.reaction.push(movement, start * 1000.0)
        if self.tremor:
            movement = self.tremor.apply(movement)

        if self.device is not None:
            self.device.move(self.origin, movement)
            for action in self.queue.flush():
                self._dispatch(action)
        else:
            self.stats.actions += len(self.queue.flush())

        if self.logger is not None:
            current = getattr(self.stage, "stage", None)
            self.logger.frame(world, movement, self.mode,
                              extra={"stage": getattr(current, "value", None)})

        self.stats.record(time.monotonic() - start)
        self.stats.exceptions = self.playstyle.exceptions
        self.stats.last_error = self.playstyle.last_error
        return movement

    def _dispatch(self, action):
        self.stats.actions += 1
        if action.kind == "attack":
            self.device.tap(self.origin[0] + 900, self.origin[1] - 300)
        elif action.kind in ("super", "gadget"):
            self.device.ability((self.origin[0] + 1000, self.origin[1] + 150))
        elif action.kind == "hypercharge":
            self.device.tap(self.origin[0] + 1100, self.origin[1] + 150)

    def run(self, frames: int | None = None, fps: float = 60.0) -> LoopStats:
        period = 1.0 / fps
        count = 0
        while frames is None or count < frames:
            self.step()
            count += 1
            time.sleep(period)
        return self.stats


def frame_size(frame, default=(1280, 720)):
    shape = getattr(frame, "shape", None)
    if shape and len(shape) >= 2:
        return int(shape[1]), int(shape[0])
    if isinstance(frame, (list, tuple)) and frame and isinstance(frame[0], (list, tuple)):
        return len(frame[0]), len(frame)
    return default
