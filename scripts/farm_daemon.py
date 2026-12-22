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


def ensure_game() -> bool:
    code, out = run([ADB, "-s", SERIAL, "shell", "pidof", PACKAGE], timeout=10)
    if code == 0 and out.strip():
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
    """Close an Idle Disconnect before the next live loop.

    The live cycle stops when the dialog will not close.  The daemon can do
    the one thing the cycle cannot: tap the measured RELOAD label, and if the
    modal survives three taps, restart the game process.  A lobby or a match
    is left alone.
    """
    from vanta.core.fullauto import Screen, ScreenVision

    frame = screen()
    if frame is None:
        return False
    observation = ScreenVision().read(frame)
    if observation.screen != Screen.DISCONNECT:
        return True
    # The card's only control is its white RELOAD label.  Use the centre the
    # frame reader measured, never a fixed pixel: the old (634, 626) tap was
    # 250 px right and 190 px below the label on the 1280x720 frame, so three
    # taps left the dialog open on 2026-12-10.
    point = observation.action or (0.312, 0.588)
    height, width = frame.shape[:2]
    x, y = int(point[0] * width), int(point[1] * height)
    log("idle disconnect; tapping RELOAD at %d,%d" % (x, y))
    for _ in range(2):
        run([ADB, "-s", SERIAL, "shell", "input", "tap", str(x), str(y)],
            timeout=10)
        time.sleep(2)
        frame = screen()
        if frame is None:
            continue
        if ScreenVision().read(frame).screen != Screen.DISCONNECT:
            return True
    log("reload did not close in two taps; restarting Brawl Stars")
    run([ADB, "-s", SERIAL, "shell", "am", "force-stop", PACKAGE], timeout=15)
    time.sleep(2)
    return ensure_game()


def live_command() -> list[str]:
    return [
        _python(), "-u", "-m",
        "vanta.live", "--live", "7200", "--keep-playing", "--arm",
        # adb png is the source that delivers frames on this machine: scrcpy
        # went stale and the fallback at 4 fps is enough for the arm gate.
        # A twenty-second warmup covers the loading screen and the match HUD;
        # the old 30 s of silent capture disconnected the match before it.
        "--source", "adb", "--max-size", "1280", "--warmup", "20",
        "--serial", SERIAL,
        "--layout", os.path.join(ROOT, "config", "mumu-1920.json"),
        "--playstyle", "universal",
        "--brawlers", "bull,brock", "--mode", "auto",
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
    log("farm daemon starting")
    while True:
        if os.path.exists(STOP_FILE):
            log("stop file found; exiting")
            return 0
        start_guard()
        stop_stale_live()
        if not ensure_mumu() or not ensure_game():
            time.sleep(15)
            if args.once:
                return 1
            continue
        if not recover_screen():
            log("screen recovery failed; retrying")
            time.sleep(15)
            if args.once:
                return 1
            continue
        log("live loop starting")
        try:
            with open(os.path.join(_logs_folder(), "farm-live.out"), "a",
                      encoding="utf-8", errors="replace") as out:
                out.write("\n=== %s ===\n" % datetime.now().isoformat(" ", "seconds"))
                out.flush()
                done = subprocess.run(live_command(), cwd=ROOT, env=env,
                                      stdout=out, stderr=subprocess.STDOUT,
                                      **hidden())
            log("live loop exited with %d" % done.returncode)
        except (OSError, subprocess.SubprocessError) as error:
            log("live loop failed: %s" % error)
        if args.once:
            return 0
        time.sleep(15)


if __name__ == "__main__":
    sys.exit(main())
