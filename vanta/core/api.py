"""The playstyle API.

Same names, same units and same quirks as the paid client, so an existing
`.pyla` runs unchanged. On top of that it exposes what that client never does:
health, ammo and the ball's velocity.
"""
from __future__ import annotations

import math
import random
import time

from .dodge import dodge_from_config
from .geometry import Rect, line_of_sight
from .maps import CARRY_TILES, hold_point, lane_name, lane_of, playbook, retreat_anchor
from .modes import DEFAULT_MODE, ObjectiveTracker
from .modes import get as get_mode
from .nav import _blocked_grid, astar, path_length_tiles
from .nav import is_path_blocked as _blocked_nav
from .projectiles import load_config, shells_now
from .threats import dodge, escape_area
from .tracking import nearest
from .world import World

MAX_JOY = 75.0
_COMBAT_CONFIG = None


def combat_config():
    """The [combat] table, read once per process, not once per frame."""
    global _COMBAT_CONFIG
    if _COMBAT_CONFIG is None:
        from .combat import load_combat_config
        _COMBAT_CONFIG = load_combat_config()
    return _COMBAT_CONFIG
# The pixel size of one tile in the config files, not in the captured frame.
CONFIG_TILE = 60.0
# Reference height (720p): one tile is 36 px. A normal brawler moves 2.4
# tiles/s, and a projectile's `speed` stat is stat / 300 tiles/s. The old
# values (800 / 2853 px/s) made every lead a few pixels: the shot arrived
# where the enemy had already left.
REFERENCE_TILE = 36.0
ENEMY_SPEED = 2.4 * REFERENCE_TILE
PROJECTILE_SPEED = 13.3 * REFERENCE_TILE      # a 4000-stat shot
SUPER_PROJECTILE_SPEED = 13.3 * REFERENCE_TILE


def entity_pos(entity) -> tuple[float, float]:
    if isinstance(entity, Rect):
        return entity.center
    if hasattr(entity, "center"):
        return entity.center
    return ((entity[0] + entity[2]) * 0.5, (entity[1] + entity[3]) * 0.5)


def _intercept(origin, target, target_vel, proj_speed, max_t: float = 2.0):
    """Time and point where a projectile launched at `origin` meets a target
    moving at constant velocity. Falls back to the current position."""
    rx = target[0] - origin[0]
    ry = target[1] - origin[1]
    vx, vy = target_vel[0], target_vel[1]
    a = vx * vx + vy * vy - proj_speed * proj_speed
    b = 2.0 * (rx * vx + ry * vy)
    c = rx * rx + ry * ry
    best = None
    if abs(a) < 1e-6:
        if abs(b) > 1e-9:
            t = -c / b
            if t > 0:
                best = t
    else:
        disc = b * b - 4 * a * c
        if disc >= 0:
            root = math.sqrt(disc)
            for t in ((-b - root) / (2 * a), (-b + root) / (2 * a)):
                if t > 0 and (best is None or t < best):
                    best = t
    if best is None or best > max_t:
        return target
    return (target[0] + vx * best, target[1] + vy * best)


