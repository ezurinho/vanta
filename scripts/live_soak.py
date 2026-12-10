"""Run the live farm for a fixed number of completed matches, off-screen only.

This is the parent process for ``scripts/farm_daemon.py``. It does not play:
the daemon starts the guard, MuMu, Brawl Stars and the armed loop. This runner
watches three things the daemon cannot watch about itself:

* every MuMu window stays at -30000,-30000. One pixel on screen aborts the
  whole run at once, before another frame is sent.
* the ledger grows by the requested number of **completed** matches. A row
  without a result panel is a failed match and does not count.
* a wall clock limit. A run that never completes a match stops and shuts the
  emulator down instead of farming forever.

At the end it stops the daemon tree, shuts MuMu down and calls
``scripts/live_match_report.py`` for the session window.

    python scripts/live_soak.py --limit 10
    python scripts/live_soak.py --check-windows
    python scripts/live_soak.py --dry-run

No window is opened. Every child is started with CREATE_NO_WINDOW/SW_HIDE.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUMU = r"C:\Program Files\Netease\MuMuPlayer"
MANAGER = os.path.join(MUMU, "nx_main", "MuMuManager.exe")
PYTHON = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
DAEMON = os.path.join(ROOT, "scripts", "farm_daemon.py")
REPORT = os.path.join(ROOT, "scripts", "live_match_report.py")
LEDGER = os.path.join(ROOT, "logs", "farm-matches.jsonl")
LIVE_OUT = os.path.join(ROOT, "logs", "farm-live.out")
SOAK_LOG = os.path.join(ROOT, "logs", "live-soak.jsonl")
DAEMON_OUT = os.path.join(ROOT, "logs", "live-soak-daemon.out")
REPORT_JSON = os.path.join(ROOT, "logs", "live-soak-report.json")
REPORT_MD = os.path.join(ROOT, "logs", "live-soak-report.md")
STOP_FILE = os.path.join(os.environ.get("TEMP", ROOT), "vanta.stop")
MUMU_IMAGE = "mumunxdevice.exe"
OFFSCREEN_LIMIT = -1000
PROGRESS_RE = re.compile(r"(\d+)s .*?stage (\w+).*?hp (\S+)")


def hidden() -> dict:
    """No console, no window, for every child on Windows."""
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def is_offscreen(rect, limit: int = OFFSCREEN_LIMIT) -> bool:
    """True when the whole window sits left of and above the limit."""
    try:
        left, top, _right, _bottom = (int(value) for value in rect)
    except (TypeError, ValueError):
        return False
    return left <= limit and top <= limit


def visible_windows(windows, limit: int = OFFSCREEN_LIMIT) -> list:
    """The windows that are not fully off-screen."""
    return [window for window in windows
            if not is_offscreen(window.get("rect"), limit)]


def completed_rows(rows) -> int:
    """A completed match has a result panel; a disconnect does not."""
    return sum(1 for row in rows if row.get("panel") is True)


def read_rows(path: str) -> list[dict]:
    rows: list[dict] = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                rows.append(item)
    return rows


def read_progress(path: str = LIVE_OUT) -> tuple[str, str]:
    """The last `stage` and `hp` the live loop printed, or unknown."""
    if not os.path.exists(path):
        return ("unknown", "n/a")
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            tail = handle.readlines()[-200:]
    except OSError:
        return ("unknown", "n/a")
    for line in reversed(tail):
        found = PROGRESS_RE.search(line)
        if found:
            return (found.group(2), found.group(3))
    return ("unknown", "n/a")


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str


def decide(visible: int, completed: int, limit: int) -> Decision:
    """The next step from three numbers. No clock, no device."""
    if visible:
        return Decision("abort", "%d visible MuMu window(s)" % visible)
    if completed >= limit:
        return Decision("stop", "%d completed matches" % completed)
    return Decision("continue", "%d of %d completed" % (completed, limit))


def _windows() -> list[dict]:
    """Every visible MuMu window on this desktop, read-only.

    Windows only. It never moves, focuses or closes a window; the guard does
    that. Returns [] on another OS or when the API cannot answer.
    """
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.GetWindowRect.argtypes = [wintypes.HWND,
                                     ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR,
                                      ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                ctypes.POINTER(wintypes.DWORD)]
    user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL,
                                     wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD)]
    found: list[dict] = []

    def image_of(pid: int) -> str:
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf,
                                                   ctypes.byref(size)):
                return buf.value
        finally:
            kernel32.CloseHandle(handle)
        return ""

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        image = os.path.basename(image_of(pid.value)).lower()
        if image != MUMU_IMAGE:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        found.append({"hwnd": int(hwnd), "title": title,
                      "rect": (rect.left, rect.top, rect.right, rect.bottom)})
        return True

    user32.EnumWindows(each, 0)
    return found


def log(line: dict) -> None:
    line = dict(line)
    line.setdefault("when", time.strftime("%Y-%m-%d %H:%M:%S"))
    try:
        os.makedirs(os.path.dirname(SOAK_LOG), exist_ok=True)
        with open(SOAK_LOG, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass


def stop_daemon(proc) -> None:
    """Kill the daemon and its live loop; MuMu is shut down separately."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True, timeout=30, **hidden())
    else:
        proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()


