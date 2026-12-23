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
import os
import random
import subprocess
import threading
import time
from collections import deque

from .humanize import curved_swipe


def hidden_kwargs() -> dict:
    """Keep every helper process off the desktop.

    A console flash is a visible window even when the command is harmless.
    The live route starts adb, MuMuManager and scrcpy from the same policy so
    one missing flag cannot put a black box on the user's screen.
    """
    if os.name != "nt":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": startupinfo,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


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
    # A hold gesture is 1.2 s, so three seconds without an echo is a shell
    # that is not answering: without this the sender thread waits forever,
    # `alive` stays true, and the bot plays on without moving a finger.
    ECHO_TIMEOUT = 3.0

    def __init__(self, argv, clock=time.monotonic):
        self.argv = list(argv)
        self.clock = clock
        self.stats = LatencyStats()
        self.error: str | None = None
        self._proc = None
        self._thread = None
        self._watchdog = None
        self._cond = threading.Condition()
        self._closing = False
        self._inflight = False
        self._sent_at: float | None = None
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
            **hidden_kwargs(),
        )
        self._thread = threading.Thread(target=self._pump, args=(self._proc,),
                                        name="input-channel", daemon=True)
        self._thread.start()
        self._watchdog = threading.Thread(target=self._watch_echo,
                                          args=(self._proc,),
                                          name="input-watchdog", daemon=True)
        self._watchdog.start()
        return self

    def close(self, timeout: float = 2.0) -> None:
        with self._cond:
            self._closing = True
            self._cond.notify_all()
        proc, thread = self._proc, self._thread
        watchdog = self._watchdog
        self._proc = None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if thread is not None:
            thread.join(timeout)
        if watchdog is not None:
            watchdog.join(timeout)
        if proc is not None:
            for stream in (proc.stdin, proc.stdout):
                try:
                    if stream is not None:
                        stream.close()
                except OSError:
                    pass

    @property
    def alive(self) -> bool:
        proc, thread = self._proc, self._thread
        return (proc is not None and proc.poll() is None and not self._closing
                and thread is not None and thread.is_alive())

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
                self._sent_at = self.clock()
            try:
                try:
                    proc.stdin.write("%s; echo %s\n" % (command, token))
                    proc.stdin.flush()
                except (OSError, ValueError) as exc:
                    self.error = self.error or "write failed: %s" % exc
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                    return
                written = self.clock()
                while True:
                    try:
                        line = proc.stdout.readline()
                    except (OSError, ValueError) as exc:
                        self.error = self.error or "read failed: %s" % exc
                        try:
                            proc.terminate()
                        except OSError:
                            pass
                        return
                    if not line:
                        self.error = self.error or "shell closed"
                        return
                    if token in line:
                        break
                self.stats.add(written - queued_at, self.clock() - written)
            finally:
                with self._cond:
                    self._inflight = False
                    self._sent_at = None

    def _watch_echo(self, proc) -> None:
        """Kill a shell that accepted a command but never echoed it back.

        A blocked `readline` cannot be timed out from another thread, but
        terminating the process makes it return. This is why the channel
        owns a watchdog instead of relying on a timeout `Popen` has no
        setting for.
        """
        while True:
            with self._cond:
                if self._closing:
                    return
                sent_at = self._sent_at
                if not self._inflight or sent_at is None:
                    self._cond.wait(0.2)
                    continue
                gap = self.clock() - sent_at
                if gap <= self.ECHO_TIMEOUT:
                    self._cond.wait(min(0.2, self.ECHO_TIMEOUT - gap))
                    continue
                self.error = self.error or (
                    "adb did not answer in %.1f s" % self.ECHO_TIMEOUT)
            try:
                proc.terminate()
            except OSError:
                pass
            return


