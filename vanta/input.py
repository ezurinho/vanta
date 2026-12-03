"""Hands: joystick, taps and swipes through ADB.

One `adb shell` stays open for the whole match and commands go down its stdin.
Spawning `adb shell input swipe` per frame costs a process per frame, and at
60 fps that is the whole frame budget: the loop falls behind and the game sees
input seconds late. The channel keeps at most one command on the wire, the
newest joystick decision replaces a stale one, taps and aims queue in order,
and every command is timed end to end.

Every path goes through `humanize` so no two frames are identical.
"""
from __future__ import annotations

import math
import random
import subprocess
import threading
import time
from collections import deque

from .humanize import curved_swipe


class LatencyStats:
    """Rolling end-to-end latency of the input channel.

    `queue` is how long a command waited for the shell (the frame decided it,
    the previous command was still running); `rtt` is the write -> echo round
    trip, which on a real device includes the gesture itself.
    """

    KEEP = 240

    def __init__(self):
        self.queue = deque(maxlen=self.KEEP)
        self.rtt = deque(maxlen=self.KEEP)
        self.sent = 0
        self.dropped = 0

    def add(self, queued: float, rtt: float) -> None:
        self.sent += 1
        self.queue.append(max(0.0, queued))
        self.rtt.append(max(0.0, rtt))

    @staticmethod
    def _at(values, p: float):
        if not values:
            return None
        ordered = sorted(values)
        index = min(len(ordered) - 1, int(round((len(ordered) - 1) * p)))
        return ordered[index]

    @classmethod
    def _ms(cls, values, p: float):
        value = cls._at(values, p)
        return None if value is None else value * 1000.0

    def summary(self) -> dict:
        end_to_end = [q + r for q, r in zip(self.queue, self.rtt, strict=False)]
        return {
            "sent": self.sent,
            "coalesced": self.dropped,
            "queue_p50_ms": self._ms(self.queue, 0.50),
            "queue_p95_ms": self._ms(self.queue, 0.95),
            "device_p50_ms": self._ms(self.rtt, 0.50),
            "device_p95_ms": self._ms(self.rtt, 0.95),
            "end_to_end_p50_ms": self._ms(end_to_end, 0.50),
            "end_to_end_p95_ms": self._ms(end_to_end, 0.95),
        }

    def report(self) -> str:
        if not self.sent:
            return "input: no commands sent"
        s = self.summary()

        def ms(value):
            return "n/a" if value is None else "%.1f" % value

        return ("input: %d sent, %d coalesced | queue p50 %s ms p95 %s ms"
                " | device p50 %s ms p95 %s ms"
                " | end-to-end p50 %s ms p95 %s ms"
                % (s["sent"], s["coalesced"],
                   ms(s["queue_p50_ms"]), ms(s["queue_p95_ms"]),
                   ms(s["device_p50_ms"]), ms(s["device_p95_ms"]),
                   ms(s["end_to_end_p50_ms"]), ms(s["end_to_end_p95_ms"])))


