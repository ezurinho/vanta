"""The loop: capture -> detect -> decide -> act.

Everything it needs is injected, so the same loop runs against a real
emulator, a recorded video or a blank simulator.
"""
from __future__ import annotations

import math
import time
from collections import deque
from contextlib import nullcontext
from dataclasses import dataclass, field

from .actions import ActionQueue
from .api import PlaystyleAPI
from .dodge_report import DodgeReporter
from .gate import GEOMETRY_MISMATCH, OK
from .geometry_gate import GeometryGate
from .humanize import ReactionBuffer, Tremor
from .modes import DEFAULT_MODE
from .projectiles import ProjectileTracker, load_config
from .sandbox import Playstyle
from .stage import Stage
from .threats import Cadence, Guns
from .tracking import pair
from .vision import ENEMY, build_world

MIN_FRAME_SECONDS = 1e-4   # 100 us: the floor for a wall-clock sample


class GeometryError(RuntimeError):
    """The frame does not fit a viewport this run can read and tap safely."""

    reason = GEOMETRY_MISMATCH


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
                 humanize: bool = True, humanize_seed: int | None = None,
                 mode: str = DEFAULT_MODE,
                 clock=time.monotonic, logger=None, stage=None, hud_reader=None,
                 arena: dict | None = None, projectile_config=None,
                 layout=None, enforce_viewport: bool = False,
                 profiler=None):
        self.playstyle = playstyle
        self.source = source
        self.detector = detector
        self.device = device
        self.mode = mode
        # Auto is per match, not per session: a keep-playing session that
        # moves from Brawl Ball to Gem Grab must resolve the next mode again.
        self._auto_mode = str(mode).lower() == "auto"
        # The clock the auto mode gets to find an objective before it falls
        # back to fighting. A match frame can miss the ball behind a wall
        # or under a brawler for a moment; a mode is not a per-frame read.
        self._auto_since: float | None = None
        # A player bar that is gone for longer than a respawn is a result
        # or a lobby, not a death: the next match has to read its mode again.
        self._absent_since: float | None = None
        self._awaiting_match = False
        # A match is open from the first player frame until the clock (or the
        # absence) says it ended. This, not the stage machine, is what keeps
        # the clock probe alive through a respawn.
        self._match_open = False
        self._last_clock: float | None = None
        self._clock_seen_at: float | None = None
        self.info = brawlers_info or {}
        self.options = options or {}
        self.origin = joystick_origin
        # The normalized layout, when the caller has one, is what makes a
        # rotation or a resized window safe: the loop can move its pixel
        # origin and buttons to the new frame before the next decision.
        self.layout = layout
        # A live run must refuse a viewport it cannot scale safely. A replay,
        # a shadow run and the bench may use an arbitrary saved image, so they
        # keep the layout recalculation but not the live-only resolution gate.
        self.enforce_viewport = bool(enforce_viewport)
        # The viewport this run resolved. A frame that does not match it is
        # not read at all until the new size is adopted and the layout moved.
        self.geometry: GeometryGate | None = None
        self.last_geometry = None
        self.last_geometry_reason = OK
        # Touch targets, relative to the joystick. A real layout differs per
        # device and resolution, so the arena can override them.
        self.buttons = {
            "attack": (self.origin[0] + 900, self.origin[1] - 300),
            "super": (self.origin[0] + 1000, self.origin[1] + 150),
            "gadget": (self.origin[0] + 1000, self.origin[1] + 150),
            "hypercharge": (self.origin[0] + 1100, self.origin[1] + 150),
        }
        self.reaction = ReactionBuffer(seed=humanize_seed) if humanize else None
        self.tremor = Tremor(seed=humanize_seed) if humanize else None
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
            # The API and the tracker must read the same TOML. Without this,
            # a test or runner could inject one config and dodge with another.
            "projectile_config": projectile_config,
        }
        if projectile_config is None:
            projectile_config = load_config()
        self.actions["projectile_config"] = projectile_config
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
        # A pipeline bench passes a callable stage -> context manager; the
        # live loop passes nothing and pays a single `if` per stage.
        self.profiler = profiler
        self.last_movement = (0.0, 0.0)
        # The point the last attack was aimed at, so a simulator can tell a
        # shot at the focused enemy from one at whoever happens to be closest.
        self.last_aim: tuple[float, float] | None = None
        self.logger = logger
        self.stage = stage
        self.hud = hud_reader
        # The live full-auto cycle reads the same frame the brain just used;
        # a second capture for the menu detector would see a different
        # moment and could tap at a screen that is already gone.
        self.last_frame = None
        self.last_world = None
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
        self.actions["predicted_shots"] = []
        self._projectile_tracker = ProjectileTracker(
            projectile_config.tracker)
        self.dodge_report = DodgeReporter(projectile_config.dodge)
        self.actions["dodge_reporter"] = self.dodge_report
        self._cadence = Cadence(prior=(self.options or {}).get("volley_prior"))
        # One reload clock per body: a two-on-one is not one gun.
        self._guns = Guns(prior=(self.options or {}).get("volley_prior"))

    @property
    def volley_interval(self) -> float | None:
        """The enemy rhythm this session measured, for the coach to keep."""
        return self._cadence.interval

    def use_playstyle(self, playstyle: Playstyle, options: dict | None = None,
                      projectile_config=None, path: str | None = None):
        """Swap the brain of a running bot, e.g. after a new brawler pick.

        The next frame runs the new playstyle with its own options, API
        version, dodge settings and shell tracker. The world, the HUD, the
        mode and the input queue stay as they are.
        """
        from .pyla import apply_playstyle_options
        self.playstyle = playstyle
        merged = (dict(options) if options is not None
                  else apply_playstyle_options(playstyle))
        self.options = merged
        self.api.options = merged
        self.api.pyla_version = str(getattr(playstyle, "api_version", "1.1"))
        self.api.persistent = {"time_since_holding_attack": None}
        if projectile_config is not None:
            self.actions["projectile_config"] = projectile_config
            self.api.projectile_config = projectile_config
            self._projectile_tracker = ProjectileTracker(
                projectile_config.tracker)
            self.dodge_report = DodgeReporter(projectile_config.dodge)
            self.actions["dodge_reporter"] = self.dodge_report
        if path:
            self.playstyle_file = path
        return self

    def rescale(self, layout, width: int, height: int) -> None:
        """Move the joystick and buttons to a new captured viewport.

        The playstyle already speaks fractions, but the loop's joystick
        origin and `InputPolicy`'s classifier are pixels.  A rotation or a
        resized emulator window changes both; keeping the old pair would send
        every swipe to the previous frame's coordinates.
        """
        self.origin = layout.origin(int(width), int(height))
        buttons = layout.buttons(int(width), int(height))
        self.buttons.update(buttons)
        for name in ("gadget", "hypercharge"):
            self.buttons[name] = buttons.get(name, (-1.0, -1.0))
        geometry = getattr(self, "geometry", None)
        if geometry is not None:
            geometry.adopt(int(width), int(height))

    def _check_geometry(self, width: int, height: int):
        if self.geometry is None:
            if self.enforce_viewport and self.layout is not None:
                from . import profiles

                problem = profiles.resolution_problem(width, height)
                if problem:
                    raise GeometryError("geometry_mismatch: %s" % problem)
            self.geometry = GeometryGate(width, height)
        return self.geometry.check(width, height)

    def _resolve_geometry(self, width: int, height: int) -> None:
        """Adopt a supported new viewport; refuse one the layout cannot hold."""
        from . import profiles

        problem = profiles.resolution_problem(width, height)
        if problem:
            self.geometry.pending = None
            if self.enforce_viewport:
                raise GeometryError("geometry_mismatch: %s" % problem)
            return
        if self.layout is not None:
            self.rescale(self.layout, width, height)
            resizer = getattr(self.device, "resize", None)
            if resizer is not None:
                resizer(width, height, self.layout)
        # With no layout the size is still safe to adopt (the zones are
        # fractions); `resolve` is the gate's own adoption step.
        self.geometry.resolve()
        resizer = getattr(self.detector, "rescale", None)
        if resizer is not None:
            resizer(width, height)

    def _measure(self, stage: str):
        """A stage's timer, or a no-op context when nothing is profiling."""
        # A test may build a Bot with `__new__`; no profiler is the normal
        # live case, not an error.
        profiler = getattr(self, "profiler", None)
        if profiler is None:
            return nullcontext()
        return profiler(stage)

    # ---------- one frame ----------
    def capture(self):
        """Grab one frame without deciding or touching anything."""
        with self._measure("capture"):
            frame = self.source.grab()
        self.last_frame = frame
        return frame

    def step(self, now: float | None = None, frame=None) -> tuple[float, float]:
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
        self.dodge_report.begin_frame(clock_now, self.stats.frames)
        if frame is None:
            frame = self.capture()
        else:
            self.last_frame = frame
        width, height = frame_size(frame)
        # The viewport gate runs before the detector: a rotated or resized
        # frame has no valid pixel zones, so nothing is read from it. The
        # first frame sets the active geometry; a changed one is reported as
        # `geometry_mismatch` and is adopted (with its layout moved) only if
        # the new size is one the project supports.
        with self._measure("geometry"):
            reading = self._check_geometry(width, height)
            if not reading.ok:
                self.last_geometry = reading
                self.last_geometry_reason = reading.reason
                self._resolve_geometry(width, height)
                self.stats.record(time.perf_counter() - started)
                return (0.0, 0.0)
            self.last_geometry = None
            self.last_geometry_reason = OK
        with self._measure("detect"):
            detections = self.detector.detect(frame)
        with self._measure("world"):
            world = build_world(detections, width, height)
            self.last_world = world
            # The map, the gas, the cubes and the spawnables are not
            # detections: they belong to the field, and rebuilding the world
            # every frame must not lose them. A live frame without them
            # leaves the empty defaults.
            for key in ("field", "gas", "power_cubes", "cube_boxes",
                        "spawnables", "enemy_spawnables",
                        "teammate_spawnables"):
                if hasattr(self.detector, key):
                    setattr(world, key, getattr(self.detector, key))

        # The live bridge hands over the body under the proof's player bar.
        # `BarDetector`'s stripe scan can miss a live 720p frame; the HUD and
        # the playstyle must see the same player the proof saw, not a second
        # detector's empty answer.
        if world.player is None:
            live_body = getattr(self, "live_player_body", None)
            if live_body is not None:
                world.player = live_body

        # A respawn is not a result: 7 s at most in Brawl Ball. Only an
        # absence longer than that, or a stopped match clock, is allowed
        # to arm a new match. The clock is still drawn during a respawn.
        player_present = world.player is not None
        quiet = None
        stage_now = getattr(self.stage, "stage", None)
        # `_match_open` is the respawn window: it is set on a player frame and
        # only `_remember_absence` closes it (a missing clock, a frozen one for
        # two seconds, or eight seconds without the player). The stage machine
        # leaves MATCH after three frames, so it cannot answer this question:
        # a 7 s respawn would look like a result and re-resolve auto.
        if (not player_present and self.hud is not None
                and (self.stage is None or self._match_open)):
            try:
                with self._measure("clock_probe"):
                    # Only the clock: ammo, super and enemy bars are combat
                    # reads and must not happen outside a match.
                    quiet = self.hud.read(frame, None, width, height,
                                          stage=Stage.MATCH, clock_only=True,
                                          assume_match=self.stage is None)
            except Exception:
                quiet = None
        with self._measure("stage"):
            self._remember_absence(
                player_present, clock_now,
                time_left=None if quiet is None else quiet.time_left)

            # Outside a match the playstyle must not run: no player, no
            # decision.
            if self.stage is not None:
                before = stage_now
                self.stage.observe(
                    world.player is not None,
                    lobby_seen=bool(getattr(self, "live_lobby", False)),
                    match_seen=getattr(self, "live_match", None))
                # The HUD read below must use the stage this frame produced,
                # not the one the previous frame ended with: otherwise the
                # first match frame (and the first one after a respawn) is
                # read as a menu and loses its health, ammo and super.
                stage_now = self.stage.stage
                if before == Stage.MATCH and self.stage.stage != Stage.MATCH:
                    # The match is over. Its held numbers must not seed the
                    # next one: without this, a super ring read at 100% just
                    # before the result is still "held" on the first frame
                    # of the next match, and nothing between the two ever
                    # ages it.
                    if self.hud is not None:
                        self.hud.reset()
                    self.last_hud = None
                    self.actions["super_ready"] = False
                if self.stage.stage != Stage.MATCH:
                    self.stats.record(time.perf_counter() - started)
                    return (0.0, 0.0)

        # A respawn still has no player under the (missing) bar. The stage
        # may stay MATCH for a few frames, but the playstyle would be dead
        # input: no HUD, no target, no movement until the player is back.
        # A bench has no stage, and there a playstyle must still run.
        if self.stage is not None and world.player is None:
            self.last_hud = None
            self.actions["super_ready"] = False
            self.api.time_left = None
            self.api.set_world(world)
            self.api.game_time = clock_now
            self.stats.record(time.perf_counter() - started)
            return (0.0, 0.0)

        self._resolve_auto(getattr(self.detector, "scene", None),
                            world.player is not None, clock_now)

        if self.hud is not None:
            # A HUD reader sees arbitrary frames; one malformed capture must
            # degrade to "unknown" for that frame, not kill the session.
            try:
                with self._measure("hud"):
                    # Detections, not just boxes: the detector already
                    # measured each bar's fill, and the HUD uses that number
                    # instead of reading the same pixels again and
                    # disagreeing with it.
                    enemies = [d for d in detections if d.cls == ENEMY]
                    hud = self.hud.read(
                        frame, world.player, width, height,
                        enemies=enemies or world.enemies, stage=stage_now,
                        # A bench has no stage machine: it says so explicitly.
                        assume_match=self.stage is None)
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

        with self._measure("decision"):
            self._track_enemies(world, clock_now)
            self._track_ball(world, clock_now)
            self._track_shots(world, clock_now)
            origin = None
            if (world.player_pos is not None and world.width > 0
                    and world.height > 0):
                origin = (world.player_pos[0] / world.width,
                          world.player_pos[1] / world.height)
            self.dodge_report.observe_threats(
                self.actions["predicted_shots"]
                or self.actions["incoming_shots"] or [],
                clock_now, origin, width=world.width, height=world.height,
                reaction_ms=self._projectile_tracker.config.reaction_ms,
                wall_now=started)
            self.api.set_world(world)
            self.api.game_time = clock_now
            movement = self.playstyle.run(self.api.globals())
            self.last_movement = movement
            self.api.last_movement = movement
            # The playstyle's command is only a request. The humanizer may
            # hold, replace or delay it, so `executed` is observed after the
            # device has accepted the final command; `requested` keeps the
            # earlier intent.
            self.dodge_report.observe_request(movement, clock_now)

        with self._measure("command"):
            if self.reaction:
                movement = self.reaction.push(movement, clock_now * 1000.0)
            if self.tremor:
                movement = self.tremor.apply(movement)

            if self.device is not None:
                # adb dies mid-match: a dropped pipe must not take the loop
                # with it.
                try:
                    self.device.move(self.origin, movement)
                    self.last_aim = None
                    for action in self.queue.flush():
                        self._dispatch(action)
                except Exception as error:
                    self.stats.device_errors += 1
                    self.stats.last_device_error = (str(error)
                                                    or type(error).__name__)
                    self.queue.flush()  # never replay stale taps later
                else:
                    self.dodge_report.observe_movement(movement, clock_now)
            else:
                # A super is an action too, but it is not an aimed shot:
                # clearing first keeps the last attack's point from being
                # reused for it.
                self.last_aim = None
                for action in self.queue.flush():
                    self.stats.actions += 1
                    if action.kind == "super":
                        self.stats.supers += 1
                    elif action.kind == "attack":
                        self.last_aim = self._attack_point(action)
                self.dodge_report.observe_movement(movement, clock_now)

        # HP is read at the top of the frame, but the decision and the
        # joystick command belong to this frame: record a drop after both so
        # the event can say which decision it landed on, not only that a bar
        # fell before the brain answered.
        self.dodge_report.observe_hp(world.player_hp, clock_now)

        if self.logger is not None:
            current = getattr(self.stage, "stage", None)
            self.logger.frame(world, movement, self.mode,
                              extra={"stage": getattr(current, "value", None)})

        self.stats.record(time.perf_counter() - started)
        self.stats.exceptions = self.playstyle.exceptions
        self.stats.last_error = self.playstyle.last_error
        return movement

    def _arm_auto(self) -> None:
        """Wait for the next match's frame before choosing its mode."""
        self.mode = "auto"
        self._auto_since = None
        self._awaiting_match = False

    def _remember_absence(self, player_present: bool, now: float,
                          time_left: float | None = None) -> None:
        """After a real result, the next match must resolve auto again.

        A respawn is 7 s at most, and the match clock keeps running during
        it. A result either hides the clock or freezes it for two seconds.
        The first match frame then rearms auto; rearming at three frames
        treated every death as a new match and lost Brawl Ball and Gem Grab.
        """
        if player_present:
            self._match_open = True
        elif time_left is None:
            # A menu with no clock ends the window; a respawn keeps it open.
            self._match_open = False
        if not self._auto_mode:
            return
        if player_present:
            if self._awaiting_match:
                self._arm_auto()
            self._absent_since = None
            self._last_clock = None
            self._clock_seen_at = None
            return
        if self._absent_since is None:
            self._absent_since = now
        if time_left is None:
            # A result screen has no clock, and neither has a lobby.
            self._awaiting_match = True
            self._last_clock = None
            self._clock_seen_at = None
            return
        if (self._last_clock is None
                or abs(time_left - self._last_clock) > 1e-3):
            # A respawn clock keeps counting: this is still the same match.
            self._last_clock = time_left
            self._clock_seen_at = now
            return
        # A frozen clock for two seconds is a result that still draws it.
        if (self._clock_seen_at is not None
                and now - self._clock_seen_at >= 2.0):
            self._awaiting_match = True
            self._match_open = False
        elif now - self._absent_since >= 8.0:
            self._awaiting_match = True
            self._match_open = False

    def _resolve_auto(self, scene, player_present: bool, now: float) -> None:
        """Fix auto from a match frame, after a short grace otherwise.

        A menu frame has no player and must not start the clock: a run that
        started in the lobby would spend the grace before the match began.
        """
        if not self._auto_mode or self.mode != "auto" or not player_present:
            return
        from .live import auto_mode

        found = auto_mode(scene)
        if found != "bounty":
            self.set_mode(found)
        elif self._auto_since is None:
            self._auto_since = now
        elif now - self._auto_since >= 2.0:
            self.set_mode("bounty")

    def set_mode(self, mode: str) -> None:
        """Fix the mode of this match, for auto and for a caller that knows.

        The playstyle's mode layer is per frame, so changing it here is what
        lets a session that started in the lobby play the mode it found.
        """
        self.mode = mode
        self.api.set_mode(mode)

    def _track_enemies(self, world, now: float) -> None:
        """A short history per enemy, so a shot can lead the one it is aimed at.

        `enemy_history` stays as the nearer enemy's history for playstyles
        written against it; `enemy_tracks` carries the enemies seen this
        frame, which is what makes leading the focused target possible, and
        `enemy_memory` the bodies lost within `TRACK_MEMORY`, which no
        aim rule reads: leading a body that is behind a bush aims at empty
        ground.
        """
        self._tracks, seen = track_enemies(self._tracks, world, now)
        self.actions["enemy_tracks"] = seen
        live = {id(track) for track in seen}
        self.actions["enemy_memory"] = [(tr[0], list(tr[1]))
                                       for tr in self._tracks
                                       if id(tr) not in live]
        nearest = None
        if seen and world.player_pos is not None:
            px, py = world.player_pos
            nearest = min(seen, key=lambda tr: (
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
        width, height = max(1, world.width), max(1, world.height)
        points = []
        for rect in world.shots:
            cx, cy = rect.center
            radius = max(rect.width, rect.height) * 0.5 / min(width, height)
            points.append({"x": cx / width, "y": cy / height,
                           "radius": radius})
        walls = [(rect.x1 / width, rect.y1 / height,
                  rect.x2 / width, rect.y2 / height)
                 for rect in world.walls]
        tracks = self._projectile_tracker.update(points, now, walls=walls)
        # The tracker keeps a shell through a short dropout, but the brain's
        # current-shell list is still this frame's detections: a missing body
        # must not keep being treated as a live projectile. Predictions are
        # where the retained track is useful.
        self._shots = [track.as_dict(width, height) for track in tracks
                       if track.last_seen == now]
        self.actions["predicted_shots"] = [
            item.as_dict(width, height)
            for item in self._projectile_tracker.predict(
                now, walls=walls, fresh=True)]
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
            self._device_ability(self.buttons["gadget"])
        elif action.kind == "super":
            # Supers are aimed too. Dropping the point here fired every one
            # of them in the walk direction, however the brain had aimed it.
            self._device_ability(self.buttons["super"],
                                 angle=self._aim_angle(action))
        elif action.kind == "hypercharge":
            self._device_tap(self.buttons["hypercharge"])

    def _device_tap(self, point) -> None:
        """Send a tap as frame fractions when the device speaks that contract.

        The live `InputPolicy` does, and it converts back to the captured
        pixels before classifying the button. A shadow device and the test
        fakes keep the pixel API.
        """
        world = self.api.world
        normalized = getattr(self.device, "tap_normalized", None)
        if normalized is not None and world.width and world.height:
            normalized(point[0] / world.width, point[1] / world.height)
            return
        self.device.tap(*point)

    def _device_ability(self, center, angle=None) -> None:
        world = self.api.world
        normalized = getattr(self.device, "ability_normalized", None)
        if normalized is not None and world.width and world.height:
            normalized((center[0] / world.width, center[1] / world.height),
                       angle=angle)
            return
        self.device.ability(center, angle=angle)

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
            self._device_tap(button)
            return
        self._device_ability(button, angle=angle)

    def run(self, frames: int | None = None, fps: float = 60.0) -> LoopStats:
        period = 1.0 / fps
        count = 0
        while frames is None or count < frames:
            self.step()
            count += 1
            time.sleep(period)
        return self.stats


TRACK_GAP = 220.0        # px between frames: that is not a walk, it is a new enemy
TRACK_MEMORY = 2.0       # s a lost body is still remembered: it stepped behind cover


def track_enemies(tracks, world, now: float):
    """Update per-enemy position histories; return (tracks, published).

    Identity is position, as in the HUD reader: NMS reorders detections, so
    an index would hand one enemy's velocity to another. A track that is not
    matched this frame is kept at its last position for `TRACK_MEMORY`
    seconds (the body stepped behind a bush; the threat did not end), and
    after that it is dropped. A new detection starts its own history.
    """
    if not world.enemies:
        kept = [tr for tr in tracks if now - tr[2] <= TRACK_MEMORY]
        return kept, []
    centres = [enemy.center for enemy in world.enemies[:4]]
    matches, _unmatched = pair([(tr[0][0], tr[0][1]) for tr in tracks], centres)
    held = {ni: oi for oi, ni in matches}
    matched = set(held.values())
    kept = [tr for oi, tr in enumerate(tracks)
            if oi not in matched and now - tr[2] <= TRACK_MEMORY]
    seen = []
    for ni, center in enumerate(centres):
        track = tracks[held[ni]] if ni in held else [center, [], now]
        history = track[1]
        if history and math.hypot(center[0] - history[-1][1][0],
                                  center[1] - history[-1][1][1]) > TRACK_GAP:
            history.clear()      # respawn, not a step
        history.append((now, center))
        if len(history) > 6:
            history.pop(0)
        track[0] = center
        track[2] = now
        seen.append(track)
    return seen + kept, [(tr[0], list(tr[1])) for tr in seen]


def frame_size(frame, default=(1280, 720)):
    shape = getattr(frame, "shape", None)
    if shape and len(shape) >= 2:
        return int(shape[1]), int(shape[0])
    if isinstance(frame, (list, tuple)) and frame and isinstance(frame[0], (list, tuple)):
        return len(frame[0]), len(frame)
    return default