class PlaystyleAPI:
    def __init__(self, world: World, brawlers_info: dict, actions: dict,
                 balls: list | None = None, options: dict | None = None,
                 mode: str = DEFAULT_MODE):
        self.world = world
        self.mode = get_mode(mode)
        self.objective = ObjectiveTracker(self.mode)
        self.objective_point, self.objective_urgency = self.objective.target(world, actions)
        self.info = brawlers_info or {}
        self.actions = actions or {}
        self.ball_history: list[tuple[float, tuple[float, float]]] = list(balls or [])
        self.options = options or {}
        # A runner that already loaded the TOML can hand the same object in;
        # otherwise this API is usable on its own in a sandbox or a test.
        self.projectile_config = (self.actions.get("projectile_config")
                                  or load_config())
        # The loop hands in its session reporter. A sandbox or a unit test
        # that builds the API directly has no report, and the decision is
        # exactly the same as before.
        self.dodge_reporter = self.actions.get("dodge_reporter")
        self.persistent: dict = {"time_since_holding_attack": None}
        self.last_movement = (0.0, 0.0)
        # The combat answer the playstyle saw on the last frame: the Debug
        # page reads it back instead of asking the policy a second time.
        self.last_view: dict | None = None
        self.time_left: float | None = None   # filled by the HUD reader
        # The game clock, set by `Bot.step`; None means the wall clock. A
        # bench plays the same seed on every machine only if playstyle timers
        # use this, not `time.time()` inside the file.
        self.game_time: float | None = None
        # The units this file was written against. Pyla 1.1 answers ranges and
        # target distances in ground tiles; 0.9.10 and 1.0 answered in pixels.
        # A file declares it in its JSON header (`"pyla": "1.0"`); without a
        # declaration it is 1.1, which is what the bundled playstyles are.
        self.pyla_version = "1.1"
        self._nav_grid = None
        self._nav_field = None
        self._path_cache: dict = {}
        # The map is static for a match: converting 128 walls and its bushes
        # to lists every frame allocated millions of objects a session.
        self._walls_key = None
        self._walls_api: list = []
        self._bushes_key = None
        self._bushes_api: list = []

    def set_mode(self, mode: str) -> None:
        """Swap the mode layer without losing this session's memory.

        `persistent`, the ball history and the timers stay; only the win
        condition and its weights change. That is what a match that started
        in the lobby needs once the frame shows the real mode.
        """
        self.mode = get_mode(mode)
        self.objective = ObjectiveTracker(self.mode)
        self.objective_point, self.objective_urgency = self.objective.target(
            self.world, self.actions)

    # ---------- per frame ----------
    def set_world(self, world: World) -> "PlaystyleAPI":
        """Swap the frame, keep the memory.

        The API owns `persistent_data`, the ball history and the objective, so
        reconstructing it every frame resets every cooldown and timer the
        playstyle relies on. That was a silent amnesia bug: the bot re-decided
        from zero sixty times a second.
        """
        self.world = world
        self.objective_point, self.objective_urgency = self.objective.target(world, self.actions)
        return self

    # ---------- helpers ----------
    def _name(self) -> str:
        return self._key(str(self.actions.get("brawler") or ""))

    @staticmethod
    def _key(name: str) -> str:
        """A brawler name in the game's own spelling: `el_primo`, `Mr. P`
        and `8-Bit` are `elprimo`, `mrp` and `8bit`, the keys Pyla ships."""
        return (str(name or "").lower().replace("_", "").replace(" ", "")
                .replace("-", "").replace(".", ""))

    @property
    def legacy(self) -> bool:
        """True for a Pyla file that still measures in pixels."""
        version = str(self.pyla_version or "1.1")
        return version.startswith("0.") or version.startswith("1.0")

    def _projectile(self, brawler: str, kind: str = "attack") -> float:
        """Projectile speed in px/s at the captured frame's height.

        brawlers_info may carry `attack_projectile_speed` as the game's stat
        (3500-4000) or already in 720p pixels (the short Bull default). The
        stat is stat / 300 tiles/s, then scaled to the capture. A 4000 stat
        is 480 px/s at 720p and 720 at 1080p; a lead solved with the raw
        4000 or the 720p number arrives a third of the body short.
        """
        info = self.info.get(self._key(brawler)) or {}
        value = info.get("%s_projectile_speed" % kind)
        scale = self.world.scale
        if value is None:
            default = PROJECTILE_SPEED if kind == "attack" else SUPER_PROJECTILE_SPEED
            return float(default) * scale
        value = float(value)
        # The roster stores the game's stat (3500-4000), where a projectile
        # travels stat / 300 tiles/s; the short Bull default is already px/s
        # at 720p. Normalise the stat here, then scale it to the capture:
        # 4000 is 480 px/s at 720p and 720 at 1080p, not 4000/6000.
        if value > 1200.0:
            value = value / 300.0 * REFERENCE_TILE
        return value * scale

    def _range(self, brawler: str) -> list[float]:
        """[safe, attack, super] in TILES.

        brawlers_info.json is authored in pixels for the reference layout,
        where one tile is 60 px (Bull: 341 px -> 5.68 tiles). Dividing by the
        captured tile size instead would make every brawler look different at
        a different resolution.
        """
        info = self.info.get(self._key(brawler)) or {}

        if self.legacy:
            return [float(info.get("safe_range", 210.0)),
                    float(info.get("attack_range", 341.0)),
                    float(info.get("super_range", 704.0))]

        def to_tiles(key, default):
            value = info.get(key)
            return float(value) / CONFIG_TILE if value is not None else default

        return [to_tiles("safe_range", 3.5), to_tiles("attack_range", 5.68),
                to_tiles("super_range", 11.73)]

    def _closest(self, boxes, origin, tiles_limit=None, to_tiles=True):
        best, best_d = None, None
        for box in boxes or []:
            p = entity_pos(box)
            raw = math.hypot(p[0] - origin[0], p[1] - origin[1])
            d = self.world.to_tiles(raw) if to_tiles else raw
            if best_d is None or d < best_d:
                best, best_d = p, d
        if best is None:
            return None, None
        if tiles_limit is not None and best_d > tiles_limit:
            return None, None
        return best, best_d

    # ---------- map, gas and cubes ----------
    def _map_center(self):
        field_ = getattr(self.world, "field", None)
        center = getattr(field_, "center", None)
        if center is not None:
            if hasattr(field_, "open_point"):
                return field_.open_point(center)
            return (float(center[0]), float(center[1]))
        return (self.world.width * 0.5, self.world.height * 0.5)

    def _gas_info(self, point) -> dict:
        """Which way the gas is, from one point, in ground tiles.

        `in_gas` is the only answer a playstyle can trust: the four sides
        are the empty gap to the nearest gas front, and `0` when that side is
        open. Pyla's own files treat any truthy side as gas, so `inf` made
        every open map look like it was closing in from all four sides.
        """
        info = {"in_gas": False, "up": math.inf, "down": math.inf,
                "left": math.inf, "right": math.inf}
        if point is not None:
            px, py = float(point[0]), float(point[1])
            for box in getattr(self.world, "gas", None) or []:
                if box.contains((px, py)):
                    info["in_gas"] = True
                if box.x1 <= px <= box.x2:
                    if box.y2 <= py:
                        info["up"] = min(info["up"], self.world.to_tiles(py - box.y2))
                    elif box.y1 >= py:
                        info["down"] = min(info["down"], self.world.to_tiles(box.y1 - py))
                if box.y1 <= py <= box.y2:
                    if box.x2 <= px:
                        info["left"] = min(info["left"], self.world.to_tiles(px - box.x2))
                    elif box.x1 >= px:
                        info["right"] = min(info["right"], self.world.to_tiles(box.x1 - px))
        # A side with no gas front is open: report 0, not the infinity used
        # to keep `min` from picking the zero as the nearest front.
        for side in ("up", "down", "left", "right"):
            if info[side] == math.inf:
                info[side] = 0.0
        return info

    def _escape_gas(self, margin_tiles: float = 2.0):
        """A step out of the gas, or None when the body is already clear."""
        me = self.world.player_pos
        if me is None or not self.world.gas:
            return None
        info = self._gas_info(me)
        # A zero side is open, not a gas front at the body: `min` used to
        # pick that zero and walk a safe body to the map centre.
        nearest = min((abs(info[side]) for side in ("up", "down", "left", "right")
                       if abs(info[side]) > 0.0), default=float("inf"))
        if not info["in_gas"] and nearest > margin_tiles:
            return None
        if info["in_gas"]:
            # Already inside the cloud: the only useful step is towards the
            # centre of the map, not away from a far front on one axis.
            cx, cy = self._map_center()
            dx, dy = cx - me[0], cy - me[1]
            mag = math.hypot(dx, dy) or 1.0
            return (dx / mag * MAX_JOY, dy / mag * MAX_JOY)
        # Away from the nearest gas front: a step towards the map's centre on
        # the axis the gas is on, never a straight dive through the cloud.
        x, y = 0.0, 0.0
        up, down = info["up"], info["down"]
        left, right = info["left"], info["right"]
        # A zero side is open, not a gas front at zero distance. Comparing it
        # as if it were gas made the body step along the open axis, and the
        # sign of the other axis could point into the cloud.
        if up > 0.0 and (down <= 0.0 or up < down):
            y = MAX_JOY
        elif down > 0.0:
            y = -MAX_JOY
        if right > 0.0 and (left <= 0.0 or right < left):
            x = -MAX_JOY
        elif left > 0.0:
            x = MAX_JOY
        if x == 0.0 and y == 0.0:
            cx, cy = self._map_center()
            dx, dy = cx - me[0], cy - me[1]
            mag = math.hypot(dx, dy) or 1.0
            x, y = dx / mag * MAX_JOY, dy / mag * MAX_JOY
        return (x, y)

    def _safe_cubes(self):
        cubes = []
        for box in getattr(self.world, "power_cubes", None) or []:
            cubes.append(box.center)
        return cubes

    def _dodge_vector(self, world, closing: bool = False):
        """Normalized dodge direction from the predicted shell tracks.

        This is the resolution-independent decision. `dodge_point` stays the
        old pixel helper for files that already call it.
        """
        if world.player_pos is None or world.width <= 0 or world.height <= 0:
            return None
        now = self.game_time if self.game_time is not None else time.time()
        # `Bot` fills the reporter into the shared actions after it has
        # built this API, so read the live dictionary rather than the value
        # copied at construction time.
        reporter = self.actions.get("dodge_reporter") or self.dodge_reporter
        if reporter is not None and reporter.cooling_down(now):
            reporter.record_decision(None, now, suppressed=True,
                                     wall_now=time.perf_counter())
            return None
        predicted = self.actions.get("predicted_shots")
        shots = predicted or self.actions.get("incoming_shots") or []
        config = self.projectile_config
        normalized = []
        for shot in shots:
            try:
                normalized.append({
                    "x": float(shot["x"]) / world.width,
                    "y": float(shot["y"]) / world.height,
                    "vx": float(shot["vx"]) / world.width,
                    "vy": float(shot["vy"]) / world.height,
                    "radius": float(shot.get("radius", 0.0)) / min(world.width, world.height),
                })
            except (KeyError, TypeError, ValueError):
                continue
        if predicted:
            # The live tracker also leads by predict_ms; the dodge does its
            # own projection, so undo the lead here exactly as the harness
            # does.  One helper, one point for both routes.
            normalized = shells_now(normalized, config.tracker.predict_ms)
        walls = [(rect.x1 / world.width, rect.y1 / world.height,
                  rect.x2 / world.width, rect.y2 / world.height)
                 for rect in world.walls]
        origin = (world.player_pos[0] / world.width,
                  world.player_pos[1] / world.height)
        # The dodge keeps the chosen target in front of the body: between two
        # safe steps, the one closest to the target wins.  The combat view
        # owns the choice, so the live dodge and the emitted target agree.
        view = self._combat_view(world)
        preferred = None
        if view["best"] is not None:
            preferred = (view["best"]["x"] - origin[0],
                         view["best"]["y"] - origin[1])
        if closing and normalized:
            # A short-range body steps through the shell instead of backing
            # away from it. The safe search still vetoes any direction on a
            # line; this only breaks ties in favour of closing distance.
            nearest = min(normalized, key=lambda item: math.hypot(
                item["x"] - origin[0], item["y"] - origin[1]))
            preferred = (nearest["x"] - origin[0], nearest["y"] - origin[1])
        direction = dodge_from_config(
            origin, normalized, walls, config=config.dodge,
            reaction_ms=config.tracker.reaction_ms, preferred=preferred)
        if reporter is not None:
            reporter.record_decision(direction, now, wall_now=time.perf_counter())
        return direction

    def _combat_view(self, world) -> dict:
        """Best target and super answer for this frame, in frame fractions."""
        from .combat import SuperDecision, rank_targets, super_shot

        if world.player_pos is None or world.width <= 0 or world.height <= 0:
            return {"best": None, "super": {"fire": False, "aim": None,
                                             "chance": 0.0,
                                             "reason": "no origin"}}
        origin = (world.player_pos[0] / world.width,
                  world.player_pos[1] / world.height)
        health = list(getattr(world, "enemy_hp", []) or [])
        enemies = []
        for index, box in enumerate(world.enemies):
            row = {"x": box.center[0] / world.width,
                   "y": box.center[1] / world.height}
            if index < len(health):
                row["hp"] = health[index]
            enemies.append(row)
        shots = []
        for shot in self.actions.get("predicted_shots") or []:
            try:
                shots.append({
                    "x": float(shot["x"]) / world.width,
                    "y": float(shot["y"]) / world.height,
                    "vx": float(shot["vx"]) / world.width,
                    "vy": float(shot["vy"]) / world.height,
                    "radius": (float(shot.get("radius", 0.0))
                               / min(world.width, world.height)),
                })
            except (KeyError, TypeError, ValueError):
                continue
        walls = [(rect.x1 / world.width, rect.y1 / world.height,
                  rect.x2 / world.width, rect.y2 / world.height)
                 for rect in world.walls]
        config = combat_config()
        shots = shells_now(shots, self.projectile_config.tracker.predict_ms)
        ranked = rank_targets(origin, enemies, shots=shots, walls=walls,
                              config=config)
        # A body behind a wall is not a target: the playstyle must not aim at
        # it, and the super would only break the wall.  Keep the first visible
        # one from the ranked order.
        best = next((row for row in ranked if row.line_of_sight), None)
        ready = bool(self.actions.get("super_ready"))
        decision = (super_shot(origin, best, walls=walls, config=config)
                    if ready else SuperDecision(False, None, 0.0,
                                                "super not ready"))
        return {
            "best": None if best is None else {
                "x": round(best.x, 4), "y": round(best.y, 4),
                "hp": best.hp, "distance": round(best.distance, 4),
                "score": best.score, "in_range": best.in_range,
                "threat": best.threat,
            },
            "super": {
                "fire": bool(decision.fire),
                "aim": (None if decision.aim is None
                        else [round(decision.aim[0], 4),
                              round(decision.aim[1], 4)]),
                "chance": round(float(decision.chance), 3),
                "reason": decision.reason,
            },
        }

    # ---------- globals ----------
    def globals(self) -> dict:
        w = self.world
        name = self._name()
        player = w.player
        rng = random.Random()
        now = self.game_time if self.game_time is not None else time.time()
        view = self._combat_view(w)
        self.last_view = view

        def joystick_to(target):
            if target is None or w.player_pos is None:
                return (0.0, 0.0)
            dx = target[0] - w.player_pos[0]
            dy = target[1] - w.player_pos[1]
            mag = math.hypot(dx, dy)
            if mag < 1e-6:
                return (0.0, 0.0)
            return (dx / mag * MAX_JOY, dy / mag * MAX_JOY)

        def find_path(goal):
            """Waypoints in pixels around the walls, or None."""
            if goal is None or w.player_pos is None:
                return None
            # A map's blocked grid is static: rasterising it 60 times a
            # second made real-map playstyles crawl. The path is cached by
            # the start and goal tile, which is the resolution it has.
            field_ = getattr(w, "field", None)
            field_key = (getattr(field_, "id", None), len(w.walls))
            if self._nav_grid is None or self._nav_field != field_key:
                self._nav_grid = _blocked_grid(w)
                self._nav_field = field_key
                self._path_cache.clear()
            start = w.tile_of(w.player_pos)
            goal_cell = w.tile_of(goal)
            key = (start, goal_cell)
            path = self._path_cache.get(key)
            if path is None:
                path = astar(w, w.player_pos, goal, cache=self._nav_grid)
                if path is not None and len(self._path_cache) < 64:
                    self._path_cache[key] = path
            if not path:
                return None
            return [(x * w.tile_px + w.tile_px * 0.5, y * w.tile_px + w.tile_px * 0.5)
                    for x, y in path]

        def slide(move):
            """Rotate a move until it is not pointed into a wall.

            A waypoint can be visible while the straight line to it clips a
            corner; without this the bot grinds against the wall for seconds,
            which is exactly when a match is lost.
            """
            if w.player is None or not w.walls or not move:
                return move
            x, y = move
            if math.hypot(x, y) < 1e-6:
                return move
            for angle in (0.0, 0.45, -0.45, 0.9, -0.9, 1.57, -1.57, 2.2, -2.2):
                ca, sa = math.cos(angle), math.sin(angle)
                candidate = (x * ca - y * sa, x * sa + y * ca)
                if not _blocked_nav(w, w.player, candidate, w.walls, w.tile_px * 0.9):
                    return candidate
            return move

        def point_at_tiles(origin, dx, dy):
            """Pyla helper the playstyles call: a point N tiles from another."""
            if origin is None:
                return None
            return (origin[0] + dx * w.tile_px, origin[1] + dy * w.tile_px)

        def move_towards(target):
            """Walk around walls instead of into them: aim at the furthest
            waypoint that is still in a straight line."""
            if target is None or w.player_pos is None:
                return (0.0, 0.0)
            if line_of_sight(w.player_pos, target, w.walls, w.body_radius * 0.5):
                return slide(joystick_to(target))
            path = find_path(target)
            if not path:
                return slide(joystick_to(target))
            aim = path[-1]
            for point in path[1:]:
                if line_of_sight(w.player_pos, point, w.walls, w.body_radius * 0.5):
                    aim = point
                else:
                    break
            return slide(joystick_to(aim))

        def ball_point():
            return w.ball

        def find_gem():
            if not w.gems or w.player_pos is None:
                return None
            px, py = w.player_pos
            return min((g.center for g in w.gems),
                       key=lambda p: (p[0] - px) ** 2 + (p[1] - py) ** 2)

        def holds_ball():
            """True only when the ball is at our feet and nobody is closer.
            Returning a kick point without the ball makes a playstyle think it
            is carrying from across the map and stop chasing."""
            if w.ball is None or w.player_pos is None:
                return False
            mine = math.hypot(w.ball[0] - w.player_pos[0], w.ball[1] - w.player_pos[1])
            if w.to_tiles(mine) > CARRY_TILES:
                return False
            for other in list(w.enemies) + list(w.teammates):
                p = other.center
                if math.hypot(w.ball[0] - p[0], w.ball[1] - p[1]) < mine:
                    return False
            return True

        def kick_point():
            if not holds_ball():
                return None
            # Where to kick from here: at the enemy goal when it is known,
            # otherwise straight ahead at the ball's own line.
            goal = self._goal_point()
            if goal is None:
                return w.ball
            ux, uy, _ = _unit(goal[0] - w.player_pos[0], goal[1] - w.player_pos[1])
            return (w.player_pos[0] + ux * w.tile_px * 4.0,
                    w.player_pos[1] + uy * w.tile_px * 4.0)

        def ball_velocity():
            hist = self.actions.get("ball_history") or self.ball_history or []
            if len(hist) < 2:
                return (0.0, 0.0)
            (t0, p0), (t1, p1) = hist[0], hist[-1]
            dt = max(1e-3, t1 - t0)
            return ((p1[0] - p0[0]) / dt, (p1[1] - p0[1]) / dt)

        def enemy_movement(enemy_pos, player_pos=None, *_legacy):
            # The velocity of the enemy at `enemy_pos`, not of whoever is
            # closest: leading the wrong enemy aims at empty ground. The
            # paid client passes a third argument (the player's displacement
            # at the shot); the velocity comes from the tracks, so it is
            # accepted and not needed, which is what the shipped Showdown
            # playstyle calls and the two-argument form still answers.
            hist = None
            tracks = self.actions.get("enemy_tracks") or []
            if tracks and enemy_pos is not None:
                index = nearest(enemy_pos, [pos for pos, _hist in tracks])
                if index is not None:
                    hist = tracks[index][1]
            if hist is None:
                hist = self.actions.get("enemy_history") or []
            if len(hist) < 2:
                return (0.0, 0.0)
            (t0, p0), (t1, p1) = hist[0], hist[-1]
            dt = max(1e-3, t1 - t0)
            return ((p1[0] - p0[0]) / dt, (p1[1] - p0[1]) / dt)

        proj_attack = self._projectile(name, "attack")
        proj_super = self._projectile(name, "super")

        def predict_launch(origin, target, velocity, projectile_speed=None,
                           enemy_speed=None):
            """Where a shot launched now and aimed by travel time lands.

            `enemy_speed` is redundant: the target velocity is measured, not
            assumed. It stays in the signature because the paid client's
            playstyles pass it.
            """
            speed = float(projectile_speed or proj_attack)
            return origin, _intercept(origin, target, velocity, speed)

        def intercept(origin, target, velocity, proj_speed=None, enemy_speed=None):
            """The same intercept; `enemy_speed` stays accepted from old Pyla."""
            speed = float(proj_speed or proj_attack)
            return _intercept(origin, target, velocity, speed)

        def hittable(player_pos, enemy_pos, walls, skill="attack"):
            """The line of fire for a shot, with the projectile's radius.

            The old line used `w.body_radius * 0.35` (~12 px on a 68 px body),
            so every wall was inflated by the brawler's body and a visible
            enemy was discarded when a wall sliver sat a few pixels off the
            line.  A shot only needs its own projectile radius: Bull's is 0.
            A wall that crosses the line still blocks; one that grazes it
            does not.
            """
            info = self.info.get(self._key(self.actions.get("brawler") or "")) or {}
            shot = info.get("attack_projectile_radius")
            radius = float(shot) if shot is not None else 2.0
            return line_of_sight(player_pos, enemy_pos, walls or w.walls,
                                 max(0.0, radius))

        def closest_enemy(enemies, origin, walls, skill):
            return self._closest(enemies, origin, to_tiles=not self.legacy)

        def hittable_aim_point(player_pos, enemy_pos, walls, skill="attack"):
            if hittable(player_pos, enemy_pos, walls, skill):
                return enemy_pos
            return None

        def can_escape_auto_aim(enemy_pos, player_pos, walls):
            # An enemy behind cover cannot be hit by auto-aim.
            return not hittable(player_pos, enemy_pos, walls)

        def attack(touch_up=True, touch_down=True, x=None, y=None, relative=False):
            # x/y/relative are how a playstyle aims; older Pyla files only pass
            # the two touch flags, so the plain call stays byte-identical.
            if x is None and y is None:
                return self.actions["attack"](touch_up, touch_down)
            return self.actions["attack"](x=x, y=y, relative=relative)

        def constrain(pt):
            if pt is None:
                return None
            return (max(0.0, min(w.width, pt[0])), max(0.0, min(w.height, pt[1])))

        def in_goal(pos, _t=0.0):
            return self._in_goal(pos)

        def future_position(origin, dt, move, speed):
            """Where a body moving at `move` gets in `dt` seconds.

            `move` is joystick units (a full stick is MAX_JOY); `speed` is
            the brawler's own px/s. The 1.1 Showdown file leads its own
            shot with this, so returning its origin made every lead zero.
            """
            if origin is None or move is None or speed is None:
                return (0.0, 0.0)
            mag = math.hypot(move[0], move[1])
            if mag < 1e-9:
                return (0.0, 0.0)
            share = min(1.0, mag / MAX_JOY)
            step = float(speed) * max(0.0, float(dt)) * share
            return (origin[0] + move[0] / mag * step,
                    origin[1] + move[1] / mag * step)

        def map_position():
            field_ = getattr(w, "field", None)
            if field_ is not None:
                cols, rows = int(field_.cols), int(field_.rows)
                pos = w.player_pos
                col = row = None
                if pos is not None and field_.tile_px:
                    col = int((pos[0] - field_.origin[0]) // field_.tile_px)
                    row = int((pos[1] - field_.origin[1]) // field_.tile_px)
                return {"col": col, "row": row, "map_size": [cols, rows]}
            cols, rows = w.grid
            pos = w.player_pos
            if pos is None:
                return {"col": None, "row": None, "map_size": [cols, rows]}
            return {"col": int(pos[0] // w.tile_px),
                    "row": int(pos[1] // w.tile_px),
                    "map_size": [cols, rows]}

        def nearest_bush(pos):
            """The nearest bush centre and its distance in tiles, or (None, None)."""
            if pos is None or not w.bushes:
                return None, None
            # A bush may arrive as a Rect (a live detection) or as four
            # coordinates (a real map): both have a centre.
            centre = min((b.center if hasattr(b, "center") else
                          ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
                          for b in w.bushes),
                         key=lambda p: math.hypot(p[0] - pos[0], p[1] - pos[1]))
            return centre, w.to_tiles(math.hypot(centre[0] - pos[0],
                                                centre[1] - pos[1]))

        def poison_gas_info(point):
            return self._gas_info(point)

        def is_there_poison_gas(_player_data=None, area_from_player_checked=2.8):
            """Which sides of the body have gas within the checked distance."""
            pos = w.player_pos if _player_data is None else entity_pos(_player_data)
            info = self._gas_info(pos)
            sides = {}
            limit = max(0.0, float(area_from_player_checked))
            for side in ("up", "down", "left", "right"):
                gap = info[side]
                # `0` means this side is open, not that gas is touching
                # the body: reading it as gas made every open map a cloud.
                sides[side] = 1 if 0.0 < gap <= limit else 0
            if info["in_gas"]:
                for side in sides:
                    sides[side] = 1
            return sides

        def escape_poison_gas(gas_margin_tiles=2.0):
            return self._escape_gas(gas_margin_tiles)

        def find_power_cubes():
            return self._safe_cubes()

        def power_cube_to_collect(enemy_data=None, teammate_data=None,
                                  safe_range=None):
            """The nearest cube that is not gas and not under an enemy.

            `teammate_data` and `safe_range` are accepted because a Pyla
            file passes them; the choice uses the enemies and the gas front.
            """
            cubes = self._safe_cubes()
            me = w.player_pos
            if not cubes or me is None:
                return None
            enemies = [entity_pos(e) for e in (enemy_data or w.enemies)]
            danger = 2.2 * w.tile_px
            best, best_gap = None, None
            for cube in cubes:
                if self._gas_info(cube)["in_gas"]:
                    continue
                if any(math.hypot(cube[0] - e[0], cube[1] - e[1]) < danger
                       for e in enemies):
                    continue
                gap = math.hypot(cube[0] - me[0], cube[1] - me[1])
                if best_gap is None or gap < best_gap:
                    best, best_gap = cube, gap
            return best

        def find_closest_enemy_spawnable(spawnables, origin, walls=None, _skill=None):
            return self._closest(spawnables, origin, to_tiles=not self.legacy)

        def is_enemy_spawnable(box):
            if box is None:
                return False
            point = entity_pos(box)
            return any(rect.inflated(2.0).contains(point)
                       for rect in (getattr(w, "enemy_spawnables", None) or []))

        def entity_points():
            points = {}
            for key in ("power_cube", "cube"):
                points[key] = [{"x": cube[0], "y": cube[1]}
                               for cube in self._safe_cubes()]
            points["spawnable"] = [{"x": box.center[0], "y": box.center[1]}
                                   for box in w.spawnables]
            return points

        walls_key = (id(w.walls), len(w.walls))
        if walls_key != self._walls_key:
            self._walls_key = walls_key
            self._walls_api = [x.as_list() if hasattr(x, "as_list") else list(x)
                               for x in w.walls]
        bushes_key = (id(w.bushes), len(w.bushes))
        if bushes_key != self._bushes_key:
            self._bushes_key = bushes_key
            self._bushes_api = [b.as_list() if hasattr(b, "as_list") else list(b)
                                for b in w.bushes]

        api = {
            # --- state ---
            "player_data": player.as_list() if player else [0.0, 0.0, 0.0, 0.0],
            "enemy_data": [e.as_list() for e in w.enemies],
            "enemy_brawler_data": [e.as_list() for e in w.enemies],
            "enemy_spawnable_data": [x.as_list()
                                     for x in getattr(w, "enemy_spawnables", None) or []],
            "teammate_data": [m.as_list() for m in w.teammates],
            "teammate_spawnable_data": [x.as_list()
                                        for x in getattr(w, "teammate_spawnables", None) or []],
            "ignored_spawnable_data": [],
            "spawnables": [x.as_list() for x in w.spawnables],
            "brawler": name,
            "current_brawler": name,
            "brawlers_info": self.info,
            "brawler_info": self.info.get(name) or {},
            "PYLA_VERSION": self.pyla_version,
            "pyla_version": self.pyla_version,
            "walls": self._walls_api,
            "bushes": self._bushes_api,
            "persistent_data": self.persistent,
            "AIMBOT": True,
            "release_hold": lambda: None,
            "is_gadget_ready": bool(self.actions.get("gadget_ready")),
            "is_super_ready": bool(self.actions.get("super_ready")),
            "is_hypercharge_ready": bool(self.actions.get("hypercharge_ready")),
            "TILE_SIZE": w.tile_px,
            "JOYSTICK_RADIUS": 100,
            "MAX_JOY": MAX_JOY,
            "ATTACK_PROJ_SPEED": proj_attack,
            "SUPER_PROJ_SPEED": proj_super,
            "width": w.width,
            "height": w.height,
            "width_ratio": w.width / 1280.0,
            "height_ratio": w.scale,
            "debug": bool(self.actions.get("debug")),
            "last_movement": self.last_movement,
            "last_movement_change_time": now,
            "seconds_to_hold_attack_after_reaching_max": 0.0,
            "options": self.options,
            "frame_received_at": now,
            "processing_time": 0.0,
            "time": time,
            "math": math,
            "random": random,
            "PI": math.pi,
            # --- mode layer: one brain, every game ---
            "mode": self.mode.id,
            "mode_name": self.mode.name,
            "mode_objective": self.mode.objective,
            "mode_weights": dict(self.mode.weights),
            "objective_point": self.objective_point,
            "objective_urgency": self.objective_urgency,
            "mode_enemy_goal": self.actions.get("enemy_goal_center"),
            # --- new: what the paid client hides ---
            "player_hp": w.player_hp,
            "ammo": w.ammo,
            "super_charge": w.super_charge,
            # Aligned with enemy_data. The paid client never shows enemy
            # health to a playstyle, so it had no way to finish a kill.
            "enemy_health": list(getattr(w, "enemy_hp", []) or []),
            # The engine's chosen target and its super answer.  A playstyle
            # can read them instead of guessing from the bar list.
            "best_target": view["best"],
            "super_shot": view["super"],
            "time_left": self.time_left,
            # --- shells in the air, and the enemy's firing rhythm ---
            # A shot is not a body: it is already committed to a line, and the
            # line is what a dodge has to beat. The cadence is learned in the
            # match from the shells that appear, so the brain knows when the
            # enemy is reloading without a stream of the game's internals.
            "incoming_shots": list(self.actions.get("incoming_shots") or []),
            "predicted_shots": list(self.actions.get("predicted_shots") or []),
            "seconds_since_enemy_shot": self.actions.get("seconds_since_enemy_shot"),
            "enemy_shot_interval": self.actions.get("enemy_shot_interval"),
            # Whose gun is still empty, as centres: a global rhythm cannot say
            # that in a two-on-one, where one reloading body says nothing about
            # the other.
            "reloading_enemies": list(self.actions.get("reloading_enemies") or []),
            "dodge_point": lambda closing=False: dodge(
                w.player_pos, self.actions.get("incoming_shots") or [],
                w.body_radius, w.tile_px, w.walls, close_in=bool(closing)),
            "dodge_vector": lambda closing=False: self._dodge_vector(w, bool(closing)),
            "super_areas": [a.center for a in w.areas],
            "pets": [p.center for p in w.pets],
            "escape_area": lambda: escape_area(w.player_pos, w.areas, w.tile_px),
            # --- the map, read like a player reads it ---
            "lane": (lane_name(lane_of(w.player_pos[0], w.width))
                     if w.player_pos else "center"),
            "lane_index": (lane_of(w.player_pos[0], w.width)
                           if w.player_pos else 1),
            "lanes": ["left", "center", "right"],
            # A ball you push is not ground to hold: in those modes a hold
            # point three tiles short of the ball walks the carrier back into
            # its own ball (Brawl Ball, Basket Brawl, Volley Brawl, Hold the
            # Trophy all have this shape), so the engine offers no hold at all.
            "hold_point": (None if self.mode.objective in ("ball", "score")
                           else hold_point(self.objective_point, w.player_pos, w.tile_px)),
            "retreat_point": retreat_anchor(w.player_pos, self.objective_point, w.tile_px),
            "playbook": playbook(self.mode.id),
            # --- map, from the frame's field ---
            "map_position": map_position,
            "map_center_point": self._map_center,
            "nearest_bush": nearest_bush,
            "teammate_indicator_point": (w.teammates[0].center
                                          if w.teammates else None),
            "future_position": future_position,
            # --- Showdown, which the trio brain reads every frame ---
            "poison_gas_info": poison_gas_info,
            "is_there_poison_gas": is_there_poison_gas,
            "escape_poison_gas": escape_poison_gas,
            "find_power_cubes": find_power_cubes,
            "power_cube_to_collect": power_cube_to_collect,
            "entity_points": entity_points,
            # --- functions ---
            "get_entity_pos": entity_pos,
            "get_actual_player_box": lambda box: Rect.from_list(box).inflated(w.body_radius).as_list(),
            "get_distance": lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]),
            "get_brawler_range": self._range,
            "is_there_enemy": lambda enemies: bool(enemies),
            "is_there_enemy_spawnable": lambda data: bool(data),
            "is_enemy_spawnable": is_enemy_spawnable,
            "find_closest_enemy_spawnable": find_closest_enemy_spawnable,
            "attack": attack,
            "use_super": lambda x=None, y=None, relative=False: self.actions["super"](x, y, relative),
            "use_gadget": lambda x=None, y=None, relative=False: self.actions["gadget"](x, y, relative),
            "use_hypercharge": lambda: self.actions["hypercharge"](),
            "get_random_movement": lambda: (rng.uniform(-MAX_JOY, MAX_JOY), rng.uniform(-MAX_JOY, MAX_JOY)),
            "rotate_movement": lambda move, angle: _rotate(move, angle),
            "find_closest_enemy": closest_enemy,
            "find_closest_teammate": lambda mates, origin, walls: self._closest(
                mates, origin, to_tiles=not self.legacy),
            "is_path_blocked": lambda box, direction, walls, distance=None: _blocked_nav(w, box, direction, walls, distance),
            "is_enemy_hittable": hittable,
            "move_towards": move_towards,
            "find_path": find_path,
            "tiles_between": lambda a, b: w.to_tiles(math.hypot(a[0] - b[0], a[1] - b[1])),
            "walk_tiles": lambda target: path_length_tiles(w, w.player_pos, target) if w.player_pos else None,
            "find_ball": ball_point,
            "ball_history": self.actions.get("ball_history") or [],
            "ball_velocity": ball_velocity(),
            "gems": [g.center for g in w.gems],
            "find_gem": find_gem,
            "point_at_tiles": point_at_tiles,
            "ball_kick_point": kick_point,
            "is_in_brawlball_goal": in_goal,
            "is_in_bush": lambda pos: w.is_in_bush(pos),
            "screen_to_joystick": lambda pos: joystick_to(pos),
            "compute_enemy_movement": enemy_movement,
            "predict_attack_launch": predict_launch,
            "calculate_intercept_point": intercept,
            "constrain_enemy_prediction": constrain,
            "get_hittable_aim_point": hittable_aim_point,
            "can_escape_auto_aim": can_escape_auto_aim,
            "must_brawler_hold_attack": lambda name_, info_=None: (
                float(((info_ or self.info).get(self._key(name_)) or {})
                      .get("hold_attack", 0) or 0.0) > 0.0),
            "time_now": lambda: now,
            "random_int": lambda a, b: rng.randint(int(a), int(b)),
        }
        return api

    def _goal_point(self):
        """Enemy goal mouth, from the configured goal boxes."""
        goal = self.actions.get("enemy_goal")
        if goal:
            return ((goal[0] + goal[2]) * 0.5, (goal[1] + goal[3]) * 0.5)
        return None

    def _in_goal(self, pos):
        for key in ("enemy_goal", "own_goal"):
            box = self.actions.get(key)
            if box and Rect.from_list(box).contains(pos):
                return "enemy" if key == "enemy_goal" else "player"
        return False


def _unit(dx, dy):
    mag = math.hypot(dx, dy)
    if mag < 1e-9:
        return 0.0, 0.0, 0.0
    return dx / mag, dy / mag, mag


def _rotate(move, angle):
    if isinstance(move, str):
        table = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
        x, y = table.get(move.lower(), (0, 0))
    else:
        x, y = move[0], move[1]
    ca, sa = math.cos(angle), math.sin(angle)
    return (x * ca - y * sa, x * sa + y * ca)
