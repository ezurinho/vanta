"""Record a session once, replay it through the real pipeline for ever.

A calibration run needs frames that no longer exist by the time there is time
to look at them: the lobby, the select screen, the result, the super ring, the
clock, the bottom controls. `record` keeps the frames and their timestamps;
`replay` runs exactly the same `Bot` the live session runs -- scene detector,
stage gate, HUD, playstyle -- with a `ShadowDevice`, so every line says what
the run would have read and which command it would have sent, and nothing is
sent.

The manifest is rewritten after every frame, so a recording stopped with
Ctrl+C (or by a grab that starts failing) stays replayable once it has a
frame. A frame that changes size is kept as it came: `Bot`'s geometry gate
reports `geometry_mismatch`, adopts the new size only when the project
supports it, and moves the layout and the detector's viewport before the next
frame. No reader touches the mismatching frame.

    vanta capture --record --out sesion/ --seconds 15 --fps 4
    vanta capture --replay sesion/

No input is ever sent: `ShadowDevice` records the command instead.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone

from . import format, recorder
from .fullauto import Screen, ScreenObservation, ScreenVision
from .gate import GEOMETRY_MISMATCH
from .live import (
    Layout,
    ShadowDevice,
    build_bot,
    decode_png,
    find_tools,
    objective_for,
    open_capture,
)
from .loop import frame_size
from .pyla import resolve_path
from .sandbox import load

VERSION = 1
MANIFEST = "session.json"
DEFAULT_SECONDS = 10.0
DEFAULT_FPS = 3.0
DEFAULT_MAX_FRAMES = 120
DEFAULT_PLAYSTYLE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "playstyles", "universal.pyla")


def _now_stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _save(path: str, data: dict) -> None:
    """Replace the manifest in one step: a half-written one is no manifest."""
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temp, path)


def record_session(source, folder: str, *, seconds: float = DEFAULT_SECONDS,
                   fps: float = DEFAULT_FPS,
                   max_frames: int | None = DEFAULT_MAX_FRAMES,
                   clock=time.monotonic, sleep=time.sleep,
                   notes: list[str] | None = None) -> dict:
    """Grab frames into `folder` until the clock runs out; return the manifest.

    `seconds=0` disables the clock limit (tests and bounded recordings). The
    frame rate is a schedule, not a promise: a slow grab writes fewer frames
    and the timestamps stay truthful.
    """
    if fps <= 0:
        raise ValueError("fps must be greater than zero")
    if seconds < 0:
        raise ValueError("seconds cannot be negative")
    if max_frames is not None and max_frames < 0:
        raise ValueError("max_frames cannot be negative")
    if not seconds and not max_frames:
        raise ValueError("a recording needs seconds or max_frames")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, MANIFEST)
    started = clock()
    manifest = {
        "version": VERSION,
        "tool": "vanta capture",
        "source": getattr(source, "name", "source"),
        "started_at": _now_stamp(),
        "fps": float(fps),
        "seconds": float(seconds or 0.0),
        "frames": [],
        "notes": list(notes or []),
        # Grab and decode failures are errors, not fallback notes: a partial
        # session stays replayable, but the command can exit nonzero.
        "errors": [],
    }
    _save(path, manifest)
    index = 0
    while True:
        if seconds and clock() - started >= seconds:
            break
        if max_frames and index >= max_frames:
            break
        try:
            frame = source.grab()
        except KeyboardInterrupt:
            manifest["errors"].append(
                "recording interrupted at frame %d" % index)
            break
        except Exception as error:          # a grab that fails ends the tape
            manifest["errors"].append(
                "capture stopped at frame %d: %s" % (index, error))
            break
        # The timestamp belongs to the grab, not to the PNG write: a slow
        # disk would otherwise shift every transition and cooldown later.
        grabbed_at = clock() - started
        try:
            rows, width, height = recorder._rows(frame)
        except (TypeError, ValueError) as error:
            manifest["errors"].append(
                "frame %d is not a pixel array: %s" % (index, error))
            break
        name = "frame-%05d.png" % index
        try:
            recorder.write_png(os.path.join(folder, name), rows, width, height)
        except KeyboardInterrupt:
            manifest["errors"].append(
                "recording interrupted while writing frame %d" % index)
            break
        except Exception as error:
            manifest["errors"].append(
                "cannot write frame %d: %s" % (index, error))
            break
        manifest["frames"].append({
            "file": name,
            "t": round(grabbed_at, 3),
            "width": int(width),
            "height": int(height),
        })
        _save(path, manifest)
        index += 1
        due = started + index / fps
        delay = due - clock()
        if delay > 0:
            sleep(delay)
    _save(path, manifest)
    return manifest


def read_manifest(folder: str) -> dict:
    """The manifest, checked enough that a replay cannot start on nonsense."""
    path = os.path.join(folder, MANIFEST)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError as error:
        raise OSError("no %s in %s" % (MANIFEST, folder)) from error
    except ValueError as error:
        raise OSError("%s is not valid JSON: %s" % (path, error)) from error
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise OSError("%s is not a version %d session" % (path, VERSION))
    frames = data.get("frames")
    if not isinstance(frames, list) or not frames:
        errors = data.get("errors") or []
        detail = "; ".join(str(item) for item in errors[:3])
        raise OSError("%s has no frames%s" % (
            path, (": " + detail) if detail else ""))
    for index, entry in enumerate(frames):
        name = entry.get("file") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name:
            raise OSError("%s frame %d has no file" % (path, index))
        try:
            stamp = float(entry.get("t"))
        except (TypeError, ValueError) as error:
            raise OSError(
                "%s frame %d has no timestamp" % (path, index)) from error
        if not math.isfinite(stamp):
            raise OSError("%s frame %d has a non-finite timestamp"
                          % (path, index))
    return data


def read_frame(folder: str, entry: dict):
    """One recorded frame, decoded on demand."""
    path = os.path.join(folder, entry["file"])
    try:
        with open(path, "rb") as handle:
            blob = handle.read()
        frame = decode_png(blob)
    except Exception as error:
        raise OSError("cannot read %s: %s" % (path, error)) from error
    if not hasattr(frame, "shape") or len(frame.shape) < 2:
        raise OSError("%s decoded to no pixel array" % path)
    return frame


def frames_from(folder: str, manifest: dict | None = None) -> list:
    """Decode every frame; for tests and small sessions, not for replay."""
    manifest = manifest or read_manifest(folder)
    return [read_frame(folder, entry) for entry in manifest["frames"]]


class SequenceSource:
    """The replay's frame source: one recorded frame per `grab()`.

    Decoding on demand keeps a long 1080p session from being loaded whole:
    the replay holds only the frame the brain is looking at.
    """

    def __init__(self, folder: str, entries: list):
        self.folder = folder
        self.entries = entries
        self.index = 0

    def grab(self):
        if self.index >= len(self.entries):
            raise OSError("replay asked for more frames than were recorded")
        entry = self.entries[self.index]
        self.index += 1
        return read_frame(self.folder, entry)


class ReplayClock:
    """A clock the session advances: playstyle cooldowns follow replay time."""

    def __init__(self, t: float = 0.0):
        self.t = float(t)

    def __call__(self) -> float:
        return self.t


def _detector(width: int, height: int, mode: str, model: str | None):
    """The real scene detector; the ONNX model is opt-in for a replay."""
    from .scene import SceneDetector

    if model:
        from .live import build_detector

        return build_detector(width, height, mode, model=model,
                              on_skip=lambda *_: None)
    return SceneDetector(width, height, objective=objective_for(mode))


def _pct(value) -> str:
    return "%d%%" % round(max(0.0, min(1.0, float(value))) * 100)


def _clock(value) -> str:
    value = max(0, int(round(float(value))))
    return "%d:%02d" % (value // 60, value % 60)


def _field(hud, name: str) -> str:
    """One HUD number with its own reason, never a bare n/a."""
    value = getattr(hud, name, None) if hud is not None else None
    why = (getattr(hud, "reasons", {}) or {}).get(name) if hud is not None else None
    if value is None:
        return "n/a (%s)" % (why or "no_evidence")
    if name == "ammo":
        text = format.ammo(value)
    elif name == "time_left":
        text = _clock(value)
    else:
        text = _pct(value)
    confidence = (getattr(hud, "confidence", {}) or {}).get(name, 1.0)
    if confidence is not None and confidence < 1.0:
        text += " (%.2f)" % confidence
    return text


def _screen(line: ScreenObservation | None) -> str:
    if line is None:
        return "n/a"
    # A named screen keeps its own name: `lobby`, `result`, `select` are the
    # screens this harness exists to calibrate, and calling them `no_match`
    # because they are not a match is the opposite of useful.
    if line.screen is not Screen.UNKNOWN:
        return "%s %.0f%%" % (line.screen.value, line.confidence * 100)
    return "no_match (%s %.0f%% · %s)" % (
        line.screen.value, line.confidence * 100, line.reason)


def replay_session(folder: str, *, playstyle: str | None = None,
                   brawler: str = "bull", mode: str = "auto",
                   layout_path: str | None = None, model: str | None = None,
                   out=None) -> dict:
    """Run the recorded frames through the real brain; print one line each."""
    out = out or sys.stdout
    manifest = read_manifest(folder)
    first = read_frame(folder, manifest["frames"][0])
    width, height = frame_size(first)
    document = load(resolve_path(playstyle or DEFAULT_PLAYSTYLE))
    from . import playstyle_options as option_store
    saved = option_store.saved_for(document)
    layout = Layout.load(layout_path)
    detector = _detector(width, height, mode, model)
    device = ShadowDevice(layout, width, height)
    clock = ReplayClock()
    bot = build_bot(document, SequenceSource(folder, manifest["frames"]),
                    detector, layout, width, height, brawler=brawler,
                    mode=mode, device=device, humanize=True, humanize_seed=0,
                    clock=clock, enforce_viewport=False, saved=saved)
    vision = ScreenVision()
    stage_before = getattr(bot.stage, "stage", None)
    transitions = []
    geometry_changes = []
    commands = 0
    print("VANTA capture replay · %d frames · %s · %s"
          % (len(manifest["frames"]), manifest.get("source", "source"),
             os.path.abspath(folder)), file=out)
    for index, entry in enumerate(manifest["frames"]):
        device.last_command = None
        clock.t = float(entry["t"])
        bot.step(now=clock.t)
        frame = bot.last_frame
        frame_width, frame_height = frame_size(frame)
        mismatch = bot.last_geometry_reason == GEOMETRY_MISMATCH
        reading = bot.last_geometry
        stage = getattr(bot.stage, "stage", None)
        stage_text = stage.value if stage is not None else "none"
        if mismatch:
            detail = reading.detail if reading is not None else ""
            geometry = "geometry_mismatch (%s)" % detail
            if stage is not None and stage is stage_before:
                stage_text += " (held)"
            screen = "n/a (geometry_mismatch)"
            geometry_changes.append((index, detail))
        else:
            geometry = "ok %dx%d" % (frame_width, frame_height)
            observation = vision.read(frame, bars=getattr(bot.detector, "bars", []),
                                      width=frame_width, height=frame_height)
            screen = _screen(observation)
        if stage is not stage_before:
            transitions.append((index, stage_before, stage))
            stage_before = stage
        if mismatch or bot.last_hud is None:
            reason = GEOMETRY_MISMATCH if mismatch else "no_match"
            hp = ammo = super_ = clock_text = "n/a (%s)" % reason
            walls = "n/a" if mismatch else "0"
        else:
            hud = bot.last_hud
            hp = _field(hud, "hp")
            ammo = _field(hud, "ammo")
            super_ = _field(hud, "super_charge")
            clock_text = _field(hud, "time_left")
            walls = str(len(getattr(bot.last_world, "walls", []) or []))
        command = device.last_command or "none"
        if device.last_command:
            commands += 1
        print("#%03d t=%6.3f  geometry %s  stage %s  screen %s  "
              "hp %s  ammo %s  super %s  clock %s  walls %s  cmd %s"
              % (index, clock.t, geometry, stage_text, screen, hp, ammo,
                 super_, clock_text, walls, command), file=out)
    print("summary: %d frames · %d stage changes · %d geometry changes · "
          "%d commands · shadow (no input)" %
          (len(manifest["frames"]), len(transitions), len(geometry_changes),
           commands), file=out)
    for index, before, after in transitions:
        print("  #%03d %s -> %s" % (index,
                                    before.value if before else "none",
                                    after.value if after else "none"),
              file=out)
    for index, detail in geometry_changes:
        print("  #%03d geometry_mismatch: %s" % (index, detail), file=out)
    return {"frames": len(manifest["frames"]), "transitions": transitions,
            "geometry": geometry_changes,
            "commands": commands, "would_send": device.total,
            "source": manifest.get("source")}


# --------------------------------------------------------------------- CLI
def _record(args) -> int:
    tools = find_tools()
    source, kind, notes = open_capture(tools, args.source, args.window)
    if source is None:
        print("capture: no source worked", file=sys.stderr)
        for note in notes:
            print("  %s" % note, file=sys.stderr)
        return 4
    print("capture: %s -> %s" % (kind, os.path.abspath(args.out)))
    for note in notes:
        print("  fallback: %s" % note)
    try:
        manifest = record_session(source, args.out, seconds=args.seconds,
                                  fps=args.fps, max_frames=args.max_frames,
                                  notes=notes)
    except ValueError as error:
        print("capture: %s" % error, file=sys.stderr)
        return 6
    except OSError as error:
        print("capture: %s" % error, file=sys.stderr)
        return 4
    finally:
        close = getattr(source, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass
    print("wrote %d frames to %s/%s"
          % (len(manifest["frames"]), os.path.abspath(args.out), MANIFEST))
    for error in manifest.get("errors", []):
        print("  error: %s" % error, file=sys.stderr)
    # A partial session is kept and replayable, but a script must be able to
    # tell it from a complete one.
    return 5 if manifest.get("errors") else 0


def _replay(args) -> int:
    try:
        replay_session(args.replay, playstyle=args.playstyle,
                       brawler=args.brawler, mode=args.mode,
                       layout_path=args.layout, model=args.model)
    except OSError as error:
        print("capture: %s" % error, file=sys.stderr)
        return 4
    except ValueError as error:
        print("capture: %s" % error, file=sys.stderr)
        return 6
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):            # a redirected pipe may not
        pass
    parser = argparse.ArgumentParser(
        prog="vanta capture",
        description="Record a frame sequence and replay it through the "
                    "real pipeline. It never sends input.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", action="store_true",
                      help="grab frames into --out")
    mode.add_argument("--replay", metavar="DIR",
                      help="replay a session folder")
    parser.add_argument("--out", help="session folder for --record")
    parser.add_argument("--source", default="auto",
                        choices=("auto", "window", "adb", "scrcpy"))
    parser.add_argument("--window", help="emulator window title")
    parser.add_argument("--seconds", type=float, default=DEFAULT_SECONDS,
                        help="recording length (0 = until --max-frames)")
    parser.add_argument("--fps", type=float, default=DEFAULT_FPS,
                        help="frames per second to request")
    parser.add_argument("--max-frames", type=int, default=DEFAULT_MAX_FRAMES)
    parser.add_argument("--playstyle", help="playstyle id or path for --replay")
    parser.add_argument("--brawler", default="bull")
    parser.add_argument("--mode", default="auto")
    parser.add_argument("--layout", help="layout JSON for --replay")
    parser.add_argument("--model", help="ONNX detector for --replay "
                                        "(default: rule detector)")
    args = parser.parse_args(argv)
    if args.record and not args.out:
        parser.error("--record needs --out DIR")
    if args.record:
        if args.fps <= 0:
            print("capture: --fps must be greater than zero", file=sys.stderr)
            return 6
        if args.seconds < 0:
            print("capture: --seconds cannot be negative", file=sys.stderr)
            return 6
        if args.max_frames < 0:
            print("capture: --max-frames cannot be negative", file=sys.stderr)
            return 6
        if args.seconds == 0 and args.max_frames == 0:
            print("capture: --seconds 0 needs --max-frames", file=sys.stderr)
            return 6
    if args.replay and not os.path.isdir(args.replay):
        print("capture: %s is not a folder" % args.replay, file=sys.stderr)
        return 4
    if args.record:
        return _record(args)
    return _replay(args)


if __name__ == "__main__":                # pragma: no cover
    raise SystemExit(main())
