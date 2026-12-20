"""Read-only setup check for the Pyla harness.

The function takes saved facts, so tests do not need Pyla, a network or the
real account. The command only reads local files, asks GitHub for the latest
release and caches that answer for six hours. It never installs or changes a
playstyle.
"""

import json
import os
import re
import subprocess
import sys
import time
import urllib.request

API = "https://api.github.com/repos/ezurinho/vanta/releases/latest"
REPO = "ezurinho/vanta"
RELEASES = "https://github.com/ezurinho/vanta/releases"
CACHE_SECONDS = 6 * 60 * 60
MIN_PYTHON = (3, 10)
TAG = re.compile(r"^v?(\d+(?:\.\d+)*)$")


def _parts(value):
    """Version numbers from a tag or version, or None when it is malformed."""
    match = TAG.match(str(value or "").strip())
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _tag(tag):
    """A tag in one spelling: no v prefix, dots between numbers."""
    parts = _parts(tag)
    return ".".join(str(part) for part in parts) if parts else ""


def _newer(latest, version):
    return compare_versions(latest, version) == "newer"


def compare_versions(latest, version):
    """newer, same, older or invalid for a release tag against this copy."""
    a, b = _parts(latest), _parts(version)
    if a is None or b is None:
        return "invalid"
    if a > b:
        return "newer"
    if a < b:
        return "older"
    return "same"


def update_state(version, latest):
    """The update answer for one installed version and one release tag."""
    if not str(latest or "").strip():
        return "unknown"
    return compare_versions(latest, version)


def release_page(tag=""):
    """The release page for a tag, or the list of every release."""
    tag = _tag(tag)
    return RELEASES + ("/tag/v" + tag if tag else "")


def _python_ok(version):
    """True for Python 3.10 or newer, False for an older one, None unknown."""
    try:
        parts = tuple(int(part) for part in str(version).split(".")[:2])
    except ValueError:
        return None
    return parts >= MIN_PYTHON if len(parts) == 2 else None


def _latest_line(version, latest, state):
    """One line with the latest release and what it means for this copy."""
    raw = str(latest or "").strip()
    tag = _tag(raw)
    if not raw:
        return "Not checked - offline" if state == "offline" else "Not checked"
    if not tag:
        return "unknown - invalid release tag '%s'" % raw
    answer = compare_versions(tag, version)
    if answer == "newer":
        return tag + " - update available"
    if answer == "same":
        return tag + " - up to date"
    if answer == "older":
        return tag + " - your copy is newer"
    return "unknown - cannot compare '%s' with '%s'" % (tag, version)


def doctor_report(data):
    """Short lines from saved facts. No side effects, no install."""
    version = str(data.get("version") or "unknown")
    latest = str(data.get("latest") or "").strip()
    state = str(data.get("latest_state") or "").strip()
    playstyle = bool(data.get("playstyle"))
    chart = bool(data.get("chart"))
    report = bool(data.get("report", True))
    peak = bool(data.get("peak", True))
    streak = bool(data.get("streak", True))
    logs = int(data.get("logs") or 0)
    error = str(data.get("last_error") or "").strip()
    python = str(data.get("python") or "").strip()
    python_ok = data.get("python_ok")
    if python_ok is None:
        python_ok = _python_ok(python) if python else None
    log_dir = str(data.get("log_dir") or "").strip()
    log_dir_found = bool(data.get("log_dir_found"))
    missing = "Nothing. The harness can check and replay a match."
    if python_ok is False:
        missing = "Use the release exe, or install Python 3.10 or newer."
    elif not playstyle:
        missing = "The bundled pyla_ball_hawk.pyla is missing from playstyles/."
    elif not chart:
        missing = "Restore playstyle_chart.py from the release."
    elif not report:
        missing = "Use a release with the recent-form report."
    elif not peak:
        missing = "Use a release with the peak-window report."
    elif not streak:
        missing = "Use a release with the strong-streak report."
    elif log_dir and not log_dir_found:
        missing = "Set PYLA_MATCH_LOGS to the folder with match logs."
    elif not logs:
        missing = "Capture one Brawl Ball match log."
    python_line = "Not checked"
    if python:
        python_line = "%s - %s" % (python, "OK" if python_ok else "needs 3.10 or newer")
    log_folder = "Not set"
    if log_dir:
        log_folder = ("Found - " if log_dir_found else "Not found - ") + log_dir
    fix_first = "Ready" if missing.startswith("Nothing") else "Fix one item"
    page = str(data.get("release_url") or "").strip() or release_page(latest)
    notes = list(data.get("notes") or []) or changelog_notes(version)
    return [
        ("Setup", fix_first),
        ("Installed", version),
        ("Latest release", _latest_line(version, latest, state)),
        ("What's new", " · ".join(notes) if notes else "No notes for this version."),
        ("Release page", page),
        ("Python", python_line),
        ("Pyla file", "Found" if playstyle else "Missing - pyla_ball_hawk.pyla"),
        ("Chart", "Ready" if chart else "Missing - playstyle_chart.py"),
        ("Report", "Ready - recent form" if report else "Missing - recent form"),
        ("Peak", "Ready - peak window" if peak else "Missing - peak window"),
        ("Streak", "Ready - strong streak" if streak else "Missing - strong streak"),
        ("Log folder", log_folder),
        ("Match log", str(logs) + " found" if logs else "None - capture one"),
        ("Data needed", missing),
        ("Last error", error or "None recorded"),
    ]


