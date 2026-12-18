"""`vanta draft --read`: the draft names seen on screen become the next pick."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from vanta.core import draft, draft_cli, draft_reader
from vanta.core.learning import Learning


class DraftReaderTest(unittest.TestCase):
    def test_state_reads_named_lines_and_plain_lines(self):
        state = draft_reader.draft_state(
            "bans: bull, piper\nallies: shelly\nfoes: edgar\ncolt")
        self.assertEqual(state["bans"], ["bull", "piper"])
        self.assertEqual(state["allies"], ["shelly"])
        self.assertEqual(state["foes"], ["edgar", "colt"])
        self.assertEqual(state["unknown"], [])
        self.assertEqual(state["conflicts"], [])

    def test_state_accepts_display_names_and_keeps_unknown_names(self):
        state = draft_reader.draft_state("foes: El Primo, notabrawler")
        self.assertEqual(state["foes"], ["elprimo"])
        self.assertEqual(state["unknown"], ["notabrawler"])
        self.assertEqual(draft_reader.draft_state(""), {
            "bans": [], "allies": [], "foes": [], "unknown": [], "conflicts": []})

    def test_state_reports_a_name_read_on_both_sides_once(self):
        state = draft_reader.draft_state("allies: shelly\nfoes: shelly, bull")
        self.assertEqual(state["allies"], ["shelly"])
        self.assertEqual(state["foes"], ["bull"])
        self.assertEqual(state["conflicts"], ["shelly"])

    def test_whose_turn_follows_bans_then_alternates(self):
        self.assertEqual(draft_reader.whose_turn({}), "bans")
        full = {"bans": list("abcdef")}
        self.assertEqual(draft_reader.whose_turn(full), "ally")
        self.assertEqual(draft_reader.whose_turn(dict(full, foes=["bull"])), "ally")
        self.assertEqual(draft_reader.whose_turn(dict(full, allies=["shelly"]), first="foe"), "foe")
        self.assertEqual(draft_reader.whose_turn(dict(full, allies=["shelly"], foes=["bull"]), first="foe"), "foe")

    def test_live_advice_answers_the_known_foes_when_it_is_our_turn(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"shelly": {"tier": "S", "counters": ["bull"]}},
        })
        bans = "bans: piper, colt, edgar, crow, leon, emz\n"
        result = draft_reader.live_advice(Learning(), "gem_grab", snapshot=snapshot,
                                          text=bans + "foes: bull", first="ally")
        self.assertEqual(result["turn"], "ally")
        self.assertEqual(result["foes"], ["Bull"])
        self.assertIn("Shelly", [row["name"] for row in result["picks"]])
        self.assertEqual(result["covered_foes"], ["Bull"])
        self.assertEqual(result["uncovered_foes"], [])

    def test_live_advice_counter_picks_when_it_is_their_turn(self):
        bans = "bans: edgar, crow, leon, emz, colt, piper"
        bans += chr(10)
        result = draft_reader.live_advice(Learning(), "gem_grab", None,
                                          bans + "allies: shelly, piper, nita", first="foe")
        self.assertEqual(result["turn"], "foe")
        self.assertEqual(len(result["picks"]), 3)
        self.assertNotIn("Shelly", [row["name"] for row in result["picks"]])

    def test_live_advice_answers_the_ban_phase_with_ban_targets(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"piper": {"tier": "S", "score": 1.0}},
        })
        result = draft_reader.live_advice(Learning(), "bounty", snapshot=snapshot,
                                          text="bans: bull", first="ally")
        self.assertEqual(result["turn"], "bans")
        self.assertEqual(result["kind"], "ban")
        self.assertEqual(result["picks"][0]["name"], "Piper")
        self.assertNotIn("Bull", [row["name"] for row in result["picks"]])
        text = draft_reader.format_live(result)
        self.assertIn("turn: bans", text)
        self.assertIn("1 ban Piper", text)

    def test_format_live_names_the_turn_and_unknown_names(self):
        text = draft_reader.format_live({
            "mode": "gem_grab", "turn": "ally", "bans": [], "allies": [],
            "foes": ["Bull"], "unknown": ["wat"], "conflicts": [],
            "picks": [{"name": "Shelly", "draft_match": 55}],
            "covered_foes": [], "uncovered_foes": ["Bull"], "answers_every_foe": False})
        self.assertIn("turn: you", text)
        self.assertIn("not a roster name: wat", text)
        self.assertIn("answers 0 of 1 foes; open: Bull", text)
        self.assertIn("1 Shelly 55%", text)
        empty = draft_reader.format_live({"mode": "gem_grab", "turn": "them",
                                          "picks": [], "foes": []})
        self.assertIn("no pick to suggest", empty)


class DraftReadCliTest(unittest.TestCase):
    def _run(self, argv, logs=None):
        out, err = io.StringIO(), io.StringIO()
        logs = logs or tempfile.gettempdir()
        with mock.patch.object(draft_cli, "logs_dir", return_value=logs), \
                mock.patch.object(draft_cli, "Learning", return_value=mock.MagicMock()):
            with redirect_stdout(out), redirect_stderr(err):
                code = draft_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_read_flag_prints_the_live_pick(self):
        with tempfile.TemporaryDirectory() as logs:
            with open(draft.path_in(logs), "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "brawlers": {"shelly": {"tier": "S", "counters": ["bull"]}}}, handle)
            bans = "bans: piper, colt, edgar, crow, leon, emz\n"
            code, out, _err = self._run(["--mode", "gem_grab", "--read", bans + "foes: bull"], logs=logs)
        self.assertEqual(code, 0, out)
        self.assertIn("live draft", out)
        self.assertIn("turn: you", out)
        self.assertIn("Shelly", out)

    def test_read_flag_json_round_trips(self):
        code, out, _err = self._run(["--mode", "gem_grab", "--read", "foes: edgar", "--json"])
        self.assertEqual(code, 0, out)
        data = json.loads(out)
        self.assertEqual(data["turn"], "bans")
        self.assertEqual(data["foes"], ["Edgar"])
        self.assertEqual(len(data["picks"]), 3)
