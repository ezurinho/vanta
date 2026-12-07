"""Pipeline latency: one frame from grab to command, measured per stage.

The live loop and the replay path are the same `Bot.step`; this module does
not rebuild them. It attaches a small profiler to the bot and to the two
detectors that sit inside it, feeds a decoded frame through the real loop and
reports what each stage cost. Nothing here touches a device: the command goes
to a `ShadowDevice` and the frame comes from memory.

What it can measure without a match: capture from a decoded image, geometry,
the bar scan, the scene (map), the model when one is on disk, the stage
machine, the HUD reads, the world assembly, the playstyle and the command.
What it cannot: the latency of a real window/ADB capture or of screens that
only exist during a real match. Those are reported as not measured rather
than invented.
"""
from __future__ import annotations

import math
import os
import platform
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass

from .fullauto import ScreenVision
from .live import LIVE_MODE, Layout, ShadowDevice, build_bot, build_detector
from .livebench import _metric, dump_bench
from .model import CompositeDetector
from .pyla import resolve_path
from .sandbox import load

# Leaf stages, in the order the frame walks them. `detect` is the whole
# detector and intentionally contains `bars`, `map` and `model`; `total` is
# measured outside and is not their sum.
STAGES = ("capture", "geometry", "bars", "map", "model", "detect", "world",
          "clock_probe", "stage", "hud", "decision", "command", "step",
          "screen", "total")
LEAF_STAGES = ("capture", "geometry", "bars", "map", "model", "stage",
               "clock_probe", "hud", "world", "decision", "command", "screen")

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "..", ".."))
DEFAULT_PLAYSTYLE = os.path.join(ROOT, "playstyles", "universal.pyla")
DEFAULT_OUT = os.path.join(ROOT, "models", "bench-pipeline.json")


class PipelineProfiler:
    """Stage timers for one frame, with no measurement when detached.

    `Bot` and the detectors accept a callable; returning a no-op context from
    `__call__` would still cost a call per stage, so they check for None and
    a live run with no profiler pays one `if`.
    """

    def __init__(self):
        self.frames: list[dict[str, float]] = []
        self._current: dict[str, float] | None = None

    def begin(self) -> None:
        self._current = {}

    def reset(self) -> None:
        self.frames.clear()
        self._current = None

    @contextmanager
    def measure(self, stage: str):
        """Time a stage; repeated use in one frame adds up."""
        if self._current is None:
            yield
            return
        started = time.perf_counter()
        try:
            yield
        finally:
            spent = (time.perf_counter() - started) * 1000.0
            self._current[stage] = self._current.get(stage, 0.0) + spent

    def __call__(self, stage: str):
        return self.measure(stage)

    def finish(self, total_ms: float, step_ms: float | None = None) -> None:
        if self._current is None:
            return
        self._current["total"] = float(total_ms)
        if step_ms is not None:
            self._current["step"] = float(step_ms)
        self.frames.append(self._current)
        self._current = None

    def values(self, stage: str) -> list[float]:
        return [frame[stage] for frame in self.frames if stage in frame]


@dataclass
class Fixture:
    name: str
    path: str
    crop_top: int = 0
    note: str = ""


def default_fixtures() -> list[Fixture]:
    """The frames that already exist in this checkout, not new captures."""
    return [
        Fixture("launcher-real",
                os.path.join(ROOT, "docs", "calibration", "real",
                             "mumu-home-1920x1080.webp"),
                note="real MuMu launcher (no match)"),
        Fixture("match-real",
                os.path.join(ROOT, "docs", "calibration", "mumu-default.webp"),
                crop_top=28,
                note="real Duo window, title bar cropped like live"),
        Fixture("match-drawn",
                os.path.join(ROOT, "docs", "calibration", "drawn-720p.png"),
                note="synthetic match fixture"),
    ]


class StaticSource:
    """A source that returns one decoded frame, the way a replay does."""

    name = "memory frame (decoded once)"

    def __init__(self, frame):
        self.frame = frame
        self.frames = 0

    def grab(self):
        self.frames += 1
        return self.frame


class ImageError(RuntimeError):
    """A fixture could not be read; it is skipped, not guessed."""