def shutdown_mumu() -> None:
    if not os.path.exists(MANAGER):
        return
    try:
        subprocess.run([MANAGER, "control", "-v", "0", "shutdown"],
                       capture_output=True, timeout=45, **hidden())
    except (OSError, subprocess.SubprocessError):
        pass


def run_report(since: str) -> None:
    if not os.path.exists(REPORT):
        return
    try:
        subprocess.run([PYTHON, REPORT, "--since", since,
                        "--json-out", REPORT_JSON,
                        "--md-out", REPORT_MD, "--quiet"],
                       cwd=ROOT, capture_output=True, timeout=120,
                       **hidden())
    except (OSError, subprocess.SubprocessError):
        pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="live_soak")
    parser.add_argument("--limit", type=int, default=10,
                        help="completed matches before the run stops")
    parser.add_argument("--poll", type=float, default=15.0,
                        help="seconds between checks")
    parser.add_argument("--max-minutes", type=float, default=180.0,
                        help="wall clock limit; 0 disables it")
    parser.add_argument("--check-windows", action="store_true",
                        help="print the MuMu rects and exit, launch nothing")
    parser.add_argument("--dry-run", action="store_true",
                        help="verify the off-screen rule, start nothing")
    args = parser.parse_args(argv)

    windows = _windows()
    visible = visible_windows(windows)
    if args.check_windows:
        print(json.dumps({"windows": windows, "visible": visible}, indent=2))
        return 3 if visible else 0
    if visible:
        log({"event": "abort", "reason": "visible before launch",
             "windows": visible})
        print("ABORT: MuMu is on screen: %r" % (visible,))
        return 3

    start_rows = len(read_rows(LEDGER))
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    print("soak: %d completed matches, %d rows already in the ledger"
          % (args.limit, start_rows))
    if args.dry_run:
        print("dry run: off-screen rule holds; daemon not started")
        return 0

    env = dict(os.environ)
    env.update({"VANTA_ADB": os.path.join(MUMU, "nx_main", "adb.exe"),
                "VANTA_ADB_SERIAL": "127.0.0.1:16384",
                "VANTA_INPUT": "adb", "VANTA_INPUT_FLIP_Y": "0"})
    os.makedirs(os.path.dirname(DAEMON_OUT), exist_ok=True)
    with open(DAEMON_OUT, "a", encoding="utf-8", errors="replace") as out:
        out.write("\n=== %s ===\n" % since)
        out.flush()
        proc = subprocess.Popen([PYTHON, "-u", DAEMON], cwd=ROOT, env=env,
                                stdout=out, stderr=subprocess.STDOUT,
                                **hidden())
    print("daemon pid %d; log %s" % (proc.pid, DAEMON_OUT))
    log({"event": "start", "pid": proc.pid, "limit": args.limit,
         "since": since})

    started = time.time()
    deadline = started + args.max_minutes * 60 if args.max_minutes > 0 else None
    try:
        while True:
            time.sleep(max(1.0, args.poll))
            windows = _windows()
            visible = visible_windows(windows)
            rows = read_rows(LEDGER)[start_rows:]
            done = completed_rows(rows)
            stage, hp = read_progress()
            log({"event": "poll", "visible": len(visible), "new_rows": len(rows),
                 "completed": done, "stage": stage, "hp": hp,
                 "rect": visible[0].get("rect") if visible else None})
            decision = decide(len(visible), done, args.limit)
            if decision.action != "continue":
                log({"event": "end", "reason": decision.reason})
                print("soak: %s" % decision.reason)
                break
            if proc.poll() is not None:
                # The daemon restarts itself; an exit means the guard or the
                # emulator is not recoverable. Do not poll a dead process for
                # three hours.
                log({"event": "end", "reason": "daemon exited with %s"
                     % proc.returncode})
                print("soak: daemon exited with %s" % proc.returncode)
                break
            if deadline is not None and time.time() > deadline:
                log({"event": "end", "reason": "wall clock limit"})
                print("soak: wall clock limit reached")
                break
    except KeyboardInterrupt:
        log({"event": "end", "reason": "interrupted"})
    finally:
        stop_daemon(proc)
        shutdown_mumu()
        run_report(since)
        if os.path.exists(STOP_FILE):
            try:
                os.remove(STOP_FILE)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
