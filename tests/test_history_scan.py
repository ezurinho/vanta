"""A damaged end record must cost its fields, not the whole History scan."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import history


def _write(folder: str, name: str, records) -> None:
    with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
        for record in records:
            # json.dumps writes Infinity, which json.loads reads back.
            fh.write(json.dumps(record) + "\n")


class DamagedEndRecordTest(unittest.TestCase):
    def tearDown(self) -> None:
        history.clear_cache()

    def test_an_infinite_count_does_not_stop_the_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _write(tmp, "2026-12-13_10-00_bounty.jsonl", [
                {"t": 1.0, "mode": "bounty"},
                {"end": True, "result": "win", "brawler": "darryl",
                 "goals": float("inf"), "kills": 2, "deaths": 1,
                 "damage": "oops", "frames": 3},
            ])
            _write(tmp, "2026-12-13_11-00_bounty.jsonl", [
                {"t": 1.0, "mode": "bounty"},
                {"end": True, "result": "loss", "brawler": "colt",
                 "goals": 1, "kills": 0, "deaths": 2, "damage": 900.4,
                 "frames": 4},
            ])
            with mock.patch.object(history, "logs_dir", return_value=tmp):
                entries, totals = history.scan_history(limit=8)

        self.assertEqual(totals["sessions"], 2)
        self.assertEqual(totals["damaged"], 1)
        self.assertEqual(totals["frames"], 7)
        damaged = [row for row in entries if row["damaged"]]
        self.assertEqual(len(damaged), 1)
        self.assertEqual(damaged[0]["damaged"], ["goals", "damage"])
        self.assertEqual(damaged[0]["goals"], 0)
        self.assertEqual(damaged[0]["kills"], 2)
        self.assertEqual(damaged[0]["damage"], 0)
        clean = [row for row in entries if not row["damaged"]]
        self.assertEqual(clean[0]["damage"], 900)
