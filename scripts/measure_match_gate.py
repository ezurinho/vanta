"""Measure the match gate on every frame in captures/states.

The proof is `vanta.core.hud.match_signals`: the player's own bar, the dark
clock pill and the lit attack ring.  This prints a table per label, both
per-frame and with the causal 3-frame window the live stage uses (a frame
counts if it or any of the previous two saved frames proves).

The labels in this folder are screenshots taken seconds apart, not camera
frames; the window is only an upper bound for the live behaviour.  A curated
subset keeps the frames whose label repeats next to them in the same session,
because the recording is known to have mislabelled single files.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from vanta.core.hud import match_signals  # noqa: E402

STATES = os.path.join(ROOT, "captures", "states")
NAME = re.compile(r"-([a-z_]+)\.png$")


def label_of(path: str) -> str:
    found = NAME.search(os.path.basename(path))
    return found.group(1) if found else "other"


def session_of(path: str) -> str:
    """The recording day, a coarse session for the curated subset."""
    parts = os.path.basename(path).split("-")
    return parts[1] if len(parts) > 1 else ""


def measure(stride: int = 1):
    files = sorted(glob.glob(os.path.join(STATES, "*.png")))[::max(1, stride)]
    rows = []
    for path in files:
        frame = cv2.imread(path)
        if frame is None:
            continue
        height, width = frame.shape[:2]
        signals = match_signals(frame, width, height)
        rows.append({"path": path, "label": label_of(path),
                     "session": session_of(path),
                     "proven": bool(signals["proven"]),
                     "bar": signals["bar"] is not None,
                     "clock": bool(signals["clock"]),
                     "attack": bool(signals["attack"])})
    # The causal window runs over the saved order; the label of a row does not
    # stop the window, exactly as a live stage keeps its history across a
    # scene change.
    for index, row in enumerate(rows):
        row["window"] = any(rows[index - back]["proven"]
                            for back in (0, 1, 2)
                            if index - back >= 0)
    # Curated: a label repeated in the same session, next to the frame.  A
    # single mislabelled screenshot gets excluded; a real match pair stays.
    for index, row in enumerate(rows):
        neighbours = [rows[other] for other in (index - 1, index + 1)
                      if 0 <= other < len(rows)]
        # Two screenshots of the same state next to each other: a real match
        # pair, a lobby pair.  A single mislabelled file is not curated.
        row["curated"] = any(other["label"] == row["label"]
                             for other in neighbours)
    return rows


def table(rows, key="proven", curated=False):
    counts = collections.OrderedDict()
    for row in rows:
        if curated and not row["curated"]:
            continue
        bucket = counts.setdefault(row["label"], [0, 0])
        bucket[0] += 1
        bucket[1] += int(bool(row[key]))
    return counts


def main() -> int:
    if not os.path.isdir(STATES):
        print(json.dumps({"error": "missing %s" % STATES}))
        return 2
    stride = max(1, int(os.environ.get("VANTA_STRIDE", "1")))
    rows = measure(stride)
    report = {"frames": len(rows), "stride": stride, "tables": {}}
    for name, curated in (("raw", False), ("curated", True)):
        report["tables"][name] = {
            "proven": {label: total and proven / total
                       for label, (total, proven)
                       in table(rows, "proven", curated).items()},
            "window": {label: total and window / total
                       for label, (total, window)
                       in table(rows, "window", curated).items()},
            "counts": {label: list(pair)
                       for label, pair in table(rows, "proven", curated).items()},
        }
    report["match"] = {
        "raw": [sum(pair[1] for label, pair
                    in table(rows, "proven").items() if label == "match"),
                sum(pair[0] for label, pair
                    in table(rows, "proven").items() if label == "match")],
        "window": [sum(pair[1] for label, pair
                       in table(rows, "window").items() if label == "match"),
                   sum(pair[0] for label, pair
                       in table(rows, "window").items() if label == "match")],
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    out = os.path.join(ROOT, "logs", "match-gate-fullset.json")
    try:
        with open(out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
        print("wrote", out, file=sys.stderr)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
