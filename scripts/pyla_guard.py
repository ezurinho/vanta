"""Keep Pyla farming while nobody is watching.

Pyla's worker dies on an unhandled exception (a win for antivirus or any other
transient lock: `os.replace` of `latest_brawler_data.json` gave WinError 5 and
took the whole runtime with it) and the farm never comes back on its own. The
queue usually survives a plain app restart, but it is the worker's state while a
run is going, so the snapshot is replayed whenever it comes back short.

Every `--interval` seconds this checks the local UI and only acts when the run
is stopped AND Pyla itself recorded an error: a stop you asked for has no
last_error and is left alone. When it acts it replays the queue snapshot, makes
sure the playstyle is active and starts the runtime again, with a cooldown and a
cap per hour so a permanent failure cannot turn into a restart loop.

    python scripts/pyla_guard.py --once            # one cycle, for a test
    python scripts/pyla_guard.py --dry-run         # what it would do, no changes
    python scripts/pyla_guard.py                   # the loop (45 s)
    pythonw.exe scripts/pyla_guard.py              # no console window (what is running)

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

DEFAULT_PLAYSTYLE = "trio_showdown_v4.pyla"
STUCK_CYCLES = 6  # ~4 minutes at the default interval before a silent run counts as stuck
STUCK_MARKER = "still opening"  # the log line the brawler-menu trap repeats forever
# A paused run is a decision, not a fault: pausing is how the UI stops a match
# without killing the worker, so restarting it would undo what the user asked.
QUIET_STATES = {"stopping", "pausing", "paused"}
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
         zero_fps_cycles=0, stuck_cycles=STUCK_CYCLES, menu_stuck=False):
    """What to do this cycle. Pure, so the rules can be tested without Pyla.

    Only an error that Pyla recorded is repaired: a manual stop has an empty
    last_error and a manual pause is a state of its own, so neither is touched,
    and a queue the user emptied is not refilled without one.
    """
    if not status:
        return ["relaunch-app"]
    if (status.get("state") or "").lower() in QUIET_STATES:
        return []
    errored = bool((status.get("last_error") or "").strip())
    throttled = starts_in_hour >= max_starts or (last_start is not None and now - last_start < cooldown)
    if status.get("is_running"):
        # Running with no frames for minutes is the "brawler menu never opens"
        # trap: alive, but nothing is being played. The menu marker in the log is
        # the exact signal; the silent counter is the fallback for other hangs.
        # It spends the same budget as a crash, or the trap becomes a
        # stop/start every minute instead of eight an hour.
        if menu_stuck or zero_fps_cycles >= stuck_cycles:
            return ["restart-throttled"] if throttled else ["restart-runtime"]
        return []
    if not errored:
        return []
    actions = []
    if queue_len < snapshot_len:
        actions.append("restore-queue")
    if active_playstyle and active_playstyle != wanted:
        actions.append("activate-playstyle")
    actions.append("start-throttled" if throttled else "start")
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


def gather(token=None):
    """Everything one decision needs: status, queue, snapshot, playstyle."""
    status = pyla_api.runtime_status(token=token)
    return (status, len(pyla_api.queue_items(token=token)),
            len(pyla_queue.read_snapshot()), active_playstyle(token))


def looks_stuck(status, logs, tail=15, minimum=8):
    """True when a *silent* run keeps saying the brawler menu never opens.

    The API's `lines` parameter is ignored - it answers with the whole ring -
    so the tail is sliced here. Only the last 15 lines count: old markers from a
    previous trap stay in the ring for hours, and counting them restarted a
    healthy 110 fps match twice.
    """
    if not status.get("is_running"):
        return False
    if (status.get("fps_average_10s") or 0) > 0.5:
        return False
    recent = [str(line).lower() for line in (logs or [])[-tail:]]
    return sum(1 for line in recent if STUCK_MARKER in line) >= minimum


def menu_is_stuck(status, token=None):
    try:
        logs = pyla_api.get("/api/runtime/logs", token=token).get("logs") or []
    except Exception:
        return False
    return looks_stuck(status, logs)


def cycle(state, token=None):
    """One check. `state` carries last_start/starts so a loop keeps the budget."""
    try:
        status, queue_len, snapshot_len, playstyle = gather(token)
    except Exception as exc:
        log("UI unreachable (%s)" % exc.__class__.__name__)
        if launch_app():
            ready = wait_ready()
            log("app answered again after relaunch" if ready else "app did not answer after relaunch")
            token = None
        return token
    now = time.time()
    if (status.get("fps_average_10s") or 0) <= 0.5 and status.get("is_running"):
        state["zero_fps"] = state.get("zero_fps", 0) + 1
    else:
        state["zero_fps"] = 0
    stuck = state.get("zero_fps", 0)
    by_marker = menu_is_stuck(status, token)
    actions = plan(status, queue_len, snapshot_len, playstyle, now,
                   state.get("last_start"), state.get("starts", 0),
                   zero_fps_cycles=stuck, menu_stuck=by_marker)
    for action in actions:
        if action == "relaunch-app":
            launch_app()
        elif action == "restore-queue":
            try:
                # push() clears before it adds, so a crash in the middle leaves a
                # short queue; the count is checked and the next cycle retries.
                pyla_queue.push(pyla_queue.read_snapshot())
                after = len(pyla_api.queue_items(token=token))
                log("queue had %d of %d rows: replayed the snapshot, now %d" % (
                    queue_len, snapshot_len, after))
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
                state["zero_fps"] = 0  # do not count the same stall twice
                log("stuck (%s): runtime restarted" % ("brawler menu marker" if by_marker else "%d silent cycles" % stuck))
            except Exception as exc:
                log("stuck restart failed: %s" % exc)
        elif action == "restart-throttled":
            log("stuck (%s), restart budget for the hour is spent" % ("brawler menu marker" if by_marker else "%d silent cycles" % stuck))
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
        status, queue_len, snapshot_len, playstyle = gather()
        actions = plan(status, queue_len, snapshot_len, playstyle, time.time(), None, 0)
        print(json.dumps({"status": status, "queue": queue_len, "snapshot": snapshot_len,
                          "playstyle": playstyle, "actions": actions}, indent=2, default=str))
        return 0

    if args.once:
        cycle({}, None)
        return 0

    log("guard up: every %ds, cooldown %ds, %d restarts/hour max" % (args.interval, COOLDOWN_S, MAX_STARTS_PER_HOUR))
    run_forever(args.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
