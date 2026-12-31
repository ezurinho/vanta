"""The repo agent: observe, decide, act and learn on VANTA's own checks.

No LLM and no chatbot. One cycle reads the repository's real signals, ranks
safe actions with rules, applies the best one and saves the outcome in
`.agent/memory.json`. An action that fails twice on the same context is left
alone for a cooldown that doubles on each failed retry; a success clears the
block. The score blends the all-time Laplace rate, the newest outcomes, the
rate for that context, a time-decayed context rate and the kind's decayed
rate, minus a small penalty for a live failure streak, so the agent learns
faster, reacts to stale evidence and does not punish a clean context for
another context's failures. The memory check
compares saved stats with the history rows and rebuilds them when they drift;
the release notes, README and release workflow checks keep the six release
assets named and published.
When the top action already
has enough tries, a UCB bonus picks the most promising close action to try
once so its real rate can be learned; a fading top kind lowers the close
threshold so a close alternative can be tried sooner, and a blocked top
action falls back to the best UCB score too. Status shows the trend between
the recent and all-time rates, per-context confidence, decayed rate and
blocks ready to retry. Expired blocks are dropped by memory compaction.

Every repo shares the same interface: `observe`, `decide`, `act`, `learn`,
`run_cycle` and `status`.

Nothing here imports Tk, captures a frame or opens a window. Every helper
process runs hidden (`hidden_kwargs`).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import safefile
from .input import hidden_kwargs

MEMORY_REL = ".agent/memory.json"
TESTS_CACHE_REL = ".agent/tests-cache.json"
HISTORY_CAP = 200
BLOCK_AFTER = 2
BLOCK_COOLDOWN_S = 7 * 24 * 3600
RECENT_WINDOW = 8
DECAY_HALF_LIFE_DAYS = 7
EXPLORE_AFTER = 4
EXPLORE_RATIO = 0.6
EXPLORE_DOWN_RATIO = 0.5
UCB_WEIGHT = 0.06
TREND_EPSILON = 0.05
COOLDOWN_BACKOFF_CAP = 4
GIT_LOG_LIMIT = 50
CACHE_MAX_AGE_S = 7 * 24 * 3600
RELEASE_WORKFLOW_REL = ".github/workflows/windows-release.yml"
AGENT_IGNORES = (
    ".agent/tests-cache.json",
    ".agent/memory.archive-*.json",
    ".agent/memory.corrupt-*.json",
    ".agent/*.tmp",
)
BROAD_AGENT_IGNORES = (".agent", ".agent/", ".agent/*", ".agent/**", ".agent/*.json")
INSTALLER_MODULES = {
    "numpy": "numpy",
    "psutil": "psutil",
    "onnxruntime": "onnxruntime",
    "mss": "mss",
    "opencv-python": "cv2",
    "pillow": "PIL",
}
LIGHT_TESTS = ("tests.test_release_doc", "tests.test_readme_flags", "tests.test_brand")
LIGHT_COMMAND = "python -m unittest -q " + " ".join(LIGHT_TESTS)
DOCS = ("README.md", "docs/ARCHITECTURE.md", "docs/QUALITY.md", "docs/FEATURES.md")
README_SOURCES = (
    "vanta/__main__.py",
    "vanta/core/live.py",
    "vanta/core/setup.py",
    "vanta/core/doctor.py",
    "vanta/core/capture.py",
    "vanta/core/pipeline_bench.py",
    "vanta/pyla.py",
    "vanta/gui.py",
    "vanta/core/draft_cli.py",
    "vanta/core/compare.py",
    "vanta/core/plan_cli.py",
    "vanta/core/backup_cli.py",
    "vanta/core/brief_cli.py",
    "vanta/core/agent_cli.py",
)
SUBCOMMAND_SOURCES = ("vanta/pyla.py",)
SOURCE_COMMANDS = {
    "vanta/__main__.py": "python -m vanta",
    "vanta/core/live.py": "python -m vanta.live",
    "vanta/gui.py": "python -m vanta.gui",
    "vanta/core/setup.py": "setup",
    "vanta/core/doctor.py": "doctor",
    "vanta/core/capture.py": "capture",
    "vanta/core/pipeline_bench.py": "bench",
    "vanta/pyla.py": "pyla",
    "vanta/core/draft_cli.py": "draft",
    "vanta/core/compare.py": "compare",
    "vanta/core/plan_cli.py": "plan",
    "vanta/core/backup_cli.py": "backup",
    "vanta/core/brief_cli.py": "brief",
    "vanta/core/agent_cli.py": "agent",
}

_PYPROJECT_VERSION = re.compile(r'^version\s*=\s*"(\d+\.\d+\.\d+)"', re.MULTILINE)
_DUNDER_VERSION = re.compile(r'__version__\s*=\s*"(\d+\.\d+\.\d+)"')
_README_BADGE = re.compile(r"badge/Download-VANTA%20(\d+\.\d+\.\d+)-")
_README_SETUP = re.compile(r"releases/latest/download/VANTA-Setup-(\d+\.\d+\.\d+)\.exe")
_INSTALL_BLOCK = re.compile(r"^## Install\n.*?(?=^## )", re.MULTILINE | re.DOTALL)
_SETUP_EXE = re.compile(r"`VANTA-Setup-(\d+\.\d+\.\d+)\.exe`")
_SECURITY = re.compile(r"currently `v(\d+\.\d+\.\d+)`")
_RELEASES_CURRENT = re.compile(r"The current release\s+is \*\*v(\d+\.\d+\.\d+)\*\*")
_RELEASES_ROW = re.compile(r"^\| (v\d+\.\d+\.\d+) \| `([0-9a-f]{12})` \| (.+?) \|$", re.MULTILINE)
_NOTES_HEADING = re.compile(r"^# VANTA (\d+\.\d+\.\d+)$", re.MULTILINE)
_README_RELEASE = re.compile(r"^Release \[(\d+\.\d+\.\d+)\]", re.MULTILINE)

_TESTS_RE = re.compile(r"(?<![\d,.])(\d[\d,]*)[- ]tests?\b")
_HEADLESS_AFTER = re.compile(
    r"(headless\s+(?:(?:slice|suite)\s*)?(?:is\s+|of\s+)?(?:now\s+)?\(?)(\d[\d,]*)")
_HEADLESS_BEFORE = re.compile(r"(\d[\d,]*) headless\b")
_WINDOW_RE = re.compile(r"(\d[\d,]*) Tk-window")
_RAN_RE = re.compile(r"Ran (\d+) tests? in ")
_FAILED_RE = re.compile(r"FAILED \(([^)]*)\)")
_OK_RE = re.compile(r"(?m)^OK(?:\s*\(([^)]*)\))?\s*$")

_TOOL_CACHE: dict = {}
_REMOTE_CACHE: dict = {}


def default_root() -> str:
    """The checkout root: `VANTA_AGENT_ROOT` when set, else this repo."""
    env = os.environ.get("VANTA_AGENT_ROOT")
    if env:
        return os.path.abspath(env)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def memory_path(root=None) -> str:
    return os.path.join(os.path.abspath(root or default_root()), ".agent", "memory.json")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _utc_after(seconds) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=float(seconds))).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _age_seconds(timestamp) -> float | None:
    if not isinstance(timestamp, str):
        return None
    try:
        then = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return max(0.0, (datetime.now(timezone.utc) - then).total_seconds())


def _read(root, relative, cache=None):
    """Read one file; a per-cycle `cache` dict reads each path once."""
    if isinstance(cache, dict) and relative in cache:
        return cache[relative]
    try:
        with open(os.path.join(root, relative), encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        text = None
    if isinstance(cache, dict):
        cache[relative] = text
    return text


def _newline_of(path: str) -> str:
    try:
        with open(path, "rb") as handle:
            raw = handle.read(4096)
        return "\r\n" if b"\r\n" in raw else "\n"
    except OSError:
        return "\n"


def _write(root, relative, text):
    path = os.path.join(root, relative)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    newline = _newline_of(path)
    body = text.replace("\r\n", "\n")
    if newline != "\n":
        body = body.replace("\n", newline)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(body)


def _load_tool(root, relative, module_name=None):
    path = os.path.join(root, relative)
    if not os.path.isfile(path):
        path = os.path.join(default_root(), relative)
    key = (os.path.abspath(path), module_name or os.path.basename(path))
    if key in _TOOL_CACHE:
        return _TOOL_CACHE[key]
    name = "vanta_agent_" + (module_name or os.path.splitext(os.path.basename(path))[0])
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load %s" % relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _TOOL_CACHE[key] = module
    return module


# --------------------------------------------------------------------------- #
# memory
# --------------------------------------------------------------------------- #


def empty_memory() -> dict:
    return {"version": 1, "stats": {}, "blocked": [], "history": []}


def _valid_memory(data) -> bool:
    if not isinstance(data, dict) or data.get("version") != 1:
        return False
    stats = data.get("stats")
    blocked = data.get("blocked")
    history = data.get("history")
    if not isinstance(stats, dict) or not isinstance(blocked, list) or not isinstance(history, list):
        return False
    for row in stats.values():
        if not isinstance(row, dict):
            return False
        for key in ("wins", "losses", "tries"):
            value = row.get(key, 0)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                return False
        for key in ("streak", "best_streak"):
            if key in row:
                value = row[key]
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    return False
        contexts = row.get("contexts")
        if contexts is not None:
            if not isinstance(contexts, dict):
                return False
            for ctx in contexts.values():
                if not isinstance(ctx, dict):
                    return False
                for key in ("wins", "losses", "tries"):
                    value = ctx.get(key, 0)
                    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                        return False
                if "streak" in ctx:
                    value = ctx["streak"]
                    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                        return False
    for row in blocked:
        if not isinstance(row, dict) or not isinstance(row.get("kind"), str):
            return False
        if not isinstance(row.get("context"), str):
            return False
        failures = row.get("failures")
        if not isinstance(failures, int) or isinstance(failures, bool):
            return False
    for row in history:
        if not isinstance(row, dict) or not isinstance(row.get("kind"), str):
            return False
    return True


def load_memory(root=None):
    """Read `.agent/memory.json` without writing anything; `(memory, state)`."""
    path = memory_path(root)
    if not os.path.exists(path):
        return empty_memory(), "missing"
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return empty_memory(), "corrupt"
    if not _valid_memory(data):
        return empty_memory(), "corrupt"
    data.setdefault("stats", {})
    data.setdefault("blocked", [])
    data.setdefault("history", [])
    return data, "ok"


def _save_memory(base, memory) -> bool:
    try:
        safefile.write_json(memory_path(base), memory, backup=False)
        return True
    except OSError:
        return False


def _laplace(wins, losses) -> float:
    return (int(wins) + 1) / (int(wins) + int(losses) + 2)


def rate(kind, memory) -> float:
    """Laplace-prior success rate of one action kind: starts at 0.5."""
    row = (memory.get("stats") or {}).get(kind) if isinstance(memory, dict) else None
    if not isinstance(row, dict):
        return 0.5
    wins = int(row.get("wins", 0) or 0)
    losses = int(row.get("losses", 0) or 0)
    return _laplace(wins, losses)


def recent_rate(kind, memory, window=RECENT_WINDOW) -> float:
    """Laplace rate over the newest `window` outcomes of one kind.

    Old wins and losses fall out of the window, so a kind that stopped
    working loses its high rate faster than the all-time Laplace rate does.
    """
    history = memory.get("history") if isinstance(memory, dict) else None
    if isinstance(history, list):
        rows = [row for row in history if isinstance(row, dict) and row.get("kind") == kind]
        if rows:
            recent = rows[-max(1, int(window)):]
            wins = sum(1 for row in recent if row.get("ok"))
            return _laplace(wins, len(recent) - wins)
    return rate(kind, memory)


def _weighted_laplace(rows, half_life_days=DECAY_HALF_LIFE_DAYS) -> float:
    half = max(0.001, float(half_life_days))
    weighted_wins = 0.0
    weighted_losses = 0.0
    for row in rows:
        age = _age_seconds(row.get("ts"))
        days = int(age // 86400.0) if age is not None else 0
        weight = 0.5 ** (days / half)
        if row.get("ok"):
            weighted_wins += weight
        else:
            weighted_losses += weight
    return (weighted_wins + 1.0) / (weighted_wins + weighted_losses + 2.0)


def decayed_rate(kind, memory, half_life_days=DECAY_HALF_LIFE_DAYS) -> float:
    """Time-weighted Laplace rate: older outcomes count less.

    Each outcome weighs `0.5 ** (whole_days / half_life_days)`, so today's
    outcomes keep full weight and a week-old outcome counts half. A row with
    no readable timestamp counts at full weight, so old memories keep meaning.
    """
    history = memory.get("history") if isinstance(memory, dict) else None
    if isinstance(history, list):
        rows = [row for row in history if isinstance(row, dict) and row.get("kind") == kind]
        if rows:
            return _weighted_laplace(rows, half_life_days)
    return rate(kind, memory)


def context_rate(kind, context, memory) -> float:
    """Laplace rate for one `(kind, context)` pair; 0.5 when it is new."""
    context = str(context or "")
    row = (memory.get("stats") or {}).get(kind) if isinstance(memory, dict) else None
    if isinstance(row, dict):
        contexts = row.get("contexts")
        if isinstance(contexts, dict):
            found = contexts.get(context)
            if isinstance(found, dict):
                return _laplace(found.get("wins", 0), found.get("losses", 0))
            return 0.5
    history = memory.get("history") if isinstance(memory, dict) else None
    if isinstance(history, list):
        outcomes = [bool(entry.get("ok")) for entry in history
                    if isinstance(entry, dict) and entry.get("kind") == kind
                    and str(entry.get("context") or "") == context]
        if outcomes:
            wins = sum(1 for ok in outcomes if ok)
            return _laplace(wins, len(outcomes) - wins)
    return 0.5


def context_decayed_rate(kind, context, memory, half_life_days=DECAY_HALF_LIFE_DAYS) -> float:
    """Time-weighted Laplace rate for one `(kind, context)` pair.

    Older outcomes in that context count less with the same half life as
    `decayed_rate`, so a clean context stays clean while a stale failure
    fades out. A new context starts at 0.5.
    """
    context = str(context or "")
    history = memory.get("history") if isinstance(memory, dict) else None
    if isinstance(history, list):
        rows = [row for row in history if isinstance(row, dict)
                and row.get("kind") == kind and str(row.get("context") or "") == context]
        if rows:
            return _weighted_laplace(rows, half_life_days)
    return context_rate(kind, context, memory)


def _context_streak(kind, context, memory) -> int:
    context = str(context or "")
    row = (memory.get("stats") or {}).get(kind) if isinstance(memory, dict) else None
    if isinstance(row, dict):
        contexts = row.get("contexts")
        if isinstance(contexts, dict):
            found = contexts.get(context)
            if isinstance(found, dict):
                return int(found.get("streak", 0) or 0)
    history = memory.get("history") if isinstance(memory, dict) else None
    streak = 0
    if isinstance(history, list):
        for entry in reversed(history):
            if not isinstance(entry, dict):
                continue
            if entry.get("kind") != kind or str(entry.get("context") or "") != context:
                continue
            if entry.get("ok"):
                break
            streak += 1
    return streak


def streak_penalty(kind, context, memory) -> float:
    """Small score penalty for a live failure streak; a success resets it."""
    return min(0.15, 0.05 * _context_streak(kind, context, memory))


def effective_rate(kind, context, memory) -> float:
    """Blend the kind rate, newest outcomes, context rates and decayed rate.

    With one context and at most `RECENT_WINDOW` outcomes from today and no
    live failure streak the values are the same, so the score matches the
    shared Laplace formula exactly. A live failure streak subtracts a small
    `streak_penalty` and a success clears it.
    """
    blend = (0.35 * rate(kind, memory) + 0.2 * recent_rate(kind, memory)
             + 0.15 * context_rate(kind, context, memory)
             + 0.15 * context_decayed_rate(kind, context, memory)
             + 0.15 * decayed_rate(kind, memory))
    return round(max(0.0, blend - streak_penalty(kind, context, memory)), 10)


def confidence(kind, memory) -> float:
    """How much evidence the kind has: `tries / (tries + 2)` from 0 to 1."""
    row = (memory.get("stats") or {}).get(kind) if isinstance(memory, dict) else None
    tries = int(row.get("tries", 0) or 0) if isinstance(row, dict) else 0
    return tries / (tries + 2) if tries else 0.0


def confidence_level(tries) -> str:
    tries = int(tries or 0)
    if tries <= 0:
        return "none"
    if tries == 1:
        return "low"
    if tries < 5:
        return "medium"
    return "high"


def hit_rate(memory) -> float:
    stats = (memory.get("stats") or {}) if isinstance(memory, dict) else {}
    wins = sum(int(row.get("wins", 0) or 0) for row in stats.values() if isinstance(row, dict))
    tries = sum(int(row.get("tries", 0) or 0) for row in stats.values() if isinstance(row, dict))
    return wins / tries if tries else 0.0


def _tries(kind, memory) -> int:
    row = (memory.get("stats") or {}).get(kind) if isinstance(memory, dict) else None
    return int(row.get("tries", 0) or 0) if isinstance(row, dict) else 0


def total_tries(memory) -> int:
    """Every try recorded across all action kinds."""
    stats = (memory.get("stats") or {}) if isinstance(memory, dict) else {}
    return sum(int(row.get("tries", 0) or 0) for row in stats.values()
               if isinstance(row, dict))


def ucb_bonus(kind, memory) -> float:
    """UCB1 uncertainty bonus: larger for kinds with fewer tries."""
    total = total_tries(memory)
    return math.sqrt(2.0 * math.log(total + 2) / (_tries(kind, memory) + 1))


def ucb_score(candidate, memory) -> float:
    """Candidate score plus a small UCB bonus weighted by its base priority."""
    if not isinstance(candidate, dict):
        return 0.0
    score = float(candidate.get("score") or 0.0)
    base = float(candidate.get("base") or 0.0)
    return score + UCB_WEIGHT * base * ucb_bonus(candidate.get("kind"), memory)


def trend_delta(kind, memory) -> float:
    """How far the newest outcomes moved from the all-time rate."""
    return round(recent_rate(kind, memory) - rate(kind, memory), 10)


def trend(kind, memory) -> str:
    """`up`, `down` or `steady` from the recent and all-time rates."""
    delta = trend_delta(kind, memory)
    if delta >= TREND_EPSILON:
        return "up"
    if delta <= -TREND_EPSILON:
        return "down"
    return "steady"


def explore_ratio(kind, memory) -> float:
    """Close-action ratio for exploration; lower when the kind trends down."""
    if trend(kind, memory) == "down":
        return EXPLORE_DOWN_RATIO
    return EXPLORE_RATIO


def cooldown_seconds(failures) -> int:
    """Cooldown for a blocked action: 7 days, doubled per failed retry, capped."""
    extra = max(0, int(failures or 0) - BLOCK_AFTER)
    return BLOCK_COOLDOWN_S * min(1 << extra, COOLDOWN_BACKOFF_CAP)


def _blocked_entry(memory, kind, context):
    for row in (memory.get("blocked") or []) if isinstance(memory, dict) else []:
        if (isinstance(row, dict) and row.get("kind") == kind
                and row.get("context") == context
                and int(row.get("failures", 0) or 0) >= BLOCK_AFTER):
            return row
    return None


def _parse_utc(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def cooldown_left(entry, now=None) -> float | None:
    """Seconds until a blocked action may be tried again; None means always blocked."""
    if not isinstance(entry, dict):
        return None
    since = _parse_utc(entry.get("since"))
    if since is None:
        return None
    current = _parse_utc(now) if isinstance(now, str) else now
    if not isinstance(current, datetime):
        current = datetime.now(timezone.utc)
    return max(0.0, cooldown_seconds(entry.get("failures"))
               - max(0.0, (current - since).total_seconds()))


def is_blocked(memory, kind, context, now=None) -> bool:
    entry = _blocked_entry(memory, kind, context)
    if entry is None:
        return False
    left = cooldown_left(entry, now)
    return left is None or left > 0


def _context_summary(contexts, kind=None, memory=None) -> dict:
    out = {}
    if not isinstance(contexts, dict):
        return out
    for context in sorted(contexts):
        row = contexts[context] if isinstance(contexts[context], dict) else {}
        w = int(row.get("wins", 0) or 0)
        losses = int(row.get("losses", 0) or 0)
        tries = int(row.get("tries", 0) or 0)
        if kind is not None and isinstance(memory, dict):
            decayed = round(context_decayed_rate(kind, context, memory), 4)
            penalty = round(streak_penalty(kind, context, memory), 4)
        else:
            decayed = round(_laplace(w, losses), 4)
            penalty = 0.0
        out[str(context)] = {
            "wins": w,
            "losses": losses,
            "tries": tries,
            "rate": round(_laplace(w, losses), 4),
            "decayed_rate": decayed,
            "confidence": round(tries / (tries + 2), 4) if tries else 0.0,
            "confidence_level": confidence_level(tries),
            "streak": int(row.get("streak", 0) or 0),
            "best_streak": int(row.get("best_streak", 0) or 0),
            "streak_penalty": penalty,
            "last": row.get("last"),
        }
    return out


def memory_summary(memory, now=None) -> dict:
    stats = (memory.get("stats") or {}) if isinstance(memory, dict) else {}
    wins = 0
    tries = 0
    per_kind = {}
    for kind in sorted(stats):
        row = stats[kind] if isinstance(stats[kind], dict) else {}
        w = int(row.get("wins", 0) or 0)
        losses = int(row.get("losses", 0) or 0)
        t = int(row.get("tries", 0) or 0)
        wins += w
        tries += t
        per_kind[kind] = {
            "wins": w,
            "losses": losses,
            "tries": t,
            "rate": round(_laplace(w, losses), 4),
            "recent_rate": round(recent_rate(kind, memory), 4),
            "decayed_rate": round(decayed_rate(kind, memory), 4),
            "confidence": round(confidence(kind, memory), 4),
            "confidence_level": confidence_level(t),
            "streak": int(row.get("streak", 0) or 0),
            "best_streak": int(row.get("best_streak", 0) or 0),
            "trend": trend(kind, memory),
            "trend_delta": round(trend_delta(kind, memory), 4),
            "ucb_bonus": round(ucb_bonus(kind, memory), 4),
            "contexts": _context_summary(row.get("contexts"), kind, memory),
            "last": row.get("last"),
        }
    blocked = []
    retry_ready = []
    for entry in ((memory.get("blocked") or []) if isinstance(memory, dict) else []):
        if not (isinstance(entry, dict) and int(entry.get("failures", 0) or 0) >= BLOCK_AFTER):
            continue
        left = cooldown_left(entry, now)
        item = dict(entry)
        if left is not None and left <= 0:
            item["cooldown_left_s"] = 0
            retry_ready.append(item)
            continue
        if left is not None:
            item["cooldown_left_s"] = int(round(left))
        blocked.append(item)
    history = memory.get("history") if isinstance(memory, dict) else []
    last = history[-1] if isinstance(history, list) and history else None
    return {
        "hit_rate": round(wins / tries, 4) if tries else 0.0,
        "wins": wins,
        "tries": tries,
        "per_kind": per_kind,
        "blocked": blocked,
        "retry_ready": retry_ready,
        "last": dict(last) if isinstance(last, dict) else None,
    }


def _stats_from_history(history) -> dict:
    """Rebuild per-kind and per-context stats by replaying history rows."""
    stats = {}
    streaks = {}
    for row in history if isinstance(history, list) else []:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("kind") or "unknown")
        context = str(row.get("context") or "")
        ok = bool(row.get("ok"))
        ts = row.get("ts")
        kind_row = stats.setdefault(kind, {
            "wins": 0, "losses": 0, "tries": 0, "last": None,
            "streak": 0, "best_streak": 0, "contexts": {},
        })
        ctx_row = kind_row["contexts"].setdefault(context, {
            "wins": 0, "losses": 0, "tries": 0, "last": None,
            "streak": 0, "best_streak": 0,
        })
        key = (kind, context)
        if ok:
            streak = 0
            kind_row["wins"] += 1
            ctx_row["wins"] += 1
        else:
            streak = streaks.get(key, 0) + 1
            kind_row["losses"] += 1
            ctx_row["losses"] += 1
        streaks[key] = streak
        kind_row["tries"] += 1
        ctx_row["tries"] += 1
        if ts is not None:
            kind_row["last"] = ts
            ctx_row["last"] = ts
        kind_row["streak"] = streak
        kind_row["best_streak"] = max(kind_row["best_streak"], streak)
        ctx_row["streak"] = streak
        ctx_row["best_streak"] = max(ctx_row["best_streak"], streak)
    return stats


def _memory_consistency_problems(memory) -> list:
    stats = memory.get("stats") if isinstance(memory, dict) else None
    history = memory.get("history") if isinstance(memory, dict) else None
    if not isinstance(stats, dict) or not isinstance(history, list):
        return []
    problems = []
    for kind in sorted(stats):
        row = stats[kind] if isinstance(stats[kind], dict) else {}
        w = int(row.get("wins", 0) or 0)
        losses = int(row.get("losses", 0) or 0)
        tries = int(row.get("tries", 0) or 0)
        if w + losses != tries:
            problems.append("%s wins+losses=%d, tries=%d" % (kind, w + losses, tries))
        contexts = row.get("contexts") if isinstance(row.get("contexts"), dict) else {}
        context_tries = 0
        for context in sorted(contexts):
            ctx = contexts[context] if isinstance(contexts[context], dict) else {}
            cw = int(ctx.get("wins", 0) or 0)
            cl = int(ctx.get("losses", 0) or 0)
            ct = int(ctx.get("tries", 0) or 0)
            context_tries += ct
            if cw + cl != ct:
                problems.append("%s/%s wins+losses=%d, tries=%d" % (
                    kind, context, cw + cl, ct))
        if context_tries > tries:
            problems.append("%s context tries=%d, kind tries=%d" % (
                kind, context_tries, tries))
    if len(history) >= HISTORY_CAP:
        return problems
    expected = _stats_from_history(history)
    for kind in sorted(set(stats) | set(expected)):
        actual_row = stats.get(kind) if isinstance(stats.get(kind), dict) else {}
        expected_row = expected.get(kind) or {}
        for field in ("wins", "losses", "tries"):
            actual = int(actual_row.get(field, 0) or 0)
            want = int(expected_row.get(field, 0) or 0)
            if actual != want:
                problems.append("%s %s=%d, history=%d" % (kind, field, actual, want))
        actual_contexts = (actual_row.get("contexts")
                           if isinstance(actual_row.get("contexts"), dict) else {})
        expected_contexts = expected_row.get("contexts") or {}
        for context in sorted(set(actual_contexts) | set(expected_contexts)):
            actual_ctx = (actual_contexts.get(context)
                          if isinstance(actual_contexts.get(context), dict) else {})
            expected_ctx = expected_contexts.get(context) or {}
            for field in ("wins", "losses", "tries"):
                actual = int(actual_ctx.get(field, 0) or 0)
                want = int(expected_ctx.get(field, 0) or 0)
                if actual != want:
                    problems.append("%s/%s %s=%d, history=%d" % (
                        kind, context, field, actual, want))
    return problems


def _memory_consistency_detail(memory, state) -> tuple:
    if state != "ok":
        return True, "no valid memory to compare"
    history = memory.get("history") if isinstance(memory, dict) else []
    problems = _memory_consistency_problems(memory)
    if problems:
        return False, "memory stats disagree with history: " + "; ".join(problems[:6])
    if isinstance(history, list) and len(history) >= HISTORY_CAP:
        return True, "memory stats are consistent (history capped at %d)" % HISTORY_CAP
    count = len(history) if isinstance(history, list) else 0
    return True, "memory stats match %d history entries" % count


def _memory_consistency_check(root):
    memory, state = load_memory(root)
    return _memory_consistency_detail(memory, state)


def title_for(kind, context="") -> str:
    kind = str(kind or "")
    context = str(context or "")
    if kind == "sync_version":
        return "sync version files"
    if kind == "sync_readme_commands":
        return "sync README commands"
    if kind == "sync_readme_flags":
        return "sync README flags"
    if kind == "sync_installer_deps":
        return "sync installer deps"
    if kind == "sync_installer_probe":
        return "sync installer probe"
    if kind == "sync_release_notes_assets":
        return "sync release notes assets"
    if kind == "sync_readme_release_assets":
        return "sync README release assets"
    if kind == "sync_workflow_release_assets":
        return "sync workflow release assets"
    if kind == "sync_memory_stats":
        return "rebuild memory stats"
    if kind == "fix_gitignore":
        return "fix agent gitignore"
    if kind == "sync_docs_counts":
        return "sync docs test counts"
    if kind == "fix_workflow_hygiene":
        name = os.path.basename(context) if context and context != "workflows" else "workflows"
        return "fix workflow hygiene (%s)" % name
    if kind == "refresh_tests_cache":
        return "refresh test cache"
    if kind == "repair_memory":
        return "repair agent memory"
    if kind == "compact_memory":
        return "compact agent memory"
    return kind.replace("_", " ") or "action"


def report_line(title, memory) -> str:
    summary = memory_summary(memory)
    pct = int(round(summary["hit_rate"] * 100))
    return "agent: %s \u00b7 hit rate %d%% (%d/%d) \u00b7 %d blocked" % (
        title or "nothing to do", pct, summary["wins"], summary["tries"], len(summary["blocked"]))


def ui_line(root=None) -> str:
    """The one-line status shown in the app's Settings data card."""
    memory, _state = load_memory(root)
    history = memory.get("history") if isinstance(memory, dict) else []
    last = history[-1] if isinstance(history, list) and history else None
    title = title_for(last.get("kind"), last.get("context", "")) if isinstance(last, dict) else None
    return report_line(title, memory)


