"""Synthetic match.

No emulator, no model, no screen: this module produces the same detections a
detector would, from a tiny simulation that reacts to the bot's own movement.
It exists so the app and the whole pipeline can be exercised and watched.
"""
from __future__ import annotations

import math

from . import mapdata
from .api import ENEMY_SPEED, PROJECTILE_SPEED, _intercept
from .geometry import Rect, line_of_sight
from .hud import _DIGITS, DEFAULT_LAYOUT
from .modes import get
from .vision import (
    BALL,
    BUSH,
    ENEMY,
    GEM,
    PLAYER,
    PROJECTILE,
    SAFE,
    TEAMMATE,
    WALL,
    ZONE,
    Detection,
)
from .world import walk_radius

FIELD_W, FIELD_H = 1280, 720
WALLS = [
    (430, 300, 474, 458),
    (806, 300, 850, 458),
    (286, 176, 330, 300),
    (950, 176, 994, 300),
    (596, 236, 684, 280),
]
BUSHES = [
    (150, 300, 250, 380),
    (1030, 300, 1130, 380),
    (560, 478, 720, 548),
]
ZONE_RECT = Rect(540, 260, 740, 460)

# Match rules the bench needs. Lengths and Heist's safe are from the game's
# own numbers (safe: 40,000 at power 1, +4,000 per average level).
MODE_SECONDS = {"brawl_ball": 150.0, "gem_grab": 210.0, "heist": 150.0, "hot_zone": 180.0}
HEIST_SAFE_HP = 40_000.0
# The safe has one owner: `_safe_step` damages it, and `_launch` decides
# whether an attack is a shell aimed at it or one for a body. HEIST_SAFE_AIM is
# half the box's width and height, so a shot aimed inside it is a safe shot.
HEIST_SAFE = (640.0, 123.0)
HEIST_SAFE_AIM = 46.0
# A shot is a body in flight, not a result decided at launch: it leaves the
# brawler at the game's projectile speed and only damages what it actually
# reaches. That is what lets the bench score the lead the brain adds, where
# the old aim cone rewarded almost any aim.
SHOT_SPEED = PROJECTILE_SPEED     # px/s at 720p, a 4000-stat shot
SHOT_RANGE = 490.0                # px: the kit's longest attack, so a long pick is not a short Bull
SHOT_RADIUS = 26.0                # px: a brawler body plus the bullet
SHOT_DAMAGE = 0.34                # three hits kill
SUPER_REACH = 300.0
SUPER_DAMAGE = 0.5
# A friendly brawler: one player against two enemies is a war of attrition
# nobody wins, and the mode is 3v3 in the game.
MATE_SPEED = ENEMY_SPEED
MATE_FIRE_EVERY = 1.2
MATE_RANGE = 240.0
MATE_SHOT_RANGE = 280.0
MATE_DAMAGE = 0.34
# Enemy patrol: a brawler walks ~86 px/s. 70 px of sway at 1.9 rad/s
# averages that, so a shot that ignores the walk really does miss.
ENEMY_SWAY = 70.0
ENEMY_RATE = 1.9
# Enemies fight back: they close to a standoff and fire with the same flight
# time, so damage comes from a bullet that reaches the player instead of a
# magic proximity drain, and moving is worth something.
AGGRO_RANGE = 420.0
# A leash, like a real enemy that defends a spot: without it the sim chased
# across the whole map and the bot could never disengage to heal.
LEASH = 380.0
STANDOFF = 150.0
ENEMY_FIRE_EVERY = 1.1
ENEMY_SHOT_SPEED = 480.0
ENEMY_SHOT_RANGE = 260.0
ENEMY_SHOT_DAMAGE = 0.17
ENEMY_HIT_RADIUS = 26.0
# A real player leads the shot: the shell goes where the body will be, not
# where it is. The old sim aimed at the body's position, so a bot that walked
# in a straight line dodged everything, died almost never and the bench never
# measured survival at all - `docs/GAMEPLAY.md` says the measured dodge was a
# ceiling for exactly this reason. The lead is imperfect on purpose: a perfect
# prediction is not a mid-ladder player, and neither is aiming at the body.
LEAD_SHARE = 0.75
# Frames of body history behind one velocity: a single step is noise, six are
# a walk. A body that jumps further than a teleport between frames starts a
# fresh history instead of lending an absurd velocity to the aim.
BODY_HISTORY = 6
BODY_TELEPORT = 200.0
HEIST_HIT = 1_320.0        # three of Bull's five 440 shells
HEIST_SUPER = 1_000.0
GEM_TARGET = 10
GEM_HOLD = 15.0
# Around the mine, in open ground: the old spots sat inside the wall's body
# inflation, so the bot could see a gem it could never stand on.
GEM_SPOTS = ((600.0, 400.0), (640.0, 350.0), (680.0, 400.0))
ZONE_SECONDS = 60.0        # one zone, one brawler


