"""Prove that one adb tap or swipe reaches the game, with frames before/after.

The frame and adb input share one space. `screencap` returns the display in
its current rotation and `input` uses that same space. MuMu's panel is
720x1280 (natural) and the game frame is 1280x720 because the display is
rotated, so a frame pixel goes to `input` unchanged. The 720x1280 panel size
is not the input space; the 1280x720 display is.

    # the lobby Brawlers button, changes the screen
    python scripts/live_input_probe.py --arm --mode tap --x 50 --y 355

    # a joystick drag, moves the brawler only while a match is live
    python scripts/live_input_probe.py --arm --mode swipe \\
        --x1 200 --y1 560 --x2 330 --y2 500 --ms 300

Without `--arm` the probe prints the command and sends nothing. It opens no
window and no overlay: every child runs with CREATE_NO_WINDOW/SW_HIDE.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUMU_ADB = r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"
DEFAULT_OUT = os.path.join(ROOT, "logs", "live-input")


def hidden() -> dict:
    """No console window for any child on Windows."""
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def input_point(x, y, frame, display):
    """A pixel in the captured frame as the point adb input takes.

    `frame` is the screenshot's size and `display` the display's size. They
    are the same because `screencap` and `input` share the display space.
    A landscape frame on a portrait panel is the normal MuMu case: the
    display is rotated, so the frame pixel is already the input point.
    A frame that is not the display size is scaled; a portrait frame is
    never mapped onto a landscape display (that frame is refused earlier).
    """
    fw, fh = (int(frame[0]), int(frame[1]))
    dw, dh = (int(display[0]), int(display[1]))
    if fw <= 0 or fh <= 0 or dw <= 0 or dh <= 0:
        raise ValueError("frame and display sizes must be positive")
    if not (0 <= x < fw and 0 <= y < fh):
        raise ValueError("point %.1f,%.1f is outside the %dx%d frame"
                         % (x, y, fw, fh))
    if (fw, fh) == (dw, dh):
        return int(round(x)), int(round(y))
    if fw > fh and dw < dh:
        # The panel is portrait and the display is rotated: input follows
        # the rotated display, not the panel.
        return int(round(x)), int(round(y))
    if fw < fh and dw > dh:
        raise ValueError("a portrait frame on a landscape display needs a "
                         "rotation the probe does not send")
    return (int(round(x * dw / fw)), int(round(y * dh / fh)))


def _run(adb: str, serial: str | None, args, timeout: float = 20.0):
    cmd = [adb]
    if serial:
        cmd += ["-s", serial]
    cmd += list(args)
    return subprocess.run(cmd, capture_output=True, timeout=timeout,
                          **hidden())


def device_state(adb: str, serial: str | None) -> dict:
    """Panel size and rotation, for the report. Never fatal."""
    state = {"panel": None, "orientation": None, "serial": serial}
    try:
        size = _run(adb, serial, ["shell", "wm", "size"], timeout=8)
        found = re.search(r"(\d+)x(\d+)", size.stdout.decode(errors="replace"))
        if found:
            state["panel"] = [int(found.group(1)), int(found.group(2))]
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        text = _run(adb, serial, ["shell", "dumpsys", "input"], timeout=12)
        found = re.search(r"SurfaceOrientation:\s*(\d)",
                          text.stdout.decode(errors="replace"))
        if found:
            state["orientation"] = int(found.group(1))
    except (OSError, subprocess.TimeoutExpired):
        pass
    return state


def grab(adb: str, serial: str | None):
    """One PNG frame from the display, decoded to BGR. No window."""
    import cv2
    import numpy as np

    proc = _run(adb, serial, ["exec-out", "screencap", "-p"], timeout=20)
    data = proc.stdout or b""
    image = None
    if data:
        image = cv2.imdecode(np.frombuffer(data, np.uint8),
                             cv2.IMREAD_COLOR)
    if image is None:
        # Older adb builds mangle exec-out; the pull path is the fallback.
        os.makedirs(DEFAULT_OUT, exist_ok=True)
        remote = "/sdcard/vanta-input-probe.png"
        _run(adb, serial, ["shell", "screencap", "-p", remote], timeout=20)
        _run(adb, serial, ["pull", remote, os.path.join(DEFAULT_OUT,
                                                        "_probe.png")],
             timeout=20)
        image = cv2.imread(os.path.join(DEFAULT_OUT, "_probe.png"))
    if image is None:
        raise RuntimeError("adb did not return a frame")
    return image


def diff(before, after, threshold: int = 12):
    """Mean absolute difference, changed share and the changed box."""
    import cv2
    import numpy as np

    delta = cv2.absdiff(before, after)
    gray = cv2.cvtColor(delta, cv2.COLOR_BGR2GRAY)
    mask = gray > threshold
    changed = int(np.count_nonzero(mask))
    total = int(mask.size) or 1
    box = None
    if changed:
        x, y, w, h = cv2.boundingRect(mask.astype(np.uint8))
        box = [int(x), int(y), int(w), int(h)]
    return {"mean": round(float(gray.mean()), 2),
            "changed_px": changed,
            "changed_pct": round(100.0 * changed / total, 3),
            "bbox": box}


def write_png(path: str, image) -> None:
    import cv2

    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, image)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Send one tap or swipe through adb and measure the frame "
                    "change. Safe: no input without --arm, no window.")
    parser.add_argument("--arm", action="store_true",
                        help="send the gesture; without it only the command "
                             "is printed")
    parser.add_argument("--mode", choices=("tap", "swipe"), default="tap")
    parser.add_argument("--x", type=float, default=50.0,
                        help="tap x in the 1280x720 frame")
    parser.add_argument("--y", type=float, default=355.0,
                        help="tap y in the 1280x720 frame")
    parser.add_argument("--x1", type=float, default=200.0)
    parser.add_argument("--y1", type=float, default=560.0)
    parser.add_argument("--x2", type=float, default=330.0)
    parser.add_argument("--y2", type=float, default=500.0)
    parser.add_argument("--ms", type=int, default=300,
                        help="swipe duration in milliseconds")
    parser.add_argument("--serial", default=os.environ.get(
        "VANTA_ADB_SERIAL", "127.0.0.1:16384"))
    parser.add_argument("--adb", default=os.environ.get(
        "VANTA_ADB",
        MUMU_ADB if os.path.exists(MUMU_ADB) else "adb"))
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--settle", type=float, default=0.35,
                        help="seconds between the gesture and each after frame")
    args = parser.parse_args(argv)

    try:
        before = grab(args.adb, args.serial)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(json.dumps({"ok": False, "error": "capture failed: %s" % error}))
        return 2

    height, width = before.shape[:2]
    if width <= height:
        print(json.dumps({"ok": False,
                          "error": "frame is %dx%d: the game must be "
                                   "landscape before the probe" % (width, height)}))
        return 2
    state = device_state(args.adb, args.serial)
    try:
        if args.mode == "tap":
            point = input_point(args.x, args.y, (width, height), (width, height))
            command = "input touchscreen tap %d %d" % point
        else:
            start = input_point(args.x1, args.y1, (width, height), (width, height))
            end = input_point(args.x2, args.y2, (width, height), (width, height))
            command = "input touchscreen swipe %d %d %d %d %d" % (
                start + end + (int(args.ms),))
    except ValueError as error:
        print(json.dumps({"ok": False, "error": str(error), "frame": [width, height]}))
        return 3

    report = {"ok": True, "armed": bool(args.arm), "mode": args.mode,
              "frame": [width, height], "command": command,
              "display": state, "out": args.out}
    if not args.arm:
        report["sent"] = False
        print(json.dumps(report, indent=2))
        print("dry run: add --arm to send it")
        return 0

    write_png(os.path.join(args.out, "before.png"), before)
    try:
        args_list = command.split()
        started = time.monotonic()
        sent = _run(args.adb, args.serial, ["shell"] + args_list, timeout=30)
        report["send_seconds"] = round(time.monotonic() - started, 3)
        report["send_ok"] = sent.returncode == 0
        if sent.returncode != 0:
            report["send_error"] = sent.stderr.decode(errors="replace")[:400]

        results = []
        for index in range(1, 3):
            time.sleep(max(0.05, args.settle))
            after = grab(args.adb, args.serial)
            measured = diff(before, after)
            path = os.path.join(args.out, "after-%d.png" % index)
            write_png(path, after)
            measured["path"] = path
            results.append(measured)
        best = max(results, key=lambda row: row["changed_pct"])
        report["frames"] = results
        report["best"] = best
        moved = (best["changed_pct"] >= 0.10
                 and best["bbox"] is not None
                 and best["bbox"][2] * best["bbox"][3] >= 400)
        report["changed"] = bool(moved)
        report["verdict"] = ("screen changed" if moved
                             else "no change: the input did not reach the game")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        report["ok"] = False
        report["error"] = "send or capture failed: %s" % error
    print(json.dumps(report, indent=2))
    return 0 if report.get("ok") and report.get("changed", True) else 1


if __name__ == "__main__":
    sys.exit(main())
