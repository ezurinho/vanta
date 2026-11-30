"""Keep Pyla farming while nobody is watching.

Pyla's worker dies on an unhandled exception (a win for antivirus or any other
transient lock: `os.replace` of `latest_brawler_data.json` gave WinError 5 and
took the whole runtime with it). The queue lives in that worker's memory, so a
crash also empties it and the farm never comes back on its own.

Every `--interval` seconds this checks the local UI and only acts when the run
is stopped AND Pyla itself recorded an error: a stop you asked for has no
last_error and is left alone. When it acts it replays the queue snapshot, makes
sure the playstyle is active and starts the runtime again, with a cooldown and a
cap per hour so a permanent failure cannot turn into a restart loop.

    python scripts/pyla_guard.py --once            # one cycle, for a test
    python scripts/pyla_guard.py                   # the loop (45 s)
    pythonw.exe scripts/pyla_guard.py --detach     # no console window

`scripts/pyla_queue.py --rebuild` writes the snapshot it replays.
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pyla_api  # noqa: E402
import pyla_queue  # noqa: E402

DEFAULT_PLAYSTYLE = "trio_wraith_v4.pyla"
STUCK_CYCLES = 4  # ~3 minutes at the default interval before a stuck run is restarted
COOLDOWN_S = 150
MAX_STARTS_PER_HOUR = 8
PYLA_EXE = Path(os.environ.get(
    "PYLA_EXE",
    r"C:\Games\jsjsjsjs\brawl stars\pyla-stable-v1.1\cfgs_and_internal\pyla_main.exe",
))
LOG = pyla_api.ROOT / "logs" / "pyla_guard.log"
LOG_MAX_BYTES = 1_000_000


def log(message):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = "%s %s" % (stamp, message)
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > LOG_MAX_BYTES:
            LOG.replace(LOG.with_suffix(".log.1"))
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def plan(status, queue_len, snapshot_len, active_playstyle, now, last_start, starts_in_hour,
         cooldown=COOLDOWN_S, max_starts=MAX_STARTS_PER_HOUR, wanted=DEFAULT_PLAYSTYLE,
         zero_fps_cycles=0, stuck_cycles=STUCK_CYCLES):
    """What to do this cycle. Pure, so the rules can be tested without Pyla.

    Only an error that Pyla recorded is restarted: a manual stop has an empty
    last_error, and a run in progress or a stopping one is never touched.
    """
    if not status:
        return ["relaunch-app"]
    if (status.get("state") or "").lower() == "stopping":
        return []
    if status.get("is_running"):
        # Running with no frames for minutes is the "brawler menu never opens"
        # trap: alive, but nothing is being played. A real match reports fps
        # in the first cycle, so restarting here cannot cut one short.
        if zero_fps_cycles >= stuck_cycles:
            return ["restart-runtime"]
        return []
    actions = []
    if queue_len == 0 and snapshot_len:
        actions.append("restore-queue")
    if active_playstyle and active_playstyle != wanted:
        actions.append("activate-playstyle")
    if (status.get("last_error") or "").strip():
        if starts_in_hour < max_starts and (last_start is None or now - last_start >= cooldown):
            actions.append("start")
        else:
            actions.append("start-throttled")
    return actions


def app_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq pyla_main.exe", "/NH"],
                             capture_output=True, text=True, timeout=20).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return True  # cannot tell: never launch a second copy
    return "pyla_main.exe" in out


def launch_app():
    if app_running():
        log("app process is there but the UI does not answer yet")
        return False
    if not PYLA_EXE.exists():
        log("cannot relaunch: %s does not exist" % PYLA_EXE)
        return False
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    log("relaunching Pyla: %s" % PYLA_EXE)
    subprocess.Popen([str(PYLA_EXE)], cwd=str(PYLA_EXE.parent), creationflags=flags,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    return True


def wait_ready(timeout=120):
    """Wait for the relaunched app. The token is minted per start, so the saved
    page is refreshed first; `pyla_api` does it again on any 403."""
    try:
        pyla_api.refresh_page()
    except OSError:
        pass
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(5)
        try:
            pyla_api.get("/api/bootstrap", timeout=10)
            return True
        except Exception:
            continue
    return False


def active_playstyle(token):
    try:
        current = pyla_api.get("/api/bootstrap", token=token).get("playstyles", {}).get("current") or {}
    except Exception:
        return None
    return current.get("filename")


def cycle(state, token=None):
    """One check. `state` carries last_start/starts so a loop keeps the budget."""
    try:
        status = pyla_api.runtime_status(token=token)
    except Exception as exc:
        log("UI unreachable (%s)" % exc.__class__.__name__)
        if launch_app():
            ready = wait_ready()
            log("app answered again after relaunch" if ready else "app did not answer after relaunch")
            token = None
        return token
    try:
        queue_len = len(pyla_api.queue_items(token=token))
        snapshot_len = len(pyla_queue.read_snapshot())
        playstyle = active_playstyle(token)
    except Exception as exc:
        log("cannot read queue/playstyle: %s" % exc)
        return token
    now = time.time()
    if (status.get("fps_average_10s") or 0) <= 0.5 and status.get("is_running"):
        state["zero_fps"] = state.get("zero_fps", 0) + 1
    else:
        state["zero_fps"] = 0
    actions = plan(status, queue_len, snapshot_len, playstyle, now,
                   state.get("last_start"), state.get("starts", 0),
                   zero_fps_cycles=state.get("zero_fps", 0))
    for action in actions:
        if action == "relaunch-app":
            launch_app()
        elif action == "restore-queue":
            try:
                pyla_queue.push(pyla_queue.read_snapshot())
                log("queue was empty after the crash: replayed the snapshot (%d rows)" % snapshot_len)
            except Exception as exc:
                log("queue replay failed: %s" % exc)
        elif action == "activate-playstyle":
            try:
                pyla_api.put("/api/playstyles/active", {"filename": DEFAULT_PLAYSTYLE, "instance_id": "default"}, token=token)
                log("playstyle was %r: set %s" % (playstyle, DEFAULT_PLAYSTYLE))
            except Exception as exc:
                log("playstyle activation failed: %s" % exc)
        elif action == "start":
            try:
                pyla_api.post("/api/runtime/start", token=token)
                state["last_start"] = now
                state["starts"] = state.get("starts", 0) + 1
                log("runtime had an error (%r): restarted" % (status.get("last_error") or "")[:120])
            except Exception as exc:
                log("start failed: %s" % exc)
        elif action == "restart-runtime":
            try:
                pyla_api.post("/api/runtime/stop", token=token)
                for _ in range(18):  # a stop takes up to a match to unwind
                    time.sleep(5)
                    if not pyla_api.runtime_status(token=token).get("is_running"):
                        break
                pyla_api.post("/api/runtime/start", token=token)
                state["last_start"] = now
                state["starts"] = state.get("starts", 0) + 1
                log("no frames for %d cycles at fps 0: runtime restarted" % state.get("zero_fps", 0))
            except Exception as exc:
                log("stuck restart failed: %s" % exc)
        elif action == "start-throttled":
            log("still failing, restart budget for the hour is spent: %r" % (status.get("last_error") or "")[:120])
    if not actions:
        log("ok running=%s state=%s fps=%s queue=%d playstyle=%s" % (
            status.get("is_running"), status.get("state"),
            round(status.get("fps_average_10s") or 0, 1), queue_len, playstyle))
    return token


def run_forever(interval):
    state = {"last_start": None, "starts": 0, "hour": time.localtime().tm_hour}
    token = None
    while True:
        try:
            if time.localtime().tm_hour != state["hour"]:
                state.update({"hour": time.localtime().tm_hour, "starts": 0})
            token = cycle(state, token)
        except KeyboardInterrupt:
            raise
        except Exception:
            log("cycle crashed:\n%s" % traceback.format_exc())
        time.sleep(interval)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true", help="one cycle and exit")
    parser.add_argument("--dry-run", action="store_true", help="report what it would do, change nothing")
    parser.add_argument("--interval", type=int, default=45)
    args = parser.parse_args(argv)

    if args.dry_run:
        status = pyla_api.runtime_status()
        actions = plan(status, len(pyla_api.queue_items()), len(pyla_queue.read_snapshot()),
                       active_playstyle(None), time.time(), None, 0)
        print(json.dumps({"status": status, "actions": actions}, indent=2, default=str))
        return 0

    if args.once:
        cycle({}, None)
        return 0

    log("guard up: every %ds, cooldown %ds, %d restarts/hour max" % (args.interval, COOLDOWN_S, MAX_STARTS_PER_HOUR))
    run_forever(args.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
