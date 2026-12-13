import math
import os
import tempfile
import unittest

from vanta.core.geometry import Rect
from vanta.core.hud import (
    _DIGITS,
    DEFAULT_LAYOUT,
    HudLayout,
    HudReader,
    Zone,
    as_frame,
    read_clock,
    read_hp,
    read_overhead,
    read_super,
)
from vanta.core.hudprobe import ammo_text, probe
from vanta.core.loop import Bot
from vanta.core.sandbox import Playstyle, load
from vanta.core.vision import ENEMY, PLAYER, Detection

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSAL = os.path.join(HERE, "..", "playstyles", "universal.pyla")
BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GREEN = (40, 200, 60)      # B, G, R
GOLD = (40, 180, 235)
TRACK = (98, 48, 49)       # the dark track a wounded bar leaves behind


def frame(width, height):
    return [[BLACK] * width for _ in range(height)]


def flat(width, height):
    return bytearray(width * height * 3)


def fill_flat(buf, width, x1, y1, x2, y2, color):
    row = bytes(color) * max(0, x2 - x1)
    for y in range(y1, y2):
        i = (y * width + x1) * 3
        buf[i:i + len(row)] = row


def rect(img, x1, y1, x2, y2, color):
    for y in range(y1, y2):
        row = img[y]
        for x in range(x1, x2):
            row[x] = color


def glyph(img, x, y, ch, scale=4, color=WHITE):
    if ch == ":":
        for dy in (1, 3):
            rect(img, x, y + dy * scale, x + scale, y + (dy + 1) * scale, color)
        return x + 2 * scale
    for row, bits in enumerate(_DIGITS[ch]):
        for col, bit in enumerate(bits):
            if bit == "1":
                rect(img, x + col * scale, y + row * scale,
                     x + (col + 1) * scale, y + (row + 1) * scale, color)
    return x + 3 * scale


class HotRunTest(unittest.TestCase):
    def test_hot_runs_right_edge_is_exclusive(self):
        # `x2` follows slice semantics. The old inclusive row helper passed
        # x2 + 1; losing that byte dropped the last pixel of every HUD scan.
        img = frame(20, 2)
        rect(img, 0, 0, 10, 1, GOLD)
        frame_ = as_frame(img, 20, 2)
        self.assertEqual(frame_.hot_runs(0, 0, 9), [(0, 8)])
        self.assertEqual(frame_.hot_runs(0, 0, 10), [(0, 9)])


class HealthTest(unittest.TestCase):
    def test_reads_half_a_bar(self):
        img = frame(300, 200)
        rect(img, 100, 106, 141, 111, GREEN)
        hp = read_hp(as_frame(img, 300, 200), Rect(100, 120, 190, 180))
        self.assertIsNotNone(hp)
        self.assertAlmostEqual(hp, 0.51, delta=0.11)

    def test_reads_a_full_bar(self):
        img = frame(300, 200)
        rect(img, 100, 106, 183, 111, GREEN)
        hp = read_hp(as_frame(img, 300, 200), Rect(100, 120, 190, 180))
        self.assertGreater(hp, 0.9)

    def test_no_bar_means_unknown(self):
        img = frame(300, 200)
        hp = read_hp(as_frame(img, 300, 200), Rect(100, 120, 190, 180))
        self.assertIsNone(hp, "a black frame must not read as full health")

    def test_a_red_critical_bar_reads_low(self):
        img = frame(300, 200)
        rect(img, 100, 106, 112, 111, (60, 60, 210))
        hp = read_hp(as_frame(img, 300, 200), Rect(100, 120, 190, 180))
        self.assertIsNotNone(hp, "a red bar must not read as unknown")
        self.assertLess(hp, 0.30)
        self.assertGreater(hp, 0.0)

    def test_tiny_box_is_ignored(self):
        img = frame(100, 100)
        self.assertIsNone(read_hp(as_frame(img, 100, 100), Rect(10, 40, 22, 60)))


