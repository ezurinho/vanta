"""The offline fire bench: the motive ladder, the counters and the real tap.

`scripts/fire_bench.py` answers one question per saved frame: would the
universal playstyle shoot, and if not, which condition stopped it.  The ladder
has to name one reason per frame so the table sums, and `_fight_tap` has to
send exactly what `fight_plan` decides.
"""
import importlib.util
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from vanta.core.fullauto import Screen
from vanta.core.live import Layout, LiveSession, fight_plan
from vanta.core.sandbox import load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "fire_bench.py")
UNIVERSAL = os.path.join(ROOT, "playstyles", "universal.pyla")
FRAME = os.path.join(ROOT, "captures", "match",
                     "039-20261209-072950-568.png")
FRAME_040 = os.path.join(ROOT, "captures", "match",
                         "040-20261209-072951-063.png")


def load_bench():
    """Import `scripts/fire_bench.py` by path: scripts is not a package."""
    spec = importlib.util.spec_from_file_location("fire_bench", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ShotReasonTest(unittest.TestCase):
    def reason(self, **kwargs):
        values = {"player": True, "in_range": 1, "enemy_count": 1,
                  "hittable": True, "ammo": 1.0, "shot": False}
        values.update(kwargs)
        return load_bench().shot_reasons(**values)

    def test_no_player_is_not_evaluable(self):
        self.assertEqual(self.reason(player=False), ("not_evaluable",
                                                     ["no_player"]))

    def test_no_enemy_stops_before_range(self):
        primary, fails = self.reason(enemy_count=0, in_range=0)
        self.assertEqual(primary, "no_enemy_visible")
        self.assertEqual(fails, ["no_enemy_visible"])

    def test_a_red_bar_with_no_body_is_its_own_reason(self):
        # `find_enemy_bars` sees a bar the strict detector dropped.  That is a
        # different lead from a frame with no bar at all.
        primary, fails = self.reason(enemy_count=0, in_range=0, frame_bars=1)
        self.assertEqual(primary, "enemy_not_detected")
        self.assertEqual(fails, ["enemy_not_detected"])

    def test_out_of_range_comes_before_the_wall(self):
        primary, fails = self.reason(in_range=0, hittable=False)
        self.assertEqual(primary, "out_of_range")
        self.assertEqual(fails, ["out_of_range"])

    def test_the_wall_is_reported_only_when_in_range(self):
        self.assertEqual(self.reason(hittable=False)[0], "wall_on_line")

    def test_empty_ammo_is_the_second_reason(self):
        primary, fails = self.reason(hittable=False, ammo=0.0)
        self.assertEqual(primary, "wall_on_line")
        self.assertEqual(fails, ["wall_on_line", "no_ammo"])

    def test_an_unknown_magazine_is_not_an_empty_one(self):
        self.assertEqual(self.reason(ammo=None)[0], "policy")

    def test_one_pip_of_three_is_the_file_s_reloading_rule(self):
        # `universal.pyla` reads `_reloading()` as `ammo < 0.5`, so 1/3 holds
        # every shot.  The bench names that rule instead of calling it policy.
        primary, fails = self.reason(ammo=1.0 / 3.0)
        self.assertEqual(primary, "reloading")
        self.assertEqual(fails, ["reloading"])

    def test_two_pips_of_three_are_not_reloading(self):
        self.assertEqual(self.reason(ammo=2.0 / 3.0)[0], "policy")

    def test_a_shot_wins_over_a_failing_condition(self):
        primary, fails = self.reason(in_range=0, shot=True)
        self.assertEqual(primary, "shot")
        self.assertEqual(fails, ["out_of_range"])

    def test_all_conditions_pass_without_a_shot_is_policy(self):
        self.assertEqual(self.reason()[0], "policy")


class FightPlanTest(unittest.TestCase):
    class Gate:
        def __init__(self, fresh=True):
            self._fresh = fresh

        def fresh(self):
            return self._fresh

    def plan(self, **kwargs):
        values = {"armed": True, "node": Screen.MATCH,
                  "gate": self.Gate(), "now": 10.0, "last_at": 0.0,
                  "super_ready": False, "enemy_count": 1,
                  "player": (100.0, 100.0), "target": (200.0, 100.0),
                  "width": 1000.0, "layout": Layout()}
        values.update(kwargs)
        return fight_plan(**values)

    def test_no_device_is_named(self):
        self.assertEqual(self.plan(gate=None)["reason"], "no_device")

    def test_a_menu_node_is_refused(self):
        self.assertEqual(self.plan(node=Screen.LOBBY)["reason"], "not_match")

    def test_a_stale_frame_is_refused(self):
        self.assertEqual(self.plan(gate=self.Gate(False))["reason"],
                         "stale_frame")

    def test_a_shadow_run_does_not_tap(self):
        self.assertEqual(self.plan(armed=False)["reason"], "not_armed")

    def test_the_cadence_holds_the_next_tap(self):
        self.assertEqual(self.plan(now=0.2)["reason"], "cadence")

    def test_an_unscanned_frame_asks_for_the_scan(self):
        self.assertEqual(self.plan(enemy_count=None)["action"], "scan")

    def test_no_enemy_is_named(self):
        self.assertEqual(self.plan(enemy_count=0)["reason"], "no_enemy")

    def test_a_charged_super_with_a_close_enemy_wins(self):
        self.assertEqual(self.plan(super_ready=True)["action"], "super")

    def test_a_charged_super_with_a_far_enemy_keeps_the_attack(self):
        plan = self.plan(super_ready=True, target=(900.0, 100.0))
        self.assertEqual(plan["action"], "attack")

    def test_a_plain_frame_taps_attack(self):
        self.assertEqual(self.plan(), {"action": "attack",
                                       "reason": "attack"})


class FightTapSendsThePlanTest(unittest.TestCase):
    """`_fight_tap` must still send what the shared plan decided."""

    class Gate:
        def __init__(self, fresh=True):
            self._fresh = fresh
            self.actions = 0
            self.taps = []
            self.abilities = []

        def fresh(self):
            return self._fresh

        def tap_normalized(self, x, y):
            self.taps.append((x, y))
            self.actions += 1

        def ability_normalized(self, point):
            self.abilities.append(point)
            self.actions += 1

    def make(self, fresh=True, super_ready=False):
        session = LiveSession.__new__(LiveSession)
        gate = self.Gate(fresh)
        session.bot = SimpleNamespace(
            device=gate, actions={"super_ready": super_ready},
            last_world=SimpleNamespace(player_pos=(100.0, 100.0),
                                       width=1000))
        session.layout = Layout()
        session.armed = True
        session._last_fight_at = 0.0
        session.fight_taps = 0
        session.super_taps = 0
        return session, gate

    def enemy(self):
        return SimpleNamespace(rect=SimpleNamespace(center=(300.0, 100.0)))

    def test_an_enemy_bar_sends_one_attack(self):
        session, gate = self.make()
        with mock.patch("vanta.core.live.find_enemy_bars",
                        return_value=[self.enemy()]):
            session._fight_tap(object(), Screen.MATCH)
        self.assertEqual(len(gate.taps), 1)
        self.assertEqual(session.fight_taps, 1)

    def test_a_stale_gate_sends_nothing(self):
        session, gate = self.make(fresh=False)
        with mock.patch("vanta.core.live.find_enemy_bars",
                        return_value=[self.enemy()]):
            session._fight_tap(object(), Screen.MATCH)
        self.assertEqual(gate.taps, [])

    def test_no_enemy_sends_nothing(self):
        session, gate = self.make()
        with mock.patch("vanta.core.live.find_enemy_bars", return_value=[]):
            session._fight_tap(object(), Screen.MATCH)
        self.assertEqual(gate.taps, [])

    def test_a_close_enemy_uses_the_super(self):
        session, gate = self.make(super_ready=True)
        with mock.patch("vanta.core.live.find_enemy_bars",
                        return_value=[self.enemy()]):
            session._fight_tap(object(), Screen.MATCH)
        self.assertEqual(len(gate.abilities), 1)
        self.assertEqual(session.super_taps, 1)


class SummaryTest(unittest.TestCase):
    def test_every_frame_lands_in_one_bucket(self):
        bench = load_bench()
        rows = [
            {"folder": "a", "play_super": False, "primary_reason": "shot"},
            {"folder": "a", "play_super": True, "primary_reason": "out_of_range",
             "distance_px": 400.0, "range_tiles": 5.0},
            {"folder": "a", "play_super": False, "primary_reason": "policy"},
            {"folder": "a", "play_super": False, "primary_reason": "not_evaluable"},
        ]
        summary = bench.summarise(rows)
        bucket = summary["folders"]["a"]
        self.assertEqual(bucket["frames"], 4)
        self.assertEqual(bucket["shot"], 1)
        self.assertEqual(sum(bucket[name] for name in bench.REASONS)
                         + bucket["shot"], bucket["frames"])
        self.assertEqual(bucket["distance_p50_px"], 400.0)


class RealFrameTest(unittest.TestCase):
    """The bench reads a tracked capture with the real pipeline."""

    def test_a_saved_match_frame_gets_one_motive(self):
        bench = load_bench()
        row = bench.bench_frame(
            FRAME, song=load(UNIVERSAL), layout=Layout(), brawler="bull",
            mode="brawl_ball", detectors={})
        json.dumps(row)
        self.assertTrue(row["player"])
        self.assertEqual(row["primary_reason"], "out_of_range")
        self.assertGreater(row["distance_px"], row["range_px"])
        self.assertFalse(row["play_shot"])
        self.assertIn(row["fight_reason"], bench.FIGHT_REASONS)

    def test_a_shared_detector_does_not_carry_the_previous_frame(self):
        bench = load_bench()
        shared = {}
        bench.bench_frame(FRAME, song=load(UNIVERSAL), layout=Layout(),
                          brawler="bull", mode="brawl_ball", detectors=shared)
        after = bench.bench_frame(FRAME_040, song=load(UNIVERSAL),
                                  layout=Layout(), brawler="bull",
                                  mode="brawl_ball", detectors=shared)
        alone = bench.bench_frame(FRAME_040, song=load(UNIVERSAL),
                                  layout=Layout(), brawler="bull",
                                  mode="brawl_ball", detectors={})
        self.assertEqual(after["enemies"], alone["enemies"])
        self.assertEqual(after["primary_reason"], alone["primary_reason"])


if __name__ == "__main__":
    unittest.main()
