"""The live detector, on real pixels and on drawn ones."""
import os
import unittest

from vanta.core.geometry import Rect
from vanta.core.hud import HudReader
from vanta.core.screenvision import STRIPES, Bar, BarDetector, describe, find_bars, pick_player
from vanta.core.vision import ENEMY, PLAYER, TEAMMATE, build_world

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPTURE = os.path.join(ROOT, "docs", "calibration", "mumu-default.webp")
# The capture is a MuMu window: this many rows of title bar are not the game.
TITLE_BAR = 28


def real_frame():
    """The calibration screenshot as a BGR frame, or None without the extras."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return None
    if not os.path.exists(CAPTURE):
        return None
    image = Image.open(CAPTURE).convert("RGB")
    rgb = np.asarray(image, dtype=np.uint8)[TITLE_BAR:]
    return rgb[:, :, ::-1].copy()


DUO_CAPTURE = os.path.join(ROOT, "docs", "calibration",
                           "showdown-duo-1080p.webp")


def duo_frame():
    """A real 1080p `screencap` from a Duo Showdown match, or None.

    The framebuffer has no window chrome, so there is no title bar to crop
    here (unlike the MuMu window capture above).
    """
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return None
    if not os.path.exists(DUO_CAPTURE):
        return None
    with Image.open(DUO_CAPTURE) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return rgb[:, :, ::-1].copy()


def drawn_frame(width=640, height=360):
    """A frame with one bar, one bush and one pair of pips, no game needed.

    Geometry is authored at 640x360 and scaled, so the same drawing is a
    valid frame at any size the suite asks for.
    """
    try:
        import numpy as np
    except ImportError:
        return None
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (30, 24, 40)                       # dark ground, BGR
    sx, sy = width / 640.0, height / 360.0

    def rect(x1, y1, x2, y2, color):
        frame[int(y1 * sy):int(y2 * sy), int(x1 * sx):int(x2 * sx)] = color

    # A bush: a wide green block, 60 rows tall, edges moving every row.
    for y in range(40, 100):
        rect(100, y, 100 + 180 + (y % 9), y + 1, (70, 170, 90))
    # An enemy health bar, red. A bar is about the sprite's width, which at
    # 360p is 44 px, not half the screen.
    rect(400, 120, 444, 126, (40, 40, 210))
    # The player's bar sits at the camera anchor: x 50%, y 40% of the frame,
    # which is where the real capture puts it. Three ammo pips go under it.
    rect(298, 140, 342, 146, (80, 210, 90))
    for i in range(3):
        rect(300 + i * 15, 150, 312 + i * 15, 156, (40, 140, 235))
    return frame


class RealCaptureTest(unittest.TestCase):
    def setUp(self):
        self.frame = real_frame()
        if self.frame is None:
            self.skipTest("needs numpy + Pillow and docs/calibration/mumu-default.webp")

    def test_finds_the_player_bar_and_the_enemy_bar(self):
        bars = find_bars(self.frame)
        # The capture is a Duo match: the player's green bar, a teammate's
        # cyan bar cut by the left edge of the screen, and an enemy's red.
        self.assertEqual(sorted(bar.kind for bar in bars),
                         ["ally", "enemy", "mate"], describe(bars))
        allies = [bar for bar in bars if bar.ally]
        enemies = [bar for bar in bars if bar.kind == "enemy"]
        mates = [bar for bar in bars if bar.mate]
        self.assertEqual(len(allies), 1, describe(bars))
        self.assertEqual(len(enemies), 1, describe(bars))
        self.assertEqual(len(mates), 1, describe(bars))
        self.assertLessEqual(mates[0].rect.x1, 20, "a teammate at the edge")
        self.assertEqual(allies[0].pips, 3, "the player's magazine is three pips")

    def test_the_player_is_the_bar_with_pips(self):
        bars = find_bars(self.frame)
        player = pick_player(bars, self.frame.shape[1], self.frame.shape[0])
        self.assertIsNotNone(player)
        self.assertTrue(player.ally)
        self.assertEqual(player.pips, 3)
        # Measured on that capture: the brawler is at x 623..693.
        self.assertLess(abs(player.rect.center[0] - 656), 12)

    def test_the_hud_reads_the_real_capture(self):
        bars = find_bars(self.frame)
        player = pick_player(bars, self.frame.shape[1], self.frame.shape[0])
        hud = HudReader().read(self.frame, player.body, self.frame.shape[1],
                               self.frame.shape[0], assume_match=True)
        self.assertIsNotNone(hud.hp)
        self.assertGreater(hud.hp, 0.9)
        self.assertIsNotNone(hud.ammo)
        self.assertGreater(hud.ammo, 0.9)

    def test_a_bush_is_not_a_bar(self):
        bars = find_bars(self.frame)
        # The capture is full of bushes; if a green block counted, this would
        # be dozens of bars instead of two.
        self.assertLessEqual(len(bars), 3, describe(bars))


class RealDuoCaptureTest(unittest.TestCase):
    """A live Duo Showdown frame: green player, cyan teammate, pink HUD band.

    Captured with `python -m vanta.live --shot --source adb` on this machine.
    The frame is what the detector used to get wrong in two ways: the pink
    "Teams left" band at the top left read as an enemy bar (its red is not
    saturated enough to be a bar), and the teammate's cyan bar was invisible
    because only green and red were masked.
    """

    def setUp(self):
        self.frame = duo_frame()
        if self.frame is None:
            self.skipTest("needs numpy + Pillow and the duo capture")

    def test_the_player_and_the_teammate_are_the_only_bars(self):
        bars = find_bars(self.frame)
        self.assertEqual(sorted(bar.kind for bar in bars), ["ally", "mate"],
                         describe(bars))
        ally = [bar for bar in bars if bar.ally][0]
        self.assertEqual(ally.pips, 3)
        self.assertGreaterEqual(ally.fill, 0.995,
                                "a full bar is not 96.4%%")
        player = pick_player(bars, self.frame.shape[1], self.frame.shape[0])
        self.assertIs(player, ally)

    def test_the_pink_teams_left_band_is_not_an_enemy(self):
        bars = find_bars(self.frame)
        self.assertFalse([bar for bar in bars if bar.kind == "enemy"],
                         describe(bars))
        for bar in bars:
            self.assertGreater(bar.rect.y2, 60,
                               "a bar in the top HUD band is not a brawler")

    def test_the_cyan_bar_is_a_teammate_and_not_an_enemy(self):
        detections = BarDetector().detect(self.frame)
        classes = sorted(det.cls for det in detections)
        self.assertEqual(classes, [PLAYER, TEAMMATE])
        world = build_world(detections, self.frame.shape[1],
                            self.frame.shape[0])
        self.assertIsNotNone(world.player)
        self.assertEqual(len(world.teammates), 1)
        self.assertEqual(len(world.enemies), 0)

    def test_the_hud_reads_a_full_bar_and_a_full_magazine(self):
        bars = find_bars(self.frame)
        player = pick_player(bars, self.frame.shape[1], self.frame.shape[0])
        hud = HudReader().read(self.frame, player.body, self.frame.shape[1],
                               self.frame.shape[0], assume_match=True)
        self.assertIsNotNone(hud.hp)
        self.assertGreater(hud.hp, 0.95)
        self.assertIsNotNone(hud.ammo)
        self.assertGreater(hud.ammo, 0.9)

    def test_identity_is_stable_on_the_same_frame(self):
        detector = BarDetector()
        detector.detect(self.frame)
        first = {bar.kind: bar.id for bar in detector.bars}
        detector.detect(self.frame)
        second = {bar.kind: bar.id for bar in detector.bars}
        self.assertEqual(first, second)
        self.assertTrue(all(bar.frames == 2 for bar in detector.bars))


class DrawnFrameTest(unittest.TestCase):
    def setUp(self):
        self.frame = drawn_frame()
        if self.frame is None:
            self.skipTest("needs numpy")

    def test_one_strip_per_side_and_the_bush_ignored(self):
        bars = find_bars(self.frame)
        self.assertEqual(len(bars), 2, describe(bars))
        ally = [bar for bar in bars if bar.ally][0]
        enemy = [bar for bar in bars if not bar.ally][0]
        self.assertEqual(ally.pips, 3)
        self.assertLess(abs(ally.rect.center[0] - 320), 4)
        self.assertLess(abs(enemy.rect.center[0] - 422), 4)

    def test_the_detector_answers_a_world(self):
        detector = BarDetector(640, 360)
        detections = detector.detect(self.frame)
        classes = sorted(det.cls for det in detections)
        self.assertEqual(classes, [ENEMY, PLAYER])
        world = build_world(detections, 640, 360)
        self.assertIsNotNone(world.player)
        self.assertEqual(len(world.enemies), 1)

    def test_a_teammate_bar_is_an_ally_without_pips(self):
        frame = self.frame.copy()
        frame[250:256, 480:524] = (80, 210, 90)
        detector = BarDetector(640, 360)
        detections = detector.detect(frame)
        self.assertIn(TEAMMATE, [det.cls for det in detections])
        self.assertIn(PLAYER, [det.cls for det in detections])

    def test_a_cyan_bar_is_a_teammate(self):
        # Measured on a real 1080p duo capture: the teammate's bar is cyan
        # (BGR 253/224/2), not green. Only green and red were masked, so the
        # other body on this side was invisible to the brain.
        frame = self.frame.copy()
        frame[250:256, 480:536] = (253, 224, 2)
        bars = find_bars(frame)
        self.assertIn("mate", [bar.kind for bar in bars], describe(bars))
        detector = BarDetector(640, 360)
        self.assertIn(TEAMMATE, [det.cls for det in detector.detect(frame)])

    def test_empty_frame_is_empty(self):
        import numpy as np
        blank = np.zeros((360, 640, 3), dtype=np.uint8)
        self.assertEqual(find_bars(blank), [])
        self.assertIsNone(pick_player([], 640, 360))

    def test_a_leaf_is_not_a_bar_and_a_bar_is(self):
        # Measured on a real 1080p capture: a bush strip is 40 px wide,
        # 0.037 of the frame height, while a brawler's own bar is about
        # 0.09 (98 px here, 71 px on the 752 px calibration capture).
        import numpy as np

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[:, :] = (30, 24, 40)
        frame[700:708, 300:340] = (80, 210, 90)      # a leaf: 40 px
        self.assertEqual(find_bars(frame), [], describe(find_bars(frame)))
        frame[700:708, 300:398] = (80, 210, 90)      # a bar: 98 px
        bars = find_bars(frame)
        self.assertEqual(len(bars), 1, describe(bars))
        self.assertTrue(bars[0].ally)

    def test_a_lit_pip_is_not_only_warm(self):
        # Measured on a real 1080p capture: the lit pip is blue-grey
        # (bgr 182/146/111), not orange, and a warm-only mask counted zero,
        # which made the player's own bar look like a teammate's.
        import numpy as np

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[:, :] = (30, 24, 40)
        frame[700:708, 300:398] = (80, 210, 90)          # the player's bar
        frame[712:720, 302:334] = (182, 146, 111)         # one blue pip
        bars = find_bars(frame)
        self.assertEqual(len(bars), 1, describe(bars))
        self.assertEqual(bars[0].pips, 1)
        for x1, x2 in ((336, 366), (370, 396)):            # a full magazine
            frame[712:720, x1:x2] = (182, 146, 111)
        self.assertEqual(find_bars(frame)[0].pips, 3)

    def test_repeated_scans_agree(self):
        first = describe(find_bars(self.frame))
        for _ in range(3):
            self.assertEqual(describe(find_bars(self.frame)), first)


class BarIdentityTest(unittest.TestCase):
    """Identity across frames: a bar keeps its id, a stranger gets a new one."""

    def setUp(self):
        self.frame = drawn_frame()
        if self.frame is None:
            self.skipTest("needs numpy")

    def enemies(self, detector):
        return [bar for bar in detector.bars if not bar.ally]

    def test_a_second_enemy_at_the_left_does_not_renumber_the_far_one(self):
        # Identity is position, never list order: the scan is row-major, so a
        # new bar to the left pushes the old one from index 0 to index 1.
        detector = BarDetector(640, 360)
        detector.detect(self.frame)
        far_id = self.enemies(detector)[0].id
        frame = self.frame.copy()
        frame[120:126, 80:124] = (40, 40, 210)
        detector.detect(frame)
        enemies = self.enemies(detector)
        self.assertEqual(len(enemies), 2, describe(detector.bars))
        near = [bar for bar in enemies if bar.rect.center[0] < 200][0]
        far = [bar for bar in enemies if bar.rect.center[0] > 300][0]
        self.assertEqual(far.id, far_id)
        self.assertEqual(far.frames, 2)
        self.assertEqual(near.frames, 1)
        self.assertNotEqual(near.id, far.id)

    def test_a_bar_that_vanishes_for_one_frame_keeps_its_id(self):
        detector = BarDetector(640, 360)
        detector.detect(self.frame)
        held_id = self.enemies(detector)[0].id
        # An effect over the bar for one frame: nothing is found there.
        empty = self.frame.copy()
        empty[118:128, 396:450] = (30, 24, 40)
        detector.detect(empty)
        self.assertEqual(self.enemies(detector), [])
        self.assertEqual([entry["id"] for entry in detector.hold], [held_id])
        # It comes back where it was: the same id, one frame further on.
        detector.detect(self.frame)
        back = self.enemies(detector)[0]
        self.assertEqual(back.id, held_id)
        self.assertEqual(back.frames, 2)
        self.assertEqual(detector.hold, [])
        self.assertEqual(detector.matched, 1)
        self.assertEqual(detector.ids, 2, "two bodies, two ids")

    def test_a_bar_that_reappears_far_away_is_a_new_bar(self):
        detector = BarDetector(640, 360)
        detector.detect(self.frame)
        old = self.enemies(detector)[0].id
        empty = self.frame.copy()
        empty[118:128, 396:450] = (30, 24, 40)
        detector.detect(empty)
        moved = empty.copy()
        moved[120:126, 560:604] = (40, 40, 210)     # 160 px to the right
        detector.detect(moved)
        bars = self.enemies(detector)
        self.assertEqual(len(bars), 1, describe(detector.bars))
        self.assertNotEqual(bars[0].id, old)
        self.assertEqual(bars[0].frames, 1)
        self.assertEqual(detector.ids, 3, "two bodies, then one stranger")

    def test_a_held_id_expires_instead_of_living_forever(self):
        from vanta.core.screenvision import HOLD_FRAMES

        detector = BarDetector(640, 360)
        detector.detect(self.frame)
        for _ in range(HOLD_FRAMES + 1):
            detector.detect(self.frame.copy() * 0)
        self.assertEqual(detector.hold, [], "an id must not outlive the hold")

    def test_an_identity_is_never_shared_with_the_other_team(self):
        # An ally and an enemy can stand inside one match radius; the colours
        # never swap, so their ids must not either.
        detector = BarDetector(640, 360)
        frame = self.frame.copy()
        frame[250:256, 480:524] = (80, 210, 90)      # a teammate
        detector.detect(frame)
        ally_ids = {bar.id for bar in detector.bars if bar.ally}
        enemy_ids = {bar.id for bar in detector.bars if not bar.ally}
        self.assertFalse(ally_ids & enemy_ids)
        self.assertEqual(detector.ids, 3)

    def test_reset_starts_the_numbering_again(self):
        detector = BarDetector(640, 360)
        detector.detect(self.frame)
        detector.detect(self.frame)
        detector.reset()
        self.assertEqual((detector.bars, detector.hold, detector.ids),
                         ([], [], 0))
        detector.detect(self.frame)
        self.assertEqual(sorted(bar.id for bar in detector.bars), [1, 2])
        self.assertEqual(sorted(bar.frames for bar in detector.bars), [1, 1])


class BarCacheTest(unittest.TestCase):
    """The repeated-frame bar cache, on a viewport where it is enabled."""

    def setUp(self):
        self.frame = drawn_frame(1280, 720)
        if self.frame is None:
            self.skipTest("needs numpy")

    def shape(self, detector):
        return [(bar.kind, bar.rect, bar.fill, bar.pips, bar.id)
                for bar in detector.bars]

    def test_only_the_seeding_frame_scans_the_whole_frame(self):
        from unittest import mock

        from vanta.core import screenvision

        detector = BarDetector(1280, 720)
        with mock.patch.object(screenvision, "_scan_bars",
                               wraps=screenvision._scan_bars) as scan:
            detector.detect(self.frame)
            for _ in range(STRIPES * 2):
                detector.detect(self.frame)
        self.assertEqual(scan.call_count, 1, "no periodic full-frame spike")

    def test_moving_frames_do_not_fall_back_to_a_full_scan(self):
        from unittest import mock

        from vanta.core import screenvision

        detector = BarDetector(1280, 720)
        detector.detect(self.frame)
        moved = self.frame[:, ::-1].copy()
        with mock.patch.object(screenvision, "_scan_bars",
                               wraps=screenvision._scan_bars) as scan:
            for _ in range(STRIPES):
                detector.detect(moved)
        self.assertEqual(scan.call_count, 0)

    def test_repeated_frames_stay_exact_without_a_full_scan(self):
        detector = BarDetector(1280, 720)
        detector.detect(self.frame)
        first = self.shape(detector)
        for _ in range(STRIPES):
            detector.detect(self.frame)
            self.assertEqual(self.shape(detector), first)
        self.assertEqual(sorted(bar.frames for bar in detector.bars),
                         [STRIPES + 1, STRIPES + 1])

    def test_a_moved_bar_is_re_found_by_the_stripe_cycle(self):
        detector = BarDetector(1280, 720)
        detector.detect(self.frame)
        enemy = [bar for bar in detector.bars if not bar.ally][0]
        moved = self.frame.copy()
        rect = enemy.rect
        moved[int(rect.y1) - 4:int(rect.y2) + 4,
              int(rect.x1) - 4:int(rect.x2) + 4] = (30, 24, 40)
        moved[240:252, 160:248] = (40, 40, 210)
        for _ in range(STRIPES):
            detector.detect(moved)
        self.assertEqual([(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in detector.bars],
                         [(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in find_bars(moved)],
                         "the moved bar is back after one stripe cycle")

    def test_a_new_bar_is_found_by_the_stripe_cycle(self):
        detector = BarDetector(1280, 720)
        detector.detect(self.frame)
        extra = self.frame.copy()
        extra[240:252, 160:248] = (40, 40, 210)
        for _ in range(STRIPES):
            detector.detect(extra)
        self.assertEqual([(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in detector.bars],
                         [(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in find_bars(extra)],
                         "the added bar is found, not just the cached enemy")

    def test_a_vanished_cached_bar_is_not_reported(self):
        detector = BarDetector(1280, 720)
        detector.detect(self.frame)
        enemy = [bar for bar in detector.bars if not bar.ally][0]
        blank = self.frame.copy()
        rect = enemy.rect
        blank[int(rect.y1) - 4:int(rect.y2) + 4,
              int(rect.x1) - 4:int(rect.x2) + 4] = (30, 24, 40)
        detector.detect(blank)
        self.assertEqual([(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in detector.bars],
                         [(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in find_bars(blank)])

    def test_a_menu_without_bars_finds_the_match_in_one_stripe_cycle(self):
        import numpy as np

        detector = BarDetector(1280, 720)
        detector.detect(np.zeros((720, 1280, 3), dtype=np.uint8))
        for _ in range(STRIPES):
            detector.detect(self.frame)
        self.assertEqual([(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in detector.bars],
                         [(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in find_bars(self.frame)])

    def test_two_distinct_bars_that_touch_are_not_merged(self):
        from vanta.core.screenvision import Rect, _merge_pairs

        first = Bar(Rect(100, 100, 180, 112), True, pips=3)
        second = Bar(Rect(100, 108, 180, 120), True, pips=0)
        merged = _merge_pairs([(first, (100, 112, 100, 180, "ally"))],
                              [(second, (108, 120, 100, 180, "ally"))])
        self.assertEqual(len(merged), 2, "a touching pair is still two bodies")

    def test_two_allies_in_overlapping_bands_are_not_duplicated(self):
        frame = self.frame.copy()
        frame[260:272, 596:684] = (80, 210, 90)     # a second green bar
        detector = BarDetector(1280, 720)
        for _ in range(STRIPES):
            detector.detect(frame)
        self.assertEqual([(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in detector.bars],
                         [(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in find_bars(frame)])

    def test_a_dropped_frame_returns_nothing_instead_of_crashing(self):
        detector = BarDetector(1280, 720)
        detector.detect(self.frame)
        self.assertEqual(detector.detect(None), [])
        self.assertEqual(detector.bars, [], "no stale bodies after a lost frame")

    def test_a_new_viewport_drops_the_cached_layout(self):
        detector = BarDetector(1280, 720)
        detector.detect(self.frame)
        small = drawn_frame(640, 360)
        detector.detect(small)
        self.assertEqual([(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in detector.bars],
                         [(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in find_bars(small)])

    def test_a_one_pixel_move_reads_exactly_like_a_full_scan(self):
        # Re-confirming an old window returned 0.0 where a fresh scan read
        # 0.931 when the bar moved one pixel. The band path re-derives the
        # candidate from the current frame, so the whole reading must match.
        import numpy as np

        detector = BarDetector(1920, 1080)
        frame = drawn_frame(1920, 1080)
        detector.detect(frame)
        moved = np.roll(frame, 1, axis=1)
        for _ in range(STRIPES):
            detector.detect(moved)
        self.assertEqual([(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in detector.bars],
                         [(bar.kind, bar.rect, bar.fill, bar.pips)
                          for bar in find_bars(moved)])


class PlayerChoiceTest(unittest.TestCase):
    def test_no_pips_falls_back_to_the_bar_at_the_camera_anchor(self):
        bars = [Bar(Rect(280, 140, 350, 147), True),
                Bar(Rect(20, 40, 90, 47), True)]
        player = pick_player(bars, 640, 360)
        self.assertIsNotNone(player)
        self.assertLess(abs(player.rect.center[0] - 320), 20)

    def test_an_ally_far_from_the_camera_centre_is_not_the_player(self):
        bars = [Bar(Rect(20, 40, 90, 47), True)]
        self.assertIsNone(pick_player(bars, 640, 360))

    def test_a_teammate_over_the_anchor_is_not_the_player_without_pips(self):
        # An empty magazine has no warm pips. The teammate's bar is nearer the
        # anchor than the player's own (bars sit above bodies), and guessing it
        # would keep the stage in MATCH with the wrong body.
        bars = [Bar(Rect(430, 260, 500, 267), True),
                Bar(Rect(300, 140, 370, 147), True)]
        player = pick_player(bars, 640, 360)
        self.assertTrue(player is None or player.rect.y1 < 160,
                        "a bar 40% down the frame is not the player bar")

    def test_a_pip_bar_wins_over_a_plain_bar(self):
        bars = [Bar(Rect(316, 172, 324, 179), True, pips=0),
                Bar(Rect(290, 140, 360, 147), True, pips=3)]
        player = pick_player(bars, 640, 360)
        self.assertEqual(player.pips, 3)


DAMAGED_CAPTURE = os.path.join(ROOT, "docs", "calibration",
                               "showdown-duo-damaged-1080p.webp")


def damaged_frame():
    """A real 1080p Duo frame with a wounded player, or None.

    `screencap` from a live match: the player's bar is at 77%, the magazine
    is full, and the trophy counter "4975" is printed in white over the bar.
    """
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return None
    if not os.path.exists(DAMAGED_CAPTURE):
        return None
    with Image.open(DAMAGED_CAPTURE) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return rgb[:, :, ::-1].copy()


class RealDamagedCaptureTest(unittest.TestCase):
    """A wounded player on a real frame, with the counter over his bar.

    Captured with `python -m vanta.live --shot --source adb`: the player's
    bar is 111 px wide and 86 of them are lit (77%). The trophy counter
    "4975" is printed in white right over the bar's top rows, and the three
    ammo pips sit under it. Reading the first bright strip in a tall window
    found the counter and reported 13-22% health for a player at 77%, which
    is a lost fight the brain would have played as a winning one.
    """

    def setUp(self):
        self.frame = damaged_frame()
        if self.frame is None:
            self.skipTest("needs numpy + Pillow and the damaged capture")

    def test_the_wounded_bar_is_seventy_seven_percent(self):
        bars = find_bars(self.frame)
        kinds = sorted(bar.kind for bar in bars)
        self.assertIn("ally", kinds, describe(bars))
        self.assertIn("enemy", kinds, describe(bars))
        # One green bar in this frame, and it is the player's: the others are
        # the teammate's cyan and the enemy's red.
        self.assertEqual(kinds.count("ally"), 1, describe(bars))
        # The two cyan strips in the top-right corner are the score panel
        # ("6680"/"9770"), not bodies: a phantom teammate walks the brain
        # toward the HUD, so they must not be in the list at all.
        self.assertEqual(kinds.count("mate"), 0, describe(bars))
        ally = [bar for bar in bars if bar.ally][0]
        self.assertEqual(int(round(ally.rect.width)), 111)
        self.assertAlmostEqual(ally.fill, 0.775, delta=0.005)
        self.assertEqual(ally.pips, 3)
        enemy = [bar for bar in bars if bar.kind == "enemy"][0]
        self.assertAlmostEqual(enemy.fill, 0.404, delta=0.03)

    def test_the_hud_and_the_detector_agree_on_enemy_health(self):
        # One owner for a bar's health: the detector measured the fill, so the
        # HUD must report that number and not a second reading of the same
        # pixels (they differed by 1.2 pp on this enemy).
        from vanta.core.screenvision import BarDetector
        from vanta.core.vision import ENEMY

        detections = BarDetector(1920, 1080).detect(self.frame)
        enemies = [d for d in detections if d.cls == ENEMY]
        self.assertTrue(enemies, "the frame has an enemy bar")
        hud = HudReader().read(self.frame, None, 1920, 1080, enemies=enemies,
                               assume_match=True)
        self.assertIsNotNone(enemies[0].fill)
        self.assertAlmostEqual(hud.enemy_hp[0], enemies[0].fill, places=6)
        # And the number itself: a second reading of the same pixels drifted
        # to 0.4167 here, and places=3 tells the two apart, so a HUD that
        # re-read the bar instead of using the detector's number fails.
        self.assertAlmostEqual(hud.enemy_hp[0], 0.404, places=3)

    def test_a_detection_fill_wins_over_a_second_reading(self):
        # The owner path for real, not just the number: a detection whose
        # fill disagrees with the bar must have its fill reported. This
        # failed when the HUD re-read the bar here (0.404 instead of 0.42).
        from vanta.core.screenvision import BarDetector
        from vanta.core.vision import ENEMY, Detection

        detections = BarDetector(1920, 1080).detect(self.frame)
        enemy = [d for d in detections if d.cls == ENEMY][0]
        enemy = Detection(ENEMY, enemy.box, 0.90, fill=0.42)
        hud = HudReader().read(self.frame, None, 1920, 1080,
                               enemies=[enemy], assume_match=True)
        self.assertAlmostEqual(hud.enemy_hp[0], 0.42, places=6)

    def test_the_counter_over_the_bar_is_not_read_as_health(self):
        bars = find_bars(self.frame)
        player = pick_player(bars, self.frame.shape[1], self.frame.shape[0])
        hud = HudReader().read(self.frame, player.body, self.frame.shape[1],
                               self.frame.shape[0], assume_match=True)
        self.assertIsNotNone(hud.hp)
        self.assertGreater(hud.hp, 0.75)
        self.assertLess(hud.hp, 0.80)

    def test_a_bar_at_half_health_is_still_found(self):
        # Repaint the player's own bar at 60/50/45%: fill from the left edge
        # over the dark track, exactly how the game draws damage, with the
        # trophy counter still printed over it. The detector used to lose the
        # strip here and the live session stopped with "player lost" in the
        # deciding fight. These are real pixels, not a drawn bar.
        for fill in (0.60, 0.50, 0.45, 0.40, 0.35, 0.30, 0.20, 0.15):
            frame = self.frame.copy()
            frame[428:440, 908:1019] = (98, 48, 49)
            frame[428:440, 908:908 + int(round(111 * fill))] = (53, 227, 72)
            bars = find_bars(frame)
            player = pick_player(bars, frame.shape[1], frame.shape[0])
            self.assertIsNotNone(player, "lost at %.0f%%: %s" % (
                fill * 100, describe(bars)))
            hud = HudReader().read(frame, player.body, frame.shape[1],
                                   frame.shape[0], assume_match=True)
            self.assertIsNotNone(hud.hp)
            self.assertAlmostEqual(hud.hp, fill, delta=0.04,
                                   msg="%.2f read as %.2f" % (fill, hud.hp))

    def test_the_full_magazine_is_read(self):
        bars = find_bars(self.frame)
        player = pick_player(bars, self.frame.shape[1], self.frame.shape[0])
        hud = HudReader().read(self.frame, player.body, self.frame.shape[1],
                               self.frame.shape[0], assume_match=True)
        self.assertIsNotNone(hud.ammo)
        self.assertGreater(hud.ammo, 0.99)


def sweep_frame(fill, total=98, x=591, y=290):
    """A drawn bar with a dark track, a border, pips and a counter above.

    The geometry is the real one at 720p, not a 100 px bar on a 360 px
    frame. A bar is about 0.10-0.13 of the frame height, so the old 100 px
    bar on a 360 px frame was over `MAX_BAR_WIDTH` and `find_bars` threw it
    away before a single row test ran: the sweep only ever checked
    `read_overhead` on a frame the detector could not see, and said so in
    every message ("no health bars"). These frames go through the whole
    scan - mask, grouping, track, outline, pips - and are centred where the
    camera anchor puts the player, so `pick_player` finds them too.

    The counter is the real frame's trap: hot, wide and centred above the
    bar, so it is the first bright strip a top-down scan can meet.
    """
    import numpy as np

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[:, :] = (30, 24, 40)
    frame[y - 2:y, x:x + total] = (20, 18, 24)             # border above
    frame[y + 6:y + 8, x:x + total] = (20, 18, 24)         # border below
    frame[y:y + 6, x:x + total] = (98, 48, 49)             # the dark track
    frame[y:y + 6, x:x + max(1, int(round(total * fill)))] = (53, 227, 72)
    for i in range(4):                                     # the counter
        frame[y - 60:y - 30, x + 8 + i * 24:x + 30 + i * 24] = (120, 200, 255)
    for i in range(3):                                     # three pips
        frame[y + 13:y + 21, x + i * 34:x + i * 34 + 30] = (92, 148, 255)
    return frame


class WoundedBarSweepTest(unittest.TestCase):
    """A wounded bar is found and read by the whole pipeline, at every level.

    A whole bar, a wounded one and a nearly dead one are the same bar: the
    track behind the fill is the ruler, never the bright strip's own width.
    This drives `find_bars` and `HudReader` together, so a change to the scan
    that loses a hurt player fails here and not only on a live capture.
    """

    def setUp(self):
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy")

    def test_the_detector_finds_the_bar_at_every_damage_level(self):
        for fill in (1.0, 0.99, 0.96, 0.75, 0.5, 0.25, 0.19):
            frame = sweep_frame(fill)
            bars = find_bars(frame)
            player = pick_player(bars, 1280, 720)
            self.assertIsNotNone(
                player, "lost at %.2f: %s" % (fill, describe(bars)))
            self.assertAlmostEqual(player.fill, fill, delta=0.04,
                                   msg="fill %.2f detected as %.2f" % (fill, player.fill))
            hud = HudReader().read(frame, player.body, 1280, 720,
                                   assume_match=True)
            self.assertIsNotNone(hud.hp, "fill %.2f read as unknown" % fill)
            self.assertAlmostEqual(hud.hp, fill, delta=0.04,
                                   msg="fill %.2f read as %.2f" % (fill, hud.hp))

    def test_a_wider_hud_button_does_not_become_the_bar(self):
        frame = sweep_frame(0.5)
        # A bright green blob at the bar's own rows, to the right: the kind of
        # HUD button the old reader widened its window onto.
        frame[286:300, 800:900] = (53, 227, 72)
        player = pick_player(find_bars(frame), 1280, 720)
        self.assertIsNotNone(player)
        hud = HudReader().read(frame, player.body, 1280, 720,
                               assume_match=True)
        self.assertAlmostEqual(hud.hp, 0.5, delta=0.05)


class GroupingTest(unittest.TestCase):
    """The scan's grouping: one pass over the runs, and not one bar moved.

    `_groups` finds every row's runs in one vectorised pass, walks them with
    a pointer and buckets the open groups by their left edge. The rule is the
    plain one: a run continues a group when the rows are adjacent and the
    span has not moved more than `ROW_TOLERANCE`.
    """

    def setUp(self):
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy")

    def groups(self, mask):
        from vanta.core.screenvision import _groups

        return sorted(_groups(mask, 4, 200))

    def empty(self, rows=24, cols=120):
        import numpy as np

        return np.zeros((rows, cols), dtype=bool)

    def test_a_strip_of_rows_is_one_group(self):
        mask = self.empty()
        mask[5:13, 10:50] = True
        self.assertEqual(self.groups(mask), [(5, 12, 10, 49)])

    def test_two_bars_on_the_same_rows_stay_two(self):
        mask = self.empty()
        mask[5:13, 5:20] = True
        mask[5:13, 30:50] = True
        self.assertEqual(self.groups(mask), [(5, 12, 5, 19), (5, 12, 30, 49)])

    def test_a_missing_row_splits_the_strip(self):
        # Row 8 is blank, so rows 5..7 and 9..12 are two groups: a bar is one
        # contiguous strip, and nothing bridges a row that is not lit.
        mask = self.empty()
        mask[5:8, 10:50] = True
        mask[9:13, 10:50] = True
        self.assertEqual(self.groups(mask),
                         [(5, 7, 10, 49), (9, 12, 10, 49)])

    def test_two_rows_are_not_a_bar(self):
        mask = self.empty()
        mask[5:7, 10:50] = True
        self.assertEqual(self.groups(mask), [])

    def test_a_span_that_drifts_is_rejected(self):
        # A bar's edges do not move; a bush strip's do.
        mask = self.empty(rows=24, cols=200)
        for offset in range(8):
            mask[5 + offset, 10 + offset * 4:60 + offset * 4] = True
        self.assertEqual(self.groups(mask), [])

    def test_a_short_row_under_the_health_number_joins_the_bar(self):
        # The health number covers the right end of the top rows: the left
        # edge stays put and the right edge grows by five pixels. The bar is
        # one group, not two short ones.
        mask = self.empty()
        mask[5:7, 10:20] = True
        mask[7:9, 10:25] = True
        self.assertEqual(self.groups(mask), [(5, 8, 10, 24)])

    def test_a_growing_row_that_breaks_the_spread_starts_a_new_group(self):
        # A wide row cannot join a group when the union would drift past
        # SPAN_TOLERANCE; it starts its own group instead.
        mask = self.empty()
        mask[5:7, 10:20] = True
        mask[7:10, 10:30] = True
        self.assertEqual(self.groups(mask), [(7, 9, 10, 29)])

    def test_the_grouping_matches_a_linear_reference_on_random_masks(self):
        import numpy as np

        from vanta.core.screenvision import (
            MAX_ROWS,
            MIN_ASPECT,
            MIN_ROWS,
            ROW_TOLERANCE,
            SPAN_TOLERANCE,
            _groups,
            _row_runs,
        )

        def reference(mask, min_width, max_width):
            """The linear version this turn replaced, kept as the rule."""
            rows = {}
            for y, x1, x2 in _row_runs(mask, min_width):
                rows.setdefault(y, []).append((x1, x2))
            groups, closed = [], []
            for y in range(mask.shape[0]):
                runs = rows.get(y)
                if not runs:
                    closed.extend(groups)
                    groups = []
                    continue
                matched = []
                for x1, x2 in runs:
                    chosen = None
                    for i, group in enumerate(groups):
                        if i in matched:
                            continue
                        last_y, last_x1, last_x2 = group[-1]
                        if y - last_y > 2:
                            continue
                        same_span = (abs(x1 - last_x1) <= ROW_TOLERANCE
                                     and abs(x2 - last_x2) <= ROW_TOLERANCE)
                        if same_span:
                            chosen = i
                            break
                        right_grows = (abs(x1 - last_x1) <= 1
                                       and last_x2 < x2 <= last_x2 + SPAN_TOLERANCE)
                        left_grows = (abs(x2 - last_x2) <= 1
                                      and last_x1 - SPAN_TOLERANCE <= x1 < last_x1)
                        if right_grows or left_grows:
                            lefts = [row[1] for row in group]
                            rights = [row[2] for row in group]
                            if (max(max(rights), x2) - min(min(rights), x2)
                                    <= SPAN_TOLERANCE
                                    and max(max(lefts), x1) - min(min(lefts), x1)
                                    <= SPAN_TOLERANCE):
                                chosen = i
                                break
                    if chosen is None:
                        groups.append([(y, x1, x2)])
                    else:
                        groups[chosen].append((y, x1, x2))
                        matched.append(chosen)
                keep = [g for g in groups if g[-1][0] == y]
                closed.extend(g for g in groups if g[-1][0] != y)
                groups = keep
            closed.extend(groups)
            out = []
            for group in closed:
                if not MIN_ROWS <= len(group) <= MAX_ROWS:
                    continue
                ys = [row[0] for row in group]
                lefts = [row[1] for row in group]
                rights = [row[2] for row in group]
                x1, x2 = min(lefts), max(rights)
                width = x2 - x1 + 1
                if not min_width <= width <= max_width:
                    continue
                if width / float(len(group)) < MIN_ASPECT:
                    continue
                spread = max(max(lefts) - min(lefts),
                             max(rights) - min(rights))
                if spread > SPAN_TOLERANCE:
                    continue
                out.append((min(ys), max(ys), x1, x2))
            return out

        rng = np.random.default_rng(20261203)
        for _trial in range(12):
            mask = rng.random((30, 90)) < 0.3
            # Bar-shaped strips, so there is something to group and split.
            for _ in range(3):
                y = int(rng.integers(0, 24))
                x = int(rng.integers(0, 70))
                height = int(rng.integers(3, 9))
                width = int(rng.integers(8, 18))
                mask[y:y + height, x:x + width] = True
            self.assertEqual(sorted(_groups(mask, 4, 60)),
                             sorted(reference(mask, 4, 60)))


class SolidTest(unittest.TestCase):
    """The full-resolution strip test: what proves a candidate is a bar.

    Three ammo pips are three runs of the same colour a half-scale scan reads
    as one; only a row that is one long run at full resolution is a bar.
    """

    def setUp(self):
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy")

    def frame(self, rows=60, cols=200):
        import numpy as np

        return np.zeros((rows, cols, 3), dtype=np.uint8)

    def test_a_solid_green_bar_returns_its_rows(self):
        from vanta.core.screenvision import _solid

        frame = self.frame()
        frame[10:14, 10:60] = (71, 219, 54)      # BGR: the player's green
        self.assertEqual(_solid(frame, 10, 14, 10, 60, "ally"), (10, 13))

    def test_only_the_solid_rows_are_reported(self):
        # The health number is printed over the bar: the two rows it crosses
        # are not solid, and the outline is sampled around the rest.
        from vanta.core.screenvision import _solid

        frame = self.frame()
        frame[10:14, 10:60] = (71, 219, 54)
        frame[10, 30:40] = (255, 255, 255)
        frame[13, 30:40] = (255, 255, 255)
        self.assertEqual(_solid(frame, 10, 14, 10, 60, "ally"), (11, 12))

    def test_three_pips_are_not_a_bar(self):
        from vanta.core.screenvision import _solid

        frame = self.frame()
        for left in (10, 30, 50):
            frame[10:14, left:left + 8] = (71, 219, 54)
        self.assertIsNone(_solid(frame, 10, 14, 10, 60, "ally"))

    def test_one_row_is_still_sampled(self):
        # The caller can pass y2 == y1; the old loop always read one row.
        from vanta.core.screenvision import _solid

        frame = self.frame()
        frame[10, 10:60] = (71, 219, 54)
        self.assertEqual(_solid(frame, 10, 10, 10, 60, "ally"), (10, 10))

    def test_a_block_outside_the_frame_is_not_a_bar(self):
        from vanta.core.screenvision import _solid

        self.assertIsNone(_solid(self.frame(), 10, 14, 190, 400, "ally"))

    def test_a_negative_left_edge_is_clamped(self):
        # Numpy would wrap a negative slice; the block is clamped to the
        # frame instead, and this pins that no caller gets wrapped pixels.
        from vanta.core.screenvision import _solid

        frame = self.frame()
        frame[10:14, 0:60] = (71, 219, 54)
        self.assertEqual(_solid(frame, 10, 14, -10, 60, "ally"), (10, 13))


class TrackEndTest(unittest.TestCase):
    """Where the dark track ends: the one scan that gives a bar its width.

    `find_bars` asks this for every candidate, so a wounded bar is measured
    against its track and not against its own short fill.
    """

    def setUp(self):
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy")

    def frame(self, rows=40, cols=140):
        import numpy as np

        return np.zeros((rows, cols, 3), dtype=np.uint8)

    def test_a_track_runs_until_its_last_pixel(self):
        from vanta.core.screenvision import _track_end

        frame = self.frame()
        frame[20, 20:60] = (98, 48, 49)          # BGR: the measured track
        self.assertEqual(_track_end(frame, 18, 22, 20, 120), 60)

    def test_the_track_stops_at_the_map(self):
        from vanta.core.screenvision import _track_end

        frame = self.frame()
        frame[20, 20:60] = (98, 48, 49)
        frame[20, 60:80] = (83, 44, 163)         # BGR: the pink map
        self.assertEqual(_track_end(frame, 18, 22, 20, 120), 60)

    def test_a_lit_fill_where_the_track_should_start_ends_it_at_once(self):
        from vanta.core.screenvision import _track_end

        frame = self.frame()
        frame[20, 20:60] = (53, 227, 72)         # BGR: the green fill
        self.assertEqual(_track_end(frame, 18, 22, 20, 120), 20)

    def test_the_scan_stops_at_the_limit(self):
        from vanta.core.screenvision import _track_end

        frame = self.frame()
        frame[20, 20:80] = (98, 48, 49)
        self.assertEqual(_track_end(frame, 18, 22, 20, 40), 40)

    def test_a_start_at_the_right_edge_is_returned_as_is(self):
        from vanta.core.screenvision import _track_end

        self.assertEqual(_track_end(self.frame(), 18, 22, 139, 140), 139)


class RowRunsEquivalenceTest(unittest.TestCase):
    """The frame-wide run scan must give exactly the per-row runs.

    `_row_runs` replaced 537 `_runs` calls with a handful of array
    operations, and the gap rule is the subtle part: `_runs` bridges when
    two lit indices differ by `MAX_GAP` or less, which is one missing pixel
    at MAX_GAP=2, not two. This pins the two implementations together on
    random masks with hand-placed gaps.
    """

    def setUp(self):
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy")

    def test_a_random_mask_gives_the_same_runs_as_the_per_row_scan(self):
        import numpy as np

        from vanta.core.screenvision import _row_runs, _runs

        rng = np.random.default_rng(20261202)
        for _trial in range(4):
            mask = rng.random((48, 96)) < 0.35
            mask[10, 20:40] = True
            mask[10, 41:60] = True      # one missing pixel: bridged
            mask[20, 20:24] = True
            mask[20, 26:30] = True      # two missing pixels: split
            expected = []
            for y in range(mask.shape[0]):
                for x1, x2 in _runs(mask[y], 3):
                    expected.append((y, x1, x2))
            self.assertEqual(sorted(_row_runs(mask, 3)), sorted(expected))


class WoundedEnemyBarTest(unittest.TestCase):
    """A wounded enemy bar with its health number over the top rows.

    Frame 040 of the trusted match set: the red fill is 27 px wide and the
    number covers its right end on the top rows, so the half-scale scan used
    to split it into two 2-row groups and drop both. The bar is about 35%
    full and its dark track runs to 277 px.
    """

    def setUp(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("needs OpenCV")
        self.path = os.path.join(ROOT, "captures", "match",
                                 "040-20261209-072951-063.png")
        if not os.path.exists(self.path):
            self.skipTest("missing the saved match frame")
        self.frame = cv2.imread(self.path)

    def test_the_wounded_enemy_bar_is_found(self):
        bars = find_bars(self.frame)
        enemies = [bar for bar in bars if bar.kind == "enemy"]
        self.assertEqual(len(enemies), 1, describe(bars))
        enemy = enemies[0]
        self.assertAlmostEqual(enemy.rect.x1, 206, delta=3)
        self.assertAlmostEqual(enemy.rect.x2, 277, delta=3)
        self.assertAlmostEqual(enemy.fill, 0.36, delta=0.03)

    def test_the_detector_gives_the_enemy_a_body(self):
        from vanta.core.vision import ENEMY

        detections = BarDetector(1280, 720).detect(self.frame)
        enemies = [d for d in detections if d.cls == ENEMY]
        self.assertEqual(len(enemies), 1)
        self.assertAlmostEqual(enemies[0].fill, 0.36, delta=0.03)

    def test_the_top_left_hud_bar_is_not_an_enemy(self):
        # The red "0%" bar in the top-left corner is the HUD, not a body.
        path = os.path.join(ROOT, "captures", "match",
                            "042-live-low-player.png")
        if not os.path.exists(path):
            self.skipTest("missing the live low-player frame")
        import cv2

        bars = find_bars(cv2.imread(path))
        self.assertFalse([bar for bar in bars if bar.kind == "enemy"],
                         describe(bars))


class FixtureReadingsTest(unittest.TestCase):
    """The six fixture/size rows keep the readings the docs publish."""

    def test_the_six_rows_keep_their_readings(self):
        from vanta.core.live import LIVE_MODE, Layout, ShadowDevice, build_bot, build_detector
        from vanta.core.pipeline_bench import (
            DEFAULT_PLAYSTYLE,
            StaticSource,
            default_fixtures,
            load_fixture,
            resize_frame,
        )
        from vanta.core.pyla import resolve_path
        from vanta.core.sandbox import load

        cases = [
            ("launcher", 1920, 1080, 0, None),
            ("launcher", 1280, 720, 0, None),
            ("real", 1920, 1080, 3, 1.0),
            # The old second bar at 720p was a green bush blob at the top of
            # the frame. The wider grouping keeps its rows together and the
            # aspect check now rejects it, so only the player bar is left.
            ("real", 1280, 720, 1, 1.0),
            ("drawn", 1920, 1080, 3, 1.0),
            ("drawn", 1280, 720, 3, 1.0),
        ]
        fixtures = default_fixtures()
        for kind, width, height, bars, expected_hp in cases:
            fixture = {"launcher": fixtures[0], "real": fixtures[1],
                       "drawn": fixtures[2]}[kind]
            try:
                frame = resize_frame(load_fixture(fixture), width, height)
            except Exception as error:  # noqa: BLE001 - cv2 is optional
                self.skipTest(str(error))
            source = StaticSource(frame)
            detector = build_detector(width, height, LIVE_MODE, model=None,
                                      on_skip=lambda _reason: None)
            layout = Layout()
            song = load(resolve_path(DEFAULT_PLAYSTYLE))
            bot = build_bot(song, source, detector, layout, width, height,
                            brawler="bull", mode=LIVE_MODE,
                            device=ShadowDevice(layout, width, height),
                            humanize=True, humanize_seed=0)
            for step in range(4):
                bot.step(now=step / 30.0)
            world, hud = bot.last_world, bot.last_hud
            label = "%s %dx%d" % (kind, width, height)
            self.assertEqual(len(detector.bars), bars, label)
            # Wall/bush counts come from the decoded pixels and change with
            # the OpenCV build (52/120 here, 44/0 on the runners), so this
            # test pins bars and HUD; `test_scene` owns those counts.
            if kind != "launcher":
                self.assertIsNotNone(world, label)
            if expected_hp is not None:
                self.assertEqual(getattr(hud, "hp", None), expected_hp, label)
            if kind == "real":
                self.assertEqual(getattr(hud, "ammo", None), 1.0, label)
                self.assertAlmostEqual(getattr(hud, "super_charge", 0.0),
                                       0.2916666666666667, places=6)


if __name__ == "__main__":
    unittest.main()
