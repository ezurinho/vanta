"""The engine's combat answer on the Debug page: snapshot and rows."""
from __future__ import annotations

import os
import unittest
from types import SimpleNamespace

from vanta.core import runner as worker


def _world():
    return SimpleNamespace(player_pos=(600.0, 400.0), tile_px=60.0,
                           width=1280.0, height=720.0)


class DecisionSnapshotTest(unittest.TestCase):
    def test_a_frame_without_a_view_reports_none_not_a_zero(self):
        bot = SimpleNamespace(api=SimpleNamespace(), actions={})
        decision = worker.decision_snapshot(bot)
        self.assertEqual(decision, {"target": None, "super": None,
                                    "shots": None, "reloading": None})

    def test_a_bot_without_an_api_is_still_safe(self):
        self.assertEqual(worker.decision_snapshot(object()),
                         {"target": None, "super": None, "shots": None,
                          "reloading": None})

    def test_the_chosen_target_keeps_its_distance_in_tiles(self):
        view = {"best": {"x": 640.0 / 1280.0, "y": 220.0 / 720.0,
                         "hp": 0.4, "in_range": True, "threat": False},
                "super": {"fire": False, "chance": 0.25,
                          "reason": "hit chance 0.25 < 0.60"}}
        bot = SimpleNamespace(
            api=SimpleNamespace(world=_world(), last_view=view),
            actions={"predicted_shots": [1, 2], "reloading_enemies": [1]})
        decision = worker.decision_snapshot(bot)
        self.assertEqual(decision["target"]["tiles"], 3.07)
        self.assertEqual(decision["target"]["hp"], 0.4)
        self.assertTrue(decision["target"]["in_range"])
        self.assertEqual(decision["super"],
                         {"fire": False, "chance": 0.25,
                          "reason": "hit chance 0.25 < 0.60"})
        self.assertEqual((decision["shots"], decision["reloading"]), (2, 1))

    def test_a_super_answer_without_a_chance_stays_none(self):
        view = {"best": None,
                "super": {"fire": False, "chance": None,
                          "reason": "no target"}}
        bot = SimpleNamespace(
            api=SimpleNamespace(world=_world(), last_view=view), actions={})
        decision = worker.decision_snapshot(bot)
        self.assertIsNone(decision["target"])
        self.assertIsNone(decision["super"]["chance"])
        self.assertEqual(decision["super"]["reason"], "no target")
        self.assertEqual((decision["shots"], decision["reloading"]), (0, 0))

    def test_a_damaged_view_never_raises(self):
        bot = SimpleNamespace(
            api=SimpleNamespace(world=None, last_view="nope"),
            actions={"predicted_shots": 3})
        decision = worker.decision_snapshot(bot)
        self.assertIsNone(decision["shots"],
                          "a view that is not a mapping reports no reading")

    def test_the_frame_message_carries_the_decision(self):
        from vanta.core import format

        world = SimpleNamespace(
            player_pos=(600.0, 400.0), to_tiles=lambda px: px / 60.0,
            enemies=[], teammates=[], ball=None, gems=[], safes=[], zones=[],
            tile_px=60.0, player_hp=0.5, ammo=2 / 3, super_charge=0.4,
            enemy_hp=[])
        bot = SimpleNamespace(
            api=SimpleNamespace(world=world, objective_point=(640.0, 360.0),
                                objective_urgency=0.3, time_left=90.0,
                                last_view={"best": None, "super": {
                                    "fire": False, "chance": 0.0,
                                    "reason": "super not ready"}}),
            actions={"brawler": "bull"}, last_aim=None,
            last_hud=SimpleNamespace(stale=()),
            stats=SimpleNamespace(frames=10, actions=4, exceptions=0,
                                  hud_errors=0),
            stage=SimpleNamespace(stage=SimpleNamespace(value="match")))
        detector = SimpleNamespace(goals=[], gems=[])
        message = worker.Runner._snapshot(
            bot, detector, (0.0, 0.0), 1.0, 30, 150.0, mode_id="heist")
        self.assertEqual(set(format.FIELD_KEYS) - set(message), set())
        self.assertEqual(message["decision"]["super"]["reason"],
                         "super not ready")


class DebugDecisionRowsTest(unittest.TestCase):
    def _app(self):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            self.skipTest("Tk is unavailable")
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("no display for the window test")
        from vanta.ui import app as ui

        return ui.App("bounty", persist=False, hidden=True, language="en")

    def test_the_rows_show_the_target_the_super_and_the_sky(self):
        app = self._app()
        try:
            app.show_page("debug")
            app.update()
            page = app.pages["debug"]
            app.snaps.append({
                "stage": "match", "mode": "heist", "clock": 95,
                "hp": 0.62, "ammo": 1, "ball": False, "enemies": [1, 2],
                "decision": {
                    "target": {"tiles": 3.2, "hp": 0.4, "in_range": True,
                               "threat": False},
                    "super": {"fire": False, "chance": 0.25,
                              "reason": "hit chance 0.25 < 0.60"},
                    "shots": 2, "reloading": 1,
                },
            })
            page._follow_now()
            app.update()
            self.assertEqual(page.field_rows["target"].reading.cget("text"),
                             "3.2 tiles \u00b7 health 40%")
            self.assertEqual(page.field_rows["super"].reading.cget("text"),
                             "hold \u00b7 25%")
            self.assertEqual(page.field_rows["shells"].reading.cget("text"),
                             "2 in the air \u00b7 1 reloading")
            page.copy_report()
            report = app.clipboard_get()
            self.assertIn(app.t("debug.target") + ": 3.2 tiles", report)
            self.assertIn("hit chance 0.25 < 0.60", report)
        finally:
            app.destroy()

    def test_a_firing_super_names_its_chance_and_a_frame_without_one_dashes(self):
        app = self._app()
        try:
            app.show_page("debug")
            app.update()
            page = app.pages["debug"]
            app.snaps.append({
                "stage": "match", "mode": "heist", "clock": 40,
                "hp": 0.9, "ammo": 1, "ball": False, "enemies": [1],
                "decision": {
                    "target": None,
                    "super": {"fire": True, "chance": 0.75,
                              "reason": "hit chance 0.75 >= 0.60"},
                    "shots": 0, "reloading": 0,
                },
            })
            page._follow_now()
            app.update()
            self.assertEqual(page.field_rows["target"].reading.cget("text"),
                             "none")
            self.assertEqual(page.field_rows["super"].reading.cget("text"),
                             "fire \u00b7 75%")
            self.assertEqual(page.field_rows["shells"].reading.cget("text"),
                             "0 in the air \u00b7 0 reloading")
            # An older frame with no decision block is a dash, not a zero.
            app.snaps.append({"stage": "match", "mode": "heist",
                              "clock": 41, "hp": 0.9, "ammo": 1,
                              "ball": False, "enemies": []})
            page._follow_now()
            app.update()
            for key in ("target", "super", "shells"):
                self.assertEqual(
                    page.field_rows[key].reading.cget("text"),
                    "\u2014", key)
            # Starting a session clears the rows with the rest of the card.
            app.snaps = []
            app.runner = object()
            page._follow_now()
            app.update()
            self.assertEqual(page.field_rows["target"].reading.cget("text"),
                             "\u2014")
            app.runner = None
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
