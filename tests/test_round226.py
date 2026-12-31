"""0.9.25: time-decayed rates and the release notes assets check.

* `decayed_rate` weights older outcomes less with a 7-day half life and
  keeps today's outcomes at full weight, so short fresh histories still
  match the shared Laplace formula.
* `effective_rate`, status and `vanta agent status` show the decayed rate.
* New check `release_notes_assets` and action `sync_release_notes_assets`
  keep the top release notes section listing all six release assets.
"""
from __future__ import annotations

import contextlib
import io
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


def _strip_top_assets(tmp):
    path = os.path.join(tmp, "docs", "RELEASE_NOTES.md")
    text = _read(path)
    version = repo_agent._version_info(tmp)["canonical"]
    span = repo_agent._release_notes_section(text, version)
    if span is None:
        raise AssertionError("docs/RELEASE_NOTES.md has no current section")
    section = re.sub(r"^- Assets:.*\n?", "", text[span[0]:span[1]], flags=re.MULTILINE)
    _write(path, text[:span[0]] + section + text[span[1]:])
    return version


def _notes_with_top(body):
    version = "0.9.25"
    old = ("- Assets: VANTA.exe, VANTA-Setup-0.9.0.exe, LICENSE, "
           "SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.")
    return "# VANTA %s\n\n%s\n\n# VANTA 0.9.0\n\n%s\n" % (version, body, old)


class DecayedRateTest(unittest.TestCase):
    def test_decayed_rate_weights_old_outcomes(self):
        memory = repo_agent.empty_memory()
        self.assertEqual(repo_agent.decayed_rate("k", memory), 0.5)
        memory["history"] = [
            {"ts": _iso_ago(days=14), "kind": "k", "context": "c", "ok": True},
            {"ts": _iso_ago(days=7), "kind": "k", "context": "c", "ok": False},
            {"ts": _iso_ago(), "kind": "k", "context": "c", "ok": True},
        ]
        self.assertAlmostEqual(repo_agent.decayed_rate("k", memory), 0.6)
        self.assertAlmostEqual(repo_agent.decayed_rate("k", memory, half_life_days=14),
                               (1.5 + 1.0) / (1.5 + 0.5 ** 0.5 + 2.0))
        week = repo_agent.empty_memory()
        week["history"] = [
            {"ts": _iso_ago(days=7), "kind": "k", "context": "c", "ok": True},
        ]
        self.assertAlmostEqual(repo_agent.decayed_rate("k", week), 0.6)
        bad_ts = repo_agent.empty_memory()
        bad_ts["history"] = [
            {"ts": "not-a-date", "kind": "k", "context": "c", "ok": True},
        ]
        self.assertAlmostEqual(repo_agent.decayed_rate("k", bad_ts), 2 / 3)

    def test_fresh_outcomes_keep_laplace_and_status_shows_decayed(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate("sync_version", "version", 0.6)
            for _ in range(2):
                repo_agent.learn(candidate, {"ok": True, "detail": "done"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.decayed_rate("sync_version", memory), 0.75)
            self.assertEqual(repo_agent.effective_rate("sync_version", "version", memory), 0.75)
            data = repo_agent.status(tmp)
            self.assertEqual(data["decay_half_life_days"], 7)
            self.assertEqual(data["per_kind"]["sync_version"]["decayed_rate"], 0.75)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["status"], root=tmp)
            self.assertEqual(code, 0)
            self.assertIn("decayed 0.75", out.getvalue())
            for row in memory["history"]:
                row["ts"] = _iso_ago(days=14)
            repo_agent._save_memory(tmp, memory)
            stale, _state = repo_agent.load_memory(tmp)
            self.assertAlmostEqual(repo_agent.decayed_rate("sync_version", stale), 0.6)
            self.assertLess(
                repo_agent.effective_rate("sync_version", "version", stale), 0.75)
            data = repo_agent.status(tmp)
            self.assertEqual(data["per_kind"]["sync_version"]["decayed_rate"], 0.6)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["status"], root=tmp)
            self.assertEqual(code, 0)
            self.assertIn("decayed 0.60", out.getvalue())

    def test_stale_wins_score_lower_than_fresh_wins(self):
        fresh = repo_agent.empty_memory()
        fresh["stats"] = {"k": {"wins": 2, "losses": 0, "tries": 2}}
        fresh["history"] = [
            {"ts": _iso_ago(), "kind": "k", "context": "c", "ok": True},
            {"ts": _iso_ago(), "kind": "k", "context": "c", "ok": True},
        ]
        stale = repo_agent.empty_memory()
        stale["stats"] = {"k": {"wins": 2, "losses": 0, "tries": 2}}
        stale["history"] = [
            {"ts": _iso_ago(days=14), "kind": "k", "context": "c", "ok": True},
            {"ts": _iso_ago(days=14), "kind": "k", "context": "c", "ok": True},
        ]
        self.assertEqual(repo_agent.effective_rate("k", "c", fresh), 0.75)
        self.assertAlmostEqual(repo_agent.effective_rate("k", "c", stale), 0.7275)
        self.assertLess(repo_agent.effective_rate("k", "c", stale),
                        repo_agent.effective_rate("k", "c", fresh))