def load_fixture(fixture: Fixture):
    """Read one BGR frame; `cv2` is the same decoder the replay uses."""
    if not os.path.isfile(fixture.path):
        raise ImageError("missing fixture: %s" % fixture.path)
    try:
        import cv2
    except ImportError as error:  # pragma: no cover - live extras are optional
        raise ImageError("opencv (cv2) is required to decode fixtures") from error
    frame = cv2.imread(fixture.path, cv2.IMREAD_COLOR)
    if frame is None:
        raise ImageError("cv2 could not decode %s" % fixture.path)
    if fixture.crop_top:
        frame = frame[int(fixture.crop_top):]
    height, width = int(frame.shape[0]), int(frame.shape[1])
    if width < 320 or height < 240:
        raise ImageError("%s is %dx%d, too small for the pipeline"
                         % (fixture.path, width, height))
    return frame


def resize_frame(frame, width: int, height: int):
    """Resize a fixture to a target canvas, preserving the BGR contract."""
    if int(frame.shape[1]) == width and int(frame.shape[0]) == height:
        return frame
    try:
        import cv2
    except ImportError as error:  # pragma: no cover - live extras are optional
        raise ImageError("opencv (cv2) is required to resize fixtures") from error
    down = width * height < frame.shape[0] * frame.shape[1]
    return cv2.resize(frame, (width, height),
                      interpolation=cv2.INTER_AREA if down else cv2.INTER_LINEAR)


def parse_sizes(text: str) -> list[tuple[int, int] | None]:
    """`1920x1080,1280x720,native` as sizes; `native` means the fixture's."""
    sizes: list[tuple[int, int] | None] = []
    for part in str(text or "").split(","):
        part = part.strip().lower()
        if not part:
            continue
        if part in ("native", "auto"):
            sizes.append(None)
            continue
        match = re.fullmatch(r"(\d{3,5})x(\d{3,5})", part)
        if not match:
            raise ValueError("size %r is not WIDTHxHEIGHT or native" % part)
        width, height = int(match.group(1)), int(match.group(2))
        if width < 320 or height < 240:
            raise ValueError("size %dx%d is below the 320x240 contract"
                             % (width, height))
        sizes.append((width, height))
    if not sizes:
        raise ValueError("at least one size is required")
    return sizes


def attach_profiler(detector, profiler: PipelineProfiler) -> None:
    """Attach the timer to `SceneDetector` and to the model wrapper.

    `CompositeDetector` times the model pass itself; its primary is a
    `SceneDetector`, which times the bar scan and the map read. A raw
    `OnnxDetector` has no timer and needs none: the wrapper around it does.
    """
    if detector is None:
        return
    if hasattr(detector, "profile"):
        detector.profile = profiler
    primary = getattr(detector, "primary", None)
    if primary is not None and primary is not detector:
        attach_profiler(primary, profiler)


def _fps(ms: float | None) -> float | None:
    if not ms or ms <= 0:
        return None
    return round(1000.0 / ms, 1)


def _stage_metrics(frames: list[dict[str, float]]) -> dict[str, dict]:
    out = {}
    for stage in STAGES:
        values = [frame[stage] for frame in frames if stage in frame]
        metric = _metric(values)
        metric["fps"] = _fps(metric["ms_p50"])
        out[stage] = metric
    return out


