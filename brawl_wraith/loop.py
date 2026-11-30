"""The loop: capture -> detect -> decide -> act.

Everything it needs is injected, so the same loop runs against a real
emulator, a recorded video or a blank simulator.
"""
from __future__ import annotations

import math
import time
from collections import deque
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
    device_errors: int = 0
    last_device_error: str | None = None
    actions: int = 0
    supers: int = 0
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
                 clock=time.monotonic, logger=None, stage=None, hud_reader=None,
                 arena: dict | None = None):
        self.playstyle = playstyle
        self.source = source
        self.detector = detector
        self.device = device
        self.mode = mode
        self.info = brawlers_info or {}
        self.options = options or {}
        self.origin = joystick_origin
        # Touch targets, relative to the joystick. A real layout differs per
        # device and resolution, so the arena can override them.
        self.buttons = {
            "attack": (self.origin[0] + 900, self.origin[1] - 300),
            "super": (self.origin[0] + 1000, self.origin[1] + 150),
            "gadget": (self.origin[0] + 1000, self.origin[1] + 150),
            "hypercharge": (self.origin[0] + 1100, self.origin[1] + 150),
        }
        self.reaction = ReactionBuffer() if humanize else None
        self.tremor = Tremor() if humanize else None
        self.queue = ActionQueue(clock=clock)
        self.actions = {
            "brawler": brawler,
            "attack": lambda *a, **k: self.queue.request("attack", **k),
            "super": lambda x=None, y=None, relative=False: self.queue.request(
                "super", x=x, y=y, relative=relative),
            "gadget": lambda *a, **k: self.queue.request("gadget", x=a[0] if a else None),
            "hypercharge": lambda *a, **k: self.queue.request("hypercharge"),
            "gadget_ready": False,
            "super_ready": False,
            "hypercharge_ready": False,
        }
        # Arena geometry the playstyle needs (goal boxes, spawn points).
        self.actions.update(arena or {})
        if arena:
            self.buttons.update(arena.get("buttons") or {})
        self.api = PlaystyleAPI(build_world([], 1280, 720), self.info, self.actions,
                                options=self.options, mode=mode)
        self.stats = LoopStats()
        self.last_movement = (0.0, 0.0)
        self.logger = logger
        self.stage = stage
        self.hud = hud_reader
        self._track = deque(maxlen=6)
        self._ball = deque(maxlen=6)
        self.actions["enemy_history"] = []
        self.actions["ball_history"] = []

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
            hud = self.hud.read(frame, world.player, width, height,
                                enemies=world.enemies)
            world.player_hp = hud.hp
            world.ammo = hud.ammo
            world.super_charge = hud.super_charge
            world.enemy_hp = list(hud.enemy_hp)
            self.api.time_left = hud.time_left
            # Charged means usable: nothing else in the pipeline ever flips
            # this flag, so without the HUD the super was dead code.
            if hud.super_charge is not None:
                self.actions["super_ready"] = hud.super_charge >= 0.95

        self._track_enemy(world, start)
        self._track_ball(world, start)
        self.api.set_world(world)
        movement = self.playstyle.run(self.api.globals())
        self.last_movement = movement
        self.api.last_movement = movement

        if self.reaction:
            movement = self.reaction.push(movement, start * 1000.0)
        if self.tremor:
            movement = self.tremor.apply(movement)

        if self.device is not None:
            # adb dies mid-match: a dropped pipe must not take the loop with it.
            try:
                self.device.move(self.origin, movement)
                for action in self.queue.flush():
                    self._dispatch(action)
            except Exception as error:
                self.stats.device_errors += 1
                self.stats.last_device_error = str(error) or type(error).__name__
                self.queue.flush()      # never replay stale taps later
        else:
            for action in self.queue.flush():
                self.stats.actions += 1
                if action.kind == "super":
                    self.stats.supers += 1

        if self.logger is not None:
            current = getattr(self.stage, "stage", None)
            self.logger.frame(world, movement, self.mode,
                              extra={"stage": getattr(current, "value", None)})

        self.stats.record(time.monotonic() - start)
        self.stats.exceptions = self.playstyle.exceptions
        self.stats.last_error = self.playstyle.last_error
        return movement

    def _track_enemy(self, world, now: float) -> None:
        """Remember the nearest enemy's last positions, so shots can lead it.

        Without this the playstyle's interception always ran with a velocity of
        zero and aimed at where the enemy had just been.
        """
        if not world.enemies or world.player_pos is None:
            self._track.clear()
            self.actions["enemy_history"] = []
            return
        px, py = world.player_pos
        enemy = min(world.enemies,
                    key=lambda e: (e.center[0] - px) ** 2 + (e.center[1] - py) ** 2)
        center = enemy.center
        if self._track:
            last = self._track[-1][1]
            if math.hypot(center[0] - last[0], center[1] - last[1]) > 220.0:
                self._track.clear()   # a different enemy is the closest now
        self._track.append((now, center))
        self.actions["enemy_history"] = list(self._track)

    def _track_ball(self, world, now: float) -> None:
        """Ball position over time, so the API can expose its velocity.

        The paid client only infers it from frames; the doc claimed we expose
        it, and a playstyle that leads the ball needs it.
        """
        if world.ball is None:
            self._ball.clear()
            self.actions["ball_history"] = []
            return
        if self._ball:
            last = self._ball[-1][1]
            if math.hypot(world.ball[0] - last[0], world.ball[1] - last[1]) > 260.0:
                self._ball.clear()   # the ball respawned somewhere else
        self._ball.append((now, world.ball))
        self.actions["ball_history"] = list(self._ball)

    def _dispatch(self, action):
        self.stats.actions += 1
        if action.kind == "super":
            self.stats.supers += 1
        if action.kind == "attack":
            self._aimed_tap(action, self.buttons["attack"])
        elif action.kind in ("super", "gadget"):
            self.device.ability(self.buttons[action.kind])
        elif action.kind == "hypercharge":
            self.device.tap(*self.buttons["hypercharge"])

    def _aimed_tap(self, action, button) -> None:
        """Tap the button, or drag it towards the direction the brain chose.

        The playstyle computes a lead point; dropping it here made every shot
        fire in the movement direction instead.
        """
        dx, dy = action.payload.get("x"), action.payload.get("y")
        if dx is None or dy is None:
            self.device.tap(*button)
            return
        if not action.payload.get("relative"):
            me = self.api.world.player_pos
            if me is None:
                self.device.tap(*button)
                return
            dx, dy = dx - me[0], dy - me[1]
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            self.device.tap(*button)
            return
        self.device.ability(button, angle=math.atan2(dy, dx))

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
