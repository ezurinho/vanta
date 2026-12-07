import math
import unittest

from vanta.core.geometry import Rect
from vanta.core.hud import Hud
from vanta.core.loop import Bot, LoopStats, frame_size
from vanta.core.sandbox import Playstyle
from vanta.core.vision import ENEMY, PLAYER, Detection


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Source:
    def __init__(self):
        self.n = 0

    def grab(self):
        self.n += 1
        return None


class Detector:
    def __init__(self):
        self.n = 0

    def detect(self, frame):
        self.n += 1
        return []


class Device:
    def __init__(self):
        self.moves = []
        self.taps = 0
        self.taps_at = []
        self.abilities = 0
        self.angles = []

    def move(self, origin, movement, radius=100.0):
        self.moves.append(movement)

    def tap(self, x, y):
        self.taps += 1
        self.taps_at.append((x, y))

    def ability(self, center, angle=None, rng=None, reach=120.0):
        self.abilities += 1
        self.angles.append(angle)


def playstyle(code: str) -> Playstyle:
    song = Playstyle(path="<test>")
    song.code = compile(code, "<test>", "exec")
    return song


MEMORY = """
persistent_data["n"] = persistent_data.get("n", 0) + 1
movement = (10.0, 0.0)
"""

ATTACKER = """
movement = (0.0, 0.0)
attack()
"""


def make_bot(code, clock):
    return Bot(playstyle(code), Source(), Detector(), Device(),
               brawlers_info={"bull": {"attack_range": 341, "safe_range": 210, "super_range": 704}},
               humanize=False, clock=clock)


class ButtonTest(unittest.TestCase):
    def test_buttons_can_come_from_the_arena(self):
        # A real device has its own layout; hardcoding Pyla's resolution means
        # the bot taps empty screen on anything else.
        clock = Clock()
        bot = Bot(playstyle(ATTACKER), Source(), Detector(), Device(),
                  brawlers_info={"bull": {"attack_range": 341, "safe_range": 210,
                                          "super_range": 704}},
                  humanize=False, clock=clock,
                  arena={"buttons": {"attack": (11, 22)}})
        bot.step(now=0.0)
        self.assertEqual(bot.device.taps_at[-1], (11, 22))

    def test_the_default_attack_button_keeps_pylas_place(self):
        bot = Bot(playstyle("movement = (0, 0)"), Source(), Detector(), Device(),
                  humanize=False, clock=Clock())
        self.assertEqual(bot.buttons["attack"],
                         (bot.origin[0] + 900, bot.origin[1] - 300))


class ExplodingDevice(Device):
    def __init__(self):
        super().__init__()
        self.boom = True

    def move(self, origin, movement, radius=100.0):
        if self.boom:
            raise OSError("adb: device offline")
        return super().move(origin, movement, radius)


class DeviceErrorTest(unittest.TestCase):
    def test_a_dead_adb_does_not_kill_the_loop(self):
        clock = Clock()
        device = ExplodingDevice()
        bot = Bot(playstyle(ATTACKER), Source(), Detector(), device,
                  humanize=False, clock=clock)

        bot.step(now=0.0)                       # must not raise
        self.assertEqual(bot.stats.device_errors, 1)
        self.assertIn("offline", bot.stats.last_device_error)

        device.boom = False
        clock.t = 2.0                # past the attack cooldown, so a fresh shot
        bot.step(now=clock.t)
        self.assertEqual(bot.stats.frames, 2)
        self.assertEqual(bot.device.taps, 1, "the lost tap is not replayed")


class StateTest(unittest.TestCase):
    def test_a_zero_length_frame_does_not_make_fps_zero(self):
        # Windows can hand back the same monotonic tick for two fast frames.
        # The stats floor keeps the reading finite instead of dividing by 0.
        stats = LoopStats()
        stats.record(0.0)
        stats.record(0.0)
        self.assertEqual(stats.frames, 2)
        self.assertGreater(stats.fps, 1.0)
        self.assertLess(stats.fps, 1e6)

    def test_playstyle_memory_survives_frames(self):
        # The API used to be rebuilt every frame, so this counter reset to 1
        # forever and every cooldown inside a playstyle was dead.
        clock = Clock()
        bot = make_bot(MEMORY, clock)
        for i in range(5):
            clock.t = i * 0.016
            bot.step(now=clock.t)
        self.assertEqual(bot.api.persistent["n"], 5)
        self.assertEqual(len(bot.device.moves), 5)
        self.assertEqual(bot.device.moves[-1], (10.0, 0.0))

    def test_frames_are_counted(self):
        clock = Clock()
        bot = make_bot(MEMORY, clock)
        bot.step(now=0.0)
        bot.step(now=0.02)
        self.assertEqual(bot.stats.frames, 2)
        self.assertEqual(bot.stats.exceptions, 0)

    def test_fps_uses_wall_time_not_the_bench_clock(self):
        # The bench passes game seconds (0, 1/60, ...); measuring those against
        # time.monotonic() produced a delta of decades and an fps of ~zero.
        clock = Clock()
        bot = make_bot(MEMORY, clock)
        bot.step(now=0.0)
        bot.step(now=1 / 60.0)
        self.assertGreater(bot.stats.fps, 1.0)
        self.assertLess(bot.stats.fps, 1e6)


