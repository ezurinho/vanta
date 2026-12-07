"""The match gate: outside a match, the combat readers say no_match.

The fixture is the real MuMu launcher frame saved by the calibration pass
(`docs/calibration/real/mumu-home-1920x1080.webp`). On that frame the old
readers reported a `brawler_select` screen, ~100 walls and an ammo fraction
from wallpaper pixels. The gate is what keeps every one of those numbers out
of a report and out of a decision.
"""
import contextlib
import io
import os
import unittest
from unittest import mock

from vanta.core.fullauto import Screen, ScreenVision
from vanta.core.gate import (
    BELOW_THRESHOLD,
    HELD,
    NO_MATCH,
    NO_RING,
    OK,
    UNREADABLE,
    Reading,
    is_match,
)
from vanta.core.geometry import Rect
from vanta.core.hud import Frame, HudLayout, HudReader, Zone, read_super, super_reading
from vanta.core.live import ImageSource, _frame_report
from vanta.core.scene import SceneDetector
from vanta.core.screenvision import BarDetector, pick_player
from vanta.core.stage import Stage
from vanta.core.vision import BALL, BUSH, PROJECTILE, WALL, Detection

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LAUNCHER = os.path.join(ROOT, "docs", "calibration", "real",
                        "mumu-home-1920x1080.webp")
MATCH = os.path.join(ROOT, "docs", "calibration",
                     "showdown-duo-damaged-1080p.webp")


def _numpy():
    try:
        import numpy as np
    except ImportError:
        return None
    return np


def load(path):
    if not os.path.exists(path):
        return None
    try:
        source = ImageSource(path)
    except OSError:
        return None
    try:
        return source.grab()
    finally:
        source.close()


class GateVocabularyTest(unittest.TestCase):
    def test_only_the_match_stage_opens_the_gate(self):
        self.assertTrue(is_match(Stage.MATCH))
        self.assertTrue(is_match("match"))
        self.assertTrue(is_match(True))
        for closed in (Stage.UNKNOWN, Stage.LOBBY, Stage.RESULT, None, False):
            self.assertFalse(is_match(closed), closed)

    def test_a_reading_carries_its_confidence_and_reason(self):
        missing = Reading(None, 0.0, NO_MATCH)
        self.assertFalse(missing.ok)
        self.assertIsNone(missing.value)
        self.assertEqual(missing.reason, NO_MATCH)


class HonestConfidenceTest(unittest.TestCase):
    """A number nobody can read comes back as a reason, not a number."""

    def test_a_button_without_a_ring_says_no_ring_instead_of_zero(self):
        np = _numpy()
        if np is None:
            self.skipTest("needs numpy")
        frame = np.full((200, 200, 3), 40, dtype=np.uint8)
        reading = super_reading(Frame(frame, 200, 200),
                                Zone(0.25, 0.25, 0.5, 0.5))
        self.assertIsNone(reading.value)
        self.assertEqual(reading.reason, NO_RING)
        self.assertEqual(reading.confidence, 0.0)
        self.assertIsNone(read_super(Frame(frame, 200, 200),
                                     Zone(0.25, 0.25, 0.5, 0.5)))

    def test_a_held_number_is_reported_as_held_not_fresh(self):
        np = _numpy()
        if np is None:
            self.skipTest("needs numpy")
        import math

        from tests.test_hud import GOLD, frame, rect

        image = frame(200, 200)
        for i in range(18):
            angle = -math.pi / 2 + 2 * math.pi * (i + 0.5) / 24
            x = int(100 + math.cos(angle) * 42)
            y = int(100 + math.sin(angle) * 42)
            rect(image, x - 1, y - 1, x + 2, y + 2, GOLD)
        zone = Zone(0.25, 0.25, 0.5, 0.5)
        reader = HudReader(HudLayout(super=zone), hold=2)
        first = reader.read(image, None, 200, 200, stage=Stage.MATCH)
        self.assertEqual(first.reasons["super_charge"], OK)
        self.assertEqual(first.confidence["super_charge"], 1.0)
        blank = np.full((200, 200, 3), 40, dtype=np.uint8)
        held = reader.read(blank, None, 200, 200, stage=Stage.MATCH)
        self.assertIn("super_charge", held.reasons)
        self.assertEqual(held.reasons["super_charge"], HELD)
        self.assertGreater(held.confidence["super_charge"], 0.0)
        self.assertLess(held.confidence["super_charge"], 1.0,
                        "a held number is never a fresh one")
        self.assertIsNotNone(held.super_charge, "a hold keeps the last good read")


class LauncherFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = load(LAUNCHER)
        if cls.frame is None:
            raise unittest.SkipTest("missing the real launcher capture")

    def test_the_launcher_is_not_a_menu_screen(self):
        observation = ScreenVision().read(self.frame)
        self.assertNotEqual(observation.screen, Screen.BRAWLER_SELECT)
        self.assertNotEqual(observation.screen, Screen.RESULT)
        self.assertEqual(observation.screen, Screen.UNKNOWN,
                         observation.signals)
        self.assertEqual(observation.reason, BELOW_THRESHOLD)
        self.assertEqual(observation.confidence, 0.0,
                         "a frame without evidence cannot be 100% anything")
        self.assertLess(observation.signals["bottom_run"], 0.05,
                        "the dock is icons, not one button")

    def test_the_launcher_has_no_player_bar(self):
        detector = BarDetector()
        detector.detect(self.frame)
        self.assertIsNone(pick_player(detector.bars, self.frame.shape[1],
                                      self.frame.shape[0]))

    def test_the_launcher_has_no_map(self):
        height, width = self.frame.shape[:2]
        detector = SceneDetector(width, height)
        detections = detector.detect(self.frame)
        self.assertIsNone(detector.scene, "a menu is not a map")
        self.assertEqual(detector.scene_reason, NO_MATCH)
        self.assertFalse([det for det in detections if det.cls in ("wall", "bush")])

    def test_the_launcher_hud_reads_nothing_at_all(self):
        height, width = self.frame.shape[:2]
        reader = HudReader()
        with mock.patch("vanta.core.hud.read_ammo") as ammo, \
                mock.patch("vanta.core.hud.read_super") as super_, \
                mock.patch("vanta.core.hud.read_clock") as clock, \
                mock.patch("vanta.core.hud.read_overhead") as overhead:
            hud = reader.read(self.frame, None, width, height,
                              stage=Stage.LOBBY)
        ammo.assert_not_called()
        super_.assert_not_called()
        clock.assert_not_called()
        overhead.assert_not_called()
        self.assertIsNone(hud.hp)
        self.assertIsNone(hud.ammo)
        self.assertIsNone(hud.super_charge)
        self.assertIsNone(hud.time_left)
        self.assertEqual(hud.enemy_hp, [])
        self.assertEqual(hud.reason, NO_MATCH)
        for field in ("hp", "ammo", "super_charge", "time_left", "enemy_hp"):
            self.assertEqual(hud.reasons[field], NO_MATCH)
            self.assertEqual(hud.confidence[field], 0.0)

    def test_the_launcher_shot_report_says_no_match(self):
        height, width = self.frame.shape[:2]
        detector = SceneDetector(width, height)
        detector.detect(self.frame)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _frame_report(detector, None, self.frame, width, height)
        text = out.getvalue()
        self.assertIn("stage   no_match", text)
        self.assertIn("screen  no_match", text)
        self.assertIn("scene   no_match", text)
        self.assertIn("hud     no_match", text)
        self.assertNotIn("brawler_select", text)
        self.assertNotIn("walls", text)
        self.assertNotIn("ammo", text.replace("ammo, super", ""))


class HudProbeTest(unittest.TestCase):
    """The calibration probe is a reader too: no box, no match, no numbers."""

    def test_a_probe_without_a_player_box_is_silent(self):
        if not os.path.exists(LAUNCHER):
            self.skipTest("missing the real launcher capture")
        from vanta.core.hudprobe import _load, probe

        if _load(LAUNCHER) is None:
            self.skipTest("no image decoder for the capture")
        values = probe(LAUNCHER)
        self.assertEqual(values["reason"], NO_MATCH)
        self.assertIsNone(values["hp"])
        self.assertIsNone(values["ammo"])
        self.assertIsNone(values["super"])
        self.assertIsNone(values["clock"])


class ClosedByDefaultTest(unittest.TestCase):
    """A reader that is not told it is a match reads nothing."""

    def test_no_stage_means_no_numbers(self):
        np = _numpy()
        if np is None:
            self.skipTest("needs numpy")
        frame = np.full((200, 200, 3), 40, dtype=np.uint8)
        hud = HudReader().read(frame, None, 200, 200)
        self.assertEqual(hud.reason, NO_MATCH)
        self.assertIsNone(hud.hp)
        self.assertIsNone(hud.ammo)
        self.assertIsNone(hud.super_charge)
        self.assertIsNone(hud.time_left)
        self.assertEqual(hud.enemy_hp, [])

    def test_the_clock_probe_is_refused_outside_a_match(self):
        np = _numpy()
        if np is None:
            self.skipTest("needs numpy")
        frame = np.full((200, 200, 3), 40, dtype=np.uint8)
        reader = HudReader()
        with mock.patch("vanta.core.hud.read_clock") as clock:
            hud = reader.read(frame, None, 200, 200, clock_only=True)
        clock.assert_not_called()
        self.assertIsNone(hud.time_left)
        self.assertEqual(hud.reason, NO_MATCH)

    def test_a_frame_with_nothing_readable_says_unreadable(self):
        np = _numpy()
        if np is None:
            self.skipTest("needs numpy")
        frame = np.full((200, 200, 3), 40, dtype=np.uint8)
        hud = HudReader().read(frame, None, 200, 200, assume_match=True)
        self.assertEqual(hud.reason, UNREADABLE)
        self.assertEqual(hud.reasons["hp"], UNREADABLE)


