"""One playstyle, many modes: the point of the mode layer."""
import os
import unittest

from vanta.core.api import PlaystyleAPI
from vanta.core.geometry import Rect
from vanta.core.sandbox import load
from vanta.core.world import World

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSAL = os.path.join(HERE, "..", "playstyles", "universal.pyla")
BALL = os.path.join(HERE, "..", "playstyles", "ball_hawk.pyla")

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}


class Rec:
    def __init__(self, super_ready=False, gadget_ready=False):
        self.attacks = 0
        self.supers = 0
        self.gadgets = 0
        self.super_ready = super_ready
        self.gadget_ready = gadget_ready

    def actions(self, mode_id):
        return {
            "brawler": "bull",
            "gadget_ready": self.gadget_ready, "super_ready": self.super_ready,
            "hypercharge_ready": False,
            "attack": lambda *a, **k: setattr(self, "attacks", self.attacks + 1),
            "super": lambda *a, **k: setattr(self, "supers", self.supers + 1),
            "gadget": lambda *a, **k: setattr(self, "gadgets", self.gadgets + 1),
            "hypercharge": lambda *a, **k: None,
            "enemy_goal_center": (640.0, 23.0),
            "enemy_goal": (540, 0, 740, 46),
            "own_goal": (540, 674, 740, 720),
        }


def world(**kw):
    w = World(width=1280, height=720)
    w.player = Rect(600, 600, 680, 680)
    for key, value in kw.items():
        setattr(w, key, value)
    return w


def play(w, mode_id, frames=1, super_ready=False, time_left=None):
    rec = Rec(super_ready)
    song = load(UNIVERSAL)
    api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions(mode_id), mode=mode_id)
    api.time_left = time_left
    moves = []
    for _ in range(frames):
        moves.append(song.run(api.globals()))
    return song, rec, moves


class EveryModeRunsTest(unittest.TestCase):
    def test_no_exceptions_in_any_mode(self):
        modes = ["gem_grab", "brawl_ball", "heist", "hot_zone", "bounty",
                 "knockout", "showdown_solo", "wipeout", "basket_brawl"]
        for mode_id in modes:
            with self.subTest(mode=mode_id):
                w = world(ball=(900.0, 400.0), enemies=[Rect(900, 200, 980, 280)])
                song, rec, moves = play(w, mode_id, 40)
                self.assertEqual(song.exceptions, 0, "%s: %s" % (mode_id, song.last_error))
                for mv in moves:
                    self.assertEqual(len(mv), 2)


class EnemyHealthTest(unittest.TestCase):
    def test_focuses_the_weakened_enemy_even_when_another_is_closer(self):
        # Full enemy 140 px up, wounded one 170 px left: the kill is worth
        # the extra pixels, and only the health bar can say which is which.
        w = world(enemies=[Rect(600, 460, 680, 540), Rect(430, 600, 510, 680)],
                  enemy_hp=[1.0, 0.1], player_hp=0.9)
        shots = []
        actions = Rec().actions("gem_grab")
        actions["attack"] = lambda **k: shots.append(k)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, actions, mode="gem_grab")
        song.run(api.globals())

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(shots, "a weakened enemy in reach is a kill")
        self.assertLess(shots[0]["x"], 0.0, "aim at the wounded enemy on the left")


class FocusCoverTest(unittest.TestCase):
    def test_focus_skips_a_weakened_enemy_behind_a_wall(self):
        # Wounded behind cover on the left, full in the open above: aiming at
        # the wounded one meant zero shots, because the wall stops them.
        w = world(enemies=[Rect(600, 460, 680, 540), Rect(430, 600, 510, 680)],
                  enemy_hp=[1.0, 0.1], player_hp=0.9,
                  walls=[Rect(560, 600, 576, 680)])
        shots = []
        actions = Rec().actions("gem_grab")
        actions["attack"] = lambda **k: shots.append(k)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, actions, mode="gem_grab")
        song.run(api.globals())

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(shots, "the enemy in the open is shootable")
        self.assertLess(shots[0]["y"], 0.0, "aim at the visible enemy above")