class AdbDevice:
    # Every open gets the same budget before another one is allowed: a
    # channel that dies at once is still a broken adb, and reopening it
    # every frame is a process storm. A channel that is still alive is
    # returned before the deadline is consulted; one that worked past the
    # deadline is reopened on the next frame that needs it.
    RESTART_SECONDS = 2.0

    def __init__(self, serial: str | None = None, adb: str = "adb", channel=None,
                 control=None, height: int | None = None,
                 frame_size: tuple[int, int] | None = None,
                 device_size: tuple[int, int] | None = None):
        self.adb = adb
        self.serial = serial
        self.height = int(height or 0)
        # A scaled capture (scrcpy --max-size, a resized window) speaks in
        # frame pixels while adb input speaks in device pixels.  Both sizes
        # are kept so every gesture lands on the same fraction of the screen.
        self.frame_size = (tuple(int(v) for v in frame_size)
                           if frame_size else None)
        self.device_size = (tuple(int(v) for v in device_size)
                            if device_size else None)
        self._channel = channel
        # scrcpy's app_process injector. When it is alive every gesture goes
        # there; adb shell input is only the fallback, because some games
        # drop its events with NO_INPUT_CHANNEL.
        self.control = control
        self._retry_at = 0.0
        self._instant_at = 0.0
        self._last_error: str | None = None
        self._joystick_down = False
        self._rng = random.Random()
        # BlueStacks on this host injects touch with the Y axis mirrored.
        self.flip_y = str(os.environ.get("VANTA_INPUT_FLIP_Y", "")).lower() in (
            "1", "true", "yes", "on")

    def _scaled(self, x, y):
        """Frame pixels to device pixels, when the capture is scaled."""
        frame, device = self.frame_size, self.device_size
        if frame and device:
            fw, fh = frame
            dw, dh = device
            if fw > 0 and fh > 0 and (fw, fh) != (dw, dh):
                return x * dw / float(fw), y * dh / float(fh)
        return x, y

    def _point(self, x, y):
        x, y = self._scaled(x, y)
        if self.flip_y:
            height = self.device_size[1] if self.device_size else self.height
            y = height - y
        return x, y

    @property
    def channel(self) -> AdbChannel:
        """A live shell, reopened after a dead one within a fixed budget.

        The old channel stayed dead forever: every frame wrote into a pipe
        with no reader, and the failure was either silent or one process per
        frame. Reopening here makes a dropped adb a pause, not the end of
        the match, and one deadline keeps a broken adb from spawning a
        shell thirty times a second. A shell that already echoed a command
        gets one immediate reopen per budget, so a late drop is not a halt.
        """
        channel = self._channel
        if channel is not None and channel.alive:
            self._last_error = None
            return channel
        now = time.monotonic()
        delivered = False
        if channel is not None:
            self._last_error = (channel.error
                                or self._last_error or "adb channel is down")
            # A shell that echoed at least one command was working: it
            # may reopen at once, once per budget. A shell that never
            # answered is the broken adb the budget is for.
            delivered = getattr(getattr(channel, "stats", None), "sent", 0) > 0
            channel.close()
            self._channel = None
        instant = delivered and now - self._instant_at >= self.RESTART_SECONDS
        if now < self._retry_at and not instant:
            raise RuntimeError(self._last_error or "adb channel is restarting")
        if instant:
            self._instant_at = now
        try:
            channel = AdbChannel(self._args("shell")).start()
        except (OSError, ValueError) as error:
            self._last_error = "adb channel could not start: %s" % error
            self._retry_at = now + self.RESTART_SECONDS
            raise RuntimeError(self._last_error) from error
        self._channel = channel
        self._retry_at = now + self.RESTART_SECONDS
        self._last_error = None
        return channel

    def _args(self, *args):
        cmd = [self.adb]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd + list(args)

    # ---------- commands ----------
    def _control(self, name: str, *args) -> bool:
        """Try one gesture on scrcpy; False means use the adb fallback."""
        control = self.control
        if control is None or not control.alive:
            return False
        try:
            getattr(control, name)(*args)
            return True
        except (OSError, RuntimeError):
            # A dropped control socket falls back to adb for this gesture;
            # the next frame can try scrcpy again.
            return False

    def swipe(self, x1, y1, x2, y2, ms: int = 60, replace: bool = True):
        # The scrcpy control server is built with the frame size and maps
        # frame pixels to the display itself; only the adb fallback needs
        # the frame-to-device scale.
        if self._control("swipe", x1, y1, x2, y2, ms):
            return
        x1, y1 = self._point(x1, y1)
        x2, y2 = self._point(x2, y2)
        command = "input touchscreen swipe %d %d %d %d %d" % (
            int(x1), int(y1), int(x2), int(y2), int(ms))
        if replace:
            self.channel.move(command)
        else:
            self.channel.run(command)

    def tap(self, x, y):
        # scrcpy's server injects through the app_process InputManager path.
        # The old `adb shell input tap` returned ok but the game reported
        # NO_INPUT_CHANNEL and never changed screen.
        if self._control("tap", x, y):
            return
        channel = self.channel
        if not channel.alive:
            raise RuntimeError("input channel closed: %s"
                               % (channel.error or "no shell"))
        x, y = self._point(x, y)
        channel.run("input touchscreen tap %d %d" % (int(x), int(y)))

    def keyevent(self, code: int) -> None:
        """Send one Android key, used for the menu Back in recovery."""
        if self._control("keyevent", code):
            return
        self.channel.run("input keyevent %d" % int(code))

    def hold(self, x, y):
        if self._control("hold", x, y):
            return
        # A zero-length swipe at a long duration is the ADB way to hold.
        x, y = self._point(x, y)
        self.channel.run("input touchscreen swipe %d %d %d %d 1200"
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
        if self.control is not None:
            try:
                self.control.close()
            except (OSError, RuntimeError):
                pass
            self.control = None
        if self._channel is not None:
            self._channel.close()
            self._channel = None