def status(root=None) -> dict:
    base = os.path.abspath(root or default_root())
    memory, state = load_memory(base)
    summary = memory_summary(memory)
    last = summary.get("last")
    title = title_for(last.get("kind"), last.get("context", "")) if isinstance(last, dict) else None
    summary["memory_path"] = MEMORY_REL
    summary["memory_state"] = state
    summary["report_line"] = report_line(title, memory)
    summary["last_observation"] = memory.get("last_observation")
    summary["block_after"] = BLOCK_AFTER
    summary["cooldown_hours"] = BLOCK_COOLDOWN_S // 3600
    summary["recent_window"] = RECENT_WINDOW
    summary["decay_half_life_days"] = DECAY_HALF_LIFE_DAYS
    summary["explore_after"] = EXPLORE_AFTER
    summary["explore_down_ratio"] = EXPLORE_DOWN_RATIO
    summary["ucb_weight"] = UCB_WEIGHT
    summary["trend_epsilon"] = TREND_EPSILON
    summary["cooldown_backoff_cap"] = COOLDOWN_BACKOFF_CAP
    return summary


# --------------------------------------------------------------------------- #
# observe
# --------------------------------------------------------------------------- #


def _first(pattern, text):
    found = pattern.search(text or "")
    return found.group(1) if found else None


