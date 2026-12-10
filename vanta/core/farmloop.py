"""The unattended farm loop as an explicit state machine.

`FarmCycle` answers one frame at a time.  This module names the loop around
it -- lobby, pick, match, result, requeue -- and writes one line per change,
so a run can be read as a chain of named steps instead of a tap stream.  It
also counts the recovery cases the cycle reports.

    python -m vanta.core.farmloop --frames captures/states --prefix state-

The run reads saved frames, uses `ShadowActions` (records, sends nothing) and
never opens a window, an emulator or the game.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .farm import FarmCycle, FarmPhase, FarmPolicy
from .shadowfarm import ShadowActions, ShadowClock, load_frames, replay

# The loop's own names.  `requeue` is the step out of the result panel: the
# next screen can be the lobby or the next match when PLAY AGAIN was used.
PHASE_LOOP = {
    FarmPhase.IDLE: "idle",
    FarmPhase.LOBBY: "lobby",
    FarmPhase.PICK: "pick",
    FarmPhase.MATCH: "match",
    FarmPhase.RESULT: "result",
    FarmPhase.RECOVER: "recover",
    FarmPhase.ERROR: "stopped",
}


class FarmLoop:
    """Drive one `FarmCycle` and log every named transition.

    The cycle already refuses a second tap before a confirmation and stops
    on its own limits.  The loop does not add a second policy: it names the
    steps, counts the requeues and the recovery cases, and keeps the stop
    reason the cycle produced.
    """

    def __init__(self, cycle: FarmCycle, log_path: str | None = None,
                 on_transition=None):
        self.cycle = cycle
        self.state = "idle"
        self.transitions: list[dict] = []
        self.requeues = 0
        self.recovery: dict[str, int] = {}
        self.stop_reason: str | None = None
        self._handle = None
        self._on_transition = on_transition
        if log_path:
            folder = os.path.dirname(os.path.abspath(log_path))
            os.makedirs(folder, exist_ok=True)
            self._handle = open(log_path, "w", encoding="utf-8")

    # ------------------------------------------------------------- one frame
    def observe(self, frame, now: float | None = None) -> str:
        """Feed one frame to the cycle and return the loop's named state."""
        before = len(self.cycle.events)
        self.cycle.observe(frame, now=now)
        self._process(self.cycle.events[before:], now)
        return self.state

    def _process(self, events, now: float | None) -> None:
        for event in events:
            name = event.get("event")
            if name == "recover":
                case = str(event.get("case") or "unknown")
                self.recovery[case] = self.recovery.get(case, 0) + 1
            elif name == "stop":
                self._stop(event.get("reason"), now)
            elif name == "state" and self._is_phase_event(event):
                self._phase_change(event, now)

    @staticmethod
    def _is_phase_event(event: dict) -> bool:
        # A node change and a phase change are both `state` lines.  Only the
        # node event carries the screen's `confidence`.
        return ("phase" in event and "previous" in event
                and "confidence" not in event)

    def _phase_change(self, event: dict, now: float | None) -> None:
        reason = str(event.get("reason") or "")
        phase = event.get("phase")
        previous = event.get("previous")
        nxt = PHASE_LOOP.get(FarmPhase(phase), self.state) if phase else None
        prev = (PHASE_LOOP.get(FarmPhase(previous), self.state)
                if previous else self.state)
        if nxt is None or nxt == "idle":
            return
        if prev == self.state and nxt == self.state:
            return
        if prev == "result" and nxt in ("lobby", "match", "pick"):
            self.requeues += 1
            self._record("result", "requeue", "left the result panel",
                         now, phase=phase)
            self._record("requeue", nxt, reason or "next screen", now,
                         phase=phase)
            return
        self._record(prev, nxt, reason or "phase change", now, phase=phase)

    def _stop(self, reason, now: float | None) -> None:
        self.stop_reason = str(reason) if reason else "stopped"
        if self.state != "stopped":
            self._record(self.state, "stopped", self.stop_reason, now,
                         phase="error")

    def _record(self, previous: str, current: str, reason: str,
                now: float | None, **fields) -> None:
        record = {
            "t": None if now is None else round(float(now), 3),
            "from": previous,
            "to": current,
            "reason": reason,
            "frame": self.cycle.frame_count,
        }
        record.update(fields)
        self.state = current
        self.transitions.append(record)
        if self._handle is not None:
            record_text = json.dumps(record, sort_keys=True)
            self._handle.write(record_text + "\n")
            self._handle.flush()
        if self._on_transition is not None:
            self._on_transition(record)

    # ---------------------------------------------------------------- a run
    def run(self, frames, *, step: float = 0.5, events_path: str | None = None):
        """Replay `(name, frame)` pairs through this loop with a fake clock."""
        # The replay must advance the clock the cycle itself reads; a second
        # clock would leave the ledger and the stats on a stale time.
        clock = getattr(self.cycle, "clock", None)
        if not hasattr(clock, "advance"):
            clock = ShadowClock()
        summary = replay(frames, self.observe, step=step, clock=clock,
                         events_path=events_path)
        summary["loop"] = self.summary()
        return summary

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def summary(self) -> dict:
        states = [record["to"] for record in self.transitions]
        return {
            "state": self.state,
            "transitions": len(self.transitions),
            "requeues": self.requeues,
            "matches": states.count("match"),
            "results": states.count("result"),
            "recovery": dict(self.recovery),
            "stop_reason": self.stop_reason,
            "cycle": {
                "phase": self.cycle.phase.value,
                "recoveries": self.cycle.recoveries,
                "recovery_cases": dict(self.cycle.recovery_cases),
                "bad_frames": self.cycle.bad_frames,
                "actions": sum(1 for event in self.cycle.events
                               if event.get("event") == "action"
                               and event.get("ok")),
            },
        }