class SimDetector:
    SPEED = 250.0  # px per second

    def __init__(self, mode_id: str = "brawl_ball", width: int = FIELD_W,
                 height: int = FIELD_H, map_id: str | None = None):
        self.mode = get(mode_id)
        self.kind = self.mode.objective
        self.width = width
        self.height = height
        # The real map, when the caller names one: its walls, its bushes and
        # where both teams spawn. Without one this is the synthetic field the
        # tests and the old bench measured, so a direct SimDetector keeps the
        # decisions it always had.
        self.field = mapdata.by_id(map_id) if map_id else None
        if self.field is None and map_id:
            self.field = mapdata.by_slug(map_id)
        if self.field is not None and (self.field.cols <= 0 or not self.field.walls):
            self.field = None
        # A map may hand its boxes as Rect or as tuples: the simulator
        # itself works in plain tuples, so either source lands the same.
        self.walls = ([tuple(w.as_list()) if hasattr(w, "as_list") else tuple(w)
                       for w in self.field.walls] if self.field is not None
                      else [tuple(w) for w in WALLS])
        self.bushes = ([tuple(b.as_list()) if hasattr(b, "as_list") else tuple(b)
                        for b in self.field.bushes] if self.field is not None
                       else [tuple(b) for b in BUSHES])
        self.gas: list[Rect] = []
        self.power_cubes: list[Rect] = []
        self.cube_boxes: list[Rect] = []
        self.spawnables: list[Rect] = []
        self.enemy_spawnables: list[Rect] = []
        self.teammate_spawnables: list[Rect] = []
        self.cubes_collected = 0
        self.gas_damage = 0.0
        # The body the planner thinks it has, not a number of its own: a
        # sandbox with a smaller circle let it walk into a band the plan
        # called blocked, where every candidate was refused and it froze.
        self.body_radius = walk_radius(height)
        if self.field is not None:
            self.player = [float(self.field.spawn[0]), float(self.field.spawn[1])]
        else:
            self.player = [640.0, 600.0]
        self.heading = (0.0, -1.0)
        self.ball = [930.0, 540.0]
        self.carrying = False
        self.flight = None          # (x, y, vx, vy)
        self.shots = []             # [x, y, vx, vy, range left, origin]
        self.enemy_shots = []       # the same, aimed at the player
        self.enemy_cool = [0.6, 1.2]
        # Each enemy rounds a wall on the same side every time; flipping the
        # side each frame just walks up and down the wall face.
        self.enemy_side = [1.0, -1.0]
        # Benches that measure a crossing target turn the chase off, so the
        # patrol formula is the enemy's real motion.
        self.enemy_chase = True
        # A real map is 31 tiles wide: a 420 px leash kept both teams in
        # their own corners for the whole match. On the real pool the enemy
        # looks as far as the map it is actually standing on.
        self.aggro_range = AGGRO_RANGE
        self.leash = LEASH
        if self.field is not None:
            self.aggro_range = max(AGGRO_RANGE, self.width * 0.9)
            self.leash = max(LEASH, self.height * 0.9)
        self.shots_fired = 0
        self.shots_hit = 0
        self.damage_dealt = 0.0
        self.goal_time = 0.0
        self.t = 0.0
        self.dt = 1.0 / 60.0
        # 30 px clear of the side walls: with line of sight enforced, an
        # enemy hugging cover is unkillable and the sim stops exercising
        # combat at all.
        if self.field is not None and self.field.enemy_spawns:
            self.enemy_base = [[float(x), float(y)]
                               for x, y in self.field.enemy_spawns][:2]
            while len(self.enemy_base) < 2:
                self.enemy_base.append([880.0, 330.0])
        else:
            self.enemy_base = [[400.0, 300.0], [880.0, 330.0]]
        self.enemies = [list(p) for p in self.enemy_base]
        self.enemy_hp = [1.0, 1.0]
        self.enemy_dead = [0.0, 0.0]
        self.mate = ([self.player[0] + 80.0, self.player[1]]
                     if self.field is not None else [720.0, 600.0])
        self.mate_hp = 1.0
        self.mate_dead = 0.0
        if self.kind == "survive" and self.mode.team == "solo":
            # Solo Showdown has no teammate: every other body is an enemy,
            # so a "mate" here is a body that cannot exist.
            self.mate_dead = 1e9
            self.mate_hp = 0.0
        # Where each friendly body has been, so an enemy can aim ahead of it.
        self.player_hist: list = []
        self.mate_hist: list = []
        self.friend_cool = 0.9
        self.friend_shots = []
        self.goals = 0
        # HUD state, drawn by SimHud and read back by the real HudReader.
        self.gems = [list(spot) for spot in GEM_SPOTS]
        self.collected = 0
        self.gem_timer = 0.0
        self.hp = 1.0
        self.dead = 0.0
        self.ammo = 3.0
        self.super_charge = 0.0
        self.duration = MODE_SECONDS.get(self.mode.id, 180.0)
        self.clock = self.duration
        self.shot_speed = SHOT_SPEED
        # Outcome, so a match can end and a bench can score it.
        self.won = False
        self.finished = False
        self.result = None          # win | loss | open, once finished
        self.deaths = 0
        self.kills = 0
        self.damage_taken = 0.0
        self.safe_hp = HEIST_SAFE_HP if self.kind == "safe" else None
        self.safe_shields = [0.75, 0.50, 0.25]
        self.safe_shield = 0.0
        self.zone_pct = 0.0
        self.gem_countdown = None
        # Showdown: the boxes around the middle, the cubes they hold and the
        # gas that closes in. These are the three things trio_wraith reads
        # through `find_power_cubes`, `poison_gas_info` and
        # `escape_poison_gas`; without them it fell back to exploring and
        # harvested nothing.
        if self.kind == "survive":
            cx, cy = self._map_center()
            for offset in (-90.0, 0.0, 90.0):
                box = Rect(cx + offset - 16.0, cy - 16.0,
                           cx + offset + 16.0, cy + 16.0)
                self.cube_boxes.append(box)
                self.power_cubes.append(Rect(cx + offset - 12.0, cy - 12.0,
                                             cx + offset + 12.0, cy + 12.0))
            self._gas_fronts(0.0)

    # ---------- simulation ----------
    def advance(self, movement, attacked: bool = False, super_used: bool = False,
                aim=None) -> None:
        mx, my = movement
        mag = math.hypot(mx, my)
        if self._in_wall(self.player):
            # A frame that reads the player already inside a wall (a bad
            # detection) exits through the nearest face. The old midpoint
            # choice could push the body out the far side, across the wall.
            self._push_out()
        if self.hp > 0.0 and mag > 1e-6:
            self.heading = (mx / mag, my / mag)
            step = min(1.0, mag / 75.0) * self.SPEED * self.dt
            # One axis at a time, the way a body slides along a wall instead
            # of stopping dead against it.
            for axis in (0, 1):
                moved = self.player[axis] + self.heading[axis] * step
                probe = ((moved, self.player[1]) if axis == 0
                         else (self.player[0], moved))
                if not self._in_wall(probe):
                    self.player[axis] = moved
                else:
                    # The step crosses the wall's face: take the body to
                    # the face instead of throwing the pixel away, or a body
                    # two pixels from a wall never advances at all.
                    edge = self._face(axis, moved)
                    if edge is not None:
                        self.player[axis] = edge
        self.player[0] = _clamp(self.player[0], 36, self.width - 36)
        self.player[1] = _clamp(self.player[1], 96, self.height - 40)

        self.t += self.dt
        self.clock = max(0.0, self.duration - self.t)
        if self.kind == "survive":
            # The gas closes from the border: slow at first and then faster,
            # the way a Showdown final shrinks. A body in it burns, and a
            # power cube at its feet is picked up rather than counted as
            # ground it already stands on.
            # A real Showdown closes late, not on the opening bell: the
            # first half of the match is open ground, so a fighter is not
            # burned out of its own spawn while it is still learning.
            starts = self.duration * 0.55
            share = max(0.0, min(1.0, (self.t - starts) /
                                max(1.0, self.duration - starts)))
            margin = 0.46 * min(self.width, self.height) * share ** 1.35
            self._gas_fronts(margin)
            if self.gas and any(box.contains(self.player) for box in self.gas):
                burn = 0.12 * self.dt
                self.hp = max(0.0, self.hp - burn)
                self.gas_damage += burn
                self.damage_taken += burn
            for cube in list(self.power_cubes):
                centre = cube.center
                if math.hypot(centre[0] - self.player[0],
                              centre[1] - self.player[1]) <= 44.0:
                    self.power_cubes.remove(cube)
                    self.cubes_collected += 1
                    self.hp = min(1.0, self.hp + 0.18)
                    self.super_charge = min(1.0, self.super_charge + 0.12)
        self.ammo = min(3.0, self.ammo + 0.55 * self.dt)
        if attacked:
            self.ammo = max(0.0, self.ammo - 1.0)
            self.super_charge = min(1.0, self.super_charge + 0.14)
        if super_used:
            # Firing consumes the ring; otherwise the HUD stays full forever
            # and the playstyle would fire a super every chance it gets.
            self.super_charge = 0.0
            self._super_hit()

        # Damage is a bullet now, so a player out of the fight keeps healing.
        near = any(self.enemy_dead[i] <= 0.0
                   and math.hypot(self.player[0] - e[0], self.player[1] - e[1]) < 320
                   for i, e in enumerate(self.enemies))
        if not near:
            self.hp = min(1.0, self.hp + 0.10 * self.dt)
        self._mate_step()
        self._note_body(self.player_hist, self.player)
        self._note_body(self.mate_hist, self.mate)
        self._enemy_fire()
        self._enemy_shots_step()
        self._friend_shots_step()
        if self.hp <= 0.0:
            if self.kind == "survive":
                # Showdown has no respawn: a body that dies is out of the
                # match, and it stays out.
                self.result = "loss"
                self.won = False
                self.finished = True
                return
            # A dead brawler respawns; without this the HUD sat at 0% forever
            # while the bot kept playing, which looks like a broken reader.
            if self.dead == 0.0:
                self.deaths += 1
                # Dying in Gem Grab drops what you carry and cuts the hold.
                self.collected = 0
                self.gem_countdown = None
            self.dead += self.dt
            if self.dead >= 2.5:
                self.dead = 0.0
                self.hp = 1.0
                self.player = [640.0, 600.0]

        for i, base in enumerate(self.enemy_base):
            if self.enemy_dead[i] > 0.0:
                if self.kind == "survive":
                    # No respawn in Showdown: a dead body stays dead, so
                    # `kills` is the bodies downed, not every re-kill of the
                    # same three enemies (149 kills in three 150 s runs).
                    continue
                self.enemy_dead[i] = max(0.0, self.enemy_dead[i] - self.dt)
                if self.enemy_dead[i] == 0.0:
                    self.enemy_hp[i] = 1.0
                    self.enemies[i] = list(base)
                continue
            self._enemy_walk(i, base)

        if self.kind == "survive" and not self.finished and all(
                self.enemy_dead[i] > 0.0 for i in range(len(self.enemies))):
            self.result = "win"
            self.won = self.finished = True

        self._shots_step()
        fired = False
        if attacked and not self.carrying:
            fired = self._launch(aim)

        if self.kind in ("ball", "score"):
            self._ball_step(attacked)
        if self.kind == "gems":
            self._gem_step()
            self._gem_outcome()
        if self.kind == "safe":
            # Damage is an attack in reach of the safe; the hit credit needs
            # a shell aimed at the safe, not just near it.
            self._safe_step(attacked, super_used, fired)
        if self.kind == "zone":
            self._zone_outcome()
        if self.goal_time > 0:
            self.goal_time = max(0.0, self.goal_time - self.dt)

        if self.goals >= 2 and not self.finished:
            self.result = "win"
            self.won = self.finished = True
        if self.clock <= 0.0 and not self.finished:
            self.finished = True
            self.result = self._timeout_result()
            self.won = self.result == "win"

    def _timeout_result(self) -> str:
        """What the sandbox can honestly call when the clock runs out.

        The bench does not simulate an enemy score, so a timeout is open unless
        the player is actually ahead: goals (the enemy has none), kills over
        deaths in star modes, or every enemy down in survival modes. A 1-0
        timeout is a win, not the loss the old code wrote; a scoreless timeout
        is open, never a fake loss.
        """
        if self.kind in ("ball", "score"):
            return "win" if self.goals > 0 else "open"
        if self.kind == "stars":
            if self.kills > self.deaths:
                return "win"
            if self.kills < self.deaths:
                return "loss"
            return "open"
        if self.kind == "survive":
            if self.hp <= 0.0:
                return "loss"
            if self.enemy_dead and all(dead > 0.0 for dead in self.enemy_dead):
                return "win"
        return "open"

    # A hair past the face the clamp puts the body on: the planner counts the
    # face itself as a touch, so a body exactly on it has every candidate
    # blocked.
    HAIR = 0.25

    def _map_center(self):
        """The middle of the real map, or of the field when it has none."""
        if self.field is not None:
            center = getattr(self.field, "center", None)
            if center is not None:
                return (float(center[0]), float(center[1]))
        return (self.width * 0.5, self.height * 0.5)

    def _gas_fronts(self, margin: float) -> None:
        """The gas as four border bands, `margin` px deep.

        A band of zero width is not gas: a live frame at the opening bell
        has none, and four empty boxes are what `poison_gas_info` reads as
        safe on every side.
        """
        margin = max(0.0, min(float(margin), min(self.width, self.height) / 2.0 - 1.0))
        if margin <= 0.0:
            self.gas = []
            return
        w, h = float(self.width), float(self.height)
        self.gas = [Rect(0.0, 0.0, w, margin), Rect(0.0, h - margin, w, h),
                    Rect(0.0, margin, margin, h - margin),
                    Rect(w - margin, margin, w, h - margin)]

    def _in_wall(self, point) -> bool:
        """True when a body centre sits inside (or against) a wall box."""
        return any(self._in_wall_box(point, wall) for wall in self.walls)

    def _in_wall_box(self, point, wall) -> bool:
        """True when the centre is inside one inflated wall box."""
        x1, y1, x2, y2 = wall
        x, y = point
        r = self.body_radius
        # Strict: a body resting on the face the clamp put it on is out.
        return x1 - r < x < x2 + r and y1 - r < y < y2 + r

    def _face(self, axis: int, moved: float):
        """The wall face this axis step ran into, or None."""
        r = self.body_radius
        other = self.player[1] if axis == 0 else self.player[0]
        best = None
        for x1, y1, x2, y2 in self.walls:
            lo, hi = (x1, x2) if axis == 0 else (y1, y2)
            olo, ohi = (y1, y2) if axis == 0 else (x1, x2)
            if not olo - r <= other <= ohi + r:
                continue
            edge = self._clamped(lo, hi, moved)
            if abs(moved - edge) <= r + self.HAIR:
                # The nearest face, not the midpoint's: a body whose
                # centre is already inside the box must leave by the
                # side it is closest to, never through the wall.
                if best is None or abs(edge - moved) < abs(best - moved):
                    best = edge
        return best

    def _clamped(self, lo: float, hi: float, value: float) -> float:
        """The nearer of a wall axis's two faces, plus a hair of margin."""
        low = lo - self.body_radius - self.HAIR
        high = hi + self.body_radius + self.HAIR
        return low if abs(value - low) <= abs(value - high) else high

    def _push_out(self) -> None:
        """Move a centre that is inside a wall out by its nearest face."""
        best = None
        for x1, y1, x2, y2 in self.walls:
            if not self._in_wall_box(self.player, (x1, y1, x2, y2)):
                continue
            x, y = self.player
            for axis, (lo, hi, value) in enumerate(((x1, x2, x), (y1, y2, y))):
                edge = self._clamped(lo, hi, value)
                distance = abs(value - edge)
                if best is None or distance < best[0]:
                    best = (distance, axis, edge)
        if best is not None:
            self.player[best[1]] = best[2]

    def _super_hit(self) -> None:
        """A charged super lands on the nearest body in reach.

        Without this the ring did nothing against enemies, so a playstyle that
        saved it for a fight was saving it for Heist only.
        """
        live = [(i, e) for i, e in enumerate(self.enemies) if self.enemy_dead[i] <= 0.0]
        if not live:
            return
        i, e = min(live, key=lambda pair: math.hypot(self.player[0] - pair[1][0],
                                                     self.player[1] - pair[1][1]))
        if math.hypot(self.player[0] - e[0], self.player[1] - e[1]) > SUPER_REACH:
            return
        if not line_of_sight(self.player, e, self.walls, 2.0):
            return
        self.damage_dealt += SUPER_DAMAGE
        self.enemy_hp[i] = max(0.0, self.enemy_hp[i] - SUPER_DAMAGE)
        if self.enemy_hp[i] <= 0.0:
            self.enemy_dead[i] = 3.0
            self.kills += 1

    def _nearest_body(self, ex: float, ey: float) -> tuple[float, float]:
        """Whoever of the two live friendlies is closer: that is the threat.

        A dead player is not a threat: an enemy that aimed at the corpse stood
        at a standoff around it, and the bullets were thrown away on arrival.
        """
        bodies = []
        if self.hp > 0.0:
            bodies.append(self.player)
        if self.mate_dead <= 0.0:
            bodies.append(self.mate)
        if not bodies:
            return tuple(self.player)
        best = bodies[0]
        best_gap = math.hypot(best[0] - ex, best[1] - ey)
        for body in bodies[1:]:
            gap = math.hypot(body[0] - ex, body[1] - ey)
            if gap < best_gap:
                best, best_gap = body, gap
        return (best[0], best[1])

    def _mate_target(self) -> tuple[float, float]:
        if self.kind == "ball" and self.ball:
            return (self.ball[0], self.ball[1])
        if self.kind == "safe":
            return (640.0, 123.0)
        return (640.0, 360.0)

    def _mate_step(self) -> None:
        """The friendly brawler holds the point and shoots what it can see."""
        if self.mate_dead > 0.0:
            self.mate_dead = max(0.0, self.mate_dead - self.dt)
            if self.mate_dead == 0.0:
                self.mate = [720.0, 600.0]
                self.mate_hp = 1.0
            return
        tx, ty = self._mate_target()
        dx, dy = tx - self.mate[0], ty - self.mate[1]
        gap = math.hypot(dx, dy)
        if gap > 30.0:
            step = min(MATE_SPEED * self.dt, gap)
            ux, uy = dx / gap, dy / gap
            for angle in (0.0, 1.2, -1.2, 1.9, -1.9):
                ca, sa = math.cos(angle), math.sin(angle)
                nx = self.mate[0] + (ux * ca - uy * sa) * step
                ny = self.mate[1] + (ux * sa + uy * ca) * step
                if line_of_sight(self.mate, (nx, ny), self.walls, 2.0):
                    self.mate = [nx, _clamp(ny, 120, self.height - 80)]
                    break
        self.friend_cool -= self.dt
        if self.friend_cool > 0.0:
            return
        live = [(i, e) for i, e in enumerate(self.enemies) if self.enemy_dead[i] <= 0.0]
        if not live:
            return
        _i, e = min(live, key=lambda pair: math.hypot(self.mate[0] - pair[1][0],
                                                      self.mate[1] - pair[1][1]))
        gap = math.hypot(self.mate[0] - e[0], self.mate[1] - e[1])
        if gap > MATE_RANGE or gap < 1e-6 or not line_of_sight(self.mate, e, self.walls, 2.0):
            return
        self.friend_cool = MATE_FIRE_EVERY
        ux, uy = e[0] - self.mate[0], e[1] - self.mate[1]
        mag = math.hypot(ux, uy)
        self.friend_shots.append([self.mate[0], self.mate[1],
                                  ux / mag * ENEMY_SHOT_SPEED, uy / mag * ENEMY_SHOT_SPEED,
                                  MATE_SHOT_RANGE, (self.mate[0], self.mate[1])])

    def _enemy_walk(self, i: int, base) -> None:
        """Patrol the base, or close to a standoff when a friendly is near."""
        ex, ey = self.enemies[i]
        px, py = self._nearest_body(ex, ey)
        gap = math.hypot(px - ex, py - ey)
        home = math.hypot(ex - base[0], ey - base[1])
        if self.enemy_chase and gap <= self.aggro_range and home <= self.leash:
            ux, uy = ex - px, ey - py
            mag = math.hypot(ux, uy) or 1.0
            sway = math.sin(self.t * 1.4 + i * 2.1) * 26.0
            tx = px + ux / mag * STANDOFF - uy / mag * sway
            ty = py + uy / mag * STANDOFF + ux / mag * sway
        else:
            tx = base[0]
            ty = base[1] + math.sin(self.t * ENEMY_RATE + i) * ENEMY_SWAY
        dx, dy = tx - ex, ty - ey
        gap = math.hypot(dx, dy)
        if gap < 1e-6:
            return
        step = min(ENEMY_SPEED * self.dt, gap)
        ux, uy = dx / gap, dy / gap
        # No pathfinding in the sim, but standing at a wall forever is worse:
        # take the clear step that ends up closest to the target, so the body
        # rounds a wall instead of sliding up and down its face.
        side = self.enemy_side[i]
        for angle in (0.0, side * 1.2, side * 1.9, side * 0.6):
            ca, sa = math.cos(angle), math.sin(angle)
            nx = ex + (ux * ca - uy * sa) * step
            ny = ey + (ux * sa + uy * ca) * step
            if line_of_sight((ex, ey), (nx, ny), self.walls, 2.0):
                self.enemies[i] = [nx, _clamp(ny, 120, self.height - 80)]
                return

    def _enemy_fire(self) -> None:
        """One bullet every second per living enemy, with a clear line."""
        for i, e in enumerate(self.enemies):
            if self.enemy_dead[i] > 0.0:
                continue
            self.enemy_cool[i] -= self.dt
            if self.enemy_cool[i] > 0.0:
                continue
            tx, ty = self._nearest_body(e[0], e[1])
            gap = math.hypot(tx - e[0], ty - e[1])
            if gap > ENEMY_SHOT_RANGE or gap < 1e-6:
                continue
            if not line_of_sight(e, (tx, ty), self.walls, 2.0):
                continue
            self.enemy_cool[i] = ENEMY_FIRE_EVERY
            # The shell is aimed ahead of the body, at the point the walk
            # will be when it arrives. Aiming at the body is what made every
            # straight line safe, so the bench could not score a dodge.
            vx, vy = self._nearest_body_velocity(e[0], e[1])
            aim = _intercept((e[0], e[1]), (tx, ty), (vx, vy),
                             ENEMY_SHOT_SPEED)
            ux, uy = aim[0] - e[0], aim[1] - e[1]
            mag = math.hypot(ux, uy) or 1.0
            self.enemy_shots.append([e[0], e[1], ux / mag * ENEMY_SHOT_SPEED,
                                     uy / mag * ENEMY_SHOT_SPEED,
                                     ENEMY_SHOT_RANGE, (e[0], e[1])])

    def _note_body(self, hist, pos) -> None:
        """One frame of a friendly body's walk, for the enemies to lead."""
        if hist and math.hypot(pos[0] - hist[-1][0], pos[1] - hist[-1][1]) > BODY_TELEPORT:
            hist.clear()      # a respawn, not a walk
        hist.append((pos[0], pos[1]))
        if len(hist) > BODY_HISTORY:
            hist.pop(0)

    def _body_velocity(self, hist) -> tuple[float, float]:
        """How fast that body walked, in px/s, over the frames kept.

        One entry per simulated frame, so the sample is the whole walk over
        the frames it spans, divided by the frame time the sim already has.
        """
        if len(hist) < 2:
            return (0.0, 0.0)
        (x0, y0), (x1, y1) = hist[0], hist[-1]
        dt = self.dt * (len(hist) - 1)
        if dt <= 0.0:
            return (0.0, 0.0)
        return ((x1 - x0) / dt, (y1 - y0) / dt)

    def _nearest_body_velocity(self, ex: float, ey: float) -> tuple[float, float]:
        """The walk of the body this enemy is aiming at, led by LEAD_SHARE."""
        choices = []
        if self.hp > 0.0:
            choices.append((math.hypot(self.player[0] - ex, self.player[1] - ey),
                            self._body_velocity(self.player_hist)))
        if self.mate_dead <= 0.0:
            choices.append((math.hypot(self.mate[0] - ex, self.mate[1] - ey),
                            self._body_velocity(self.mate_hist)))
        if not choices:
            return (0.0, 0.0)
        _gap, (vx, vy) = min(choices, key=lambda row: row[0])
        return (vx * LEAD_SHARE, vy * LEAD_SHARE)

    def _enemy_shots_step(self) -> None:
        """Enemy bullets: aimed where the player was, so a walk dodges them."""
        flying = []
        for x, y, vx, vy, left, origin in self.enemy_shots:
            left -= ENEMY_SHOT_SPEED * self.dt
            if left <= 0.0:
                continue
            nx, ny = x + vx * self.dt, y + vy * self.dt
            if not line_of_sight(origin, (nx, ny), self.walls, 2.0):
                continue
            on_player = (self.hp > 0.0 and math.hypot(nx - self.player[0],
                                                      ny - self.player[1]) <= ENEMY_HIT_RADIUS)
            on_mate = (self.mate_dead <= 0.0 and math.hypot(nx - self.mate[0],
                                                           ny - self.mate[1]) <= ENEMY_HIT_RADIUS)
            if on_player or on_mate:
                player_gap = math.hypot(nx - self.player[0], ny - self.player[1])
                mate_gap = math.hypot(nx - self.mate[0], ny - self.mate[1])
                if on_mate and (not on_player or mate_gap <= player_gap):
                    self.mate_hp = max(0.0, self.mate_hp - ENEMY_SHOT_DAMAGE)
                    if self.mate_hp <= 0.0:
                        self.mate_dead = 3.0
                else:
                    self.hp = max(0.0, self.hp - ENEMY_SHOT_DAMAGE)
                    self.damage_taken += ENEMY_SHOT_DAMAGE
                continue
            flying.append([nx, ny, vx, vy, left, origin])
        self.enemy_shots = flying

    def _launch(self, aim) -> bool:
        """A bullet along the aim, or at the nearest body for auto-aim.

        Nothing lands here: the shot only exists after it has travelled, so
        an aim point that ignores the enemy's walk arrives where the enemy
        no longer is.
        """
        if self.kind == "safe" and aim is not None and math.hypot(
                aim[0] - HEIST_SAFE[0], aim[1] - HEIST_SAFE[1]) <= HEIST_SAFE_AIM:
            # Aimed inside the safe: the shell goes there and is credited by
            # `_safe_step`, so it must not also fly at a body near the box.
            self.shots_fired += 1
            return True
        if len(self.shots) >= 8:
            return False
        sx, sy = self.player
        if aim is None:
            live = [e for i, e in enumerate(self.enemies) if self.enemy_dead[i] <= 0.0]
            if not live:
                return False
            target = min(live, key=lambda e: math.hypot(sx - e[0], sy - e[1]))
            dx, dy = target[0] - sx, target[1] - sy
        else:
            dx, dy = aim[0] - sx, aim[1] - sy
        gap = math.hypot(dx, dy)
        if gap < 1e-6:
            return False
        self.shots.append([sx, sy, dx / gap * self.shot_speed,
                           dy / gap * self.shot_speed, SHOT_RANGE, (sx, sy)])
        self.shots_fired += 1
        return False

    def _shots_step(self) -> None:
        """Fly the bullets: a body reached is a hit, a wall or the range is not."""
        self.shots = self._fly(self.shots, SHOT_DAMAGE, True)

    def _friend_shots_step(self) -> None:
        self.friend_shots = self._fly(self.friend_shots, MATE_DAMAGE, False)

    def _enemy_damage(self, i: int, amount: float, credit: bool) -> None:
        if credit:
            self.shots_hit += 1
            self.damage_dealt += amount
        self.enemy_hp[i] = max(0.0, self.enemy_hp[i] - amount)
        if self.enemy_hp[i] <= 0.0:
            self.enemy_dead[i] = 3.0
            if credit:
                self.kills += 1

    def _fly(self, shots, damage: float, credit: bool) -> list:
        flying = []
        for x, y, vx, vy, left, origin in shots:
            left -= math.hypot(vx, vy) * self.dt
            if left <= 0.0:
                continue
            nx, ny = x + vx * self.dt, y + vy * self.dt
            if not line_of_sight(origin, (nx, ny), self.walls, 2.0):
                continue                 # a wall ate the bullet
            hit = None
            for i, e in enumerate(self.enemies):
                if self.enemy_dead[i] > 0.0:
                    continue
                if math.hypot(nx - e[0], ny - e[1]) <= SHOT_RADIUS:
                    hit = i
                    break
            if hit is not None:
                self._enemy_damage(hit, damage, credit)
                continue
            flying.append([nx, ny, vx, vy, left, origin])
        return flying

    def _ball_step(self, attacked: bool) -> None:
        if self.flight:
            x, y, vx, vy = self.flight
            x += vx * self.dt
            y += vy * self.dt
            if y <= 46 or not (-40 < x < self.width + 40):
                self.flight = None
                self.ball = [640.0, 360.0]
                self.carrying = False
                self.goal_time = 1.2
                self.goals += 1
            else:
                self.flight = (x, y, vx, vy)
                self.ball = [x, y]
            return

        if self.carrying:
            # At the feet, not a body ahead: 46 px put the ball outside the
            # playstyle's "I am carrying" radius and it chased its own ball.
            self.ball = [self.player[0] + self.heading[0] * 24,
                         self.player[1] + self.heading[1] * 24]
            if attacked:
                vx = -self.heading[1] * 0.0 + (640.0 - self.ball[0])
                vy = (40.0 - self.ball[1])
                mag = math.hypot(vx, vy) or 1.0
                self.flight = (self.ball[0], self.ball[1],
                               vx / mag * 900.0, vy / mag * 900.0)
                self.carrying = False
            return

        if math.hypot(self.player[0] - self.ball[0], self.player[1] - self.ball[1]) < 52:
            self.carrying = True

    def _safe_step(self, attacked: bool, super_used: bool,
                   fired: bool = False) -> None:
        """Heist: the safe takes normal damage, in 25% shields."""
        if self.safe_shield > 0.0:
            self.safe_shield = max(0.0, self.safe_shield - self.dt)
        if self.carrying or not (attacked or super_used):
            return
        target = HEIST_SAFE
        # The super reaches much further than a normal shot.
        reach = 420.0 if super_used else 240.0
        if math.hypot(self.player[0] - target[0], self.player[1] - target[1]) > reach:
            return
        if not line_of_sight(self.player, target, self.walls, 2.0):
            return
        if fired:
            # Only a shell aimed at the safe is a hit: a shot at a body near
            # the box neither deals no safe damage nor steals that body's hit.
            self.shots_hit += 1
        if self.safe_shield > 0.0:
            return
        damage = (HEIST_HIT if attacked else 0.0) + (HEIST_SUPER if super_used else 0.0)
        self.safe_hp = max(0.0, self.safe_hp - damage)
        for mark in list(self.safe_shields):
            if self.safe_hp <= HEIST_SAFE_HP * mark:
                self.safe_shields.remove(mark)
                self.safe_shield = 3.0
                break
        if self.safe_hp <= 0.0:
            self.result = "win"
            self.won = self.finished = True

    def _gem_outcome(self) -> None:
        if self.collected < GEM_TARGET:
            self.gem_countdown = None
            return
        if self.gem_countdown is None:
            self.gem_countdown = GEM_HOLD
        self.gem_countdown -= self.dt
        if self.gem_countdown <= 0.0:
            self.result = "win"
            self.won = self.finished = True

    def _zone_outcome(self) -> None:
        if ZONE_RECT.contains(self.player):
            self.zone_pct = min(1.0, self.zone_pct + self.dt / ZONE_SECONDS)
            if self.zone_pct >= 1.0:
                self.result = "win"
                self.won = self.finished = True

    def _gem_step(self) -> None:
        for gem in list(self.gems):
            if math.hypot(self.player[0] - gem[0], self.player[1] - gem[1]) < 40:
                self.gems.remove(gem)
                self.collected += 1
                self.gem_timer = 0.0
        self.gem_timer += self.dt
        if len(self.gems) < 3 and self.gem_timer >= 3.0:
            self.gem_timer = 0.0
            for spot in GEM_SPOTS:
                if list(spot) not in self.gems:
                    self.gems.append(list(spot))
                    break

    # ---------- detections ----------
    def detect(self, frame=None):
        dets = [Detection(WALL, Rect(*w)) for w in self.walls]
        dets += [Detection(BUSH, Rect(*b)) for b in self.bushes]
        dets.append(Detection(PLAYER, _box(self.player, 46), 0.99))
        if self.mate_dead <= 0.0:
            dets.append(Detection(TEAMMATE, _box(self.mate, 44), 0.90))
        for i, p in enumerate(self.enemies):
            if self.enemy_dead[i] <= 0.0:
                dets.append(Detection(ENEMY, _box(p, 44), 0.93))

        if self.kind in ("ball", "score"):
            dets.append(Detection(BALL, _box(self.ball, 26), 0.97))
        elif self.kind == "gems":
            for gem in self.gems:
                dets.append(Detection(GEM, _box(gem, 22), 0.9))
        elif self.kind == "safe":
            dets.append(Detection(SAFE, Rect(560, 96, 720, 150), 0.95))
            dets.append(Detection(SAFE, Rect(560, 570, 720, 624), 0.95))
        elif self.kind == "zone":
            dets.append(Detection(ZONE, ZONE_RECT, 0.95))
        # Enemy shells are on screen in the real game and were not in here:
        # a brain that cannot see a shot can only run away from the body that
        # fired it, which is why the sandbox never punished a bad line.
        for shot in self.enemy_shots:
            dets.append(Detection(PROJECTILE, _box(shot[:2], 18), 0.85))
        return dets