class ReleaseNotesAssetsTest(unittest.TestCase):
    def test_check_and_sync_action_adds_assets_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            notes_path = os.path.join(tmp, "docs", "RELEASE_NOTES.md")
            _write(notes_path, _notes_with_top("Small notes."))
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["release_notes_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("misses assets:", check["detail"])
            self.assertIn("VANTA.exe", check["detail"])
            self.assertIn("VANTA-Setup-0.9.25.exe", check["detail"])
            ranked = repo_agent.decide(repo_agent.observe(tmp, check_ci=False),
                                       repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_release_notes_assets")
            self.assertEqual(candidate["title"], "sync release notes assets")
            self.assertEqual(candidate["context"], "release_notes_assets")
            self.assertEqual(candidate["base"], 0.82)
            self.assertEqual(candidate["score"], 0.5125)
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertIn("dry run", dry["detail"])
            self.assertEqual(dry["changed"], ["docs/RELEASE_NOTES.md"])
            before = _read(notes_path)
            span = repo_agent._release_notes_section(before, "0.9.25")
            self.assertNotIn("- Assets:", before[span[0]:span[1]])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], ["docs/RELEASE_NOTES.md"])
            text = _read(notes_path)
            line = ("- Assets: VANTA.exe, VANTA-Setup-0.9.25.exe, LICENSE, "
                    "SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.")
            self.assertIn(line, text)
            self.assertIn(line + "\n\n# VANTA 0.9.0", text)
            self.assertIn("- Assets: VANTA.exe, VANTA-Setup-0.9.0.exe", text)
            after = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["release_notes_assets"]
            self.assertTrue(after["ok"], after["detail"])
            self.assertIn("lists all 6 release assets for 0.9.25", after["detail"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already lists", again["detail"])

    def test_partial_assets_line_is_replaced_and_matching_is_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            notes_path = os.path.join(tmp, "docs", "RELEASE_NOTES.md")
            _write(notes_path, _notes_with_top(
                "Small notes.\n\n- Assets: VANTA.exe, release-manifest.json.sig."))
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["release_notes_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("VANTA-Setup-0.9.25.exe", check["detail"])
            self.assertIn("release-manifest.json", check["detail"])
            candidate = _candidate("sync_release_notes_assets", "release_notes_assets")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            text = _read(notes_path)
            version = repo_agent._version_info(tmp)["canonical"]
            span = repo_agent._release_notes_section(text, version)
            section = text[span[0]:span[1]]
            self.assertEqual(len(re.findall(r"^- Assets:", section, re.MULTILINE)), 1)
            self.assertIn("- Assets: VANTA.exe, VANTA-Setup-0.9.25.exe, LICENSE, "
                          "SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.",
                          section)
            self.assertIn("- Assets: VANTA.exe, VANTA-Setup-0.9.0.exe", text)

    def test_missing_heading_and_missing_file_fail_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            notes_path = os.path.join(tmp, "docs", "RELEASE_NOTES.md")
            _write(notes_path, "# VANTA 0.9.0\n\n- Assets: VANTA.exe.\n")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["release_notes_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("has no # VANTA 0.9.25 section", check["detail"])
            candidate = _candidate("sync_release_notes_assets", "release_notes_assets")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("has no # VANTA 0.9.25 section", result["detail"])
            os.remove(notes_path)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["release_notes_assets"]
            self.assertFalse(check["ok"])
            self.assertIn("docs/RELEASE_NOTES.md is missing", check["detail"])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("docs/RELEASE_NOTES.md is missing", result["detail"])


class RealRepoTest(unittest.TestCase):
    def test_observe_reports_release_notes_assets_on_real_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertIn("release_notes_assets", checks)
        self.assertTrue(checks["release_notes_assets"]["ok"],
                        checks["release_notes_assets"]["detail"])
        self.assertIn("lists all 6 release assets", checks["release_notes_assets"]["detail"])
        self.assertEqual(observation["version"], "0.9.25")

    def test_real_cycle_fixes_release_notes_assets_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            repo_agent._save_memory(tmp, repo_agent.empty_memory())
            version = _strip_top_assets(tmp)
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "sync_release_notes_assets")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                self.assertIn("VANTA-Setup-%s.exe" % version,
                              _read(os.path.join(tmp, "docs", "RELEASE_NOTES.md")))
                memory, state = repo_agent.load_memory(tmp)
                self.assertEqual(state, "ok")
                self.assertEqual(memory["history"][-1]["kind"], "sync_release_notes_assets")
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            self.assertTrue(checks["release_notes_assets"]["ok"],
                            checks["release_notes_assets"]["detail"])
            self.assertTrue(checks["tests_cache"]["ok"], checks["tests_cache"]["detail"])
            self.assertTrue(checks["docs_counts"]["ok"], checks["docs_counts"]["detail"])
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual([row["kind"] for row in memory["history"]],
                             ["sync_release_notes_assets", "refresh_tests_cache"])


if __name__ == "__main__":
    unittest.main()
