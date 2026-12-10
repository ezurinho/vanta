"""The match-start gate for a real farm run.

The old gate asked for three health bars in five consecutive frames.  Enemies
hide behind walls, bushes and their own health numbers, so a real match rarely
shows three bars at once even when the bot can fight.  The gate is now:

* the player's own bar is read;
* the attack button is ready (its ring is lit).

Both must hold for five consecutive frames.  An enemy bar is evidence that a
target is visible, but it is not required by default: a real spawn can show
the player bar and a lit attack ring with no enemy bar for the whole warmup,
and the old rule then refused to arm a route the input could already play.
`require_enemy=True` keeps the strict rule for callers that want it.
"""
from __future__ import annotations

from dataclasses import dataclass

from .screenvision import find_enemy_bars, find_player_bar

# The same normalized anchor the 720p calibration uses.  The gate reads the
# ring, not a tap point; a missing or grey button fails the frame.
ATTACK = (0.805, 0.785)
ATTACK_RADIUS = 0.080
ATTACK_LIT = 110.0
NEED = 5


@dataclass
class GateFrame:
    player: bool
    attack: bool
    enemy: bool
    enemies: int = 0
    brightness: float = 0.0

    @property
    def passed(self) -> bool:
        return self.player and self.attack and self.enemy


def attack_brightness(frame, point=ATTACK, radius=ATTACK_RADIUS) -> float:
    """Mean maximum channel on the attack ring."""
    import numpy as np

    height, width = frame.shape[:2]
    angles = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    xs = ((point[0] + np.cos(angles) * radius) * width).astype(int)
    ys = ((point[1] + np.sin(angles) * radius) * height).astype(int)
    xs = np.clip(xs, 0, width - 1)
    ys = np.clip(ys, 0, height - 1)
    return float(frame[ys, xs].max(axis=1).mean())


def read_frame(frame) -> GateFrame:
    """One frame: own bar, ready attack ring and at least one enemy bar."""
    height, width = frame.shape[:2]
    # The prewarm must use the same fine player pass the live stage uses;
    # the old half-scale pick missed the thin Showdown bar and the gate
    # refused a real match.
    player = find_player_bar(frame, width, height)
    # One owner for the gate's enemy evidence: the wider red pass.  Merging
    # it with the legacy enemy list counted the same body twice and let the
    # scoreboard pips reach the gate (11 enemies on a 3v3 frame).
    enemies = find_enemy_bars(frame)
    brightness = attack_brightness(frame)
    return GateFrame(player is not None, brightness >= ATTACK_LIT,
                     bool(enemies), len(enemies), round(brightness, 1))


def consecutive(frames, need: int = NEED,
                require_enemy: bool = False) -> dict:
    """Gate a sequence; return the best streak and the first five readings.

    A frame passes with the own bar and the lit attack ring.  The enemy bar is
    a requirement only when `require_enemy` is true.
    """
    readings = [read_frame(frame) for frame in frames]

    def ok(item) -> bool:
        return bool(item.player and item.attack
                    and (item.enemy or not require_enemy))

    best = streak = 0
    for reading in readings:
        streak = streak + 1 if ok(reading) else 0
        best = max(best, streak)
    passed = best >= need
    start = 0
    for index in range(0, max(0, len(readings) - need + 1)):
        if all(ok(item) for item in readings[index:index + need]):
            start = index
            break
    return {
        "passed": passed,
        "need": need,
        "require_enemy": bool(require_enemy),
        "enemy_seen": any(item.enemy for item in readings),
        "best_streak": best,
        "frames": len(readings),
        "window": [
            {"player": item.player, "attack": item.attack,
             "enemy": item.enemy, "enemies": item.enemies,
             "brightness": item.brightness}
            for item in readings[start:start + need]
        ],
        "readings": [
            {"player": item.player, "attack": item.attack,
             "enemy": item.enemy, "enemies": item.enemies,
             "brightness": item.brightness}
            for item in readings
        ],
    }
