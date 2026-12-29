"""Where bundled files live, in development and inside the .exe."""
from __future__ import annotations

import glob
import os
import re
import shutil
import sys

from .modes import DEFAULT_MODE
from .safefile import (
    STATUS_CORRUPT,
    STATUS_RECOVERED,
    read_json,
    write_json,
)
from .sandbox import read_meta

APP_DIR = "Vanta"
# Every name this folder has had. A rename keeps the settings, the learning
# file and the recorded sessions: dropping them would look like a fresh
# install to someone who has played for months.
LEGACY_APP_DIRS = ("Wraith", "BrawlWraith")

AUTO_NEXT_MODES = ("off", "next", "rematch")

SETTINGS_DEFAULTS = {
    "mode": DEFAULT_MODE,
    "playstyle": "universal.pyla",
    "record": True,
    "auto_next": True,
    # What happens after a result: off, next match through the lobby, or a
    # direct rematch with the result panel's PLAY AGAIN button.
    "auto_next_mode": "next",
    "autopick": True,
    "pinned": "",
    "language": "en",
    # The window starts dark. The light row exists, but it is opt-in and
    # saved here; nothing reads the Windows light/dark setting on its own.
    "theme": "dark",
    # Workspace density: `simple` keeps the play pages and the settings,
    # `advanced` opens the rest of the rail. Saved when the toggle is used.
    "ui_mode": "simple",
    # ONNX Runtime device: auto picks CUDA, then DirectML, then CPU.
    "device": "auto",
    # Updates: the GitHub owner/repo and the two honest policies. `notify`
    # only checks; `stage` downloads a verified zip and applies it on the
    # next start. The environment variable overrides the repository.
    "update_repo": "ezurinho/vanta",
    "update_mode": "stage",
    # Width x height + x + y, saved when the window closes. Empty until the
    # first close, so a fresh install opens at the layout's own size.
    "window": "",
    # Daily decided-match goal: 0 is off, 5/10/20/50 are the four targets.
    "match_goal": 0,
    # Tilt guard: 0 is off; 2, 3 and 5 are the loss cap in one sitting.
    "tilt_guard": 0,
    # Stop the chain once today's decided matches reach the daily goal.
    "stop_at_goal": False,
    # Session time limit in minutes: 0 is off; 30, 60, 120 and 240 stop the
    # sitting when its clock reaches the limit.
    "session_limit": 0,
    # Session breaks: 0 is off; 30, 45, 60 and 90 rest the chain for ten
    # minutes after that much play and then start it again.
    "break_every": 0,
    # Trophy stop: 0 is off; 10, 20, 30 and 50 end the sitting after losing
    # that many trophies since the sitting started.
    "trophy_stop": 0,
    # Trophy goal: 0 is off; 50, 100, 200 and 300 are the net trophies to
    # gain today. Home shows the progress beside today's record.
    "trophy_goal": 0,
    # Farm plan: [{"brawler": "bull", "target": 500}]. Full auto plays the
    # list in order and skips a brawler whose grid trophies reached its target.
    "farm_plan": [],
    # Farm hours: "" is off; "22-06" keeps the night daemon playing only
    # inside that local-time window. The window command ignores it.
    "farm_hours": "",
    # Capture profile for the live route: balanced, low-end, quality or
    # high-ips. Balanced keeps the engine defaults.
    "performance": "balanced",
    # Start VANTA with Windows (one HKCU Run value, no admin rights).
    "start_with_windows": False,
    # Per-brawler playstyle overrides: {"bull": "bush_camper.pyla"}. An
    # empty or missing entry means the global playstyle is used.
    "brawler_playstyles": {},
}

# The last settings write that failed, for the Settings page. A failed write
# used to be swallowed: the user changed a setting, the disk said no, and the
# app looked like it had saved.
LAST_SAVE_ERROR: str | None = None
# What the last settings read found: None when the file was fine or new,
# "recovered" when the backup was restored, "corrupt" when the defaults had
# to be loaded because no good copy existed.
LAST_LOAD_STATUS: str | None = None
LAST_LOAD_NOTICE: str | None = None


def base_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def farm_root() -> str:
    """Where the farm keeps its ledger, stats and overlay files.

    A frozen exe unpacks its files into a temp folder that is deleted on
    exit, so the farm data goes to the app data folder. A checkout keeps
    the logs beside the code.
    """
    if getattr(sys, "frozen", False):
        return app_data_dir()
    return base_dir()


