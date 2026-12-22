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
import math
import sys
import time
from dataclasses import dataclass, field

MAX_JOY = 75.0

# One frame gets a small, fixed budget. A playstyle that loops forever or
# builds a huge constant is stopped instead of freezing the bot; the limits
# are generous for real playstyles (a frame is normally a few hundred lines
# and well under a millisecond).
FRAME_SECONDS = 0.05
FRAME_LINES = 20000
MAX_RANGE = 100000
MAX_CONST_BITS = 4096
MAX_SEQUENCE = 100000


def _safe_range(*args):
    """`range`, refusing a span too large to walk inside one frame."""
    result = range(*args)
    try:
        size = len(result)
    except OverflowError:
        raise ValueError("range is too large for one frame") from None
    if size > MAX_RANGE:
        raise ValueError("range is too large for one frame")
    return result


# The exact builtins the paid client makes available. Kept deliberately small,
# so a playstyle still cannot import, open a file or reach the network. `bool`
# is here because the 1.1 playstyles call it; a name that is missing is a
# NameError on every frame, which is a frozen brawler and not a failed branch.
SAFE_BUILTINS = {
    "abs": abs, "min": min, "max": max, "sum": sum, "round": round,
    "len": len, "range": _safe_range, "zip": zip, "map": map,
    "int": int, "float": float, "str": str, "bool": bool,
    "list": list, "tuple": tuple, "dict": dict, "set": set,
    "enumerate": enumerate, "sorted": sorted, "any": any, "all": all,
    "print": print,
    "Exception": Exception,
}


class PlaystyleError(ValueError):
    """An unsafe or unreadable playstyle; a ValueError so `--arm` reports it."""


class FrameBudgetExceeded(BaseException):
    """A frame ran past its line or wall-clock budget.

    It derives from BaseException so a playstyle's own `except Exception`
    cannot swallow the stop and keep looping.
    """


# A playstyle runs with `__builtins__ = {}`, but attribute access is still
# Python's: `(1).__class__.__mro__` reaches `object` and from there any open
# module, so the source has to be checked before it is compiled, the way the
# paid client checks it with `is_safe_ast`.
UNSAFE_NAMES = {
    "eval", "exec", "compile", "getattr", "setattr", "delattr",
    "__import__", "open", "globals", "locals", "vars", "breakpoint",
    "__del__",
}

# Reflection also has these doors: `"{0.__class__}".format(())` reads a real
# class, and a while loop with no break is a frame that never ends.
UNSAFE_ATTRS = {"format", "format_map", "mro"}

_TRY_NODES = (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)


class _TooLarge(Exception):
    """A constant expression that would cost too much to evaluate."""


def _const_number(node):
    """Evaluate a constant numeric expression with a size cap, or None.

    Only literals and arithmetic are folded; anything that depends on a name
    returns None. A result that would allocate or compute a huge integer
    raises `_TooLarge` instead of running the operation.
    """
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return int(node.value)
        if isinstance(node.value, (int, float)):
            return node.value
        return None
    if isinstance(node, ast.UnaryOp) and isinstance(
            node.op, (ast.UAdd, ast.USub, ast.Invert)):
        value = _const_number(node.operand)
        if value is None:
            return None
        if isinstance(node.op, ast.UAdd):
            return +value
        if isinstance(node.op, ast.USub):
            return -value
        return ~value if isinstance(value, int) else None
    if not isinstance(node, ast.BinOp):
        return None
    left = _const_number(node.left)
    right = _const_number(node.right)
    if left is None or right is None:
        return None
    try:
        if isinstance(node.op, ast.Add):
            value = left + right
        elif isinstance(node.op, ast.Sub):
            value = left - right
        elif isinstance(node.op, ast.Mult):
            if isinstance(left, int) and isinstance(right, int):
                if left.bit_length() + right.bit_length() > MAX_CONST_BITS:
                    raise _TooLarge()
            value = left * right
        elif isinstance(node.op, ast.Pow):
            if isinstance(right, (int, float)) and abs(right) > 1000:
                raise _TooLarge()
            if isinstance(left, int) and isinstance(right, int) and right > 0:
                if abs(left) > 1 and right * max(1, abs(left).bit_length()) > MAX_CONST_BITS:
                    raise _TooLarge()
            value = left ** right
        elif isinstance(node.op, ast.LShift):
            if isinstance(right, int) and right > MAX_CONST_BITS:
                raise _TooLarge()
            value = left << right
        elif isinstance(node.op, ast.RShift):
            value = left >> right
        elif isinstance(node.op, ast.FloorDiv):
            value = left // right
        elif isinstance(node.op, ast.Mod):
            value = left % right
        else:
            return None
    except (ArithmeticError, TypeError, ValueError):
        return None
    if isinstance(value, int) and value.bit_length() > MAX_CONST_BITS:
        raise _TooLarge()
    if isinstance(value, float) and (value != value or value in (
            float("inf"), float("-inf"))):
        raise _TooLarge()
    return value


