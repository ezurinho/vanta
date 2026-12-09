"""Touch input through the scrcpy server, without a window or adb input.

`adb shell input tap` goes through the shell's InputManager call and some
games ignore it (`NO_INPUT_CHANNEL`). scrcpy's server runs as `app_process`
and injects events through the same hidden InputManager API, which is the
path that worked in the old batches.

The server is started directly, not through the scrcpy window client. It
runs with video and audio off and only the control socket on. That keeps the
whole route headless and leaves the capture source (`ScrcpySource`) alone.

Wire format (scrcpy 5.0.1):
  dummy byte 0, 64-byte device name, then 32-byte touch messages.
"""
from __future__ import annotations

import os
import socket
import struct
import subprocess
import tempfile
import threading
import time

from .input import hidden_kwargs

SERVER_NAME = "scrcpy-server"
REMOTE_JAR = "/data/local/tmp/scrcpy-server.jar"
# scrcpy's generic finger, represented as a signed 64-bit -2.
POINTER_ID = -2
DOWN, UP, MOVE = 0, 1, 2
FULL_PRESSURE = 0xFFFF
TOUCH_MESSAGE = struct.Struct(">BBqIIHHHII")
KEY_MESSAGE = struct.Struct(">BBIII")


class ScrcpyControlError(RuntimeError):
    """The control server could not start or the socket closed."""


def server_jar_for(scrcpy: str) -> str:
    """The `scrcpy-server` file shipped beside the scrcpy executable."""
    return os.path.join(os.path.dirname(os.path.abspath(scrcpy)), SERVER_NAME)


def scrcpy_version(scrcpy: str) -> str | None:
    """Read the client version; the server refuses a mismatched version."""
    try:
        done = subprocess.run([scrcpy, "--version"], capture_output=True,
                              text=True, timeout=8, errors="replace",
                              **hidden_kwargs())
    except (OSError, subprocess.SubprocessError):
        return None
    first = (done.stdout or "").splitlines()[0] if done.stdout else ""
    parts = first.split()
    return parts[1] if len(parts) >= 2 else None


def touch_message(action: int, x: int, y: int, width: int, height: int,
                  pressure: int) -> bytes:
    """One 32-byte control message for a finger position."""
    return TOUCH_MESSAGE.pack(2, action, POINTER_ID, int(x), int(y),
                              int(width), int(height), pressure, 0, 0)


def key_message(action: int, keycode: int) -> bytes:
    """One 14-byte key message; action is 0 down or 1 up."""
    return KEY_MESSAGE.pack(0, action, int(keycode), 0, 0)


