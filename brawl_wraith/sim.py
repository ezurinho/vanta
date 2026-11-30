"""Synthetic match.

No emulator, no model, no screen: this module produces the same detections a
detector would, from a tiny simulation that reacts to the bot's own movement.
It exists so the app and the whole pipeline can be exercised and watched.
"""
from __future__ import annotations

import math

from .geometry import Rect, line_of_sight
from .hud import DEFAULT_LAYOUT, _DIGITS
from .modes import get
from .vision import BALL, BUSH, ENEMY, GEM, PLAYER, SAFE, WALL, ZONE, Detection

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
# A shot is a ray: an enemy inside this cone of the aim direction is hit.
# 20 degrees leaves room for the lead the brain adds ahead of a moving body.
AIM_CONE = 20.0
HEIST_HIT = 1_320.0        # three of Bull's five 440 shells
HEIST_SUPER = 1_000.0
GEM_TARGET = 10
GEM_HOLD = 15.0
ZONE_SECONDS = 60.0        # one zone, one brawler


class SimDetector:
    SPEED = 250.0  # px per second

    def __init__(self, mode_id: str = "brawl_ball", width: int = FIELD_W, height: int = FIELD_H):
        self.mode = get(mode_id)
        self.kind = self.mode.objective
        self.width = width
        self.height = height
        self.player = [640.0, 600.0]
        self.heading = (0.0, -1.0)
        self.ball = [930.0, 540.0]
        self.carrying = False
        self.flight = None          # (x, y, vx, vy)
        self.goal_time = 0.0
        self.t = 0.0
        self.dt = 1.0 / 60.0
        # 30 px clear of the side walls: with line of sight enforced, an
        # enemy hugging cover is unkillable and the sim stops exercising
        # combat at all.
        self.enemy_base = [[400.0, 300.0], [880.0, 330.0]]
        self.enemies = [list(p) for p in self.enemy_base]
        self.enemy_hp = [1.0, 1.0]
        self.enemy_dead = [0.0, 0.0]
        self.goals = 0
        # HUD state, drawn by SimHud and read back by the real HudReader.
        self.gems = [[580.0, 360.0], [640.0, 306.0], [700.0, 360.0]]
        self.collected = 0
        self.gem_timer = 0.0
        self.hp = 1.0
        self.dead = 0.0
        self.ammo = 3.0
        self.super_charge = 0.0
        self.duration = MODE_SECONDS.get(self.mode.id, 180.0)
        self.clock = self.duration
        # Outcome, so a match can end and a bench can score it.
        self.won = False
        self.finished = False
        self.deaths = 0
        self.kills = 0
        self.damage_taken = 0.0
        self.safe_hp = HEIST_SAFE_HP if self.kind == "safe" else None
        self.safe_shields = [0.75, 0.50, 0.25]
        self.safe_shield = 0.0
        self.zone_pct = 0.0
        self.gem_countdown = None

    # ---------- simulation ----------
    def advance(self, movement, attacked: bool = False, super_used: bool = False,
                aim=None) -> None:
        mx, my = movement
        mag = math.hypot(mx, my)
        if self.hp > 0.0 and mag > 1e-6:
            self.heading = (mx / mag, my / mag)
            step = min(1.0, mag / 75.0) * self.SPEED * self.dt
            self.player[0] += self.heading[0] * step
            self.player[1] += self.heading[1] * step
        self.player[0] = _clamp(self.player[0], 36, self.width - 36)
        self.player[1] = _clamp(self.player[1], 96, self.height - 40)

        self.t += self.dt
        self.clock = max(0.0, self.duration - self.t)
        self.ammo = min(3.0, self.ammo + 0.55 * self.dt)
        if attacked:
            self.ammo = max(0.0, self.ammo - 1.0)
            self.super_charge = min(1.0, self.super_charge + 0.14)
        if super_used:
            # Firing consumes the ring; otherwise the HUD stays full forever
            # and the playstyle would fire a super every chance it gets.
            self.super_charge = 0.0

        near = any(self.enemy_dead[i] <= 0.0
                   and math.hypot(self.player[0] - e[0], self.player[1] - e[1]) < 320
                   for i, e in enumerate(self.enemies))
        if near:
            drain = min(self.hp, 0.09 * self.dt)
            self.damage_taken += drain
            self.hp = max(0.0, self.hp - drain)
        else:
            self.hp = min(1.0, self.hp + 0.10 * self.dt)
        if self.hp <= 0.0:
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
                self.enemy_dead[i] = max(0.0, self.enemy_dead[i] - self.dt)
                if self.enemy_dead[i] == 0.0:
                    self.enemy_hp[i] = 1.0
                continue
            self.enemies[i][0] = base[0]
            self.enemies[i][1] = _clamp(base[1] + math.sin(self.t * 0.9 + i) * 46.0, 120, self.height - 80)

        if attacked:
            # A shot lands on the enemy nearest the aim point; with no aim
            # point the sim falls back to the nearest enemy, which is what
            # auto-aim does. Either way a wall stops a bullet. Three hits
            # kill; a dead enemy respawns three seconds later, which is what
            # makes its health bar worth reading.
            live = [(i, e) for i, e in enumerate(self.enemies) if self.enemy_dead[i] <= 0.0]
            if live:
                hit = None
                if aim is None:
                    hit = min(live, key=lambda pair: math.hypot(
                        self.player[0] - pair[1][0], self.player[1] - pair[1][1]))
                else:
                    ax, ay = aim[0] - self.player[0], aim[1] - self.player[1]
                    amag = math.hypot(ax, ay)
                    best = math.radians(AIM_CONE)
                    if amag > 1e-6:
                        for pair in live:
                            dx, dy = pair[1][0] - self.player[0], pair[1][1] - self.player[1]
                            gap = math.hypot(dx, dy)
                            if gap < 1e-6:
                                hit, best = pair, 0.0
                                break
                            cos = max(-1.0, min(1.0, (ax * dx + ay * dy) / (amag * gap)))
                            angle = math.acos(cos)
                            if angle <= best:
                                hit, best = pair, angle
                if (hit is not None
                        and not self.carrying
                        and math.hypot(self.player[0] - hit[1][0],
                                       self.player[1] - hit[1][1]) <= 300.0
                        and line_of_sight(self.player, hit[1], WALLS, 2.0)):
                    i, e = hit
                    self.enemy_hp[i] = max(0.0, self.enemy_hp[i] - 0.34)
                    if self.enemy_hp[i] <= 0.0:
                        self.enemy_dead[i] = 3.0
                        self.kills += 1

        if self.kind in ("ball", "score"):
            self._ball_step(attacked)
        if self.kind == "gems":
            self._gem_step()
            self._gem_outcome()
        if self.kind == "safe":
            self._safe_step(attacked, super_used)
        if self.kind == "zone":
            self._zone_outcome()
        if self.goal_time > 0:
            self.goal_time = max(0.0, self.goal_time - self.dt)

        if self.goals >= 2 and not self.finished:
            self.won = self.finished = True
        if self.clock <= 0.0 and not self.finished:
            self.finished = True
            self.won = False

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

    def _safe_step(self, attacked: bool, super_used: bool) -> None:
        """Heist: the safe takes normal damage, in 25% shields."""
        if self.safe_shield > 0.0:
            self.safe_shield = max(0.0, self.safe_shield - self.dt)
            return
        if self.carrying or not (attacked or super_used):
            return
        target = (640.0, 123.0)
        # The super reaches much further than a normal shot.
        reach = 420.0 if super_used else 240.0
        if math.hypot(self.player[0] - target[0], self.player[1] - target[1]) > reach:
            return
        if not line_of_sight(self.player, target, WALLS, 2.0):
            return
        damage = (HEIST_HIT if attacked else 0.0) + (HEIST_SUPER if super_used else 0.0)
        self.safe_hp = max(0.0, self.safe_hp - damage)
        for mark in list(self.safe_shields):
            if self.safe_hp <= HEIST_SAFE_HP * mark:
                self.safe_shields.remove(mark)
                self.safe_shield = 3.0
                break
        if self.safe_hp <= 0.0:
            self.won = self.finished = True

    def _gem_outcome(self) -> None:
        if self.collected < GEM_TARGET:
            self.gem_countdown = None
            return
        if self.gem_countdown is None:
            self.gem_countdown = GEM_HOLD
        self.gem_countdown -= self.dt
        if self.gem_countdown <= 0.0:
            self.won = self.finished = True

    def _zone_outcome(self) -> None:
        if ZONE_RECT.contains(self.player):
            self.zone_pct = min(1.0, self.zone_pct + self.dt / ZONE_SECONDS)
            if self.zone_pct >= 1.0:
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
            for spot in ([580.0, 360.0], [640.0, 306.0], [700.0, 360.0]):
                if spot not in self.gems:
                    self.gems.append(spot)
                    break

    # ---------- detections ----------
    def detect(self, frame=None):
        dets = [Detection(WALL, Rect(*w)) for w in WALLS]
        dets += [Detection(BUSH, Rect(*b)) for b in BUSHES]
        dets.append(Detection(PLAYER, _box(self.player, 46), 0.99))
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
    SPRITE = 46.0

    def __init__(self, detector, layout=DEFAULT_LAYOUT, width=FIELD_W, height=FIELD_H):
        self.detector = detector
        self.layout = layout
        self.width = width
        self.height = height
        self.buf = bytearray(width * height * 3)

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
    def _clear(self, x1, y1, x2, y2):
        x1, y1 = max(0, int(x1)), max(0, int(y1))
        x2, y2 = min(self.width, int(x2)), min(self.height, int(y2))
        if x2 <= x1 or y2 <= y1:
            return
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
        for zone in (self.layout.ammo or ()):
            self._clear(*zone.pixels(self.width, self.height))
        if self.layout.super:
            self._clear(*self.layout.super.pixels(self.width, self.height))
        if self.layout.clock:
            self._clear(*self.layout.clock.pixels(self.width, self.height))

    def _bar(self, d):
        cx, cy = d.player
        full = int(self.SPRITE * 0.92)
        width = int(full * d.hp)
        color = self.GREEN if d.hp > 0.30 else self.RED
        self._fill(cx - width // 2, cy - 34, cx - width // 2 + width, cy - 29, color)

    def _enemy_bars(self, d):
        # Enemies get the same thin bar over the head the player has, because
        # that is what the game draws and what read_overhead looks for.
        full = int(44 * 0.92)
        for i, (cx, cy) in enumerate(d.enemies):
            if d.enemy_dead[i] > 0.0:
                continue
            hp = max(0.0, d.enemy_hp[i])
            width = int(full * hp)
            color = self.GREEN if hp > 0.30 else self.RED
            self._fill(cx - width // 2, cy - 32, cx - width // 2 + width, cy - 26, color)

    def _ammo(self, d):
        # The game draws the three pips under the health bar, sharing its
        # width; the reader looks for exactly that, so the fake HUD does too.
        cx, cy = d.player
        full = int(self.SPRITE * 0.92)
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
        x1, y1, x2, y2 = self.layout.super.pixels(self.width, self.height)
        cx = (x1 + x2) / 2
        cy = (y1 + y2) / 2
        radius = min(x2 - x1, y2 - y1) * 0.42
        for i in range(int(round(d.super_charge * 24))):
            angle = -math.pi / 2 + 2 * math.pi * (i + 0.5) / 24
            x = int(cx + math.cos(angle) * radius)
            y = int(cy + math.sin(angle) * radius)
            self._fill(x - 3, y - 3, x + 4, y + 4, self.GOLD)

    def _clock(self, d):
        if not self.layout.clock:
            return
        x1, y1, x2, y2 = self.layout.clock.pixels(self.width, self.height)
        total = max(0, int(d.clock))
        text = "%d:%02d" % (total // 60, total % 60)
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
