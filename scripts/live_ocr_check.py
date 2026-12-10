"""Capture the live MuMu screen and read it with the project's own readers.

One sample = one `adb screencap` (never scrcpy: the farm owns that stream),
decoded with OpenCV, then the same ScreenVision, bar detector, HudReader and
NumberOCR the live route uses.  It sends no touch and opens no window.

    python scripts/live_ocr_check.py --samples 10 --interval 27

Evidence goes to logs/live-ocr.jsonl and logs/live-ocr/.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ADB = r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"
SERIAL = "127.0.0.1:16384"
OUT = os.path.join(ROOT, "logs", "live-ocr.jsonl")
FOLDER = os.path.join(ROOT, "logs", "live-ocr")


def hidden():
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def capture():
    """(frame, error).  exec-out first; shell + pull when the stream is bad."""
    import cv2
    import numpy as np

    try:
        done = subprocess.run([ADB, "-s", SERIAL, "exec-out", "screencap", "-p"],
                              capture_output=True, timeout=20, **hidden())
        if done.returncode == 0 and done.stdout:
            frame = cv2.imdecode(np.frombuffer(done.stdout, np.uint8),
                                 cv2.IMREAD_COLOR)
            if frame is not None:
                return frame, None
    except (OSError, subprocess.SubprocessError) as error:
        first = "%s: %s" % (type(error).__name__, error)
    else:
        first = "exec-out returned no frame"
    remote = "/sdcard/vanta-ocr.png"
    local = os.path.join(ROOT, "logs", "live-ocr.pull.png")
    try:
        subprocess.run([ADB, "-s", SERIAL, "shell", "screencap", "-p", remote],
                       capture_output=True, timeout=20, **hidden())
        done = subprocess.run([ADB, "-s", SERIAL, "pull", remote, local],
                              capture_output=True, timeout=20, **hidden())
        if done.returncode == 0 and os.path.isfile(local):
            frame = cv2.imread(local, cv2.IMREAD_COLOR)
            if frame is not None:
                return frame, None
            return None, "%s; pulled file unreadable" % first
        return None, "%s; pull failed: %s" % (
            first, (done.stderr or b"").decode("utf-8", "replace")[-200:])
    except (OSError, subprocess.SubprocessError) as error:
        return None, "%s; fallback: %s" % (first, error)


def read_one(frame):
    """Everything this frame says, through the project's readers."""
    from vanta.core.fullauto import ScreenVision
    from vanta.core.hud import HudReader
    from vanta.core.live import build_detector
    from vanta.core.ocr import NumberOCR
    from vanta.core.purchaseguard import read_text
    from vanta.core.screenvision import pick_player

    height, width = int(frame.shape[0]), int(frame.shape[1])
    out = {"width": width, "height": height}
    try:
        detector = build_detector(width, height, "auto", None, None)
        detector.detect(frame)
        bars = list(getattr(detector, "bars", []) or [])
        observation = ScreenVision().read(frame, bars=bars,
                                          width=width, height=height)
        stage = getattr(observation.screen, "value", str(observation.screen))
        # A menu can hold a bar-shaped widget at the player anchor.  The stage
        # is the gate the live route uses: no MATCH, no combat read.
        player = pick_player(bars, width, height) if stage == "match" else None
        out.update({
            "stage": stage,
            "stage_confidence": round(float(observation.confidence), 3),
            "stage_reason": observation.reason,
            "bars": len(bars),
            "player": (None if player is None else
                       [player.rect.x1, player.rect.y1,
                        player.rect.x2, player.rect.y2]),
        })
        if player is not None:
            hud = HudReader().read(frame, player.body, width, height,
                                   stage="match")
            out.update({
                "hp": hud.hp,
                "hp_reason": hud.reasons.get("hp"),
                "ammo": hud.ammo,
                "ammo_reason": hud.reasons.get("ammo"),
                "super": hud.super_charge,
            })
        else:
            out.update({"hp": None, "ammo": None, "super": None})
    except Exception as error:  # noqa: BLE001 - a sample must not kill the run
        out.update({"stage": None, "error": "readers: %s: %s"
                    % (type(error).__name__, error)})

    reader = NumberOCR(ROOT)
    if out.get("stage") in (None, "lobby", "brawler_select", "pick"):
        try:
            out["trophies"] = reader.read_total(frame)
        except Exception as error:  # noqa: BLE001
            out["trophies"] = None
            out["trophies_error"] = str(error)[:200]
    else:
        out["trophies"] = None
    if out.get("stage") in ("brawler_select", "pick"):
        try:
            out["brawler"] = reader.read_pick_brawler(frame)
        except Exception:  # noqa: BLE001
            out["brawler"] = None
    else:
        out["brawler"] = None
    try:
        text = read_text(frame)
        out["texts"] = " ".join(str(text or "").split())[:500]
    except Exception as error:  # noqa: BLE001
        out["texts"] = ""
        out["texts_error"] = str(error)[:200]
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="live_ocr_check")
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--interval", type=float, default=27.0)
    args = parser.parse_args(argv)
    os.makedirs(FOLDER, exist_ok=True)
    written = 0
    for index in range(max(1, args.samples)):
        stamp = datetime.now().isoformat(" ", "seconds")
        frame, error = capture()
        row = {"when": stamp, "index": index}
        if frame is None:
            row["error"] = error
        else:
            path = os.path.join(FOLDER, "sample-%02d.png" % index)
            import cv2
            cv2.imwrite(path, frame)
            row["image"] = os.path.relpath(path, ROOT)
            row.update(read_one(frame))
        with open(OUT, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        written += 1
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if index + 1 < args.samples:
            time.sleep(max(1.0, args.interval))
    print("samples %d -> %s" % (written, OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