class ScrcpyControl:
    """A standalone scrcpy control server and its touch socket.

    `start()` can be called more than once; a dead socket is reopened. The
    caller can treat a failed start as a reason to use the adb fallback.
    """

    HANDSHAKE_TIMEOUT = 8.0
    TAP_MS = 50

    def __init__(self, adb: str, serial: str | None, scrcpy: str,
                 width: int, height: int, *, rotation: int = 0,
                 server_version: str | None = None,
                 display_id: int = 0, port: int | None = None,
                 runner=subprocess.run, popen=subprocess.Popen,
                 connector=socket.create_connection, sleep=time.sleep):
        self.adb = adb
        self.serial = serial
        self.scrcpy = scrcpy
        self.width = int(width)
        self.height = int(height)
        # MuMu reports a portrait natural display while the game frame is
        # landscape.  scrcpy's touch message is in the natural display, so a
        # frame point must take the same quarter turn the capture did.  The
        # old code sent landscape pixels as portrait pixels: PLAY landed on
        # the system Back area and opened "Exit Brawl Stars?".
        self.rotation = int(rotation or 0) % 4
        if self.rotation in (1, 3):
            self.touch_width, self.touch_height = self.height, self.width
        else:
            self.touch_width, self.touch_height = self.width, self.height
        # BlueStacks on this host reports rotation 0 but injects touch with
        # the Y axis mirrored. The operator can opt in; every other emulator
        # keeps the normal top-left origin.
        self.flip_y = str(os.environ.get("VANTA_INPUT_FLIP_Y", "")).lower() in (
            "1", "true", "yes", "on")
        self.display_id = int(display_id)
        self.server_version = server_version
        self.port = int(port or self._free_port())
        self._runner = runner
        self._popen = popen
        self._connect = connector
        self._sleep = sleep
        self._sock = None
        self._proc = None
        self._log = None
        self._reader = None
        self.last_error: str | None = None
        self.sent = 0

    # ---------- lifecycle ----------
    @property
    def alive(self) -> bool:
        return self._sock is not None and self._proc is not None \
            and self._proc.poll() is None

    def start(self):
        """Push and start the server, then complete its handshake."""
        self.close()
        jar = server_jar_for(self.scrcpy)
        if not os.path.isfile(jar):
            raise ScrcpyControlError("scrcpy-server not found beside scrcpy")
        version = self.server_version or scrcpy_version(self.scrcpy)
        if not version:
            raise ScrcpyControlError("cannot read the scrcpy version")
        self.server_version = version
        self._adb("push", jar, REMOTE_JAR)
        # A stale forward from a crashed run would point at a dead socket.
        self._adb_quiet("forward", "--remove", "tcp:%d" % self.port)
        self._adb("forward", "tcp:%d" % self.port,
                  "localabstract:scrcpy_%08x" % self._scid())
        command = (
            "CLASSPATH=%s app_process / com.genymobile.scrcpy.Server %s "
            "scid=%08x tunnel_forward=true video=false audio=false "
            "control=true cleanup=false send_device_meta=true "
            "send_dummy_byte=true display_id=%d log_level=warn"
            % (REMOTE_JAR, version, self._scid(), self.display_id)
        )
        self._log = tempfile.TemporaryFile()
        try:
            self._proc = self._popen(
                self._args("shell", command), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=self._log,
                **hidden_kwargs())
        except (OSError, ValueError) as error:
            self._cleanup_log()
            raise ScrcpyControlError("cannot start scrcpy server: %s" % error) from error
        try:
            self._open_control()
        except (OSError, ScrcpyControlError) as error:
            detail = self._tail()
            self.last_error = str(error) + ((": " + detail) if detail else "")
            self._stop()
            raise ScrcpyControlError(self.last_error) from error
        self._reader = threading.Thread(target=self._drain, name="scrcpy-control",
                                        daemon=True)
        self._reader.start()
        self.last_error = None
        return self

    def _scid(self) -> int:
        # Stable for this object, so forward and server name always match.
        if not hasattr(self, "_scid_value"):
            self._scid_value = (os.getpid() ^ int(time.time() * 1000)) & 0x7FFFFFFF
        return self._scid_value

    @staticmethod
    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]

    def _args(self, *args) -> list[str]:
        cmd = [self.adb]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd + list(args)

    def _adb(self, *args) -> None:
        done = self._runner(self._args(*args), capture_output=True, text=True,
                            timeout=20, errors="replace", **hidden_kwargs())
        if done.returncode != 0:
            raise ScrcpyControlError("adb %s failed: %s" %
                                     (" ".join(args), (done.stderr or done.stdout or "").strip()))

    def _adb_quiet(self, *args) -> None:
        try:
            self._runner(self._args(*args), capture_output=True, text=True,
                         timeout=8, errors="replace", **hidden_kwargs())
        except (OSError, subprocess.SubprocessError):
            pass

    def _open_control(self) -> None:
        """Connect and handshake, retrying the early adb-forward accept.

        `adb forward` accepts a TCP connection before the device-side server
        has created its LocalServerSocket. That first connection is closed
        with no bytes; it is not a failed server. Retry until the real
        handshake arrives.
        """
        deadline = time.monotonic() + self.HANDSHAKE_TIMEOUT
        last = "no connection"
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise ScrcpyControlError("scrcpy server exited: %s" % self._tail())
            try:
                self._sock = self._connect(("127.0.0.1", self.port),
                                           timeout=0.5)
                self._handshake()
                return
            except (OSError, ScrcpyControlError) as error:
                last = str(error)
                sock, self._sock = self._sock, None
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                self._sleep(0.2)
        raise ScrcpyControlError("control socket did not open: %s" % last)

    def _handshake(self) -> None:
        dummy = self._read_exact(1)
        if dummy != b"\x00":
            raise ScrcpyControlError("unexpected scrcpy handshake")
        self._read_exact(64)

    def _read_exact(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            chunk = self._sock.recv(size - len(data))
            if not chunk:
                raise ScrcpyControlError("scrcpy closed during handshake")
            data += chunk
        return data

    def _drain(self) -> None:
        """Discard device messages so the control socket never fills up."""
        try:
            while True:
                if not self._sock.recv(4096):
                    return
        except OSError:
            return

    def close(self) -> None:
        self._stop()
        self._adb_quiet("forward", "--remove", "tcp:%d" % self.port)

    def _stop(self) -> None:
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass
        self._cleanup_log()

    def _cleanup_log(self) -> None:
        log, self._log = self._log, None
        if log is not None:
            try:
                log.close()
            except OSError:
                pass

    def _tail(self) -> str:
        log = self._log
        if log is None:
            return "no server log"
        try:
            log.flush()
            log.seek(0)
            return log.read()[-800:].decode("utf-8", "replace").strip()
        except OSError:
            return "server log unavailable"

    # ---------- gestures ----------
    def _send(self, data: bytes) -> None:
        if self._sock is None or self._proc is None or self._proc.poll() is not None:
            raise ScrcpyControlError("control socket is down")
        try:
            self._sock.sendall(data)
            self.sent += 1
        except OSError as error:
            self.last_error = "control write failed: %s" % error
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
            raise ScrcpyControlError(self.last_error) from error

    def _point(self, x, y):
        if self.flip_y:
            y = self.height - y
        if self.rotation == 1:
            return y, self.width - x
        if self.rotation == 2:
            return self.width - x, self.height - y
        if self.rotation == 3:
            return self.height - y, x
        return x, y

    def down(self, x, y) -> None:
        x, y = self._point(x, y)
        self._send(touch_message(DOWN, x, y, self.touch_width,
                                 self.touch_height, FULL_PRESSURE))

    def up(self, x, y) -> None:
        x, y = self._point(x, y)
        self._send(touch_message(UP, x, y, self.touch_width,
                                 self.touch_height, 0))

    def move_to(self, x, y) -> None:
        x, y = self._point(x, y)
        self._send(touch_message(MOVE, x, y, self.touch_width,
                                 self.touch_height, FULL_PRESSURE))

    def tap(self, x, y) -> None:
        self.down(x, y)
        self._sleep(self.TAP_MS / 1000.0)
        self.up(x, y)

    def swipe(self, x1, y1, x2, y2, ms: int = 60) -> None:
        self.down(x1, y1)
        steps = max(1, min(8, int(ms) // 12 or 1))
        for step in range(1, steps + 1):
            fraction = step / steps
            self.move_to(x1 + (x2 - x1) * fraction,
                         y1 + (y2 - y1) * fraction)
            self._sleep(max(0.004, ms / 1000.0 / steps))
        self.up(x2, y2)

    def hold(self, x, y, ms: int = 1200) -> None:
        self.down(x, y)
        self._sleep(ms / 1000.0)
        self.up(x, y)

    def keyevent(self, code: int) -> None:
        self._send(key_message(0, code))
        self._sleep(0.02)
        self._send(key_message(1, code))