def _version_info(root, cache=None) -> dict:
    pyproject = _read(root, "pyproject.toml", cache) or ""
    init = _read(root, "vanta/__init__.py", cache) or ""
    github_version = (_read(root, ".github/version", cache) or "").strip() or None
    readme = _read(root, "README.md", cache) or ""
    security = _read(root, "SECURITY.md", cache) or ""
    releases = _read(root, "docs/RELEASES.md", cache) or ""
    notes = _read(root, "docs/RELEASE_NOTES.md", cache) or ""
    install = _INSTALL_BLOCK.search(readme)
    fields = {
        "pyproject": _first(_PYPROJECT_VERSION, pyproject),
        "init": _first(_DUNDER_VERSION, init),
        "github_version": github_version,
        "readme_badge": _first(_README_BADGE, readme),
        "readme_setup": _first(_README_SETUP, readme),
        "readme_install": _first(_SETUP_EXE, install.group(0)) if install else None,
        "security": _first(_SECURITY, security),
        "releases_current": _first(_RELEASES_CURRENT, releases),
    }
    core = [fields["pyproject"], fields["init"], fields["github_version"]]
    counts: dict = {}
    for value in core:
        if value:
            counts[value] = counts.get(value, 0) + 1
    canonical = fields["pyproject"] or fields["init"] or fields["github_version"]
    if counts:
        canonical = max(
            counts.items(),
            key=lambda item: (item[1], item[0] == fields["pyproject"]),
        )[0]
    problems = []
    for name, value in fields.items():
        if value is None:
            problems.append("%s is missing" % name)
        elif canonical and value != canonical:
            problems.append("%s says %s, expected %s" % (name, value, canonical))
    info = dict(fields)
    info["canonical"] = canonical
    info["problems"] = problems
    rows = _RELEASES_ROW.findall(releases)
    info["releases_first_row"] = rows[0][0].lstrip("v") if rows else None
    info["release_notes"] = _first(_NOTES_HEADING, notes)
    info["readme_release"] = _first(_README_RELEASE, readme)
    return info


def _round_doc_name(version):
    parts = str(version or "").split(".")
    if len(parts) == 3 and parts[0] == "0" and parts[1] == "9" and parts[2].isdigit():
        return "docs/ROUND%d.md" % (201 + int(parts[2]))
    return None


def _docs_index_problems(root, info, cache=None) -> list:
    problems = []
    readme = _read(root, "README.md", cache) or ""
    version = info.get("canonical")
    for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", readme):
        if re.match(r"^[a-z]+://", target) or target.startswith("mailto:"):
            continue
        if not os.path.exists(os.path.join(root, target)):
            problems.append("README link is missing: %s" % target)
    if version:
        research = "docs/RESEARCH-%s.md" % version
        if not os.path.isfile(os.path.join(root, research)):
            problems.append("%s is missing" % research)
        round_name = _round_doc_name(version)
        if round_name and not os.path.isfile(os.path.join(root, round_name)):
            problems.append("%s is missing" % round_name)
        if info.get("releases_first_row") != version:
            problems.append("docs/RELEASES.md first row is %s, expected v%s" % (
                info.get("releases_first_row") or "missing", version))
        if info.get("release_notes") != version:
            problems.append("docs/RELEASE_NOTES.md starts with %s, expected %s" % (
                info.get("release_notes") or "missing", version))
        if info.get("readme_release") != version:
            problems.append("README.md first release line is %s, expected %s" % (
                info.get("readme_release") or "missing", version))
    if "## Repo agent" not in readme:
        problems.append("README.md has no Repo agent section")
    if not re.search(r"python -m vanta\s+agent\b", readme):
        problems.append("README.md does not show the agent command")
    return problems


def _root_commands(root, cache=None) -> list:
    text = _read(root, "vanta/__main__.py", cache) or ""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument"):
            if (node.args and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value == "command"):
                for kw in node.keywords:
                    if kw.arg == "choices" and isinstance(kw.value, (ast.Tuple, ast.List, ast.Set)):
                        return [elt.value for elt in kw.value.elts
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)]
    return []


def _cli_flags(root, cache=None) -> dict:
    """Visible long flags per CLI source, in registration order.

    A flag whose `help` is `argparse.SUPPRESS` stays out: the help output
    never shows it, so the README does not have to name it.
    """
    result = {}
    for relative in README_SOURCES:
        text = _read(root, relative, cache)
        if not text:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        flags = []
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "add_argument"):
                continue
            hidden = any(
                kw.arg == "help" and isinstance(kw.value, ast.Attribute)
                and kw.value.attr == "SUPPRESS"
                for kw in node.keywords)
            if hidden:
                continue
            for arg in node.args:
                if (isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                        and arg.value.startswith("--") and arg.value not in flags):
                    flags.append(arg.value)
        result[relative] = flags
    return result


def _visible_cli_flags(flags_by_source) -> list:
    found = []
    for relative, flags in (flags_by_source or {}).items():
        if relative in SUBCOMMAND_SOURCES:
            continue
        for flag in flags:
            if flag not in found:
                found.append(flag)
    return found


def _readme_truth_problems(root, cache=None, flags_by_source=None):
    readme = _read(root, "README.md", cache) or ""
    accepted = {"--help"}
    flags = flags_by_source if isinstance(flags_by_source, dict) else _cli_flags(root, cache)
    for found in flags.values():
        accepted.update(found)
    named = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", readme))
    unknown = sorted(named - accepted)
    commands = _root_commands(root, cache)
    documented = set(re.findall(r"(?:vanta\.cmd|python -m vanta)\s+([a-z][a-z0-9-]*)", readme))
    missing = [cmd for cmd in commands if cmd not in documented]
    problems = []
    if missing:
        problems.append("missing commands: %s" % ", ".join(missing))
    if unknown:
        problems.append("unknown flags: %s" % ", ".join(unknown))
    return problems, missing, unknown


def _readme_cli_problems(root, cache=None, flags_by_source=None):
    """Visible CLI flags that never reached the README (the reverse check)."""
    readme = _read(root, "README.md", cache) or ""
    named = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", readme))
    flags = flags_by_source if isinstance(flags_by_source, dict) else _cli_flags(root, cache)
    missing = []
    for flag in _visible_cli_flags(flags):
        if flag not in named and flag not in missing:
            missing.append(flag)
    return missing


def _parse_git_records(text):
    """Split `git log --format=%x1e...%x1f%B%x1d` output into two texts.

    A shallow clone has a root commit with no parents: its identity ends in
    a tab, so only line breaks are stripped and the empty parent field stays.
    """
    identities = []
    messages = []
    for chunk in (text or "").split("\x1d"):
        chunk = chunk.strip("\r\n")
        if chunk.startswith("\x1e"):
            chunk = chunk[1:]
        if not chunk:
            continue
        identity, _sep, body = chunk.partition("\x1f")
        identities.append(identity.strip("\r\n"))
        messages.append(body)
    return "\n".join(identities), "\n".join(messages)


def _git_commit_records(root, limit):
    """One `git log` call: the newest commit identities and messages."""
    done = subprocess.run(
        ["git", "log", "--use-mailmap", "--max-count=%d" % int(limit),
         "--format=%x1e%aN%x09%aE%x09%cN%x09%cE%x09%p%x1f%B%x1d"],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=8, **hidden_kwargs())
    if done.returncode != 0:
        detail = (done.stderr or done.stdout or "git log failed").strip()
        raise RuntimeError(detail or "git log failed")
    return _parse_git_records(done.stdout)


def _commit_trailers_check(root, limit=GIT_LOG_LIMIT):
    """Check recent commits for tool trailers and a foreign author."""
    if not os.path.exists(os.path.join(root, ".git")):
        return True, "no git metadata to check (not a git checkout)"
    tool = _load_tool(root, "tools/check_commit_trailers.py")
    try:
        identities, messages = _git_commit_records(root, limit)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        return False, "git log failed: %s" % error
    bad = tool.bad_trailers(messages)
    wrong = tool.wrong_identities(identities)
    count = len([line for line in identities.splitlines() if line.strip()])
    problems = []
    if bad:
        problems.append("tool trailers: %s" % "; ".join(bad[:3]))
    if wrong:
        problems.append("%d commit(s) outside the allowed author" % len(wrong))
    if problems:
        return False, "; ".join(problems)
    return True, "last %d commit(s) clean: ezurinho author, no tool trailers" % count


def _agent_ignore_problems(root, cache=None) -> list:
    text = _read(root, ".gitignore", cache)
    if text is None:
        return [".gitignore is missing"]
    lines = [line.strip() for line in text.splitlines()]
    problems = []
    for pattern in AGENT_IGNORES:
        if pattern not in lines:
            problems.append(".gitignore misses %s" % pattern)
    broad = [line for line in lines if line in BROAD_AGENT_IGNORES]
    if broad:
        problems.append(".gitignore ignores all of .agent/ and hides memory.json: %s" % broad[0])
    return problems


def _dep_name(spec) -> str:
    return re.split(r"[<>=!~;\[\s]", str(spec or ""), maxsplit=1)[0].strip().lower()


def _runtime_dependencies(root, cache=None):
    """The pyproject core and live requirements the installer runtime needs."""
    text = _read(root, "pyproject.toml", cache) or ""
    specs = []
    data = None
    try:
        import tomllib
        data = tomllib.loads(text)
    except Exception:
        data = None
    if isinstance(data, dict):
        project = data.get("project") if isinstance(data.get("project"), dict) else {}
        specs.extend(item for item in (project.get("dependencies") or [])
                     if isinstance(item, str))
        extras = project.get("optional-dependencies")
        if isinstance(extras, dict):
            specs.extend(item for item in (extras.get("live") or []) if isinstance(item, str))
    else:
        for pattern in (r"^dependencies\s*=\s*\[(.*?)\]", r"^live\s*=\s*\[(.*?)\]"):
            block = re.search(pattern, text, re.MULTILINE | re.DOTALL)
            if block:
                specs.extend(re.findall(r"[\"']([^\"']+)[\"']", block.group(1)))
    expected = {}
    order = []
    for spec in specs:
        name = _dep_name(spec)
        if not name:
            continue
        marker = spec.split(";", 1)[1] if ";" in spec else ""
        marker = marker.replace('"', "'").strip()
        if "python_version" in marker and "< '3.11'" in marker and sys.version_info >= (3, 11):
            continue
        if name in expected:
            continue
        expected[name] = spec.strip()
        order.append(name)
    return expected, order


def _installer_manifest(root, cache=None):
    text = _read(root, "installer-manifest.json", cache)
    if text is None:
        return None, "installer-manifest.json is missing"
    try:
        data = json.loads(text)
    except ValueError as error:
        return None, "installer-manifest.json is not valid JSON: %s" % error
    if not isinstance(data, dict) or not isinstance(data.get("dependencies"), list):
        return None, "installer-manifest.json has no dependencies list"
    return data, None


def _installer_deps_check(root, cache=None):
    """The installer manifest must install every pyproject runtime dependency."""
    expected, order = _runtime_dependencies(root, cache)
    if not expected:
        return False, "pyproject.toml has no runtime dependencies to compare"
    data, problem = _installer_manifest(root, cache)
    if problem:
        return False, problem
    current = {}
    for spec in data.get("dependencies") or []:
        if isinstance(spec, str):
            current.setdefault(_dep_name(spec), spec.strip())
    problems = []
    for name in order:
        want = expected[name]
        have = current.get(name)
        if have is None:
            problems.append("installer-manifest.json misses %s" % want)
        elif have != want:
            problems.append("installer-manifest.json has %s, expected %s" % (have, want))
    if problems:
        return False, "; ".join(problems)
    return True, ("installer-manifest.json lists %d runtime dependencies matching pyproject"
                  % len(order))


def _installer_probe_modules(text):
    """The module list in `installer.py::_verify_runtime`'s import line."""
    text = text or ""
    start = text.find("def _verify_runtime(")
    if start < 0:
        return None, None
    end = text.find("\ndef ", start + 1)
    if end < 0:
        end = len(text)
    match = re.compile(r'code = \("import ([^;"]+);').search(text, start, end)
    if not match:
        return None, None
    modules = [part.strip() for part in match.group(1).split(",") if part.strip()]
    return modules, match


def _installer_probe_required(root, cache=None):
    """The module names the installer probe must import, from the manifest."""
    data, problem = _installer_manifest(root, cache)
    if problem:
        return [], problem
    required = []
    for spec in data.get("dependencies") or []:
        if not isinstance(spec, str):
            continue
        name = _dep_name(spec)
        if not name:
            continue
        module = INSTALLER_MODULES.get(name, name.replace("-", "_"))
        if module not in required:
            required.append(module)
    if not required:
        return [], "installer-manifest.json has no dependencies to probe"
    return required, None


def _installer_probe_check(root, cache=None):
    """The installer runtime probe must import every manifest package."""
    text = _read(root, "installer.py", cache)
    if text is None:
        return False, "installer.py is missing"
    required, problem = _installer_probe_required(root, cache)
    if problem:
        return False, problem
    modules, _match = _installer_probe_modules(text)
    if modules is None:
        return False, "installer.py has no runtime probe import line"
    missing = [module for module in required if module not in modules]
    if missing:
        return False, "installer.py runtime probe misses %s" % ", ".join(missing)
    return True, "installer.py runtime probe imports %d manifest packages" % len(required)


def _release_assets(version) -> list:
    return ["VANTA.exe", "VANTA-Setup-%s.exe" % version, "LICENSE",
            "SHA256SUMS.txt", "release-manifest.json", "release-manifest.json.sig"]


