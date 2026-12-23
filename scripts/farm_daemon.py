"""Keep the MuMu farm alive: emulator, game, live loop, restart.

The owner uses MuMu only.  This daemon starts the off-screen guard, asks
MuMuManager for instance 0, waits for ADB, opens Brawl Stars, then runs the
armed live loop.  When the loop exits it waits and starts it again, so a
transient screen loss does not end the night.

It never opens a window.  The guard keeps MuMu's player at -30000,-30000 and
the live route captures with headless scrcpy.  Input goes through the ADB
touchscreen path: on this MuMu build the scrcpy control server mapped a
landscape point to the top-right menu and opened "Exit Brawl Stars?".

    pythonw scripts/farm_daemon.py
    python scripts/farm_daemon.py --once
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
PACKAGE = "com.supercell.brawlstars"
ACTIVITY = "com.supercell.brawlstars/.GameApp"


def _mumu_profile():
    try:
        from vanta.core.emulators import load_profiles
        for profile in load_profiles():
            if profile.key == "mumu":
                return profile
    except Exception:
        pass
    return None


def _first_existing(paths):
    for path in paths:
        if path and os.path.exists(path):
            return path
    return ""


def _mumu_paths():
    profile = _mumu_profile()
    manager = os.environ.get("VANTA_MUMU_MANAGER") or (
        _first_existing(profile.manager_paths) if profile else "")
    adb = os.environ.get("VANTA_ADB") or (
        _first_existing(profile.adb_paths) if profile else "")
    if not manager:
        base = os.environ.get("VANTA_MUMU_DIR") or os.path.join(
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            "Netease", "MuMuPlayer")
        manager = os.path.join(base, "nx_main", "MuMuManager.exe")
    if not adb:
        base = os.path.dirname(os.path.dirname(manager))
        adb = os.path.join(base, "nx_main", "adb.exe")
    return manager, adb


def _serial():
    override = os.environ.get("VANTA_ADB_SERIAL")
    if override:
        return override
    profile = _mumu_profile()
    if profile and profile.ports:
        return "127.0.0.1:%d" % profile.ports[0]
    return "127.0.0.1:16384"


def _logs_folder() -> str:
    folder = os.path.abspath(
        os.environ.get("VANTA_FARM_LOGS") or os.path.join(ROOT, "logs"))
    os.makedirs(folder, exist_ok=True)
    return folder


def _python() -> str:
    candidate = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    return candidate if os.path.isfile(candidate) else sys.executable


MANAGER, ADB = _mumu_paths()
MUMU = os.path.dirname(os.path.dirname(MANAGER))
SCRCPY = os.environ.get("VANTA_SCRCPY") or shutil.which("scrcpy") or ""
SERIAL = _serial()
STOP_FILE = os.path.join(os.environ.get("TEMP") or os.path.expanduser("~"), "vanta.stop")


def hidden():
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def log(message: str) -> None:
    line = "%s %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message)
    print(line, flush=True)
    try:
        with open(os.path.join(_logs_folder(), "farm-daemon.log"), "a",
                  encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def run(command, timeout=30):
    try:
        done = subprocess.run(command, capture_output=True, text=True,
                              timeout=timeout, errors="replace", **hidden())
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.SubprocessError) as error:
        return 1, "%s: %s" % (type(error).__name__, error)


def manager_info() -> dict:
    code, out = run([MANAGER, "info", "-v", "0"], timeout=20)
    try:
        data = json.loads(out)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def stop_stale_live() -> None:
    """Kill a live loop left by a stopped daemon, before starting a new one.

    A terminated daemon can leave its `vanta.live` child alive; the orphan
    kept tapping the same panel while the new loop read it (2026-12-10
    16:27, two loops on one game).  At startup any live loop is stale: this
    daemon has not spawned its own yet.
    """
    try:
        import psutil
    except Exception:
        return
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            line = " ".join(process.info.get("cmdline") or [])
            if "-m vanta.live" in line and "--live" in line:
                process.terminate()
                log("stopped stale live loop pid %d" % process.info["pid"])
        except Exception:
            continue


def guard_running() -> bool:
    try:
        import psutil
    except Exception:
        return False
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            line = " ".join(process.info.get("cmdline") or [])
            if "mumu_guard.py" in line:
                return True
        except Exception:
            continue
    return False


def start_guard() -> None:
    if guard_running():
        return
    pythonw = os.path.join(ROOT, ".venv", "Scripts", "pythonw.exe")
    if not os.path.isfile(pythonw):
        pythonw = sys.executable
    subprocess.Popen([pythonw, os.path.join(ROOT, "scripts", "mumu_guard.py"),
                      "--log", os.path.join(_logs_folder(), "mumu-guard.log")],
                     cwd=ROOT, **hidden())
    log("guard started")


def next_failure(fails: int, limit: int = 2) -> tuple[bool, int]:
    """Count one failure; return (True, 0) when the recovery action is due."""
    fails += 1
    if fails >= limit:
        return True, 0
    return False, fails


def restart_mumu() -> None:
    """Ask MuMuManager to restart instance 0 after repeated ready failures.

    A wedged emulator does not answer ADB again, and launching the same
    instance just repeats the failure.  MuMuManager's own control command
    is the documented way to get a clean instance.
    """
    log("restarting MuMu instance 0")
    code, out = run([MANAGER, "control", "-v", "0", "restart"], timeout=90)
    if code != 0:
        log("MuMu restart failed: %s" % (out or code))


def restart_game() -> bool:
    """Force-stop Brawl Stars and start it again after repeated failures."""
    log("restarting Brawl Stars")
    run([ADB, "-s", SERIAL, "shell", "am", "force-stop", PACKAGE], timeout=15)
    time.sleep(2)
    return ensure_game()


def ensure_mumu() -> bool:
    info = manager_info()
    if not info.get("is_process_started"):
        log("launching MuMu")
        run([MANAGER, "control", "-v", "0", "launch"], timeout=90)
    deadline = time.time() + 120
    while time.time() < deadline:
        info = manager_info()
        if info.get("is_android_started"):
            run([ADB, "connect", SERIAL], timeout=15)
            code, out = run([ADB, "-s", SERIAL, "get-state"], timeout=10)
            if code == 0 and "device" in out:
                log("MuMu ready on %s" % SERIAL)
                return True
        time.sleep(3)
    log("MuMu did not become ready: %s" % json.dumps(info)[:400])
    return False


def _foreground_package() -> str:
    code, out = run([ADB, "-s", SERIAL, "shell", "dumpsys", "activity",
                     "activities"], timeout=10)
    if code != 0:
        return ""
    try:
        from vanta.core.framehealth import parse_foreground_package
        return parse_foreground_package(out) or ""
    except Exception:
        return ""


def _launch_game() -> None:
    run([ADB, "-s", SERIAL, "shell", "monkey", "-p", PACKAGE,
         "-c", "android.intent.category.LAUNCHER", "1"], timeout=20)


def ensure_game() -> bool:
    code, out = run([ADB, "-s", SERIAL, "shell", "pidof", PACKAGE], timeout=10)
    if code == 0 and out.strip():
        foreground = _foreground_package()
        if foreground and foreground != PACKAGE:
            # The game is alive behind another app (a crash dialog, the
            # launcher, a store page).  The live loop cannot play what is
            # not in front; bring it back without force-stopping it.
            log("Brawl Stars is behind %s; bringing it to the front"
                % foreground)
            _launch_game()
            time.sleep(2)
        return True
    log("starting Brawl Stars")
    run([ADB, "-s", SERIAL, "shell", "am", "start", "-n", ACTIVITY],
        timeout=25)
    deadline = time.time() + 45
    while time.time() < deadline:
        code, out = run([ADB, "-s", SERIAL, "shell", "pidof", PACKAGE],
                        timeout=10)
        if code == 0 and out.strip():
            return True
        time.sleep(2)
    return False


def screen():
    """One BGR frame from the device, or None when adb cannot answer."""
    try:
        done = subprocess.run([ADB, "-s", SERIAL, "exec-out", "screencap", "-p"],
                              capture_output=True, timeout=15, **hidden())
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0 or not done.stdout:
        return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    return cv2.imdecode(np.frombuffer(done.stdout, np.uint8), cv2.IMREAD_COLOR)


def recover_screen() -> bool:
    """Close an Idle Disconnect or connection dialog before the live loop.

    The live cycle stops when the dialog will not close.  The daemon can do
    the one thing the cycle cannot: tap the measured button, and if the
    modal survives its retries, restart the game process.  A connection
    dialog gets more taps with a growing wait because a network drop can
    last longer than the idle dialog's two quick taps.  A lobby or a match
    is left alone.
    """
    from vanta.core.fullauto import Screen, ScreenVision

    frame = screen()
    if frame is None:
        return False
    observation = ScreenVision().read(frame)
    if observation.screen != Screen.DISCONNECT:
        return True
    # The card's only control is its white RELOAD label; a connection
    # dialog's is the wide Try again / Reload button.  Use the centre the
    # frame reader measured, never a fixed pixel: the old (634, 626) tap was
    # 250 px right and 190 px below the label on the 1280x720 frame, so three
    # taps left the dialog open on 2026-12-10.
    point = observation.action or (0.312, 0.588)
    connection = observation.signals.get("dialog_kind") == "connection"
    waits = (2, 4, 8, 8) if connection else (2, 2)
    for wait in waits:
        height, width = frame.shape[:2]
        x, y = int(point[0] * width), int(point[1] * height)
        log("%s disconnect; tapping at %d,%d"
            % ("connection" if connection else "idle", x, y))
        run([ADB, "-s", SERIAL, "shell", "input", "tap", str(x), str(y)],
            timeout=10)
        time.sleep(wait)
        frame = screen()
        if frame is None:
            continue
        observation = ScreenVision().read(frame)
        if observation.screen != Screen.DISCONNECT:
            return True
        point = observation.action or point
        connection = observation.signals.get("dialog_kind") == "connection"
    log("dialog did not close after %d taps; restarting Brawl Stars"
        % len(waits))
    return restart_game()


def _load_settings() -> dict:
    try:
        from vanta.core.resources import load_settings
        return load_settings()
    except Exception:
        return {}


def _playstyle_for(settings: dict) -> str:
    value = str((settings or {}).get("playstyle") or "").strip()
    if not value:
        return "universal"
    try:
        from vanta.core.resources import resolve_playstyle
        return resolve_playstyle(value)
    except Exception:
        return value


def clean_stop_reason(status_path) -> str:
    """The live loop's own reason when it stopped on purpose, or empty.

    A finished farm plan or a spent trophy stop is a clean end, not a crash:
    the daemon must stop instead of starting the same run again.
    """
    try:
        with open(status_path, encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        return ""
    for line in reversed(lines[-20:]):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("event") != "result":
            continue
        reason = str(record.get("reason") or "")
        if reason.startswith("farm: plan done"):
            return reason
        if reason.startswith("farm: trophy stop"):
            return reason
        return ""
    return ""


def wait_for_window(settings, stop_path=None, clock=time.time,
                    sleep=time.sleep, log=log) -> bool:
    """Wait outside the farm hours window; True when play may start.

    Off is always open. Sleeps in short chunks so a stop file is seen within
    a minute. Returns False when the stop file appears while waiting.
    """
    try:
        from vanta.core.schedule import in_window, next_start, normalise_hours
    except Exception:
        return True
    hours = normalise_hours((settings or {}).get("farm_hours", ""))
    if not hours:
        return True
    if in_window(clock(), hours):
        return True
    start = next_start(clock(), hours)
    if start is None:
        return True
    log("outside farm hours %s; waiting until %s"
        % (hours, datetime.fromtimestamp(start).strftime("%H:%M")))
    while True:
        if stop_path and os.path.exists(stop_path):
            return False
        now = clock()
        if in_window(now, hours):
            log("farm hours %s open; starting" % hours)
            return True
        remaining = start - now
        sleep(min(60.0, remaining) if remaining > 0 else 1.0)


def live_command(settings=None, status_path=None, seconds=7200) -> list[str]:
    settings = settings or {}
    plan = []
    try:
        from vanta.core.farmplan import normalise_plan
        plan = normalise_plan(settings.get("farm_plan"))
    except Exception:
        plan = []
    brawlers = [row["brawler"] for row in plan] or ["bull", "brock"]
    command = [
        _python(), "-u", "-m",
        "vanta.live", "--live", str(int(max(60, seconds))),
        "--keep-playing", "--arm",
        # adb png is the source that delivers frames on this machine: scrcpy
        # went stale and the fallback at 4 fps is enough for the arm gate.
        # A twenty-second warmup covers the loading screen and the match HUD;
        # the old 30 s of silent capture disconnected the match before it.
        "--source", "adb", "--max-size", "1280", "--warmup", "20",
        "--serial", SERIAL,
        "--layout", os.path.join(ROOT, "config", "mumu-1920.json"),
        "--playstyle", _playstyle_for(settings),
        "--brawler", brawlers[0],
        "--brawlers", ",".join(brawlers), "--mode", "auto",
        # Super sits on the result panel's PROCEED button.  A super tap at
        # the wrong frame skips the panel and loses the match record; the
        # farm keeps normal attacks only.
        "--allow", "attack", "--max-actions", "5000",
        # The lobby already holds a brawler and a mode; the collection grid
        # picker stalled on this build.  No overlay: the owner must not see a
        # card on the desktop.
        "--auto-log", os.path.join(_logs_folder(), "farm-auto.jsonl"),
        "--no-overlay",
    ]
    if plan:
        command += ["--brawler-targets", ",".join(
            "%s=w%d" % (row["brawler"], row["target"])
            if row.get("kind") == "streak" else
            "%s=%d" % (row["brawler"], row["target"])
            for row in plan)]
    try:
        from vanta.core.trophystop import normalise_stop
        stop = normalise_stop(settings.get("trophy_stop", 0))
    except Exception:
        stop = 0
    if stop:
        command += ["--trophy-stop", str(stop)]
    if status_path:
        command += ["--ui-status", status_path]
    return command


def _stop_process(process, grace: float = 5.0) -> None:
    try:
        process.terminate()
    except Exception:
        pass
    try:
        process.wait(timeout=grace)
        return
    except Exception:
        pass
    try:
        process.kill()
    except Exception:
        pass
    try:
        process.wait(timeout=grace)
    except Exception:
        pass


def watch_live(process, status_path: str, stall_seconds: float,
               stop_path: str | None = None, clock=time.monotonic,
               sleep=time.sleep, poll: float = 0.5):
    """Wait for the live child; restart it when its status file goes stale.

    The live route writes one status line a second while it runs.  A real
    match still writes that line, so a file that stops changing for
    `stall_seconds` is a frozen loop, not a quiet match.
    """
    last = clock()
    last_mtime = None
    while True:
        code = process.poll()
        if code is not None:
            return "exited", code
        if stop_path and os.path.exists(stop_path):
            _stop_process(process)
            return "stopped", None
        try:
            mtime = os.path.getmtime(status_path)
        except OSError:
            mtime = None
        if mtime is not None and mtime != last_mtime:
            last_mtime = mtime
            last = clock()
        if stall_seconds and clock() - last >= stall_seconds:
            _stop_process(process)
            return "stalled", None
        sleep(poll)


def run_live(command, env, out_path: str, status_path: str,
             stall_seconds: float):
    try:
        out = open(out_path, "a", encoding="utf-8", errors="replace")
    except OSError as error:
        log("live loop failed: %s" % error)
        return "error", None
    with out:
        out.write("\n=== %s ===\n" % datetime.now().isoformat(" ", "seconds"))
        out.flush()
        try:
            process = subprocess.Popen(command, cwd=ROOT, env=env,
                                       stdout=out, stderr=subprocess.STDOUT,
                                       **hidden())
        except (OSError, subprocess.SubprocessError) as error:
            log("live loop failed: %s" % error)
            return "error", None
        return watch_live(process, status_path, stall_seconds)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="farm_daemon")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    env = dict(os.environ)
    env.update({
        "VANTA_ADB": ADB,
        "VANTA_ADB_SERIAL": SERIAL,
        "VANTA_SCRCPY": SCRCPY,
        "VANTA_INPUT": "adb",
        "VANTA_INPUT_FLIP_Y": "0",
    })
    status_path = os.path.join(_logs_folder(), "farm-status.jsonl")
    try:
        stall = float(os.environ.get("VANTA_FARM_STALL") or 180)
    except ValueError:
        stall = 180.0
    log("farm daemon starting")
    mumu_fails = 0
    game_fails = 0
    stall_streak = 0
    while True:
        if os.path.exists(STOP_FILE):
            log("stop file found; exiting")
            return 0
        settings = _load_settings()
        if args.once:
            from vanta.core.schedule import in_window
            if not in_window(time.time(), settings.get("farm_hours", "")):
                log("outside farm hours %s; nothing to do"
                    % (settings.get("farm_hours", "") or "off"))
                return 0
        elif not wait_for_window(settings, STOP_FILE):
            log("stop file found; exiting")
            return 0
        start_guard()
        stop_stale_live()
        if not ensure_mumu():
            due, mumu_fails = next_failure(mumu_fails)
            if due:
                restart_mumu()
            time.sleep(15)
            if args.once:
                return 1
            continue
        mumu_fails = 0
        if not ensure_game():
            due, game_fails = next_failure(game_fails)
            if due:
                restart_game()
            time.sleep(15)
            if args.once:
                return 1
            continue
        game_fails = 0
        if not recover_screen():
            log("screen recovery failed; retrying")
            time.sleep(15)
            if args.once:
                return 1
            continue
        log("live loop starting")
        settings = _load_settings()
        seconds = 7200.0
        try:
            from vanta.core.schedule import seconds_left
            left = seconds_left(time.time(), settings.get("farm_hours", ""))
            if left > 0:
                seconds = max(60.0, min(7200.0, left))
        except Exception:
            pass
        outcome, code = run_live(
            live_command(settings, status_path, seconds=seconds), env,
            os.path.join(_logs_folder(), "farm-live.out"),
            status_path, stall)
        if outcome == "stopped":
            log("stop file found; exiting")
            return 0
        if outcome == "exited":
            stall_streak = 0
            log("live loop exited with %s" % code)
            reason = clean_stop_reason(status_path) if code == 0 else ""
            if reason:
                log("farm finished: %s; daemon stopping" % reason)
                return 0
        elif outcome == "stalled":
            log("live loop stalled for %.0fs; restarting" % stall)
            stall_streak += 1
            if stall_streak >= 2:
                # Two freezes in a row are a wedged game process, not a
                # slow frame.  Force-stop and start it fresh.
                log("live loop stalled %d times in a row; restarting Brawl "
                    "Stars" % stall_streak)
                restart_game()
                stall_streak = 0
        else:
            stall_streak = 0
            log("live loop could not start")
        if args.once:
            return 0 if outcome == "exited" else 1
        time.sleep(15)


if __name__ == "__main__":
    sys.exit(main())