class ActionTest(unittest.TestCase):
    def test_attacks_are_rate_limited_on_the_device(self):
        clock = Clock()
        bot = make_bot(ATTACKER, clock)
        # 12 frames at 60 fps = 0.18 s of virtual time.
        for i in range(12):
            clock.t = i / 60.0
            bot.step(now=clock.t)
        self.assertEqual(bot.device.taps, 1, "only one attack per 0.5 s")

        for i in range(12, 40):
            clock.t = i / 60.0
            bot.step(now=clock.t)
        self.assertEqual(bot.device.taps, 2, "the second window allows one more")

    def test_without_a_device_nothing_is_lost(self):
        clock = Clock()
        bot = make_bot(ATTACKER, clock)
        bot.device = None
        for i in range(30):
            clock.t = i / 60.0
            bot.step(now=clock.t)
        self.assertGreaterEqual(bot.stats.actions, 1)


class AimTest(unittest.TestCase):
    AIMED = """
movement = (0.0, 0.0)
attack(x=10.0, y=0.0, relative=True)
"""

    def test_the_lead_point_reaches_the_device(self):
        # The playstyle picks a point; before this the dispatcher tapped a fixed
        # spot and every shot went wherever the bot happened to be walking.
        clock = Clock()
        bot = make_bot(self.AIMED, clock)
        bot.step(now=0.0)
        self.assertEqual(bot.device.taps, 0)
        self.assertEqual(bot.device.abilities, 1)
        self.assertAlmostEqual(bot.device.angles[-1], 0.0, places=6)

    def test_a_plain_attack_is_still_a_tap(self):
        clock = Clock()
        bot = make_bot(ATTACKER, clock)
        bot.step(now=0.0)
        self.assertEqual(bot.device.taps, 1)
        self.assertEqual(bot.device.abilities, 0)


class SuperAimTest(unittest.TestCase):
    AIMED = """
movement = (0.0, 0.0)
use_super(x=0.0, y=10.0, relative=True)
"""

    def test_an_aimed_super_reaches_the_device(self):
        # The brain picks a point for the super; the dispatcher used to drop it
        # and every super fired in the walk direction.
        clock = Clock()
        bot = make_bot(self.AIMED, clock)
        bot.step(now=0.0)
        self.assertEqual(bot.device.abilities, 1)
        self.assertAlmostEqual(bot.device.angles[-1], math.pi / 2, places=6)

    def test_a_plain_super_is_still_a_tap(self):
        clock = Clock()
        bot = Bot(playstyle("movement = (0, 0)\nuse_super()"), Source(),
                  Detector(), Device(), humanize=False, clock=clock)
        bot.step(now=0.0)
        self.assertEqual(bot.device.abilities, 1)
        self.assertIsNone(bot.device.angles[-1])


class SuperGateTest(unittest.TestCase):
    SPAM = """
movement = (0.0, 0.0)
use_super()
"""

    def test_the_queue_limits_a_super_per_window(self):
        # The playstyle may ask every frame; the device must not fire every frame.
        clock = Clock()
        bot = make_bot(self.SPAM, clock)
        for i in range(60):
            clock.t = i / 60.0
            bot.step(now=clock.t)
        self.assertEqual(bot.device.abilities, 1, "one super per 1.2 s window")


