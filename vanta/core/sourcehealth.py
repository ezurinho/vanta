"""Capture failover and per-source health.

The live route needs a frame that is not black and not a stale copy.  A
source can still fail while the game is drawing: MuMu's guest surface goes
black, or a recording backend keeps returning its last frame.  This module
wraps a primary source with a second source and switches once, in place, when
the primary proves bad.  It also keeps the frames, time and bad count for each
source, so a warmup report can say which source was measured.
"""
from __future__ import annotations

import hashlib
import time

WARMUP_MIN_FPS = 8.0
WARMUP_MAX_BAD_PCT = 5.0


def warmup_verdict(frames: int, seconds: float, bad: int,
                   min_fps: float = WARMUP_MIN_FPS) -> dict:
    """The hard gate before a long farm run.

    `min_fps` is the rate the active capture can honestly reach.  A scrcpy
    stream must hold the fast threshold; an ADB PNG pump at 1280x720 cannot,
    so the caller passes its own measured ceiling instead of failing forever.
    """
    seconds = max(1e-6, float(seconds))
    frames = max(0, int(frames))
    bad = max(0, int(bad))
    min_fps = max(0.0, float(min_fps))
    fps = frames / seconds
    bad_pct = 100.0 * bad / frames if frames else 100.0
    return {
        "frames": frames,
        "seconds": round(seconds, 3),
        "fps": round(fps, 2),
        "min_fps": round(min_fps, 2),
        "bad": bad,
        "bad_pct": round(bad_pct, 2),
        "passed": bool(frames and fps >= min_fps
                       and bad_pct < WARMUP_MAX_BAD_PCT),
    }