def budget_report(frames: list[dict[str, float]], stages: dict, budget_ms: float,
                  ) -> dict:
    """Whether the frame crossed the budget and which stage ate it.

    The budget is about the whole frame: `total` runs from the grab through
    the command and the screen read. `step` alone is reported in the stage
    table, but a frame that misses the budget after the command still missed
    it. Leaves include `screen`, so the stage that ate the frame is named.
    """
    key = "total"
    totals = [frame.get(key) for frame in frames
              if frame.get(key) is not None]
    over = [value for value in totals if value > budget_ms]
    leaves = [(name, stages[name]["ms_p95"])
              for name in LEAF_STAGES
              if stages.get(name, {}).get("ms_p95") is not None]
    worst, worst_p95 = (max(leaves, key=lambda item: item[1])
                        if leaves else (None, None))
    total = stages.get(key, {})
    p95 = total.get("ms_p95")
    maximum = total.get("ms_max")
    detail = sorted(
        ({"stage": name, "ms_p95": value}
         for name, value in leaves if value is not None),
        key=lambda item: item["ms_p95"], reverse=True)[:4]
    warning = ""
    if over:
        share = ("%.0f%%" % (100.0 * worst_p95 / p95)
                 if p95 and worst_p95 else "n/a")
        warning = ("budget %.1f ms: %d/%d frames over; frame p95 %.1f ms "
                   "(max %.1f ms); worst %s %.1f ms (%s of p95)"
                   % (budget_ms, len(over), len(totals), p95, maximum,
                      worst, worst_p95, share))
    return {
        "measured": key,
        "ms": round(float(budget_ms), 2),
        "over": bool(over),
        "over_frames": len(over),
        "frames": len(totals),
        "p95_over": bool(p95 is not None and p95 > budget_ms),
        "max_over": bool(maximum is not None and maximum > budget_ms),
        "worst_stage": worst,
        "worst_ms_p95": round(worst_p95, 2) if worst_p95 is not None else None,
        "detail": detail,
        "warning": warning,
    }


def _detector_info(detector) -> dict:
    model = None
    if isinstance(detector, CompositeDetector) and detector.extra:
        model = detector.extra[0]
    if model is None:
        return {"detector": "bars + scene (no model)", "device": None,
                "provider": None, "requested_device": None,
                "fallback": False, "fallback_reason": None}
    return {
        "detector": type(model).__name__,
        "device": getattr(model, "device", None),
        "provider": getattr(model, "provider", None),
        "requested_device": getattr(model, "requested_device", None),
        "fallback": bool(getattr(model, "fallback", False)),
        "fallback_reason": getattr(model, "fallback_reason", None) or None,
    }


def run_case(frame, size: tuple[int, int], fixture: Fixture, *,
             seconds: float = 5.0, warmup: int = 10, budget_ms: float = 33.3,
             model: str | None = None, device: str = "auto",
             playstyle: str = DEFAULT_PLAYSTYLE, brawler: str = "bull",
             mode: str = LIVE_MODE) -> dict:
    """One fixture at one canvas size, through the real `Bot.step`."""
    width, height = size
    source = StaticSource(resize_frame(frame, width, height))
    skipped: list[str] = []
    detector = build_detector(width, height, mode, model=model,
                              on_skip=skipped.append, device=device)
    profiler = PipelineProfiler()
    attach_profiler(detector, profiler)
    layout = Layout()
    song = load(resolve_path(playstyle))
    bot = build_bot(song, source, detector, layout, width, height,
                    brawler=brawler, mode=mode,
                    device=ShadowDevice(layout, width, height),
                    humanize=True, humanize_seed=0)
    bot.profiler = profiler
    vision = ScreenVision()
    frames_requested = max(1, int(round(float(seconds) * 30.0)))
    if warmup:
        for index in range(int(warmup)):
            bot.step(now=index / 30.0)
    profiler.reset()
    observations: list[str] = []
    started = time.perf_counter()
    for index in range(frames_requested):
        profiler.begin()
        tick = time.perf_counter()
        bot.step(now=(int(warmup) + index) / 30.0)
        # `step` ends when the command is out; `total` is the whole loop and
        # includes the menu read full-auto does after it.
        step_ms = (time.perf_counter() - tick) * 1000.0
        with profiler("screen"):
            observation = vision.read(
                source.frame, bars=getattr(detector, "bars", []) or [],
                width=width, height=height)
        observations.append(getattr(observation.screen, "value", "unknown"))
        profiler.finish((time.perf_counter() - tick) * 1000.0, step_ms)
    elapsed = max(1e-6, time.perf_counter() - started)
    stages = _stage_metrics(profiler.frames)
    budget = budget_report(profiler.frames, stages, budget_ms)
    info = _detector_info(detector)
    # No model on this fixture (launcher/lobby) means no inference sample.
    # Never relabel the bar scan as model latency.
    infer_metric = stages["model"]
    stage = getattr(getattr(bot, "stage", None), "stage", None)
    warnings = list(skipped)
    if not any(observation == "match" for observation in observations):
        warnings.append("no match screen in this fixture: HUD and decision "
                        "were not exercised")
    if budget["warning"]:
        warnings.append(budget["warning"])
    world = getattr(bot, "last_world", None)
    return {
        "fixture": fixture.name,
        "path": os.path.relpath(fixture.path, ROOT) if os.path.isabs(
            fixture.path) else fixture.path,
        "note": fixture.note,
        "size": [width, height],
        "frames": len(profiler.frames),
        "seconds": round(elapsed, 3),
        "pipeline_fps": round(len(profiler.frames) / elapsed, 1),
        "stage": getattr(stage, "value", stage),
        "screen": observations[-1] if observations else "unknown",
        "bars": len(getattr(detector, "bars", []) or []),
        "walls": len(getattr(world, "walls", []) or []),
        "bushes": len(getattr(world, "bushes", []) or []),
        "capture": {
            "source": source.name,
            "frame_size": [width, height],
            **{key: stages["capture"][key]
               for key in ("samples", "ms_mean", "ms_p50", "ms_p95",
                           "ms_max")},
            "fps": stages["capture"]["fps"],
        },
        "inference": {
            **info,
            **{key: infer_metric[key]
               for key in ("samples", "ms_mean", "ms_p50", "ms_p95",
                           "ms_max")},
            "fps": infer_metric["fps"],
        },
        "input": {
            "method": "ShadowDevice (records, sends nothing)",
            **{key: stages["command"][key]
               for key in ("samples", "ms_mean", "ms_p50", "ms_p95",
                           "ms_max")},
            "fps": stages["command"]["fps"],
        },
        "stages": stages,
        "budget": budget,
        "warnings": warnings,
        "model_skipped": skipped,
        "_frames": profiler.frames,
    }


