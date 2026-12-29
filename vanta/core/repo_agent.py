"""The repo agent: observe, decide, act and learn on VANTA's own checks.

No LLM and no chatbot. One cycle reads the repository's real signals, ranks
safe actions with rules, applies the best one and saves the outcome in
`.agent/memory.json`. An action that fails twice on the same context is left
alone; a success clears the block. Every repo shares the same interface:
`observe`, `decide`, `act`, `learn`, `run_cycle` and `status`.

Nothing here imports Tk, captures a frame or opens a window. Every helper
process runs hidden (`hidden_kwargs`).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import safefile
from .input import hidden_kwargs

MEMORY_REL = ".agent/memory.json"
TESTS_CACHE_REL = ".agent/tests-cache.json"
HISTORY_CAP = 200
BLOCK_AFTER = 2
CACHE_MAX_AGE_S = 7 * 24 * 3600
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


def _age_seconds(timestamp) -> float | None:
    if not isinstance(timestamp, str):
        return None
    try:
        then = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return max(0.0, (datetime.now(timezone.utc) - then).total_seconds())


def _read(root, relative):
    try:
        with open(os.path.join(root, relative), encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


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


def rate(kind, memory) -> float:
    """Laplace-prior success rate of one action kind: starts at 0.5."""
    row = (memory.get("stats") or {}).get(kind) if isinstance(memory, dict) else None
    if not isinstance(row, dict):
        return 0.5
    wins = int(row.get("wins", 0) or 0)
    losses = int(row.get("losses", 0) or 0)
    return (wins + 1) / (wins + losses + 2)


def hit_rate(memory) -> float:
    stats = (memory.get("stats") or {}) if isinstance(memory, dict) else {}
    wins = sum(int(row.get("wins", 0) or 0) for row in stats.values() if isinstance(row, dict))
    tries = sum(int(row.get("tries", 0) or 0) for row in stats.values() if isinstance(row, dict))
    return wins / tries if tries else 0.0


def is_blocked(memory, kind, context) -> bool:
    for row in (memory.get("blocked") or []) if isinstance(memory, dict) else []:
        if (isinstance(row, dict) and row.get("kind") == kind
                and row.get("context") == context
                and int(row.get("failures", 0) or 0) >= BLOCK_AFTER):
            return True
    return False


def memory_summary(memory) -> dict:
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
            "rate": round((w + 1) / (w + losses + 2), 4),
            "last": row.get("last"),
        }
    blocked = [
        dict(entry) for entry in ((memory.get("blocked") or []) if isinstance(memory, dict) else [])
        if isinstance(entry, dict) and int(entry.get("failures", 0) or 0) >= BLOCK_AFTER
    ]
    history = memory.get("history") if isinstance(memory, dict) else []
    last = history[-1] if isinstance(history, list) and history else None
    return {
        "hit_rate": round(wins / tries, 4) if tries else 0.0,
        "wins": wins,
        "tries": tries,
        "per_kind": per_kind,
        "blocked": blocked,
        "last": dict(last) if isinstance(last, dict) else None,
    }


def title_for(kind, context="") -> str:
    kind = str(kind or "")
    context = str(context or "")
    if kind == "sync_version":
        return "sync version files"
    if kind == "sync_readme_commands":
        return "sync README commands"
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
    return summary


# --------------------------------------------------------------------------- #
# observe
# --------------------------------------------------------------------------- #


def _first(pattern, text):
    found = pattern.search(text or "")
    return found.group(1) if found else None


def _version_info(root) -> dict:
    pyproject = _read(root, "pyproject.toml") or ""
    init = _read(root, "vanta/__init__.py") or ""
    github_version = (_read(root, ".github/version") or "").strip() or None
    readme = _read(root, "README.md") or ""
    security = _read(root, "SECURITY.md") or ""
    releases = _read(root, "docs/RELEASES.md") or ""
    notes = _read(root, "docs/RELEASE_NOTES.md") or ""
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


def _docs_index_problems(root, info) -> list:
    problems = []
    readme = _read(root, "README.md") or ""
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


def _root_commands(root) -> list:
    text = _read(root, "vanta/__main__.py") or ""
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


def _readme_truth_problems(root):
    readme = _read(root, "README.md") or ""
    accepted = {"--help"}
    for relative in README_SOURCES:
        text = _read(root, relative)
        if not text:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "add_argument"):
                for arg in node.args:
                    if (isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                            and arg.value.startswith("--")):
                        accepted.add(arg.value)
    named = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", readme))
    unknown = sorted(named - accepted)
    commands = _root_commands(root)
    documented = set(re.findall(r"(?:vanta\.cmd|python -m vanta)\s+([a-z][a-z0-9-]*)", readme))
    missing = [cmd for cmd in commands if cmd not in documented]
    problems = []
    if missing:
        problems.append("missing commands: %s" % ", ".join(missing))
    if unknown:
        problems.append("unknown flags: %s" % ", ".join(unknown))
    return problems, missing, unknown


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


def _deps_info(root) -> dict:
    text = _read(root, "pyproject.toml") or ""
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
    repo = None
    try:
        remote = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=root, capture_output=True,
            text=True, timeout=4, **hidden_kwargs())
        if remote.returncode == 0:
            match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", remote.stdout.strip())
            if match:
                repo = match.group(1)
    except (OSError, subprocess.SubprocessError):
        return None
    if not repo:
        return None
    command = [gh, "run", "list", "--repo", repo, "--limit", "1", "--json",
               "name,workflowName,status,conclusion,headSha,url,createdAt"]
    try:
        done = subprocess.run(
            command, cwd=root, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=6, **hidden_kwargs())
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
    info = _version_info(base)
    version = info.get("canonical")
    checks = []

    checks.append({
        "name": "version_consistency",
        "ok": not info["problems"],
        "detail": ("all version files state %s" % version) if not info["problems"]
        else "; ".join(info["problems"]),
    })

    docs_problems = _docs_index_problems(base, info)
    checks.append({
        "name": "docs_index",
        "ok": not docs_problems,
        "detail": ("docs index holds for %s" % version) if not docs_problems
        else "; ".join(docs_problems),
    })

    readme_problems, _missing, _unknown = _readme_truth_problems(base)
    checks.append({
        "name": "readme_truth",
        "ok": not readme_problems,
        "detail": "README flags and commands match the CLI" if not readme_problems
        else "; ".join(readme_problems),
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
        "deps": _deps_info(base),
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
    return False


def available_candidates(candidates, memory) -> list:
    """The candidates that are not blocked by two failures on the same context."""
    return [c for c in candidates if not is_blocked(memory, c.get("kind"), c.get("context"))]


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
            "score": round(float(base) * (0.25 + 0.75 * rate(kind, memory)), 4),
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
            key = (kind, context)
            if key not in merged:
                merged[key] = {"kind": kind, "context": context, "failures": failures,
                               "since": row.get("since") or _utc_now()}
                order.append(key)
            else:
                merged[key]["failures"] = max(merged[key]["failures"], failures)
                if row.get("since") and (not merged[key].get("since")
                                         or row["since"] < merged[key]["since"]):
                    merged[key]["since"] = row["since"]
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
    "sync_docs_counts": _act_sync_docs_counts,
    "fix_workflow_hygiene": _act_fix_workflow_hygiene,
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
    """Save one outcome: stats, blocked list (two failures) and history."""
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
    history = [dict(row) for row in memory.get("history", []) if isinstance(row, dict)]
    history.append({"ts": now, "kind": kind, "context": context,
                    "score": round(score, 4), "ok": ok, "detail": detail})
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
    else:
        row["losses"] = int(row.get("losses", 0) or 0) + 1
    row["last"] = now
    stats[kind] = row
    memory["stats"] = stats
    blocked = [dict(entry) for entry in memory.get("blocked", []) if isinstance(entry, dict)]
    match_index = next((i for i, entry in enumerate(blocked)
                        if entry.get("kind") == kind and entry.get("context") == context), None)
    if ok:
        if match_index is not None:
            blocked.pop(match_index)
    elif streak >= BLOCK_AFTER:
        if match_index is not None:
            blocked[match_index]["failures"] = streak
        else:
            blocked.append({"kind": kind, "context": context,
                            "failures": streak, "since": now})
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
    available = available_candidates(candidates, memory)
    chosen = available[0] if available else None
    result = None
    if chosen is not None:
        result = act(chosen, {"dryRun": dry, "root": base})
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