class HudTest(unittest.TestCase):
    class Stub:
        def __init__(self, charge):
            self.charge = charge

        def read(self, frame, player, width, height, enemies=None, stage=None,
                 clock_only=False, **kwargs):
            return Hud(hp=0.9, ammo=2.0, super_charge=self.charge, time_left=90.0)

    def test_a_charged_ring_arms_the_super(self):
        clock = Clock()
        bot = Bot(playstyle(MEMORY), Source(), Detector(), Device(), humanize=False,
                  clock=clock, hud_reader=self.Stub(1.0))
        bot.step(now=0.0)
        self.assertTrue(bot.actions["super_ready"])

    def test_a_half_ring_does_not(self):
        clock = Clock()
        bot = Bot(playstyle(MEMORY), Source(), Detector(), Device(), humanize=False,
                  clock=clock, hud_reader=self.Stub(0.4))
        bot.step(now=0.0)
        self.assertFalse(bot.actions["super_ready"])

    def test_a_bad_hud_frame_degrades_to_unknown(self):
        class Broken:
            def read(self, *args, **kwargs):
                raise RuntimeError("bad frame")

        clock = Clock()
        bot = Bot(playstyle(MEMORY), Source(), Detector(), Device(), humanize=False,
                  clock=clock, hud_reader=Broken())
        movement = bot.step(now=0.0)
        self.assertEqual(movement, (10.0, 0.0), "the playstyle still gets a frame")
        self.assertEqual(bot.stats.frames, 1)
        self.assertEqual(bot.stats.hud_errors, 1)
        self.assertIn("bad frame", bot.stats.last_hud_error)
        self.assertIsNone(bot.api.world.player_hp)
        self.assertIsNone(bot.api.time_left)
        self.assertFalse(bot.actions["super_ready"], "a failed read cannot keep a stale super")

    def test_the_last_hud_is_kept_and_a_failed_read_clears_it(self):
        # The field dims a number that was served from the HUD's hold, so the
        # bot has to keep the last result and drop it when the read fails.
        class Held:
            def read(self, *args, **kwargs):
                return Hud(hp=0.9, ammo=1.0, super_charge=0.0, time_left=80.0,
                           stale=("hp",))

        class Broken:
            def read(self, *args, **kwargs):
                raise RuntimeError("bad frame")

        bot = Bot(playstyle(MEMORY), Source(), Detector(), Device(),
                  humanize=False, clock=Clock(), hud_reader=Held())
        bot.step(now=0.0)
        self.assertIn("hp", bot.last_hud.stale)

        bot.hud = Broken()
        bot.step(now=0.1)
        self.assertIsNone(bot.last_hud, "a failed read leaves nothing to hold")

    def test_an_unknown_ring_clears_a_previous_super(self):
        class Mutable:
            charge = 1.0

            def read(self, *args, **kwargs):
                return Hud(hp=0.9, ammo=2.0, super_charge=self.charge, time_left=90.0)

        reader = Mutable()
        clock = Clock()
        bot = Bot(playstyle(MEMORY), Source(), Detector(), Device(), humanize=False,
                  clock=clock, hud_reader=reader)
        bot.step(now=0.0)
        self.assertTrue(bot.actions["super_ready"])
        reader.charge = None
        bot.step(now=0.1)
        self.assertFalse(bot.actions["super_ready"],
                         "an unknown ring is not a charged one")


class EnemyTrackTest(unittest.TestCase):
    class Mover:
        def __init__(self):
            self.i = 0

        def detect(self, frame):
            self.i += 1
            x = 300 + self.i * 20
            return [Detection(PLAYER, Rect(600, 600, 680, 680), 0.99),
                    Detection(ENEMY, Rect(x, 300, x + 40, 340), 0.9)]

    def test_the_aim_gets_a_real_velocity(self):
        clock = Clock()
        bot = Bot(playstyle(MEMORY), Source(), self.Mover(), Device(), humanize=False,
                  clock=clock)
        bot.step(now=0.0)
        bot.step(now=0.1)
        self.assertEqual(len(bot.actions["enemy_history"]), 2)
        vx, vy = bot.api.globals()["compute_enemy_movement"]((0, 0), (0, 0))
        self.assertGreater(vx, 100.0)
        self.assertAlmostEqual(vy, 0.0, places=6)

    class Vanisher:
        def __init__(self):
            self.i = 0

        def detect(self, frame):
            self.i += 1
            out = [Detection(PLAYER, Rect(600, 600, 680, 680), 0.99)]
            if self.i == 1:
                out.append(Detection(ENEMY, Rect(300, 300, 340, 340), 0.9))
            return out

    def test_a_lost_body_is_memory_and_never_the_aim(self):
        clock = Clock()
        bot = Bot(playstyle(MEMORY), Source(), self.Vanisher(), Device(),
                  humanize=False, clock=clock)
        bot.step(now=0.0)
        bot.step(now=0.1)
        self.assertEqual(bot.actions["enemy_history"], [],
                         "leading a body behind a bush aims at empty ground")
        self.assertEqual(bot.actions["enemy_tracks"], [])
        self.assertEqual(len(bot.actions["enemy_memory"]), 1)
        vx, vy = bot.api.globals()["compute_enemy_movement"]((320, 320), (680, 680))
        self.assertEqual((vx, vy), (0.0, 0.0))


