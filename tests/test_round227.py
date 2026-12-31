"""0.9.27: memory consistency check and decayed context rates.

* New check `memory_consistency` compares saved stats with the history rows
  and the new action `sync_memory_stats` rebuilds stats by replaying them.
* `context_decayed_rate` weights one context's outcomes by age and
  `effective_rate` blends it, so a stale context fades out while a fresh
  context keeps full weight.
* Status shows `decayed_rate` per context.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from vanta.core import repo_agent

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COPY_FILES = ("pyproject.toml", "README.md", "SECURITY.md", "LICENSE",
              "CREDITS.md", "installer.py", "installer-manifest.json", ".gitignore")
COPY_TESTS = ("test_release_doc.py", "test_readme_flags.py", "test_brand.py")


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _write(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _copy_repo(dest):
    for name in COPY_FILES:
        shutil.copy2(os.path.join(ROOT, name), os.path.join(dest, name))
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(os.path.join(ROOT, "vanta"), os.path.join(dest, "vanta"), ignore=ignore)
    shutil.copytree(os.path.join(ROOT, "tools"), os.path.join(dest, "tools"), ignore=ignore)
    shutil.copytree(os.path.join(ROOT, ".github"), os.path.join(dest, ".github"))
    os.makedirs(os.path.join(dest, "docs"), exist_ok=True)
    for name in os.listdir(os.path.join(ROOT, "docs")):
        if name.endswith(".md"):
            shutil.copy2(os.path.join(ROOT, "docs", name), os.path.join(dest, "docs", name))
    os.makedirs(os.path.join(dest, "scripts"), exist_ok=True)
    shutil.copy2(os.path.join(ROOT, "scripts", "headless_suite.py"),
                 os.path.join(dest, "scripts", "headless_suite.py"))
    os.makedirs(os.path.join(dest, "tests", "fixtures"), exist_ok=True)
    for name in COPY_TESTS:
        shutil.copy2(os.path.join(ROOT, "tests", name), os.path.join(dest, "tests", name))
    shutil.copy2(os.path.join(ROOT, "tests", "fixtures", "releases.json"),
                 os.path.join(dest, "tests", "fixtures", "releases.json"))


def _docs_counts():
    text = _read(os.path.join(ROOT, "docs", "QUALITY.md"))
    found = re.search(r"tree counts ([\d,]+) tests, ([\d,]+) headless", text)
    window = re.search(r"the ([\d,]+) Tk-window", text)
    return {
        "total": int(found.group(1).replace(",", "")),
        "headless": int(found.group(2).replace(",", "")),
        "window": int(window.group(1).replace(",", "")),
    }


def _candidate(kind="sync_version", context="version", score=0.6):
    return {"id": "%s:%s" % (kind, context), "kind": kind, "context": context,
            "title": repo_agent.title_for(kind, context), "reason": "test",
            "base": 0.98, "score": score, "expected": "test"}


def _iso_ago(**delta):
    moment = datetime.now(timezone.utc) - timedelta(**delta)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _memory_with_mismatch():
    memory = repo_agent.empty_memory()
    memory["stats"] = {
        "refresh_tests_cache": {
            "wins": 2, "losses": 0, "tries": 2,
            "last": "2026-12-30T00:00:02Z", "streak": 0, "best_streak": 0,
            "contexts": {
                "tests_cache": {
                    "wins": 1, "losses": 0, "tries": 1,
                    "last": "2026-12-30T00:00:01Z", "streak": 0, "best_streak": 0,
                },
            },
        },
    }
    memory["history"] = [
        {"ts": "2026-12-30T00:00:01Z", "kind": "refresh_tests_cache",
         "context": "tests_cache", "score": 0.3, "ok": True, "detail": "one"},
        {"ts": "2026-12-30T00:00:02Z", "kind": "refresh_tests_cache",
         "context": "tests_cache", "score": 0.4, "ok": True, "detail": "two"},
    ]
    return memory


class MemoryConsistencyTest(unittest.TestCase):
    def test_check_and_sync_action_fixes_context_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            repo_agent._save_memory(tmp, _memory_with_mismatch())
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["memory_consistency"]
            self.assertFalse(check["ok"])
            self.assertIn("refresh_tests_cache/tests_cache wins=1, history=2", check["detail"])
            ranked = repo_agent.decide(repo_agent.observe(tmp, check_ci=False),
                                       repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_memory_stats")
            self.assertEqual(candidate["title"], "rebuild memory stats")
            self.assertEqual(candidate["context"], "memory_consistency")
            self.assertEqual(candidate["base"], 0.87)
            self.assertEqual(candidate["score"], 0.5437)
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertIn("dry run", dry["detail"])
            self.assertEqual(dry["changed"], [".agent/memory.json"])
            before, _state = repo_agent.load_memory(tmp)
            self.assertEqual(
                before["stats"]["refresh_tests_cache"]["contexts"]["tests_cache"]["tries"], 1)
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], [".agent/memory.json"])
            self.assertIn("rebuilt memory stats from 2 history entries", result["detail"])
            after, _state = repo_agent.load_memory(tmp)
            row = after["stats"]["refresh_tests_cache"]["contexts"]["tests_cache"]
            self.assertEqual(row["wins"], 2)
            self.assertEqual(row["tries"], 2)
            self.assertEqual(row["last"], "2026-12-30T00:00:02Z")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["memory_consistency"]
            self.assertTrue(check["ok"], check["detail"])
            self.assertIn("memory stats match 2 history entries", check["detail"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already match 2 history entries", again["detail"])

    def test_rebuild_replays_failures_streaks_and_contexts(self):
        history = [
            {"ts": "2026-12-20T00:00:00Z", "kind": "fix_workflow_hygiene",
             "context": "a.yml", "ok": True},
            {"ts": "2026-12-21T00:00:00Z", "kind": "fix_workflow_hygiene",
             "context": "a.yml", "ok": False},
            {"ts": "2026-12-22T00:00:00Z", "kind": "fix_workflow_hygiene",
             "context": "a.yml", "ok": False},
            {"ts": "2026-12-23T00:00:00Z", "kind": "fix_workflow_hygiene",
             "context": "b.yml", "ok": False},
            {"ts": "2026-12-24T00:00:00Z", "kind": "fix_workflow_hygiene",
             "context": "a.yml", "ok": True},
            {"ts": "2026-12-25T00:00:00Z", "kind": "fix_workflow_hygiene",
             "context": "b.yml", "ok": False},
        ]
        stats = repo_agent._stats_from_history(history)
        kind_row = stats["fix_workflow_hygiene"]
        self.assertEqual(kind_row["wins"], 2)
        self.assertEqual(kind_row["losses"], 4)
        self.assertEqual(kind_row["tries"], 6)
        self.assertEqual(kind_row["last"], "2026-12-25T00:00:00Z")
        self.assertEqual(kind_row["streak"], 2)
        self.assertEqual(kind_row["best_streak"], 2)
        self.assertEqual(kind_row["contexts"]["a.yml"]["wins"], 2)
        self.assertEqual(kind_row["contexts"]["a.yml"]["losses"], 2)
        self.assertEqual(kind_row["contexts"]["a.yml"]["streak"], 0)
        self.assertEqual(kind_row["contexts"]["a.yml"]["best_streak"], 2)
        self.assertEqual(kind_row["contexts"]["a.yml"]["last"], "2026-12-24T00:00:00Z")
        self.assertEqual(kind_row["contexts"]["b.yml"]["losses"], 2)
        self.assertEqual(kind_row["contexts"]["b.yml"]["streak"], 2)
        self.assertEqual(kind_row["contexts"]["b.yml"]["best_streak"], 2)
        missing_ts = repo_agent._stats_from_history([
            {"kind": "k", "context": "c", "ok": True},
        ])
        self.assertIsNone(missing_ts["k"]["last"])
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            memory = repo_agent.empty_memory()
            memory["history"] = history
            memory["stats"] = {"fix_workflow_hygiene": {
                "wins": 0, "losses": 0, "tries": 0, "last": None}}
            repo_agent._save_memory(tmp, memory)
            candidate = _candidate("sync_memory_stats", "memory_consistency")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            loaded, _state = repo_agent.load_memory(tmp)
            self.assertEqual(loaded["stats"], stats)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["memory_consistency"]
            self.assertTrue(check["ok"], check["detail"])
            data = repo_agent.status(tmp)
            contexts = data["per_kind"]["fix_workflow_hygiene"]["contexts"]
            self.assertEqual(contexts["a.yml"]["streak"], 0)
            self.assertEqual(contexts["b.yml"]["streak"], 2)
            self.assertIn("decayed_rate", contexts["a.yml"])

    def test_capped_history_and_invalid_memory_are_safe(self):
        history = [
            {"ts": "2026-12-30T00:00:00Z", "kind": "k", "context": "c", "ok": True}
            for _ in range(repo_agent.HISTORY_CAP)
        ]
        stats = repo_agent._stats_from_history(history)
        memory = repo_agent.empty_memory()
        memory["history"] = history
        memory["stats"] = stats
        ok, detail = repo_agent._memory_consistency_detail(memory, "ok")
        self.assertTrue(ok, detail)
        self.assertIn("history capped at %d" % repo_agent.HISTORY_CAP, detail)
        with tempfile.TemporaryDirectory() as tmp:
            repo_agent._save_memory(tmp, memory)
            candidate = _candidate("sync_memory_stats", "memory_consistency")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"])
            self.assertEqual(result["changed"], [])
            self.assertIn("already match (history capped", result["detail"])
            broken = repo_agent.empty_memory()
            broken["history"] = history
            broken["stats"] = {"k": {"wins": 1, "losses": 0, "tries": 2}}
            repo_agent._save_memory(tmp, broken)
            ok, detail = repo_agent._memory_consistency_detail(broken, "ok")
            self.assertFalse(ok)
            self.assertIn("wins+losses=1, tries=2", detail)
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("history is capped", result["detail"])
            os.remove(os.path.join(tmp, ".agent", "memory.json"))
            checks = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}
            self.assertFalse(checks["memory_validity"]["ok"])
            self.assertTrue(checks["memory_consistency"]["ok"])
            self.assertIn("no valid memory to compare", checks["memory_consistency"]["detail"])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("memory file is not valid", result["detail"])


class ContextDecayedRateTest(unittest.TestCase):
    def test_context_decayed_rate_weights_old_outcomes(self):
        memory = repo_agent.empty_memory()
        memory["history"] = [
            {"ts": _iso_ago(days=14), "kind": "k", "context": "c1", "ok": True},
            {"ts": _iso_ago(days=14), "kind": "k", "context": "c1", "ok": True},
            {"ts": _iso_ago(), "kind": "k", "context": "c2", "ok": False},
            {"ts": _iso_ago(days=7), "kind": "k", "context": "c3", "ok": True},
        ]
        self.assertAlmostEqual(repo_agent.context_decayed_rate("k", "c1", memory), 0.6)
        self.assertAlmostEqual(
            repo_agent.context_decayed_rate("k", "c1", memory, half_life_days=14), 2 / 3)
        self.assertAlmostEqual(repo_agent.context_decayed_rate("k", "c2", memory), 1 / 3)
        self.assertAlmostEqual(repo_agent.context_decayed_rate("k", "c3", memory), 0.6)
        self.assertEqual(repo_agent.context_decayed_rate("k", "new", memory), 0.5)
        bad_ts = repo_agent.empty_memory()
        bad_ts["history"] = [
            {"ts": "not-a-date", "kind": "k", "context": "c", "ok": True},
        ]
        self.assertAlmostEqual(repo_agent.context_decayed_rate("k", "c", bad_ts), 2 / 3)

    def test_effective_rate_uses_context_decay_and_status_shows_it(self):
        fresh = repo_agent.empty_memory()
        fresh["stats"] = {"k": {"wins": 2, "losses": 0, "tries": 2, "contexts": {
            "c": {"wins": 2, "losses": 0, "tries": 2}}}}
        fresh["history"] = [
            {"ts": _iso_ago(), "kind": "k", "context": "c", "ok": True},
            {"ts": _iso_ago(), "kind": "k", "context": "c", "ok": True},
        ]
        stale = repo_agent.empty_memory()
        stale["stats"] = {"k": {"wins": 2, "losses": 0, "tries": 2, "contexts": {
            "c": {"wins": 2, "losses": 0, "tries": 2}}}}
        stale["history"] = [
            {"ts": _iso_ago(days=14), "kind": "k", "context": "c", "ok": True},
            {"ts": _iso_ago(days=14), "kind": "k", "context": "c", "ok": True},
        ]
        self.assertEqual(repo_agent.context_rate("k", "c", stale), 0.75)
        self.assertAlmostEqual(repo_agent.context_decayed_rate("k", "c", stale), 0.6)
        self.assertEqual(repo_agent.effective_rate("k", "c", fresh), 0.75)
        self.assertAlmostEqual(repo_agent.effective_rate("k", "c", stale), 0.705)
        self.assertLess(
            repo_agent.effective_rate("k", "c", stale),
            repo_agent.effective_rate("k", "c", fresh))
        with tempfile.TemporaryDirectory() as tmp:
            repo_agent._save_memory(tmp, stale)
            data = repo_agent.status(tmp)
            self.assertEqual(data["decay_half_life_days"], 7)
            self.assertEqual(data["per_kind"]["k"]["decayed_rate"], 0.6)
            self.assertEqual(
                data["per_kind"]["k"]["contexts"]["c"]["decayed_rate"], 0.6)


class RealRepoTest(unittest.TestCase):
    def test_observe_reports_memory_consistency_on_real_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertIn("memory_consistency", checks)
        self.assertTrue(checks["memory_consistency"]["ok"],
                        checks["memory_consistency"]["detail"])
        self.assertIn("memory stats match", checks["memory_consistency"]["detail"])
        self.assertEqual(observation["version"], "0.9.27")

    def test_real_cycle_fixes_memory_stats_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            repo_agent._save_memory(tmp, _memory_with_mismatch())
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "sync_memory_stats")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                self.assertEqual(first["result"]["changed"], [".agent/memory.json"])
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            self.assertTrue(checks["memory_consistency"]["ok"],
                            checks["memory_consistency"]["detail"])
            self.assertTrue(checks["tests_cache"]["ok"], checks["tests_cache"]["detail"])
            self.assertTrue(checks["docs_counts"]["ok"], checks["docs_counts"]["detail"])
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual([row["kind"] for row in memory["history"][-2:]],
                             ["sync_memory_stats", "refresh_tests_cache"])


if __name__ == "__main__":
    unittest.main()
