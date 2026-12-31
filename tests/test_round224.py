"""0.9.23: UCB exploration, trend, adaptive cooldown and installer deps.

* UCB bonus and trend helpers, adaptive cooldown backoff after failed retries.
* `choose_candidate` uses the UCB score to pick among close lower actions.
* New check `installer_deps` and action `sync_installer_deps` keep
  `installer-manifest.json` aligned with the pyproject runtime dependencies.
* `status` and the CLI show the trend and the UCB bonus.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from vanta.core import agent_cli, repo_agent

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


def _manifest_without_pillow(path):
    data = json.loads(_read(path))
    data["dependencies"] = [item for item in data["dependencies"]
                            if not item.lower().startswith("pillow")]
    _write(path, json.dumps(data, indent=2) + "\n")


class LearningV3Test(unittest.TestCase):
    def test_ucb_bonus_and_score_reward_uncertain_kinds(self):
        memory = repo_agent.empty_memory()
        memory["stats"] = {
            "top": {"wins": 4, "losses": 0, "tries": 4, "last": "t"},
            "fresh": {"wins": 0, "losses": 0, "tries": 0, "last": None},
        }
        self.assertEqual(repo_agent.total_tries(memory), 4)
        self.assertGreater(repo_agent.ucb_bonus("fresh", memory),
                           repo_agent.ucb_bonus("top", memory))
        candidate = {"kind": "top", "base": 0.8, "score": 0.6}
        expected = 0.6 + repo_agent.UCB_WEIGHT * 0.8 * repo_agent.ucb_bonus("top", memory)
        self.assertAlmostEqual(repo_agent.ucb_score(candidate, memory), expected, places=10)
        self.assertEqual(repo_agent.ucb_score(None, memory), 0.0)

    def test_choose_candidate_uses_ucb_to_pick_among_close_lower_actions(self):
        memory = repo_agent.empty_memory()
        memory["stats"] = {
            "top": {"wins": 4, "losses": 0, "tries": 4, "last": "t"},
            "tried": {"wins": 1, "losses": 0, "tries": 1, "last": "t"},
        }
        top = {"kind": "top", "context": "x", "base": 0.98, "score": 0.90}
        tried = {"kind": "tried", "context": "y", "base": 0.95, "score": 0.70}
        fresh = {"kind": "fresh", "context": "z", "base": 1.0, "score": 0.55}
        chosen, explored = repo_agent.choose_candidate([top, tried, fresh], memory)
        # The old rule only tried untried kinds; UCB prefers the tried kind
        # here because its UCB score is higher than the untried one.
        self.assertEqual(chosen["kind"], "tried")
        self.assertTrue(explored)
        # Among two untried kinds, UCB prefers the higher base when scores
        # are close, even if its raw score is a little lower.
        low = {"kind": "low", "context": "a", "base": 0.7, "score": 0.56}
        high = {"kind": "high", "context": "b", "base": 1.0, "score": 0.55}
        chosen, explored = repo_agent.choose_candidate([top, low, high], memory)
        self.assertEqual(chosen["kind"], "high")
        self.assertTrue(explored)
        # With fewer tries on the top kind there is no exploration yet.
        memory["stats"]["top"]["tries"] = 2
        chosen, explored = repo_agent.choose_candidate([top, tried, fresh], memory)
        self.assertEqual(chosen["kind"], "top")
        self.assertFalse(explored)

    def test_trend_and_ucb_bonus_show_in_status_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            for _ in range(10):
                repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            for _ in range(2):
                repo_agent.learn(candidate, {"ok": False, "detail": "no"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.trend("sync_version", memory), "down")
            self.assertLess(repo_agent.trend_delta("sync_version", memory), 0)
            data = repo_agent.status(tmp)
            row = data["per_kind"]["sync_version"]
            self.assertEqual(row["trend"], "down")
            self.assertLess(row["trend_delta"], 0)
            self.assertGreater(row["ucb_bonus"], 0)
            self.assertEqual(data["ucb_weight"], repo_agent.UCB_WEIGHT)
            self.assertEqual(data["trend_epsilon"], repo_agent.TREND_EPSILON)
            self.assertEqual(data["cooldown_backoff_cap"], repo_agent.COOLDOWN_BACKOFF_CAP)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["status"], root=tmp)
            self.assertEqual(code, 0)
            text = out.getvalue()
            self.assertIn("trend down", text)
            self.assertIn("ucb ", text)
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            for _ in range(6):
                repo_agent.learn(candidate, {"ok": False, "detail": "no"}, root=tmp)
            for _ in range(8):
                repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.trend("sync_version", memory), "up")
            self.assertGreater(repo_agent.trend_delta("sync_version", memory), 0)

    def test_adaptive_cooldown_doubles_on_failed_retries(self):
        day = 24 * 3600
        self.assertEqual(repo_agent.cooldown_seconds(0), repo_agent.BLOCK_COOLDOWN_S)
        self.assertEqual(repo_agent.cooldown_seconds(2), 7 * day)
        self.assertEqual(repo_agent.cooldown_seconds(3), 14 * day)
        self.assertEqual(repo_agent.cooldown_seconds(4), 28 * day)
        self.assertEqual(repo_agent.cooldown_seconds(5), 28 * day)
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertLessEqual(repo_agent.cooldown_left(memory["blocked"][0]), 7 * day + 5)
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            entry = memory["blocked"][0]
            self.assertEqual(entry["failures"], 3)
            self.assertGreater(repo_agent.cooldown_left(entry), 7 * day)
            self.assertLessEqual(repo_agent.cooldown_left(entry), 14 * day + 5)
            # Eight days later the 14-day cooldown still holds the action.
            entry["since"] = _iso_ago(days=8)
            self.assertTrue(repo_agent.is_blocked(memory, "sync_version", "version"))
            entry["since"] = _iso_ago(days=15)
            self.assertFalse(repo_agent.is_blocked(memory, "sync_version", "version"))


class InstallerDepsTest(unittest.TestCase):
    def test_runtime_dependencies_reads_core_and_live_and_skips_tomli(self):
        expected, order = repo_agent._runtime_dependencies(ROOT)
        self.assertIn("psutil", order)
        self.assertIn("pillow", order)
        self.assertNotIn("tomli", order)
        self.assertEqual(expected["pillow"], "pillow>=10.0")
        self.assertEqual(expected["psutil"], "psutil>=5.9")

    def test_installer_deps_check_and_sync_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            manifest = os.path.join(tmp, "installer-manifest.json")
            _manifest_without_pillow(manifest)
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["installer_deps"]
            self.assertFalse(check["ok"])
            self.assertIn("misses pillow>=10.0", check["detail"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_installer_deps")
            self.assertEqual(candidate["title"], "sync installer deps")
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertIn("dry run", dry["detail"])
            self.assertNotIn("pillow", _read(manifest))
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], ["installer-manifest.json"])
            self.assertIn("pillow>=10.0", _read(manifest))
            after = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in after["checks"]}["installer_deps"]
            self.assertTrue(check["ok"], check["detail"])
            self.assertIn("6 runtime dependencies", check["detail"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already match", again["detail"])
            # A changed floor is updated in place and keeps the list order.
            data = json.loads(_read(manifest))
            data["dependencies"] = [
                "numpy>=1.0" if item.startswith("numpy") else item
                for item in data["dependencies"]]
            _write(manifest, json.dumps(data, indent=2) + "\n")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_deps"]
            self.assertFalse(check["ok"])
            self.assertIn("has numpy>=1.0, expected numpy>=1.26", check["detail"])
            fixed = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(fixed["ok"], fixed["detail"])
            text = _read(manifest)
            self.assertIn("numpy>=1.26", text)
            self.assertLess(text.index("numpy"), text.index("psutil"))

    def test_installer_deps_handles_missing_and_broken_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            manifest = os.path.join(tmp, "installer-manifest.json")
            os.remove(manifest)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_deps"]
            self.assertFalse(check["ok"])
            self.assertIn("is missing", check["detail"])
            candidate = _candidate("sync_installer_deps", "installer_manifest")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("is missing", result["detail"])
            _write(manifest, "{broken")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_deps"]
            self.assertFalse(check["ok"])
            self.assertIn("not valid JSON", check["detail"])
            _write(manifest, "{}")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_deps"]
            self.assertFalse(check["ok"])
            self.assertIn("no dependencies list", check["detail"])

    def test_observe_reports_installer_deps_on_real_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertIn("installer_deps", checks)
        self.assertTrue(checks["installer_deps"]["ok"], checks["installer_deps"]["detail"])
        self.assertEqual(observation["version"], "0.9.28")

    def test_real_cycle_fixes_installer_deps_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            repo_agent._save_memory(tmp, repo_agent.empty_memory())
            manifest = os.path.join(tmp, "installer-manifest.json")
            _manifest_without_pillow(manifest)
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "sync_installer_deps")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                self.assertIn("pillow>=10.0", _read(manifest))
                memory, state = repo_agent.load_memory(tmp)
                self.assertEqual(state, "ok")
                self.assertEqual(memory["history"][-1]["kind"], "sync_installer_deps")
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            self.assertTrue(checks["installer_deps"]["ok"], checks["installer_deps"]["detail"])
            self.assertTrue(checks["tests_cache"]["ok"], checks["tests_cache"]["detail"])
            self.assertTrue(checks["docs_counts"]["ok"], checks["docs_counts"]["detail"])
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual([row["kind"] for row in memory["history"]],
                             ["sync_installer_deps", "refresh_tests_cache"])


if __name__ == "__main__":
    unittest.main()