class RetreatTargetTest(unittest.TestCase):
    def test_low_health_retreats_from_the_nearest_not_the_weakest(self):
        # The full enemy is 140 px up, the wounded one 170 px left. Backing
        # away from the wounded one walked into the full one.
        w = world(enemies=[Rect(600, 460, 680, 540), Rect(430, 600, 510, 680)],
                  enemy_hp=[1.0, 0.1], player_hp=0.2)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(sum(m[1] for m in moves), 0.0,
                           "the nearest enemy is up: back off downwards")

    def test_reloading_backs_off_from_the_nearest_not_the_focus(self):
        # Full enemy 120 px up, wounded one 120 px left, no ammo. Backing
        # away from the wounded one walked into the full one.
        w = world(enemies=[Rect(600, 480, 680, 560), Rect(480, 600, 560, 680)],
                  enemy_hp=[1.0, 0.1], ammo=0.0, player_hp=0.9)
        song, rec, moves = play(w, "bounty", 10)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(sum(m[1] for m in moves), 0.0,
                           "the nearest enemy is up: make room downwards")


class PerModeDecisionsTest(unittest.TestCase):
    def test_gem_grab_walks_to_the_mine(self):
        w = world()  # no enemies, no ball: the mine is the map centre
        song, rec, moves = play(w, "gem_grab", 30)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(sum(m[1] for m in moves), 0.0, "should walk up to the mine")

    def test_gem_grab_picks_up_a_loose_gem(self):
        # A gem on the floor is worth more than standing on the mine.
        w = world(gems=[Rect(900, 620, 940, 660)])
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(sum(m[0] for m in moves), 0.0, "the gem is to the right")

    def test_heist_walks_to_the_enemy_safe(self):
        w = world(safes=[Rect(100, 520, 200, 620), Rect(1000, 100, 1100, 200)])
        song, rec, moves = play(w, "heist", 30)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(sum(m[1] for m in moves), 0.0)
        self.assertGreater(sum(m[0] for m in moves), 0.0, "safe is up and to the right")

    def test_heist_attacks_the_safe(self):
        # Standing next to the enemy safe with nothing in the way: shoot it.
        w = world(safes=[Rect(100, 520, 200, 620), Rect(760, 180, 860, 280)])
        w.player = Rect(700, 260, 780, 340)
        song, rec, moves = play(w, "heist", 10)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0, "walking to the box and never hitting it loses on time")

    def test_brawl_ball_kicks_from_right_in_front_of_the_goal(self):
        # 50 px out, the five-tile probe lands past the goal, so the old rule
        # walked the bot into the wall instead of scoring.
        w = world(ball=(640.0, 72.0))
        w.player = Rect(600, 60, 680, 140)
        song, rec, moves = play(w, "brawl_ball", 5)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0, "that is a kick, not a walk")

    def test_heist_spends_the_last_pip_on_the_safe(self):
        # The safe cannot shoot back, so a single pip is free damage. Waiting
        # for a full magazine is how Heist runs out of clock.
        w = world(safes=[Rect(760, 180, 860, 280)], ammo=1 / 3)
        w.player = Rect(700, 260, 780, 340)
        song, rec, moves = play(w, "heist", 10)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0)

    def test_heist_does_not_tap_with_an_empty_magazine(self):
        w = world(safes=[Rect(760, 180, 860, 280)], ammo=0.0)
        w.player = Rect(700, 260, 780, 340)
        song, rec, moves = play(w, "heist", 10)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.attacks, 0)

    def test_does_not_shoot_through_a_wall(self):
        w = world(enemies=[Rect(740, 560, 820, 640)],
                  walls=[Rect(690, 500, 700, 700)])
        song, rec, moves = play(w, "gem_grab", 5)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.attacks, 0, "the wall is between them")

    def test_showdown_does_not_walk_into_the_enemy(self):
        # 63 px up: inside the engage range even at the harness's 36 px tile,
        # so the bot holds the survival point instead of touching the body.
        w = world(enemies=[Rect(620, 540, 700, 620)])
        song, rec, moves = play(w, "showdown_solo", 30)
        self.assertEqual(song.exceptions, 0, song.last_error)
        # Enemy is straight up: survival means walking down, not up.
        self.assertGreater(sum(m[1] for m in moves), 0.0)

    def test_showdown_walks_toward_a_far_enemy_instead_of_waiting(self):
        # The survival point is a hiding place, and idling on it is what the
        # game punishes. With the enemy out of range and health to spare, the
        # policy closes to shooting distance instead of waiting.
        w = world(enemies=[Rect(620, 200, 700, 280)])
        song, rec, moves = play(w, "showdown_solo", 10)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertLess(sum(m[1] for m in moves), 0.0,
                        "the enemy is far up: close the gap")

    def test_low_health_disengages(self):
        w = world(enemies=[Rect(620, 500, 700, 580)], player_hp=0.12)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(sum(m[1] for m in moves), 0.0, "should back off, not push up")
        # It disengages by walking away, not by holding fire: a retreat that
        # deals no damage is just dying slower (solo Gem Grab went 1/3 to 2/3
        # and deaths 4.3 to 3.3 with the shots kept).
        self.assertGreater(rec.attacks, 0, "a retreat still answers with shells")

    def test_healthy_bot_fights(self):
        # 3.2 tiles away: inside Bull's effective range (5.68 * 0.85).
        w = world(enemies=[Rect(700, 540, 780, 620)], player_hp=0.95)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0)

    def test_an_empty_magazine_does_not_shoot(self):
        w = world(enemies=[Rect(700, 540, 780, 620)], player_hp=0.95, ammo=0.0)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.attacks, 0, "no bullets, no tap")
        self.assertGreater(sum(m[1] for m in moves), 0.0,
                           "with an empty magazine it should make room, not stand still")

    def test_one_pip_is_enough_to_fire(self):
        w = world(enemies=[Rect(700, 540, 780, 620)], player_hp=0.95, ammo=1.0)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0)

    def test_super_is_held_until_charged(self):
        w = world(enemies=[Rect(700, 540, 780, 620)], player_hp=0.95)
        song, rec, moves = play(w, "gem_grab", 20, super_ready=False)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 0)

    def test_a_charged_super_fires(self):
        w = world(enemies=[Rect(700, 540, 780, 620)], player_hp=0.95)
        song, rec, moves = play(w, "gem_grab", 20, super_ready=True)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.supers, 0)

    def test_a_charged_super_is_not_wasted_on_an_empty_map(self):
        w = world()
        song, rec, moves = play(w, "gem_grab", 20, super_ready=True)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.supers, 0)

    def test_the_last_minute_plays_safer(self):
        close = [Rect(700, 540, 780, 620)]
        w = world(enemies=close, player_hp=0.40)
        song, rec, moves = play(w, "gem_grab", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0, "40% is fine with two minutes left")

        w = world(enemies=close, player_hp=0.40)
        song, rec, moves = play(w, "gem_grab", 20, time_left=20.0)
        self.assertEqual(song.exceptions, 0, song.last_error)
        # Last minute and 40%: back off, but the enemy already in reach still
        # takes the shells on the way out.
        self.assertGreater(rec.attacks, 0, "20 s left: kite, do not go quiet")
        self.assertGreater(sum(m[1] for m in moves), 0.0)


