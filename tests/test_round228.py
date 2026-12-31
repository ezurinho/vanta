"""0.9.28: README release assets check and the failure streak penalty.

* New check `readme_release_assets` and action `sync_readme_release_assets`
  keep the top README release line naming all six release assets.
* `streak_penalty` lowers the score for a live failure streak and a success
  resets it; status shows the penalty per context.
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


def _strip_readme_assets(tmp):
    path = os.path.join(tmp, "README.md")
    text = _read(path)
    version = repo_agent._version_info(tmp)["canonical"]
    span = repo_agent._readme_release_section(text, version)
    if span is None:
        raise AssertionError("README.md has no current release line")
    section = re.sub(r"\s*Assets:[^\n]*", "", text[span[0]:span[1]], count=1)
    _write(path, text[:span[0]] + section + text[span[1]:])
    return version


class ReadmeReleaseAssetsTest(unittest.TestCase):
    def test_check_and_sync_action_adds_sentence(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            version = _strip_readme_assets(tmp)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["readme_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("README.md release line misses assets:", check["detail"])
            self.assertIn("VANTA.exe", check["detail"])
            self.assertIn("VANTA-Setup-%s.exe" % version, check["detail"])
            ranked = repo_agent.decide(repo_agent.observe(tmp, check_ci=False),
                                       repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_readme_release_assets")
            self.assertEqual(candidate["title"], "sync README release assets")
            self.assertEqual(candidate["context"], "readme_release_assets")
            self.assertEqual(candidate["base"], 0.83)
            self.assertEqual(candidate["score"], 0.5187)
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertIn("dry run", dry["detail"])
            self.assertEqual(dry["changed"], ["README.md"])
            readme_path = os.path.join(tmp, "README.md")
            span = repo_agent._readme_release_section(_read(readme_path), version)
            self.assertNotIn("Assets:", _read(readme_path)[span[0]:span[1]])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], ["README.md"])
            sentence = ("Assets: `VANTA.exe`, `VANTA-Setup-%s.exe`, `LICENSE`, "
                        "`SHA256SUMS.txt`, `release-manifest.json`, "
                        "`release-manifest.json.sig`." % version)
            text = _read(readme_path)
            span = repo_agent._readme_release_section(text, version)
            section = text[span[0]:span[1]]
            self.assertIn(sentence, section)
            self.assertIn("Assets: `VANTA.exe`, `VANTA-Setup-0.9.26.exe`", text)
            after = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["readme_release_assets"]
            self.assertTrue(after["ok"], after["detail"])
            self.assertIn("lists all 6 release assets for %s" % version, after["detail"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already lists", again["detail"])

    def test_partial_sentence_is_replaced_and_matching_is_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            version = repo_agent._version_info(tmp)["canonical"]
            readme_path = os.path.join(tmp, "README.md")
            text = _read(readme_path)
            span = repo_agent._readme_release_section(text, version)
            section = text[span[0]:span[1]]
            section = re.sub(r"Assets:[^\n]*",
                             "Assets: `VANTA.exe`, `release-manifest.json.sig`.",
                             section, count=1)
            _write(readme_path, text[:span[0]] + section + text[span[1]:])
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["readme_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("VANTA-Setup-%s.exe" % version, check["detail"])
            self.assertIn("release-manifest.json", check["detail"])
            candidate = _candidate("sync_readme_release_assets", "readme_release_assets")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            text = _read(readme_path)
            span = repo_agent._readme_release_section(text, version)
            section = text[span[0]:span[1]]
            self.assertEqual(len(re.findall(r"Assets:", section)), 1)
            self.assertIn("`release-manifest.json`, `release-manifest.json.sig`.", section)
            self.assertIn("Assets: `VANTA.exe`, `VANTA-Setup-0.9.26.exe`", text)

    def test_missing_line_and_missing_readme_fail_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            version = repo_agent._version_info(tmp)["canonical"]
            readme_path = os.path.join(tmp, "README.md")
            _write(readme_path, "# VANTA\n\nNo release line here.\n")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["readme_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("has no Release [%s] line" % version, check["detail"])
            candidate = _candidate("sync_readme_release_assets", "readme_release_assets")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("has no Release [%s] line" % version, result["detail"])
            os.remove(readme_path)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["readme_release_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("README.md is missing", check["detail"])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("README.md is missing", result["detail"])


class StreakPenaltyTest(unittest.TestCase):
    def test_streak_penalty_counts_caps_and_resets(self):
        memory = repo_agent.empty_memory()
        for streak, expected in ((0, 0.0), (1, 0.05), (2, 0.1), (3, 0.15), (5, 0.15)):
            memory["stats"] = {"k": {"wins": 0, "losses": streak, "tries": streak,
                                     "contexts": {"c": {"wins": 0, "losses": streak,
                                                        "tries": streak, "streak": streak}}}}
            self.assertAlmostEqual(repo_agent.streak_penalty("k", "c", memory), expected)
        fallback = repo_agent.empty_memory()
        fallback["history"] = [
            {"ts": "t", "kind": "k", "context": "c", "ok": True},
            {"ts": "t", "kind": "k", "context": "c", "ok": False},
            {"ts": "t", "kind": "k", "context": "c", "ok": False},
        ]
        self.assertAlmostEqual(repo_agent.streak_penalty("k", "c", fallback), 0.1)
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate("sync_version", "version")
            repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            repo_agent.learn(candidate, {"ok": False, "detail": "no"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertAlmostEqual(repo_agent.streak_penalty("sync_version", "version", memory), 0.05)
            repo_agent.learn(candidate, {"ok": False, "detail": "no"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertAlmostEqual(repo_agent.streak_penalty("sync_version", "version", memory), 0.1)
            repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.streak_penalty("sync_version", "version", memory), 0.0)

    def test_effective_rate_subtracts_penalty_and_status_shows_it(self):
        self.assertEqual(repo_agent.effective_rate("k", "c", repo_agent.empty_memory()), 0.5)
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate("sync_version", "version")
            for _ in range(2):
                repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.effective_rate("sync_version", "version", memory), 0.75)
            repo_agent.learn(candidate, {"ok": False, "detail": "no"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertAlmostEqual(repo_agent.effective_rate("sync_version", "version", memory), 0.55)
            data = repo_agent.status(tmp)
            ctx = data["per_kind"]["sync_version"]["contexts"]["version"]
            self.assertEqual(ctx["streak"], 1)
            self.assertEqual(ctx["streak_penalty"], 0.05)
            repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertAlmostEqual(
                repo_agent.effective_rate("sync_version", "version", memory), 0.6666666667)
            data = repo_agent.status(tmp)
            ctx = data["per_kind"]["sync_version"]["contexts"]["version"]
            self.assertEqual(ctx["streak"], 0)
            self.assertEqual(ctx["streak_penalty"], 0.0)


class RealRepoTest(unittest.TestCase):
    def test_observe_reports_readme_release_assets_on_real_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertIn("readme_release_assets", checks)
        self.assertTrue(checks["readme_release_assets"]["ok"],
                        checks["readme_release_assets"]["detail"])
        self.assertIn("lists all 6 release assets", checks["readme_release_assets"]["detail"])
        self.assertTrue(checks["release_notes_assets"]["ok"],
                        checks["release_notes_assets"]["detail"])
        self.assertTrue(checks["memory_consistency"]["ok"],
                        checks["memory_consistency"]["detail"])
        self.assertEqual(observation["version"], "0.9.28")

    def test_real_cycle_fixes_readme_release_assets_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            repo_agent._save_memory(tmp, repo_agent.empty_memory())
            version = _strip_readme_assets(tmp)
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "sync_readme_release_assets")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                self.assertEqual(first["result"]["changed"], ["README.md"])
                readme = _read(os.path.join(tmp, "README.md"))
                self.assertIn("`VANTA-Setup-%s.exe`" % version, readme)
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            self.assertTrue(checks["readme_release_assets"]["ok"],
                            checks["readme_release_assets"]["detail"])
            self.assertTrue(checks["release_notes_assets"]["ok"],
                            checks["release_notes_assets"]["detail"])
            self.assertTrue(checks["memory_consistency"]["ok"],
                            checks["memory_consistency"]["detail"])
            self.assertTrue(checks["tests_cache"]["ok"], checks["tests_cache"]["detail"])
            self.assertTrue(checks["docs_counts"]["ok"], checks["docs_counts"]["detail"])
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual([row["kind"] for row in memory["history"][-2:]],
                             ["sync_readme_release_assets", "refresh_tests_cache"])


if __name__ == "__main__":
    unittest.main()