class MatchEndTest(unittest.TestCase):
    """A finished match may not seed the next one."""

    class Reader:
        def __init__(self):
            self.resets = 0

        def read(self, *args, **kwargs):
            return Hud(hp=0.9, ammo=2.0, super_charge=1.0, time_left=90.0)

        def reset(self):
            self.resets += 1

    class OnePlayer:
        """A player on the first frame, then a menu: the match ends."""

        def __init__(self):
            self.calls = 0

        def detect(self, frame):
            self.calls += 1
            if self.calls == 1:
                return [Detection(PLAYER, Rect(600, 600, 680, 680), 0.99)]
            return []

    class ClockReader:
        """A match clock that keeps running while the player is dead."""

        def __init__(self):
            self.clock = 200.0

        def read(self, *args, **kwargs):
            if kwargs.get("clock_only"):
                self.clock -= 1.0
            return Hud(hp=0.9, ammo=2.0, super_charge=0.0,
                       time_left=self.clock)

        def reset(self):
            pass

    class Respawn:
        """A player, then a seven-frame absence, then the player again."""

        def __init__(self):
            self.calls = 0

        def detect(self, frame):
            self.calls += 1
            if 2 <= self.calls <= 8:
                return []
            return [Detection(PLAYER, Rect(600, 600, 680, 680), 0.99)]

    def test_a_respawn_keeps_its_clock_so_auto_is_not_rearmed(self):
        # leave_after=3 drops the stage out of MATCH while the bar is hidden;
        # the clock probe has to survive that, or every death looks like a
        # result and the next match re-resolves its mode.
        from vanta.core.stage import StageManager

        bot = Bot(playstyle(MEMORY), Source(), self.Respawn(), Device(),
                  humanize=False, clock=Clock(), hud_reader=self.ClockReader())
        bot.stage = StageManager(lobby_after=12, leave_after=3)
        bot._auto_mode = True
        bot.mode = "auto"
        for index in range(9):
            bot.step(now=index * 0.1)
            if 2 <= bot.detector.calls <= 8:
                self.assertFalse(bot._awaiting_match,
                                 "a respawn is not a result")
        self.assertFalse(bot._awaiting_match)
        self.assertEqual(bot.mode, "auto",
                         "the mode is fixed for this match, not re-resolved")

    def test_the_end_of_a_match_clears_the_hud_holds(self):
        from vanta.core.stage import Stage, StageManager

        bot = Bot(playstyle(MEMORY), Source(), self.OnePlayer(), Device(),
                  humanize=False, clock=Clock(), hud_reader=self.Reader())
        bot.stage = StageManager(lobby_after=1, leave_after=1)
        bot.step(now=0.0)
        self.assertEqual(bot.stage.stage, Stage.MATCH)
        bot.step(now=0.1)
        self.assertNotEqual(bot.stage.stage, Stage.MATCH)
        self.assertEqual(bot.hud.resets, 1)
        self.assertIsNone(bot.last_hud)
        self.assertFalse(bot.actions["super_ready"])


class StageGateTest(unittest.TestCase):
    def test_playstyle_does_not_run_outside_a_match(self):
        from vanta.core.stage import StageManager
        clock = Clock()
        bot = make_bot(MEMORY, clock)
        bot.stage = StageManager(lobby_after=1)
        movement = bot.step(now=0.0)  # no player detected
        self.assertEqual(movement, (0.0, 0.0))
        self.assertEqual(bot.playstyle.frames, 0)

    def test_logger_writes_a_frame(self):
        import tempfile

        from vanta.core.logger import MatchLogger, read
        with tempfile.TemporaryDirectory() as tmp:
            clock = Clock()
            bot = make_bot(MEMORY, clock)
            with MatchLogger(tmp, prefix="t") as log:
                bot.logger = log
                bot.step(now=0.0)
                path = log.path
            frames = list(read(path))
            self.assertEqual(len(frames), 1)
            self.assertEqual(frames[0]["move"], [10.0, 0.0])


class SizeTest(unittest.TestCase):
    def test_frame_size_fallback(self):
        self.assertEqual(frame_size(None), (1280, 720))

    def test_frame_size_from_shape(self):
        class Frame:
            shape = (1080, 1920, 3)
        self.assertEqual(frame_size(Frame()), (1920, 1080))


if __name__ == "__main__":
    unittest.main()
