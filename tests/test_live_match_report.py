"""The per-match report reads the farm logs and never invents a counter."""
import importlib.util
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "live_match_report.py")
SPEC = importlib.util.spec_from_file_location("live_match_report", SCRIPT)
REPORT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REPORT)

SINCE = "2026-12-09 22:00:00"


def row(stamp, **extra):
    data = {"started": stamp, "brawler": "bull", "mode": "brawl_ball",
            "result": "defeat", "panel": True, "trophies_before": 500,
            "trophies_after": 496, "trophy_delta": -4, "seconds": 100.0,
            "failure_state": "", "reason": "", "ended": "", "bad_frames": 0}
    data.update(extra)
    return data


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.matches = os.path.join(self.dir, "matches.jsonl")
        self.auto = os.path.join(self.dir, "auto.jsonl")
        self.live = os.path.join(self.dir, "live.out")

    def write(self, path, rows):
        with open(path, "w", encoding="utf-8") as handle:
            for item in rows:
                handle.write((item if isinstance(item, str)
                              else json.dumps(item)) + "\n")

    def epoch(self, stamp):
        from datetime import datetime
        return datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").timestamp()

    def test_only_rows_after_since_and_join_inside_the_window(self):
        self.write(self.matches, [
            row("2026-12-09 21:59:00"),
            row("2026-12-09 22:01:00", ended="2026-12-09 22:03:00"),
            row("2026-12-09 22:05:00", ended="2026-12-09 22:06:00"),
        ])
        self.write(self.auto, [
            {"t": self.epoch("2026-12-09 22:01:30"), "event": "action",
             "action": "play"},
            {"t": self.epoch("2026-12-09 22:02:00"), "event": "recovery"},
            {"t": self.epoch("2026-12-09 22:04:00"), "event": "action",
             "action": "back_to_lobby"},
        ])
        report = REPORT.build(self.matches, self.auto, self.live, SINCE)
        self.assertEqual(len(report["matches"]), 2)
        first, second = report["matches"]
        self.assertEqual(first["auto"]["actions"], {"play": 1})
        self.assertEqual(first["auto"]["recoveries"], 1)
        self.assertEqual(second["auto"]["actions"], {})
        self.assertEqual(report["totals"]["matches"], 2)
        self.assertEqual(report["totals"]["defeats"], 2)

    def test_missing_counters_are_named_and_stay_n_d(self):
        self.write(self.matches, [row("2026-12-09 22:01:00")])
        report = REPORT.build(self.matches, self.auto, self.live, SINCE)
        match = report["matches"][0]
        for field in ("deaths", "kills", "damage", "dodges_clear",
                      "dodges_late", "dodges_blocked", "supers_proposed",
                      "supers_fired", "avoidable_deaths"):
            self.assertIsNone(match[field], field)
        fields = {item["field"] for item in report["missing"]}
        self.assertIn("deaths", fields)
        self.assertIn("avoidable_deaths", fields)
        self.assertIn("dodges_clear/dodges_late/dodges_blocked", fields)
        self.assertIn("supers_proposed/supers_fired", fields)
        self.assertIn("| n/d |", REPORT.markdown(report))

    def test_a_read_death_and_damage_are_used_not_hidden(self):
        self.write(self.matches, [row("2026-12-09 22:01:00", kills=3,
                                      deaths=2, damage=1234.0)])
        report = REPORT.build(self.matches, self.auto, self.live, SINCE)
        match = report["matches"][0]
        self.assertEqual(match["deaths"], 2)
        self.assertEqual(match["kills"], 3)
        self.assertEqual(match["damage"], 1234.0)
        fields = {item["field"] for item in report["missing"]}
        self.assertNotIn("deaths", fields)

    def test_a_torn_line_is_skipped(self):
        self.write(self.matches, [
            row("2026-12-09 22:01:00"),
            '{"started": "2026-12-09 22:02:00", "brawler"',
        ])
        report = REPORT.build(self.matches, self.auto, self.live, SINCE)
        self.assertEqual(len(report["matches"]), 1)

    def test_the_session_dodge_summary_is_not_per_match(self):
        self.write(self.matches, [row("2026-12-09 22:01:00")])
        self.write(self.live, [
            "  allow   attack · max 5000 actions",
            "dodge   8 threats · 3 attempted · 2 dodged · 1 failed · 5 "
            "unresolved · 0.67 success",
        ])
        report = REPORT.build(self.matches, self.auto, self.live, SINCE)
        dodge = report["session"]["dodge"]
        self.assertEqual(dodge["threats"], 8)
        self.assertEqual(dodge["dodged"], 2)
        self.assertEqual(dodge["scope"], "session")
        self.assertIsNone(report["matches"][0]["dodges_clear"])
        self.assertEqual(report["session"]["allow"], "attack")

    def test_the_markdown_has_one_row_per_match(self):
        self.write(self.matches, [
            row("2026-12-09 22:01:00"),
            row("2026-12-09 22:04:00", result="victory", trophies_after=505,
                trophy_delta=5),
        ])
        text = REPORT.markdown(REPORT.build(self.matches, self.auto,
                                            self.live, SINCE))
        self.assertIn("| 1 | 22:01:00 | bull | defeat |", text)
        self.assertIn("| 2 | 22:04:00 | bull | victory |", text)
        self.assertIn("- matches: 2", text)


if __name__ == "__main__":
    unittest.main()
