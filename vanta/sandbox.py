"""Playstyle sandbox.

A playstyle is a plain Python file. It runs from scratch on every frame with
`__builtins__ = {}`: no imports, no files, no network, no reflection. It reads
a fixed set of globals and must set `movement`.

The contract is deliberately the same one the paid client uses, so existing
`.pyla` files run unchanged.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

MAX_JOY = 75.0

# The exact builtins the paid client makes available. Kept deliberately small
# and identical, so a playstyle written here runs there and vice versa. Note
# that `bool` is NOT here: the paid engine does not define it either, and code
# that uses it dies with NameError on every frame.
SAFE_BUILTINS = {
    "abs": abs, "min": min, "max": max, "sum": sum, "round": round,
    "len": len, "range": range, "zip": zip, "map": map,
    "int": int, "float": float, "str": str, "print": print,
    "Exception": Exception,
}


class PlaystyleError(Exception):
    pass


@dataclass
class Playstyle:
    path: str
    name: str = "unnamed"
    description: str = ""
    options: dict = field(default_factory=dict)
    code: object = None
    frames: int = 0
    exceptions: int = 0
    last_error: str | None = None

    def run(self, api_globals: dict) -> tuple[float, float]:
        """Execute one frame and return a validated joystick vector."""
        globals_ = dict(api_globals)
        globals_["__builtins__"] = dict(SAFE_BUILTINS)
        self.frames += 1
        try:
            exec(self.code, globals_)
        except Exception as exc:  # the frame must never crash the loop
            self.exceptions += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            return (0.0, 0.0)
        movement = globals_.get("movement")
        return validate_movement(movement)


def validate_movement(movement) -> tuple[float, float]:
    if not isinstance(movement, (tuple, list)) or len(movement) != 2:
        return (0.0, 0.0)
    try:
        x = float(movement[0])
        y = float(movement[1])
    except (TypeError, ValueError):
        return (0.0, 0.0)
    if x != x or y != y:  # NaN
        return (0.0, 0.0)
    return (max(-MAX_JOY, min(MAX_JOY, x)), max(-MAX_JOY, min(MAX_JOY, y)))


def read_meta(path: str) -> tuple[dict, str]:
    """The optional JSON header line and the code after it, without compiling.

    The app lists playstyles by this alone: reading a folder must not execute
    anything, and a file with a broken body still has a name and a description.
    """
    with open(path, encoding="utf-8") as fh:
        first = fh.readline()
        rest = fh.read()
    meta = {}
    if first.lstrip().startswith("{"):
        try:
            meta = json.loads(first)
        except ValueError:
            rest = first + rest
    else:
        rest = first + rest
    if not isinstance(meta, dict):
        meta = {}
    return meta, rest


def load(path: str) -> Playstyle:
    """Read a playstyle file: an optional JSON header line, then the code."""
    meta, rest = read_meta(path)
    song = Playstyle(
        path=path,
        name=str(meta.get("name", "unnamed")),
        description=str(meta.get("description", "")),
        options=meta.get("options") or {},
    )
    song.code = compile(rest, path, "exec")
    return song
