"""Offscreen live bench: capture fps, inference ms and input ms in one JSON.

The run has no brain and no touch. It grabs frames from the chosen source,
runs the detector on each one, and measures a harmless echo through one
long-lived adb shell. That is the input path a live run uses, without ever
sending a tap.

    python -m vanta.live --bench 10s
    python -m vanta.live --bench 10s --bench-out bench-live.json

A machine without MuMu, scrcpy or adb still gets an honest JSON answer: the
missing measurement is null and `error` says why, rather than a zero.
"""
from __future__ import annotations

import json
import os
import time

from .input import AdbChannel


def parse_duration(text: str | float) -> float:
    """`10s`, `1500ms`, `1m` or a bare number of seconds, greater than zero."""
    if isinstance(text, (int, float)):
        seconds = float(text)
    else:
        value = str(text).strip().lower()
        if not value:
            raise ValueError("duration is empty")
        scale = 1.0
        if value.endswith("ms"):
            scale, value = 0.001, value[:-2]
        elif value.endswith("s"):
            scale, value = 1.0, value[:-1]
        elif value.endswith("m"):
            scale, value = 60.0, value[:-1]
        try:
            seconds = float(value) * scale
        except ValueError as error:
            raise ValueError("duration %r is not a number" % text) from error
    if not seconds > 0:
        raise ValueError("duration must be greater than zero")
    return seconds


def percentile(values, share: float):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((len(ordered) - 1) * share)))
    return ordered[index]


def _metric(values, digits: int = 2) -> dict:
    if not values:
        return {"samples": 0, "ms_mean": None, "ms_p50": None,
                "ms_p95": None, "ms_max": None}
    return {
        "samples": len(values),
        "ms_mean": round(sum(values) / len(values), digits),
        "ms_p50": round(percentile(values, 0.50), digits),
        "ms_p95": round(percentile(values, 0.95), digits),
        "ms_max": round(max(values), digits),
    }


def measure_input(adb_path: str | None, serial: str | None,
                  rounds: int = 5, timeout: float = 3.0) -> dict:
    """Round-trip an echo through one long-lived adb shell. No touch is sent."""
    method = "one adb shell, echo round trip (no touch)"
    if not adb_path:
        return {"method": method, "samples": 0, "ms_p50": None,
                "ms_p95": None, "error": "no adb binary"}
    argv = [adb_path]
    if serial:
        argv += ["-s", serial]
    argv += ["shell"]
    channel = None
    try:
        channel = AdbChannel(argv).start()
        for _ in range(max(1, int(rounds))):
            channel.run("echo vanta")
            if not channel.drain(timeout):
                break
        summary = channel.stats.summary()
        result = {
            "method": method,
            "samples": summary["sent"],
            "ms_p50": summary["device_p50_ms"],
            "ms_p95": summary["device_p95_ms"],
            "end_to_end_p50_ms": summary["end_to_end_p50_ms"],
            "end_to_end_p95_ms": summary["end_to_end_p95_ms"],
            "serial": serial,
        }
        if channel.error:
            result["error"] = channel.error
        return result
    except (OSError, RuntimeError, ValueError) as error:
        return {"method": method, "samples": 0, "ms_p50": None,
                "ms_p95": None, "error": str(error) or type(error).__name__}
    finally:
        if channel is not None:
            channel.close()


def run_live_bench(seconds: float, source, detector, adb_path: str | None = None,
                   serial: str | None = None, input_rounds: int = 5) -> dict:
    """Measure the three stages separately; no frame is fed to the brain."""
    started = time.perf_counter()
    deadline = started + max(0.05, float(seconds))
    capture_ms: list[float] = []
    inference_ms: list[float] = []
    frames = 0
    frame = None
    error = None
    try:
        while time.perf_counter() < deadline:
            before = time.perf_counter()
            frame = source.grab()
            after = time.perf_counter()
            detector.detect(frame)
            done = time.perf_counter()
            capture_ms.append((after - before) * 1000.0)
            inference_ms.append((done - after) * 1000.0)
            frames += 1
    except Exception as caught:  # one bad frame is a measurement, not a crash
        error = "%s: %s" % (type(caught).__name__, str(caught) or "failed")
    elapsed = max(1e-6, time.perf_counter() - started)
    height = int(frame.shape[0]) if frame is not None else None
    width = int(frame.shape[1]) if frame is not None else None
    inference = _metric(inference_ms)
    inference_p50 = percentile(inference_ms, 0.50)
    inference["fps"] = (round(1000.0 / inference_p50, 1)
                        if inference_p50 and inference_p50 > 0 else None)
    capture = _metric(capture_ms)
    capture_p50 = percentile(capture_ms, 0.50)
    capture["fps"] = (round(1000.0 / capture_p50, 1)
                      if capture_p50 and capture_p50 > 0 else None)
    result = {
        "schema": 1,
        "seconds": round(elapsed, 3),
        "frames": frames,
        "pipeline_fps": round(frames / elapsed, 1) if frames else None,
        "capture": {
            "source": getattr(source, "name", type(source).__name__),
            "frame_size": [width, height] if frame is not None else None,
            **capture,
        },
        "inference": {
            "detector": type(detector).__name__,
            "device": getattr(detector, "device", None),
            "provider": getattr(detector, "provider", None),
            "requested_device": getattr(
                detector, "requested_device", None),
            "fallback": bool(getattr(detector, "fallback", False)),
            "fallback_reason": getattr(detector, "fallback_reason", None) or None,
            **inference,
        },
        "input": measure_input(adb_path, serial, input_rounds),
    }
    if error is not None:
        result["error"] = error
    return result


def dump_bench(result: dict, path: str | None = None) -> str:
    """The JSON text, and optionally the same text in `path`."""
    text = json.dumps(result, indent=2, sort_keys=False)
    if path:
        folder = os.path.dirname(os.path.abspath(path))
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    return text


BENCH_PROVIDER_KEYS = ("device", "provider", "samples", "ms_mean",
                       "ms_p50", "ms_p95", "fps")


def load_bench(path: str) -> dict:
    """Read a `--bench-out` file and validate the provider rows' shape."""
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError) as error:
        raise ValueError("bench-out %s is not readable JSON: %s"
                         % (path, error)) from error
    if not isinstance(payload, dict) or payload.get("schema") != 1:
        raise ValueError("bench-out %s needs schema 1" % path)
    providers = payload.get("providers")
    if not isinstance(providers, list):
        raise ValueError("bench-out %s needs a providers list" % path)
    for index, row in enumerate(providers):
        if not isinstance(row, dict):
            raise ValueError("bench-out %s provider row %d is not an object"
                             % (path, index))
        missing = [key for key in BENCH_PROVIDER_KEYS if key not in row]
        if missing:
            raise ValueError(
                "bench-out %s provider row %d is missing %s"
                % (path, index, ", ".join(missing)))
    return payload
