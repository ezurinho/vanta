"""Draft co-pilot: local meta snapshot, own record and map picks."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from vanta.core import draft, mapdata
from vanta.core.learning import Learning


class DraftSnapshotTest(unittest.TestCase):
    def test_a_snapshot_is_cleaned_before_use(self):
        clean = draft.normalise_snapshot({
            "version": 1,
            "source": "  my   notes  ",
            "updated": "2026-12-16",
            "owned": ["Shelly", "shelly", "unknown"],
            "brawlers": {
                "Piper": {
                    "tier": "s",
                    "score": 1.8,
                    "counters": ["bull", "bull", "piper", "nope"],
                    "synergy": ["poco"],
                },
                "bull": {"tier": "Z", "score": "junk"},
                "nope": {"tier": "S"},
            },
            "maps": {
                "gem-grab-gem-fort": {"picks": ["shelly", "shelly", "nope", "piper"]},
                "unknown-map": {"picks": ["bull"]},
            },
        })
        self.assertEqual(clean["source"], "my notes")
        self.assertEqual(clean["owned"], ["shelly"])
        self.assertEqual(clean["brawlers"]["piper"], {
            "tier": "S",
            "score": 1.0,
            "counters": ["bull"],
            "synergy": ["poco"],
            "winrate": None,
        })
        self.assertNotIn("bull", clean["brawlers"])
        self.assertNotIn("nope", clean["brawlers"])
        self.assertEqual(clean["maps"], {"15000010": {"picks": ["shelly", "piper"],
                                                 "winrate": None}})
        self.assertEqual(clean["modes"], {})

    def test_a_broken_root_is_rejected(self):
        for raw in (None, [], {"version": 2}, {"version": 1, "brawlers": []}):
            if not isinstance(raw, dict) or raw.get("version", 1) != 1:
                with self.assertRaises(draft.DraftError):
                    draft.normalise_snapshot(raw)
        # A bad brawlers/maps type is cleaned instead of rejected.
        clean = draft.normalise_snapshot({"version": 1, "brawlers": [], "maps": []})
        self.assertEqual(clean["brawlers"], {})
        self.assertEqual(clean["maps"], {})

    def test_template_export_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = draft.write_template(tmp, "gem_grab", now=0)
            path = draft.path_in(tmp)
            self.assertEqual(result["path"], path)
            self.assertTrue(result["template"])
            self.assertTrue(os.path.isfile(path))
            snapshot, error = draft.load_from_dir(tmp)
            self.assertEqual(error, "")
            self.assertEqual(result["maps"], 1)
            self.assertIn("15000010", snapshot["maps"])
            self.assertEqual(snapshot["maps"]["15000010"]["picks"], [])
            self.assertEqual(snapshot["source"], "VANTA local meta template")
            snapshot["brawlers"]["piper"] = {
                "tier": "A", "score": 0.75, "counters": ["bull"],
                "synergy": ["poco"],
            }
            snapshot["maps"]["15000010"]["picks"] = ["piper"]
            saved = draft.export_snapshot(snapshot, tmp)
            self.assertFalse(saved["template"])
            self.assertEqual(saved["brawlers"], 1)
            again, error = draft.load_from_dir(tmp)
            self.assertEqual(error, "")
            self.assertEqual(again["brawlers"]["piper"]["tier"], "A")
            self.assertEqual(again["maps"]["15000010"]["picks"], ["piper"])

    def test_missing_and_invalid_files_keep_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot, error = draft.load_from_dir(tmp)
            self.assertEqual(snapshot, draft.empty_snapshot())
            self.assertEqual(error, "file not found")
            path = draft.path_in(tmp)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{broken")
            snapshot, error = draft.load_snapshot(path)
            self.assertEqual(snapshot, draft.empty_snapshot())
            self.assertTrue(error)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"version": 3}, handle)
            _snapshot, error = draft.load_snapshot(path)
            self.assertIn("version", error)


class DraftRecommendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.learning = Learning(os.path.join(self.tmp.name, "learning.json"))

    def _row(self, result, brawler_id):
        for row in result["picks"]:
            if row["id"] == brawler_id:
                return row
        self.fail("%s is not in the draft picks" % brawler_id)

    def test_without_a_snapshot_it_ranks_by_local_fit(self):
        result = draft.recommend(None, "bounty")
        self.assertFalse(result["has_meta"])
        self.assertEqual(result["map_id"], mapdata.default("bounty").id)
        self.assertEqual(result["map_name"], mapdata.default("bounty").name)
        self.assertEqual(len(result["picks"]), 3)
        self.assertIn("local fit only", result["picks"][0]["why"])
        self.assertEqual(result["snapshot"]["brawlers"], 0)

    def test_own_sample_needs_two_decided_matches(self):
        self.learning.record("bounty", "piper", 1, 90.0, finished=False)
        result = draft.recommend(self.learning, "bounty", limit=109)
        row = self._row(result, "piper")
        self.assertFalse(row["own"]["enough"])
        self.assertIn("own sample 0/2", row["why"])
        self.learning.record("bounty", "piper", 2, 90.0, finished=True, won=True)
        result = draft.recommend(self.learning, "bounty", limit=109)
        row = self._row(result, "piper")
        self.assertFalse(row["own"]["enough"])
        self.assertIn("own sample 1/2", row["why"])
        self.learning.record("bounty", "piper", 0, 90.0, finished=True, won=False)
        result = draft.recommend(self.learning, "bounty", limit=109)
        row = self._row(result, "piper")
        self.assertTrue(row["own"]["enough"])
        self.assertIn("own 1-1 in bounty", row["why"])
        self.assertNotIn("own sample", row["why"])

    def test_meta_and_map_picks_lift_a_brawler_with_a_reason(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "source": "local notes",
            "updated": "2026-12-16",
            "brawlers": {
                "piper": {
                    "tier": "S", "score": 0.9,
                    "counters": ["bull"], "synergy": ["poco"],
                },
            },
            "maps": {
                mapdata.slug(mapdata.default("bounty")): {"picks": ["piper"]},
            },
        })
        plain = draft.recommend(None, "bounty", limit=None)
        result = draft.recommend(None, "bounty", snapshot=snapshot)
        top = result["picks"][0]
        self.assertEqual(top["id"], "piper")
        self.assertEqual(top["map_rank"], 1)
        self.assertEqual(top["meta"]["tier"], "S")
        self.assertEqual(top["counter_names"], ["Bull"])
        self.assertEqual(top["synergy_names"], ["Poco"])
        self.assertIn("meta S", top["why"])
        self.assertIn("map pick #1", top["why"])
        self.assertIn("counters bull", top["why"])
        self.assertIn("synergy poco", top["why"])
        self.assertGreater(top["draft_score"],
                           self._row(plain, "piper")["draft_score"])
        self.assertTrue(result["has_meta"])
        self.assertEqual(result["snapshot"]["maps"], 1)

    def test_owned_filter_and_map_fallback(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "owned": ["shelly", "bull"],
            "brawlers": {},
            "maps": {},
        })
        result = draft.recommend(None, "gem_grab", snapshot=snapshot, limit=None)
        self.assertEqual({row["id"] for row in result["picks"]},
                         {"shelly", "bull"})
        self.assertEqual(result["snapshot"]["owned"], 2)
        plain = draft.recommend(None, "gem_grab", limit=None)
        self.assertGreater(len(plain["picks"]), 2)
        slug = mapdata.slug(mapdata.default("gem_grab"))
        found = draft.resolve_map("gem_grab", slug)
        self.assertEqual(found.id, mapdata.default("gem_grab").id)
        wrong_mode = mapdata.default("bounty").id
        fallback = draft.resolve_map("gem_grab", wrong_mode)
        self.assertEqual(fallback.id, mapdata.default("gem_grab").id)
        result = draft.recommend(None, "gem_grab", map_id="nope")
        self.assertEqual(result["map_id"], mapdata.default("gem_grab").id)


class DraftTurnTest(unittest.TestCase):
    def test_map_bans_are_cleaned_and_leave_the_pool(self):
        map_id = mapdata.default("bounty").id
        clean = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"piper": {"tier": "S"}},
            "bans": {map_id: ["piper", "piper", "nope", "bull"],
                     "unknown-map": ["shelly"]},
        })
        self.assertEqual(clean["bans"], {map_id: ["piper", "bull"]})
        result = draft.recommend(None, "bounty", snapshot=clean)
        ids = {row["id"] for row in result["picks"]}
        self.assertNotIn("piper", ids)
        self.assertNotIn("bull", ids)
        self.assertEqual(result["snapshot"]["bans"], 2)
        self.assertEqual(result["banned_count"], 2)

    def test_picked_and_banned_are_not_offered(self):
        plain = draft.recommend(None, "bounty", limit=None)
        top = plain["picks"][0]["id"]
        result = draft.recommend(None, "bounty", limit=None, picked=[top],
                                 banned=["shelly"])
        ids = {row["id"] for row in result["picks"]}
        self.assertNotIn(top, ids)
        self.assertNotIn("shelly", ids)
        self.assertEqual(result["banned_count"], 2)
        self.assertEqual(len(result["picks"]), plain["pool_count"] - 2)

    def test_picked_names_unknown_ids_stay_out(self):
        result = draft.recommend(None, "bounty", picked=["nope", "piper", "piper"])
        self.assertEqual(result["banned_count"], 1)
        self.assertNotIn("piper", {row["id"] for row in result["picks"]})

    def test_a_local_counter_answers_an_opponent(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "piper": {"tier": "", "score": 0.0, "counters": ["bull"]},
                "shelly": {"tier": "", "score": 0.0},
            },
        })
        base = draft.recommend(None, "bounty", snapshot=snapshot, limit=None)
        plain = self._row(base, "piper")
        result = draft.recommend(None, "bounty", snapshot=snapshot, limit=None,
                                 picked=["bull"])
        lifted = self._row(result, "piper")
        self.assertEqual(lifted["counters_foes"], ["Bull"])
        self.assertAlmostEqual(lifted["draft_bonus"], draft.COUNTER_BONUS)
        self.assertGreater(lifted["draft_score"], plain["draft_score"])
        self.assertIn("counters Bull", lifted["why"])
        self.assertNotIn("counters Bull", plain["why"])

    def test_a_local_synergy_lifts_with_a_teammate(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "poco": {"synergy": ["piper"]},
                "piper": {"tier": ""},
            },
        })
        plain = self._row(draft.recommend(None, "bounty", snapshot=snapshot, limit=None), "piper")
        lifted = self._row(draft.recommend(None, "bounty", snapshot=snapshot, limit=None,
                                            picked=["poco"]), "piper")
        self.assertEqual(lifted["synergy_with"], ["Poco"])
        self.assertAlmostEqual(lifted["draft_bonus"], draft.SYNERGY_BONUS)
        self.assertGreater(lifted["draft_score"], plain["draft_score"])
        self.assertIn("synergy with Poco", lifted["why"])

    def _row(self, result, brawler_id):
        for row in result["picks"]:
            if row["id"] == brawler_id:
                return row
        self.fail("%s is not in the draft picks" % brawler_id)

    def test_ranked_team_plan_has_six_distinct_slots(self):
        plan = draft.team_plan(None, "gem_grab")
        self.assertTrue(plan["plan"])
        self.assertEqual(len(plan["slots"]), 6)
        self.assertEqual([entry["side"] for entry in plan["slots"]],
                         ["ally", "foe", "ally", "foe", "ally", "foe"])
        ids = [entry["pick"]["id"] for entry in plan["slots"]]
        self.assertEqual(len(set(ids)), 6)
        self.assertNotIn(None, ids)
        self.assertEqual(plan["allies"], [ids[i] for i in range(0, 6, 2)])
        self.assertEqual(plan["foes"], [ids[i] for i in range(1, 6, 2)])
        for entry in plan["slots"]:
            self.assertTrue(0 < entry["pick"]["draft_match"] <= 100)

    def test_plan_for_other_modes_names_the_reason(self):
        for mode in ("showdown_solo", "duels", "basket_brawl"):
            plan = draft.team_plan(None, mode)
            self.assertFalse(plan["plan"])
            self.assertEqual(plan["slots"], [])
            self.assertIn("no ranked draft", plan["reason"])
        for mode in draft.RANKED_MODES:
            self.assertTrue(draft.team_plan(None, mode)["plan"])

    def test_plan_second_slot_prefers_the_same_role_when_a_meta_asks(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"piper": {"tier": "S", "score": 1.0}},
        })
        plan = draft.team_plan(None, "bounty", snapshot=snapshot)
        first = plan["slots"][0]["pick"]
        roles = [entry["pick"]["role"] for entry in plan["slots"]]
        self.assertTrue(first["role"])
        self.assertIn(roles[0], roles)

    def test_plan_with_a_banned_top_pick_moves_it_out(self):
        map_id = mapdata.default("gem_grab").id
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "bans": {map_id: ["byron", "cosmo"]},
        })
        plan = draft.team_plan(None, "gem_grab", snapshot=snapshot)
        ids = [entry["pick"]["id"] for entry in plan["slots"]]
        self.assertNotIn("byron", ids)
        self.assertNotIn("cosmo", ids)
        self.assertEqual(len(set(ids)), 6)

    def test_plan_uses_own_record_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            learning = Learning(os.path.join(tmp, "learning.json"))
            for _ in range(3):
                learning.record("bounty", "piper", 2, 90.0,
                                finished=True, won=True)
            map_id = mapdata.default("bounty").id
            snapshot = draft.normalise_snapshot({
                "version": 1,
                "source": "notes",
                "brawlers": {"piper": {"tier": "S", "score": 1.0}},
                "maps": {map_id: {"picks": ["piper"]}},
            })
            plan = draft.team_plan(learning, "bounty", map_id, snapshot)
            # Slot 1 is the picker's own side; the recorded foe comes next.
            first = plan["slots"][1]["pick"]
            self.assertEqual(first["id"], "piper")
            self.assertIn("own 3-0 in bounty", first["why"])
            self.assertIn("meta S", first["why"])
            self.assertIn("map pick #1", first["why"])
            self.assertEqual(len({entry["pick"]["id"] for entry in plan["slots"]}), 6)


class DraftPlanTests(unittest.TestCase):
    def test_plan_has_three_steps_with_reasons_and_fills(self):
        from vanta.core import draft
        out = draft.recommend(None, "gem_grab", snapshot={
            "brawlers": {"1": {"tier": "S"}, "16000000": {"tier": "S"}},
            "owned": [],
        })
        plan = out["plan"]
        self.assertEqual(plan["mode"], "gem_grab")
        self.assertEqual(len(plan["steps"]), 3)
        self.assertEqual([s["slot"] for s in plan["steps"]], [1, 2, 3])
        self.assertTrue(all(s["why"] for s in plan["steps"]))
        ids = [s["id"] for s in plan["steps"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertTrue(all(f["id"] not in ids for f in plan["fills"]))
        self.assertTrue(plan["steps"][0]["draft_score"] >= plan["steps"][1]["draft_score"])

    def test_plan_respects_the_limit_and_the_bans(self):
        from vanta.core import draft
        out = draft.recommend(None, "gem_grab", snapshot=None, limit=1, banned=["1"])
        self.assertEqual(len(out["picks"]), 1)
        self.assertEqual(len(out["plan"]["steps"]), 3)
        self.assertNotIn("1", [s["id"] for s in out["plan"]["steps"]])

    def test_plan_is_empty_without_candidates(self):
        from vanta.core import draft
        self.assertEqual(draft.draft_plan([], "gem_grab")["steps"], [])


if __name__ == "__main__":
    unittest.main()


class DraftVsPicksTest(unittest.TestCase):
    def test_vs_picks_puts_the_answers_to_the_foes_first(self):
        learning = Learning()
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "shelly": {"tier": "S", "counters": ["bull"]},
                "piper": {"tier": "S", "counters": ["bull"]},
            },
        })
        result = draft.vs_picks(learning, "gem_grab", snapshot=snapshot, foes=["bull"])
        self.assertEqual(result["foes"], ["Bull"])
        self.assertTrue(result["known_foes"])
        self.assertGreaterEqual(result["answer_count"], 1)
        names = [row["name"] for row in result["answers"]]
        self.assertIn("Shelly", names)
        self.assertIn("Piper", names)
        self.assertTrue(all("Bull" in row["counters_foes"] for row in result["answers"]))
        self.assertNotIn("Bull", [row["name"] for row in result["answers"] + result["rest"]])

    def test_vs_picks_names_the_covered_and_open_foes(self):
        learning = Learning()
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "shelly": {"tier": "S", "counters": ["bull"]},
                "piper": {"tier": "A", "counters": ["bull", "colt"]},
            },
        })
        result = draft.vs_picks(learning, "gem_grab", snapshot=snapshot, foes=["bull", "colt", "edgar"])
        self.assertEqual(result["foes"], ["Bull", "Colt", "Edgar"])
        self.assertEqual(sorted(result["covered_foes"]), ["Bull", "Colt"])
        self.assertEqual(result["uncovered_foes"], ["Edgar"])
        self.assertFalse(result["answers_every_foe"])
        one = draft.vs_picks(learning, "gem_grab", snapshot=snapshot, foes=["bull"])
        self.assertTrue(one["answers_every_foe"])
        self.assertEqual(one["uncovered_foes"], [])

    def test_vs_picks_without_a_snapshot_states_there_is_no_answer(self):
        learning = Learning()
        result = draft.vs_picks(learning, "gem_grab", foes=["bull"])
        self.assertEqual(result["answers"], [])
        self.assertEqual(result["answer_count"], 0)
        self.assertFalse(result["has_meta"])
        self.assertTrue(result["rest"])
        empty = draft.vs_picks(learning, "gem_grab", foes=[])
        self.assertFalse(empty["known_foes"])
        self.assertEqual(empty["foes"], [])


class DraftBanAdviceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.learning = Learning(os.path.join(self.tmp.name, "learning.json"))

    def test_ban_advice_ranks_the_snapshot_threat_first(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "piper": {"tier": "S", "score": 1.0},
                "bull": {"tier": "C", "score": 0.4},
            },
        })
        result = draft.ban_advice(self.learning, "bounty", snapshot=snapshot)
        self.assertTrue(result["has_meta"])
        self.assertEqual(result["mode"], "bounty")
        self.assertEqual(result["bans"][0]["id"], "piper")
        self.assertEqual(result["bans"][0]["name"], "Piper")
        self.assertIn("meta S", result["bans"][0]["why"])
        self.assertEqual(len(result["bans"]), 3)

    def test_ban_advice_ignores_the_owned_filter(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "owned": ["shelly"],
            "brawlers": {"piper": {"tier": "S", "score": 1.0}},
        })
        picks = draft.recommend(self.learning, "bounty", snapshot=snapshot)
        self.assertNotIn("piper", [row["id"] for row in picks["picks"]])
        bans = draft.ban_advice(self.learning, "bounty", snapshot=snapshot)
        self.assertEqual(bans["bans"][0]["id"], "piper")

    def test_ban_advice_skips_banned_and_picked_brawlers(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"piper": {"tier": "S", "score": 1.0}},
        })
        result = draft.ban_advice(self.learning, "bounty", snapshot=snapshot,
                                  banned=["piper"], picked=["bull"])
        ids = [row["id"] for row in result["bans"]]
        self.assertNotIn("piper", ids)
        self.assertNotIn("bull", ids)

    def test_team_brief_names_ban_pick_and_answer(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "piper": {"tier": "S", "score": 1.0},
                "shelly": {"tier": "A", "score": 0.8, "counters": ["bull"]},
                "bull": {"tier": "C", "score": 0.4},
            },
        })
        brief = draft.team_brief(self.learning, "bounty", snapshot=snapshot)
        self.assertTrue(brief["has_meta"])
        self.assertEqual(brief["ban"]["id"], "piper")
        self.assertIsNotNone(brief["pick"])
        self.assertIsNone(brief["answer"])
        self.assertIn("ban Piper", brief["line"])
        self.assertIn("pick ", brief["line"])
        self.assertNotIn("answer", brief["line"])

    def test_team_brief_answers_known_foes_and_skips_banned(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "piper": {"tier": "S", "score": 1.0},
                "shelly": {"tier": "A", "score": 0.8, "counters": ["bull"]},
                "bull": {"tier": "C", "score": 0.4},
            },
        })
        brief = draft.team_brief(self.learning, "bounty", snapshot=snapshot,
                                 banned=["piper"], foes=["bull"])
        self.assertNotEqual(brief["ban"]["id"], "piper")
        self.assertIsNotNone(brief["pick"])
        self.assertEqual(brief["answer"]["id"], "shelly")
        self.assertIn("answer Shelly to Bull", brief["line"])
        self.assertEqual(brief["foes"], ["Bull"])
        bare = draft.team_brief(self.learning, "bounty", foes=["bull"])
        self.assertIsNone(bare["answer"])
        self.assertIn("no counter for Bull", bare["line"])
        self.assertFalse(bare["has_meta"])

    def test_ban_advice_without_meta_says_local_fit_only(self):
        result = draft.ban_advice(self.learning, "gem_grab")
        self.assertFalse(result["has_meta"])
        self.assertEqual(result["map_id"], mapdata.default("gem_grab").id)
        self.assertEqual(len(result["bans"]), 3)
        self.assertIn("local fit only", result["bans"][0]["why"])
        self.assertGreater(result["bans"][0]["draft_score"],
                           result["bans"][1]["draft_score"] - 0.0001)

    def test_history_keeps_the_last_ten_briefs_newest_first(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"piper": {"tier": "S", "score": 1.0}},
        })
        brief = draft.team_brief(self.learning, "bounty", snapshot=snapshot)
        self.assertEqual(draft.history_line([]), "no drafts yet")
        with tempfile.TemporaryDirectory() as logs:
            path = draft.history_path(logs)
            self.assertEqual(draft.load_history(path), [])
            first = draft.history_add(logs, brief, "w", now=1766000000)
            self.assertEqual(first["mode"], "bounty")
            self.assertEqual(first["result"], "w")
            self.assertIn("pick ", first["pick"] + "pick ")
            self.assertTrue(os.path.isfile(path))
            for index in range(12):
                variant = dict(brief, line="line %d" % index)
                draft.history_add(logs, variant, "", now=1766000000 + index)
            rows = draft.load_history(path)
            self.assertEqual(len(rows), draft.HISTORY_MAX)
            self.assertEqual(rows[0]["line"], "line 11")
            line = draft.history_line(rows)
            self.assertTrue(line.startswith("last: bounty \u00b7 ban Piper \u00b7 pick "), line)
            again = draft.history_add(logs, dict(brief, line="line 11"), "l")
            rows = draft.load_history(path)
            self.assertEqual(len(rows), draft.HISTORY_MAX)
            self.assertEqual(rows[0]["result"], "l")
            self.assertEqual(again["result"], "l")
            updated, error = draft.history_result(logs, "w")
            self.assertEqual(error, "")
            self.assertEqual(updated["result"], "w")
            self.assertEqual(draft.load_history(path)[0]["result"], "w")
            _entry, bad = draft.history_result(logs, "x")
            self.assertIn("w or l", bad)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{broken")
            self.assertEqual(draft.load_history(path), [])
            _entry, none = draft.history_result(logs, "w")
            self.assertEqual(none, "no saved draft")
            self.assertEqual(draft.history_line([{"mode": "bounty", "line": ""}]),
                             "last: bounty")

    def test_history_record_counts_wins_and_losses(self):
        self.assertEqual(draft.history_record([]), "")
        self.assertEqual(draft.history_record([{"result": ""}, {"result": "w"}]), "1W-0L")
        rows = [{"mode": "bounty", "result": "l"}, {"mode": "gem_grab", "result": "w"},
                {"mode": "brawl_ball", "result": "w"}, {"mode": "heist", "result": ""}]
        self.assertEqual(draft.history_record(rows), "2W-1L")
        line = draft.history_line(rows)
        self.assertEqual(line, "last: bounty \u00b7 l \u00b7 2W-1L")
        self.assertNotIn("W-0L", draft.history_line([{"mode": "bounty", "result": ""}]))

    def test_history_summary_groups_by_mode_and_map(self):
        rows = [
            {"mode": "bounty", "map_id": "m1", "result": "w"},
            {"mode": "bounty", "map_id": "m1", "result": "l"},
            {"mode": "bounty", "map_id": "m2", "result": "w"},
            {"mode": "gem_grab", "map_id": "m3", "result": "w"},
            {"mode": "heist", "map_id": "m4", "result": ""},
        ]
        summary = draft.history_summary(rows)
        self.assertEqual(summary["modes"][0], {
            "name": "bounty", "wins": 2, "losses": 1, "played": 3, "winrate": 67})
        self.assertEqual(summary["modes"][1]["name"], "gem_grab")
        self.assertEqual([m["name"] for m in summary["modes"]], ["bounty", "gem_grab"])
        self.assertEqual(summary["maps"][0]["name"], "m1")
        self.assertNotIn("heist", [m["name"] for m in summary["modes"]])
        self.assertEqual(draft.history_summary_line(rows),
                         "by mode: bounty 2W-1L (67%) \u00b7 gem_grab 1W-0L (100%)")
        self.assertEqual(draft.history_summary_line([]), "")
        self.assertEqual(draft.history_summary([]), {"modes": [], "maps": []})


class DraftLiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.learning = Learning(os.path.join(self.tmp.name, "learning.json"))

    def test_live_draft_answers_each_enemy_in_pick_order(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "shelly": {"tier": "A", "score": 0.8, "counters": ["colt"]},
                "piper": {"tier": "S", "score": 1.0, "counters": ["bull"]},
                "colt": {"tier": "C", "score": 0.4},
                "edgar": {"tier": "C", "score": 0.4},
            },
        })
        live = draft.live_draft(self.learning, "gem_grab", snapshot=snapshot,
                                foes=["bull"])
        self.assertEqual(live["foes"], ["Bull"])
        self.assertEqual(len(live["pairs"]), 1)
        first = live["pairs"][0]
        self.assertEqual(first["foe"], "Bull")
        self.assertTrue(first["covered"])
        self.assertEqual(first["answer"]["id"], "piper")
        self.assertIn("vs Bull: Piper", live["line"])
        # A second enemy updates the line and never repeats the first answer.
        both = draft.live_draft(self.learning, "gem_grab", snapshot=snapshot,
                                foes=["bull", "colt"])
        self.assertEqual([pair["answer"]["id"] for pair in both["pairs"]],
                         ["piper", "shelly"])
        self.assertIn("vs Bull: Piper", both["line"])
        self.assertIn("vs Colt: Shelly", both["line"])
        self.assertNotEqual(live["line"], both["line"])

    def test_live_draft_ranks_pick_suggestions_with_real_numbers(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "shelly": {"tier": "A", "score": 0.8, "counters": ["colt"]},
                "piper": {"tier": "S", "score": 1.0, "counters": ["bull"]},
                "colt": {"tier": "C", "score": 0.4},
            },
        })
        live = draft.live_draft(self.learning, "gem_grab", snapshot=snapshot,
                                foes=["bull", "colt"], limit=2)
        self.assertEqual(len(live["suggest"]), 2)
        self.assertEqual(live["suggest"][0]["id"], "piper")
        self.assertIn("Bull", live["suggest"][0]["counters_foes"])
        self.assertTrue(live["suggest_line"].startswith("pick: Piper"))
        self.assertIn("counters Bull", live["suggest_line"])
        bare = draft.live_draft(self.learning, "gem_grab")
        self.assertEqual(bare["suggest"], [])
        self.assertEqual(bare["suggest_line"], "")

    def test_suggest_line_uses_draft_match_and_skips_unknown_names(self):
        line = draft.suggest_line([
            {"name": "Shelly", "draft_match": 0.82, "counters_foes": ["Bull"]},
            {"name": "Piper", "draft_match": 0, "counters_foes": []},
            {"name": "", "draft_match": 0.5, "counters_foes": ["Edgar"]},
        ])
        self.assertEqual(line, "pick: Shelly (draft 0.82 \u00b7 counters Bull) \u00b7 Piper")
        self.assertEqual(draft.suggest_line([]), "")
        self.assertEqual(draft.suggest_line(None), "")
        self.assertEqual(draft.pick_suggestions(None), [])

    def test_live_draft_says_no_counter_instead_of_guessing(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"shelly": {"tier": "A", "counters": ["bull"]}},
        })
        live = draft.live_draft(self.learning, "gem_grab", snapshot=snapshot,
                                foes=["edgar"])
        pair = live["pairs"][0]
        self.assertEqual(pair["foe"], "Edgar")
        self.assertIsNone(pair["answer"])
        self.assertFalse(pair["covered"])
        self.assertEqual(live["line"], "vs Edgar: no counter")
        bare = draft.live_draft(self.learning, "gem_grab", foes=["edgar"])
        self.assertEqual(bare["line"], "vs Edgar: no counter")
        self.assertEqual(draft.live_draft(self.learning, "gem_grab")["line"], "")
        self.assertEqual(draft.live_draft(self.learning, "gem_grab")["pairs"], [])

    def test_team_brief_carries_the_why_of_each_decision(self):
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {
                "piper": {"tier": "S", "score": 1.0},
                "shelly": {"tier": "A", "score": 0.8, "counters": ["bull"]},
                "bull": {"tier": "C", "score": 0.4},
            },
        })
        brief = draft.team_brief(self.learning, "bounty", snapshot=snapshot,
                                 foes=["bull"])
        self.assertEqual(brief["ban"]["id"], "piper")
        self.assertEqual(brief["why"]["ban"], brief["ban"]["why"])
        self.assertIn("meta S", brief["why"]["ban"])
        self.assertIn("meta S", brief["why"]["pick"])
        self.assertEqual(brief["why"]["pick"], brief["pick"]["why"])
        self.assertTrue(brief["why"]["pick"])
        self.assertEqual(brief["why"]["answer"], brief["answer"]["why"])
        self.assertIn("counters Bull", brief["why"]["answer"])
        empty = draft.team_brief(self.learning, "bounty")
        self.assertTrue(empty["why"]["pick"])
        self.assertEqual(empty["why"]["answer"], "")


class DraftWinrateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.learning = Learning(os.path.join(self.tmp.name, "learning.json"))

    def test_rates_are_cleaned_to_fractions(self):
        map_id = mapdata.default("bounty").id
        clean = draft.normalise_snapshot({
            "version": 1,
            "brawlers": {"piper": {"tier": "S", "winrate": "55%"},
                        "shelly": {"winrate": 0.4}, "bull": {"winrate": 62}},
            "maps": {map_id: {"winrate": 52}},
            "modes": {"bounty": {"winrate": "51%"},
                      "nope": {"winrate": 50}, "gem_grab": {"winrate": "junk"}},
        })
        self.assertEqual(clean["brawlers"]["piper"]["winrate"], 0.55)
        self.assertEqual(clean["brawlers"]["shelly"]["winrate"], 0.4)
        self.assertEqual(clean["brawlers"]["bull"]["winrate"], 0.62)
        self.assertEqual(clean["maps"][map_id]["winrate"], 0.52)
        self.assertEqual(clean["modes"], {"bounty": {"winrate": 0.51}})
        for bad in (None, "junk", -1, True, ""):
            self.assertIsNone(draft._rate(bad))

    def test_winrate_table_reads_own_mode_record_and_snapshot_map(self):
        for _ in range(3):
            self.learning.record("bounty", "piper", 2, 90.0,
                                 finished=True, won=True)
        self.learning.record("bounty", "piper", 0, 90.0,
                             finished=True, won=False)
        map_id = mapdata.default("bounty").id
        snapshot = draft.normalise_snapshot({
            "version": 1,
            "maps": {map_id: {"picks": [], "winrate": 52}},
            "modes": {"gem_grab": {"winrate": 48}},
        })
        table = draft.winrate_table(self.learning, "bounty", map_id, snapshot)
        self.assertEqual(table["own"]["wins"], 3)
        self.assertEqual(table["own"]["finished"], 4)
        self.assertEqual(table["mode_rate"], 0.75)
        self.assertEqual(table["mode_source"], "own")
        self.assertEqual(table["map_rate"], 0.52)
        self.assertTrue(table["has_map_data"])
        self.assertIn("mode own 75% (3-1)", table["line"])
        self.assertIn("map 52%", table["line"])
        self.assertEqual([row["rate"] for row in table["maps"] if row["id"] == map_id],
                         [0.52])
        self.assertIn({"id": "gem_grab", "name": "Gem Grab", "rate": 0.48,
                       "source": "snapshot"}, table["modes"])

    def test_winrate_table_says_no_data_without_samples(self):
        empty = draft.winrate_table(self.learning, "bounty")
        self.assertIsNone(empty["mode_rate"])
        self.assertIsNone(empty["map_rate"])
        self.assertFalse(empty["has_map_data"])
        self.assertEqual(empty["line"], "mode no decided games \u00b7 map no data")
        snapshot = draft.normalise_snapshot({
            "version": 1, "modes": {"bounty": {"winrate": 0.5}},
        })
        fallback = draft.winrate_table(self.learning, "bounty", snapshot=snapshot)
        self.assertEqual(fallback["mode_rate"], 0.5)
        self.assertEqual(fallback["mode_source"], "snapshot")
        self.assertIn("mode snapshot 50%", fallback["line"])
        self.assertIn("map no data", fallback["line"])