def _aggregate(cases: list[dict]) -> dict:
    frames = [frame for case in cases for frame in case.get("_frames", [])]
    stages = _stage_metrics(frames)
    captures = _metric([frame["capture"] for frame in frames
                        if "capture" in frame])
    captures["fps"] = _fps(captures["ms_p50"])
    detections = _metric([frame["detect"] for frame in frames
                          if "detect" in frame])
    detections["fps"] = _fps(detections["ms_p50"])
    models = _metric([frame["model"] for frame in frames
                      if "model" in frame])
    models["fps"] = _fps(models["ms_p50"])
    return {"frames": len(frames), "stages": stages,
            "capture": captures, "detect": detections, "model": models}


def _provider_row(case: dict) -> dict:
    inference = case["inference"]
    return {
        "device": inference.get("device") or "none",
        "provider": inference.get("provider") or "rules",
        "samples": inference.get("samples") or 0,
        "ms_mean": inference.get("ms_mean"),
        "ms_p50": inference.get("ms_p50"),
        "ms_p95": inference.get("ms_p95"),
        "ms_max": inference.get("ms_max"),
        "fps": inference.get("fps"),
        "requested_device": inference.get("requested_device"),
        "fallback": inference.get("fallback"),
        "fallback_reason": inference.get("fallback_reason"),
        "fixture": case["fixture"],
        "size": case["size"],
    }


