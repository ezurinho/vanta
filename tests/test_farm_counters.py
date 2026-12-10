"""The per-match counters the live ledger row carries.

The device owns the touch counters; the loop's dodge report owns the dodge
totals and the avoidable deaths.  The cycle snapshots both at the match start
and the ledger reads the deltas at the end, so one row never carries another
match's numbers.  A route with no report leaves the fields null.
"""
import os
import tempfile
import unittest

from vanta.core.farm import FarmCycle, MatchLedger


class FakeVision:
    def read(self, frame, bars=None):
        raise AssertionError("no frame is read in this test")


class FakeReport:
    def __init__(self, successful=0, attempted=0, avoidable=None):
        self.successful = successful
        self.attempted = attempted
        self.avoidable = avoidable

    def summary(self):
        data = {"successful": self.successful, "attempted": self.attempted}
        if self.avoidable is not None:
            data["avoidable_deaths"] = self.avoidable
        return data


class FakeDevice:
    def __init__(self, actions=0, supers=0, moves=0, attacks=0):
        self.actions = actions
        self.kinds = {"super": supers, "move": moves, "attack": attacks}


class FakeActions:
    def __init__(self, device=None, combat_device=None):
        self.device = device
        self.combat_device = combat_device


class FakeBot:
    def __init__(self, report):
        self.dodge_report = report


def make(root, actions=None, on_brawler=None, combat_source=None,
         capture_frame=None):
    return FarmCycle(
        actions or FakeActions(),
        brawlers=("hank",),
        vision=FakeVision(),
        root=root,
        clock=lambda: 0.0,
        mode="Brawl Ball",
        on_brawler=on_brawler,
        capture_frame=capture_frame,
        combat_source=combat_source,
    )


class CountersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_the_row_gets_the_match_deltas(self):
        device = FakeDevice(actions=10, supers=1, moves=20, attacks=30)
        report = FakeReport(successful=2, attempted=3)
        auto = make(self.tmp.name, actions=FakeActions(device),
                    combat_source=report)
        auto._snap_counters()

        report.successful = 5
        report.attempted = 6
        device.actions = 14
        device.kinds["super"] = 2
        device.kinds["move"] = 27
        device.kinds["attack"] = 41

        data = auto._match_counters()
        self.assertEqual(data["dodges_good"], 3)
        self.assertEqual(data["dodges_total"], 3)
        self.assertEqual(data["actions_sent"], 11)
        self.assertEqual(data["supers_fired"], 1)
        # The playstyle moves and attacks are their own counters, apart from
        # the total the gate let through.
        self.assertEqual(data["moves_sent"], 7)
        self.assertEqual(data["attacks_sent"], 11)

    def test_the_combat_device_is_the_one_that_counts(self):
        menu = FakeDevice(actions=99, moves=99)
        combat = FakeDevice(actions=1, supers=0, moves=5, attacks=6)
        auto = make(self.tmp.name,
                    actions=FakeActions(menu, combat_device=combat))
        auto._snap_counters()
        combat.actions = 4
        combat.kinds["move"] = 9
        combat.kinds["attack"] = 10
        data = auto._match_counters()
        self.assertEqual(data["actions_sent"], 7)
        self.assertEqual(data["moves_sent"], 4)
        self.assertEqual(data["attacks_sent"], 4)

    def test_a_counter_that_does_not_move_is_a_real_zero(self):
        device = FakeDevice(actions=10, supers=1)
        report = FakeReport(successful=2, attempted=3)
        auto = make(self.tmp.name, actions=FakeActions(device),
                    combat_source=report)
        auto._snap_counters()

        data = auto._match_counters()
        self.assertEqual(data["dodges_good"], 0)
        self.assertEqual(data["dodges_total"], 0)
        self.assertEqual(data["actions_sent"], 0)
        self.assertEqual(data["supers_fired"], 0)

    def test_without_a_report_the_dodges_stay_null(self):
        auto = make(self.tmp.name)
        auto._snap_counters()
        data = auto._match_counters()
        self.assertNotIn("dodges_good", data)
        self.assertNotIn("dodges_total", data)
        self.assertNotIn("avoidable_deaths", data)

        record = auto.ledger.start("hank", "Brawl Ball", 0.0)
        auto.ledger._fill_counters(record)
        self.assertIsNone(record.dodges_good)
        self.assertIsNone(record.dodges_total)
        self.assertIsNone(record.avoidable_deaths)

    def test_the_avoidable_deaths_are_diffed_like_the_dodges(self):
        report = FakeReport(successful=0, attempted=0, avoidable=1)
        auto = make(self.tmp.name, combat_source=report)
        auto._snap_counters()
        report.avoidable = 3
        data = auto._match_counters()
        self.assertEqual(data["avoidable_deaths"], 2)

    def test_the_live_bot_is_found_through_its_brawler_callback(self):
        # live.py passes `bot.capture` and a callback that closes over the
        # bot; the cycle must read the bot's own report from there.
        report = FakeReport(successful=4, attempted=5)
        bot = FakeBot(report)

        def on_brawler(name):
            return bot.dodge_report is not None and name

        auto = make(self.tmp.name, on_brawler=on_brawler)
        self.assertIs(auto._bot_hint, bot)
        auto._snap_counters()
        report.successful = 7
        report.attempted = 9
        data = auto._match_counters()
        self.assertEqual(data["dodges_good"], 3)
        self.assertEqual(data["dodges_total"], 4)

    def test_the_capture_owner_is_the_bot_the_route_passes(self):
        # live.py passes `bot.capture`, a bound method; its owner is the bot
        # and its own report is the source, with no callback needed.
        report = FakeReport(successful=1, attempted=2)
        bot = FakeBot(report)

        def capture():
            return None

        bot.capture = capture.__get__(bot, FakeBot)
        auto = make(self.tmp.name, capture_frame=bot.capture)
        self.assertIs(auto._bot_hint, bot)

    def test_a_plain_function_with_no_report_leaves_the_hint_empty(self):
        def on_brawler(name):
            return name

        auto = make(self.tmp.name, on_brawler=on_brawler)
        self.assertIsNone(auto._bot_hint)

    def test_the_ledger_finish_fills_the_row_from_the_provider(self):
        device = FakeDevice(actions=1, supers=0, moves=2, attacks=3)
        report = FakeReport(successful=1, attempted=2)
        auto = make(self.tmp.name, actions=FakeActions(device),
                    combat_source=report)
        auto._snap_counters()
        report.successful = 2
        report.attempted = 4
        device.actions = 6
        device.kinds["move"] = 6
        device.kinds["attack"] = 6
        record = auto.ledger.start("hank", "Brawl Ball", 0.0)
        auto.ledger.finish(1.0, reason="test", panel=False)
        self.assertEqual(record.dodges_good, 1)
        self.assertEqual(record.dodges_total, 2)
        self.assertEqual(record.actions_sent, 9)
        self.assertEqual(record.supers_fired, 0)
        # The row carries the playstyle moves and attacks apart from the
        # total; the ledger used to drop them before writing.
        self.assertEqual(record.moves_sent, 4)
        self.assertEqual(record.attacks_sent, 3)
        path = auto.ledger.jsonl_path
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as handle:
            row = handle.read().strip()
        self.assertIn('"dodges_good": 1', row)


class LedgerUsesTheProviderTest(unittest.TestCase):
    def test_a_plain_ledger_still_defaults_the_counters_to_none(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ledger = MatchLedger(tmp.name)
        record = ledger.start("hank", "Brawl Ball", 0.0)
        ledger.finish(1.0, reason="test", panel=False)
        self.assertIsNone(record.dodges_good)
        self.assertIsNone(record.avoidable_deaths)
        self.assertIsNone(record.actions_sent)


if __name__ == "__main__":
    unittest.main()