class WatchdogSource:
    """Keep a fast capture, but fall back and retry it on a fixed clock.

    The parallel ADB source can return its last frame or stop delivering while
    its worker threads still look alive.  This wrapper gives the active source
    one second to deliver a changing frame.  On failure it closes the source,
    falls back to plain ADB, and tries the fast source again every 30 seconds.
    """

    STALE_SECONDS = 1.0
    RETRY_SECONDS = 30.0

    def __init__(self, primary_factory, fallback_factory,
                 primary_name: str = "adb raw x2",
                 fallback_name: str = "adb screencap"):
        self._primary_factory = primary_factory
        self._fallback_factory = fallback_factory
        self._names = {"parallel": primary_name, "simple": fallback_name}
        self._source = None
        self._mode = "parallel"
        self._switched_at = time.monotonic()
        self._mode_started = self._switched_at
        self._switches = 0
        self._events: list[dict] = []
        self._stats: dict[str, dict] = {}
        self._last_digest = None
        self._same_since = None
        self.last_error: str | None = None
        self._open_primary()

    def _open_primary(self) -> None:
        self._source = self._primary_factory()
        self._mode = "parallel"
        self._mode_started = time.monotonic()
        self._switched_at = self._mode_started
        self._last_digest = None
        self._same_since = None

    def _finish_mode(self) -> None:
        name = self._names[self._mode]
        row = self._stats.setdefault(name, {"frames": 0, "bad": 0,
                                            "seconds": 0.0})
        row["seconds"] += max(0.0, time.monotonic() - self._mode_started)

    def _switch_to_simple(self, reason: str) -> None:
        if self._mode == "simple":
            return
        self._finish_mode()
        closer = getattr(self._source, "close", None)
        if closer is not None:
            try:
                closer()
            except Exception:
                pass
        self._source = self._fallback_factory()
        self._mode = "simple"
        self._mode_started = time.monotonic()
        self._switched_at = self._mode_started
        self._switches += 1
        self._events.append({"event": "source_switch",
                             "from": self._names["parallel"],
                             "to": self._names["simple"],
                             "reason": reason})

    def _retry_fast(self) -> None:
        if self._mode != "simple":
            return
        if time.monotonic() - self._switched_at < self.RETRY_SECONDS:
            return
        self._finish_mode()
        closer = getattr(self._source, "close", None)
        if closer is not None:
            try:
                closer()
            except Exception:
                pass
        try:
            self._open_primary()
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            self._source = self._fallback_factory()
            self._mode = "simple"
            self._mode_started = time.monotonic()
            self._switched_at = self._mode_started
            return
        self._switches += 1
        self._events.append({"event": "source_switch",
                             "from": self._names["simple"],
                             "to": self._names["parallel"],
                             "reason": "30 s retry"})

    def _frame_reason(self, frame) -> str | None:
        try:
            import cv2
            import numpy as np
        except ImportError:
            return None
        data = np.asarray(frame)
        if data.ndim != 3 or data.shape[0] < 8 or data.shape[1] < 8:
            return "no frame"
        # A four-channel frame raised here, exactly as it did in the guard.
        code = cv2.COLOR_BGR2GRAY if data.shape[2] == 3 else cv2.COLOR_BGRA2GRAY
        gray = cv2.cvtColor(data, code)
        digest = hashlib.blake2b(gray[::8, ::8].tobytes(),
                                 digest_size=8).hexdigest()
        now = time.monotonic()
        if digest != self._last_digest:
            self._last_digest = digest
            self._same_since = now
            return None
        if self._same_since is None:
            self._same_since = now
        if now - self._same_since >= self.STALE_SECONDS:
            return "frame did not change for 1 s"
        return None

    def _record(self, frames: int = 1, bad: int = 0) -> None:
        row = self._stats.setdefault(self._names[self._mode],
                                     {"frames": 0, "bad": 0, "seconds": 0.0})
        row["frames"] += frames
        row["bad"] += bad

    @property
    def name(self) -> str:
        return "%s + %s" % (self._names["parallel"], self._names["simple"])

    @property
    def frames(self) -> int:
        return sum(row["frames"] for row in self._stats.values())

    @property
    def errors(self) -> int:
        return sum(row["bad"] for row in self._stats.values())

    def grab(self):
        if self._mode == "simple":
            self._retry_fast()
            frame = self._source.grab()
            self._record()
            return frame
        started = time.monotonic()
        while time.monotonic() - started < self.STALE_SECONDS:
            try:
                frame = self._source.grab()
            except Exception as error:
                self.last_error = str(error) or type(error).__name__
                self._record(bad=1)
                time.sleep(0.05)
                continue
            reason = self._frame_reason(frame)
            if reason is not None:
                self.last_error = reason
                self._record(bad=1)
                if reason.startswith("frame did not change"):
                    break
                continue
            self._record()
            return frame
        self._switch_to_simple(self.last_error or "no fresh frame in 1 s")
        return self.grab()

    def stats(self) -> dict:
        rows = {}
        now = time.monotonic()
        for name, row in self._stats.items():
            seconds = row["seconds"]
            if name == self._names[self._mode]:
                seconds += max(0.0, now - self._mode_started)
            rows[name] = {
                "frames": row["frames"], "bad": row["bad"],
                "seconds": round(seconds, 3),
                "fps": round(row["frames"] / seconds, 2) if seconds else 0.0,
            }
        return {"active": self._names[self._mode],
                "switches": self._switches, "sources": rows}

    def drain_events(self) -> list[dict]:
        events, self._events = self._events, []
        return events

    def close(self) -> None:
        closer = getattr(self._source, "close", None)
        if closer is not None:
            try:
                closer()
            except Exception:
                pass


