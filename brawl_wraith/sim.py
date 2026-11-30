"""Synthetic match.

No emulator, no model, no screen: this module produces the same detections a
detector would, from a tiny simulation that reacts to the bot's own movement.
It exists so the app and the whole pipeline can be exercised and watched.
"""
from __future__ import annotations

import math

from .geometry import Rect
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
        self.enemy_base = [[300.0, 300.0], [980.0, 330.0]]
        self.enemies = [list(p) for p in self.enemy_base]
        self.goals = 0

    # ---------- simulation ----------
    def advance(self, movement, attacked: bool = False) -> None:
        mx, my = movement
        mag = math.hypot(mx, my)
        if mag > 1e-6:
            self.heading = (mx / mag, my / mag)
            step = min(1.0, mag / 75.0) * self.SPEED * self.dt
            self.player[0] += self.heading[0] * step
            self.player[1] += self.heading[1] * step
        self.player[0] = _clamp(self.player[0], 36, self.width - 36)
        self.player[1] = _clamp(self.player[1], 96, self.height - 40)

        self.t += self.dt
        for i, base in enumerate(self.enemy_base):
            self.enemies[i][0] = base[0]
            self.enemies[i][1] = _clamp(base[1] + math.sin(self.t * 0.9 + i) * 46.0, 120, self.height - 80)

        if self.kind in ("ball", "score"):
            self._ball_step(attacked)
        if self.goal_time > 0:
            self.goal_time = max(0.0, self.goal_time - self.dt)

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
            self.ball = [self.player[0] + self.heading[0] * 46,
                         self.player[1] + self.heading[1] * 46]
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

    # ---------- detections ----------
    def detect(self, frame=None):
        dets = [Detection(WALL, Rect(*w)) for w in WALLS]
        dets += [Detection(BUSH, Rect(*b)) for b in BUSHES]
        dets.append(Detection(PLAYER, _box(self.player, 46), 0.99))
        for p in self.enemies:
            dets.append(Detection(ENEMY, _box(p, 44), 0.93))

        if self.kind in ("ball", "score"):
            dets.append(Detection(BALL, _box(self.ball, 26), 0.97))
        elif self.kind == "gems":
            for dx, dy in ((-60, 0), (0, -54), (60, 0)):
                dets.append(Detection(GEM, _box((640 + dx, 360 + dy), 22), 0.9))
        elif self.kind == "safe":
            dets.append(Detection(SAFE, Rect(560, 96, 720, 150), 0.95))
            dets.append(Detection(SAFE, Rect(560, 570, 720, 624), 0.95))
        elif self.kind == "zone":
            dets.append(Detection(ZONE, Rect(540, 260, 740, 460), 0.95))
        return dets


def _box(center, size):
    half = size / 2.0
    return Rect(center[0] - half, center[1] - half, center[0] + half, center[1] + half)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))
