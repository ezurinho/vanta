import os
import struct
import tempfile
import unittest
from unittest import mock

from vanta.core.input import AdbDevice
from vanta.core.scrcpy_control import ScrcpyControl, ScrcpyControlError, key_message, touch_message


class FakeSock:
    def __init__(self, handshake=b"\x00" + b"MuMu" + b"\x00" * 60):
        self.handshake = handshake
        self.out = b""
        self.closed = False
        self.reads = 0

    def recv(self, size):
        if not self.handshake:
            return b""
        chunk, self.handshake = self.handshake[:size], self.handshake[size:]
        return chunk

    def sendall(self, data):
        self.out += data

    def close(self):
        self.closed = True


class FakeProc:
    def __init__(self):
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


class FakeDone:
    returncode = 0
    stdout = ""
    stderr = ""


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        return FakeDone()


class FakeChannel:
    alive = True
    error = None

    def __init__(self):
        self.commands = []

    def run(self, command):
        self.commands.append(command)


class ControlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        open(os.path.join(self.tmp.name, "scrcpy-server"), "wb").close()
        self.sock = FakeSock()
        self.proc = FakeProc()
        self.runner = FakeRunner()

    def control(self):
        return ScrcpyControl(
            "adb", "127.0.0.1:16384",
            os.path.join(self.tmp.name, "scrcpy.exe"), 1920, 1080,
            server_version="5.0.1", port=27184,
            runner=self.runner, popen=lambda *a, **k: self.proc,
            connector=lambda *a, **k: self.sock, sleep=lambda s: None,
        )

    def test_touch_message_matches_scrcpy_wire_layout(self):
        data = touch_message(0, 100, 200, 1080, 1920, 0xFFFF)
        self.assertEqual(len(data), 32)
        self.assertEqual(data[0], 2)
        self.assertEqual(data[1], 0)
        self.assertEqual(struct.unpack(">q", data[2:10])[0], -2)
        self.assertEqual(data[10:14], struct.pack(">I", 100))
        self.assertEqual(data[14:18], struct.pack(">I", 200))
        self.assertEqual(data[18:22], struct.pack(">HH", 1080, 1920))
        self.assertEqual(data[22:24], b"\xff\xff")
        self.assertEqual(data[24:32], b"\x00" * 8)

    def test_key_message_is_press_then_release(self):
        down = key_message(0, 4)
        up = key_message(1, 4)
        self.assertEqual(len(down), 14)
        self.assertEqual(down[0], 0)
        self.assertEqual(struct.unpack(">I", down[2:6])[0], 4)
        self.assertEqual(up[1], 1)

    def test_start_pushes_server_and_taps_the_control_socket(self):
        control = self.control().start()
        try:
            self.assertTrue(control.alive)
            control.tap(500, 600)
            self.assertEqual(control.sent, 2)
            self.assertEqual(len(self.sock.out), 64)
            self.assertEqual(self.sock.out[0], 2)
            self.assertEqual(self.sock.out[1], 0)
            self.assertEqual(self.sock.out[32], 2)
            self.assertEqual(self.sock.out[33], 1)
        finally:
            control.close()
        calls = [" ".join(argv) for argv in self.runner.calls]
        self.assertTrue(any("push" in call and "scrcpy-server" in call
                            for call in calls))
        self.assertTrue(any("forward" in call and "localabstract" in call
                            for call in calls))

    def test_a_bad_handshake_is_an_error(self):
        self.sock.handshake = b"\x01" + b"\x00" * 64
        with self.assertRaises(ScrcpyControlError):
            self.control().start()

    def test_adb_device_uses_control_then_falls_back(self):
        fake = mock.Mock()
        fake.alive = True
        fake.tap.return_value = None
        channel = FakeChannel()
        device = AdbDevice(channel=channel, control=fake)
        device.tap(10, 20)
        fake.tap.assert_called_once_with(10, 20)
        self.assertEqual(channel.commands, [])

        fake.alive = False
        device.tap(30, 40)
        self.assertEqual(channel.commands, ["input touchscreen tap 30 40"])


if __name__ == "__main__":
    unittest.main()
