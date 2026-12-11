"""The live child's telemetry: real fps, real actions, one writer."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace

from vanta.core.live import LiveStatus
from vanta.ui.ui_live import TelemetryReader


class FakeState:
    value = "in_match"


class FakeAuto:
    def __init__(self, outcome=None):
        self.state = FakeState()
        self.last_observation = SimpleNamespace(
            signals={"outcome": outcome} if outcome else {})


class FakePolicy:
    def __init__(self):
        self.kinds = {}


class FakeAPI:
    mode = SimpleNamespace(objective="ball")
    objective_point = (0.5, 0.5)
    objective_urgency = 0.8


class FakeReporter:
    def __init__(self):
        self.calls = []

    def record_decision(self, direction, now, **fields):
        self.calls.append((direction, now, fields))


class FakeBot:
    def __init__(self):
        self.device = FakePolicy()
        self.api = FakeAPI()
        self.dodge_report = FakeReporter()


class FakeRun:
    def __init__(self, frames=90, outcome=None):
        self.frames = frames
        self.full_auto = FakeAuto(outcome)
        self.bot = FakeBot()


def lines(path):
    with open(path, "r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


class StatusWriterTest(unittest.TestCase):
    def test_fps_is_a_frame_delta_and_the_clock_is_match_time(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            status = LiveStatus(path)
            run = FakeRun(frames=90)
            status._started = time.monotonic() - 3.0
            status._last_status = 0.0
            status.sample(run)
            first = [row for row in lines(path) if row["event"] == "status"][-1]
            self.assertAlmostEqual(first["fps"], 30.0, delta=1.5)
            self.assertEqual(first["objective"], "ball")
            # A second sample one second later, with 60 more frames, is 60.
            run.frames = 150
            status._last_status = 0.0
            status._last_at = time.monotonic() - 1.0
            status._frames = 90
            status._sample_at = time.monotonic() - 2.0
            status.sample(run)
            second = [row for row in lines(path) if row["event"] == "status"][-1]
            self.assertAlmostEqual(second["fps"], 60.0, delta=1.5)
            self.assertAlmostEqual(second["match_s"], 2.0, delta=0.8)
            status.close()

    def test_the_actions_are_the_taps_the_gate_sent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            status = LiveStatus(path)
            run = FakeRun()
            run.bot.device.kinds = {"attack": 2, "super": 1}
            status._last_status = 0.0
            status.sample(run)
            kinds = [row["kind"] for row in lines(path)
                     if row["event"] == "action"]
            self.assertIn("shot", kinds)
            self.assertIn("super", kinds)
            # The tracker's objective is a reading, not a tap: it must not
            # appear in the feed as if the device had received one.
            self.assertNotIn("objective", kinds)
            status.close()

    def test_a_dodge_is_the_reporters_decision(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            status = LiveStatus(path)
            run = FakeRun()
            status.attach(run.bot)
            run.bot.dodge_report.record_decision((1.0, 0.0), time.monotonic())
            self.assertEqual(run.bot.dodge_report.calls[0][0], (1.0, 0.0))
            kinds = [row["kind"] for row in lines(path)
                     if row["event"] == "action"]
            self.assertEqual(kinds, ["dodge"])
            status.close()

    def test_a_finished_match_names_the_real_outcome(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            status = LiveStatus(path)
            run = FakeRun(outcome="victory")
            status.finish(run, "result screen")
            result = [row for row in lines(path)
                      if row["event"] == "result"][-1]
            self.assertEqual(result["outcome"], "victory")
            self.assertEqual(result["reason"], "result screen")

    def test_no_outcome_is_ended_with_the_reason(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            status = LiveStatus(path)
            status.finish(FakeRun(), "time")
            result = [row for row in lines(path)
                      if row["event"] == "result"][-1]
            self.assertEqual(result["outcome"], "ended")
            self.assertEqual(result["reason"], "time")


class ReaderTest(unittest.TestCase):
    def test_it_reads_status_actions_and_the_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"event": "status", "fps": 29.4,
                                         "match_s": 12.0, "state": "in_match",
                                         "objective": "ball"}) + "\n")
                handle.write(json.dumps({"event": "action", "kind": "shot"}) + "\n")
                handle.write(json.dumps({"event": "action", "kind": "dodge"}) + "\n")
                handle.write(json.dumps({"event": "result", "outcome": "victory",
                                         "reason": "result screen"}) + "\n")
            reader = TelemetryReader(path)
            reader.poll()
            snap = reader.snapshot()
            self.assertEqual(snap["fps"], 29.4)
            self.assertEqual(snap["match_s"], 12.0)
            self.assertEqual([a["kind"] for a in snap["actions"]],
                             ["shot", "dodge"])
            self.assertEqual(snap["outcome"], "victory")
            self.assertEqual(snap["reason"], "result screen")

    def test_an_incomplete_last_line_waits_for_its_newline(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            with open(path, "wb") as handle:
                handle.write(b'{"event":"action","kind":"shot"')
            reader = TelemetryReader(path)
            reader.poll()
            self.assertEqual(reader.snapshot()["actions"], [])
            with open(path, "ab") as handle:
                handle.write(b"}\n")
            reader.poll()
            self.assertEqual([a["kind"] for a in reader.snapshot()["actions"]],
                             ["shot"])

    def test_a_truncated_file_is_read_from_the_start_again(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "status.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"event": "status", "fps": 10.0}) + "\n")
                handle.write(json.dumps({"event": "action", "kind": "shot"}) + "\n")
            reader = TelemetryReader(path)
            reader.poll()
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"event": "status", "fps": 20.0}) + "\n")
            reader.poll()
            self.assertEqual(reader.snapshot()["fps"], 20.0)


if __name__ == "__main__":
    unittest.main()