def asset_path(*parts) -> str:
    return os.path.join(base_dir(), *parts)


def playstyle_path(name: str = "universal.pyla") -> str:
    return asset_path("playstyles", name)


def app_data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_DIR)
    _migrate_legacy(path)
    os.makedirs(path, exist_ok=True)
    return path


def _migrate_legacy(target: str) -> None:
    """Copy a previous install's folder across on first run. Copy, not move:
    if anything goes wrong the old data is still there."""
    if os.path.isdir(target):
        return
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    for name in LEGACY_APP_DIRS:
        old = os.path.join(base, name)
        if not os.path.isdir(old):
            continue
        try:
            shutil.copytree(old, target, dirs_exist_ok=True)
        except OSError:
            continue
        return


def logs_dir() -> str:
    """Where match recordings go. Not the cwd: that depends on where the exe
    was launched from and is often not writable."""
    path = os.path.join(app_data_dir(), "logs")
    os.makedirs(path, exist_ok=True)
    return path


def settings_path() -> str:
    return os.path.join(app_data_dir(), "settings.json")


def config_path() -> str:
    """The settings file the app reads and writes.

    ``VANTA_CONFIG`` points at a JSON file with the same keys, so a bench, a
    test or a second profile can run on its own settings without touching the
    user file. Unset, it is ``settings.json`` in the app folder: the default
    path and the default behaviour do not change.
    """
    override = os.environ.get("VANTA_CONFIG", "").strip()
    return os.path.abspath(override) if override else settings_path()


_WINDOW_RE = re.compile(r"^(\d{3,5})x(\d{3,5})([+-]\d{1,6})([+-]\d{1,6})$")


def window_geometry(value) -> tuple[int, int, int, int] | None:
    """Parse a saved `WxH+X+Y`, or None. A corrupt file opens the default."""
    if not isinstance(value, str):
        return None
    match = _WINDOW_RE.fullmatch(value)
    if match is None:
        return None
    width, height, x, y = (int(part) for part in match.groups())
    if width < 640 or height < 480:
        return None
    return width, height, x, y


