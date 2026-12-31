"""0.9.28: workflow release assets check and adaptive exploration.

* New check `workflow_release_assets` and action `sync_workflow_release_assets`
  keep the Windows release workflow publishing and verifying all six release
  assets.
* `explore_ratio` lowers the close-action threshold when the top kind trends
  down, so a close alternative can be tried sooner; status shows the ratio.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

from vanta.core import repo_agent

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COPY_FILES = ("pyproject.toml", "README.md", "SECURITY.md", "LICENSE",
              "CREDITS.md", "installer.py", "installer-manifest.json", ".gitignore")
COPY_TESTS = ("test_release_doc.py", "test_readme_flags.py", "test_brand.py")
WORKFLOW_REL = ".github/workflows/windows-release.yml"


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


def _candidate(kind="sync_version", context="version", score=0.6, base=0.98):
    return {"id": "%s:%s" % (kind, context), "kind": kind, "context": context,
            "title": repo_agent.title_for(kind, context), "reason": "test",
            "base": base, "score": score, "expected": "test"}


def _strip_workflow_assets(tmp):
    path = os.path.join(tmp, ".github", "workflows", "windows-release.yml")
    text = _read(path)
    text = re.sub(r'^[ \t]*"dist/release-manifest\.json\.sig",?\n', "", text, flags=re.M)
    text = re.sub(r'^[ \t]*"LICENSE",?\n', "", text, flags=re.M)
    text = text.replace(" --pattern release-manifest.json.sig", "")
    text = text.replace(" --pattern LICENSE", "")
    _write(path, text)
    return path


class WorkflowReleaseAssetsTest(unittest.TestCase):
    def test_check_and_sync_action_adds_publish_and_verify_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            path = _strip_workflow_assets(tmp)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["workflow_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("misses publish assets:", check["detail"])
            self.assertIn("misses verify patterns:", check["detail"])
            self.assertIn("release-manifest.json.sig", check["detail"])
            self.assertIn("LICENSE", check["detail"])
            ranked = repo_agent.decide(repo_agent.observe(tmp, check_ci=False),
                                       repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_workflow_release_assets")
            self.assertEqual(candidate["title"], "sync workflow release assets")
            self.assertEqual(candidate["context"], "workflow_release_assets")
            self.assertEqual(candidate["base"], 0.81)
            self.assertEqual(candidate["score"], round(0.81 * 0.625, 4))
            before = _read(path)
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertIn("dry run", dry["detail"])
            self.assertEqual(dry["changed"], [WORKFLOW_REL])
            self.assertEqual(_read(path), before)
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], [WORKFLOW_REL])
            self.assertIn("added release assets to", result["detail"])
            text = _read(path)
            self.assertIn('"dist/release-manifest.json.sig"', text)
            self.assertIn('"LICENSE"', text)
            self.assertIn("--pattern release-manifest.json.sig", text)
            self.assertIn("--pattern LICENSE", text)
            after = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["workflow_release_assets"]
            self.assertTrue(after["ok"], after["detail"])
            self.assertIn("publishes and verifies all 6 release assets", after["detail"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already publishes and verifies", again["detail"])

    def test_missing_workflow_and_missing_lists_fail_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            path = os.path.join(tmp, ".github", "workflows", "windows-release.yml")
            os.remove(path)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["workflow_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("%s is missing" % WORKFLOW_REL, check["detail"])
            candidate = _candidate("sync_workflow_release_assets", "workflow_release_assets")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("%s is missing" % WORKFLOW_REL, result["detail"])
            _write(path, "name: Windows release\non: workflow_dispatch\n")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["workflow_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("has no $files list", check["detail"])
            self.assertIn("has no gh release download line", check["detail"])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("has no $files list", result["detail"])
            _write(path, (
                "name: Windows release\non: workflow_dispatch\n"
                "jobs:\n  release:\n    steps:\n      - run: |\n"
                "          $files = @(\n"
                '            "dist/VANTA.exe",\n'
                '            "dist/VANTA-Setup-$version.exe",\n'
                '            "LICENSE",\n'
                '            "dist/SHA256SUMS.txt",\n'
                '            "dist/release-manifest.json",\n'
                '            "dist/release-manifest.json.sig"\n'
                "          )\n"))
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["workflow_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("has no gh release download line", check["detail"])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("has no gh release download line", result["detail"])

    def test_verify_patterns_accept_setup_name_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            path = os.path.join(tmp, ".github", "workflows", "windows-release.yml")
            text = _read(path)
            self.assertIn("--pattern $setupName", text)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["workflow_release_assets"]
            self.assertTrue(check["ok"], check["detail"])


class ExploreRatioTest(unittest.TestCase):
    def test_explore_ratio_drops_when_top_trends_down(self):
        memory = repo_agent.empty_memory()
        memory["stats"]["top"] = {
            "wins": 6, "losses": 4, "tries": 10, "last": "t",
            "contexts": {"c": {"wins": 6, "losses": 4, "tries": 10,
                               "streak": 4, "best_streak": 4, "last": "t"}},
        }
        memory["history"] = (
            [{"ts": "2026-12-31T00:00:00Z", "kind": "top", "context": "c",
              "score": 0.6, "ok": True, "detail": "ok"} for _ in range(6)]
            + [{"ts": "2026-12-31T00:00:00Z", "kind": "top", "context": "c",
                "score": 0.6, "ok": False, "detail": "no"} for _ in range(4)])
        self.assertEqual(repo_agent.trend("top", memory), "down")
        self.assertEqual(repo_agent.explore_ratio("top", memory),
                         repo_agent.EXPLORE_DOWN_RATIO)
        self.assertEqual(repo_agent.explore_ratio("fresh", memory),
                         repo_agent.EXPLORE_RATIO)
        with tempfile.TemporaryDirectory() as tmp:
            repo_agent._save_memory(tmp, memory)
            data = repo_agent.status(tmp)
        self.assertEqual(data["explore_down_ratio"], 0.5)
        self.assertEqual(data["explore_after"], 4)

    def test_choose_candidate_uses_lower_ratio_when_top_trends_down(self):
        top = _candidate("sync_version", "version", score=0.6, base=0.98)
        lower = _candidate("other_kind", "other", score=0.33, base=0.5)
        memory = repo_agent.empty_memory()
        memory["stats"]["sync_version"] = {
            "wins": 6, "losses": 4, "tries": 10, "last": "t",
            "contexts": {"version": {"wins": 6, "losses": 4, "tries": 10,
                                     "streak": 4, "best_streak": 4, "last": "t"}},
        }
        memory["stats"]["other_kind"] = {
            "wins": 6, "losses": 4, "tries": 10, "last": "t",
            "contexts": {"other": {"wins": 6, "losses": 4, "tries": 10,
                                   "last": "t"}},
        }
        memory["history"] = (
            [{"ts": "2026-12-31T00:00:00Z", "kind": "sync_version",
              "context": "version", "score": 0.6, "ok": True, "detail": "ok"}
             for _ in range(6)]
            + [{"ts": "2026-12-31T00:00:00Z", "kind": "sync_version",
                "context": "version", "score": 0.6, "ok": False, "detail": "no"}
               for _ in range(4)])
        self.assertLess(repo_agent.ucb_score(lower, memory),
                        repo_agent.ucb_score(top, memory))
        chosen, explored = repo_agent.choose_candidate([top, lower], memory)
        self.assertEqual(chosen["kind"], "other_kind")
        self.assertTrue(explored)
        steady = repo_agent.empty_memory()
        steady["stats"]["sync_version"] = {
            "wins": 10, "losses": 0, "tries": 10, "last": "t",
            "contexts": {"version": {"wins": 10, "losses": 0, "tries": 10,
                                     "last": "t"}},
        }
        steady["stats"]["other_kind"] = memory["stats"]["other_kind"]
        steady["history"] = [
            {"ts": "2026-12-31T00:00:00Z", "kind": "sync_version",
             "context": "version", "score": 0.6, "ok": True, "detail": "ok"}
            for _ in range(10)
        ]
        self.assertEqual(repo_agent.trend("sync_version", steady), "steady")
        chosen, explored = repo_agent.choose_candidate([top, lower], steady)
        self.assertEqual(chosen["kind"], "sync_version")
        self.assertFalse(explored)


class RealRepoTest(unittest.TestCase):
    def test_observe_reports_workflow_release_assets_on_real_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertIn("workflow_release_assets", checks)
        self.assertTrue(checks["workflow_release_assets"]["ok"],
                        checks["workflow_release_assets"]["detail"])
        self.assertIn("publishes and verifies all 6 release assets",
                      checks["workflow_release_assets"]["detail"])
        self.assertTrue(checks["readme_release_assets"]["ok"],
                        checks["readme_release_assets"]["detail"])
        self.assertTrue(checks["memory_consistency"]["ok"],
                        checks["memory_consistency"]["detail"])
        self.assertEqual(observation["version"], "0.9.28")

    def test_real_cycle_fixes_workflow_release_assets_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            repo_agent._save_memory(tmp, repo_agent.empty_memory())
            _strip_workflow_assets(tmp)
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "sync_workflow_release_assets")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                self.assertEqual(first["result"]["changed"], [WORKFLOW_REL])
                text = _read(os.path.join(tmp, ".github", "workflows", "windows-release.yml"))
                self.assertIn('"dist/release-manifest.json.sig"', text)
                self.assertIn("--pattern LICENSE", text)
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            self.assertTrue(checks["workflow_release_assets"]["ok"],
                            checks["workflow_release_assets"]["detail"])
            self.assertTrue(checks["readme_release_assets"]["ok"],
                            checks["readme_release_assets"]["detail"])
            self.assertTrue(checks["memory_consistency"]["ok"],
                            checks["memory_consistency"]["detail"])
            memory, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(len(memory["history"]), 2)
            self.assertEqual(memory["history"][0]["kind"], "sync_workflow_release_assets")
            self.assertTrue(memory["history"][0]["ok"])


if __name__ == "__main__":
    unittest.main()
