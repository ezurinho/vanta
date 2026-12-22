"""The live world must see the player the proof already sees.

`BarDetector`'s incremental stripe scan can miss a live 720p frame while the
match proof's full scan finds the bar.  That split made the brain mute: the
HUD proved a match, the world had no player, and the playstyle proposed no
move.  These tests pin one source of truth on real match frames.
"""
from __future__ import annotations

import glob
import math
import os
import unittest

from tests.test_live import run_route
from vanta.core.live import ImageSource
from vanta.core.stage import Stage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOW_PLAYER = os.path.join(ROOT, "captures", "match",
                          "042-live-low-player.png")
# A real far enemy bar: the red "0%" bar in the top-left corner of the
# low-player frame is the HUD, not a body, so it cannot be the target here.
FAR_ENEMY = os.path.join(ROOT, "captures", "match",
                         "039-20261209-072950-568.png")
MATCH_FRAMES = sorted(glob.glob(os.path.join(ROOT, "captures", "match",
                                             "*.png")))


class LivePlayerTest(unittest.TestCase):
    def test_the_low_player_live_frame_finds_the_player_and_moves(self):
        if not os.path.exists(LOW_PLAYER):
            self.skipTest("missing the live low-player frame")
        bot, shadow, summary = run_route(ImageSource(LOW_PLAYER), seconds=0.8)
        world = bot.api.world
        self.assertIsNotNone(world.player, "the proof's bar is the player")
        self.assertAlmostEqual(world.player_hp, 1.0, delta=0.03)
        self.assertEqual(bot.stage.stage, Stage.MATCH)
        self.assertGreater(shadow.moves, 0, "the brain proposes movement")

    def test_the_far_enemy_is_approached_without_firing(self):
        if not os.path.exists(FAR_ENEMY):
            self.skipTest("missing the far-enemy frame")
        bot, shadow, _summary = run_route(ImageSource(FAR_ENEMY), seconds=0.6)
        world = bot.api.world
        self.assertTrue(world.enemies, "the frame has an enemy bar")
        me = world.player_pos
        enemy = world.enemies[0].center
        gap = math.hypot(enemy[0] - me[0], enemy[1] - me[1])
        self.assertGreater(gap, 5.68 * world.tile_px,
                           "the enemy starts out of the Bull's range")
        self.assertGreater(shadow.moves, 0, "it approaches, not stands still")
        abilities = [c for c in shadow.commands if c.startswith("ability")]
        self.assertEqual(abilities, [], "no shot from out of range")

    def test_every_saved_match_frame_finds_the_player(self):
        if not MATCH_FRAMES:
            self.skipTest("missing match frames")
        for path in MATCH_FRAMES:
            bot, _shadow, _summary = run_route(ImageSource(path), seconds=0.4)
            self.assertIsNotNone(bot.api.world.player,
                                 "no player on %s" % os.path.basename(path))
