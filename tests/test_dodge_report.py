"""Dodge events, failure reasons and the offline replay report."""
import json
import os
import tempfile
import unittest

from vanta.core.dodge import dodge_from_config
from vanta.core.dodge_replay import read_trace, run_trace
from vanta.core.dodge_report import DodgeReporter, load_report
from vanta.core.geometry import Rect
from vanta.core.hud import Hud
from vanta.core.humanize import ReactionBuffer
from vanta.core.loop import Bot
from vanta.core.projectiles import DodgeConfig
from vanta.core.sandbox import Playstyle
from vanta.core.vision import PLAYER, PROJECTILE, Detection


def shot(track_id, x, y, vx, vy, radius=0.01):
    return {"id": track_id, "x": x, "y": y, "vx": vx, "vy": vy,
            "radius": radius}


class DodgeReportTest(unittest.TestCase):
    def setUp(self):
        self.config = DodgeConfig()
        self.reporter = DodgeReporter(self.config)
        self.reporter.begin_frame(0.0, 0)

    def test_one_threat_that_is_executed_is_a_success(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_hp(1.0, 0.0)
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [threat], config=self.config)
        self.assertIsNotNone(direction)
        self.reporter.record_decision(direction, 0.0)
        self.reporter.observe_movement(direction, 0.0)
        self.reporter.finish(1.0)

        summary = self.reporter.summary()
        self.assertEqual(summary["threats"], 1)
        self.assertEqual(summary["attempted"], 1)
        self.assertEqual(summary["successful"], 1)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["success_rate"], 1.0)
        event = self.reporter.events[0]
        self.assertEqual(event.source_frame, 0)
        self.assertEqual(event.outcome, "dodged")
        self.assertTrue(event.executed)
        self.assertFalse(event.damage_taken)

    def test_two_shells_at_once_are_two_events_and_one_decision(self):
        threats = [shot(1, 0.1, 0.5, 1.0, 0.0),
                   shot(2, 0.9, 0.5, -1.0, 0.0)]
        self.reporter.observe_hp(1.0, 0.0)
        self.reporter.observe_threats(threats, 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), threats, config=self.config)
        self.assertIsNotNone(direction)
        self.reporter.record_decision(direction, 0.0)
        self.reporter.observe_movement(direction, 0.0)
        self.reporter.finish(1.0)

        summary = self.reporter.summary()
        self.assertEqual(summary["threats"], 2)
        self.assertEqual(summary["attempted"], 2)
        self.assertEqual(summary["successful"], 2)
        self.assertEqual([event.threat_id for event in self.reporter.events],
                         [1, 2])
        self.assertTrue(all(event.direction == direction
                            for event in self.reporter.events))

    def test_cooldown_records_the_next_threat_without_attempting_it(self):
        config = DodgeConfig(cooldown_ms=500.0)
        reporter = DodgeReporter(config)
        reporter.begin_frame(0.0, 0)
        reporter.observe_hp(1.0, 0.0)
        first = shot(1, 0.1, 0.5, 1.0, 0.0)
        reporter.observe_threats([first], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [first], config=config)
        reporter.record_decision(direction, 0.0)
        reporter.observe_movement(direction, 0.0)

        reporter.begin_frame(0.1, 1)
        second = shot(2, 0.2, 0.5, 1.0, 0.0)
        reporter.observe_threats([second], 0.1, (0.5, 0.5))
        self.assertTrue(reporter.cooling_down(0.1))
        reporter.record_decision(None, 0.1, suppressed=True)
        reporter.finish(2.0)

        summary = reporter.summary()
        self.assertEqual(summary["threats"], 2)
        self.assertEqual(summary["attempted"], 1)
        self.assertEqual(summary["ignored_by_cooldown"], 1)
        self.assertEqual(summary["unresolved"], 1)
        self.assertEqual(reporter.events[1].outcome, "ignored")
        self.assertIsNone(reporter.events[1].failure)

    def test_reasking_about_the_same_threat_does_not_extend_the_cooldown(self):
        config = DodgeConfig(cooldown_ms=500.0)
        reporter = DodgeReporter(config)
        reporter.begin_frame(0.0, 0)
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [threat], config=config)
        reporter.record_decision(direction, 0.0)
        reporter.begin_frame(0.1, 1)
        reporter.record_decision(direction, 0.1)
        self.assertAlmostEqual(reporter.cooldown_until, 0.5, places=6)

    def test_a_late_decision_is_failed_even_when_no_damage_landed(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_hp(1.0, 0.0)
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [threat], config=self.config)
        self.reporter.record_decision(direction, 0.5)
        self.reporter.observe_movement(direction, 0.5)
        self.reporter.finish(1.0)

        event = self.reporter.events[0]
        self.assertEqual(event.decision_ms, 500.0)
        self.assertEqual(event.failure, "late_decision")
        self.assertEqual(event.outcome, "no_dodge")
        self.assertFalse(event.damage_taken)
        self.assertEqual(self.reporter.summary()["successful"], 0)

    def test_a_blocked_direction_has_its_own_reason(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config(
            (0.5, 0.5), [threat], walls=[(0.4, 0.4, 0.6, 0.6)],
            config=self.config)
        self.assertEqual(direction, (0.0, 0.0))
        self.reporter.record_decision(direction, 0.0)
        self.reporter.observe_movement((0.0, 0.0), 0.0)
        self.reporter.finish(1.0)
        self.assertEqual(self.reporter.events[0].failure, "blocked_direction")

    def test_a_decision_the_joystick_did_not_carry_is_a_conflict(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [threat], config=self.config)
        self.reporter.record_decision(direction, 0.0)
        self.reporter.observe_movement((1.0, 0.0), 0.0)
        self.reporter.finish(1.0)
        self.assertEqual(self.reporter.events[0].failure, "movement_conflict")

    def test_an_aligned_command_after_impact_is_not_executed(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_hp(1.0, 0.0)
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [threat], config=self.config)
        self.reporter.record_decision(direction, 0.0)
        # The shell's closest approach is now ~400 ms; an aligned command
        # at 800 ms did not avoid this shell and must not become a success.
        self.reporter.observe_movement(direction, 0.8)
        self.reporter.finish(1.0)
        event = self.reporter.events[0]
        self.assertFalse(event.executed)
        self.assertEqual(event.failure, "movement_conflict")
        self.assertEqual(self.reporter.summary()["successful"], 0)

    def test_a_threat_the_playstyle_never_answered_is_no_decision(self):
        self.reporter.observe_threats(
            [shot(1, 0.1, 0.5, 1.0, 0.0)], 0.0, (0.5, 0.5))
        self.reporter.finish(1.0)
        summary = self.reporter.summary()
        self.assertEqual(summary["attempted"], 0)
        self.assertEqual(summary["failure_reasons"]["no_decision"], 1)
        self.assertEqual(summary["unresolved"], 1)

    def test_missing_hp_does_not_turn_an_attempt_into_a_success(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [threat], config=self.config)
        self.reporter.record_decision(direction, 0.0)
        self.reporter.observe_movement(direction, 0.0)
        self.reporter.finish(1.0)
        summary = self.reporter.summary()
        self.assertEqual(summary["attempted"], 1)
        self.assertEqual(summary["successful"], 0)
        self.assertEqual(summary["unconfirmed"], 1)
        self.assertIsNone(summary["success_rate"])
        self.assertIsNone(self.reporter.events[0].damage_taken)

    def test_wall_clock_latency_is_used_when_the_caller_supplies_it(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_threats(
            [threat], 0.0, (0.5, 0.5), wall_now=100.000)
        direction = dodge_from_config((0.5, 0.5), [threat], config=self.config)
        self.reporter.record_decision(direction, 0.0, wall_now=100.012)
        self.reporter.finish(1.0)
        self.assertAlmostEqual(self.reporter.events[0].decision_ms, 12.0, places=6)

    def test_impact_adds_the_prediction_horizon_back_to_detection_time(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        threat["t_ms"] = 180.0
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        event = self.reporter.events[0]
        self.assertAlmostEqual(event.predicted_impact_ms, 400.0, places=6)
        self.assertAlmostEqual(event.impact_ms, 580.0, places=6)

    def test_a_damage_drop_marks_the_earliest_threat_as_a_hit(self):
        threats = [shot(1, 0.1, 0.5, 1.0, 0.0),
                   shot(2, 0.9, 0.5, -1.0, 0.0)]
        self.reporter.observe_hp(1.0, 0.0)
        self.reporter.observe_threats(threats, 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), threats, config=self.config)
        self.reporter.record_decision(direction, 0.0)
        self.reporter.observe_movement(direction, 0.0)
        self.reporter.begin_frame(0.1, 1)
        self.assertTrue(self.reporter.observe_hp(0.9, 0.1))
        self.reporter.finish(1.0)

        summary = self.reporter.summary()
        self.assertEqual(summary["damage_events"], 1)
        self.assertEqual(summary["failure_reasons"]["impact"], 1)
        self.assertTrue(self.reporter.events[0].damage_taken)
        self.assertFalse(self.reporter.events[1].damage_taken)

    def test_damage_with_no_tracked_threat_is_threat_missed(self):
        self.reporter.observe_hp(1.0, 0.0)
        self.reporter.begin_frame(0.1, 1)
        self.reporter.observe_hp(0.8, 0.1)
        self.reporter.finish(1.0)

        summary = self.reporter.summary()
        self.assertEqual(summary["threats"], 1)
        self.assertEqual(summary["detected_threats"], 0)
        self.assertEqual(summary["failure_reasons"]["threat_missed"], 1)
        self.assertEqual(self.reporter.events[0].source_frame, 1)

    def test_a_missing_hp_read_makes_the_event_unconfirmed(self):
        threat = shot(1, 0.1, 0.5, 1.0, 0.0)
        self.reporter.observe_hp(1.0, 0.0)
        self.reporter.observe_threats([threat], 0.0, (0.5, 0.5))
        direction = dodge_from_config((0.5, 0.5), [threat], config=self.config)
        self.reporter.record_decision(direction, 0.0)
        self.reporter.observe_movement(direction, 0.0)
        self.reporter.observe_hp(None, 0.1)
        self.reporter.finish(1.0)
        self.assertIsNone(self.reporter.events[0].damage_taken)
        self.assertEqual(self.reporter.summary()["unconfirmed"], 1)

    def test_the_report_round_trips_through_json(self):
        self.reporter.observe_threats(
            [shot(7, 0.1, 0.5, 1.0, 0.0)], 0.0, (0.5, 0.5))
        self.reporter.finish(1.0)
        handle = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        handle.close()
        try:
            target = self.reporter.write(handle.name)
            loaded = load_report(target)
        finally:
            os.unlink(handle.name)
        self.assertEqual(loaded["schema"], "vanta.dodge-report")
        self.assertEqual(loaded["summary"]["threats"], 1)
        self.assertEqual(loaded["events"][0]["threat_id"], 7)
        self.assertIn("failures", self.reporter.summary_text())

    def test_a_plain_json_object_is_rejected_as_a_report(self):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        try:
            json.dump({"version": 1, "summary": {}}, handle)
            handle.close()
            with self.assertRaises(ValueError):
                load_report(handle.name)
        finally:
            os.unlink(handle.name)


class DodgeReplayTest(unittest.TestCase):
    def test_jsonl_frames_are_accepted(self):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".jsonl", delete=False, encoding="utf-8")
        try:
            handle.write('{"t_ms": 0, "player": [0.5, 0.5], "shots": []}\n')
            handle.write('{"t_ms": 33, "player": [0.5, 0.5], "shots": []}\n')
            handle.close()
            trace = read_trace(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(len(trace["frames"]), 2)

    def test_an_image_path_is_rejected_with_the_route_to_use(self):
        handle = tempfile.NamedTemporaryFile(suffix=".webp", delete=False)
        handle.close()
        try:
            with self.assertRaisesRegex(ValueError, "--replay"):
                read_trace(handle.name)
        finally:
            os.unlink(handle.name)

    def test_a_trace_runs_tracker_decision_and_summary(self):
        frames = []
        for index in range(20):
            frames.append({
                "t_ms": index * 1000.0 / 30.0,
                "player": [0.5, 0.5],
                "hp": 1.0,
                "shots": [[0.1 + index * 0.033, 0.5]],
            })
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        try:
            json.dump({"fps": 30.0, "frames": frames}, handle)
            handle.close()
            lines = []
            report, decisions = run_trace(handle.name, output=lines.append)
        finally:
            os.unlink(handle.name)
        self.assertTrue(any("dodge=" in line for line in lines))
        self.assertTrue(any("success" in line for line in lines))
        self.assertGreaterEqual(len(decisions), 1)
        self.assertEqual(report.summary()["attempted"], 1)
        self.assertEqual(report.summary()["successful"], 1)


class BotDodgeHookTest(unittest.TestCase):
    class Source:
        def grab(self):
            return None

    class Detector:
        def __init__(self):
            self.frame = 0

        def detect(self, frame):
            x = 200 + self.frame * 30
            self.frame += 1
            return [Detection(PLAYER, Rect(600, 500, 680, 580), 0.99),
                    Detection(PROJECTILE, Rect(x, 530, x + 20, 550), 0.9)]

    class HudReader:
        def __init__(self):
            self.frame = 0

        def read(self, frame, player, width, height, enemies=None, stage=None,
                 clock_only=False, **kwargs):
            hp = 1.0 if self.frame == 0 else 0.9
            self.frame += 1
            return Hud(hp=hp, ammo=2.0, super_charge=0.0, time_left=60.0)

    class Device:
        def __init__(self):
            self.moves = []

        def move(self, origin, movement, radius=100.0):
            self.moves.append(movement)

    class FailingDevice(Device):
        def move(self, origin, movement, radius=100.0):
            raise OSError("adb pipe closed")

    def test_the_bot_feeds_the_report_and_attributes_a_hp_drop(self):
        song = Playstyle(path="<test>")
        song.code = compile("movement = dodge_vector() or (0.0, 0.0)",
                           "<test>", "exec")
        bot = Bot(song, self.Source(), self.Detector(), self.Device(),
                  humanize=True, clock=lambda: 0.0, hud_reader=self.HudReader())
        bot.reaction = ReactionBuffer(min_ms=50.0, max_ms=50.0, seed=1)
        bot.tremor = None
        for frame in range(16):
            bot.step(now=frame / 30.0)
        bot.dodge_report.finish()

        summary = bot.dodge_report.summary()
        self.assertEqual(summary["threats"], 1)
        self.assertEqual(summary["attempted"], 1)
        self.assertEqual(summary["damage_events"], 1)
        self.assertEqual(summary["failure_reasons"]["impact"], 1)
        self.assertEqual(bot.dodge_report.events[0].source_frame, 1)
        self.assertTrue(bot.dodge_report.events[0].executed,
                        "the humanizer eventually sent the dodge")
        self.assertTrue(bot.dodge_report.events[0].requested)
        self.assertIsNotNone(bot.dodge_report.events[0].decision_ms)

    def test_a_humanizer_that_replaces_the_dodge_is_not_executed(self):
        song = Playstyle(path="<test>")
        song.code = compile(
            "direction = dodge_vector()\n"
            "movement = direction if direction is not None and frame_received_at < 0.1 else (1.0, 0.0)\n",
            "<test>", "exec")
        bot = Bot(song, self.Source(), self.Detector(), self.Device(),
                  humanize=True, clock=lambda: 0.0)
        bot.reaction = ReactionBuffer(min_ms=200.0, max_ms=200.0, seed=1)
        bot.tremor = None
        for frame in range(16):
            bot.step(now=frame / 30.0)
        bot.dodge_report.finish()

        event = bot.dodge_report.events[0]
        self.assertTrue(event.requested)
        self.assertFalse(event.executed)
        self.assertEqual(event.failure, "movement_conflict")
        self.assertEqual(bot.dodge_report.summary()["executed"], 0)

    def test_a_device_failure_is_not_an_executed_dodge(self):
        song = Playstyle(path="<test>")
        song.code = compile("movement = dodge_vector() or (0.0, 0.0)",
                           "<test>", "exec")
        bot = Bot(song, self.Source(), self.Detector(), self.FailingDevice(),
                  humanize=False, clock=lambda: 0.0,
                  hud_reader=self.HudReader())
        bot.step(now=0.0)
        bot.step(now=1.0 / 30.0)
        bot.dodge_report.finish()
        event = bot.dodge_report.events[0]
        self.assertFalse(event.executed)
        self.assertEqual(event.failure, "movement_conflict")
        self.assertEqual(bot.stats.device_errors, 2)


if __name__ == "__main__":
    unittest.main()
