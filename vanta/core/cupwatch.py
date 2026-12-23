"""Read the lobby cups after the live deadline has closed.

The farm loop can end between a result and the two lobby reads.  This helper is
started detached at that transition: it sleeps five seconds, captures the
lobby, sleeps five more and captures again.  The two files always have the same
names, so the last run is easy to inspect:

    captures/cups/ultimo-lobby-1.png
    captures/cups/ultimo-lobby-2.png

The readings go to `logs/cupwatch.jsonl`.  This process does not touch input.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

from .ocr import NumberOCR


def watch_command(root: str, *, data_root: str | None = None,
                  adb: str = "adb", serial: str = "",
                  frozen: bool | None = None,
                  executable: str | None = None) -> list[str]:
    """The command that starts the detached cup watch helper.

    A frozen exe runs its own entry with `--cupwatch-run`; a checkout runs
    the module with `-m vanta.core.cupwatch`. `root` holds the bundled OCR
    script and `data_root` holds the logs and captures.
    """
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    exe = executable or sys.executable
    if frozen:
        command = [exe, "--cupwatch-run"]
    else:
        command = [exe, "-m", "vanta.core.cupwatch"]
    command += ["--root", root, "--adb", adb]
    if data_root and os.path.abspath(data_root) != os.path.abspath(root):
        command += ["--data-root", data_root]
    if serial:
        command += ["--serial", serial]
    return command


def read_once(root: str, adb_path: str, serial: str | None, index: int,
              data_root: str | None = None) -> dict:
    import cv2
    import numpy as np

    data_root = data_root or root
    folder = os.path.join(data_root, "captures", "cups")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "ultimo-lobby-%d.png" % index)
    command = [adb_path]
    if serial:
        command += ["-s", serial]
    command += ["exec-out", "screencap", "-p"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    raw = subprocess.run(command, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, timeout=15,
                         creationflags=flags).stdout
    frame = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise OSError("adb screencap returned no frame")
    ok, data = cv2.imencode(".png", frame)
    if not ok:
        raise OSError("could not encode lobby frame")
    # The in-process reader may have saved this fixed name already.  Keep
    # its frame instead of overwriting it with a later, non-lobby screen.
    if not os.path.exists(path):
        with open(path, "wb") as handle:
            handle.write(data.tobytes())
    ocr = NumberOCR(root, folder=os.path.join(data_root, "captures", "ocr"))
    try:
        # The lobby's account total, not the power-point counter the old
        # lobby crop read.
        value = ocr.read_total(frame)
        error = None if value is not None else (
            ocr.last_reason or ocr.last_error or "ocr returned no number")
    except Exception as exc:
        value = None
        error = str(exc) or type(exc).__name__
    sample = {"index": index, "at": round(time.time(), 3), "value": value,
              "path": path}
    if error is not None:
        sample["error"] = error
    return sample


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="read lobby cups twice")
    parser.add_argument("--root", default=".")
    parser.add_argument("--data-root", default=None)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--serial", default=None)
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    data_root = os.path.abspath(args.data_root) if args.data_root else root
    samples = []
    try:
        time.sleep(5.0)
        samples.append(read_once(root, args.adb, args.serial, 1, data_root))
        time.sleep(5.0)
        samples.append(read_once(root, args.adb, args.serial, 2, data_root))
    except Exception as error:
        samples.append({"error": str(error) or type(error).__name__})
    same = (len(samples) == 2 and samples[0].get("value") is not None
            and samples[0].get("value") == samples[1].get("value"))
    result = {"event": "cup_watch", "samples": samples,
              "same": same, "after": samples[0].get("value") if same else None}
    try:
        logs = os.path.join(data_root, "logs")
        os.makedirs(logs, exist_ok=True)
        with open(os.path.join(logs, "cupwatch.jsonl"), "a",
                  encoding="utf-8") as handle:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
    except OSError:
        pass
    print(json.dumps(result, ensure_ascii=False))
    return 0 if same else 2


if __name__ == "__main__":
    raise SystemExit(main())
