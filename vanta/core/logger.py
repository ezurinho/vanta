"""Match logging.

One JSON object per frame, one file per match. The point is not telemetry: it
is being able to replay a bad decision offline, exactly like the Pyla logs this
project's playstyles were tuned on.
"""
from __future__ import annotations

import json
import os
import time

# One list for the last line's fields: the writer and the index agree.
END_FIELDS = ("mode", "brawler", "result", "goals", "kills", "deaths",
              "frames", "failed", "damage")

# The file holds one line for every three frames: the index needs the rate
# to read an older log that carries no record.
FRAMES_PER_LINE = 3


class MatchLogger:
    def __init__(self, directory: str = "logs", mode: str = "brawl_ball", prefix: str | None = None):
        os.makedirs(directory, exist_ok=True)
        stamp = time.strftime("%Y%m%dT%H%M%S")
        self.path = os.path.join(directory, "%s_%s.jsonl" % (prefix or stamp, mode))
        self._fh = open(self.path, "a", encoding="utf-8")
        self.frames = 0

    def frame(self, world, movement, mode: str, extra: dict | None = None) -> None:
        record = {
            "t": round(time.time(), 4),
            "mode": mode,
            "player": list(world.player_pos) if world.player_pos else None,
            "hp": world.player_hp,
            "ammo": world.ammo,
            "enemies": [list(e.center) for e in world.enemies],
            "teammates": [list(m.center) for m in world.teammates],
            "ball": list(world.ball) if world.ball else None,
            "gems": [list(g.center) for g in world.gems],
            "walls": len(world.walls),
            "move": [round(float(movement[0]), 2), round(float(movement[1]), 2)],
        }
        if extra:
            record.update(extra)
        self._fh.write(json.dumps(record, separators=(",", ":")) + "\n")
        self._fh.flush()
        self.frames += 1

    def close(self, summary: dict | None = None) -> None:
        """Write how the session went, then close: the record outlives it."""
        if summary is not None:
            record = {"t": round(time.time(), 4), "end": True}
            for key in END_FIELDS:
                record[key] = summary.get(key)
            try:
                self._fh.write(json.dumps(record, separators=(",", ":")) + "\n")
                self._fh.flush()
            except (OSError, ValueError):
                pass
        try:
            self._fh.close()
        except ValueError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def read(path: str):
    """Yield every frame of a log, skipping torn lines."""
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue
