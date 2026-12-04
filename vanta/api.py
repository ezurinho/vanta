"""The playstyle API.

Same names, same units and same quirks as the paid client, so an existing
`.pyla` runs unchanged. On top of that it exposes what that client never does:
health, ammo and the ball's velocity.
"""
from __future__ import annotations

import math
import random
import time

from .geometry import Rect, line_of_sight
from .maps import CARRY_TILES, hold_point, lane_name, lane_of, playbook, retreat_anchor
from .modes import DEFAULT_MODE, ObjectiveTracker
from .modes import get as get_mode
from .nav import astar, path_length_tiles
from .nav import is_path_blocked as _blocked_nav
from .threats import dodge, escape_area
from .tracking import nearest
from .world import World

MAX_JOY = 75.0
# The pixel size of one tile in the config files, not in the captured frame.
CONFIG_TILE = 60.0
# Reference height (720p): one tile is 36 px. A normal brawler moves 2.4
# tiles/s, and a projectile's `speed` stat is stat / 300 tiles/s. The old
# values (800 / 2853 px/s) made every lead a few pixels: the shot arrived
# where the enemy had already left.
REFERENCE_TILE = 36.0
PLAYER_SPEED = 2.4 * REFERENCE_TILE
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
        self.persistent: dict = {"time_since_holding_attack": None}
        self.last_movement = (0.0, 0.0)
        self.time_left: float | None = None   # filled by the HUD reader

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
        return str(self.actions.get("brawler") or "").lower()

    def _projectile(self, brawler: str, kind: str = "attack") -> float:
        """Projectile speed in px/s at the reference height.

        brawlers_info may carry `attack_projectile_speed` in the same pixels
        as `attack_range`; without it, a 4000-stat shot (13.3 tiles/s) is the
        default. A per-brawler value is what makes the lead correct instead
        of merely present.
        """
        info = self.info.get(str(brawler).lower()) or {}
        value = info.get("%s_projectile_speed" % kind)
        if value is None:
            return PROJECTILE_SPEED if kind == "attack" else SUPER_PROJECTILE_SPEED
        return float(value)

    def _range(self, brawler: str) -> list[float]:
        """[safe, attack, super] in TILES.

        brawlers_info.json is authored in pixels for the reference layout,
        where one tile is 60 px (Bull: 341 px -> 5.68 tiles). Dividing by the
        captured tile size instead would make every brawler look different at
        a different resolution.
        """
        info = self.info.get(str(brawler).lower()) or {}

        def to_tiles(key, default):
            value = info.get(key)
            return float(value) / CONFIG_TILE if value is not None else default

        return [to_tiles("safe_range", 3.5), to_tiles("attack_range", 5.68),
                to_tiles("super_range", 11.73)]

    def _closest(self, boxes, origin, tiles_limit=None):
        best, best_d = None, None
        for box in boxes or []:
            p = entity_pos(box)
            d = self.world.to_tiles(math.hypot(p[0] - origin[0], p[1] - origin[1]))
            if best_d is None or d < best_d:
                best, best_d = p, d
        if best is None:
            return None, None
        if tiles_limit is not None and best_d > tiles_limit:
            return None, None
        return best, best_d

    # ---------- globals ----------
    def globals(self) -> dict:
        w = self.world
        name = self._name()
        player = w.player
        rng = random.Random()
        now = time.time()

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
            path = astar(w, w.player_pos, goal)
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
            speed = float(proj_speed or proj_attack)
            return _intercept(origin, target, velocity, speed)

        def hittable(player_pos, enemy_pos, walls, skill="attack"):
            return line_of_sight(player_pos, enemy_pos, walls or w.walls, w.body_radius * 0.35)

        def closest_enemy(enemies, origin, walls, skill):
            return self._closest(enemies, origin)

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

        api = {
            # --- state ---
            "player_data": player.as_list() if player else [0.0, 0.0, 0.0, 0.0],
            "enemy_data": [e.as_list() for e in w.enemies],
            "enemy_brawler_data": [e.as_list() for e in w.enemies],
            "enemy_spawnable_data": [],
            "teammate_data": [m.as_list() for m in w.teammates],
            "teammate_spawnable_data": [],
            "ignored_spawnable_data": [],
            "brawler": name,
            "current_brawler": name,
            "brawlers_info": self.info,
            "walls": [x.as_list() for x in w.walls],
            "bushes": [b.as_list() for b in w.bushes],
            "persistent_data": self.persistent,
            "AIMBOT": True,
            "release_hold": lambda: None,
            "is_gadget_ready": bool(self.actions.get("gadget_ready")),
            "is_super_ready": bool(self.actions.get("super_ready")),
            "is_hypercharge_ready": bool(self.actions.get("hypercharge_ready")),
            "TILE_SIZE": w.tile_px,
            "JOYSTICK_RADIUS": 100,
            "MAX_JOY": MAX_JOY,
            "PLAYER_SPEED": PLAYER_SPEED,
            "ENEMY_SPEED": ENEMY_SPEED,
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
            "time_left": self.time_left,
            # --- shells in the air, and the enemy's firing rhythm ---
            # A shot is not a body: it is already committed to a line, and the
            # line is what a dodge has to beat. The cadence is learned in the
            # match from the shells that appear, so the brain knows when the
            # enemy is reloading without a stream of the game's internals.
            "incoming_shots": list(self.actions.get("incoming_shots") or []),
            "seconds_since_enemy_shot": self.actions.get("seconds_since_enemy_shot"),
            "enemy_shot_interval": self.actions.get("enemy_shot_interval"),
            # Whose gun is still empty, as centres: a global rhythm cannot say
            # that in a two-on-one, where one reloading body says nothing about
            # the other.
            "reloading_enemies": list(self.actions.get("reloading_enemies") or []),
            "dodge_point": lambda closing=False: dodge(
                w.player_pos, self.actions.get("incoming_shots") or [],
                w.body_radius, w.tile_px, w.walls, close_in=bool(closing)),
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
            # --- functions ---
            "get_entity_pos": entity_pos,
            "get_actual_player_box": lambda box: Rect.from_list(box).inflated(w.body_radius).as_list(),
            "get_distance": lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]),
            "get_brawler_range": self._range,
            "is_there_enemy": lambda enemies: bool(enemies),
            "is_there_enemy_spawnable": lambda data: bool(data),
            "is_enemy_spawnable": lambda box: False,
            "find_closest_enemy_spawnable": lambda *a, **k: (None, None),
            "attack": attack,
            "use_super": lambda x=None, y=None, relative=False: self.actions["super"](x, y, relative),
            "use_gadget": lambda x=None, y=None, relative=False: self.actions["gadget"](x, y, relative),
            "use_hypercharge": lambda: self.actions["hypercharge"](),
            "get_random_movement": lambda: (rng.uniform(-MAX_JOY, MAX_JOY), rng.uniform(-MAX_JOY, MAX_JOY)),
            "rotate_movement": lambda move, angle: _rotate(move, angle),
            "find_closest_enemy": closest_enemy,
            "find_closest_teammate": lambda mates, origin, walls: self._closest(mates, origin),
            "is_path_blocked": lambda box, direction, walls, distance=None: _blocked_nav(w, box, direction, walls, distance),
            "is_enemy_hittable": hittable,
            "is_there_poison_gas": lambda *a, **k: {"up": 0, "down": 0, "left": 0, "right": 0},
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
            "must_brawler_hold_attack": lambda name_, info_=None: False,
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