class OutnumberedSurvivalTest(unittest.TestCase):
    def test_two_bodies_on_a_low_bar_retreat_in_bounty(self):
        # Bounty does not weight survival, but two enemies above a 20% bar
        # still kill in the next volley. The old brain only disengaged when
        # the mode itself asked for it, so this was a free death.
        w = world(enemies=[Rect(600, 500, 680, 580),
                           Rect(700, 500, 780, 580)], player_hp=0.20)
        song, rec, moves = play(w, "bounty", 20)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(sum(m[1] for m in moves), 0.0,
                           "outnumbered and low: back off downwards")


class SuperLeadTest(unittest.TestCase):
    def test_a_charged_super_leads_a_walking_enemy(self):
        # The super is the slowest thing the bot fires: aimed at the body it
        # lands where the brawler was. The track says it is walking right.
        w = world(enemies=[Rect(680, 520, 720, 560)], player_hp=0.9)
        rec = Rec(super_ready=True)
        actions = rec.actions("gem_grab")
        supers = []
        actions["super"] = lambda *a, **k: supers.append(a)
        actions["enemy_tracks"] = [((700.0, 540.0),
                                    [(0.0, (600.0, 540.0)), (1.0, (700.0, 540.0))])]
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, actions, mode="gem_grab")
        song.run(api.globals())

        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(supers, "a charged super with a target in reach fires")
        dx, dy = supers[0][0], supers[0][1]
        self.assertGreater(dx, 60.0, "the body is 60 px right: aim past it")
        self.assertLess(abs(dy + 100.0), 12.0, "and still at its line, 100 px up")


class CoverRetreatTest(unittest.TestCase):
    """A low body runs to cover, not to the open edge of the map."""

    def _escape(self, walls):
        w = world(enemies=[Rect(500, 360, 540, 400)], player_hp=0.10, walls=walls)
        w.player = Rect(600, 560, 680, 640)
        song, rec, moves = play(w, "gem_grab", 6)
        self.assertEqual(song.exceptions, 0, song.last_error)
        return moves[-1]

    def test_the_escape_bends_away_from_the_side_a_wall_closes(self):
        # Enemy up-left, wall on the right: the straight-away line is open, so
        # the escape used to run down-right into the wall. Cover makes it leave
        # to the left instead, and it still leaves: the enemy is up.
        open_move = self._escape([])
        walled = self._escape([Rect(700, 620, 790, 645)])
        self.assertGreater(open_move[1], 0.0)
        self.assertGreater(walled[1], 0.0, "cover is not permission to stand still")
        self.assertLess(walled[0], open_move[0] - 5.0,
                        "the blocked side is not the way out")