class AmmoTest(unittest.TestCase):
    def setUp(self):
        self.layout = HudLayout(ammo=(Zone(0.1, 0.1, 0.10, 0.10),
                                      Zone(0.3, 0.1, 0.10, 0.10),
                                      Zone(0.5, 0.1, 0.10, 0.10)))
        self.reader = HudReader(self.layout)

    def test_two_of_three_pips(self):
        img = frame(100, 100)
        rect(img, 10, 10, 20, 20, WHITE)
        rect(img, 30, 10, 40, 20, WHITE)
        self.assertAlmostEqual(self.reader.read(img, None, 100, 100, assume_match=True).ammo, 2 / 3)

    def test_an_empty_corner_hud_is_unknown(self):
        # Zero and "not there" look the same; a false zero stops the bot from
        # firing, so the reader says it does not know.
        self.assertIsNone(self.reader.read(frame(100, 100), None, 100, 100, assume_match=True).ammo)


class SuperTest(unittest.TestCase):
    def test_ring_charge_is_the_lit_fraction(self):
        img = frame(200, 200)
        for i in range(18):                       # 18 of 24 sectors
            angle = -math.pi / 2 + 2 * math.pi * (i + 0.5) / 24
            x = int(100 + math.cos(angle) * 42)
            y = int(100 + math.sin(angle) * 42)
            rect(img, x - 1, y - 1, x + 2, y + 2, GOLD)
        charge = read_super(as_frame(img, 200, 200), Zone(0.25, 0.25, 0.5, 0.5))
        self.assertAlmostEqual(charge, 0.75, delta=0.12)

    def test_no_zone(self):
        self.assertIsNone(read_super(as_frame(frame(50, 50), 50, 50), None))


class ClockTest(unittest.TestCase):
    def test_reads_one_twenty_three(self):
        img = frame(240, 40)
        x = 10
        for ch in "1:23":
            x = glyph(img, x, 8, ch) + 5
        self.assertEqual(read_clock(as_frame(img, 240, 40), Zone(0, 0, 1, 1)), 83.0)

    def test_two_digit_clock(self):
        img = frame(160, 40)
        x = 10
        for ch in "07":
            x = glyph(img, x, 8, ch) + 5
        self.assertEqual(read_clock(as_frame(img, 160, 40), Zone(0, 0, 1, 1)), 7.0)

    def test_garbage_is_not_a_clock(self):
        img = frame(240, 40)
        rect(img, 0, 0, 240, 40, WHITE)
        self.assertIsNone(read_clock(as_frame(img, 240, 40), Zone(0, 0, 1, 1)))

    def test_empty_zone(self):
        self.assertIsNone(read_clock(as_frame(frame(100, 30), 100, 30), Zone(0, 0, 1, 1)))


class LayoutTest(unittest.TestCase):
    def test_default_layout_is_normalised(self):
        for zone in DEFAULT_LAYOUT.ammo:
            self.assertLess(zone.x + zone.w, 1.0)
        self.assertLess(DEFAULT_LAYOUT.clock.y + DEFAULT_LAYOUT.clock.h, 0.2)

    def test_unknown_layout_reads_nothing(self):
        hud = HudReader(HudLayout()).read(frame(100, 100), None, 100, 100,
                                          assume_match=True)
        self.assertIsNone(hud.ammo)
        self.assertIsNone(hud.super_charge)
        self.assertIsNone(hud.time_left)


class PipelineTest(unittest.TestCase):
    """The whole path: frame -> HUD -> world -> playstyle."""

    def test_the_loop_fills_the_world_from_the_frame(self):
        img = frame(300, 200)
        rect(img, 100, 106, 141, 111, GREEN)                  # half health
        rect(img, 6, 4, 21, 16, WHITE)                        # two ammo pips
        rect(img, 66, 4, 81, 16, WHITE)
        layout = HudLayout(ammo=(Zone(0.02, 0.02, 0.05, 0.06),
                                 Zone(0.22, 0.02, 0.05, 0.06),
                                 Zone(0.42, 0.02, 0.05, 0.06)))

        song = Playstyle(path="<hud>")
        song.code = compile(
            "persistent_data['hp'] = player_hp\n"
            "persistent_data['ammo'] = ammo\n"
            "movement = (0.0, 0.0)\n", "<hud>", "exec")

        class Source:
            def grab(self):
                return img

        class Detector:
            def detect(self, _frame_data):
                return [Detection(PLAYER, Rect(100, 120, 190, 180), 0.99)]

        bot = Bot(song, Source(), Detector(), hud_reader=HudReader(layout),
                  humanize=False)
        bot.step(now=0.0)

        self.assertAlmostEqual(bot.api.persistent["hp"], 0.51, delta=0.11)
        self.assertAlmostEqual(bot.api.persistent["ammo"], 2 / 3)
        self.assertEqual(bot.api.world.player_hp, bot.api.persistent["hp"])


class RetreatTest(unittest.TestCase):
    """The point of the HUD: a low bar in the frame makes the brain back off."""

    def test_universal_retreats_on_low_health_from_the_frame(self):
        width, height = 1280, 720
        buf = flat(width, height)
        full = int(80 * 0.92)
        hp_width = max(2, int(full * 0.12))
        fill_flat(buf, width, 640 - hp_width // 2, 580,
                  640 - hp_width // 2 + hp_width, 586, GREEN)

        class Source:
            def grab(self):
                return buf

        class Detector:
            def detect(self, _frame_data):
                return [Detection(PLAYER, Rect(600, 600, 680, 680), 0.99),
                        Detection(ENEMY, Rect(620, 480, 700, 560), 0.90)]

        song = load(UNIVERSAL)
        bot = Bot(song, Source(), Detector(), hud_reader=HudReader(),
                  brawlers_info={"bull": dict(BULL)}, humanize=False, mode="gem_grab")
        moves = [bot.step(now=i / 60.0) for i in range(20)]

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertAlmostEqual(bot.api.world.player_hp, 0.12, delta=0.07)
        self.assertGreater(sum(m[1] for m in moves), 0.0,
                           "low health must mean backing away, not pushing up")
        # The frame says 12%: the bot leaves, and keeps shooting what is in reach
        # while it leaves (a silent retreat just dies slower).
        self.assertGreater(bot.stats.actions, 0, "kiting is not a ceasefire")


class ClockCacheTest(unittest.TestCase):
    def probe(self, value, clock_every=5, frames=12, reset_after=None):
        """Read `frames` HUD frames and report which frames scanned the clock."""
        import vanta.core.hud as hud_mod

        scans, read = [], []
        original = hud_mod.read_clock

        def fake(frame, zone):
            scans.append(reader._frames)
            return value

        hud_mod.read_clock = fake
        try:
            reader = HudReader(HudLayout(), clock_every=clock_every)
            img = as_frame(frame(32, 32), 32, 32)
            for index in range(frames):
                read.append(reader.read(img, None, 32, 32,
                                        assume_match=True).time_left)
                if reset_after is not None and index + 1 == reset_after:
                    reader.reset()
        finally:
            hud_mod.read_clock = original
        return scans, read

    def test_the_clock_is_scanned_every_so_often_not_every_frame(self):
        # 1.8 ms per frame for a number that changes once a second.
        scans, read = self.probe(180.0)

        self.assertEqual(scans, [1, 6, 11], "three scans in twelve frames")
        self.assertEqual(read[0], 180.0, "the first frame still reads it")
        self.assertTrue(all(v == 180.0 for v in read))

    def test_an_unreadable_clock_is_retried_every_so_often_not_every_frame(self):
        # The 1080p capture has no match clock in its layout, so the read
        # kept failing and `_clock is None` retried it every frame: 1.8 ms
        # a frame for a `None`. It must retry on the same 0.5 s cadence.
        scans, read = self.probe(None)

        self.assertEqual(scans, [1, 6, 11], "three tries in twelve frames")
        self.assertTrue(all(v is None for v in read))

    def test_a_reset_reads_the_clock_again_on_the_next_frame(self):
        # A new session must not inherit the last one's clock, or its first
        # frames decide on a match that already ended.
        scans, _read = self.probe(180.0, frames=7, reset_after=6)
        self.assertEqual(scans, [1, 6, 1], "the scan after reset is immediate")


class OverheadTest(unittest.TestCase):
    """The real game draws health and ammo above the brawler's head."""

    def setUp(self):
        # Geometry taken from a 1297x780 default MuMu capture: a 70 px box, a
        # 71 px bar 10 px above the box, and three 22 px pips under it.
        self.img = frame(200, 200)
        self.box = Rect(65, 70, 135, 140)
        rect(self.img, 65, 60, 135, 66, GREEN)
        for i in range(3):
            left = 66 + i * 23
            rect(self.img, left, 74, left + 21, 80, GOLD)

    def test_full_bar_and_three_pips(self):
        hp, ammo = read_overhead(as_frame(self.img, 200, 200), self.box)
        self.assertAlmostEqual(hp, 1.0, delta=0.05)
        self.assertAlmostEqual(ammo, 1.0, delta=0.01)

    def test_half_health_is_half_the_bar(self):
        # The game leaves the dark track behind a wounded bar: the fill starts
        # at the sprite's left edge and only it shrinks.
        img = frame(200, 200)
        rect(img, 65, 60, 135, 66, TRACK)
        rect(img, 65, 60, 97, 66, GREEN)           # 32 px of a 70 px brawler
        hp, ammo = read_overhead(as_frame(img, 200, 200), self.box)
        self.assertAlmostEqual(hp, 0.50, delta=0.06)
        self.assertIsNone(ammo, "no pips, no guess")

    def test_one_dark_pip_is_two_thirds(self):
        img = frame(200, 200)
        rect(img, 65, 60, 135, 66, GREEN)
        for i in range(2):                        # third pip stays dark
            left = 66 + i * 23
            rect(img, left, 74, left + 21, 80, GOLD)
        hp, ammo = read_overhead(as_frame(img, 200, 200), self.box)
        self.assertAlmostEqual(hp, 1.0, delta=0.05)
        self.assertAlmostEqual(ammo, 2 / 3, delta=0.01)

    def test_one_lit_pip_is_a_third_not_an_empty_magazine(self):
        # Reading this as 0 stopped the bot from firing for nine seconds.
        img = frame(200, 200)
        rect(img, 65, 60, 135, 66, GREEN)
        rect(img, 66, 74, 87, 80, GOLD)
        hp, ammo = read_overhead(as_frame(img, 200, 200), self.box)
        self.assertAlmostEqual(hp, 1.0, delta=0.05)
        self.assertAlmostEqual(ammo, 1 / 3, delta=0.01)

    def test_a_bush_above_the_head_is_not_a_bar(self):
        img = frame(200, 200)
        rect(img, 40, 40, 160, 52, GREEN)         # wide, but no pips, not thick
        hp, ammo = read_overhead(as_frame(img, 200, 200), self.box)
        self.assertIsNone(hp)
        self.assertIsNone(ammo)

    def test_a_grey_background_is_not_an_empty_magazine(self):
        # A uniform grey map behind a full bar looks like three dark slots.
        # The slots are separated by darker gaps; the map is not.
        img = frame(200, 200)
        rect(img, 40, 60, 160, 88, (40, 40, 40))
        rect(img, 65, 60, 135, 66, GREEN)
        hp, ammo = read_overhead(as_frame(img, 200, 200), self.box)
        self.assertAlmostEqual(hp, 1.0, delta=0.05)
        self.assertIsNone(ammo, "a uniform grey band is not three slots")

    def test_a_bush_with_a_dark_band_is_not_a_bar(self):
        # The early return skipped the thickness guard and read the band as a
        # magazine. The guard now runs first.
        img = frame(200, 200)
        rect(img, 40, 40, 160, 52, GREEN)
        rect(img, 40, 53, 160, 62, (40, 40, 40))
        hp, ammo = read_overhead(as_frame(img, 200, 200), self.box)
        self.assertIsNone(hp)
        self.assertIsNone(ammo)

    def test_a_tall_bush_under_a_bar_is_not_a_magazine(self):
        # The numpy cap block reused `top` and `bottom`, so the thin-strip
        # guard below read nine rows and took a bush for a full bar with an
        # empty magazine. Numpy is the live frame type, so this was the path
        # a real session used.
        try:
            import numpy as np
        except ImportError:
            self.skipTest("needs numpy")
        img = np.zeros((400, 400, 3), dtype=np.uint8)
        img[248:254, 165:230] = GREEN            # the bar's 65 px fill
        img[248:254, 230:235] = TRACK            # and its 5 px track
        img[254:320, 165:230] = GREEN            # a tall bush under it
        hp, ammo = read_overhead(as_frame(img, 400, 400),
                                 Rect(165, 270, 235, 340))
        self.assertIsNone(hp, "a bush is not a near-full bar")
        self.assertIsNone(ammo)

    def test_the_calibration_capture_reads_full(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("opencv not installed")
        image = cv2.imread(os.path.join(HERE, "..", "docs", "calibration",
                                        "mumu-default.webp"), cv2.IMREAD_COLOR)
        if image is None:
            self.skipTest("capture not present")
        hp, ammo = read_overhead(as_frame(image, image.shape[1], image.shape[0]),
                                 Rect(623, 389, 693, 459))
        self.assertAlmostEqual(hp, 1.0, delta=0.05)
        self.assertAlmostEqual(ammo, 1.0, delta=0.01)

    def test_an_empty_magazine_is_zero_not_unknown(self):
        # Three dark slots under the bar are the game saying 0/3. Returning
        # None there made a real-device bot keep tapping with nothing to fire.
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.ammo = 0.0
        hud = SimHud(det)
        buf = hud.grab()
        cx, cy = det.player
        read = HudReader().read(buf, Rect(cx - 23, cy - 23, cx + 23, cy + 23),
                                hud.width, hud.height, assume_match=True)
        self.assertEqual(read.ammo, 0.0)
        self.assertAlmostEqual(read.hp, 1.0, delta=0.05)

    def test_enemy_bars_follow_the_box_when_the_order_changes(self):
        # The detector sorts by score, so two enemies swap places between
        # frames. Caching by index handed one enemy's bar to the other.
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.enemy_hp = [0.5, 1.0]
        hud = SimHud(det)
        buf = hud.grab()
        boxes = [Rect(e[0] - 22, e[1] - 22, e[0] + 22, e[1] + 22) for e in det.enemies]
        reader = HudReader()
        reader.read(buf, None, hud.width, hud.height, enemies=boxes,
                    assume_match=True)
        swapped = reader.read(buf, None, hud.width, hud.height,
                              enemies=[boxes[1], boxes[0]], assume_match=True)
        self.assertAlmostEqual(swapped.enemy_hp[0], 1.0, delta=0.08)
        self.assertAlmostEqual(swapped.enemy_hp[1], 0.5, delta=0.08)

    def test_an_absent_enemy_does_not_leave_its_health_behind(self):
        # The cache is keyed by position. If it survives a frame with no
        # enemies, the next one to stand there inherits a dead brawler's bar.
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.enemy_hp = [0.5, 1.0]
        hud = SimHud(det)
        buf = hud.grab()
        boxes = [Rect(e[0] - 22, e[1] - 22, e[0] + 22, e[1] + 22) for e in det.enemies]
        reader = HudReader()
        first = reader.read(buf, None, hud.width, hud.height, enemies=boxes,
                    assume_match=True)
        self.assertAlmostEqual(first.enemy_hp[0], 0.5, delta=0.08)

        empty = reader.read(buf, None, hud.width, hud.height, enemies=[],
                            assume_match=True)
        self.assertEqual(empty.enemy_hp, [])

        det.enemy_hp = [1.0, 1.0]
        buf = hud.grab()
        again = reader.read(buf, None, hud.width, hud.height,
                            enemies=[boxes[0]], assume_match=True)
        self.assertAlmostEqual(again.enemy_hp[0], 1.0, delta=0.08)

    def test_enemy_bars_are_read_in_order(self):
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.enemy_hp = [0.5, 1.0]
        hud = SimHud(det)
        buf = hud.grab()
        boxes = [Rect(e[0] - 22, e[1] - 22, e[0] + 22, e[1] + 22) for e in det.enemies]
        read = HudReader().read(buf, None, hud.width, hud.height, enemies=boxes,
                                assume_match=True)
        self.assertEqual(len(read.enemy_hp), 2)
        self.assertAlmostEqual(read.enemy_hp[0], 0.5, delta=0.08)
        self.assertAlmostEqual(read.enemy_hp[1], 1.0, delta=0.05)

    def test_numpy_frames_read_the_same_as_a_bytearray(self):
        # mss hands over numpy; the sim hands over a bytearray. The fast path
        # must not change a single number.
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not installed")
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.hp, det.ammo = 0.6, 1.0
        hud = SimHud(det)
        buf = hud.grab()
        cx, cy = det.player
        box = Rect(cx - 23, cy - 23, cx + 23, cy + 23)
        array = np.frombuffer(buf, dtype=np.uint8).reshape(hud.height, hud.width, 3)
        flat_read = read_overhead(as_frame(buf, hud.width, hud.height), box)
        numpy_read = read_overhead(as_frame(array, hud.width, hud.height), box)
        self.assertEqual(flat_read[0], numpy_read[0])
        self.assertAlmostEqual(flat_read[1], numpy_read[1], delta=0.001)

    def test_fast_paths_agree_with_every_health_and_ammo_state(self):
        """Every sampled bar and pip row, not just one 0.6 frame.

        The bytearray and numpy paths are the ones the simulator and the
        bench use; the scalar path is only a fallback for short lists.
        """
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not installed")
        from vanta.core.hud import read_ammo
        from vanta.core.sim import SimDetector, SimHud

        for hp in (0.1, 0.37, 0.6, 1.0):
            for ammo in (0.0, 1.0, 2.0, 3.0):
                det = SimDetector("gem_grab")
                det.hp, det.ammo = hp, ammo
                hud = SimHud(det)
                buf = hud.grab()
                cx, cy = det.player
                box = Rect(cx - 23, cy - 23, cx + 23, cy + 23)
                array = np.frombuffer(buf, dtype=np.uint8).reshape(
                    hud.height, hud.width, 3)
                flat = as_frame(buf, hud.width, hud.height)
                numpy = as_frame(array, hud.width, hud.height)
                flat_read = read_overhead(flat, box)
                numpy_read = read_overhead(numpy, box)
                self.assertEqual(flat_read, numpy_read, (hp, ammo))
                self.assertAlmostEqual(read_ammo(flat, DEFAULT_LAYOUT.ammo),
                                       read_ammo(numpy, DEFAULT_LAYOUT.ammo),
                                       delta=0.001)

    def test_the_simulator_hud_matches_the_reader(self):
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.hp, det.ammo = 0.5, 2.0
        hud = SimHud(det)
        buf = hud.grab()
        cx, cy = det.player
        box = Rect(cx - 23, cy - 23, cx + 23, cy + 23)
        read = HudReader().read(buf, box, hud.width, hud.height,
                                assume_match=True)
        self.assertAlmostEqual(read.hp, 0.5, delta=0.08)
        self.assertAlmostEqual(read.ammo, 2 / 3, delta=0.05)

    def test_a_static_simulator_super_and_clock_survive_repeated_grabs(self):
        # The fake HUD skips repainting a clock and a ring that did not change;
        # anything else clearing those zones would erode them frame by frame.
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.super_charge = 0.5
        det.clock = 123.0
        hud = SimHud(det)
        # The player HUD clear intersects the clock near the top and the super
        # ring near the bottom-right; both must invalidate their cached draw.
        for position in ((640.0, 600.0), (1190.0, 560.0), (600.0, 100.0)):
            det.player = [position[0], position[1]]
            for _ in range(3):
                frame = as_frame(hud.grab(), hud.width, hud.height)
                self.assertAlmostEqual(read_super(frame, hud.layout.super), 0.5,
                                       delta=0.09)
                self.assertEqual(read_clock(frame, hud.layout.clock), 123.0)

        det.clock = 122.0
        frame = as_frame(hud.grab(), hud.width, hud.height)
        self.assertEqual(read_clock(frame, hud.layout.clock), 122.0)


class HoldTest(unittest.TestCase):
    """A field that is unreadable for a moment is held, then unknown again."""

    def setUp(self):
        from vanta.core.sim import SimDetector, SimHud

        self.det = SimDetector("gem_grab")
        self.hud = SimHud(self.det)
        self.buf = self.hud.grab()
        cx, cy = self.det.player
        self.box = Rect(cx - 23, cy - 23, cx + 23, cy + 23)

    def erased(self):
        """The frame with the bar over the player painted out.

        It is the same rectangle the reader scans for the bar, so this is
        exactly "the bar is not readable this frame": the sprite is still
        there, which is what an effect over the HUD looks like.
        """
        buf = bytearray(self.hud.grab())
        cx = self.det.player[0]
        top = int(self.box.y1 - max(12.0, self.box.height * 1.45))
        bottom = int(self.box.y1 - 2)
        width = self.hud.width
        for y in range(max(0, top), min(self.hud.height, bottom + 1)):
            left = max(0, int(cx - 40))
            right = min(width, int(cx + 40))
            start = (y * width + left) * 3
            end = (y * width + right) * 3
            buf[start:end] = bytes(end - start)
        return buf

    def test_one_unreadable_frame_keeps_the_value_and_says_it_is_stale(self):
        reader = HudReader()
        first = reader.read(self.buf, self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        self.assertAlmostEqual(first.hp, 1.0, delta=0.05)
        self.assertEqual(first.stale, (), "a readable frame is fresh")
        held = reader.read(self.erased(), self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        self.assertAlmostEqual(held.hp, first.hp, delta=0.02)
        self.assertIn("hp", held.stale)
        self.assertIsNotNone(held.ammo, "an unreadable bar is not an empty magazine")
        self.assertEqual(reader.held_frames >= 1, True)

    def test_the_hold_ends_and_the_field_is_unknown_again(self):
        reader = HudReader(hold=2)
        reader.read(self.buf, self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        erased = self.erased()
        for _ in range(2):
            held = reader.read(erased, self.box, self.hud.width, self.hud.height,
                               assume_match=True)
            self.assertIn("hp", held.stale)
        after = reader.read(erased, self.box, self.hud.width, self.hud.height,
                            assume_match=True)
        self.assertIsNone(after.hp, "the hold must not outlive itself")
        self.assertNotIn("hp", after.stale)

    def test_a_readable_frame_clears_the_stale_flag(self):
        reader = HudReader()
        reader.read(self.buf, self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        reader.read(self.erased(), self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        fresh = reader.read(self.buf, self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        self.assertEqual(fresh.stale, ())
        self.assertAlmostEqual(fresh.hp, 1.0, delta=0.05)

    def test_a_lost_player_is_never_held_alive(self):
        # The stage manager decides a match is over from the player box, so a
        # held hp for a body that is not on screen would outlive it.
        reader = HudReader()
        reader.read(self.buf, self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        reader.read(self.erased(), self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        gone = reader.read(self.buf, None, self.hud.width, self.hud.height,
                           assume_match=True)
        self.assertIsNone(gone.hp)
        self.assertNotIn("hp", gone.stale)

    def test_reset_forgets_a_hold(self):
        reader = HudReader()
        reader.read(self.buf, self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        reader.read(self.erased(), self.box, self.hud.width, self.hud.height,
                    assume_match=True)
        reader.reset()
        self.assertEqual(reader.stale, ())
        self.assertEqual(reader.held_frames, 0)


class ProbeTest(unittest.TestCase):
    def test_reads_a_rendered_frame_end_to_end(self):
        # Render a real frame, write it as a PNG, read it back the way a
        # screenshot from an emulator is read: OpenCV when it is installed,
        # Pillow when it is not.
        try:
            import cv2  # noqa: F401
        except ImportError:
            try:
                import PIL  # noqa: F401
            except ImportError:
                self.skipTest("neither opencv nor Pillow installed")
        from vanta.core.recorder import _rows, write_png
        from vanta.core.sim import SimDetector, SimHud

        det = SimDetector("gem_grab")
        det.hp, det.ammo, det.super_charge = 0.5, 2.0, 0.5
        rows, width, height = _rows(SimHud(det).grab(), 1280, 720)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "shot.png")
            write_png(path, rows, width, height)
            values = probe(path, [617, 577, 663, 623])

        self.assertAlmostEqual(values["ammo"], 2.0 / 3.0, delta=0.02)
        self.assertEqual(ammo_text(values["ammo"]), "2/3")
        self.assertAlmostEqual(values["hp"], 0.5, delta=0.08)
        self.assertAlmostEqual(values["super"], 0.5, delta=0.1)
        self.assertAlmostEqual(values["clock"], 210.0, delta=0.5)  # Gem Grab's 3:30


if __name__ == "__main__":
    unittest.main()