class SimHud:
    """Draws the HUD the reader looks for, so the app runs the real path.

    The simulation does not need pixels to decide, but the reader does: this
    renders the health bar, the ammo pips, the super ring and the clock at the
    same zones a real frame would have, and the actual HudReader parses them
    back. If the reader breaks, the app shows it immediately.
    """

    GREEN = (60, 200, 90)
    RED = (60, 60, 210)
    WHITE = (245, 245, 245)
    GOLD = (50, 180, 235)
    EMPTY_PIP = (40, 40, 40)
    # The dark track a wounded bar leaves behind, measured on a real 1080p
    # capture: the fill starts at the sprite's left edge and only the fill
    # shrinks. This is what tells a bar's width apart from its health.
    TRACK = (98, 48, 49)
    SPRITE = 46.0

    def __init__(self, detector, layout=DEFAULT_LAYOUT, width=FIELD_W, height=FIELD_H):
        self.detector = detector
        self.layout = layout
        self.width = width
        self.height = height
        self.buf = bytearray(width * height * 3)
        self._super_zone = (layout.super.pixels(width, height)
                            if layout.super else None)
        self._clock_zone = (layout.clock.pixels(width, height)
                            if layout.clock else None)
        # The super ring and the clock are redrawn only when their value
        # changes; clearing and repainting them at 60 Hz was pure waste. Any
        # clear that intersects a zone invalidates its cache in `_clear`.
        self._super_lit = None
        self._clock_text = None

    def grab(self):
        d = self.detector
        self._clear_hud(d)
        self._bar(d)
        self._ammo(d)
        self._super(d)
        self._clock(d)
        self._enemy_bars(d)
        return self.buf

    # ---------- drawing ----------
    @staticmethod
    def _overlaps(zone, x1, y1, x2, y2):
        if zone is None:
            return False
        zx1, zy1, zx2, zy2 = zone
        return x1 < zx2 and x2 > zx1 and y1 < zy2 and y2 > zy1

    def _clear(self, x1, y1, x2, y2):
        x1, y1 = max(0, int(x1)), max(0, int(y1))
        x2, y2 = min(self.width, int(x2)), min(self.height, int(y2))
        if x2 <= x1 or y2 <= y1:
            return
        # A player or enemy HUD clear can sit inside the clock or the super
        # ring, especially near the screen edges. The cached value is still
        # current, but the pixels are gone: force the next draw to repaint.
        if self._overlaps(self._super_zone, x1, y1, x2, y2):
            self._super_lit = None
        if self._overlaps(self._clock_zone, x1, y1, x2, y2):
            self._clock_text = None
        blank = bytes((x2 - x1) * 3)
        for y in range(y1, y2):
            i = (y * self.width + x1) * 3
            self.buf[i:i + len(blank)] = blank

    def _fill(self, x1, y1, x2, y2, color):
        x1, y1 = max(0, int(x1)), max(0, int(y1))
        x2, y2 = min(self.width, int(x2)), min(self.height, int(y2))
        if x2 <= x1 or y2 <= y1:
            return
        row = bytes(color) * (x2 - x1)
        for y in range(y1, y2):
            i = (y * self.width + x1) * 3
            self.buf[i:i + len(row)] = row

    def _clear_hud(self, d):
        cx, cy = d.player
        self._clear(cx - 60, cy - 80, cx + 60, cy)
        for i, e in enumerate(d.enemies):
            if d.enemy_dead[i] <= 0.0:
                self._clear(e[0] - 30, e[1] - 44, e[0] + 30, e[1] - 20)
        # The fake HUD never draws the legacy corner ammo zones, and the
        # default ones overlap the super ring: clearing them here would erase
        # a ring that `_super` skips redrawing when its charge has not changed.

    def _bar(self, d):
        cx, cy = d.player
        full = int(self.SPRITE)
        width = int(round(full * d.hp))
        color = self.GREEN if d.hp > 0.30 else self.RED
        left = cx - full // 2
        self._fill(left, cy - 34, left + full, cy - 29, self.TRACK)
        self._fill(left, cy - 34, left + width, cy - 29, color)

    def _enemy_bars(self, d):
        # Enemies get the same thin bar over the head the player has, because
        # that is what the game draws and what read_overhead looks for.
        full = 44
        for i, (cx, cy) in enumerate(d.enemies):
            if d.enemy_dead[i] > 0.0:
                continue
            hp = max(0.0, d.enemy_hp[i])
            width = int(round(full * hp))
            color = self.GREEN if hp > 0.30 else self.RED
            left = cx - full // 2
            self._fill(left, cy - 32, left + full, cy - 26, self.TRACK)
            self._fill(left, cy - 32, left + width, cy - 26, color)

    def _ammo(self, d):
        # The game draws the three pips under the health bar, sharing its
        # width; the reader looks for exactly that, so the fake HUD does too.
        cx, cy = d.player
        full = int(self.SPRITE)
        slot = full / 3.0
        x0 = cx - full // 2
        lit = int(round(d.ammo))
        for i in range(3):
            left = int(x0 + i * slot) + 1
            right = int(x0 + (i + 1) * slot) - 1
            self._fill(left, cy - 28, right, cy - 23,
                       self.GOLD if i < lit else self.EMPTY_PIP)

    def _super(self, d):
        if not self.layout.super:
            return
        lit = int(round(d.super_charge * 24))
        if lit == self._super_lit:
            return
        x1, y1, x2, y2 = self.layout.super.pixels(self.width, self.height)
        self._clear(x1, y1, x2, y2)
        self._super_lit = lit
        cx = (x1 + x2) / 2
        cy = (y1 + y2) / 2
        radius = min(x2 - x1, y2 - y1) * 0.42
        for i in range(lit):
            angle = -math.pi / 2 + 2 * math.pi * (i + 0.5) / 24
            x = int(cx + math.cos(angle) * radius)
            y = int(cy + math.sin(angle) * radius)
            self._fill(x - 3, y - 3, x + 4, y + 4, self.GOLD)

    def _clock(self, d):
        if not self.layout.clock:
            return
        total = max(0, int(d.clock))
        text = "%d:%02d" % (total // 60, total % 60)
        if text == self._clock_text:
            return
        x1, y1, x2, y2 = self.layout.clock.pixels(self.width, self.height)
        self._clear(x1, y1, x2, y2)
        self._clock_text = text
        scale = max(3, (y2 - y1) // 5)
        width = sum((2 if ch == ":" else 3) * scale + scale for ch in text) - scale
        x = x1 + max(0, ((x2 - x1) - width) // 2)
        y = y1 + max(0, ((y2 - y1) - 5 * scale) // 2)
        for ch in text:
            x = self._glyph(x, y, ch, scale)

    def _glyph(self, x, y, ch, scale):
        if ch == ":":
            for row in (1, 3):
                self._fill(x, y + row * scale, x + scale, y + (row + 1) * scale, self.WHITE)
            return x + 2 * scale + scale
        for row, bits in enumerate(_DIGITS[ch]):
            for col, bit in enumerate(bits):
                if bit == "1":
                    self._fill(x + col * scale, y + row * scale,
                               x + (col + 1) * scale, y + (row + 1) * scale, self.WHITE)
        return x + 3 * scale + scale


def _box(center, size):
    half = size / 2.0
    return Rect(center[0] - half, center[1] - half, center[0] + half, center[1] + half)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))