def run_pipeline_bench(fixtures: list[Fixture] | None = None,
                       sizes: list[tuple[int, int] | None] | None = None,
                       seconds: float = 5.0, warmup: int = 10,
                       budget_ms: float = 33.3, model: str | None = None,
                       device: str = "auto",
                       playstyle: str = DEFAULT_PLAYSTYLE,
                       brawler: str = "bull", mode: str = LIVE_MODE,
                       out: str | None = DEFAULT_OUT, log=print) -> dict:
    """Measure every fixture x size and return the bench document."""
    fixtures = default_fixtures() if fixtures is None else list(fixtures)
    sizes = parse_sizes("1920x1080,1280x720") if sizes is None else list(sizes)
    cases: list[dict] = []
    warnings: list[str] = []
    loaded: list[tuple[Fixture, object]] = []
    for fixture in fixtures:
        try:
            loaded.append((fixture, load_fixture(fixture)))
        except ImageError as error:
            warnings.append(str(error))
            log("skip %s: %s" % (fixture.name, error))
    if not loaded:
        raise ImageError("no readable fixtures: " + "; ".join(warnings))
    for fixture, frame in loaded:
        for size in sizes:
            width, height = (size if size is not None
                             else (int(frame.shape[1]), int(frame.shape[0])))
            log("measuring %s at %dx%d ..." % (fixture.name, width, height))
            case = run_case(frame, (width, height), fixture,
                            seconds=seconds, warmup=warmup,
                            budget_ms=budget_ms, model=model, device=device,
                            playstyle=playstyle, brawler=brawler, mode=mode)
            cases.append(case)
            for warning in case["warnings"]:
                if warning not in warnings:
                    warnings.append(warning)
    aggregate = _aggregate(cases)
    providers = []
    seen = set()
    for case in cases:
        if not case["inference"]["samples"]:
            continue
        row = _provider_row(case)
        key = (row["device"], row["provider"], row["requested_device"],
               row["fallback"], row["fallback_reason"])
        if key not in seen:
            seen.add(key)
            providers.append(row)
    result = {
        "schema": 1,
        "kind": "pipeline",
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "machine": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "opencv": _module_version("cv2"),
            "onnxruntime": _module_version("onnxruntime"),
            "gpu": os.environ.get("VANTA_GPU", "") or None,
        },
        "seconds": round(sum(case["seconds"] for case in cases), 2),
        "warmup": int(warmup),
        "budget_ms": round(float(budget_ms), 2),
        "sizes": [[size[0], size[1]] if size else "native" for size in sizes],
        "capture": {
            "source": "decoded memory frame (no window, no ADB)",
            # The existing bench has one frame size. This one can span two:
            # the top level is a summary, so it points at the widest canvas
            # and `sizes`/`cases` carry every real measurement.
            "frame_size": [max(case["size"][0] for case in cases),
                           max(case["size"][1] for case in cases)],
            "sizes": [[case["size"][0], case["size"][1]] for case in cases],
            "mixed_sizes": len({tuple(case["size"]) for case in cases}) > 1,
            **aggregate["capture"],
        },
        "inference": {
            "detector": ("model (ONNX)" if aggregate["model"]["samples"]
                         else "bars + scene (no model)"),
            "device": providers[0]["device"] if providers else None,
            "provider": providers[0]["provider"] if providers else None,
            "requested_device": (providers[0]["requested_device"]
                                 if providers else None),
            "fallback": any(row["fallback"] for row in providers),
            "fallback_reason": next((row["fallback_reason"] for row in providers
                                     if row["fallback_reason"]), None),
            **{key: aggregate["model"][key]
               for key in ("samples", "ms_mean", "ms_p50", "ms_p95",
                           "ms_max")},
            "fps": aggregate["model"]["fps"],
        },
        "input": {
            "method": "ShadowDevice (records, sends nothing)",
            **{key: aggregate["stages"]["command"][key]
               for key in ("samples", "ms_mean", "ms_p50", "ms_p95",
                           "ms_max")},
            "fps": aggregate["stages"]["command"]["fps"],
        },
        "stages": aggregate["stages"],
        "frames": aggregate["frames"],
        "cases": cases,
        "providers": providers,
        "warnings": warnings,
    }
    for case in cases:
        case.pop("_frames", None)
    if out:
        dump_bench(result, out)
        result["out"] = out
    return result


def _module_version(name: str) -> str | None:
    try:
        module = __import__(name)
    except ImportError:  # pragma: no cover - optional live extras
        return None
    return getattr(module, "__version__", None)