class SwitchingSource:
    """A primary capture with one automatic fallback.

    `fallback_factory` is called only when the switch happens.  That keeps the
    fallback (an adb connection) out of the run when the primary is healthy.
    One switch is allowed: flipping back and forth would turn a static menu
    into a source storm.
    """

    def __init__(self, primary, fallback_factory, fallback_name="adb png",
                 repeats: int = 1, freeze_seconds: float = 3.0,
                 name: str | None = None):
        self._sources = [(getattr(primary, "name", "primary"), primary)]
        self._fallback_factory = fallback_factory
        self._fallback_name = fallback_name
        self._active = 0
        self._repeats = max(1, int(repeats))
        self._freeze_seconds = max(0.0, float(freeze_seconds))
        self._digest = None
        self._same = 0
        self._same_since = None
        self._switched = False
        self._switch_count = 0
        self._events: list[dict] = []
        self._now = time.monotonic
        self._started = self._now()
        self._active_since = self._started
        # name -> {frames, bad, seconds, started}
        self._stats = {
            self._sources[0][0]: {"frames": 0, "bad": 0, "seconds": 0.0,
                                  "started": self._started, "ended": None},
        }
        self.name = name or "%s + %s" % (self._sources[0][0], fallback_name)

    @property
    def frames(self) -> int:
        return sum(row["frames"] for row in self._stats.values())

    @property
    def errors(self) -> int:
        return 0

    @property
    def last_error(self):
        return getattr(self._sources[self._active][1], "last_error", None)

    def _active_source(self):
        return self._sources[self._active][1]

    def _active_name(self) -> str:
        return self._sources[self._active][0]

    def _finish_active(self) -> None:
        row = self._stats[self._active_name()]
        if row["ended"] is None:
            row["ended"] = self._now()
            row["seconds"] = max(0.0, row["ended"] - row["started"])

    def _switch(self, reason: str) -> bool:
        if self._switched:
            return False
        self._switched = True
        try:
            fallback = self._fallback_factory()
        except Exception as error:
            event = {"event": "source_switch_failed", "reason": reason,
                     "from": self._active_name(),
                     "error": str(error) or type(error).__name__}
            self._events.append(event)
            return False
        self._finish_active()
        self._sources.append((getattr(fallback, "name", self._fallback_name),
                              fallback))
        self._active = len(self._sources) - 1
        self._active_since = self._now()
        self._stats[self._active_name()] = {
            "frames": 0, "bad": 0, "seconds": 0.0,
            "started": self._active_since, "ended": None,
        }
        self._digest = None
        self._same = 0
        self._same_since = None
        self._switch_count += 1
        self._events.append({
            "event": "source_switch",
            "from": self._sources[0][0],
            "to": self._active_name(),
            "reason": reason,
        })
        return True

    def _check(self, frame) -> str | None:
        """Return `black`, `frozen` or None for this frame."""
        try:
            import cv2
            import numpy as np
        except ImportError:
            return None
        if frame is None:
            return "black"
        data = np.asarray(frame)
        if data.ndim != 3 or data.shape[0] < 8 or data.shape[1] < 8:
            return "black"
        gray = cv2.cvtColor(data, cv2.COLOR_BGR2GRAY)
        if float(gray.mean()) < 3.0 or float((gray < 8).mean()) >= 0.96:
            return "black"
        digest = hashlib.blake2b(gray[::8, ::8].tobytes(),
                                 digest_size=8).hexdigest()
        if digest == self._digest:
            self._same += 1
            if self._same_since is None:
                self._same_since = self._now()
            if (self._same >= self._repeats
                    and (self._freeze_seconds <= 0.0
                         or self._now() - self._same_since
                         >= self._freeze_seconds)):
                return "frozen"
        else:
            self._digest = digest
            self._same = 0
            self._same_since = None
        return None

    def force_switch(self, reason: str = "fresh frame differs") -> bool:
        """Switch on a stale scene that is not identical frame-by-frame."""
        return self._switch(reason)

    def grab(self):
        name = self._active_name()
        source = self._active_source()
        frame = source.grab()
        row = self._stats[name]
        row["frames"] += 1
        reason = self._check(frame)
        if reason:
            row["bad"] += 1
            if not self._switched and self._switch(reason):
                # The next grab comes from the new source.  Returning the bad
                # frame would let a black frame reach the menu cycle.
                return self.grab()
        return frame

    def stats(self) -> dict:
        now = self._now()
        rows = {}
        for name, row in self._stats.items():
            seconds = (row["ended"] if row["ended"] is not None else now) \
                - row["started"]
            seconds = max(0.0, seconds)
            rows[name] = {
                "frames": row["frames"],
                "bad": row["bad"],
                "seconds": round(seconds, 3),
                "fps": round(row["frames"] / seconds, 2) if seconds else 0.0,
            }
        return {"active": self._active_name(), "switches": self._switch_count,
                "sources": rows}

    def drain_events(self) -> list[dict]:
        events, self._events = self._events, []
        return events

    def close(self) -> None:
        seen = set()
        for _name, source in self._sources:
            if id(source) in seen:
                continue
            seen.add(id(source))
            closer = getattr(source, "close", None)
            if closer is not None:
                try:
                    closer()
                except Exception:
                    pass
