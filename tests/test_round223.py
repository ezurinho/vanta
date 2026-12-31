"""0.9.22: sharper learning and new checks for the repo agent.

* Context-aware rates, a recency window, failure streaks, a cooldown before a
  blocked action retries and deterministic exploration of an untried action.
* Per-kind confidence, recent rate and streak in status and the CLI.
* New checks `readme_cli`, `commit_trailers` and `agent_ignore`, with the new
  actions `sync_readme_flags` and `fix_gitignore`.
* A per-cycle read cache so observation reads each file once.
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


def _version_observation(version="0.9.28"):
    return {
        "version": version,
        "tests": {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "command": ""},
        "checks": [
            {"name": "version_consistency", "ok": False,
             "detail": "github_version says 0.9.21, expected 0.9.28"},
            {"name": "readme_truth", "ok": False,
             "detail": "missing commands: agent"},
            {"name": "docs_counts", "ok": False,
             "detail": "docs/QUALITY.md:12 says 1, real 2"},
        ],
        "ci": {"workflows": [], "status": "unknown"},
        "errors": [],
        "deps": {"declared": 0, "missing": 0, "outdated": 0, "pinned": 0},
        "timestamp": "2026-12-30T00:00:00Z",
    }


def _iso_ago(**delta):
    moment = datetime.now(timezone.utc) - timedelta(**delta)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_after(**delta):
    moment = datetime.now(timezone.utc) + timedelta(**delta)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class LearningV2Test(unittest.TestCase):
    def test_effective_rate_keeps_laplace_values_for_short_history(self):
        empty = repo_agent.empty_memory()
        self.assertEqual(repo_agent.effective_rate("sync_version", "version", empty), 0.5)
        self.assertEqual(repo_agent.confidence("sync_version", empty), 0.0)
        self.assertEqual(repo_agent.confidence_level(0), "none")
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate("sync_docs_counts", "docs_counts", 0.5)
            for _ in range(2):
                repo_agent.learn(candidate, {"ok": True, "detail": "fixed"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.rate("sync_docs_counts", memory), 0.75)
            self.assertEqual(repo_agent.recent_rate("sync_docs_counts", memory), 0.75)
            self.assertEqual(
                repo_agent.context_rate("sync_docs_counts", "docs_counts", memory), 0.75)
            self.assertEqual(
                repo_agent.effective_rate("sync_docs_counts", "docs_counts", memory), 0.75)
            ranked = repo_agent.decide(_version_observation(), memory)
            self.assertEqual(ranked[0]["kind"], "sync_docs_counts")
            self.assertEqual(ranked[0]["score"], round(0.8 * (0.25 + 0.75 * 0.75), 4))

    def test_context_rate_separates_contexts_of_one_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            a_path = ".github/workflows/a.yml"
            b_path = ".github/workflows/b.yml"
            for _ in range(2):
                repo_agent.learn(_candidate("fix_workflow_hygiene", a_path),
                                 {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(_candidate("fix_workflow_hygiene", b_path),
                             {"ok": True, "detail": "fixed"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.rate("fix_workflow_hygiene", memory), (1 + 1) / (3 + 2))
            self.assertEqual(
                repo_agent.context_rate("fix_workflow_hygiene", a_path, memory), 0.25)
            self.assertEqual(
                repo_agent.context_rate("fix_workflow_hygiene", b_path, memory), 2 / 3)
            self.assertGreater(
                repo_agent.effective_rate("fix_workflow_hygiene", b_path, memory),
                repo_agent.effective_rate("fix_workflow_hygiene", a_path, memory))
            self.assertTrue(repo_agent.is_blocked(memory, "fix_workflow_hygiene", a_path))
            self.assertFalse(repo_agent.is_blocked(memory, "fix_workflow_hygiene", b_path))
            ranked = repo_agent.decide({
                "version": "0.9.28",
                "checks": [{"name": "workflow_hygiene", "ok": False,
                            "detail": "%s: timeout-minutes; %s: timeout-minutes" % (a_path, b_path)}],
            }, memory)
            available = repo_agent.available_candidates(ranked, memory)
            self.assertIn(b_path, [c["context"] for c in available])
            self.assertNotIn(a_path, [c["context"] for c in available])
            data = repo_agent.status(tmp)
            contexts = data["per_kind"]["fix_workflow_hygiene"]["contexts"]
            self.assertEqual(contexts[a_path]["rate"], 0.25)
            self.assertEqual(contexts[b_path]["rate"], 0.6667)
            self.assertEqual(contexts[b_path]["streak"], 0)

    def test_recent_window_reacts_faster_than_all_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            for _ in range(10):
                repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            for _ in range(2):
                repo_agent.learn(candidate, {"ok": False, "detail": "no"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            all_time = repo_agent.rate("sync_version", memory)
            recent = repo_agent.recent_rate("sync_version", memory)
            self.assertEqual(all_time, 11 / 14)
            self.assertEqual(recent, 7 / 10)
            self.assertLess(recent, all_time)
            self.assertLess(
                repo_agent.effective_rate("sync_version", "version", memory), all_time)
            for _ in range(8):
                repo_agent.learn(candidate, {"ok": True, "detail": "ok"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.rate("sync_version", memory), 19 / 22)
            self.assertEqual(repo_agent.recent_rate("sync_version", memory), 9 / 10)
            self.assertGreater(
                repo_agent.recent_rate("sync_version", memory),
                repo_agent.rate("sync_version", memory))

    def test_failure_streak_counts_up_and_resets_on_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            row = memory["stats"]["sync_version"]
            self.assertEqual(row["streak"], 1)
            self.assertEqual(row["best_streak"], 1)
            self.assertEqual(row["contexts"]["version"]["streak"], 1)
            self.assertFalse(repo_agent.is_blocked(memory, "sync_version", "version"))
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            row = memory["stats"]["sync_version"]
            self.assertEqual(row["streak"], 2)
            self.assertEqual(row["best_streak"], 2)
            self.assertTrue(repo_agent.is_blocked(memory, "sync_version", "version"))
            repo_agent.learn(candidate, {"ok": True, "detail": "fixed"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            row = memory["stats"]["sync_version"]
            self.assertEqual(row["streak"], 0)
            self.assertEqual(row["best_streak"], 2)
            self.assertEqual(row["contexts"]["version"]["streak"], 0)
            self.assertEqual(row["contexts"]["version"]["best_streak"], 2)
            self.assertEqual(memory["blocked"], [])

    def test_blocked_action_has_a_cooldown_and_retries_after_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            entry = memory["blocked"][0]
            self.assertIn("cooldown_until", entry)
            self.assertTrue(repo_agent.is_blocked(memory, "sync_version", "version"))
            summary = repo_agent.memory_summary(memory)
            self.assertEqual(len(summary["blocked"]), 1)
            self.assertGreater(summary["blocked"][0]["cooldown_left_s"], 0)
            # The same entry is free once the cooldown has passed.
            self.assertFalse(repo_agent.is_blocked(
                memory, "sync_version", "version", now=_iso_after(days=8)))
            self.assertEqual(
                len(repo_agent.memory_summary(memory, now=_iso_after(days=8))["blocked"]), 0)
            cooled = json.loads(json.dumps(memory))
            cooled["blocked"][0]["since"] = _iso_ago(days=8)
            ranked = repo_agent.decide(_version_observation(), cooled)
            available = repo_agent.available_candidates(ranked, cooled)
            self.assertIn("sync_version", [c["kind"] for c in available])
            # A retry after the cooldown that fails again starts a new cooldown.
            memory["blocked"][0]["since"] = _iso_ago(days=8)
            repo_agent._save_memory(tmp, memory)
            repo_agent.learn(candidate, {"ok": False, "detail": "still broken"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            entry = memory["blocked"][0]
            self.assertEqual(entry["failures"], 3)
            self.assertGreater(repo_agent.cooldown_left(entry), 0)
            self.assertTrue(repo_agent.is_blocked(memory, "sync_version", "version"))
            # A success after the cooldown clears the block for good.
            memory["blocked"][0]["since"] = _iso_ago(days=8)
            repo_agent._save_memory(tmp, memory)
            repo_agent.learn(candidate, {"ok": True, "detail": "fixed"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(memory["blocked"], [])
            data = repo_agent.status(tmp)
            self.assertEqual(data["cooldown_hours"], 168)
            self.assertEqual(data["recent_window"], 8)
            self.assertEqual(data["explore_after"], 4)

    def test_exploration_picks_a_close_untried_action(self):
        obs = _version_observation()
        memory = repo_agent.empty_memory()
        memory["stats"]["sync_version"] = {
            "wins": 4, "losses": 0, "tries": 4, "last": "t",
            "contexts": {"version": {"wins": 4, "losses": 0, "tries": 4, "last": "t"}},
        }
        memory["history"] = [
            {"ts": "t", "kind": "sync_version", "context": "version",
             "score": 0.6, "ok": True, "detail": "ok"}
            for _ in range(4)
        ]
        ranked = repo_agent.decide(obs, memory)
        self.assertEqual([c["kind"] for c in ranked[:2]],
                         ["sync_version", "sync_readme_commands"])
        chosen, explored = repo_agent.choose_candidate(ranked, memory)
        self.assertEqual(chosen["kind"], "sync_readme_commands")
        self.assertTrue(explored)
        # With only two tries the top action is still tried first.
        memory["stats"]["sync_version"] = {"wins": 2, "losses": 0, "tries": 2, "last": "t"}
        memory["history"] = memory["history"][:2]
        chosen, explored = repo_agent.choose_candidate(ranked, memory)
        self.assertEqual(chosen["kind"], "sync_version")
        self.assertFalse(explored)
        # A blocked top action falls back to the next available one.
        memory["blocked"] = [{"kind": "sync_version", "context": "version",
                              "failures": 2, "since": repo_agent._utc_now()}]
        chosen, explored = repo_agent.choose_candidate(ranked, memory)
        self.assertEqual(chosen["kind"], "sync_readme_commands")
        self.assertTrue(explored)
        # Everything blocked means no action.
        memory["blocked"].append({"kind": "sync_readme_commands",
                                  "context": "readme_commands",
                                  "failures": 2, "since": repo_agent._utc_now()})
        memory["blocked"].append({"kind": "sync_docs_counts", "context": "docs_counts",
                                  "failures": 2, "since": repo_agent._utc_now()})
        self.assertEqual(repo_agent.choose_candidate(ranked, memory), (None, False))

    def test_exploration_is_recorded_in_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            _write(os.path.join(tmp, ".github", "version"), "0.9.0\n")
            readme_path = os.path.join(tmp, "README.md")
            _write(readme_path, _read(readme_path).replace(
                "python -m vanta agent", "python -m vanta helper"))
            memory = repo_agent.empty_memory()
            memory["stats"]["sync_version"] = {
                "wins": 4, "losses": 0, "tries": 4, "last": "t",
                "contexts": {"version": {"wins": 4, "losses": 0, "tries": 4, "last": "t"}},
            }
            memory["history"] = [
                {"ts": "t", "kind": "sync_version", "context": "version",
                 "score": 0.6, "ok": True, "detail": "ok"}
                for _ in range(4)
            ]
            repo_agent._save_memory(tmp, memory)
            report = repo_agent.run_cycle({"root": tmp, "check_ci": False})
            self.assertEqual(report["chosen"]["kind"], "sync_readme_commands")
            self.assertTrue(report["result"]["ok"], report["result"]["detail"])
            loaded, _state = repo_agent.load_memory(tmp)
            self.assertEqual(loaded["history"][-1]["kind"], "sync_readme_commands")
            self.assertTrue(loaded["history"][-1]["explored"])
            self.assertEqual(_read(os.path.join(tmp, ".github", "version")).strip(), "0.9.0")

    def test_per_kind_confidence_in_status_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            for _ in range(1):
                repo_agent.learn(_candidate(), {"ok": True, "detail": "ok"}, root=tmp)
            for _ in range(2):
                repo_agent.learn(_candidate("refresh_tests_cache", "tests_cache"),
                                 {"ok": True, "detail": "ok"}, root=tmp)
            for _ in range(5):
                repo_agent.learn(_candidate("sync_docs_counts", "docs_counts"),
                                 {"ok": True, "detail": "ok"}, root=tmp)
            data = repo_agent.status(tmp)
            kinds = data["per_kind"]
            self.assertEqual(kinds["sync_version"]["confidence"], round(1 / 3, 4))
            self.assertEqual(kinds["sync_version"]["confidence_level"], "low")
            self.assertEqual(kinds["refresh_tests_cache"]["confidence"], 0.5)
            self.assertEqual(kinds["refresh_tests_cache"]["confidence_level"], "medium")
            self.assertEqual(kinds["sync_docs_counts"]["confidence"], round(5 / 7, 4))
            self.assertEqual(kinds["sync_docs_counts"]["confidence_level"], "high")
            self.assertEqual(kinds["sync_version"]["streak"], 0)
            self.assertEqual(kinds["sync_version"]["recent_rate"], 0.6667)
            self.assertEqual(kinds["sync_version"]["contexts"]["version"]["wins"], 1)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["status"], root=tmp)
            self.assertEqual(code, 0)
            text = out.getvalue()
            self.assertIn("agent: sync docs test counts", text)
            self.assertIn("conf 0.50 medium", text)
            self.assertIn("conf 0.71 high", text)
            self.assertIn("streak 0", text)

    def test_memory_validation_accepts_streaks_and_contexts(self):
        good = repo_agent.empty_memory()
        good["stats"]["sync_version"] = {
            "wins": 1, "losses": 1, "tries": 2, "last": "t",
            "streak": 1, "best_streak": 2,
            "contexts": {"version": {"wins": 1, "losses": 1, "tries": 2,
                                     "streak": 1, "last": "t"}},
        }
        self.assertTrue(repo_agent._valid_memory(good))
        for bad in (
                {"streak": -1},
                {"best_streak": "x"},
                {"contexts": []},
                {"contexts": {"version": {"wins": 1, "losses": 0, "tries": 1, "streak": "x"}}},
        ):
            data = json.loads(json.dumps(good))
            data["stats"]["sync_version"].update(bad)
            with self.subTest(bad=bad):
                self.assertFalse(repo_agent._valid_memory(data))


class NewChecksTest(unittest.TestCase):
    def test_readme_cli_check_and_sync_readme_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            brief = os.path.join(tmp, "vanta", "core", "brief_cli.py")
            _write(brief, _read(brief).replace(
                '    parser.add_argument("--json", action="store_true",\n'
                '                        help="print the brief as JSON")\n',
                '    parser.add_argument("--json", action="store_true",\n'
                '                        help="print the brief as JSON")\n'
                '    parser.add_argument("--ghost-mode", action="store_true",\n'
                '                        help="a test flag")\n'))
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["readme_cli"]
            self.assertFalse(check["ok"])
            self.assertIn("--ghost-mode", check["detail"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_readme_flags")
            self.assertEqual(candidate["context"], "readme_flags")
            self.assertEqual(candidate["title"], "sync README flags")
            readme_path = os.path.join(tmp, "README.md")
            before = _read(readme_path)
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertEqual(dry["changed"], ["README.md"])
            self.assertEqual(_read(readme_path), before)
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], ["README.md"])
            readme = _read(readme_path)
            self.assertIn("`brief` adds `--json` and `--ghost-mode`.", readme)
            after = repo_agent.observe(tmp, check_ci=False)
            self.assertTrue({c["name"]: c for c in after["checks"]}["readme_cli"]["ok"])
            self.assertTrue({c["name"]: c for c in after["checks"]}["readme_truth"]["ok"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("every visible CLI flag", again["detail"])

    def test_readme_flag_adder_handles_root_and_new_command(self):
        readme = (
            "# Demo\n\n"
            "## Command-line options\n\n"
            "`python -m vanta` accepts `--version` and `--grab`.\n\n"
            "`setup` adds `--profile-dir`.\n\n"
            "## Updates\n\nText.\n"
        )
        grouped = {"python -m vanta": ["--ghost-root"], "harness": ["--ghost-harness"]}
        text, added = repo_agent._add_flags_to_options(
            readme, grouped, ["python -m vanta", "harness"])
        self.assertEqual(len(added), 2)
        self.assertIn("`python -m vanta` accepts `--version`, `--grab` and `--ghost-root`.",
                      text)
        self.assertIn("`harness` adds `--ghost-harness`.", text)
        self.assertLess(text.index("`harness` adds"), text.index("## Updates"))
        none, empty = repo_agent._add_flags_to_options(readme, {}, [])
        self.assertEqual(empty, [])
        self.assertEqual(none, readme)

    def test_agent_ignore_check_and_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            gitignore = os.path.join(tmp, ".gitignore")
            original = _read(gitignore)
            _write(gitignore, original.replace(".agent/tests-cache.json\n", ""))
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["agent_ignore"]
            self.assertFalse(check["ok"])
            self.assertIn(".agent/tests-cache.json", check["detail"])
            ranked = repo_agent.decide(observation, repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "fix_gitignore")
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertEqual(dry["changed"], [".gitignore"])
            self.assertNotIn(".agent/tests-cache.json\n", _read(gitignore))
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], [".gitignore"])
            self.assertIn(".agent/tests-cache.json", _read(gitignore))
            after = repo_agent.observe(tmp, check_ci=False)
            self.assertTrue({c["name"]: c for c in after["checks"]}["agent_ignore"]["ok"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            # A broad `.agent/` line would hide memory.json; the fix replaces it.
            _write(gitignore, ".agent/\n__pycache__/\n")
            observation = repo_agent.observe(tmp, check_ci=False)
            check = {c["name"]: c for c in observation["checks"]}["agent_ignore"]
            self.assertFalse(check["ok"])
            self.assertIn("hides memory.json", check["detail"])
            fixed = repo_agent.act(_candidate("fix_gitignore", "agent_ignore"), {"root": tmp})
            self.assertTrue(fixed["ok"], fixed["detail"])
            text = _read(gitignore)
            self.assertNotIn("\n.agent/\n", "\n" + text)
            self.assertIn(".agent/memory.archive-*.json", text)
            self.assertTrue({c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["agent_ignore"]["ok"])

    def test_commit_trailers_check_reads_git_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, detail = repo_agent._commit_trailers_check(tmp)
            self.assertTrue(ok)
            self.assertIn("no git metadata", detail)
            os.makedirs(os.path.join(tmp, ".git"))
            good_identity = ("ezurinho\t300234059+ezurinho@users.noreply.github.com\t"
                             "ezurinho\t300234059+ezurinho@users.noreply.github.com\tparent")
            with mock.patch.object(repo_agent, "_git_commit_records",
                                   return_value=(good_identity, "Subject\n\nBody only.")):
                ok, detail = repo_agent._commit_trailers_check(tmp)
            self.assertTrue(ok)
            self.assertIn("last 1 commit(s) clean", detail)
            with mock.patch.object(
                    repo_agent, "_git_commit_records",
                    return_value=(good_identity,
                                  "Subject\n\nCo-Authored-By: Bot <bot@example.invalid>")):
                ok, detail = repo_agent._commit_trailers_check(tmp)
            self.assertFalse(ok)
            self.assertIn("tool trailers", detail)
            bad_identity = ("someone\tother@example.invalid\t" + good_identity)
            with mock.patch.object(repo_agent, "_git_commit_records",
                                   return_value=(bad_identity, "Subject")):
                ok, detail = repo_agent._commit_trailers_check(tmp)
            self.assertFalse(ok)
            self.assertIn("outside the allowed author", detail)
            # A shallow clone's root commit has no parents: the identity line
            # ends in a tab and must keep its five fields.
            root_identity = ("ezurinho\t300234059+ezurinho@users.noreply.github.com\t"
                             "ezurinho\t300234059+ezurinho@users.noreply.github.com\t")
            parsed = repo_agent._parse_git_records(
                "\x1e" + root_identity + "\x1fShallow root\n\x1d")
            self.assertEqual(parsed[0], root_identity)
            self.assertEqual(parsed[1], "Shallow root")
            with mock.patch.object(repo_agent, "_git_commit_records",
                                   return_value=(parsed[0], parsed[1])):
                ok, detail = repo_agent._commit_trailers_check(tmp)
            self.assertTrue(ok, detail)
            self.assertIn("last 1 commit(s) clean", detail)

    def test_read_cache_reads_each_file_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "note.txt")
            _write(path, "one")
            cache = {}
            self.assertEqual(repo_agent._read(tmp, "note.txt", cache), "one")
            _write(path, "two")
            self.assertEqual(repo_agent._read(tmp, "note.txt", cache), "one")
            self.assertEqual(repo_agent._read(tmp, "note.txt"), "two")
            self.assertIsNone(repo_agent._read(tmp, "missing.txt", cache))
            self.assertIn("missing.txt", cache)

    def test_observe_reports_new_checks_on_real_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertTrue(checks["readme_cli"]["ok"], checks["readme_cli"]["detail"])
        self.assertRegex(checks["readme_cli"]["detail"],
                         r"^README names all \d+ visible CLI flags$")
        self.assertTrue(checks["commit_trailers"]["ok"], checks["commit_trailers"]["detail"])
        self.assertIn("commit(s) clean", checks["commit_trailers"]["detail"])
        self.assertTrue(checks["agent_ignore"]["ok"], checks["agent_ignore"]["detail"])
        self.assertTrue(checks["installer_deps"]["ok"], checks["installer_deps"]["detail"])
        self.assertTrue(checks["installer_probe"]["ok"], checks["installer_probe"]["detail"])
        self.assertTrue(checks["release_notes_assets"]["ok"],
                        checks["release_notes_assets"]["detail"])
        self.assertTrue(checks["readme_release_assets"]["ok"],
                        checks["readme_release_assets"]["detail"])
        self.assertTrue(checks["workflow_release_assets"]["ok"],
                        checks["workflow_release_assets"]["detail"])
        self.assertTrue(checks["memory_consistency"]["ok"],
                        checks["memory_consistency"]["detail"])
        self.assertEqual(observation["version"], "0.9.28")

    def test_real_cycle_keeps_new_checks_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "repair_memory")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            for name in ("readme_cli", "commit_trailers", "agent_ignore", "installer_deps",
                         "installer_probe", "release_notes_assets", "readme_release_assets",
                         "workflow_release_assets", "memory_consistency"):
                with self.subTest(check=name):
                    self.assertTrue(checks[name]["ok"], checks[name]["detail"])
            memory, state = repo_agent.load_memory(tmp)
            self.assertEqual(state, "ok")
            self.assertEqual(len(memory["history"]), 2)
            self.assertFalse(memory["history"][-1]["explored"])


if __name__ == "__main__":
    unittest.main()