def format_case(case: dict) -> list[str]:
    """The per-stage table a human reads, in the existing bench style."""
    lines = ["%s · %dx%d · stage %s · screen %s · %d frames · %.1f fps"
             % (case["fixture"], case["size"][0], case["size"][1],
                case["stage"] or "none", case["screen"], case["frames"],
                case["pipeline_fps"]),
             "  %-12s %8s %8s %8s %8s" % ("stage", "p50", "p95", "max", "fps")]
    for stage in STAGES:
        metric = case["stages"].get(stage, {})
        if not metric.get("samples"):
            continue
        lines.append("  %-12s %8s %8s %8s %8s"
                     % (stage, _number(metric.get("ms_p50")),
                        _number(metric.get("ms_p95")),
                        _number(metric.get("ms_max")),
                        _number(metric.get("fps"))))
    budget = case["budget"]
    if budget["over"]:
        lines.append("  budget %.1f ms: OVER on %d/%d frames · worst %s "
                     "%.1f ms p95"
                     % (budget["ms"], budget["over_frames"], budget["frames"],
                        budget["worst_stage"], budget["worst_ms_p95"]))
        detail = ", ".join("%s %.1f" % (item["stage"], item["ms_p95"])
                           for item in budget.get("detail", []))
        if detail:
            lines.append("  detail: %s (ms p95)" % detail)
    else:
        lines.append("  budget %.1f ms: under · worst %s %.1f ms p95"
                     % (budget["ms"], budget["worst_stage"],
                        budget["worst_ms_p95"]))
    for warning in case["warnings"]:
        lines.append("  warning: %s" % warning)
    return lines


def _number(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, float) and not math.isfinite(value):
        return "-"
    return "%.2f" % value if isinstance(value, float) else str(value)


def cli(argv=None) -> int:
    """`vanta bench --pipeline [options]`."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="vanta bench",
        description="Measure one frame through the real pipeline, per stage.")
    parser.add_argument("--pipeline", action="store_true",
                        help="run the full frame -> command bench")
    parser.add_argument("--seconds", type=float, default=5.0,
                        help="measured frames as seconds at 30 fps (default 5)")
    parser.add_argument("--warmup", type=int, default=10,
                        help="frames before measurement (default 10)")
    parser.add_argument("--budget-ms", type=float, default=33.3,
                        help="per-frame budget in ms (default 33.3 = 30 fps)")
    parser.add_argument("--fixture", action="append", default=None,
                        help="frame path; repeat to replace the defaults")
    parser.add_argument("--sizes", default="1920x1080,1280x720",
                        help="comma list of WxH, or native")
    parser.add_argument("--model", default=None, help="ONNX model path")
    parser.add_argument("--device", default="auto",
                        choices=("auto", "cpu", "dml", "cuda"),
                        help="inference device (default auto)")
    parser.add_argument("--playstyle", default=None)
    parser.add_argument("--brawler", default="bull")
    parser.add_argument("--mode", default=LIVE_MODE)
    parser.add_argument("--out", default=DEFAULT_OUT,
                        help="JSON output (default models/bench-pipeline.json)")
    args = parser.parse_args(argv)
    if not args.pipeline:
        parser.print_help()
        return 6
    if args.budget_ms <= 0:
        print("bench: --budget-ms must be greater than zero", file=sys.stderr)
        return 6
    if args.seconds <= 0 or args.warmup < 0:
        print("bench: --seconds must be > 0 and --warmup >= 0",
              file=sys.stderr)
        return 6
    return command(args)


def command(args) -> int:
    """`vanta bench --pipeline`: run, print the tables and write the JSON."""
    try:
        sizes = parse_sizes(args.sizes)
        fixtures = default_fixtures()
        if args.fixture:
            fixtures = [Fixture(os.path.basename(path), path)
                        for path in args.fixture]
        result = run_pipeline_bench(
            fixtures=fixtures, sizes=sizes, seconds=args.seconds,
            warmup=args.warmup, budget_ms=args.budget_ms, model=args.model,
            device=args.device, playstyle=args.playstyle or DEFAULT_PLAYSTYLE,
            brawler=args.brawler, mode=args.mode, out=args.out)
    except (ImageError, ValueError, OSError, RuntimeError) as error:
        print("bench: %s" % error, file=sys.stderr)
        return 6
    for case in result["cases"]:
        for line in format_case(case):
            print(line)
    print("pipeline %d frames over %d case(s) · %.2f s · budget %.1f ms"
          % (result["frames"], len(result["cases"]), result["seconds"],
             result["budget_ms"]))
    if result.get("out"):
        print("wrote %s" % result["out"])
    print("not measured: real window/ADB capture latency and match-only "
          "screens; this bench runs on decoded frames with no device")
    return 0