def fetch_release(timeout=4):
    """The latest release tag, page and body, or None. Network errors are silent."""
    try:
        request = urllib.request.Request(
            API, headers={"User-Agent": "pyla-harness-doctor"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
        return {
            "tag": str(data.get("tag_name") or "").strip(),
            "url": str(data.get("html_url") or "").strip(),
            "body": str(data.get("body") or ""),
        }
    except Exception:
        return None


BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.+)$")
LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
NOTES_LIMIT = 2
NOTE_WIDTH = 96


def release_notes(body, limit=NOTES_LIMIT, width=NOTE_WIDTH):
    """The first short bullets of a release body. Headings and prose are skipped."""
    notes = []
    for line in str(body or "").splitlines():
        match = BULLET.match(line)
        if match is None:
            continue
        text = LINK.sub(r"\1", match.group(1))
        text = re.sub(r"[*_`]", "", text).strip()
        if not text:
            continue
        if len(text) > width:
            text = text[: width - 1].rstrip() + "\u2026"
        notes.append(text)
        if len(notes) >= limit:
            break
    return notes


def changelog_notes(version, path=None):
    """The bullets of the running version in the local CHANGELOG, or an empty list."""
    target = str(version or "").strip()
    file = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "CHANGELOG.md")
    try:
        with open(file, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    inside = False
    notes = []
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            heading = line[3:].strip()
            inside = bool(target) and (heading == target or heading.startswith(target + " "))
            if not inside and target and heading == "Unreleased":
                inside = True
            continue
        if not inside:
            continue
        match = BULLET.match(line)
        if match is None:
            continue
        text = LINK.sub(r"\1", match.group(1))
        text = re.sub(r"[*_`]", "", text).strip()
        if not text:
            continue
        if len(text) > NOTE_WIDTH:
            text = text[: NOTE_WIDTH - 1].rstrip() + "\u2026"
        notes.append(text)
        if len(notes) >= NOTES_LIMIT:
            break
    return notes


def latest_release(timeout=4):
    """Latest tag, or '' when the network is unavailable. No account is used."""
    info = fetch_release(timeout=timeout)
    return str((info or {}).get("tag") or "").lstrip("v")


def cache_file():
    """The six-hour cache path. PYLA_UPDATE_CACHE overrides it for tests."""
    override = os.environ.get("PYLA_UPDATE_CACHE", "").strip()
    if override:
        return override
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(
            os.path.expanduser("~"), ".cache"
        )
    return os.path.join(base, "pyla-harness", "release.json")


def read_cache(path=None, now=None):
    """A release younger than six hours, or None. A bad cache is ignored."""
    try:
        with open(path or cache_file(), encoding="utf-8") as handle:
            data = json.load(handle)
        age = (time.time() if now is None else now) - float(data.get("checked_at") or 0)
        tag = _tag(data.get("tag"))
        if not tag or age < 0 or age > CACHE_SECONDS:
            return None
        return {
            "tag": tag,
            "url": str(data.get("url") or "").strip() or release_page(tag),
            "notes": list(data.get("notes") or []),
            "source": "cache",
        }
    except (OSError, TypeError, ValueError):
        return None


def write_cache(info, path=None, now=None):
    """Best effort: a read-only cache folder must not break the check."""
    path = path or cache_file()
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "tag": _tag(info.get("tag")),
                    "url": str(info.get("url") or ""),
                    "notes": list(info.get("notes") or []),
                    "checked_at": time.time() if now is None else now,
                },
                handle,
            )
        os.replace(temp, path)
    except OSError:
        pass


def resolve_release(offline=False, timeout=4, path=None, now=None, fetch=None):
    """Latest release from a fresh cache or GitHub. It never raises."""
    cached = read_cache(path, now)
    if cached:
        return {
            "tag": cached["tag"],
            "url": cached["url"],
            "notes": cached.get("notes") or [],
            "state": "known",
            "source": "cache",
        }
    if offline:
        return {
            "tag": "",
            "url": RELEASES,
            "state": "offline",
            "source": "offline",
        }
    try:
        payload = (fetch or fetch_release)(timeout=timeout)
    except Exception:
        payload = None
    if not payload:
        return {
            "tag": "",
            "url": RELEASES,
            "state": "unknown",
            "source": "network",
        }
    raw = str(payload.get("tag") or "").strip()
    tag = _tag(raw)
    if not tag:
        return {
            "tag": raw,
            "url": RELEASES,
            "state": "invalid",
            "source": "network",
        }
    url = str(payload.get("url") or "").strip() or release_page(tag)
    notes = release_notes(payload.get("body"))
    write_cache({"tag": tag, "url": url, "notes": notes}, path, now)
    return {"tag": tag, "url": url, "notes": notes, "state": "known", "source": "network"}


