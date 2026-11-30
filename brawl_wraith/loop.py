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
        # The point the last attack was aimed at, so a simulator can tell a
        # shot at the focused enemy from one at whoever happens to be closest.
        self.last_aim: tuple[float, float] | None = None
        self.logger = logger
        self.stage = stage
        self.hud = hud_reader
        # One short history per enemy: a single shared one meant the brain
        # led whichever enemy was closest, not the one it was shooting at.
        self._tracks: list = []
        self._ball = deque(maxlen=6)
        self.actions["enemy_history"] = []
        self.actions["enemy_tracks"] = []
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

        self._track_enemies(world, start)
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
            # A super is an action too, but it is not an aimed shot: clearing
            # first keeps the last attack's point from being reused for it.
            self.last_aim = None
            for action in self.queue.flush():
                self.stats.actions += 1
                if action.kind == "super":
                    self.stats.supers += 1
                elif action.kind == "attack":
                    self.last_aim = self._attack_point(action)

        if self.logger is not None:
            current = getattr(self.stage, "stage", None)
            self.logger.frame(world, movement, self.mode,
                              extra={"stage": getattr(current, "value", None)})

        self.stats.record(time.monotonic() - start)
        self.stats.exceptions = self.playstyle.exceptions
        self.stats.last_error = self.playstyle.last_error
        return movement

    def _track_enemies(self, world, now: float) -> None:
        """A short history per enemy, so a shot can lead the one it is aimed at.

        `enemy_history` stays as the nearer enemy's history for playstyles
        written against it; `enemy_tracks` carries every enemy, which is what
        makes leading the focused target possible.
        """
        self._tracks, self.actions["enemy_tracks"] = track_enemies(
            self._tracks, world, now)
        nearest = None
        if self._tracks and world.player_pos is not None:
            px, py = world.player_pos
            nearest = min(self._tracks, key=lambda tr: (
                (tr[0][0] - px) ** 2 + (tr[0][1] - py) ** 2))
        self.actions["enemy_history"] = list(nearest[1]) if nearest else []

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

    def _attack_point(self, action) -> tuple[float, float] | None:
        """Where an attack action points, in world pixels."""
        dx, dy = action.payload.get("x"), action.payload.get("y")
        if dx is None or dy is None:
            return None
        if action.payload.get("relative"):
            me = self.api.world.player_pos
            if me is None:
                return None
            return (me[0] + dx, me[1] + dy)
        return (dx, dy)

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


TRACK_RADIUS = 120.0     # px: beyond this a detection is a different enemy
TRACK_GAP = 220.0        # px between frames: that is not a walk, it is a new enemy


def track_enemies(tracks, world, now: float):
    """Update per-enemy position histories; return (tracks, published).

    Identity is position, as in the HUD reader: NMS reorders detections, so
    an index would hand one enemy's velocity to another. A track that is not
    matched this frame is dropped, and a new detection starts its own.
    """
    if not world.enemies:
        return [], []
    limit = TRACK_RADIUS * TRACK_RADIUS
    used = set()
    kept = []
    for enemy in world.enemies[:4]:
        center = enemy.center
        best, best_gap = None, limit
        for i, tr in enumerate(tracks):
            if i in used:
                continue
            gap = (tr[0][0] - center[0]) ** 2 + (tr[0][1] - center[1]) ** 2
            if gap <= best_gap:
                best, best_gap = i, gap
        if best is None:
            track = [center, []]
        else:
            track = tracks[best]
            used.add(best)
        history = track[1]
        if history and math.hypot(center[0] - history[-1][1][0],
                                  center[1] - history[-1][1][1]) > TRACK_GAP:
            history.clear()      # respawn, not a step
        history.append((now, center))
        if len(history) > 6:
            history.pop(0)
        track[0] = center
        kept.append(track)
    return kept, [(tr[0], list(tr[1])) for tr in kept]


def frame_size(frame, default=(1280, 720)):
    shape = getattr(frame, "shape", None)
    if shape and len(shape) >= 2:
        return int(shape[1]), int(shape[0])
    if isinstance(frame, (list, tuple)) and frame and isinstance(frame[0], (list, tuple)):
        return len(frame[0]), len(frame)
    return default