class CompatibilityTest(unittest.TestCase):
    def test_universal_runs_without_the_mode_layer(self):
        # Pyla has no mode layer: the bare excepts must fall back to Brawl Ball.
        w = world(ball=(930.0, 600.0))
        rec = Rec()
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions("brawl_ball"))
        globals_ = api.globals()
        for key in ("mode", "mode_weights", "objective_point", "player_hp"):
            globals_.pop(key)
        for _ in range(20):
            song.run(globals_)
        self.assertEqual(song.exceptions, 0, song.last_error)

    def test_carries_the_ball_and_kicks_at_the_goal(self):
        # Five tiles below the goal mouth: one tile of slack, tile = 36 px.
        w = world(ball=(640.0, 200.0))
        w.player = Rect(600, 160, 680, 240)
        song, rec, moves = play(w, "brawl_ball", 5)
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertGreater(rec.attacks, 0, "the ball is a kick away from the goal")

    def test_without_the_goal_it_does_not_kick(self):
        w = world(ball=(640.0, 200.0))
        w.player = Rect(600, 160, 680, 240)
        song = load(UNIVERSAL)
        rec = Rec()
        actions = rec.actions("brawl_ball")
        actions.pop("enemy_goal")
        actions.pop("own_goal")
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, actions, mode="brawl_ball")
        for _ in range(5):
            song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.attacks, 0)

    def test_ball_hawk_still_runs(self):
        w = world(ball=(930.0, 600.0))
        rec = Rec()
        song = load(BALL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions("brawl_ball"))
        for _ in range(20):
            song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)


class GadgetTest(unittest.TestCase):
    """One charge, spent once, on a body that is actually losing."""

    def play(self, hp, frames=30):
        w = world(enemies=[Rect(600, 460, 680, 540)], player_hp=hp)
        rec = Rec(gadget_ready=True)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions("gem_grab"),
                           mode="gem_grab")
        for _ in range(frames):
            song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        return w, rec, song, api

    def test_the_gadget_is_spent_once_when_health_falls(self):
        _w, rec, _song, _api = self.play(0.2)
        self.assertEqual(rec.gadgets, 1, "one charge, not one per frame")

    def test_a_full_bar_keeps_the_charge(self):
        _w, rec, _song, _api = self.play(0.95)
        self.assertEqual(rec.gadgets, 0)

    def test_a_healed_body_arms_the_charge_again(self):
        w, rec, song, api = self.play(0.2, frames=10)
        self.assertEqual(rec.gadgets, 1)
        # A new life, or a heal: the bar is back, so the charge is back.
        w.player_hp = 1.0
        for _ in range(3):
            song.run(api.globals())
        w.player_hp = 0.2
        for _ in range(10):
            song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.gadgets, 2)

    def test_an_unready_charge_is_never_pressed(self):
        w = world(enemies=[Rect(600, 460, 680, 540)], player_hp=0.2)
        rec = Rec(gadget_ready=False)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, rec.actions("gem_grab"),
                           mode="gem_grab")
        for _ in range(10):
            song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertEqual(rec.gadgets, 0)


class FireWhileWalkingTest(unittest.TestCase):
    def test_fires_at_an_enemy_in_reach_while_walking_to_a_gem(self):
        # 190 px is inside Bull's ~205 px reach but outside the 0.85 engage
        # range: the movement went to the objective and the shot was never
        # taken, because the attack was decided by the movement branch.
        w = world(enemies=[Rect(600, 410, 680, 490)],
                  gems=[Rect(120, 600, 160, 640)], player_hp=1.0)
        shots = []
        actions = Rec().actions("gem_grab")
        actions["attack"] = lambda **k: shots.append(k)
        song = load(UNIVERSAL)
        api = PlaystyleAPI(w, {"bull": dict(BULL)}, actions, mode="gem_grab")
        song.run(api.globals())
        self.assertEqual(song.exceptions, 0, song.last_error)
        self.assertTrue(shots, "an enemy in reach is a shot, even while walking")


if __name__ == "__main__":
    unittest.main()
