"""Replay saved frames through a farm observer, with no device.

The farm loop reads a screen and taps a menu.  A saved session has the
screens but no game: this harness feeds the frames in order with a simulated
clock and a `ShadowActions` that only records what the loop asked for.  It
imports no farm module and builds no cycle, so the same frames can drive the
real loop later without this file knowing what a cycle is.

    python -m vanta.core.shadowfarm --frames captures/states --limit 40

No window, no emulator and no input: `ShadowActions` never leaves memory.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

FRAME_SUFFIX = ".png"
MAX_CONSECUTIVE_ERRORS = 3


class ShadowClock:
    """A clock the replay moves by its own step; never the wall clock."""

    def __init__(self, now: float = 0.0):
        self.now = float(now)

    def __call__(self) -> float:
        return self.now

    def advance(self, step: float) -> float:
        self.now += float(step)
        return self.now


class ShadowActions:
    """The farm's menu actions, recorded and never sent.

    The surface matches the cycle's menu actions so a `FarmCycle` can take
    this object where it takes the real one.  Every call answers True and
    appends its name to `calls`; `points` keeps the pick coordinates.
    """

    def __init__(self):
        self.calls: list[str] = []
        self.points: list[tuple[float, float]] = []

    def _call(self, name: str) -> bool:
        self.calls.append(name)
        return True

    def play(self) -> bool:
        return self._call("play")

    def confirm(self) -> bool:
        return self._call("confirm")

    def pick_confirm(self, point) -> bool:
        self.points.append(tuple(point))
        return self._call("pick_confirm")

    def continue_result(self) -> bool:
        return self._call("continue_result")

    def result_again(self) -> bool:
        return self._call("result_again")

    def requeue(self) -> bool:
        return self._call("requeue")

    def dismiss_dialog(self) -> bool:
        return self._call("dismiss_dialog")

    def back_to_lobby(self) -> bool:
        return self._call("back_to_lobby")

    def back_hard(self) -> bool:
        return self._call("back_hard")

    def restart_app(self) -> bool:
        return self._call("restart_app")

    def home(self) -> bool:
        return self._call("home")

    def cancel_exit(self) -> bool:
        return self._call("cancel_exit")

    def choose_brawler(self, name, point=None) -> bool:
        if point is not None:
            self.points.append(tuple(point))
        return self._call("choose:" + str(name))

    def nudge(self, in_match: bool = False) -> bool:
        return self._call("nudge:%s" % ("match" if in_match else "lobby"))

    def attack(self) -> bool:
        return self._call("attack")

    def result_center(self) -> bool:
        return self._call("result_center")


def _read_frame(path: str):
    """One PNG as a BGR array, the same contract as a live capture."""
    import numpy as np
    from PIL import Image

    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"))
    return rgb[:, :, ::-1].copy()


def load_frames(folder: str, prefix: str | None = None,
                limit: int | None = None, report: dict | None = None):
    """Load `folder`'s PNGs in name order as `(name, frame)` pairs.

    An unreadable file is skipped and listed in `report["skipped"]`; it never
    stops the load.  `report["reason"]` says why an empty result is empty.
    """
    frames = []
    skipped: list[dict] = []
    if report is not None:
        report["skipped"] = skipped
        report["reason"] = None
    try:
        names = sorted(os.listdir(folder))
    except OSError as error:
        if report is not None:
            report["reason"] = str(error) or type(error).__name__
        return frames
    for name in names:
        if not name.lower().endswith(FRAME_SUFFIX):
            continue
        if prefix and not name.startswith(prefix):
            continue
        if limit is not None and len(frames) >= int(limit):
            break
        path = os.path.join(folder, name)
        try:
            frame = _read_frame(path)
        except Exception as error:
            skipped.append({"name": name,
                            "reason": str(error) or type(error).__name__})
            continue
        frames.append((name, frame))
    return frames


def _jsonable(value):
    """A result the log can hold: JSON first, `default=str` second."""
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return {"repr": repr(value)}
    return value


def replay(frames, observe, *, step: float = 0.5, clock=None,
           events_path: str | None = None, skipped=None) -> dict:
    """Call `observe(frame, now)` once per frame, then advance the clock.

    One JSON line per observation goes to `events_path` when it is given.
    A frame that raises is recorded in `errors`; three in a row stop the
    replay with `stopped_reason`, and the frames already read stay counted.
    """
    clock = clock or ShadowClock()
    errors: list[dict] = []
    observed = 0
    last_now = clock()
    stopped_reason = None
    consecutive = 0
    handle = None
    if events_path:
        folder = os.path.dirname(os.path.abspath(events_path))
        os.makedirs(folder, exist_ok=True)
        handle = open(events_path, "w", encoding="utf-8")
    try:
        for index, item in enumerate(frames):
            try:
                name, frame = item
            except (TypeError, ValueError):
                errors.append({"index": index, "name": None,
                               "t": last_now, "error": "frame is not a pair"})
                consecutive += 1
                if consecutive >= MAX_CONSECUTIVE_ERRORS:
                    stopped_reason = "three consecutive frame errors"
                    break
                clock.advance(step)
                continue
            now = clock()
            last_now = now
            try:
                result = observe(frame, now)
            except Exception as error:
                errors.append({"index": index, "name": name, "t": now,
                               "error": str(error) or type(error).__name__})
                consecutive += 1
                clock.advance(step)
                if consecutive >= MAX_CONSECUTIVE_ERRORS:
                    stopped_reason = "three consecutive frame errors"
                    break
                continue
            consecutive = 0
            observed += 1
            if handle is not None:
                record = {"t": round(now, 3), "index": index, "name": name,
                          "result": _jsonable(result)}
                handle.write(json.dumps(record, sort_keys=True) + "\n")
            clock.advance(step)
    finally:
        if handle is not None:
            handle.close()
    return {
        "frames": observed,
        "loaded": len(frames),
        "seconds": round(last_now, 3),
        "errors": errors,
        "skipped": list(skipped or []),
        "stopped_reason": stopped_reason,
    }


def _default_observe(frame, now: float) -> dict:
    """The CLI has no cycle: it reports the frame it read and its time."""
    shape = getattr(frame, "shape", ())
    height, width = (shape[0], shape[1]) if len(shape) >= 2 else (0, 0)
    return {"size": "%dx%d" % (width, height), "t": round(float(now), 3)}


def _result_counts(results) -> dict:
    counts: dict[str, int] = {}
    for value in results:
        key = json.dumps(_jsonable(value), sort_keys=True)
        counts[key] = counts.get(key, 0) + 1
    return counts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta shadowfarm",
        description="Replay saved frames through a shadow observer. "
                    "No window, no emulator and no input.")
    parser.add_argument("--frames", required=True, help="folder of PNG frames")
    parser.add_argument("--out", default=os.path.join("logs", "shadow-farm.jsonl"),
                        help="one JSON line per observation")
    parser.add_argument("--step", type=float, default=0.5,
                        help="simulated seconds between frames")
    parser.add_argument("--limit", type=int, default=None,
                        help="read at most this many frames")
    parser.add_argument("--prefix", default=None,
                        help="only file names that start with this")
    parser.add_argument("--json", action="store_true",
                        help="print the summary as one JSON object")
    args = parser.parse_args(argv)
    if args.step <= 0:
        print("shadowfarm: --step must be greater than zero")
        return 6
    report: dict = {}
    frames = load_frames(args.frames, args.prefix, args.limit, report=report)
    if not frames:
        reason = report.get("reason") or "no PNG frames in %s" % args.frames
        print("shadowfarm: %s" % reason)
        return 4
    results = []

    def observe(frame, now):
        result = _default_observe(frame, now)
        results.append(result)
        return result

    summary = replay(frames, observe, step=args.step, events_path=args.out,
                     skipped=report.get("skipped"))
    summary["results"] = _result_counts(results)
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        print("shadowfarm: %d frames, %.2f s simulated, no input"
              % (summary["frames"], summary["seconds"]))
        print("  frames: %s" % args.frames)
        print("  events: %s" % args.out)
        for key, count in sorted(summary["results"].items()):
            print("  %dx %s" % (count, key))
        if summary["skipped"]:
            print("  skipped: %d unreadable" % len(summary["skipped"]))
        if summary["errors"]:
            print("  errors: %d" % len(summary["errors"]))
        if summary["stopped_reason"]:
            print("  stopped: %s" % summary["stopped_reason"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