def update_rows(version, info):
    """Lines for the update command. No side effects, no install."""
    tag = _tag(info.get("tag"))
    raw = str(info.get("tag") or "").strip()
    state = str(info.get("state") or "").strip()
    source = str(info.get("source") or "").strip()
    if state in ("offline", "unknown") or not raw:
        answer = (
            "unknown - offline and no fresh cache"
            if state == "offline"
            else ("unknown - network unavailable and no fresh cache")
        )
    elif not tag:
        answer = "unknown - invalid release tag '%s'" % raw
    else:
        answer = {
            "newer": "update available",
            "same": "up to date",
            "older": "your copy is newer",
        }.get(update_state(version, tag), "unknown")
    used = {
        "cache": "six-hour cache",
        "network": "GitHub",
        "offline": "cache only",
        "flag": "given",
    }.get(source, "unknown")
    notes = list(info.get("notes") or []) or changelog_notes(version)
    return [
        ("Installed", version),
        ("Latest release", tag or "unknown"),
        ("What's new", " · ".join(notes) if notes else "No notes for this version."),
        ("Status", answer),
        ("Source", used),
        ("Release page", str(info.get("url") or "").strip() or release_page(tag)),
    ]


def upgrade_commands(tag=""):
    """Copyable Windows commands for a release. It runs nothing.

    A release ships ``VANTA-Setup-<version>.exe`` (the per-user installer)
    and ``VANTA.exe`` (the one-file build); there is no zip asset. The
    commands download the installer for an installed copy and the exe for a
    portable copy.
    """
    tag = _tag(tag)
    if not tag:
        return ["Open " + RELEASES + " and download the latest Setup or VANTA.exe."]
    setup = "VANTA-Setup-%s.exe" % tag
    base = RELEASES + "/download/v" + tag + "/"
    return [
        'curl.exe -L "%s%s" -o "%s"' % (base, setup, setup),
        '"%s" /S' % setup,
        'curl.exe -L "%sVANTA.exe" -o "VANTA.exe"' % base,
    ]


def _repo_root():
    # vanta/harness/doctor.py -> the checkout root.
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def git_checkout(root=None):
    """True when this folder is a git checkout of ezurinho/vanta."""
    root = root or _repo_root()
    if not os.path.isdir(os.path.join(root, ".git")):
        return False
    try:
        result = subprocess.run(
            ["git", "-C", root, "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and REPO in result.stdout.lower()


def apply_update(root=None):
    """Pull a matching checkout. Returns (ok, message); it fakes nothing."""
    if getattr(sys, "frozen", False):
        return False, "the packaged exe has no git history"
    root = root or _repo_root()
    if not git_checkout(root):
        return False, "this folder is not a git checkout of " + REPO
    try:
        result = subprocess.run(
            ["git", "-C", root, "pull", "--ff-only"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
        )
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    if result.returncode != 0:
        return False, (result.stderr or result.stdout).strip() or "git pull failed"
    return True, (result.stdout or "Already up to date.").strip()


def local_facts(root=".", log_dir=None):
    """Read only: bundled files, Python, and the count of local match logs."""
    from . import bundled_playstyle
    playstyle = os.path.isfile(bundled_playstyle())
    # The chart module ships inside this package, so it is always present.
    chart = True
    if log_dir is None:
        log_dir = os.environ.get("PYLA_MATCH_LOGS", "")
    logs = 0
    found = bool(log_dir and os.path.isdir(log_dir))
    if found:
        # The replay reads a plain .jsonl log too, so the count must see it.
        logs = len(
            [
                name
                for name in os.listdir(log_dir)
                if name.endswith(".jsonl.gz") or name.endswith(".jsonl")
            ]
        )
    report = False
    peak = False
    streak = False
    try:
        from . import playstyle_chart

        report = hasattr(playstyle_chart, "recent_form")
        peak = hasattr(playstyle_chart, "peak_window")
        streak = hasattr(playstyle_chart, "strong_streak")
    except Exception:
        report = False
        peak = False
        streak = False
    return {
        "playstyle": playstyle,
        "chart": chart,
        "report": report,
        "peak": peak,
        "streak": streak,
        "python": ".".join(str(part) for part in sys.version_info[:3]),
        "python_ok": sys.version_info >= MIN_PYTHON,
        "log_dir": log_dir,
        "log_dir_found": found,
        "logs": logs,
        "last_error": os.environ.get("PYLA_LAST_ERROR", ""),
    }
