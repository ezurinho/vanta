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
        })
        self.assertNotIn("bull", clean["brawlers"])
        self.assertNotIn("nope", clean["brawlers"])
        self.assertEqual(clean["maps"], {"15000010": {"picks": ["shelly", "piper"]}})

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


if __name__ == "__main__":
    unittest.main()