def load_settings() -> dict:
    global LAST_LOAD_STATUS, LAST_LOAD_NOTICE
    data = dict(SETTINGS_DEFAULTS)
    # A nested default must be a fresh copy: the window edits the mapping
    # in place, and mutating SETTINGS_DEFAULTS would leak into every test
    # and every later load in this process.
    data["brawler_playstyles"] = dict(SETTINGS_DEFAULTS["brawler_playstyles"])
    data["farm_plan"] = []
    stored, status = read_json(config_path(), expect=dict)
    if status == STATUS_RECOVERED:
        LAST_LOAD_STATUS = "recovered"
        LAST_LOAD_NOTICE = ("settings file was damaged; restored the last "
                            "good copy")
    elif status == STATUS_CORRUPT:
        LAST_LOAD_STATUS = "corrupt"
        LAST_LOAD_NOTICE = "settings file was damaged; defaults loaded"
    else:
        LAST_LOAD_STATUS = None
        LAST_LOAD_NOTICE = None
    if not isinstance(stored, dict):
        return data
    if isinstance(stored.get("mode"), str) and stored["mode"]:
        data["mode"] = stored["mode"]
    if isinstance(stored.get("playstyle"), str) and stored["playstyle"]:
        data["playstyle"] = stored["playstyle"]
    if isinstance(stored.get("record"), bool):
        data["record"] = stored["record"]
    raw_mode = stored.get("auto_next_mode")
    if raw_mode not in AUTO_NEXT_MODES:
        raw_mode = None
    # Older settings files only have the boolean. A stored `auto_next: false`
    # with the old default mode means off; the new writer keeps both in sync.
    if stored.get("auto_next") is False and raw_mode in (None, "next"):
        mode = "off"
    elif raw_mode is not None:
        mode = raw_mode
    elif isinstance(stored.get("auto_next"), bool):
        mode = "next" if stored["auto_next"] else "off"
    else:
        mode = data["auto_next_mode"]
    data["auto_next_mode"] = mode
    data["auto_next"] = mode != "off"
    if isinstance(stored.get("autopick"), bool):
        data["autopick"] = stored["autopick"]
    if isinstance(stored.get("pinned"), str):
        data["pinned"] = stored["pinned"]
    if isinstance(stored.get("language"), str) and stored["language"]:
        data["language"] = stored["language"]
    if stored.get("device") in ("auto", "cpu", "dml", "cuda"):
        data["device"] = stored["device"]
    # The theme toggle saves here; without this line a restart read the
    # default back and the light choice was lost.
    if stored.get("theme") in ("dark", "light", "rgb"):
        data["theme"] = stored["theme"]
    if stored.get("ui_mode") in ("simple", "advanced"):
        data["ui_mode"] = stored["ui_mode"]
    if isinstance(stored.get("update_repo"), str) and stored["update_repo"]:
        data["update_repo"] = stored["update_repo"]
    if stored.get("update_mode") in ("notify", "stage"):
        data["update_mode"] = stored["update_mode"]
    if window_geometry(stored.get("window")) is not None:
        data["window"] = stored["window"]
    if stored.get("match_goal") in (0, 5, 10, 20, 50):
        data["match_goal"] = stored["match_goal"]
    if stored.get("tilt_guard") in (0, 2, 3, 5):
        data["tilt_guard"] = stored["tilt_guard"]
    if isinstance(stored.get("stop_at_goal"), bool):
        data["stop_at_goal"] = stored["stop_at_goal"]
    if stored.get("session_limit") in (0, 30, 60, 120, 240):
        data["session_limit"] = stored["session_limit"]
    if stored.get("break_every") in (0, 30, 45, 60, 90):
        data["break_every"] = stored["break_every"]
    if stored.get("trophy_stop") in (0, 10, 20, 30, 50):
        data["trophy_stop"] = stored["trophy_stop"]
    if stored.get("trophy_goal") in (0, 50, 100, 200, 300):
        data["trophy_goal"] = stored["trophy_goal"]
    if isinstance(stored.get("farm_plan"), list):
        from .farmplan import normalise_plan as _normalise_plan
        data["farm_plan"] = _normalise_plan(stored["farm_plan"])
    if "farm_hours" in stored:
        from .schedule import normalise_hours as _normalise_hours
        data["farm_hours"] = _normalise_hours(stored.get("farm_hours"))
    if "performance" in stored:
        from .performance import normalise_profile as _normalise_profile
        data["performance"] = _normalise_profile(stored.get("performance"))
    if isinstance(stored.get("start_with_windows"), bool):
        data["start_with_windows"] = stored["start_with_windows"]
    if isinstance(stored.get("brawler_playstyles"), dict):
        from .brawler_styles import normalise as _normalise_styles
        data["brawler_playstyles"] = _normalise_styles(
            stored["brawler_playstyles"])
    return data


def save_settings(data: dict) -> bool:
    """Atomic: a crash mid-write must not leave an unreadable settings file.

    Returns False and records LAST_SAVE_ERROR when the write fails. Losing the
    settings silently was worse than a visible warning on the Settings page.
    """
    global LAST_SAVE_ERROR
    payload = {key: data.get(key, default) for key, default in SETTINGS_DEFAULTS.items()}
    mode = payload.get("auto_next_mode")
    if mode not in AUTO_NEXT_MODES:
        mode = "next" if payload.get("auto_next") else "off"
    # A caller that only changed the old boolean (auto_next=False on top of
    # the defaults) must still turn the flow off, not keep the default mode.
    if payload.get("auto_next") is False and mode == "next":
        mode = "off"
    payload["auto_next_mode"] = mode
    payload["auto_next"] = mode != "off"
    from .brawler_styles import normalise as _normalise_styles
    payload["brawler_playstyles"] = _normalise_styles(
        payload.get("brawler_playstyles"))
    from .farmplan import normalise_plan as _normalise_plan
    payload["farm_plan"] = _normalise_plan(payload.get("farm_plan"))
    from .schedule import normalise_hours as _normalise_hours
    payload["farm_hours"] = _normalise_hours(payload.get("farm_hours"))
    from .trophystop import normalise_stop as _normalise_stop
    payload["trophy_stop"] = _normalise_stop(payload.get("trophy_stop"))
    from .trophygoal import normalise_goal as _normalise_trophy_goal
    payload["trophy_goal"] = _normalise_trophy_goal(payload.get("trophy_goal"))
    from .performance import normalise_profile as _normalise_profile
    payload["performance"] = _normalise_profile(payload.get("performance"))
    try:
        write_json(config_path(), payload, backup=True)
    except OSError as exc:
        LAST_SAVE_ERROR = "settings: %s" % exc
        return False
    LAST_SAVE_ERROR = None
    return True


