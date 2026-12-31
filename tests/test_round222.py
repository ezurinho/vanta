"""0.9.28: the repo agent (observe, decide, act, learn).

* `vanta.core.repo_agent` reads the repo's real checks, ranks safe actions
  with rules and learned success rates, applies the best one and saves the
  outcome in `.agent/memory.json`.
* An action that fails twice on the same context is blocked and skipped; a
  success clears the block. Every outcome moves the action's success rate.
* `vanta agent run|status|reset-memory` is the CLI; Settings shows the same
  one-line status in the data card.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from vanta import __main__ as cli
from vanta.core import agent_cli, repo_agent
from vanta.core.input import hidden_kwargs
from vanta.ui import theme as T
from vanta.ui.pages import settings as settings_page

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
    mode = "wb" if isinstance(text, bytes) else "w"
    kwargs = {} if isinstance(text, bytes) else {"encoding": "utf-8"}
    with open(path, mode, **kwargs) as handle:
        handle.write(text)


def _copy_repo(dest):
    """A small copy of the real checkout with the files the checks read."""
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
    """The suite counts the docs state; the real gate keeps them true."""
    text = _read(os.path.join(ROOT, "docs", "QUALITY.md"))
    found = re.search(r"tree counts ([\d,]+) tests, ([\d,]+) headless", text)
    window = re.search(r"the ([\d,]+) Tk-window", text)
    return {
        "total": int(found.group(1).replace(",", "")),
        "headless": int(found.group(2).replace(",", "")),
        "window": int(window.group(1).replace(",", "")),
    }


def _fresh_cache(counts):
    return {
        "version": "0.9.28",
        "ts": repo_agent._utc_now(),
        "total": 12,
        "passed": 12,
        "failed": 0,
        "skipped": 0,
        "command": repo_agent.LIGHT_COMMAND,
        "suite": counts,
    }


def _candidate(kind="sync_version", context="version", score=0.6):
    return {"id": "%s:%s" % (kind, context), "kind": kind, "context": context,
            "title": repo_agent.title_for(kind, context), "reason": "test",
            "base": 0.98, "score": score, "expected": "test"}


def _version_observation(version="0.9.28"):
    return {
        "version": version,
        "tests": {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "command": ""},
        "checks": [
            {"name": "version_consistency", "ok": False,
             "detail": "github_version says 0.9.20, expected 0.9.28"},
            {"name": "docs_counts", "ok": False,
             "detail": "docs/QUALITY.md:12 says 1, real 2"},
        ],
        "ci": {"workflows": [], "status": "unknown"},
        "errors": [],
        "deps": {"declared": 0, "missing": 0, "outdated": 0, "pinned": 0},
        "timestamp": "2026-12-29T21:30:00Z",
    }


class LearningTest(unittest.TestCase):
    def test_initial_rate_is_half_and_scores_use_it(self):
        memory = repo_agent.empty_memory()
        self.assertEqual(repo_agent.rate("sync_version", memory), 0.5)
        ranked = repo_agent.decide(_version_observation(), memory)
        top = ranked[0]
        self.assertEqual(top["kind"], "sync_version")
        self.assertEqual(top["context"], "version")
        self.assertEqual(top["score"], round(0.98 * 0.625, 4))
        self.assertEqual(set(top), {"id", "kind", "context", "title", "reason",
                                    "base", "score", "expected"})
        self.assertIn("0.9.28", top["expected"])

    def test_success_raises_the_rate_and_changes_the_chosen_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            obs = _version_observation()
            before = repo_agent.decide(obs, repo_agent.empty_memory())
            self.assertEqual(before[0]["kind"], "sync_version")
            self.assertEqual(before[1]["kind"], "sync_docs_counts")
            candidate = _candidate("sync_docs_counts", "docs_counts", 0.5)
            for _ in range(2):
                summary = repo_agent.learn(candidate, {"ok": True, "detail": "fixed"}, root=tmp)
            memory, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(repo_agent.rate("sync_docs_counts", memory), 0.75)
            self.assertEqual(summary["per_kind"]["sync_docs_counts"]["rate"], 0.75)
            after = repo_agent.decide(obs, memory)
            self.assertEqual(after[0]["kind"], "sync_docs_counts")
            self.assertGreater(after[0]["score"], before[1]["score"])
            self.assertEqual(after[0]["score"], round(0.8 * (0.25 + 0.75 * 0.75), 4))
            self.assertEqual(after[1]["kind"], "sync_version")

    def test_two_failures_on_the_same_context_block_the_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            repo_agent.learn(candidate, {"ok": False, "detail": "write failed"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(memory["blocked"], [])
            self.assertFalse(repo_agent.is_blocked(memory, "sync_version", "version"))
            repo_agent.learn(candidate, {"ok": False, "detail": "write failed"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertTrue(repo_agent.is_blocked(memory, "sync_version", "version"))
            self.assertEqual(len(memory["blocked"]), 1)
            row = memory["blocked"][0]
            self.assertEqual(row["kind"], "sync_version")
            self.assertEqual(row["context"], "version")
            self.assertEqual(row["failures"], 2)
            self.assertIn("since", row)
            ranked = repo_agent.decide(_version_observation(), memory)
            self.assertIn("sync_version", [c["kind"] for c in ranked])
            available = repo_agent.available_candidates(ranked, memory)
            self.assertNotIn("sync_version", [c["kind"] for c in available])
            self.assertEqual(available[0]["kind"], "sync_docs_counts")
            self.assertEqual(memory["stats"]["sync_version"]["losses"], 2)
            self.assertEqual(memory["stats"]["sync_version"]["tries"], 2)

    def test_failures_on_other_contexts_do_not_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_agent.learn(_candidate("fix_workflow_hygiene", "a.yml"),
                             {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(_candidate("fix_workflow_hygiene", "b.yml"),
                             {"ok": False, "detail": "x"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(memory["blocked"], [])
            self.assertFalse(repo_agent.is_blocked(memory, "fix_workflow_hygiene", "a.yml"))

    def test_a_success_clears_the_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(candidate, {"ok": True, "detail": "fixed"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(memory["blocked"], [])
            self.assertFalse(repo_agent.is_blocked(memory, "sync_version", "version"))
            self.assertEqual(repo_agent.rate("sync_version", memory), (1 + 1) / (3 + 2))

    def test_history_is_capped_at_200_newest_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            memory = repo_agent.empty_memory()
            memory["history"] = [
                {"ts": "2026-12-01T00:00:00Z", "kind": "sync_version",
                 "context": "version", "score": 0.6, "ok": True, "detail": "old"}
                for _ in range(200)
            ]
            repo_agent._save_memory(tmp, memory)
            repo_agent.learn(_candidate(), {"ok": True, "detail": "new"}, root=tmp)
            loaded, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(len(loaded["history"]), 200)
            self.assertEqual(loaded["history"][-1]["detail"], "new")
            self.assertEqual(loaded["history"][0]["detail"], "old")
            self.assertEqual(loaded["stats"]["sync_version"]["tries"], 1)

    def test_memory_persists_across_loads_and_status_reads_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_agent.learn(_candidate(), {"ok": True, "detail": "done"}, root=tmp)
            repo_agent.learn(_candidate("refresh_tests_cache", "tests_cache", 0.3),
                             {"ok": False, "detail": "nope"}, root=tmp)
            loaded, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(loaded["stats"]["sync_version"]["wins"], 1)
            data = repo_agent.status(tmp)
            self.assertEqual(data["wins"], 1)
            self.assertEqual(data["tries"], 2)
            self.assertEqual(data["hit_rate"], 0.5)
            self.assertEqual(data["per_kind"]["sync_version"]["wins"], 1)
            self.assertEqual(data["per_kind"]["refresh_tests_cache"]["losses"], 1)
            self.assertEqual(data["blocked"], [])
            self.assertEqual(data["last"]["kind"], "refresh_tests_cache")
            self.assertEqual(data["memory_path"], ".agent/memory.json")
            self.assertEqual(data["report_line"],
                             "agent: refresh test cache \u00b7 hit rate 50% (1/2) \u00b7 0 blocked")

    def test_report_line_matches_the_shared_format(self):
        memory = repo_agent.empty_memory()
        memory["stats"] = {
            "sync_version": {"wins": 4, "losses": 0, "tries": 4, "last": "t"},
            "refresh_tests_cache": {"wins": 0, "losses": 2, "tries": 2, "last": "t"},
        }
        memory["blocked"] = [{"kind": "refresh_tests_cache", "context": "tests_cache",
                              "failures": 2, "since": "t"}]
        self.assertEqual(
            repo_agent.report_line("refresh test cache", memory),
            "agent: refresh test cache \u00b7 hit rate 67% (4/6) \u00b7 1 blocked")
        self.assertEqual(
            repo_agent.report_line(None, repo_agent.empty_memory()),
            "agent: nothing to do \u00b7 hit rate 0% (0/0) \u00b7 0 blocked")

    def test_memory_validation_rejects_bad_shapes(self):
        bad = [
            None,
            [],
            {"version": 2, "stats": {}, "blocked": [], "history": []},
            {"version": 1, "stats": [], "blocked": [], "history": []},
            {"version": 1, "stats": {"x": {"wins": -1, "losses": 0, "tries": 0}},
             "blocked": [], "history": []},
            {"version": 1, "stats": {}, "blocked": [{"kind": 1, "context": "x", "failures": 2}],
             "history": []},
            {"version": 1, "stats": {}, "blocked": [], "history": ["x"]},
        ]
        for data in bad:
            with self.subTest(data=data):
                self.assertFalse(repo_agent._valid_memory(data))
        with tempfile.TemporaryDirectory() as tmp:
            _write(os.path.join(tmp, ".agent", "memory.json"), "{broken")
            memory, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "corrupt")
            self.assertEqual(memory, repo_agent.empty_memory())


class RealRepoActionsTest(unittest.TestCase):
    def test_observe_reports_real_checks_on_the_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        self.assertEqual(observation["version"], "0.9.28")
        self.assertEqual(set(observation), {
            "version", "tests", "checks", "ci", "errors", "deps", "timestamp"})
        self.assertRegex(observation["timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertEqual(set(checks), {
            "version_consistency", "docs_index", "readme_truth", "readme_cli",
            "commit_trailers", "agent_ignore", "installer_deps", "installer_probe",
            "release_notes_assets", "readme_release_assets", "workflow_release_assets",
            "action_pins", "workflow_hygiene", "english_copy", "memory_validity",
            "memory_consistency", "tests_cache", "docs_counts"})
        for name in ("version_consistency", "docs_index", "readme_truth",
                     "readme_cli", "commit_trailers", "agent_ignore", "installer_deps",
                     "installer_probe", "release_notes_assets", "readme_release_assets",
                     "workflow_release_assets", "action_pins", "workflow_hygiene",
                     "english_copy"):
            with self.subTest(check=name):
                self.assertTrue(checks[name]["ok"], checks[name]["detail"])
        self.assertIn("0.9.28", checks["version_consistency"]["detail"])
        self.assertGreater(observation["deps"]["declared"], 0)
        self.assertEqual(observation["deps"]["missing"], 0)
        self.assertEqual(observation["deps"]["pinned"], 0)
        self.assertIn("quality.yml", observation["ci"]["workflows"])
        self.assertEqual(observation["ci"]["status"], "unknown")
        self.assertIsInstance(observation["errors"], list)
        self.assertLessEqual(len(observation["errors"]), 10)
        self.assertEqual(set(observation["tests"]),
                         {"total", "passed", "failed", "skipped", "command"})

    def test_ci_state_uses_the_last_gh_run_when_available(self):
        run = {"conclusion": "success", "status": "completed",
               "workflowName": "quality", "headSha": "abc", "url": "https://x"}
        with mock.patch.object(repo_agent, "_gh_last_run", return_value=run):
            observation = repo_agent.observe(ROOT, check_ci=True)
        self.assertEqual(observation["ci"]["status"], "success")
        self.assertEqual(observation["ci"]["name"], "quality")
        self.assertEqual(observation["ci"]["head_sha"], "abc")

    def test_observe_marks_version_mismatch_and_decide_picks_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            _write(os.path.join(tmp, ".github", "version"), "0.9.0\n")
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["version_consistency"]
            self.assertFalse(check["ok"])
            self.assertIn("github_version says 0.9.0", check["detail"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            self.assertEqual(ranked[0]["kind"], "sync_version")

    def test_sync_version_fixes_mechanical_files_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            _write(os.path.join(tmp, ".github", "version"), "0.9.0\n")
            readme = _read(os.path.join(tmp, "README.md"))
            readme = readme.replace("Download-VANTA%200.9.28-", "Download-VANTA%200.9.0-")
            readme = readme.replace(
                "releases/latest/download/VANTA-Setup-0.9.28.exe",
                "releases/latest/download/VANTA-Setup-0.9.0.exe")
            readme = readme.replace(
                "1. Download `VANTA-Setup-0.9.28.exe` from the release page",
                "1. Download `VANTA-Setup-0.9.0.exe` from the release page")
            _write(os.path.join(tmp, "README.md"), readme)
            _write(os.path.join(tmp, "SECURITY.md"),
                   _read(os.path.join(tmp, "SECURITY.md"))
                   .replace("currently `v0.9.28`", "currently `v0.9.0`"))
            _write(os.path.join(tmp, "docs", "RELEASES.md"),
                   _read(os.path.join(tmp, "docs", "RELEASES.md"))
                   .replace("is **v0.9.28**", "is **v0.9.0**"))
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["version_consistency"]
            self.assertFalse(check["ok"])
            candidate = repo_agent.decide(observation, repo_agent.empty_memory())[0]
            self.assertEqual(candidate["kind"], "sync_version")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(set(result["changed"]), {
                ".github/version", "README.md", "SECURITY.md", "docs/RELEASES.md"})
            self.assertEqual(_read(os.path.join(tmp, ".github", "version")).strip(), "0.9.28")
            self.assertIn("VANTA-Setup-0.9.28.exe", _read(os.path.join(tmp, "README.md")))
            self.assertIn("currently `v0.9.28`", _read(os.path.join(tmp, "SECURITY.md")))
            self.assertIn("is **v0.9.28**", _read(os.path.join(tmp, "docs", "RELEASES.md")))
            # Older release lines keep their own installer name.
            self.assertIn("VANTA-Setup-0.9.20.exe", _read(os.path.join(tmp, "README.md")))
            after = repo_agent.observe(tmp, check_ci=False)
            self.assertTrue({c["name"]: c for c in after["checks"]}["version_consistency"]["ok"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already state 0.9.28", again["detail"])

    def test_sync_version_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            path = os.path.join(tmp, ".github", "version")
            _write(path, "0.9.0\n")
            result = repo_agent.act(_candidate(), {"root": tmp, "dryRun": True})
            self.assertTrue(result["ok"])
            self.assertIn(".github/version", result["changed"])
            self.assertEqual(_read(path).strip(), "0.9.0")
            self.assertIn("dry run", result["detail"])

    def test_readme_truth_finds_missing_command_and_unknown_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            readme_path = os.path.join(tmp, "README.md")
            readme = _read(readme_path).replace("python -m vanta agent", "python -m vanta helper")
            readme += "\nUnknown flag: `--ghost-flag`.\n"
            _write(readme_path, readme)
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["readme_truth"]
            self.assertFalse(check["ok"])
            self.assertIn("missing commands: agent", check["detail"])
            self.assertIn("unknown flags: --ghost-flag", check["detail"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            kinds = [c["kind"] for c in ranked]
            self.assertIn("sync_readme_commands", kinds)
            candidate = next(c for c in ranked if c["kind"] == "sync_readme_commands")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], ["README.md"])
            fixed = _read(readme_path)
            self.assertIn("`python -m vanta brief` and `python -m vanta agent`", fixed)
            after = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in after["checks"]}["readme_truth"]
            self.assertFalse(check["ok"])
            self.assertIn("unknown flags: --ghost-flag", check["detail"])
            self.assertNotIn("missing commands", check["detail"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])

    def test_docs_counts_check_and_sync_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            counts = _docs_counts()
            repo_agent._save_memory(tmp, repo_agent.empty_memory())
            _write(os.path.join(tmp, ".agent", "tests-cache.json"),
                   json.dumps(_fresh_cache(counts)))
            quality = os.path.join(tmp, "docs", "QUALITY.md")
            text = _read(quality)
            text = text.replace(str(counts["total"]), "3000")
            text = text.replace(str(counts["headless"]), "2000")
            _write(quality, text)
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["docs_counts"]
            self.assertFalse(check["ok"])
            self.assertIn("3000", check["detail"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_docs_counts")
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], ["docs/QUALITY.md"])
            after = repo_agent.observe(tmp, check_ci=False)
            self.assertTrue({c["name"]: c for c in after["checks"]}["docs_counts"]["ok"])
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already state", again["detail"])

    def test_rewrite_counts_keeps_per_file_and_historical_numbers(self):
        text = ("Release [0.9.4] ... tests `tests/test_round205.py` (25 checks). "
                "The tree counts 3869 tests; the headless slice is 3629 tests. "
                "The 240 Tk-window checks stay out. The full 3869-test suite.")
        counts = {"total": 4001, "headless": 3761, "window": 240}
        rewritten, changed = repo_agent._rewrite_counts(text, counts)
        self.assertEqual(changed, 3)
        self.assertIn("(25 checks)", rewritten)
        self.assertIn("The tree counts 4001 tests", rewritten)
        self.assertIn("headless slice is 3761 tests", rewritten)
        self.assertIn("The 240 Tk-window checks", rewritten)
        self.assertIn("The full 4001-test suite", rewritten)
        for (start, end), expected in repo_agent._count_spans(rewritten, counts).items():
            self.assertEqual(int(rewritten[start:end]), expected)

    def test_action_pins_offline_check_catches_unpinned_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            workflow = os.path.join(tmp, ".github", "workflows", "quality.yml")
            text = _read(workflow).replace(
                "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
                "actions/checkout@v4", 1)
            _write(workflow, text)
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["action_pins"]
            self.assertFalse(check["ok"])
            self.assertIn("is not a full commit", check["detail"])

    def test_workflow_hygiene_check_and_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            workflow = os.path.join(tmp, ".github", "workflows", "quality.yml")
            text = _read(workflow)
            text = text.replace("    timeout-minutes: 45\n", "", 1)
            text = text.replace(
                "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n"
                "        with:\n"
                "          persist-credentials: false\n", "", 1)
            # Put the checkout back without `with:` so the fix adds it.
            text = text.replace(
                "      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0\n",
                "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n"
                "      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0\n", 1)
            _write(workflow, text)
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["workflow_hygiene"]
            self.assertFalse(check["ok"])
            self.assertIn(".github/workflows/quality.yml", check["detail"])
            self.assertIn("timeout-minutes", check["detail"])
            self.assertIn("checkout keeps the token", check["detail"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "fix_workflow_hygiene"
                             and c["context"] == ".github/workflows/quality.yml")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], [".github/workflows/quality.yml"])
            fixed = _read(workflow)
            self.assertIn("    timeout-minutes: 30\n", fixed)
            self.assertIn("          persist-credentials: false\n", fixed)
            after = repo_agent.observe(tmp, check_ci=False)
            self.assertTrue({c["name"]: c for c in after["checks"]}["workflow_hygiene"]["ok"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])

    def test_english_check_catches_spanish_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            readme = os.path.join(tmp, "README.md")
            _write(readme, _read(readme) + "\nUna configuración más.\n")
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["english_copy"]
            self.assertFalse(check["ok"])
            self.assertIn("Spanish", check["detail"])
            self.assertIn("configuración", check["detail"])

    def test_tests_cache_states_and_refresh_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            counts = _docs_counts()
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["tests_cache"]
            self.assertFalse(check["ok"])
            self.assertTrue(check["detail"].startswith("missing:"))
            cache_path = os.path.join(tmp, ".agent", "tests-cache.json")
            _write(cache_path, "{broken")
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["tests_cache"]
            self.assertTrue(check["detail"].startswith("corrupt:"))
            stale = _fresh_cache(counts)
            stale["version"] = "0.9.20"
            _write(cache_path, json.dumps(stale))
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["tests_cache"]
            self.assertTrue(check["detail"].startswith("stale:"))
            failed = _fresh_cache(counts)
            failed["failed"] = 1
            failed["passed"] = 11
            _write(cache_path, json.dumps(failed))
            observation = repo_agent.observe(tmp, check_ci=False)
            checks = {c["name"]: c for c in observation["checks"]}
            self.assertTrue(checks["tests_cache"]["detail"].startswith("failed:"))
            self.assertNotIn("refresh_tests_cache",
                             [c["kind"] for c in repo_agent.decide(observation, repo_agent.empty_memory())])
            os.remove(cache_path)
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                result = repo_agent.act(_candidate("refresh_tests_cache", "tests_cache", 0.3),
                                        {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], [".agent/tests-cache.json"])
            cache = json.loads(_read(cache_path))
            self.assertEqual(cache["version"], "0.9.28")
            self.assertEqual(cache["failed"], 0)
            self.assertEqual(cache["passed"], cache["total"])
            self.assertGreaterEqual(cache["total"], 10)
            self.assertEqual(cache["suite"], counts)
            self.assertEqual(cache["command"], repo_agent.LIGHT_COMMAND)
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                again = repo_agent.act(_candidate("refresh_tests_cache", "tests_cache", 0.3),
                                       {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already fresh", again["detail"])

    def test_memory_actions_repair_compact_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            path = os.path.join(tmp, ".agent", "memory.json")
            _write(path, "{broken")
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["memory_validity"]
            self.assertFalse(check["ok"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            self.assertEqual(ranked[0]["kind"], "repair_memory")
            result = repo_agent.act(ranked[0], {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertIn(".agent/memory.json", result["changed"])
            archive = [name for name in result["changed"] if "memory.corrupt-" in name]
            self.assertEqual(len(archive), 1)
            self.assertEqual(_read(os.path.join(tmp, archive[0])), "{broken")
            loaded, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(loaded, repo_agent.empty_memory())
            again = repo_agent.act(ranked[0], {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            # Compact: too much history and repeated blocked rows.
            bloated = repo_agent.empty_memory()
            bloated["history"] = [
                {"ts": "2026-12-01T00:00:00Z", "kind": "sync_version",
                 "context": "version", "score": 0.6, "ok": True, "detail": "x"}
                for _ in range(205)
            ]
            bloated["blocked"] = [
                {"kind": "refresh_tests_cache", "context": "tests_cache",
                 "failures": 2, "since": repo_agent._utc_now()},
                {"kind": "refresh_tests_cache", "context": "tests_cache",
                 "failures": 3, "since": repo_agent._utc_now()},
                {"kind": "other", "context": "x", "failures": 1, "since": "t"},
            ]
            repo_agent._save_memory(tmp, bloated)
            compact_candidate = next(
                c for c in repo_agent.decide(repo_agent.observe(tmp, check_ci=False), bloated)
                if c["kind"] == "compact_memory")
            compacted = repo_agent.act(compact_candidate, {"root": tmp})
            self.assertTrue(compacted["ok"], compacted["detail"])
            loaded, _state = repo_agent.load_memory(tmp)
            self.assertEqual(len(loaded["history"]), 200)
            self.assertEqual(len(loaded["blocked"]), 1)
            self.assertEqual(loaded["blocked"][0]["failures"], 3)
            # Reset archives the old file and starts fresh.
            repo_agent.learn(_candidate(), {"ok": True, "detail": "done"}, root=tmp)
            reset = repo_agent.reset_memory(tmp)
            self.assertTrue(reset["ok"])
            self.assertIn(".agent/memory.archive-", reset["archived"])
            self.assertTrue(os.path.isfile(os.path.join(tmp, reset["archived"])))
            fresh, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(fresh, repo_agent.empty_memory())
            self.assertEqual(repo_agent.ui_line(tmp),
                             "agent: nothing to do \u00b7 hit rate 0% (0/0) \u00b7 0 blocked")


class RealCycleTest(unittest.TestCase):
    def test_real_run_cycle_on_repo_checks_writes_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "repair_memory")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                self.assertTrue(os.path.isfile(os.path.join(tmp, ".agent", "memory.json")))
                self.assertEqual(first["report_line"],
                                 "agent: repair agent memory \u00b7 hit rate 100% (1/1) \u00b7 0 blocked")
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                self.assertEqual(second["report_line"],
                                 "agent: refresh test cache \u00b7 hit rate 100% (2/2) \u00b7 0 blocked")
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
                self.assertIsNone(third["result"])
                self.assertEqual(third["report_line"],
                                 "agent: nothing to do \u00b7 hit rate 100% (2/2) \u00b7 0 blocked")
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            for name, check in checks.items():
                with self.subTest(check=name):
                    self.assertTrue(check["ok"], check["detail"])
            memory, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(len(memory["history"]), 2)
            self.assertEqual([row["kind"] for row in memory["history"]],
                             ["repair_memory", "refresh_tests_cache"])
            self.assertTrue(all(row["ok"] for row in memory["history"]))
            self.assertEqual(memory["last_observation"]["failed"], [])
            self.assertEqual(repo_agent.status(tmp)["tries"], 2)

    def test_dry_run_does_not_write_files_or_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            _write(os.path.join(tmp, ".github", "version"), "0.9.0\n")
            before = _read(os.path.join(tmp, ".github", "version"))
            report = repo_agent.run_cycle({"root": tmp, "dryRun": True, "check_ci": False})
            self.assertTrue(report["dry_run"])
            self.assertEqual(report["chosen"]["kind"], "sync_version")
            self.assertTrue(report["result"]["ok"])
            self.assertIn(".github/version", report["result"]["changed"])
            self.assertEqual(_read(os.path.join(tmp, ".github", "version")), before)
            self.assertFalse(os.path.exists(os.path.join(tmp, ".agent")))
            self.assertEqual(report["memory"]["tries"], 0)
            self.assertEqual(report["report_line"],
                             "agent: sync version files \u00b7 hit rate 0% (0/0) \u00b7 0 blocked")

    def test_run_cycle_skips_a_blocked_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            _write(os.path.join(tmp, ".github", "version"), "0.9.0\n")
            readme_path = os.path.join(tmp, "README.md")
            _write(readme_path, _read(readme_path).replace(
                "python -m vanta agent", "python -m vanta helper"))
            memory = repo_agent.empty_memory()
            memory["blocked"] = [{"kind": "sync_version", "context": "version",
                                  "failures": 2, "since": repo_agent._utc_now()}]
            repo_agent._save_memory(tmp, memory)
            report = repo_agent.run_cycle({"root": tmp, "check_ci": False})
            self.assertEqual(report["chosen"]["kind"], "sync_readme_commands")
            self.assertIn("sync_version", [c["kind"] for c in report["candidates"]])
            self.assertTrue(report["result"]["ok"], report["result"]["detail"])
            self.assertEqual(_read(os.path.join(tmp, ".github", "version")).strip(), "0.9.0")
            loaded, _state = repo_agent.load_memory(tmp)
            self.assertTrue(repo_agent.is_blocked(loaded, "sync_version", "version"))
            self.assertEqual(loaded["history"][-1]["kind"], "sync_readme_commands")
            self.assertNotIn("sync_version", loaded["stats"])


class CliTest(unittest.TestCase):
    def test_agent_cli_run_dry_run_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            _write(os.path.join(tmp, ".github", "version"), "0.9.0\n")
            memory_path = os.path.join(tmp, ".agent", "memory.json")
            repo_agent._save_memory(tmp, repo_agent.empty_memory())
            before = _read(memory_path)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["run", "--dry-run", "--json"], root=tmp)
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(set(payload), {
                "observation", "candidates", "chosen", "result", "memory",
                "report_line", "dry_run"})
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["chosen"]["kind"], "sync_version")
            self.assertEqual(_read(memory_path), before)
            self.assertEqual(_read(os.path.join(tmp, ".github", "version")).strip(), "0.9.0")

    def test_agent_cli_status_and_reset_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_agent.learn(_candidate(), {"ok": True, "detail": "done"}, root=tmp)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["status", "--json"], root=tmp)
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["wins"], 1)
            self.assertEqual(payload["tries"], 1)
            self.assertIn("sync_version", payload["per_kind"])
            self.assertEqual(payload["last"]["kind"], "sync_version")
            self.assertEqual(payload["memory_path"], ".agent/memory.json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["status"], root=tmp)
            self.assertEqual(code, 0)
            self.assertIn("agent: sync version files \u00b7 hit rate 100% (1/1) \u00b7 0 blocked",
                          out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["reset-memory"], root=tmp)
            self.assertEqual(code, 0)
            self.assertIn("archived to .agent/memory.archive-", out.getvalue())
            memory, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(memory["history"], [])

    def test_main_cli_dispatches_agent(self):
        with mock.patch("vanta.core.agent_cli.main", return_value=0) as called:
            code = cli.main(["agent", "status", "--json"])
        self.assertEqual(code, 0)
        called.assert_called_once_with(["status", "--json"])

    def test_root_help_lists_the_agent_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as caught:
                cli.main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("agent", out.getvalue())
        self.assertIn("|agent]", out.getvalue())

    def test_python_module_entrypoint_runs_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_agent.learn(_candidate(), {"ok": True, "detail": "done"}, root=tmp)
            env = dict(os.environ, VANTA_AGENT_ROOT=tmp, PYTHONIOENCODING="utf-8")
            done = subprocess.run(
                [sys.executable, "-m", "vanta.core.repo_agent", "status", "--json"],
                cwd=ROOT, env=env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=60, **hidden_kwargs())
            self.assertEqual(done.returncode, 0, done.stderr)
            payload = json.loads(done.stdout)
            self.assertEqual(payload["wins"], 1)
            self.assertEqual(payload["tries"], 1)


def _contrast(first, second):
    def channel(value):
        value = value / 255.0
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    def luminance(color):
        r = int(color[1:3], 16)
        g = int(color[3:5], 16)
        b = int(color[5:7], 16)
        return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)

    a, b = sorted((luminance(first), luminance(second)), reverse=True)
    return (a + 0.05) / (b + 0.05)


class SettingsAgentLineTest(unittest.TestCase):
    def test_ui_line_shows_last_action_hit_rate_and_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            memory = repo_agent.empty_memory()
            memory["stats"] = {
                "sync_version": {"wins": 4, "losses": 0, "tries": 4, "last": "t"},
                "refresh_tests_cache": {"wins": 0, "losses": 2, "tries": 2, "last": "t"},
            }
            memory["blocked"] = [{"kind": "refresh_tests_cache",
                                  "context": "tests_cache", "failures": 2, "since": "t"}]
            memory["history"] = [{"ts": "t", "kind": "sync_version", "context": "version",
                                  "score": 0.6, "ok": True, "detail": "done"}]
            repo_agent._save_memory(tmp, memory)
            self.assertEqual(
                repo_agent.ui_line(tmp),
                "agent: sync version files \u00b7 hit rate 67% (4/6) \u00b7 1 blocked")

    def test_ui_line_without_memory_is_honest(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                repo_agent.ui_line(tmp),
                "agent: nothing to do \u00b7 hit rate 0% (0/0) \u00b7 0 blocked")

    def test_settings_refresh_agent_sets_the_line_with_the_light_accent(self):
        class FakeLabel:
            def __init__(self):
                self.kwargs = {}

            def configure(self, **kwargs):
                self.kwargs.update(kwargs)

            def cget(self, name):
                return self.kwargs.get(name, "")

        line = "agent: refresh test cache \u00b7 hit rate 50% (1/2) \u00b7 0 blocked"
        page = SimpleNamespace(app=SimpleNamespace(t=lambda key: key),
                               agent_line=FakeLabel(), _agent_text="")
        previous = T.PALETTE
        try:
            T.use_palette("light")
            with mock.patch.object(repo_agent, "ui_line", return_value=line):
                settings_page.SettingsPage.refresh_agent(page)
            self.assertEqual(page.agent_line.kwargs["text"], line)
            self.assertEqual(page.agent_line.kwargs["fg"], T.ACCENT)
            self.assertEqual(T.ACCENT, T._PALETTE_LIGHT["ACCENT"])
            self.assertGreaterEqual(_contrast(T.ACCENT, T._PALETTE_LIGHT["SURFACE"]), 4.5)
        finally:
            T.use_palette(previous)

    def test_agent_label_uses_the_agent_line_and_the_theme(self):
        parent = object()
        line = "agent: sync version files \u00b7 hit rate 100% (1/1) \u00b7 0 blocked"
        sentinel = object()
        with mock.patch.object(repo_agent, "ui_line", return_value=line), \
                mock.patch.object(settings_page.T, "label", return_value=sentinel) as label:
            self.assertIs(settings_page.agent_label(parent), sentinel)
        label.assert_called_once_with(parent, line, T.EYEBROW, fg=T.ACCENT)


if __name__ == "__main__":
    unittest.main()
