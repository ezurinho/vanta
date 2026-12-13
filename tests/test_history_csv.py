"""The History export: one csv a reader can open in any spreadsheet."""
from __future__ import annotations

import csv
import io
import os
import tempfile
import time
import unittest
from unittest import mock

from vanta.core.history_rows import CSV_HEADER, history_csv, write_history_csv

WHEN = time.strptime("2026-12-12 21:15:04", "%Y-%m-%d %H:%M:%S")
ROW = {
    "path": "/logs/20261212T211504_brawl_ball.jsonl",
    "mode": "Brawl Ball",
    "when": WHEN,
    "result": "win",
    "brawler": "shelly",
    "goals": 2,
    "kills": 3,
    "deaths": 1,
    "damage": 1235,
    "frames": 900,
    "seconds": 95.4,
    "size": 2048,
}


class HistoryCsvTest(unittest.TestCase):
    def test_it_writes_the_header_and_one_row_per_session(self):
        rows = list(csv.reader(io.StringIO(history_csv([ROW]))))

        self.assertEqual(tuple(rows[0]), CSV_HEADER)
        self.assertEqual(rows[1], [
            "20261212T211504_brawl_ball.jsonl", "Brawl Ball",
            "2026-12-12 21:15:04", "win", "shelly", "2", "3", "1",
            "1235", "900", "95.4", "2048",
        ])

    def test_an_unknown_field_is_empty_and_never_a_zero_label(self):
        rows = list(csv.reader(io.StringIO(history_csv([
            {"path": "20261212T211504_brawl_ball.jsonl"},
        ]))))

        self.assertEqual(rows[1][:6], [
            "20261212T211504_brawl_ball.jsonl", "", "", "", "", "",
        ])

    def test_a_text_cell_that_looks_like_a_formula_is_written_as_text(self):
        row = dict(ROW, brawler='=HYPERLINK("http://x")', mode="-fast")

        rows = list(csv.reader(io.StringIO(history_csv([row]))))

        self.assertEqual(rows[1][1], "'-fast")
        self.assertEqual(rows[1][4], "'=HYPERLINK(\"http://x\")")

    def test_a_corrupt_number_leaves_the_cell_empty_instead_of_raising(self):
        row = dict(ROW, size="unknown", seconds="?")

        rows = list(csv.reader(io.StringIO(history_csv([row]))))

        self.assertEqual(rows[1][-2:], ["", ""])

    def test_a_brawler_with_a_comma_stays_in_one_cell(self):
        row = dict(ROW, brawler='shelly, "main"')

        rows = list(csv.reader(io.StringIO(history_csv([row]))))

        self.assertEqual(rows[1][4], 'shelly, "main"')

    def test_the_writer_puts_the_file_in_place_and_leaves_no_temporary(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_history_csv([ROW], folder)

            self.assertTrue(path.endswith(".csv"))
            self.assertTrue(os.path.isfile(path))
            self.assertEqual(
                [name for name in os.listdir(folder) if name.endswith(".tmp")], [])
            with open(path, encoding="utf-8", newline="") as handle:
                first = handle.readline()
            self.assertIn("file,mode,ended", first)

    def test_two_exports_in_the_same_second_keep_both_files(self):
        with tempfile.TemporaryDirectory() as folder:
            real = time.strftime

            def frozen(fmt, *args):
                return ("20261213T120000" if fmt == "%Y%m%dT%H%M%S"
                        else real(fmt, *args))

            with mock.patch("vanta.core.history_rows.time.strftime",
                            side_effect=frozen):
                first = write_history_csv([ROW], folder)
                second = write_history_csv([ROW], folder)

            self.assertNotEqual(first, second)
            self.assertEqual(
                sorted(os.path.basename(path) for path in (first, second)),
                ["history-20261213T120000-2.csv",
                 "history-20261213T120000.csv"])
            self.assertEqual(os.path.getsize(first), os.path.getsize(second))

    def test_a_failed_write_takes_the_temporary_and_the_name_away(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch("vanta.core.history_rows.os.replace",
                            side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    write_history_csv([ROW], folder)

            self.assertEqual(os.listdir(folder), [])


if __name__ == "__main__":
    unittest.main()