class ModelGateTest(unittest.TestCase):
    """The model and the HSV fallback obey the same gate as the rules."""

    class FakeModel:
        def detect(self, frame):
            return [Detection(WALL, Rect(10, 10, 60, 60), 0.9),
                    Detection(BALL, Rect(70, 70, 90, 90), 0.8)]

    @classmethod
    def setUpClass(cls):
        cls.frame = load(LAUNCHER)
        if cls.frame is None:
            raise unittest.SkipTest("missing the real launcher capture")

    def test_a_menu_gets_no_model_walls_either(self):
        from vanta.core.model import CompositeDetector

        height, width = self.frame.shape[:2]
        primary = SceneDetector(width, height)
        combined = CompositeDetector(primary, [self.FakeModel()])
        detections = combined.detect(self.frame)
        self.assertEqual(primary.scene_reason, NO_MATCH)
        self.assertEqual(combined.scene_reason, NO_MATCH)
        self.assertFalse([det for det in detections
                          if det.cls in (WALL, BALL)])

    def test_the_pipeline_does_not_merge_a_menu(self):
        from vanta.core.vision_pipeline import VisionPipeline

        height, width = self.frame.shape[:2]
        base = SceneDetector(width, height)
        pipeline = VisionPipeline(self.FakeModel(), fallback=None, base=base)
        detections = pipeline.detect_pixels(self.frame)
        self.assertEqual(base.scene_reason, NO_MATCH)
        self.assertFalse([det for det in detections
                          if det.cls in (WALL, BALL)])

    def test_the_typed_result_is_gated_too(self):
        from vanta.core.vision_pipeline import VisionPipeline

        height, width = self.frame.shape[:2]
        base = SceneDetector(width, height)
        pipeline = VisionPipeline(self.FakeModel(), fallback=None, base=base)
        result = pipeline.detect(self.frame)
        self.assertEqual(base.scene_reason, NO_MATCH)
        self.assertEqual(result.detections, [],
                         "the typed contract is a combat read too")
        self.assertFalse([det for det in result.base_detections
                          if det.cls in (WALL, BALL)])

    def test_the_live_detector_emits_nothing_on_the_launcher(self):
        from vanta.core.live import build_detector

        try:
            detector = build_detector(1920, 1080, "auto",
                                      on_skip=lambda *a, **k: None)
        except (ImportError, OSError):
            self.skipTest("the live extras are not installed")
        detections = detector.detect(self.frame)
        self.assertFalse([det for det in detections
                          if det.cls in (WALL, BUSH, BALL, PROJECTILE)])


class MatchFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = load(MATCH)
        if cls.frame is None:
            raise unittest.SkipTest("missing the wounded duo capture")
        cls.np = _numpy()

    def test_a_hold_does_not_cross_two_matches(self):
        """A number from match A is not served on match B's first frame.

        The second match starts on an erased frame: without the reset the
        reader would serve match A's ring as held, which is how a super from
        the previous game could arm the next one.
        """
        np = self.np
        if np is None:
            self.skipTest("needs numpy")
        height, width = self.frame.shape[:2]
        detector = BarDetector()
        detector.detect(self.frame)
        player = pick_player(detector.bars, width, height)
        reader = HudReader(hold=4)
        inside = reader.read(self.frame, player.body, width, height,
                             stage=Stage.MATCH)
        self.assertIsNotNone(inside.super_charge)
        blank = np.full((height, width, 3), 40, dtype=np.uint8)
        held = reader.read(blank, player.body, width, height,
                           stage=Stage.MATCH)
        self.assertIn("super", held.stale, "the hold is real inside a match")
        # The menu between two matches resets the holds (the gate path does
        # it on the first non-match read, and the loop on the stage change).
        reader.read(blank, player.body, width, height, stage=Stage.RESULT)
        again = reader.read(blank, player.body, width, height,
                            stage=Stage.MATCH)
        self.assertNotIn("super", again.stale)
        self.assertIsNone(again.super_charge)

    def test_the_same_frame_reads_inside_a_match_and_is_silent_outside(self):
        height, width = self.frame.shape[:2]
        detector = BarDetector()
        detector.detect(self.frame)
        player = pick_player(detector.bars, width, height)
        self.assertIsNotNone(player)
        reader = HudReader()
        inside = reader.read(self.frame, player.body, width, height,
                             stage=Stage.MATCH)
        self.assertIsNotNone(inside.hp)
        self.assertIsNotNone(inside.ammo)
        self.assertEqual(inside.reason, OK)
        outside = reader.read(self.frame, player.body, width, height,
                              stage=Stage.RESULT)
        self.assertIsNone(outside.hp)
        self.assertIsNone(outside.ammo)
        self.assertEqual(outside.reason, NO_MATCH)
        self.assertEqual(outside.enemy_hp, [])


if __name__ == "__main__":
    unittest.main()
