"""Playstyle sandbox.

A playstyle is a plain Python file. It runs from scratch on every frame with
`__builtins__ = {}`: no imports, no files, no network, no reflection. It reads
a fixed set of globals and must set `movement`. The source is checked with
`check_source` before it is compiled: no imports, no private or dunder
attributes and no name that reaches them, so a dunder really is a dunder.

The contract is deliberately the same one the paid client uses, so existing
`.pyla` files run unchanged.
"""
from __future__ import annotations

import ast
import json
from dataclasses import dataclass, field

MAX_JOY = 75.0

# The exact builtins the paid client makes available. Kept deliberately small,
# so a playstyle still cannot import, open a file or reach the network. `bool`
# is here because the 1.1 playstyles call it; a name that is missing is a
# NameError on every frame, which is a frozen brawler and not a failed branch.
SAFE_BUILTINS = {
    "abs": abs, "min": min, "max": max, "sum": sum, "round": round,
    "len": len, "range": range, "zip": zip, "map": map,
    "int": int, "float": float, "str": str, "bool": bool,
    "list": list, "tuple": tuple, "dict": dict, "set": set,
    "enumerate": enumerate, "sorted": sorted, "any": any, "all": all,
    "print": print,
    "Exception": Exception,
}


class PlaystyleError(ValueError):
    """An unsafe or unreadable playstyle; a ValueError so `--arm` reports it."""


# A playstyle runs with `__builtins__ = {}`, but attribute access is still
# Python's: `(1).__class__.__mro__` reaches `object` and from there any open
# module, so the source has to be checked before it is compiled, the way the
# paid client checks it with `is_safe_ast`.
UNSAFE_NAMES = {
    "eval", "exec", "compile", "getattr", "setattr", "delattr",
    "__import__", "open", "globals", "locals", "vars", "breakpoint",
}

# Reflection also has these doors: `"{0.__class__}".format(())` reads a real
# class, and a while loop with no break is a frame that never ends.
UNSAFE_ATTRS = {"format", "format_map"}


def _always_true(test) -> bool:
    if isinstance(test, ast.Constant):
        return bool(test.value)
    return isinstance(test, ast.Name) and test.id == "True"


def check_source(source: str, path: str = "<playstyle>") -> tuple[bool, str]:
    """(safe, why) for a playstyle's source, before it is ever compiled.

    The rules are the paid client's: no imports, no private or dunder
    attributes, no `format`/`format_map`, no unbounded `while`, and none of
    the names that reach them (`getattr` and friends).
    """
    safe, why, _line = check_source_detail(source, path)
    return safe, why


def check_source_detail(source: str, path: str = "<playstyle>"):
    """(safe, why, source_line) for the first unsafe node or syntax error."""
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as error:
        return False, "syntax error: %s" % (error,), error.lineno or 1
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 1)
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                return False, "attribute %r is private" % (node.attr,), line
            if node.attr in UNSAFE_ATTRS:
                return False, "attribute %r reaches classes" % (node.attr,), line
        elif isinstance(node, ast.While) and _always_true(node.test):
            if not any(isinstance(inner, ast.Break) for inner in ast.walk(node)):
                return False, "a while with no break has no frame budget", line
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            return False, "imports are not allowed", line
        elif isinstance(node, ast.Name) and node.id in UNSAFE_NAMES:
            return False, "%r is not allowed" % (node.id,), line
    return True, "", 0


@dataclass
class Playstyle:
    path: str
    name: str = "unnamed"
    description: str = ""
    options: dict = field(default_factory=dict)
    playstyle_id: str = ""
    parameters: dict = field(default_factory=dict)
    # The header's own targeting, so a caller does not have to parse the file
    # again (or read the raw JSON) to know which brawlers or modes it wants.
    brawlers: list = field(default_factory=lambda: ["all"])
    gamemodes: list = field(default_factory=lambda: ["all"])
    # The API generation the file was written for: `"pyla": "1.0"` in the
    # optional JSON header. A file without it is 1.1, the current units.
    api_version: str = "1.1"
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
    """Read a playstyle file: a validated JSON header and Python body."""
    from .pyla import PylaError, parse_file

    try:
        document = parse_file(path)
    except PylaError as error:
        # Keep the public exception type the app and `--arm` already handle;
        # the message carries the path, line, field and expected value.
        raise PlaystyleError(str(error)) from error
    song = Playstyle(
        path=path,
        name=document.name,
        description=document.description,
        options=document.options or {},
        api_version=document.api_version,
        playstyle_id=document.id,
        parameters=document.parameters,
        brawlers=list(document.brawlers or ["all"]),
        gamemodes=list(document.gamemodes or ["all"]),
    )
    song.code = compile(document.body, path, "exec")
    return song
