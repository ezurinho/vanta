"""One honest ledger row per real match, with the combat counters."""
import json
import os
import tempfile
import unittest

from vanta.core import farm
from vanta.core.fullauto import Screen, ScreenObservation

KEYS = ("brawler", "mode", "result", "trophies_before", "trophies_after",
        "deaths", "avoidable_deaths", "dodges_good", "dodges_total",
        "supers_fired", "actions_sent")


class FakeDevice:
    def __init__(self):
        self.actions = 10
        self.moves = 4
        self.kinds = {"attack": 3, "super": 2}


class FakeActions:
    def __init__(self):
        self.device = FakeDevice()


class LedgerRowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "logs", "farm-matches.jsonl")
        self.ledger = farm.MatchLedger(self.tmp.name, jsonl_path=self.path)

    def rows(self):
        with open(self.path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def test_one_row_per_panel_match_with_every_required_key(self):
        self.ledger.start("bull", "Hot Zone", 100.0, trophies_before=100)
        self.ledger.panel(
            ScreenObservation(Screen.RESULT, signals={"outcome": "victory"}),
            trophies_after=108)
        self.ledger.finish(130.0, reason="panel", panel=True)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        for key in KEYS:
            self.assertIn(key, rows[0])
        self.assertEqual(rows[0]["brawler"], "bull")
        self.assertEqual(rows[0]["mode"], "Hot Zone")
        self.assertEqual(rows[0]["result"], "victory")
        self.assertEqual(rows[0]["trophies_before"], 100)
        self.assertEqual(rows[0]["trophies_after"], 108)
        self.assertTrue(rows[0]["panel"])

    def test_a_repeated_result_does_not_duplicate_the_row(self):
        self.ledger.start("bull", "Hot Zone", 100.0)
        self.ledger.panel(
            ScreenObservation(Screen.RESULT, signals={"outcome": "defeat"}))
        self.ledger.finish(120.0, reason="panel", panel=True)
        self.ledger.finish(121.0, reason="panel again", panel=True)
        self.ledger.panel(
            ScreenObservation(Screen.RESULT, signals={"outcome": "defeat"}))
        self.assertEqual(len(self.rows()), 1)

    def test_a_damaged_line_does_not_hide_later_matches(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        lines = [
            json.dumps({"started": "2026-12-13 10:00:00", "brawler": "bull",
                        "mode": "Hot Zone", "result": "victory"}),
            '{"started": "2026-12-13 10:05:00", "brawler": "crashed',
            json.dumps({"started": "2026-12-13 10:10:00", "brawler": "hank",
                        "mode": "Brawl Ball", "result": "defeat"}),
        ]
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")

        ledger = farm.MatchLedger(self.tmp.name, jsonl_path=self.path)

        self.assertEqual([row.result for row in ledger.rows],
                         ["victory", "defeat"])

    def test_missing_trophies_are_null_not_zero(self):
        self.ledger.start("bull", "Hot Zone", 100.0)
        self.ledger.panel(
            ScreenObservation(Screen.RESULT, signals={"outcome": "victory"}))
        self.ledger.finish(120.0, reason="panel", panel=True)
        row = self.rows()[0]
        self.assertIsNone(row["trophies_before"])
        self.assertIsNone(row["trophies_after"])
        self.assertIsNone(row["trophy_delta"])

    def test_the_counters_provider_fills_the_combat_fields(self):
        self.ledger.counters = lambda: {
            "avoidable_deaths": 2, "dodges_good": 7, "dodges_total": 9,
            "supers_fired": 3, "actions_sent": 41,
        }
        self.ledger.start("bull", "Hot Zone", 100.0)
        self.ledger.finish(140.0, reason="panel", panel=True)
        row = self.rows()[0]
        self.assertEqual(row["avoidable_deaths"], 2)
        self.assertEqual(row["dodges_good"], 7)
        self.assertEqual(row["dodges_total"], 9)
        self.assertEqual(row["supers_fired"], 3)
        self.assertEqual(row["actions_sent"], 41)

    def test_an_unread_counter_stays_null(self):
        self.ledger.start("bull", "Hot Zone", 100.0)
        self.ledger.finish(140.0, reason="timeout", panel=False)
        row = self.rows()[0]
        self.assertIsNone(row["deaths"])
        self.assertIsNone(row["avoidable_deaths"])
        self.assertIsNone(row["supers_fired"])
        self.assertIsNone(row["actions_sent"])


class CycleCountersTest(unittest.TestCase):
    def test_the_cycle_reads_actions_and_supers_from_the_device(self):
        with tempfile.TemporaryDirectory() as root:
            actions = FakeActions()
            auto = farm.FarmCycle(actions, brawlers=("bull",), root=root)
            auto._snap_counters()
            actions.device.actions += 5
            actions.device.kinds["super"] += 1
            counters = auto._match_counters()
            self.assertEqual(counters["actions_sent"], 5)
            self.assertEqual(counters["supers_fired"], 1)
            # The fields the farm does not own stay absent, not zero.
            self.assertNotIn("dodges_good", counters)
            self.assertNotIn("avoidable_deaths", counters)

    def test_a_route_can_add_its_own_combat_counts(self):
        with tempfile.TemporaryDirectory() as root:
            auto = farm.FarmCycle(FakeActions(), brawlers=("bull",), root=root)
            auto._snap_counters()
            auto.combat_counts = {"dodges_good": 4, "dodges_total": 6,
                                  "avoidable_deaths": 1}
            counters = auto._match_counters()
            self.assertEqual(counters["dodges_good"], 4)
            self.assertEqual(counters["avoidable_deaths"], 1)
            self.assertEqual(counters["actions_sent"], 0)


if __name__ == "__main__":
    unittest.main()