def _release_notes_section(text, version):
    heading = re.search(r"^# VANTA %s\s*$" % re.escape(str(version)), text or "", re.MULTILINE)
    if not heading:
        return None
    following = re.search(r"^# VANTA \d+\.\d+\.\d+\s*$", text[heading.end():], re.MULTILINE)
    end = heading.end() + following.start() if following else len(text)
    return heading.start(), end


def _asset_listed(section, asset) -> bool:
    pattern = r"(?<![\w.\-])%s(?![\w\-]|\.\w)" % re.escape(asset)
    return re.search(pattern, section) is not None


def _release_notes_assets_check(root, cache=None):
    """The top release notes section must name all six release assets."""
    info = _version_info(root, cache)
    version = info.get("canonical")
    if not version:
        return False, "no version to check release notes assets"
    notes = _read(root, "docs/RELEASE_NOTES.md", cache)
    if notes is None:
        return False, "docs/RELEASE_NOTES.md is missing"
    span = _release_notes_section(notes, version)
    if span is None:
        return False, "docs/RELEASE_NOTES.md has no # VANTA %s section" % version
    section = notes[span[0]:span[1]]
    assets = _release_assets(version)
    missing = [asset for asset in assets if not _asset_listed(section, asset)]
    if missing:
        return False, "docs/RELEASE_NOTES.md misses assets: %s" % ", ".join(missing)
    return True, "docs/RELEASE_NOTES.md lists all %d release assets for %s" % (
        len(assets), version)


def _readme_release_section(text, version):
    match = re.search(r"^Release \[%s\]\(.*$" % re.escape(str(version)),
                      text or "", re.MULTILINE)
    if not match:
        return None
    blank = re.search(r"\n\s*\n", text[match.end():])
    end = match.end() + blank.start() if blank else len(text)
    return match.start(), end


def _readme_release_assets_check(root, cache=None):
    """The README release paragraph must name all six release assets."""
    info = _version_info(root, cache)
    version = info.get("canonical")
    if not version:
        return False, "no version to check README release assets"
    readme = _read(root, "README.md", cache)
    if readme is None:
        return False, "README.md is missing"
    span = _readme_release_section(readme, version)
    if span is None:
        return False, "README.md has no Release [%s] line" % version
    section = readme[span[0]:span[1]]
    assets = _release_assets(version)
    missing = [asset for asset in assets if not _asset_listed(section, asset)]
    if missing:
        return False, "README.md release line misses assets: %s" % ", ".join(missing)
    return True, "README.md release line lists all %d release assets for %s" % (
        len(assets), version)


def _release_workflow_assets(version):
    """(asset, publish token, verify pattern aliases) for the release workflow."""
    setup = "VANTA-Setup-%s.exe" % version
    return [
        ("VANTA.exe", "VANTA.exe", ("VANTA.exe",)),
        (setup, "VANTA-Setup-$version.exe", ("VANTA-Setup-$version.exe", "$setupName")),
        ("LICENSE", "LICENSE", ("LICENSE",)),
        ("SHA256SUMS.txt", "SHA256SUMS.txt", ("SHA256SUMS.txt",)),
        ("release-manifest.json", "release-manifest.json", ("release-manifest.json",)),
        ("release-manifest.json.sig", "release-manifest.json.sig",
         ("release-manifest.json.sig",)),
    ]


def _workflow_publish_block(text):
    return re.search(r"\$files\s*=\s*@\((.*?)\)", text or "", re.DOTALL)


def _workflow_verify_patterns(text):
    return [token.strip("\"'") for token in re.findall(r"--pattern\s+(\S+)", text or "")]


def _workflow_release_asset_gaps(text, version):
    specs = _release_workflow_assets(version)
    match = _workflow_publish_block(text)
    patterns = _workflow_verify_patterns(text)
    missing_publish = []
    missing_verify = []
    for asset, publish_token, verify_tokens in specs:
        if match is None or not _asset_listed(match.group(1), publish_token):
            missing_publish.append(asset)
        if not any(token in patterns for token in verify_tokens):
            missing_verify.append(asset)
    return match, patterns, missing_publish, missing_verify


def _workflow_release_assets_check(root, cache=None):
    """The Windows release workflow must publish and verify all six assets."""
    info = _version_info(root, cache)
    version = info.get("canonical")
    if not version:
        return False, "no version to check workflow release assets"
    text = _read(root, RELEASE_WORKFLOW_REL, cache)
    if text is None:
        return False, "%s is missing" % RELEASE_WORKFLOW_REL
    match, _patterns, missing_publish, missing_verify = _workflow_release_asset_gaps(
        text, version)
    problems = []
    if match is None:
        problems.append("has no $files list")
    elif missing_publish:
        problems.append("misses publish assets: %s" % ", ".join(missing_publish))
    if missing_verify:
        if re.search(r"gh release download \$tag", text):
            problems.append("misses verify patterns: %s" % ", ".join(missing_verify))
        else:
            problems.append("has no gh release download line")
    if problems:
        return False, "%s %s" % (RELEASE_WORKFLOW_REL, "; ".join(problems))
    return True, "%s publishes and verifies all %d release assets" % (
        RELEASE_WORKFLOW_REL, len(_release_workflow_assets(version)))


def _action_pin_problems(root):
    tool = _load_tool(root, "tools/check_action_pins.py")
    base = Path(root)
    problems = []
    seen = {}
    count = 0
    for path, number, ref, label in tool.actions(base):
        count += 1
        where = "%s:%d" % (os.path.relpath(str(path), root).replace(os.sep, "/"), number)
        if ref.startswith(("./", "../")):
            if not (base / ref).exists():
                problems.append("%s: %s does not exist" % (where, ref))
            continue
        match = tool.PINNED.match(ref)
        if not match:
            problems.append("%s: %s is not a full commit" % (where, ref))
            continue
        repo, sha = match.group("repo"), match.group("sha").lower()
        if not label or not tool.RELEASE.match(label):
            problems.append("%s: %s@%s has no release label" % (where, repo, sha[:12]))
            continue
        if sha == tool.PLACEHOLDER:
            problems.append("%s: %s@%s is a placeholder commit" % (where, repo, sha[:12]))
            continue
        key = (repo, sha)
        if key in seen and seen[key][0] != label:
            problems.append("%s: %s@%s is %s here and %s at %s" % (
                where, repo, sha[:12], label, seen[key][0], seen[key][1]))
        seen.setdefault(key, (label, where))
    if count == 0:
        problems.append("no pinned actions found under .github/workflows")
    return count, problems


def _workflow_hygiene_problems(root):
    tool = _load_tool(root, "tools/check_workflow_hygiene.py")
    prefix = os.path.abspath(root).replace("\\", "/").rstrip("/") + "/"
    problems = []
    for problem in tool.scan(Path(root)):
        text = str(problem).replace("\\", "/")
        if text.startswith(prefix):
            text = text[len(prefix):]
        problems.append(text)
    return problems


def _english_problems(root):
    tool = _load_tool(root, "tools/check_english.py")
    return tool.check(root), tool.clean_files(root)


def _number(text) -> int:
    return int(str(text).replace(",", ""))


def _count_spans(text, counts) -> dict:
    total = int(counts["total"])
    headless = int(counts["headless"])
    window = int(counts["window"])
    spans = {}
    for match in _TESTS_RE.finditer(text):
        start = match.start(1)
        if start > 0 and text[start - 1] == "(":
            continue
        context = text[max(0, start - 45):start]
        spans[(match.start(1), match.end(1))] = headless if "headless" in context else total
    for match in _HEADLESS_AFTER.finditer(text):
        spans[(match.start(2), match.end(2))] = headless
    for match in _HEADLESS_BEFORE.finditer(text):
        spans[(match.start(1), match.end(1))] = headless
    for match in _WINDOW_RE.finditer(text):
        spans[(match.start(1), match.end(1))] = window
    return spans


def _doc_count_problems(root, counts) -> list:
    problems = []
    for name in DOCS:
        text = _read(root, name)
        if text is None:
            problems.append("%s is missing" % name)
            continue
        for (start, end), expected in sorted(_count_spans(text, counts).items()):
            current = _number(text[start:end])
            if current != expected:
                line = text.count("\n", 0, start) + 1
                problems.append("%s:%d says %s, real %d" % (name, line, text[start:end], expected))
    return problems


def _rewrite_counts(text, counts):
    spans = _count_spans(text, counts)
    changes = 0
    pieces = []
    last = 0
    for (start, end), expected in sorted(spans.items()):
        if _number(text[start:end]) == expected:
            continue
        suffix = "," if text[end - 1:end] == "," else ""
        pieces.append(text[last:start])
        pieces.append(str(expected) + suffix)
        last = end
        changes += 1
    pieces.append(text[last:])
    return "".join(pieces), changes


def _tests_cache_info(root):
    path = os.path.join(root, TESTS_CACHE_REL)
    if not os.path.exists(path):
        return None, "missing"
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None, "corrupt"
    if not isinstance(data, dict):
        return None, "corrupt"
    return data, "ok"


def _cache_is_fresh(cache, version) -> bool:
    if not isinstance(cache, dict):
        return False
    if cache.get("version") != version:
        return False
    age = _age_seconds(cache.get("ts"))
    return age is not None and age <= CACHE_MAX_AGE_S


