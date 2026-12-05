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
from .threats import Cadence, Guns
from .threats import track as track_shots
from .tracking import pair
from .vision import ENEMY, build_world

MIN_FRAME_SECONDS = 1e-4   # 100 us: the floor for a wall-clock sample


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
    hud_errors: int = 0
    last_hud_error: str | None = None
    history: list[float] = field(default_factory=list)
    _dt_total: float = field(default=0.0, init=False, repr=False)

    def __post_init__(self):
        # Keep the running sum in step with a pre-filled history (tests and
        # callers can construct LoopStats(history=[...]) directly).
        self._dt_total = sum(self.history)

    def record(self, dt: float):
        # Windows' monotonic clock can return the same tick for two frames.
        # A zero delta used to leave fps at 0; a tiny floor keeps the reading
        # finite without pretending the engine runs at an unbounded rate.
        try:
            dt = float(dt)
        except (TypeError, ValueError):
            dt = 0.0
        if not math.isfinite(dt) or dt < MIN_FRAME_SECONDS:
            dt = MIN_FRAME_SECONDS
        self.frames += 1
        self.history.append(dt)
        self._dt_total += dt
        if len(self.history) > 120:
            self._dt_total -= self.history.pop(0)
        self.fps = len(self.history) / self._dt_total if self._dt_total > 0 else 0.0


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
        # The file's own API generation: a 0.9.10/1.0 file answers ranges in
        # pixels and a 1.1 file in ground tiles. The header declares it; a
        # file without the header is 1.1.
        self.api.pyla_version = str(getattr(playstyle, "api_version", "1.1"))
        self.stats = LoopStats()
        self.last_movement = (0.0, 0.0)
        # The point the last attack was aimed at, so a simulator can tell a
        # shot at the focused enemy from one at whoever happens to be closest.
        self.last_aim: tuple[float, float] | None = None
        self.logger = logger
        self.stage = stage
        self.hud = hud_reader
        # The last HUD result, so the field can say which of its numbers were
        # served from a hold (`Hud.stale`) instead of drawn as fresh.
        self.last_hud = None
        # One short history per enemy: a single shared one meant the brain
        # led whichever enemy was closest, not the one it was shooting at.
        self._tracks: list = []
        self._ball = deque(maxlen=6)
        self.actions["enemy_history"] = []
        self.actions["enemy_tracks"] = []
        self.actions["ball_history"] = []
        # Shells in the air, their velocities and the enemy's firing rhythm.
        self._shots: list = []
        self._cadence = Cadence(prior=(self.options or {}).get("volley_prior"))
        # One reload clock per body: a two-on-one is not one gun.
        self._guns = Guns(prior=(self.options or {}).get("volley_prior"))
        self._last_step_at: float | None = None

    @property
    def volley_interval(self) -> float | None:
        """The enemy rhythm this session measured, for the coach to keep."""
        return self._cadence.interval

    # ---------- one frame ----------
    def step(self, now: float | None = None) -> tuple[float, float]:
        # FPS is a wall-clock measurement. perf_counter has a much finer
        # resolution than monotonic on Windows, where two adjacent frames can
        # otherwise share a tick and make the reading look like zero.
        started = time.perf_counter()
        # A device failure is a fact about this frame, not for ever: the
        # live session allows one frame for a channel that had worked and is
        # reopened on the next step, while `device_errors` keeps the count.
        self.stats.last_device_error = None
        # `now` is the game clock (the bench passes simulated seconds); wall
        # time is what the FPS history must measure, or every bench frame
        # records a multi-hour delta and fps reads as zero.
        clock_now = started if now is None else now
        frame = self.source.grab()
        detections = self.detector.detect(frame)
        width, height = frame_size(frame)
        world = build_world(detections, width, height)
        # The map, the gas, the cubes and the spawnables are not detections:
        # they belong to the field, and rebuilding the world every frame must
        # not lose them. A live frame without them leaves the empty defaults.
        for key in ("field", "gas", "power_cubes", "cube_boxes",
                    "spawnables", "enemy_spawnables", "teammate_spawnables"):
            if hasattr(self.detector, key):
                setattr(world, key, getattr(self.detector, key))

        # Outside a match the playstyle must not run: no player, no decision.
        if self.stage is not None:
            self.stage.observe(world.player is not None)
            if self.stage.stage != Stage.MATCH:
                self.stats.record(time.perf_counter() - started)
                return (0.0, 0.0)

        if self.hud is not None:
            # A HUD reader sees arbitrary frames; one malformed capture must
            # degrade to "unknown" for that frame, not kill the session.
            try:
                # Detections, not just boxes: the detector already measured
                # each bar's fill, and the HUD uses that number instead of
                # reading the same pixels again and disagreeing with it.
                enemies = [d for d in detections if d.cls == ENEMY]
                hud = self.hud.read(frame, world.player, width, height,
                                    enemies=enemies or world.enemies)
            except Exception as error:
                self.stats.hud_errors += 1
                self.stats.last_hud_error = str(error) or type(error).__name__
                self.last_hud = None
                self.actions["super_ready"] = False
                self.api.time_left = None
            else:
                self.last_hud = hud
                world.player_hp = hud.hp
                world.ammo = hud.ammo
                world.super_charge = hud.super_charge
                world.enemy_hp = list(hud.enemy_hp)
                self.api.time_left = hud.time_left
                # Charged means usable: nothing else in the pipeline ever
                # flips this flag. An unknown ring must clear a previous
                # charged state, or a lost read would keep the super armed.
                self.actions["super_ready"] = (hud.super_charge is not None
                                                and hud.super_charge >= 0.95)

        self._track_enemies(world, clock_now)
        self._track_ball(world, clock_now)
        self._track_shots(world, clock_now)
        self.api.set_world(world)
        movement = self.playstyle.run(self.api.globals())
        self.last_movement = movement
        self.api.last_movement = movement

        if self.reaction:
            movement = self.reaction.push(movement, clock_now * 1000.0)
        if self.tremor:
            movement = self.tremor.apply(movement)

        if self.device is not None:
            # adb dies mid-match: a dropped pipe must not take the loop with it.
            try:
                self.device.move(self.origin, movement)
                self.last_aim = None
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

        self.stats.record(time.perf_counter() - started)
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

    def _track_shots(self, world, now: float) -> None:
        """Velocities for the shells on screen, and the enemy's reload rhythm.

        A detector only says where a shell is. Two frames say where it is
        going, which is the difference between a dodge and a guess.
        """
        dt = None if self._last_step_at is None else now - self._last_step_at
        self._last_step_at = now
        self._shots = track_shots(self._shots, world.shots, dt or 1.0 / 30.0, now)
        self._cadence.observe(now, len(self._shots))
        self._guns.observe(now, self._shots, world.enemies, world.tile_px,
                           world.player_pos, world.teammates)
        self.actions["reloading_enemies"] = self._guns.reloading(now)
        self.actions["incoming_shots"] = self._shots
        self.actions["seconds_since_enemy_shot"] = self._cadence.since(now)
        self.actions["enemy_shot_interval"] = self._cadence.interval

    def _dispatch(self, action):
        self.stats.actions += 1
        if action.kind == "super":
            self.stats.supers += 1
        if action.kind == "attack":
            self.last_aim = self._attack_point(action)
            self._aimed_tap(action, self.buttons["attack"])
        elif action.kind == "gadget":
            # A gadget is instant: the point a playstyle passes is only
            # compatibility with the paid client's signature.
            self.device.ability(self.buttons["gadget"])
        elif action.kind == "super":
            # Supers are aimed too. Dropping the point here fired every one
            # of them in the walk direction, however the brain had aimed it.
            self.device.ability(self.buttons["super"],
                                angle=self._aim_angle(action))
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

    def _aim_angle(self, action) -> float | None:
        """Direction of the point an action aims at, or None for a plain tap.

        Absolute points are relative to the player, which only exists while a
        brawler is on screen; without one the action degrades to a tap.
        """
        dx, dy = action.payload.get("x"), action.payload.get("y")
        if dx is None or dy is None:
            return None
        if not action.payload.get("relative"):
            me = self.api.world.player_pos
            if me is None:
                return None
            dx, dy = dx - me[0], dy - me[1]
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return None
        return math.atan2(dy, dx)

    def _aimed_tap(self, action, button) -> None:
        """Tap the button, or drag it towards the direction the brain chose.

        The playstyle computes a lead point; dropping it here made every shot
        fire in the movement direction instead.
        """
        angle = self._aim_angle(action)
        if angle is None:
            self.device.tap(*button)
            return
        self.device.ability(button, angle=angle)

    def run(self, frames: int | None = None, fps: float = 60.0) -> LoopStats:
        period = 1.0 / fps
        count = 0
        while frames is None or count < frames:
            self.step()
            count += 1
            time.sleep(period)
        return self.stats


TRACK_GAP = 220.0        # px between frames: that is not a walk, it is a new enemy


def track_enemies(tracks, world, now: float):
    """Update per-enemy position histories; return (tracks, published).

    Identity is position, as in the HUD reader: NMS reorders detections, so
    an index would hand one enemy's velocity to another. A track that is not
    matched this frame is dropped, and a new detection starts its own.
    """
    if not world.enemies:
        return [], []
    centres = [enemy.center for enemy in world.enemies[:4]]
    matches, _unmatched = pair([(tr[0][0], tr[0][1]) for tr in tracks], centres)
    held = {ni: oi for oi, ni in matches}
    kept = []
    for ni, center in enumerate(centres):
        track = tracks[held[ni]] if ni in held else [center, []]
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