class AdbChannel:
    """One long-lived shell, fed command lines, one command in flight.

    Movement commands replace each other (only the newest direction matters);
    taps and aim swipes keep order. `send` never blocks on the device, so the
    frame loop is never waiting on ADB.
    """

    MAX_QUEUED = 10

    def __init__(self, argv, clock=time.monotonic):
        self.argv = list(argv)
        self.clock = clock
        self.stats = LatencyStats()
        self.error: str | None = None
        self._proc = None
        self._thread = None
        self._cond = threading.Condition()
        self._closing = False
        self._inflight = False
        self._move: tuple[str, float] | None = None
        self._fifo: deque[tuple[str, float]] = deque()
        self._seq = 0

    # ---------- lifecycle ----------
    def start(self):
        self._proc = subprocess.Popen(
            self.argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._thread = threading.Thread(target=self._pump, args=(self._proc,),
                                        name="input-channel", daemon=True)
        self._thread.start()
        return self

    def close(self, timeout: float = 2.0) -> None:
        with self._cond:
            self._closing = True
            self._cond.notify_all()
        proc, thread = self._proc, self._thread
        self._proc = None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if thread is not None:
            thread.join(timeout)
        if proc is not None:
            for stream in (proc.stdin, proc.stdout):
                try:
                    if stream is not None:
                        stream.close()
                except OSError:
                    pass

    @property
    def alive(self) -> bool:
        proc = self._proc
        return proc is not None and proc.poll() is None and not self._closing

    @property
    def idle(self) -> bool:
        with self._cond:
            return self._move is None and not self._fifo and not self._inflight

    def drain(self, timeout: float = 10.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.idle:
                return True
            time.sleep(0.005)
        return False

    # ---------- called from the frame loop ----------
    def move(self, command: str) -> None:
        with self._cond:
            if self._move is not None:
                self.stats.dropped += 1
            self._move = (command, self.clock())
            self._cond.notify()

    def run(self, command: str) -> None:
        with self._cond:
            if len(self._fifo) >= self.MAX_QUEUED:
                self._fifo.popleft()
                self.stats.dropped += 1
            self._fifo.append((command, self.clock()))
            self._cond.notify()

    # ---------- sender thread ----------
    def _next(self):
        with self._cond:
            while not self._closing and self._move is None and not self._fifo:
                self._cond.wait(0.2)
            if self._closing:
                return None
            if self._fifo:
                return self._fifo.popleft()
            item, self._move = self._move, None
            return item

    def _pump(self, proc) -> None:
        while True:
            item = self._next()
            if item is None:
                return
            command, queued_at = item
            token = "bw%05d" % self._seq
            self._seq += 1
            with self._cond:
                self._inflight = True
            try:
                try:
                    proc.stdin.write("%s; echo %s\n" % (command, token))
                    proc.stdin.flush()
                except (OSError, ValueError) as exc:
                    self.error = "write failed: %s" % exc
                    return
                written = self.clock()
                while True:
                    try:
                        line = proc.stdout.readline()
                    except (OSError, ValueError) as exc:
                        self.error = "read failed: %s" % exc
                        return
                    if not line:
                        self.error = "shell closed"
                        return
                    if token in line:
                        break
                self.stats.add(written - queued_at, self.clock() - written)
            finally:
                with self._cond:
                    self._inflight = False


class AdbDevice:
    def __init__(self, serial: str | None = None, adb: str = "adb", channel=None):
        self.adb = adb
        self.serial = serial
        self._channel = channel
        self._joystick_down = False
        self._rng = random.Random()

    @property
    def channel(self) -> AdbChannel:
        if self._channel is None:
            self._channel = AdbChannel(self._args("shell")).start()
        return self._channel

    def _args(self, *args):
        cmd = [self.adb]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd + list(args)

    def shell(self, *args, timeout: float = 5.0) -> str:
        # Rare, one-shot reads (screen size): a separate call is fine here.
        out = subprocess.run(self._args("shell", *args), capture_output=True,
                             text=True, timeout=timeout)
        return out.stdout.strip()

    def size(self) -> tuple[int, int]:
        out = self.shell("wm", "size")
        # "Physical size: 1280x720"
        try:
            value = out.split(":")[-1].strip()
            w, h = value.split("x")
            return int(w), int(h)
        except (ValueError, IndexError):
            return (1280, 720)

    # ---------- commands ----------
    def swipe(self, x1, y1, x2, y2, ms: int = 60, replace: bool = True):
        command = "input swipe %d %d %d %d %d" % (int(x1), int(y1), int(x2), int(y2), int(ms))
        if replace:
            self.channel.move(command)
        else:
            self.channel.run(command)

    def tap(self, x, y):
        self.channel.run("input tap %d %d" % (int(x), int(y)))

    def hold(self, x, y):
        # A zero-length swipe at a long duration is the ADB way to hold.
        self.channel.run("input swipe %d %d %d %d 1200"
                         % (int(x), int(y), int(x), int(y)))

    # ---------- joystick ----------
    def move(self, origin, movement, radius: float = 100.0):
        """Push a joystick anchored at `origin` in the `movement` direction."""
        mag = math.hypot(movement[0], movement[1])
        if mag < 1e-6:
            self.release()
            return
        scale = min(1.0, mag / 75.0)
        dx = movement[0] / mag * radius * scale
        dy = movement[1] / mag * radius * scale
        self.swipe(origin[0], origin[1], origin[0] + dx, origin[1] + dy, ms=45)
        self._joystick_down = True

    def release(self):
        if self._joystick_down:
            self._joystick_down = False

    # ---------- abilities ----------
    def ability(self, center, angle: float | None = None, rng: random.Random | None = None,
                reach: float = 120.0):
        """Tap or drag an ability button. `angle` aims it; None taps it."""
        rng = rng or self._rng
        if angle is None:
            self.tap(center[0] + rng.uniform(-1.5, 1.5), center[1] + rng.uniform(-1.5, 1.5))
            return
        end = (center[0] + math.cos(angle) * reach, center[1] + math.sin(angle) * reach)
        for x, y in curved_swipe(center, end, steps=6, seed=rng.randint(0, 10**6))[1:]:
            self.swipe(center[0], center[1], x, y, ms=30, replace=False)

    # ---------- measurement ----------
    def latency(self) -> dict:
        return self.channel.stats.summary()

    def report(self) -> str:
        return self.channel.stats.report()

    def close(self) -> None:
        if self._channel is not None:
            self._channel.close()
            self._channel = None


class ScreenSource:
    """Protocol: grab() -> BGR numpy array."""

    def grab(self):  # pragma: no cover - interface
        raise NotImplementedError


class MssSource(ScreenSource):
    def __init__(self, region: dict | None = None):
        import mss  # noqa: F401  (optional dependency)
        self._mss = mss.mss()
        self.region = region or self._mss.monitors[1]

    def grab(self):  # pragma: no cover - needs a display
        import numpy as np
        shot = self._mss.grab(self.region)
        return np.array(shot)[:, :, :3]


class SimSource(ScreenSource):
    """A blank frame: lets the whole pipeline run with no emulator."""

    def __init__(self, width=1280, height=720):
        self.width = width
        self.height = height

    def grab(self):  # pragma: no cover - trivial
        try:
            import numpy as np
            return np.zeros((self.height, self.width, 3), dtype=np.uint8)
        except ImportError:
            return None