def _sequence_literal(node) -> bool:
    return isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)) or (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (str, bytes, bytearray)))


def _binop_problem(node):
    """Why a constant or repeated BinOp is too large, or '' when it is fine."""
    if isinstance(node.op, ast.Mult):
        for sequence, count_node in ((node.left, node.right),
                                     (node.right, node.left)):
            if _sequence_literal(sequence):
                count = _const_number(count_node)
                if isinstance(count, (int, float)) and count > MAX_SEQUENCE:
                    return "sequence repeat is too large for one frame"
    if isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Pow, ast.LShift,
                            ast.RShift, ast.FloorDiv, ast.Mod)):
        _const_number(node)
    return ""


def check_source(source: str, path: str = "<playstyle>") -> tuple[bool, str]:
    """(safe, why) for a playstyle's source, before it is ever compiled.

    The rules are the paid client's: no imports, no private or dunder
    attributes, no `format`/`format_map`, no `while` without a break, no
    oversized constant expression, and none of the names that reach them
    (`getattr` and friends).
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
        elif isinstance(node, ast.While):
            if not any(isinstance(inner, ast.Break) for inner in ast.walk(node)):
                return False, "a while with no break has no frame budget", line
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            return False, "with blocks are not allowed in a playstyle", line
        elif isinstance(node, _TRY_NODES) and node.finalbody:
            return False, "finally blocks are not allowed in a playstyle", line
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "__del__":
            return False, "__del__ is not allowed", line
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            return False, "imports are not allowed", line
        elif isinstance(node, ast.Name) and node.id in UNSAFE_NAMES:
            return False, "%r is not allowed" % (node.id,), line
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, int) and not isinstance(node.value, bool):
                if node.value.bit_length() > MAX_CONST_BITS:
                    return False, "integer constant is too large for one frame", line
            elif isinstance(node.value, (str, bytes, bytearray)):
                if len(node.value) > MAX_SEQUENCE:
                    return False, "text constant is too large for one frame", line
        elif isinstance(node, ast.BinOp):
            try:
                problem = _binop_problem(node)
            except _TooLarge:
                problem = "constant expression is too large for one frame"
            if problem:
                return False, problem, line
    return True, "", 0


class _BareExceptToException(ast.NodeTransformer):
    """Rewrite a bare `except:` to `except Exception:`.

    A bare handler catches BaseException too, so it would catch
    FrameBudgetExceeded and keep running after tracing was turned off.
    `Exception` is in SAFE_BUILTINS, so normal errors are still caught.
    """

    def visit_ExceptHandler(self, node):
        self.generic_visit(node)
        if node.type is None:
            node.type = ast.Name(id="Exception", ctx=ast.Load())
        return node


def compile_source(source: str, path: str = "<playstyle>", mode: str = "exec"):
    """Compile a checked playstyle body with bare `except:` made safe."""
    tree = ast.parse(source, filename=path)
    tree = _BareExceptToException().visit(tree)
    ast.fix_missing_locations(tree)
    return compile(tree, path, mode)


def run_with_budget(code, globals_, seconds: float | None = None,
                    lines: int | None = None) -> None:
    """Execute `code` in `globals_` with a line and wall-clock budget.

    `sys.settrace` counts line events in the playstyle and in any Python
    helper it calls. The previous trace function (a debugger or coverage)
    is restored even when the budget stops the frame.
    """
    seconds = FRAME_SECONDS if seconds is None else float(seconds)
    lines = FRAME_LINES if lines is None else int(lines)
    state = [0]
    exceeded = []
    deadline = time.monotonic() + seconds

    def trace(frame, event, arg):
        if event == "line":
            state[0] += 1
            if state[0] > lines:
                message = "frame exceeded %d lines" % lines
                exceeded.append(message)
                raise FrameBudgetExceeded(message)
            if state[0] % 64 == 0 and time.monotonic() > deadline:
                message = "frame exceeded %.0f ms" % (seconds * 1000.0)
                exceeded.append(message)
                raise FrameBudgetExceeded(message)
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        exec(code, globals_)
    finally:
        sys.settrace(previous)
    if exceeded:
        raise FrameBudgetExceeded(exceeded[0])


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
            run_with_budget(self.code, globals_)
        except FrameBudgetExceeded as exc:
            self.exceptions += 1
            self.last_error = "FrameBudgetExceeded: %s" % exc
            return (0.0, 0.0)
        except Exception as exc:  # the frame must never crash the loop
            self.exceptions += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            return (0.0, 0.0)
        movement = globals_.get("movement")
        return validate_movement(movement)


def validate_movement(movement) -> tuple[float, float]:
    if not isinstance(movement, (tuple, list)) or len(movement) != 2:
        return (0.0, 0.0)
    if any(isinstance(value, bool) for value in movement):
        return (0.0, 0.0)
    try:
        x = float(movement[0])
        y = float(movement[1])
    except (TypeError, ValueError):
        return (0.0, 0.0)
    if not (math.isfinite(x) and math.isfinite(y)):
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
    song.code = compile_source(document.body, path)
    return song