def build_cycle(work: str, brawlers=("bull",), policy: FarmPolicy | None = None,
                clock=None) -> tuple[FarmCycle, ShadowActions]:
    """The one shadow wiring: recorded actions, the cycle, no device."""
    os.makedirs(work, exist_ok=True)
    actions = ShadowActions()
    cycle = FarmCycle(actions, brawlers=brawlers, policy=policy,
                      clock=clock or ShadowClock(), root=work)
    return cycle, actions


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta farmloop",
        description="Replay saved frames through the named farm loop. "
                    "No window, no emulator and no input.")
    parser.add_argument("--frames", required=True, help="folder of PNG frames")
    parser.add_argument("--prefix", default=None,
                        help="only file names that start with this")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--step", type=float, default=0.5,
                        help="simulated seconds between frames")
    parser.add_argument("--work", default=os.path.join("logs", "shadow-farm"),
                        help="folder for the cycle's own ledger and crops")
    parser.add_argument("--out", default=None,
                        help="transition log (default: <work>/transitions.jsonl)")
    parser.add_argument("--brawlers", default="bull",
                        help="comma-separated brawler ids for the pick")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.step <= 0:
        print("farmloop: --step must be greater than zero")
        return 6
    report: dict = {}
    frames = load_frames(args.frames, args.prefix, args.limit, report=report)
    if not frames:
        reason = report.get("reason") or "no PNG frames in %s" % args.frames
        print("farmloop: %s" % reason)
        return 4
    out = args.out or os.path.join(args.work, "transitions.jsonl")
    brawlers = tuple(name.strip().lower()
                     for name in args.brawlers.split(",") if name.strip())
    cycle, actions = build_cycle(args.work, brawlers=brawlers or ("bull",))
    loop = FarmLoop(cycle, log_path=out,
                    on_transition=None if args.json else _print_transition)
    try:
        summary = loop.run(frames, step=args.step,
                           events_path=os.path.join(args.work,
                                                    "observations.jsonl"))
    finally:
        loop.close()
    summary["skipped"] = report.get("skipped")
    summary["calls"] = len(actions.calls)
    summary["out"] = out
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        says = summary["loop"]
        print("frames %d  transitions %d  requeues %d  matches %d  "
              "results %d  taps %d" % (
                  summary["frames"], says["transitions"], says["requeues"],
                  says["matches"], says["results"], summary["calls"]))
        print("state %s  phase %s  stop %s" % (
            says["state"], says["cycle"]["phase"],
            says["stop_reason"] or "none"))
        if says["recovery"]:
            print("recovery %s" % json.dumps(says["recovery"],
                                             sort_keys=True))
        if summary["errors"]:
            print("errors %d" % len(summary["errors"]))
        print("shadow (no input) · %s · %s" % (out, "saved frames"))
    return 0


def _print_transition(record: dict) -> None:
    print("[t=%s] %s -> %s: %s" % (
        "%0.1f" % record["t"] if record["t"] is not None else "?",
        record["from"], record["to"], record["reason"]))


if __name__ == "__main__":
    sys.exit(main())
