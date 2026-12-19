"""`vanta draft`: the six-slot draft plan on stdout, no window, writes nothing."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from vanta.core import draft, draft_cli


class DraftCliTest(unittest.TestCase):
    def _run(self, argv, logs=None):
        out, err = io.StringIO(), io.StringIO()
        logs = logs or tempfile.gettempdir()
        with mock.patch.object(draft_cli, "logs_dir", return_value=logs), \
                mock.patch.object(draft_cli, "Learning", return_value=mock.MagicMock()):
            with redirect_stdout(out), redirect_stderr(err):
                code = draft_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_default_plan_names_the_mode_and_six_slots(self):
        code, out, _err = self._run(["--mode", "gem_grab"])
        self.assertEqual(code, 0)
        self.assertIn("draft plan", out)
        self.assertIn("meta: local fit only", out)
        lines = [line for line in out.splitlines()
                 if line[:2] in ("1 ", "2 ", "3 ", "4 ", "5 ", "6 ")]
        self.assertEqual(len(lines), 6)
        self.assertIn("ally", lines[0])
        self.assertIn("foe", lines[1])

    def test_json_plan_round_trips(self):
        code, out, _err = self._run(["--mode", "bounty", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(data["plan"])
        self.assertEqual(len(data["slots"]), 6)
        self.assertEqual(data["mode"], "bounty")

    def test_snapshot_in_the_logs_folder_is_read(self):
        from vanta.core import mapdata
        with tempfile.TemporaryDirectory() as logs:
            snapshot = draft.normalise_snapshot({
                "version": 1,
                "brawlers": {"piper": {"tier": "S", "score": 1.0}},
                "maps": {mapdata.default("gem_grab").id: {"picks": ["piper"]}},
                "bans": {mapdata.default("gem_grab").id: ["byron"]},
            })
            draft.save_snapshot(draft.path_in(logs), snapshot)
            code, out, _err = self._run(["--mode", "gem_grab"], logs)
            self.assertEqual(code, 0)
            self.assertIn("meta: local meta", out)
            self.assertIn("1 bans", out)
            self.assertNotIn("Byron", out)

    def test_unknown_mode_and_foreign_map_exit_two(self):
        code, out, err = self._run(["--mode", "nope"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("unknown mode", err)
        code, _out, err = self._run(["--mode", "bounty", "--map", "15000010"])
        self.assertEqual(code, 2)
        self.assertIn("not in mode", err)

    def test_vs_flag_prints_the_answers_to_the_foes(self):
        with tempfile.TemporaryDirectory() as logs:
            with open(draft.path_in(logs), "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "brawlers": {"shelly": {"tier": "S", "counters": ["bull"]}}}, handle)
            code, out, _err = self._run(["--mode", "gem_grab", "--vs", "bull"], logs=logs)
        self.assertEqual(code, 0)
        self.assertIn("vs picks", out)
        self.assertIn("vs Bull", out)
        self.assertIn("answers Bull", out)
        self.assertNotIn("draft plan", out)

    def test_vs_flag_prints_how_many_foes_are_answered(self):
        with tempfile.TemporaryDirectory() as logs:
            with open(draft.path_in(logs), "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "brawlers": {"shelly": {"tier": "S", "counters": ["bull"]}}}, handle)
            code, out, _err = self._run(["--mode", "gem_grab", "--vs", "bull,edgar"], logs=logs)
        self.assertEqual(code, 0, out)
        self.assertIn("answers 1 of 2 foes; open: Edgar", out)

    def test_vs_flag_json_round_trips_and_unknown_foe_lists_fits(self):
        with tempfile.TemporaryDirectory() as logs:
            code, out, _err = self._run(["--mode", "gem_grab", "--vs", "shelly,piper", "--json"], logs=logs)
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["foes"], ["Shelly", "Piper"])
            self.assertEqual(data["answers"], [])
            self.assertTrue(data["rest"])
            code, out, _err = self._run(["--mode", "gem_grab", "--vs", "bull"], logs=logs)
            self.assertEqual(code, 0)
            self.assertIn("no snapshotted counter", out)
            self.assertIn("best local fits instead", out)

    def test_ban_flag_prints_the_threats_and_skips_banned(self):
        with tempfile.TemporaryDirectory() as logs:
            with open(draft.path_in(logs), "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "brawlers": {
                    "piper": {"tier": "S", "score": 1.0},
                    "bull": {"tier": "C", "score": 0.4},
                }}, handle)
            code, out, _err = self._run(["--mode", "bounty", "--ban"], logs=logs)
            self.assertEqual(code, 0, out)
            self.assertIn("ban these", out)
            self.assertIn("1 Piper", out)
            self.assertIn("meta S", out)
            self.assertNotIn("local fit only", out)
            code, out, _err = self._run(["--mode", "bounty", "--ban", "--banned", "piper"], logs=logs)
            self.assertEqual(code, 0, out)
            self.assertNotIn("Piper", out)

    def test_ban_flag_json_round_trips(self):
        code, out, _err = self._run(["--mode", "gem_grab", "--ban", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(len(data["bans"]), 3)
        self.assertTrue(data["map_name"])

    def test_brief_flag_prints_one_line_with_ban_pick_and_answer(self):
        with tempfile.TemporaryDirectory() as logs:
            with open(draft.path_in(logs), "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "brawlers": {
                    "piper": {"tier": "S", "score": 1.0},
                    "shelly": {"tier": "A", "score": 0.8, "counters": ["bull"]},
                }}, handle)
            code, out, _err = self._run(["--mode", "bounty", "--brief"], logs=logs)
            self.assertEqual(code, 0, out)
            self.assertIn("brief \u00b7 bounty", out)
            self.assertIn("ban Piper", out)
            self.assertIn("pick ", out)
            self.assertNotIn("local fit only", out)
            code, out, _err = self._run(["--mode", "bounty", "--brief", "--vs", "bull"], logs=logs)
            self.assertEqual(code, 0, out)
            self.assertIn("answer Shelly to Bull", out)
            code, out, _err = self._run(["--mode", "bounty", "--brief", "--json"], logs=logs)
            self.assertEqual(code, 0, out)
            data = json.loads(out)
            self.assertEqual(data["ban"]["id"], "piper")
            self.assertIn("id", data["pick"])
            self.assertIn("line", data)

    def test_history_flag_saves_the_brief_and_prints_the_line(self):
        with tempfile.TemporaryDirectory() as logs:
            code, out, _err = self._run(["--mode", "bounty", "--history"], logs=logs)
            self.assertEqual(code, 0, out)
            self.assertIn("history \u00b7 1 drafts", out)
            self.assertIn("last: bounty", out)
            path = draft.history_path(logs)
            self.assertTrue(os.path.isfile(path))
            rows = draft.load_history(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["result"], "")
            code, out, _err = self._run(["--mode", "bounty", "--history", "--result", "w"], logs=logs)
            self.assertEqual(code, 0, out)
            self.assertIn("\u00b7 w", out)
            self.assertIn("history \u00b7 1 drafts \u00b7 1W-0L", out)
            code, out, _err = self._run(["--result", "l"], logs=logs)
            self.assertEqual(code, 0, out)
            self.assertIn("history \u00b7 1 drafts \u00b7 0W-1L", out)
            self.assertEqual(draft.load_history(path)[0]["result"], "l")
            code, out, _err = self._run(["--mode", "bounty", "--history", "--result", "w", "--json"], logs=logs)
            self.assertEqual(code, 0, out)
            data = json.loads(out)
            self.assertEqual(data["entry"]["result"], "w")
            self.assertTrue(data["line"].startswith("last: bounty"))
            self.assertEqual(data["summary"]["modes"][0]["name"], "bounty")
            code, text, _err = self._run(["--result", "l", "--json"], logs=logs)
            self.assertEqual(code, 0, text)
            self.assertEqual(json.loads(text)["summary"]["modes"][0]["winrate"], 0)
            code, text, _err = self._run(["--history", "--mode", "gem_grab"], logs=logs)
            self.assertEqual(code, 0, text)
            self.assertIn("by mode: bounty 0W-1L (0%)", text)
            code, _out, err = self._run(["--result", "q"], logs=logs)
            self.assertEqual(code, 2)
            self.assertIn("w or l", err)

    def test_mode_without_ranked_draft_says_so(self):
        code, out, _err = self._run(["--mode", "showdown_solo"])
        self.assertEqual(code, 0)
        self.assertIn("no ranked draft", out)


if __name__ == "__main__":
    unittest.main()
