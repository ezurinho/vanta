import os
import sys
import tempfile
import time
import unittest

from brawl_wraith.input import AdbChannel, AdbDevice, LatencyStats

# Stands in for `adb shell`: reads command lines, records them, answers each
# with the echo token after a known delay. No device and no game involved.
FAKE_SHELL = r'''
import sys, time
delay = float(sys.argv[1])
log = sys.argv[2]
for line in sys.stdin:
    token = line.rsplit("echo", 1)[-1].strip()
    command = line.split("; echo")[0].strip()
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(command + "\n")
    time.sleep(delay)
    print(token, flush=True)
'''


class Channel:
    """A fake shell process plus the file it records commands into."""

    def __init__(self, delay=0.005):
        self.dir = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.dir.name, "commands.txt")
        self.delay = delay
        argv = [sys.executable, "-u", "-c", FAKE_SHELL, str(delay), self.log]
        self.channel = AdbChannel(argv).start()

    def written(self):
        try:
            with open(self.log, encoding="utf-8") as fh:
                return [line.strip() for line in fh if line.strip()]
        except FileNotFoundError:
            return []

    def close(self):
        self.channel.close()
        self.dir.cleanup()


class ChannelTest(unittest.TestCase):
    def harness(self, delay=0.005):
        fake = Channel(delay)
        self.addCleanup(fake.close)
        return fake

    def test_one_shell_serves_every_command(self):
        fake = self.harness()
        ch = fake.channel
        pid = ch._proc.pid
        for i in range(5):
            ch.run("input tap %d 10" % (100 + i))
        self.assertTrue(ch.drain())
        self.assertEqual(ch._proc.pid, pid, "a new adb process per command is the bug")
        self.assertEqual(fake.written()[-5:],
                         ["input tap %d 10" % (100 + i) for i in range(5)])

    def test_move_never_waits_for_the_device(self):
        # Four seconds of frames issued in one burst: the loop must not block.
        fake = self.harness(delay=0.050)
        started = time.perf_counter()
        for i in range(240):
            fake.channel.move("input swipe 250 600 %d 600 45" % (250 + i % 40))
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 0.10, "the frame loop must never wait on ADB")

    def test_stale_moves_are_replaced_not_queued(self):
        # A 30 ms device cannot take 60 fps: only the newest direction matters.
        fake = self.harness(delay=0.030)
        ch = fake.channel
        for i in range(12):
            ch.move("input swipe 250 600 %d 600 45" % (250 + i))
        self.assertTrue(ch.drain())
        written = fake.written()
        self.assertLessEqual(len(written), 4, "stale directions were not coalesced")
        self.assertEqual(written[-1], "input swipe 250 600 261 600 45")
        self.assertGreaterEqual(ch.stats.dropped, 8)

    def test_taps_keep_order(self):
        fake = self.harness()
        ch = fake.channel
        taps = ["input tap %d 300" % x for x in (900, 950, 1000, 1050, 1100)]
        for tap in taps:
            ch.run(tap)
        self.assertTrue(ch.drain())
        self.assertEqual(fake.written()[-5:], taps)
        self.assertEqual(ch.stats.dropped, 0)

    def test_latency_is_measured_end_to_end(self):
        fake = self.harness(delay=0.020)
        ch = fake.channel
        ch.run("input tap 1000 300")
        self.assertTrue(ch.drain())
        stats = ch.stats.summary()
        self.assertEqual(stats["sent"], 1)
        self.assertGreaterEqual(stats["device_p50_ms"], 16.0)
        self.assertLess(stats["device_p50_ms"], 2000.0)
        self.assertIn("end-to-end", ch.stats.report())

    def test_device_uses_the_channel(self):
        fake = self.harness()
        device = AdbDevice(channel=fake.channel)
        device.move((250, 600), (75.0, 0.0))   # full joystick throw
        self.assertTrue(fake.channel.drain())
        self.assertEqual(fake.written()[-1], "input swipe 250 600 350 600 45")
        self.assertIn("end-to-end", device.report())


class StatsTest(unittest.TestCase):
    def test_empty_report_is_honest(self):
        self.assertEqual(LatencyStats().report(), "input: no commands sent")

    def test_percentiles(self):
        stats = LatencyStats()
        for value in (0.001, 0.002, 0.003, 0.004, 0.005):
            stats.add(0.0, value)
        summary = stats.summary()
        self.assertAlmostEqual(summary["device_p50_ms"], 3.0, delta=0.2)
        self.assertAlmostEqual(summary["device_p95_ms"], 5.0, delta=0.2)
        self.assertAlmostEqual(summary["end_to_end_p50_ms"], 3.0, delta=0.2)


if __name__ == "__main__":
    unittest.main()