def _tests_check(cache, state, version):
    empty = {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "command": LIGHT_COMMAND}
    if state == "missing":
        return empty, False, "missing: no saved test run yet"
    if not isinstance(cache, dict):
        return empty, False, "corrupt: test cache is not valid JSON"
    for key in ("total", "passed", "failed", "skipped"):
        value = cache.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return empty, False, "corrupt: test cache has no valid %s" % key
    info = {
        "total": cache["total"],
        "passed": cache["passed"],
        "failed": cache["failed"],
        "skipped": cache["skipped"],
        "command": cache.get("command") or LIGHT_COMMAND,
    }
    if cache.get("version") != version:
        return info, False, "stale: cache is from version %s, expected %s" % (
            cache.get("version"), version)
    age = _age_seconds(cache.get("ts"))
    if age is None:
        return info, False, "corrupt: test cache has no valid timestamp"
    if age > CACHE_MAX_AGE_S:
        return info, False, "stale: cache is %d day(s) old" % int(age // 86400)
    suite = cache.get("suite")
    if not (isinstance(suite, dict) and all(
            isinstance(suite.get(key), int) and not isinstance(suite.get(key), bool)
            for key in ("total", "headless", "window"))):
        return info, False, "no suite counts: refresh the cache to count the full suite"
    if info["failed"] > 0:
        return info, False, "failed: %d of %d light tests failed" % (info["failed"], info["total"])
    return info, True, "%d/%d light tests passed \u00b7 suite %d tests (%d headless, %d Tk-window)" % (
        info["passed"], info["total"], suite["total"], suite["headless"], suite["window"])


def _version_tuple(value):
    parts = []
    for piece in re.split(r"[.\-+]", str(value)):
        digits = re.match(r"\d+", piece)
        parts.append(int(digits.group(0)) if digits else 0)
    return tuple(parts)


def _installed_version(name):
    try:
        from importlib import metadata
        return metadata.version(name)
    except Exception:
        return None


def _deps_info(root, cache=None) -> dict:
    text = _read(root, "pyproject.toml", cache) or ""
    deps = []
    data = None
    try:
        import tomllib
        data = tomllib.loads(text)
    except Exception:
        data = None
    if isinstance(data, dict):
        project = data.get("project") if isinstance(data.get("project"), dict) else {}
        deps = [item for item in (project.get("dependencies") or []) if isinstance(item, str)]
    else:
        block = re.search(r"^dependencies\s*=\s*\[(.*?)\]", text, re.MULTILINE | re.DOTALL)
        if block:
            deps = re.findall(r"[\"']([^\"']+)[\"']", block.group(1))
    missing_names = []
    outdated_names = []
    pinned = 0
    for spec in deps:
        name = re.split(r"[<>=!~;\[\s]", spec, maxsplit=1)[0].strip()
        if not name:
            continue
        if "==" in spec:
            pinned += 1
        marker = spec.split(";", 1)[1] if ";" in spec else ""
        marker = marker.replace('"', "'").strip()
        if "python_version" in marker and "< '3.11'" in marker and sys.version_info >= (3, 11):
            continue
        try:
            found = importlib.util.find_spec(name.replace("-", "_"))
        except (ImportError, ValueError):
            found = None
        if found is None:
            missing_names.append(name)
            continue
        floor = re.search(r">=\s*([0-9][0-9A-Za-z.\-]*)", spec)
        if floor:
            installed = _installed_version(name)
            if installed and _version_tuple(installed) < _version_tuple(floor.group(1)):
                outdated_names.append("%s %s<%s" % (name, installed, floor.group(1)))
    return {
        "declared": len(deps),
        "missing": len(missing_names),
        "outdated": len(outdated_names),
        "pinned": pinned,
        "missing_names": missing_names,
        "outdated_names": outdated_names,
        "note": "installed versions compared with the declared floors; latest release not checked offline",
    }


def _recent_errors(root, cache, memory) -> list:
    found = []
    logs = os.path.join(root, "logs")
    if os.path.isdir(logs):
        files = []
        for base, _dirs, names in os.walk(logs):
            for name in names:
                if not name.lower().endswith((".log", ".txt", ".jsonl", ".out")):
                    continue
                path = os.path.join(base, name)
                try:
                    files.append((os.path.getmtime(path), path))
                except OSError:
                    continue
        files.sort(reverse=True)
        pattern = re.compile(r"error|failed|failure|exception|traceback|fatal", re.IGNORECASE)
        for _mtime, path in files[:5]:
            try:
                with open(path, "rb") as handle:
                    handle.seek(0, os.SEEK_END)
                    size = handle.tell()
                    handle.seek(max(0, size - 32768))
                    text = handle.read().decode("utf-8", "replace")
            except OSError:
                continue
            for line in reversed(text.splitlines()):
                clean = line.strip()
                if not clean or len(clean) > 240:
                    continue
                if pattern.search(clean) and clean not in found:
                    found.append(clean[:180])
                    if len(found) >= 8:
                        break
            if len(found) >= 8:
                break
    if isinstance(cache, dict) and int(cache.get("failed", 0) or 0) > 0:
        found.append("tests: %d failed in the last light run" % int(cache["failed"]))
    if isinstance(memory, dict):
        for row in reversed(memory.get("history", [])):
            if isinstance(row, dict) and not row.get("ok") and row.get("detail"):
                entry = "%s: %s" % (row.get("kind", "action"), row.get("detail"))
                if entry not in found:
                    found.append(entry[:180])
            if len(found) >= 10:
                break
    return found[:10]


def _workflow_files(root) -> list:
    folder = os.path.join(root, ".github", "workflows")
    if not os.path.isdir(folder):
        return []
    return sorted(name for name in os.listdir(folder) if name.endswith((".yml", ".yaml")))


def _gh_last_run(root):
    gh = shutil.which("gh")
    if not gh:
        return None
    repo = _REMOTE_CACHE.get(os.path.abspath(root))
    if repo is None:
        try:
            remote = subprocess.run(
                ["git", "remote", "get-url", "origin"], cwd=root, capture_output=True,
                text=True, timeout=4, **hidden_kwargs())
            if remote.returncode == 0:
                match = re.search(
                    r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", remote.stdout.strip())
                if match:
                    repo = match.group(1)
                    _REMOTE_CACHE[os.path.abspath(root)] = repo
        except (OSError, subprocess.SubprocessError):
            return None
    if not repo:
        return None
    command = [gh, "run", "list", "--repo", repo, "--limit", "1", "--json",
               "name,workflowName,status,conclusion,headSha,url,createdAt"]
    try:
        done = subprocess.run(
            command, cwd=root, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=5, **hidden_kwargs())
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    try:
        runs = json.loads(done.stdout or "[]")
    except ValueError:
        return None
    return runs[0] if isinstance(runs, list) and runs and isinstance(runs[0], dict) else None


def _ci_state(root, check_ci=True) -> dict:
    workflows = _workflow_files(root)
    state = {"workflows": workflows, "status": "unknown"}
    if not workflows:
        state["detail"] = "no workflow files"
        return state
    if not check_ci:
        state["detail"] = "last run not checked"
        return state
    run = _gh_last_run(root)
    if run is None:
        state["detail"] = "workflow files present; last run unknown"
        return state
    status_value = run.get("conclusion") or run.get("status") or "unknown"
    state.update({
        "status": status_value,
        "run_status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "name": run.get("workflowName") or run.get("name"),
        "head_sha": run.get("headSha"),
        "url": run.get("url"),
        "detail": "last run: %s" % status_value,
    })
    return state


def observe(root=None, check_ci=True) -> dict:
    """Read the repo's real signals without opening a window or building."""
    base = os.path.abspath(root or default_root())
    reads = {}
    info = _version_info(base, reads)
    version = info.get("canonical")
    checks = []

    checks.append({
        "name": "version_consistency",
        "ok": not info["problems"],
        "detail": ("all version files state %s" % version) if not info["problems"]
        else "; ".join(info["problems"]),
    })

    docs_problems = _docs_index_problems(base, info, reads)
    checks.append({
        "name": "docs_index",
        "ok": not docs_problems,
        "detail": ("docs index holds for %s" % version) if not docs_problems
        else "; ".join(docs_problems),
    })

    flags_by_source = _cli_flags(base, reads)
    readme_problems, _missing, _unknown = _readme_truth_problems(base, reads, flags_by_source)
    checks.append({
        "name": "readme_truth",
        "ok": not readme_problems,
        "detail": "README flags and commands match the CLI" if not readme_problems
        else "; ".join(readme_problems),
    })

    cli_missing = _readme_cli_problems(base, reads, flags_by_source)
    checks.append({
        "name": "readme_cli",
        "ok": not cli_missing,
        "detail": ("README names all %d visible CLI flags" % len(_visible_cli_flags(flags_by_source)))
        if not cli_missing else "README misses flags: %s" % ", ".join(cli_missing),
    })

    trailer_ok, trailer_detail = _commit_trailers_check(base)
    checks.append({
        "name": "commit_trailers",
        "ok": trailer_ok,
        "detail": trailer_detail,
    })

    ignore_problems = _agent_ignore_problems(base, reads)
    checks.append({
        "name": "agent_ignore",
        "ok": not ignore_problems,
        "detail": ".gitignore covers local agent state and keeps memory.json tracked"
        if not ignore_problems else "; ".join(ignore_problems),
    })

    installer_ok, installer_detail = _installer_deps_check(base, reads)
    checks.append({
        "name": "installer_deps",
        "ok": installer_ok,
        "detail": installer_detail,
    })

    probe_ok, probe_detail = _installer_probe_check(base, reads)
    checks.append({
        "name": "installer_probe",
        "ok": probe_ok,
        "detail": probe_detail,
    })

    notes_assets_ok, notes_assets_detail = _release_notes_assets_check(base, reads)
    checks.append({
        "name": "release_notes_assets",
        "ok": notes_assets_ok,
        "detail": notes_assets_detail,
    })

    readme_assets_ok, readme_assets_detail = _readme_release_assets_check(base, reads)
    checks.append({
        "name": "readme_release_assets",
        "ok": readme_assets_ok,
        "detail": readme_assets_detail,
    })

    workflow_assets_ok, workflow_assets_detail = _workflow_release_assets_check(base, reads)
    checks.append({
        "name": "workflow_release_assets",
        "ok": workflow_assets_ok,
        "detail": workflow_assets_detail,
    })

    pin_count, pin_problems = _action_pin_problems(base)
    checks.append({
        "name": "action_pins",
        "ok": not pin_problems,
        "detail": ("%d action references pinned to commits with release labels" % pin_count)
        if not pin_problems else "; ".join(pin_problems[:6]),
    })

    hygiene_problems = _workflow_hygiene_problems(base)
    checks.append({
        "name": "workflow_hygiene",
        "ok": not hygiene_problems,
        "detail": "workflows hold: timeouts, credentials and the pinned linter"
        if not hygiene_problems else "; ".join(hygiene_problems),
    })

    english_problems, english_files = _english_problems(base)
    checks.append({
        "name": "english_copy",
        "ok": not english_problems,
        "detail": ("%d file(s) clean" % english_files) if not english_problems
        else "%d Spanish finding(s): %s" % (len(english_problems), "; ".join(english_problems[:4])),
    })

    memory, mem_state = load_memory(base)
    if mem_state == "ok":
        summary = memory_summary(memory)
        checks.append({
            "name": "memory_validity",
            "ok": True,
            "detail": "memory is valid: %d history entries, hit rate %d%%" % (
                len(memory.get("history", [])), int(round(summary["hit_rate"] * 100))),
        })
    else:
        checks.append({
            "name": "memory_validity",
            "ok": False,
            "detail": "memory file is missing" if mem_state == "missing"
            else "memory file is not valid",
        })

    consistency_ok, consistency_detail = _memory_consistency_detail(memory, mem_state)
    checks.append({
        "name": "memory_consistency",
        "ok": consistency_ok,
        "detail": consistency_detail,
    })

    cache, cache_state = _tests_cache_info(base)
    tests_info, cache_ok, cache_detail = _tests_check(cache, cache_state, version)
    checks.append({"name": "tests_cache", "ok": cache_ok, "detail": cache_detail})

    suite = None
    if _cache_is_fresh(cache, version) and isinstance(cache, dict):
        candidate = cache.get("suite")
        if (isinstance(candidate, dict) and all(
                isinstance(candidate.get(key), int) and not isinstance(candidate.get(key), bool)
                for key in ("total", "headless", "window"))):
            suite = {"total": candidate["total"], "headless": candidate["headless"],
                     "window": candidate["window"]}
    if suite is not None:
        count_problems = _doc_count_problems(base, suite)
        checks.append({
            "name": "docs_counts",
            "ok": not count_problems,
            "detail": ("docs state %d tests (%d headless, %d Tk-window)" % (
                suite["total"], suite["headless"], suite["window"])) if not count_problems
            else "; ".join(count_problems[:8]),
        })
    else:
        checks.append({
            "name": "docs_counts",
            "ok": False,
            "detail": "no fresh test count cache",
        })

    return {
        "version": version,
        "tests": tests_info,
        "checks": checks,
        "ci": _ci_state(base, check_ci),
        "errors": _recent_errors(base, cache, memory),
        "deps": _deps_info(base, reads),
        "timestamp": _utc_now(),
    }


# --------------------------------------------------------------------------- #
# decide
# --------------------------------------------------------------------------- #


def _memory_needs_compaction(memory) -> bool:
    if not isinstance(memory, dict):
        return False
    history = memory.get("history")
    if isinstance(history, list) and len(history) > HISTORY_CAP:
        return True
    blocked = memory.get("blocked")
    if isinstance(blocked, list):
        seen = set()
        for row in blocked:
            if not isinstance(row, dict):
                return True
            key = (row.get("kind"), row.get("context"))
            if key in seen:
                return True
            seen.add(key)
            if int(row.get("failures", 0) or 0) < BLOCK_AFTER:
                return True
            left = cooldown_left(row)
            if left is not None and left <= 0:
                return True
    return False


def available_candidates(candidates, memory) -> list:
    """The candidates that are not blocked by two failures on the same context."""
    return [c for c in candidates if not is_blocked(memory, c.get("kind"), c.get("context"))]


def choose_candidate(candidates, memory):
    """Pick the next action and say whether it was an exploration.

    The best available candidate wins. A blocked top candidate falls back to
    the available candidate with the best UCB score (`explored=True`). When
    the top available kind already has `EXPLORE_AFTER` tries, the agent looks
    at lower kinds: any close in score (at least `explore_ratio` of the top,
    which drops when the top kind trends down) or with a higher UCB score is
    a candidate, and the one with the best UCB score is tried once so its
    real rate can be learned.
    """
    ranked = [c for c in candidates if isinstance(c, dict)]
    available = available_candidates(ranked, memory)
    if not available:
        return None, False
    top = available[0]
    explored = bool(ranked) and top is not ranked[0]
    if explored:
        pick = max(available, key=lambda c: (
            ucb_score(c, memory), float(c.get("score") or 0.0)))
        return pick, True
    if _tries(top.get("kind"), memory) >= EXPLORE_AFTER:
        top_score = float(top.get("score") or 0.0)
        top_ucb = ucb_score(top, memory)
        ratio = explore_ratio(top.get("kind"), memory)
        lower = []
        for candidate in available[1:]:
            if candidate.get("kind") == top.get("kind"):
                continue
            close = float(candidate.get("score") or 0.0) >= ratio * top_score
            if close or ucb_score(candidate, memory) >= top_ucb:
                lower.append(candidate)
        if lower:
            pick = max(lower, key=lambda c: (ucb_score(c, memory), c.get("score", 0.0)))
            return pick, True
    return top, explored


def decide(observation, memory=None) -> list:
    """Rank safe actions from the observation and the learned success rates."""
    memory = memory if isinstance(memory, dict) else empty_memory()
    checks = {c.get("name"): c for c in observation.get("checks", []) if isinstance(c, dict)}
    candidates: dict = {}

    def add(kind, context, base, reason, expected):
        cid = "%s:%s" % (kind, context)
        if cid in candidates:
            return
        candidates[cid] = {
            "id": cid,
            "kind": kind,
            "context": context,
            "title": title_for(kind, context),
            "reason": reason,
            "base": round(float(base), 4),
            "score": round(float(base) * (0.25 + 0.75 * effective_rate(kind, context, memory)), 4),
            "expected": expected,
        }

    version = observation.get("version") or "the shipped version"
    check = checks.get("version_consistency")
    if check and not check.get("ok"):
        add("sync_version", "version", 0.98, check.get("detail", ""),
            "version files agree on %s" % version)

    check = checks.get("memory_validity")
    if check and not check.get("ok"):
        add("repair_memory", "memory", 0.96, check.get("detail", ""),
            "a valid .agent/memory.json")

    check = checks.get("memory_consistency")
    if check and not check.get("ok"):
        add("sync_memory_stats", "memory_consistency", 0.87, check.get("detail", ""),
            "memory stats match the history rows")

    check = checks.get("workflow_hygiene")
    if check and not check.get("ok"):
        detail = check.get("detail", "")
        paths = []
        for found in re.findall(r"(\.github/workflows/[\w.\-]+\.ya?ml)", detail):
            if found not in paths:
                paths.append(found)
        for path in (paths or ["workflows"]):
            add("fix_workflow_hygiene", path, 0.9, detail,
                "the workflow passes the hygiene check")

    check = checks.get("readme_truth")
    if check and not check.get("ok") and "missing commands:" in (check.get("detail") or ""):
        add("sync_readme_commands", "readme_commands", 0.85, check.get("detail", ""),
            "README names every CLI command")

    check = checks.get("readme_cli")
    if check and not check.get("ok"):
        add("sync_readme_flags", "readme_flags", 0.84, check.get("detail", ""),
            "README names every visible CLI flag")

    check = checks.get("agent_ignore")
    if check and not check.get("ok"):
        add("fix_gitignore", "agent_ignore", 0.7, check.get("detail", ""),
            ".gitignore covers local agent state and keeps memory.json tracked")

    check = checks.get("installer_deps")
    if check and not check.get("ok"):
        add("sync_installer_deps", "installer_manifest", 0.86, check.get("detail", ""),
            "installer-manifest.json matches the pyproject runtime dependencies")

    check = checks.get("installer_probe")
    if check and not check.get("ok"):
        add("sync_installer_probe", "installer_probe", 0.85, check.get("detail", ""),
            "installer.py runtime probe imports every manifest package")

    check = checks.get("release_notes_assets")
    if check and not check.get("ok"):
        add("sync_release_notes_assets", "release_notes_assets", 0.82, check.get("detail", ""),
            "docs/RELEASE_NOTES.md lists every release asset")

    check = checks.get("readme_release_assets")
    if check and not check.get("ok"):
        add("sync_readme_release_assets", "readme_release_assets", 0.83,
            check.get("detail", ""), "README.md release line lists every release asset")

    check = checks.get("workflow_release_assets")
    if check and not check.get("ok"):
        add("sync_workflow_release_assets", "workflow_release_assets", 0.81,
            check.get("detail", ""), "windows-release.yml publishes and verifies every release asset")

    docs_check = checks.get("docs_counts")
    if (docs_check and not docs_check.get("ok")
            and "no fresh test count cache" not in (docs_check.get("detail") or "")):
        add("sync_docs_counts", "docs_counts", 0.8, docs_check.get("detail", ""),
            "README and docs state the real test counts")

    if _memory_needs_compaction(memory):
        add("compact_memory", "memory", 0.6,
            "history is over the cap or the blocked list repeats an entry",
            "memory trimmed to the cap")

    cache_check = checks.get("tests_cache")
    cache_needs_refresh = bool(
        cache_check and not cache_check.get("ok")
        and not (cache_check.get("detail") or "").startswith("failed:"))
    if (docs_check and not docs_check.get("ok")
            and "no fresh test count cache" in (docs_check.get("detail") or "")):
        cache_needs_refresh = True
    if cache_needs_refresh:
        detail = ((cache_check or {}).get("detail")
                  or (docs_check or {}).get("detail", ""))
        add("refresh_tests_cache", "tests_cache", 0.55, detail,
            "a fresh .agent/tests-cache.json with real test counts")

    return sorted(candidates.values(),
                  key=lambda c: (-c["score"], -c["base"], c["kind"], c["context"]))


# --------------------------------------------------------------------------- #
# act
# --------------------------------------------------------------------------- #


def _apply_writes(base, changes, dry, verb):
    changed = sorted(changes)
    if dry:
        return {"ok": True, "changed": changed,
                "detail": "dry run: would %s %s" % (verb, ", ".join(changed))}
    written = []
    for rel in changed:
        try:
            _write(base, rel, changes[rel])
        except OSError as error:
            return {"ok": False, "changed": written,
                    "detail": "write failed for %s: %s" % (rel, error)}
        written.append(rel)
    return {"ok": True, "changed": written, "detail": ""}


def _act_sync_version(base, context, dry, options):
    info = _version_info(base)
    version = info.get("canonical")
    if not version:
        return {"ok": False, "changed": [],
                "detail": "no version found in pyproject.toml, vanta/__init__.py or .github/version"}
    changes = {}

    def sub(relative, transform):
        text = _read(base, relative)
        if text is None:
            return
        new = transform(text)
        if new is not None and new != text:
            changes[relative] = new

    sub(".github/version", lambda text: version + "\n")
    sub("vanta/__init__.py", lambda text: re.sub(
        r'(__version__\s*=\s*")\d+\.\d+\.\d+(")', r"\g<1>%s\g<2>" % version, text, count=1))
    sub("pyproject.toml", lambda text: re.sub(
        r'^(version\s*=\s*")\d+\.\d+\.\d+(")', r"\g<1>%s\g<2>" % version,
        text, count=1, flags=re.MULTILINE))

    def fix_readme(text):
        new = re.sub(r"(badge/Download-VANTA%20)\d+\.\d+\.\d+(-)",
                     r"\g<1>%s\g<2>" % version, text, count=1)
        new = re.sub(r"(releases/latest/download/VANTA-Setup-)\d+\.\d+\.\d+(\.exe)",
                     r"\g<1>%s\g<2>" % version, new, count=1)
        block = _INSTALL_BLOCK.search(new)
        if block:
            start, end = block.span()
            fixed = re.sub(r"(`VANTA-Setup-)\d+\.\d+\.\d+(\.exe`)",
                           r"\g<1>%s\g<2>" % version, new[start:end], count=1)
            new = new[:start] + fixed + new[end:]
        return new

    sub("README.md", fix_readme)
    sub("SECURITY.md", lambda text: re.sub(
        r"(currently `v)\d+\.\d+\.\d+(`)", r"\g<1>%s\g<2>" % version, text, count=1))
    sub("docs/RELEASES.md", lambda text: re.sub(
        r"(The current release\s+is \*\*v)\d+\.\d+\.\d+(\*\*)",
        r"\g<1>%s\g<2>" % version, text, count=1))
    if not changes:
        return {"ok": True, "changed": [], "detail": "version files already state %s" % version}
    applied = _apply_writes(base, changes, dry, "set %s in" % version)
    if not applied["ok"] or dry:
        return applied
    after = _version_info(base)
    if after["problems"]:
        return {"ok": False, "changed": applied["changed"],
                "detail": "still out of sync: %s" % "; ".join(after["problems"])}
    return {"ok": True, "changed": applied["changed"],
            "detail": "set %s in %s" % (version, ", ".join(applied["changed"]))}


def _act_sync_readme_commands(base, context, dry, options):
    readme = _read(base, "README.md")
    if readme is None:
        return {"ok": False, "changed": [], "detail": "README.md is missing"}
    commands = _root_commands(base)
    documented = set(re.findall(r"(?:vanta\.cmd|python -m vanta)\s+([a-z][a-z0-9-]*)", readme))
    missing = [cmd for cmd in commands if cmd not in documented]
    if not missing:
        return {"ok": True, "changed": [], "detail": "README names every command"}
    lines = readme.split("\n")
    index = next((i for i, line in enumerate(lines) if line.startswith("- Helpers: ")), None)
    if index is None:
        return {"ok": False, "changed": [],
                "detail": "README has no Helpers line; add the missing commands by hand: %s"
                          % ", ".join(missing)}
    existing = re.findall(r"python -m vanta\s+([a-z][a-z0-9-]*)", lines[index])
    ordered = [cmd for cmd in commands if cmd in existing or cmd in missing]
    items = ["`python -m vanta %s`" % cmd for cmd in ordered]
    new_line = ("- Helpers: %s." % items[0]) if len(items) == 1 else (
        "- Helpers: %s and %s." % (", ".join(items[:-1]), items[-1]))
    lines[index] = new_line
    new_readme = "\n".join(lines)
    if new_readme == readme:
        return {"ok": True, "changed": [], "detail": "README names every command"}
    if dry:
        return {"ok": True, "changed": ["README.md"],
                "detail": "dry run: would add %s to the Helpers line" % ", ".join(missing)}
    try:
        _write(base, "README.md", new_readme)
    except OSError as error:
        return {"ok": False, "changed": [], "detail": "write failed for README.md: %s" % error}
    still = [cmd for cmd in commands
             if cmd not in set(re.findall(
                 r"(?:vanta\.cmd|python -m vanta)\s+([a-z][a-z0-9-]*)", new_readme))]
    if still:
        return {"ok": False, "changed": ["README.md"],
                "detail": "README still misses commands: %s" % ", ".join(still)}
    return {"ok": True, "changed": ["README.md"],
            "detail": "added commands to the Helpers line: %s" % ", ".join(missing)}


_OPTIONS_HEADING = "## Command-line options"


def _readme_flag_missing(root, cache=None, flags_by_source=None):
    """Missing visible flags grouped by the command that registers them."""
    readme = _read(root, "README.md", cache) or ""
    named = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", readme))
    flags = flags_by_source if isinstance(flags_by_source, dict) else _cli_flags(root, cache)
    grouped = {}
    order = []
    for relative in README_SOURCES:
        if relative in SUBCOMMAND_SOURCES:
            continue
        command = SOURCE_COMMANDS.get(relative, relative)
        for flag in flags.get(relative, []):
            if flag in named:
                continue
            if command not in grouped:
                grouped[command] = []
                order.append(command)
            if flag not in grouped[command]:
                grouped[command].append(flag)
                named.add(flag)
    return grouped, order


def _flags_phrase(flags) -> str:
    items = ["`%s`" % flag for flag in flags]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _append_flags_to_list(existing, flags) -> str:
    existing = existing.strip()
    if not existing:
        return _flags_phrase(flags)
    if " and " in existing:
        head, _sep, tail = existing.rpartition(" and ")
        existing = head + ", " + tail
    if len(flags) == 1:
        return existing + " and " + _flags_phrase(flags)
    return existing + ", " + _flags_phrase(flags)


def _add_flags_to_options(readme, grouped, order):
    """Add missing flags into the Command-line options section, in place."""
    lines = readme.replace("\r\n", "\n").split("\n")
    start = next((i for i, line in enumerate(lines) if line.strip() == _OPTIONS_HEADING), None)
    if start is None:
        return None, []
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    section = lines[start:end]
    added = []
    helper_index = next((i for i, line in enumerate(section) if line.startswith("`setup` adds ")), None)
    for command in order:
        flags = grouped.get(command) or []
        if not flags:
            continue
        if command.startswith("python -m "):
            prefix = "`%s` accepts " % command
            idx = next((i for i, line in enumerate(section) if line.startswith(prefix)), None)
            if idx is not None:
                line = section[idx].rstrip()
                body = line[len(prefix):]
                if body.endswith("."):
                    section[idx] = line[:len(prefix)] + _append_flags_to_list(body[:-1], flags) + "."
                else:
                    section[idx] = line[:len(prefix)] + _append_flags_to_list(body, flags)
                added.append("%s %s" % (command, " ".join(flags)))
                continue
        pattern = re.compile(r"(`%s` adds )([^.;]*)" % re.escape(command))
        replaced = False
        for i, line in enumerate(section):
            match = pattern.search(line)
            if match:
                joined = _append_flags_to_list(match.group(2), flags)
                section[i] = line[:match.start()] + match.group(1) + joined + line[match.end():]
                added.append("%s %s" % (command, " ".join(flags)))
                replaced = True
                break
        if replaced:
            continue
        sentence = "`%s` adds %s." % (command, _flags_phrase(flags))
        if helper_index is not None:
            section[helper_index] = section[helper_index].rstrip() + " " + sentence
        else:
            section.append("")
            section.append(sentence)
            helper_index = len(section) - 1
        added.append("%s %s" % (command, " ".join(flags)))
    if not added:
        return readme, []
    lines[start:end] = section
    text = "\n".join(lines)
    if not text.endswith("\n"):
        text += "\n"
    return text, added


def _act_sync_readme_flags(base, context, dry, options):
    grouped, order = _readme_flag_missing(base)
    if not grouped:
        return {"ok": True, "changed": [], "detail": "README names every visible CLI flag"}
    readme = _read(base, "README.md")
    if readme is None:
        return {"ok": False, "changed": [], "detail": "README.md is missing"}
    new_text, added = _add_flags_to_options(readme, grouped, order)
    if new_text is None:
        return {"ok": False, "changed": [],
                "detail": "README has no Command-line options section"}
    if dry:
        return {"ok": True, "changed": ["README.md"],
                "detail": "dry run: would add flags to README: %s" % ", ".join(added)}
    try:
        _write(base, "README.md", new_text)
    except OSError as error:
        return {"ok": False, "changed": [], "detail": "write failed for README.md: %s" % error}
    remaining = _readme_cli_problems(base)
    if remaining:
        return {"ok": False, "changed": ["README.md"],
                "detail": "README still misses flags: %s" % ", ".join(remaining)}
    return {"ok": True, "changed": ["README.md"],
            "detail": "added flags to README: %s" % ", ".join(added)}


def _act_fix_gitignore(base, context, dry, options):
    text = _read(base, ".gitignore")
    if text is None:
        text = ""
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    stripped = [line.strip() for line in lines]
    broad = [line for line in stripped if line in BROAD_AGENT_IGNORES]
    if broad:
        lines = [line for line in lines if line.strip() not in BROAD_AGENT_IGNORES]
    missing = [pattern for pattern in AGENT_IGNORES
               if pattern not in [line.strip() for line in lines]]
    if not broad and not missing:
        return {"ok": True, "changed": [],
                "detail": "agent state already ignored and memory stays tracked"}
    if missing:
        if lines and lines[-1].strip():
            lines.append("")
        if "# The repo agent keeps its memory in the tree" not in text:
            lines.append("# The repo agent keeps its memory in the tree; the test cache and archives")
            lines.append("# are local state.")
        lines.extend(missing)
    new_text = "\n".join(lines).rstrip("\n") + "\n"
    change = ", ".join(missing or ["removed broad .agent ignore"])
    if dry:
        return {"ok": True, "changed": [".gitignore"],
                "detail": "dry run: would update .gitignore (%s)" % change}
    try:
        _write(base, ".gitignore", new_text)
    except OSError as error:
        return {"ok": False, "changed": [], "detail": "write failed for .gitignore: %s" % error}
    remaining = _agent_ignore_problems(base)
    if remaining:
        return {"ok": False, "changed": [".gitignore"], "detail": "; ".join(remaining)}
    return {"ok": True, "changed": [".gitignore"],
            "detail": "updated .gitignore for agent state (%s)" % change}


def _act_sync_installer_deps(base, context, dry, options):
    expected, order = _runtime_dependencies(base)
    if not expected:
        return {"ok": False, "changed": [],
                "detail": "pyproject.toml has no runtime dependencies to compare"}
    data, problem = _installer_manifest(base)
    if problem:
        return {"ok": False, "changed": [], "detail": problem}
    current = list(data.get("dependencies") or [])
    new_list = []
    changed_items = []
    seen = set()
    for spec in current:
        if not isinstance(spec, str):
            new_list.append(spec)
            continue
        name = _dep_name(spec)
        if name in expected and name not in seen:
            want = expected[name]
            new_list.append(want)
            if spec.strip() != want:
                changed_items.append("%s -> %s" % (spec.strip(), want))
            seen.add(name)
        else:
            new_list.append(spec)
    for name in order:
        if name not in seen:
            new_list.append(expected[name])
            changed_items.append("added %s" % expected[name])
            seen.add(name)
    if not changed_items:
        return {"ok": True, "changed": [],
                "detail": "installer dependencies already match pyproject"}
    if dry:
        return {"ok": True, "changed": ["installer-manifest.json"],
                "detail": "dry run: would update installer-manifest.json (%s)"
                          % ", ".join(changed_items)}
    original = _read(base, "installer-manifest.json") or ""
    updated = dict(data)
    updated["dependencies"] = new_list
    text = json.dumps(updated, indent=2) + ("\n" if original.endswith("\n") else "")
    try:
        _write(base, "installer-manifest.json", text)
    except OSError as error:
        return {"ok": False, "changed": [],
                "detail": "write failed for installer-manifest.json: %s" % error}
    ok, detail = _installer_deps_check(base)
    if not ok:
        return {"ok": False, "changed": ["installer-manifest.json"], "detail": detail}
    return {"ok": True, "changed": ["installer-manifest.json"],
            "detail": "updated installer-manifest.json (%s)" % ", ".join(changed_items)}


def _act_sync_installer_probe(base, context, dry, options):
    text = _read(base, "installer.py")
    if text is None:
        return {"ok": False, "changed": [], "detail": "installer.py is missing"}
    required, problem = _installer_probe_required(base)
    if problem:
        return {"ok": False, "changed": [], "detail": problem}
    modules, match = _installer_probe_modules(text)
    if modules is None:
        return {"ok": False, "changed": [],
                "detail": "installer.py has no runtime probe import line"}
    missing = [module for module in required if module not in modules]
    if not missing:
        return {"ok": True, "changed": [],
                "detail": "installer runtime probe already imports every manifest package"}
    if dry:
        return {"ok": True, "changed": ["installer.py"],
                "detail": "dry run: would add %s to the installer runtime probe"
                          % ", ".join(missing)}
    new_modules = modules + missing
    start, end = match.span(1)
    new_text = text[:start] + ", ".join(new_modules) + text[end:]
    try:
        _write(base, "installer.py", new_text)
    except OSError as error:
        return {"ok": False, "changed": [],
                "detail": "write failed for installer.py: %s" % error}
    ok, detail = _installer_probe_check(base)
    if not ok:
        return {"ok": False, "changed": ["installer.py"], "detail": detail}
    return {"ok": True, "changed": ["installer.py"],
            "detail": "added %s to the installer runtime probe" % ", ".join(missing)}


def _act_sync_release_notes_assets(base, context, dry, options):
    info = _version_info(base)
    version = info.get("canonical")
    if not version:
        return {"ok": False, "changed": [],
                "detail": "no version to sync release notes assets"}
    notes = _read(base, "docs/RELEASE_NOTES.md")
    if notes is None:
        return {"ok": False, "changed": [],
                "detail": "docs/RELEASE_NOTES.md is missing"}
    span = _release_notes_section(notes, version)
    if span is None:
        return {"ok": False, "changed": [],
                "detail": "docs/RELEASE_NOTES.md has no # VANTA %s section" % version}
    assets = _release_assets(version)
    section = notes[span[0]:span[1]]
    missing = [asset for asset in assets if not _asset_listed(section, asset)]
    if not missing:
        return {"ok": True, "changed": [],
                "detail": "docs/RELEASE_NOTES.md already lists every release asset"}
    line = "- Assets: %s." % ", ".join(assets)
    existing = re.search(r"^- Assets:.*$", section, re.MULTILINE)
    if existing:
        new_section = section[:existing.start()] + line + section[existing.end():]
    else:
        body = section.rstrip("\n")
        tail = "\n" if span[1] < len(notes) else ""
        new_section = body + "\n\n" + line + "\n" + tail
    new_text = notes[:span[0]] + new_section + notes[span[1]:]
    if dry:
        return {"ok": True, "changed": ["docs/RELEASE_NOTES.md"],
                "detail": "dry run: would add release assets to docs/RELEASE_NOTES.md"}
    try:
        _write(base, "docs/RELEASE_NOTES.md", new_text)
    except OSError as error:
        return {"ok": False, "changed": [],
                "detail": "write failed for docs/RELEASE_NOTES.md: %s" % error}
    ok, detail = _release_notes_assets_check(base)
    if not ok:
        return {"ok": False, "changed": ["docs/RELEASE_NOTES.md"], "detail": detail}
    return {"ok": True, "changed": ["docs/RELEASE_NOTES.md"],
            "detail": "added release assets to docs/RELEASE_NOTES.md"}


def _act_sync_readme_release_assets(base, context, dry, options):
    info = _version_info(base)
    version = info.get("canonical")
    if not version:
        return {"ok": False, "changed": [],
                "detail": "no version to sync README release assets"}
    readme = _read(base, "README.md")
    if readme is None:
        return {"ok": False, "changed": [], "detail": "README.md is missing"}
    span = _readme_release_section(readme, version)
    if span is None:
        return {"ok": False, "changed": [],
                "detail": "README.md has no Release [%s] line" % version}
    assets = _release_assets(version)
    section = readme[span[0]:span[1]]
    missing = [asset for asset in assets if not _asset_listed(section, asset)]
    if not missing:
        return {"ok": True, "changed": [],
                "detail": "README.md release line already lists every release asset"}
    sentence = "Assets: %s." % ", ".join("`%s`" % asset for asset in assets)
    existing = re.search(r"Assets:[^\n]*", section)
    if existing:
        new_section = section[:existing.start()] + sentence + section[existing.end():]
    else:
        new_section = section.rstrip() + " " + sentence
    new_text = readme[:span[0]] + new_section + readme[span[1]:]
    if dry:
        return {"ok": True, "changed": ["README.md"],
                "detail": "dry run: would add release assets to README.md"}
    try:
        _write(base, "README.md", new_text)
    except OSError as error:
        return {"ok": False, "changed": [],
                "detail": "write failed for README.md: %s" % error}
    ok, detail = _readme_release_assets_check(base)
    if not ok:
        return {"ok": False, "changed": ["README.md"], "detail": detail}
    return {"ok": True, "changed": ["README.md"],
            "detail": "added release assets to README.md"}


def _act_sync_workflow_release_assets(base, context, dry, options):
    info = _version_info(base)
    version = info.get("canonical")
    if not version:
        return {"ok": False, "changed": [],
                "detail": "no version to sync workflow release assets"}
    text = _read(base, RELEASE_WORKFLOW_REL)
    if text is None:
        return {"ok": False, "changed": [],
                "detail": "%s is missing" % RELEASE_WORKFLOW_REL}
    match, _patterns, missing_publish, missing_verify = _workflow_release_asset_gaps(
        text, version)
    if not missing_publish and not missing_verify:
        return {"ok": True, "changed": [],
                "detail": "windows-release.yml already publishes and verifies every release asset"}
    if match is None:
        return {"ok": False, "changed": [],
                "detail": "windows-release.yml has no $files list"}
    if missing_verify and not re.search(r"gh release download \$tag", text):
        return {"ok": False, "changed": [],
                "detail": "windows-release.yml has no gh release download line"}
    specs = {asset: (publish_token, verify_tokens)
             for asset, publish_token, verify_tokens in _release_workflow_assets(version)}
    new_text = text
    if missing_publish:
        block = match.group(1)
        trailing_match = re.search(r"\s*$", block)
        trailing = trailing_match.group(0)
        body = block[:len(block) - len(trailing)].rstrip()
        if body and not body.endswith(","):
            body += ","
        indent_match = re.search(r"\n([ \t]+)\"", block)
        indent = indent_match.group(1) if indent_match else "            "
        tokens = [specs[asset][0] for asset in missing_publish]
        for index, token in enumerate(tokens):
            entry = '"%s"' % ("LICENSE" if token == "LICENSE" else "dist/" + token)
            suffix = "," if index < len(tokens) - 1 else ""
            body += "\n" + indent + entry + suffix
        new_text = text[:match.start(1)] + body + trailing + text[match.end(1):]
    if missing_verify:
        line_match = re.search(r"^.*gh release download \$tag.*$", new_text, re.MULTILINE)
        line = line_match.group(0)
        for asset in missing_verify:
            tokens = specs[asset][1]
            token = "$setupName" if "$setupName" in tokens else tokens[0]
            line = line.replace(" --dir ", " --pattern %s --dir " % token, 1)
        new_text = new_text[:line_match.start()] + line + new_text[line_match.end():]
    if dry:
        return {"ok": True, "changed": [RELEASE_WORKFLOW_REL],
                "detail": "dry run: would add release assets to %s" % RELEASE_WORKFLOW_REL}
    try:
        _write(base, RELEASE_WORKFLOW_REL, new_text)
    except OSError as error:
        return {"ok": False, "changed": [],
                "detail": "write failed for %s: %s" % (RELEASE_WORKFLOW_REL, error)}
    ok, detail = _workflow_release_assets_check(base)
    if not ok:
        return {"ok": False, "changed": [RELEASE_WORKFLOW_REL], "detail": detail}
    return {"ok": True, "changed": [RELEASE_WORKFLOW_REL],
            "detail": "added release assets to %s" % RELEASE_WORKFLOW_REL}


def _act_sync_memory_stats(base, context, dry, options):
    memory, state = load_memory(base)
    if state != "ok":
        return {"ok": False, "changed": [], "detail": "memory file is not valid"}
    history = memory.get("history") if isinstance(memory.get("history"), list) else []
    problems = _memory_consistency_problems(memory)
    if not problems:
        if len(history) >= HISTORY_CAP:
            detail = "memory stats already match (history capped at %d)" % HISTORY_CAP
        else:
            detail = "memory stats already match %d history entries" % len(history)
        return {"ok": True, "changed": [], "detail": detail}
    if len(history) >= HISTORY_CAP:
        return {"ok": False, "changed": [],
                "detail": "history is capped at %d; cannot rebuild all-time stats from it"
                          % HISTORY_CAP}
    reason = "; ".join(problems[:3])
    if dry:
        return {"ok": True, "changed": [MEMORY_REL],
                "detail": "dry run: would rebuild memory stats from %d history entries (%s)" % (
                    len(history), reason)}
    updated = dict(memory)
    updated["stats"] = _stats_from_history(history)
    if not _save_memory(base, updated):
        return {"ok": False, "changed": [], "detail": "write failed for %s" % MEMORY_REL}
    ok, detail = _memory_consistency_check(base)
    if not ok:
        return {"ok": False, "changed": [MEMORY_REL], "detail": detail}
    return {"ok": True, "changed": [MEMORY_REL],
            "detail": "rebuilt memory stats from %d history entries (%s)" % (
                len(history), reason)}


def _suite_counts(root) -> dict:
    """Count the real headless and window suites, the same way the docs test does."""
    import unittest
    script_path = os.path.join(root, "scripts", "headless_suite.py")
    if not os.path.isfile(script_path):
        script_path = os.path.join(default_root(), "scripts", "headless_suite.py")
    spec = importlib.util.spec_from_file_location("vanta_agent_headless_suite", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load scripts/headless_suite.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    loader = unittest.defaultTestLoader
    previous = os.environ.get("VANTA_TK")
    os.environ["VANTA_TK"] = "1"
    try:
        suite, _skipped = script.load(root)
        headless = suite.countTestCases()
        window = 0
        for name in script.WINDOW_MODULES:
            try:
                window += loader.loadTestsFromName("tests." + name).countTestCases()
            except unittest.SkipTest:
                continue
    finally:
        if previous is None:
            os.environ.pop("VANTA_TK", None)
        else:
            os.environ["VANTA_TK"] = previous
        for name in script.WINDOW_MODULES:
            sys.modules.pop("tests." + name, None)
    return {"total": headless + window, "headless": headless, "window": window}


def _act_sync_docs_counts(base, context, dry, options):
    counts = None
    cache, state = _tests_cache_info(base)
    version = _version_info(base).get("canonical")
    if cache and state == "ok" and _cache_is_fresh(cache, version):
        suite = cache.get("suite")
        if (isinstance(suite, dict) and all(
                isinstance(suite.get(key), int) and not isinstance(suite.get(key), bool)
                for key in ("total", "headless", "window"))):
            counts = {"total": suite["total"], "headless": suite["headless"],
                      "window": suite["window"]}
    if counts is None:
        counts = _suite_counts(base)
    changes = {}
    for name in DOCS:
        text = _read(base, name)
        if text is None:
            continue
        new, changed_count = _rewrite_counts(text, counts)
        if changed_count:
            changes[name] = new
    if not changes:
        problems = _doc_count_problems(base, counts)
        if problems:
            return {"ok": False, "changed": [],
                    "detail": "could not update counts safely: %s" % "; ".join(problems[:5])}
        return {"ok": True, "changed": [],
                "detail": "docs already state %d tests (%d headless, %d Tk-window)" % (
                    counts["total"], counts["headless"], counts["window"])}
    remaining = []
    for name in DOCS:
        text = changes.get(name, _read(base, name) or "")
        for (start, end), expected in sorted(_count_spans(text, counts).items()):
            if _number(text[start:end]) != expected:
                remaining.append("%s:%d" % (name, text.count("\n", 0, start) + 1))
    if remaining:
        return {"ok": False, "changed": [],
                "detail": "could not update counts safely at %s" % ", ".join(remaining[:5])}
    applied = _apply_writes(base, changes, dry, "update test counts in")
    if not applied["ok"] or dry:
        return applied
    return {"ok": True, "changed": applied["changed"],
            "detail": "docs state %d tests (%d headless, %d Tk-window)" % (
                counts["total"], counts["headless"], counts["window"])}


def _fix_hygiene_lines(tool, lines):
    lines = list(lines)
    for name, block in tool.jobs(lines):
        if any(tool.TIMEOUT.match(line) for line in block):
            continue
        header = next((i for i, line in enumerate(lines)
                       if re.match(r"^  %s:\s*$" % re.escape(name), line)), None)
        if header is None:
            continue
        filled = False
        for i in range(header + 1, len(lines)):
            if re.match(r"^  [^\s:#][^:#]*?:\s*$", lines[i]):
                break
            if re.match(r"^    timeout-minutes:\s*$", lines[i]):
                lines[i] = "    timeout-minutes: 30"
                filled = True
                break
        if filled:
            continue
        insert_at = header + 1
        for i in range(header + 1, len(lines)):
            if re.match(r"^  [^\s:#][^:#]*?:\s*$", lines[i]):
                break
            if re.match(r"^    runs-on:", lines[i]):
                insert_at = i + 1
                break
            if re.match(r"^    steps:", lines[i]):
                break
        lines.insert(insert_at, "    timeout-minutes: 30")
    if not tool.pushes(lines):
        i = 0
        while i < len(lines):
            line = lines[i]
            if not tool.is_comment(line) and tool.CHECKOUT.match(line):
                window = lines[i + 1:i + 9]
                if not any("persist-credentials:" in item
                           for item in window if not tool.is_comment(item)):
                    indent = len(line) - len(line.lstrip())
                    with_idx = None
                    for j in range(i + 1, min(len(lines), i + 9)):
                        candidate = lines[j]
                        if not candidate.strip() or tool.is_comment(candidate):
                            continue
                        cand_indent = len(candidate) - len(candidate.lstrip())
                        if cand_indent <= indent:
                            break
                        if candidate.strip() == "with:":
                            with_idx = j
                            break
                        if not candidate.strip().startswith("- "):
                            break
                    if with_idx is not None:
                        base_indent = len(lines[with_idx]) - len(lines[with_idx].lstrip())
                        lines.insert(with_idx + 1,
                                     " " * (base_indent + 2) + "persist-credentials: false")
                    else:
                        lines.insert(i + 1, " " * (indent + 4) + "persist-credentials: false")
                        lines.insert(i + 1, " " * (indent + 2) + "with:")
                    i += 1
            i += 1
    return lines


def _act_fix_workflow_hygiene(base, context, dry, options):
    tool = _load_tool(base, "tools/check_workflow_hygiene.py")
    rel = context if context and context != "workflows" else None
    if rel:
        paths = [os.path.join(base, rel)]
    else:
        paths = sorted(Path(base, ".github", "workflows").glob("*.yml"))
    paths = [Path(path) for path in paths if os.path.isfile(path)]
    if not paths:
        return {"ok": False, "changed": [],
                "detail": "no workflow file at %s" % (rel or ".github/workflows")}
    changed = []
    remaining = []
    for path in paths:
        rel_path = os.path.relpath(str(path), base).replace(os.sep, "/")
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            return {"ok": False, "changed": changed,
                    "detail": "cannot read %s: %s" % (rel_path, error)}
        normalized = text.replace("\r\n", "\n")
        new_text = "\n".join(_fix_hygiene_lines(tool, normalized.split("\n")))
        if new_text != normalized:
            if not dry:
                try:
                    _write(base, rel_path, new_text)
                except OSError as error:
                    return {"ok": False, "changed": changed,
                            "detail": "write failed for %s: %s" % (rel_path, error)}
            changed.append(rel_path)
        if not dry:
            remaining.extend(tool.file_problems(path))
    if dry:
        if changed:
            return {"ok": True, "changed": sorted(changed),
                    "detail": "dry run: would fix %s" % ", ".join(sorted(changed))}
        return {"ok": True, "changed": [], "detail": "workflow hygiene already holds"}
    if remaining:
        return {"ok": False, "changed": sorted(changed),
                "detail": "; ".join(remaining[:5])}
    if not changed:
        return {"ok": True, "changed": [], "detail": "workflow hygiene already holds"}
    return {"ok": True, "changed": sorted(changed),
            "detail": "fixed workflow hygiene in %s" % ", ".join(sorted(changed))}


def _parse_unittest(output):
    ran = _RAN_RE.search(output or "")
    if not ran:
        return None, 0, 0
    total = int(ran.group(1))
    failed = 0
    skipped = 0
    failed_match = _FAILED_RE.search(output)
    if failed_match:
        for part in failed_match.group(1).split(","):
            key, _, value = part.strip().partition("=")
            if key in ("failures", "errors") and value.isdigit():
                failed += int(value)
            elif key == "skipped" and value.isdigit():
                skipped = int(value)
    else:
        ok_match = _OK_RE.search(output)
        if ok_match and ok_match.group(1):
            for part in ok_match.group(1).split(","):
                key, _, value = part.strip().partition("=")
                if key == "skipped" and value.isdigit():
                    skipped = int(value)
    return total, failed, skipped


def _act_refresh_tests_cache(base, context, dry, options):
    version = _version_info(base).get("canonical")
    cache, state = _tests_cache_info(base)
    if state == "ok" and _cache_is_fresh(cache, version) and isinstance(cache, dict):
        suite = cache.get("suite")
        if (isinstance(suite, dict) and all(isinstance(suite.get(key), int)
                                            for key in ("total", "headless", "window"))
                and not cache.get("failed")):
            return {"ok": True, "changed": [],
                    "detail": "cache already fresh: %d/%d light tests passed" % (
                        cache.get("passed", 0), cache.get("total", 0))}
    if dry:
        return {"ok": True, "changed": [TESTS_CACHE_REL],
                "detail": "dry run: would run %s and count the full suite" % LIGHT_COMMAND}
    command = [sys.executable, "-m", "unittest", "-q", *LIGHT_TESTS]
    try:
        done = subprocess.run(
            command, cwd=base, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180, **hidden_kwargs())
    except (OSError, subprocess.SubprocessError) as error:
        return {"ok": False, "changed": [], "detail": "test run failed to start: %s" % error}
    output = (done.stdout or "") + "\n" + (done.stderr or "")
    total, failed, skipped = _parse_unittest(output)
    if total is None:
        return {"ok": False, "changed": [],
                "detail": "could not read the test summary: %s" % output.strip()[-160:]}
    passed = max(0, total - failed - skipped)
    try:
        suite = _suite_counts(base)
    except Exception as error:
        return {"ok": False, "changed": [],
                "detail": "could not count the suite: %s" % error}
    data = {
        "version": version,
        "ts": _utc_now(),
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "command": LIGHT_COMMAND,
        "suite": suite,
    }
    try:
        safefile.write_json(os.path.join(base, TESTS_CACHE_REL), data, backup=False)
    except OSError as error:
        return {"ok": False, "changed": [],
                "detail": "write failed for %s: %s" % (TESTS_CACHE_REL, error)}
    if failed:
        return {"ok": False, "changed": [TESTS_CACHE_REL],
                "detail": "failed: %d of %d light tests failed" % (failed, total)}
    return {"ok": True, "changed": [TESTS_CACHE_REL],
            "detail": "%d/%d light tests passed; suite %d tests (%d headless, %d Tk-window)" % (
                passed, total, suite["total"], suite["headless"], suite["window"])}


def _act_repair_memory(base, context, dry, options):
    path = memory_path(base)
    raw = None
    if os.path.exists(path):
        try:
            with open(path, "rb") as handle:
                raw = handle.read()
        except OSError as error:
            return {"ok": False, "changed": [], "detail": "cannot read memory: %s" % error}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            data = None
        if _valid_memory(data):
            return {"ok": True, "changed": [], "detail": "memory is already valid"}
    archive_rel = None
    if raw is not None:
        stamp = _stamp()
        archive_rel = ".agent/memory.corrupt-%s.json" % stamp
        counter = 2
        while os.path.exists(os.path.join(base, archive_rel)):
            archive_rel = ".agent/memory.corrupt-%s-%d.json" % (stamp, counter)
            counter += 1
    if dry:
        return {"ok": True,
                "changed": [MEMORY_REL] + ([archive_rel] if archive_rel else []),
                "detail": "dry run: would write a fresh memory%s" % (
                    " and archive the broken file" if archive_rel else "")}
    changed = []
    if archive_rel and raw is not None:
        try:
            target = os.path.join(base, archive_rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(raw)
        except OSError as error:
            return {"ok": False, "changed": [],
                    "detail": "cannot archive the broken memory: %s" % error}
        changed.append(archive_rel)
    try:
        safefile.write_json(path, empty_memory(), backup=False)
    except OSError as error:
        return {"ok": False, "changed": changed,
                "detail": "write failed for %s: %s" % (MEMORY_REL, error)}
    changed.insert(0, MEMORY_REL)
    return {"ok": True, "changed": changed,
            "detail": "wrote a fresh memory" + (
                " and archived the broken file to %s" % archive_rel if archive_rel else "")}


def _compacted(memory) -> dict:
    out = dict(memory)
    history = memory.get("history")
    if isinstance(history, list):
        out["history"] = [row for row in history if isinstance(row, dict)][-HISTORY_CAP:]
    blocked = memory.get("blocked")
    if isinstance(blocked, list):
        merged = {}
        order = []
        for row in blocked:
            if not isinstance(row, dict):
                continue
            kind = row.get("kind")
            context = row.get("context")
            failures = int(row.get("failures", 0) or 0)
            if not isinstance(kind, str) or not isinstance(context, str) or failures < BLOCK_AFTER:
                continue
            left = cooldown_left(row)
            if left is not None and left <= 0:
                continue
            key = (kind, context)
            if key not in merged:
                since = row.get("since") or _utc_now()
                merged[key] = {"kind": kind, "context": context, "failures": failures,
                               "since": since,
                               "cooldown_until": row.get("cooldown_until")
                               or _utc_after(cooldown_seconds(failures))}
                order.append(key)
            else:
                merged[key]["failures"] = max(merged[key]["failures"], failures)
                if row.get("since") and (not merged[key].get("since")
                                         or row["since"] < merged[key]["since"]):
                    merged[key]["since"] = row["since"]
                if row.get("cooldown_until"):
                    merged[key]["cooldown_until"] = row["cooldown_until"]
        out["blocked"] = [merged[key] for key in order]
    return out


def _act_compact_memory(base, context, dry, options):
    memory, state = load_memory(base)
    if state != "ok":
        return {"ok": False, "changed": [],
                "detail": "memory is %s; repair it first" % state}
    compact = _compacted(memory)
    if compact == memory:
        return {"ok": True, "changed": [], "detail": "memory is already compact"}
    if dry:
        return {"ok": True, "changed": [MEMORY_REL],
                "detail": "dry run: would trim memory to %d history entries" % len(compact["history"])}
    try:
        safefile.write_json(memory_path(base), compact, backup=False)
    except OSError as error:
        return {"ok": False, "changed": [],
                "detail": "write failed for %s: %s" % (MEMORY_REL, error)}
    return {"ok": True, "changed": [MEMORY_REL],
            "detail": "memory trimmed to %d history entries and %d blocked actions" % (
                len(compact["history"]), len(compact["blocked"]))}


_ACTIONS = {
    "sync_version": _act_sync_version,
    "sync_readme_commands": _act_sync_readme_commands,
    "sync_readme_flags": _act_sync_readme_flags,
    "sync_installer_deps": _act_sync_installer_deps,
    "sync_installer_probe": _act_sync_installer_probe,
    "sync_release_notes_assets": _act_sync_release_notes_assets,
    "sync_readme_release_assets": _act_sync_readme_release_assets,
    "sync_workflow_release_assets": _act_sync_workflow_release_assets,
    "sync_memory_stats": _act_sync_memory_stats,
    "sync_docs_counts": _act_sync_docs_counts,
    "fix_workflow_hygiene": _act_fix_workflow_hygiene,
    "fix_gitignore": _act_fix_gitignore,
    "refresh_tests_cache": _act_refresh_tests_cache,
    "repair_memory": _act_repair_memory,
    "compact_memory": _act_compact_memory,
}


def act(candidate, options=None, root=None) -> dict:
    """Apply one candidate for real; `options.dryRun` computes without writing."""
    options = dict(options or {})
    dry = bool(options.get("dryRun", options.get("dry_run", False)))
    base = os.path.abspath(root or options.get("root") or default_root())
    kind = candidate.get("kind") if isinstance(candidate, dict) else None
    context = str(candidate.get("context", "")) if isinstance(candidate, dict) else ""
    handler = _ACTIONS.get(kind)
    if handler is None:
        return {"ok": False, "changed": [], "detail": "unknown action: %s" % kind}
    try:
        return handler(base, context, dry, options)
    except Exception as error:
        return {"ok": False, "changed": [],
                "detail": "%s: %s" % (type(error).__name__, error)}


# --------------------------------------------------------------------------- #
# learn
# --------------------------------------------------------------------------- #


def learn(candidate, result, root=None) -> dict:
    """Save one outcome: stats, streaks, contexts, blocked list and history."""
    base = os.path.abspath(root or default_root())
    memory, state = load_memory(base)
    if state == "corrupt":
        memory = empty_memory()
    now = _utc_now()
    kind = str(candidate.get("kind") or "unknown")
    context = str(candidate.get("context") or "")
    ok = bool(result.get("ok"))
    detail = str(result.get("detail") or "")[:400]
    score = float(candidate.get("score") or 0.0)
    explored = bool(result.get("explored"))
    history = [dict(row) for row in memory.get("history", []) if isinstance(row, dict)]
    history.append({"ts": now, "kind": kind, "context": context,
                    "score": round(score, 4), "ok": ok, "explored": explored,
                    "detail": detail})
    streak = 0
    if not ok:
        streak = 1
        for row in reversed(history[:-1]):
            if row.get("kind") == kind and row.get("context") == context:
                if row.get("ok"):
                    break
                streak += 1
    if len(history) > HISTORY_CAP:
        history = history[-HISTORY_CAP:]
    memory["history"] = history
    stats = dict(memory.get("stats") or {})
    row = dict(stats.get(kind) or {"wins": 0, "losses": 0, "tries": 0, "last": None})
    row["tries"] = int(row.get("tries", 0) or 0) + 1
    if ok:
        row["wins"] = int(row.get("wins", 0) or 0) + 1
        row["streak"] = 0
    else:
        row["losses"] = int(row.get("losses", 0) or 0) + 1
        row["streak"] = streak
    row["best_streak"] = max(int(row.get("best_streak", 0) or 0), streak)
    row["last"] = now
    contexts = dict(row.get("contexts") or {})
    ctx = dict(contexts.get(context) or {"wins": 0, "losses": 0, "tries": 0, "last": None})
    ctx["tries"] = int(ctx.get("tries", 0) or 0) + 1
    if ok:
        ctx["wins"] = int(ctx.get("wins", 0) or 0) + 1
        ctx["streak"] = 0
    else:
        ctx["losses"] = int(ctx.get("losses", 0) or 0) + 1
        ctx["streak"] = streak
    ctx["best_streak"] = max(int(ctx.get("best_streak", 0) or 0), streak)
    ctx["last"] = now
    contexts[context] = ctx
    row["contexts"] = contexts
    stats[kind] = row
    memory["stats"] = stats
    blocked = [dict(entry) for entry in memory.get("blocked", []) if isinstance(entry, dict)]
    match_index = next((i for i, entry in enumerate(blocked)
                        if entry.get("kind") == kind and entry.get("context") == context), None)
    if ok:
        if match_index is not None:
            blocked.pop(match_index)
    elif streak >= BLOCK_AFTER:
        entry = {"kind": kind, "context": context, "failures": streak, "since": now,
                 "cooldown_until": _utc_after(cooldown_seconds(streak))}
        if match_index is not None:
            blocked[match_index] = entry
        else:
            blocked.append(entry)
    memory["blocked"] = blocked
    if not _save_memory(base, memory):
        summary = memory_summary(memory)
        summary["saved"] = False
        return summary
    return memory_summary(memory)


# --------------------------------------------------------------------------- #
# run cycle and reset
# --------------------------------------------------------------------------- #


def _observation_digest(observation) -> dict:
    checks = observation.get("checks") or []
    ci = observation.get("ci")
    return {
        "timestamp": observation.get("timestamp"),
        "version": observation.get("version"),
        "checks": {str(c.get("name")): bool(c.get("ok"))
                   for c in checks if isinstance(c, dict)},
        "failed": [str(c.get("name")) for c in checks
                   if isinstance(c, dict) and not c.get("ok")],
        "tests": observation.get("tests"),
        "ci": ci.get("status", "unknown") if isinstance(ci, dict) else "unknown",
        "deps": observation.get("deps"),
        "errors": list(observation.get("errors") or [])[:5],
    }


def run_cycle(options=None) -> dict:
    """Observe, decide, skip blocked actions, act the best one and learn."""
    options = dict(options or {})
    base = os.path.abspath(options.get("root") or default_root())
    dry = bool(options.get("dryRun", options.get("dry_run", False)))
    check_ci = options.get("check_ci", True)
    observation = observe(base, check_ci=check_ci)
    memory, _state = load_memory(base)
    candidates = decide(observation, memory)
    chosen, explored = choose_candidate(candidates, memory)
    result = None
    if chosen is not None:
        result = act(chosen, {"dryRun": dry, "root": base})
        if explored:
            result["explored"] = True
        if not dry:
            memory, _ = load_memory(base)
            memory["last_observation"] = _observation_digest(observation)
            _save_memory(base, memory)
            learn(chosen, result, base)
            reloaded, reload_state = load_memory(base)
            if reload_state == "ok":
                memory = reloaded
    elif not dry:
        memory["last_observation"] = _observation_digest(observation)
        _save_memory(base, memory)
    summary = memory_summary(memory)
    return {
        "observation": observation,
        "candidates": candidates,
        "chosen": chosen,
        "result": result,
        "memory": {
            "hit_rate": summary["hit_rate"],
            "wins": summary["wins"],
            "tries": summary["tries"],
            "per_kind": summary["per_kind"],
            "blocked": summary["blocked"],
        },
        "report_line": report_line(chosen["title"] if chosen else None, memory),
        "dry_run": dry,
    }


def reset_memory(root=None) -> dict:
    """Archive `.agent/memory.json` and start with a fresh one."""
    base = os.path.abspath(root or default_root())
    path = memory_path(base)
    archived = None
    if os.path.exists(path):
        stamp = _stamp()
        rel = ".agent/memory.archive-%s.json" % stamp
        counter = 2
        while os.path.exists(os.path.join(base, rel)):
            rel = ".agent/memory.archive-%s-%d.json" % (stamp, counter)
            counter += 1
        try:
            with open(path, "rb") as handle:
                raw = handle.read()
            target = os.path.join(base, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(raw)
            archived = rel
        except OSError as error:
            return {"ok": False, "archived": None,
                    "detail": "cannot archive memory: %s" % error}
    try:
        safefile.write_json(path, empty_memory(), backup=False)
    except OSError as error:
        return {"ok": False, "archived": archived,
                "detail": "write failed for %s: %s" % (MEMORY_REL, error)}
    detail = "memory reset" + ("; archived to %s" % archived if archived else "")
    return {"ok": True, "archived": archived, "memory": MEMORY_REL, "detail": detail}


if __name__ == "__main__":
    from .agent_cli import main

    sys.exit(main())