# Saved settings can still name the bundled file this project renamed.
# Keep the old name here so an existing selection resolves to the new file.
PLAYSTYLE_ALIASES = {"trio_wraith_v4.pyla": "trio_showdown_v4.pyla"}


def user_playstyles_dir() -> str:
    """The folder a user can drop their own playstyles into, without creating it."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_DIR, "playstyles")


def playstyles_dirs() -> list:
    """Bundled first, then the folder a user can drop their own into."""
    user = user_playstyles_dir()
    try:
        os.makedirs(user, exist_ok=True)
    except OSError:
        pass
    return [playstyle_path(""), user]


def resolve_playstyle(value: str) -> str:
    """Absolute path if it exists, then bundled by name, then the default."""
    if not value:
        value = "universal.pyla"
    if os.path.isabs(value) and os.path.isfile(value):
        return value
    name = os.path.basename(value)
    names = [name]
    alias = PLAYSTYLE_ALIASES.get(name)
    if alias and alias != name:
        names.append(alias)
    for folder in playstyles_dirs():
        for wanted in names:
            candidate = os.path.join(folder, wanted)
            if os.path.isfile(candidate):
                return candidate
    fallback = playstyle_path("universal.pyla")
    if os.path.isfile(fallback):
        return fallback
    for folder in playstyles_dirs():
        for name in sorted(os.listdir(folder)):
            if name.endswith(".pyla"):
                return os.path.join(folder, name)
    return fallback


def engine_status() -> dict:
    """What the app can actually reach, as (ok, key, format args).

    The page reads the key in the app's own language, so a Spanish settings
    page does not say "active" under a Spanish title.
    """
    status = {}
    status["simulator"] = (True, "engine.active", ())
    try:
        import mss  # noqa: F401
        capture = True
    except Exception:
        capture = False
    try:
        from .live import find_tools
        adb = bool(find_tools().adb)
    except Exception:
        adb = False
    if capture:
        status["capture"] = (True, "engine.window_adb" if adb
                             else "engine.window", ())
    elif adb:
        # mss only reads a desktop window; the ADB framebuffer (`exec-out
        # screencap`) and scrcpy do not need it. Saying "mss not installed"
        # as the whole capture state made a working MuMu look broken.
        status["capture"] = (True, "engine.adb_capture", ())
    else:
        status["capture"] = (False, "engine.no_capture", ())
    try:
        import numpy  # noqa: F401
        bars = True
    except Exception:
        bars = False
    models = glob.glob(asset_path("models", "*.onnx"))
    try:
        import onnxruntime  # noqa: F401
        runtime = True
    except Exception:
        runtime = False
    if bars:
        # The live route reads health bars and the scene from real frames; a
        # model on disk adds what the rules cannot (a brawler's sprite, a
        # safe, a zone) and `build_detector` loads it when it is there.
        status["detector"] = ((True, "engine.models", (len(models),))
                              if models and runtime
                              else (True, "engine.health", ()))
    else:
        status["detector"] = (True, "engine.sim", ())
    # The probe runs in the background: a Settings page must not block on adb.
    try:
        from .live import device_size, device_status
        status["device"] = device_status()
        size = device_size()
    except Exception:
        status["device"] = (False, "device.none", ())
        size = None
    # The resolution guide is read from the real device size, inside the
    # app, not only from `vanta doctor`.
    status["resolution"] = ((True, "resolution.read", size + ("guide",))
                            if size else (False, "resolution.guide", ()))
    return status



def list_playstyles() -> list:
    entries = []
    seen = set()
    for folder in playstyles_dirs():
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if not name.endswith(".pyla") or name in seen:
                continue
            path = os.path.join(folder, name)
            try:
                meta, _code = read_meta(path)
                size = os.path.getsize(path)
            except OSError:
                continue
            seen.add(name)
            entries.append({
                "path": path,
                "bundled": folder == playstyles_dirs()[0],
                "name": str(meta.get("name") or name[:-5]),
                "description": str(meta.get("description") or ""),
                "author": str(meta.get("author") or "unknown"),
                "date": str(meta.get("date") or ""),
                "size": size,
            })
    return entries
