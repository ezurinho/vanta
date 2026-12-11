"""Measure the match gate on every frame in captures/states.

The proof is `vanta.core.hud.match_signals`.  It has two positive anchors,
both shape, and either one proves: the dark clock pill at the top centre, or
the player's own bar with its three-slot ammo strip attached under it.
`attack` stays a report field (the lobby's PLAY button is bright too).

This prints, per label, each anchor, the rule before this pass (`bar and
clock and attack`), the rule now (`proven`), and the frames with no HUD at
all.  The before/after columns use the same code path and the same frames,
so the difference is the gate, not the sample.

The labels are screenshots taken seconds apart, not camera frames, and the
recorder is known to mislabel frames around a result (a mode intro or a
highlight replay lands in the `result` bucket).  `scripts/fire_bench.py`
and `docs/LIVE.md` carry the curated 11-frame set; this file is the bulk
measurement, not the gold set.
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

LABELS = ("match", "result", "brawler_select", "lobby", "offer",
          "matchmaking", "countdown", "disconnect", "loading",
          "exit_dialog", "unknown")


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
        bar = signals["bar"] is not None
        rows.append({
            "path": path, "label": label_of(path),
            "session": session_of(path),
            "bar": bar,
            "clock": bool(signals["clock"]),
            "pips": bool(signals.get("pips")),
            "attack": bool(signals["attack"]),
            # The rule the gate shipped before this pass, kept here so the
            # before/after columns cannot drift apart.
            "before": bool(bar and signals["clock"] and signals["attack"]),
            "proven": bool(signals["proven"]),
            "reason": signals.get("gate_reason"),
        })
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


def ratio(pair):
    return pair[1] / pair[0] if pair[0] else 0.0


def main() -> int:
    if not os.path.isdir(STATES):
        print(json.dumps({"error": "missing %s" % STATES}))
        return 2
    stride = max(1, int(os.environ.get("VANTA_STRIDE", "1")))
    rows = measure(stride)
    if not rows:
        print(json.dumps({"error": "no readable frame in %s" % STATES}))
        return 2
    counts = {key: table(rows, key) for key in
              ("bar", "clock", "pips", "attack", "before", "proven")}
    labels = [label for label in LABELS if label in counts["proven"]]
    labels += sorted(set(counts["proven"]) - set(labels))

    print("frames %d · stride %d · captures/states" % (len(rows), stride))
    header = ("%-15s %5s %6s %6s %6s %7s %7s %7s  %s"
              % ("label", "n", "bar", "clock", "pips", "attack",
                 "before", "after", "no hud"))
    print(header)
    print("-" * len(header))
    for label in labels:
        n = counts["proven"][label][0]
        def pct(key, label=label):
            return 100.0 * ratio(counts[key][label])
        no_hud = sum(1 for row in rows
                     if row["label"] == label
                     and not row["bar"] and not row["clock"])
        print("%-15s %5d %5.1f%% %5.1f%% %5.1f%% %6.1f%% %6.1f%% %6.1f%%  %5d"
              % (label, n, pct("bar"), pct("clock"), pct("pips"),
                 pct("attack"), pct("before"), pct("proven"), no_hud))

    match = [row for row in rows if row["label"] == "match"]
    hud = [row for row in match if row["bar"] or row["clock"]]
    print()
    print("match %d · with a HUD anchor %d · no HUD %d (%.1f%%)"
          % (len(match), len(hud), len(match) - len(hud),
             100.0 * (len(match) - len(hud)) / max(1, len(match))))
    for key, name in (("before", "before"), ("proven", "after ")):
        raw = 100.0 * sum(1 for row in match if row[key]) / max(1, len(match))
        live = 100.0 * sum(1 for row in hud if row[key]) / max(1, len(hud))
        print("%s: raw %5.1f%% · with a HUD anchor %5.1f%%" % (name, raw, live))

    print()
    print("reasons on match frames:")
    reasons = collections.Counter(row["reason"] for row in match)
    for reason, count in reasons.most_common():
        print("  %-16s %4d" % (reason, count))

    curated = [row for row in rows if row["curated"]]
    if curated:
        print()
        print("curated (label repeated next to the frame):")
        for key in ("before", "proven"):
            per = table(curated, key)
            print("  %-7s match %5.1f%% · result %5.1f%% · select %5.1f%% · "
                  "lobby %5.1f%%"
                  % (key, 100.0 * ratio(per.get("match", [0, 0])),
                     100.0 * ratio(per.get("result", [0, 0])),
                     100.0 * ratio(per.get("brawler_select", [0, 0])),
                     100.0 * ratio(per.get("lobby", [0, 0]))))

    report = {
        "frames": len(rows), "stride": stride,
        "counts": {key: {label: list(pair) for label, pair in table(rows, key).items()}
                   for key in ("bar", "clock", "pips", "attack", "before",
                               "proven")},
        "match": {"all": len(match), "hud": len(hud),
                  "before": sum(1 for row in match if row["before"]),
                  "after": sum(1 for row in match if row["proven"])},
        "reasons": dict(reasons),
    }
    out = os.path.join(ROOT, "logs", "match-gate-fullset.json")
    try:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
        print("\nwrote %s" % out, file=sys.stderr)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
