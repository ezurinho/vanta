"""0.9.28: installer probe check, UCB fallback, retry-ready and context confidence.

* New check `installer_probe` and action `sync_installer_probe` keep the
  runtime probe in `installer.py` importing every package in
  `installer-manifest.json`.
* A blocked top candidate falls back to the available action with the best
  UCB score.
* Status shows per-context confidence and best streak, plus blocks whose
  cooldown ended; compaction drops expired blocks.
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
OLD_PROBE = 'code = ("import numpy, onnxruntime, mss, cv2, tkinter;'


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


def _set_old_probe(path):
    text = _read(path)
    start = text.find("def _verify_runtime(")
    if start < 0:
        raise AssertionError("installer.py has no _verify_runtime function")
    head, tail = text[:start], text[start:]
    new_tail = re.sub(r'code = \("import [^;"]+;', OLD_PROBE, tail, count=1)
    if new_tail == tail:
        raise AssertionError("installer.py has no runtime probe line to replace")
    _write(path, head + new_tail)


class InstallerProbeTest(unittest.TestCase):
    def test_installer_probe_check_and_sync_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            installer = os.path.join(tmp, "installer.py")
            _set_old_probe(installer)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_probe"]
            self.assertFalse(check["ok"])
            self.assertIn("misses psutil, PIL", check["detail"])
            ranked = repo_agent.decide(repo_agent.observe(tmp, check_ci=False),
                                       repo_agent.empty_memory())
            candidate = next(c for c in ranked if c["kind"] == "sync_installer_probe")
            self.assertEqual(candidate["title"], "sync installer probe")
            dry = repo_agent.act(candidate, {"root": tmp, "dryRun": True})
            self.assertTrue(dry["ok"])
            self.assertIn("dry run", dry["detail"])
            self.assertIn(OLD_PROBE, _read(installer))
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], ["installer.py"])
            text = _read(installer)
            self.assertIn("import numpy, onnxruntime, mss, cv2, tkinter, psutil, PIL;", text)
            self.assertIn("'opencv', cv2.__version__", text)
            after = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_probe"]
            self.assertTrue(after["ok"], after["detail"])
            self.assertIn("imports 6 manifest packages", after["detail"])
            again = repo_agent.act(candidate, {"root": tmp})
            self.assertTrue(again["ok"])
            self.assertEqual(again["changed"], [])
            self.assertIn("already imports", again["detail"])

    def test_installer_probe_follows_manifest_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            installer = os.path.join(tmp, "installer.py")
            _set_old_probe(installer)
            manifest = os.path.join(tmp, "installer-manifest.json")
            data = json.loads(_read(manifest))
            data["dependencies"] = [item for item in data["dependencies"]
                                    if not item.lower().startswith("pillow")]
            _write(manifest, json.dumps(data, indent=2) + "\n")
            # Without pillow the probe no longer needs PIL, so the old line
            # only misses psutil.
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_probe"]
            self.assertFalse(check["ok"])
            self.assertIn("misses psutil", check["detail"])
            self.assertNotIn("PIL", check["detail"])

    def test_installer_probe_handles_missing_file_and_probe_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            installer = os.path.join(tmp, "installer.py")
            os.remove(installer)
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_probe"]
            self.assertFalse(check["ok"])
            self.assertIn("installer.py is missing", check["detail"])
            candidate = _candidate("sync_installer_probe", "installer_probe")
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("installer.py is missing", result["detail"])
            _write(installer, "def _verify_runtime(python, paths):\n    pass\n")
            check = {c["name"]: c for c in repo_agent.observe(
                tmp, check_ci=False)["checks"]}["installer_probe"]
            self.assertFalse(check["ok"])
            self.assertIn("no runtime probe import line", check["detail"])
            result = repo_agent.act(candidate, {"root": tmp})
            self.assertFalse(result["ok"])
            self.assertIn("no runtime probe import line", result["detail"])


class LearningV4Test(unittest.TestCase):
    def test_blocked_top_falls_back_to_best_ucb_score(self):
        memory = repo_agent.empty_memory()
        memory["stats"] = {
            "tried": {"wins": 1, "losses": 0, "tries": 1, "last": "t"},
        }
        memory["blocked"] = [{"kind": "top", "context": "x", "failures": 2,
                              "since": repo_agent._utc_now()}]
        top = {"kind": "top", "context": "x", "base": 0.98, "score": 0.95}
        tried = {"kind": "tried", "context": "y", "base": 0.8, "score": 0.72}
        fresh = {"kind": "fresh", "context": "z", "base": 1.0, "score": 0.70}
        self.assertGreater(repo_agent.ucb_score(fresh, memory),
                           repo_agent.ucb_score(tried, memory))
        chosen, explored = repo_agent.choose_candidate([top, tried, fresh], memory)
        # The old fallback took the first available candidate (tried); the
        # UCB fallback picks the untried kind with the better bonus.
        self.assertEqual(chosen["kind"], "fresh")
        self.assertTrue(explored)
        chosen, explored = repo_agent.choose_candidate([top, tried], memory)
        self.assertEqual(chosen["kind"], "tried")
        self.assertTrue(explored)

    def test_context_confidence_and_best_streak_in_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate("fix_gitignore", "agent_ignore")
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(candidate, {"ok": True, "detail": "fixed"}, root=tmp)
            data = repo_agent.status(tmp)
            row = data["per_kind"]["fix_gitignore"]["contexts"]["agent_ignore"]
            self.assertEqual(row["tries"], 2)
            self.assertEqual(row["wins"], 1)
            self.assertEqual(row["streak"], 0)
            self.assertEqual(row["best_streak"], 1)
            self.assertEqual(row["confidence"], 0.5)
            self.assertEqual(row["confidence_level"], "medium")

    def test_retry_ready_and_expired_block_compaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _candidate()
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            repo_agent.learn(candidate, {"ok": False, "detail": "x"}, root=tmp)
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual(repo_agent.memory_summary(memory)["blocked"][0]["failures"], 2)
            self.assertFalse(repo_agent._memory_needs_compaction(memory))
            self.assertEqual(len(repo_agent._compacted(memory)["blocked"]), 1)
            memory["blocked"][0]["since"] = _iso_ago(days=8)
            repo_agent._save_memory(tmp, memory)
            summary = repo_agent.memory_summary(memory)
            self.assertEqual(summary["blocked"], [])
            self.assertEqual(len(summary["retry_ready"]), 1)
            self.assertEqual(summary["retry_ready"][0]["cooldown_left_s"], 0)
            self.assertTrue(repo_agent._memory_needs_compaction(memory))
            self.assertEqual(repo_agent._compacted(memory)["blocked"], [])
            data = repo_agent.status(tmp)
            self.assertEqual(len(data["retry_ready"]), 1)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = agent_cli.main(["status"], root=tmp)
            self.assertEqual(code, 0)
            self.assertIn("ready to retry: sync_version version", out.getvalue())
            compact = _candidate("compact_memory", "memory")
            result = repo_agent.act(compact, {"root": tmp})
            self.assertTrue(result["ok"], result["detail"])
            self.assertEqual(result["changed"], [".agent/memory.json"])
            reloaded, _state = repo_agent.load_memory(tmp)
            self.assertEqual(reloaded["blocked"], [])
            self.assertEqual(repo_agent.memory_summary(reloaded)["retry_ready"], [])


class RealRepoTest(unittest.TestCase):
    def test_observe_reports_installer_probe_on_real_repo(self):
        observation = repo_agent.observe(ROOT, check_ci=False)
        checks = {c["name"]: c for c in observation["checks"]}
        self.assertIn("installer_probe", checks)
        self.assertTrue(checks["installer_probe"]["ok"], checks["installer_probe"]["detail"])
        self.assertEqual(observation["version"], "0.9.28")

    def test_real_cycle_fixes_installer_probe_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            _copy_repo(tmp)
            repo_agent._save_memory(tmp, repo_agent.empty_memory())
            installer = os.path.join(tmp, "installer.py")
            _set_old_probe(installer)
            counts = _docs_counts()
            with mock.patch.object(repo_agent, "_suite_counts", return_value=counts):
                first = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(first["chosen"]["kind"], "sync_installer_probe")
                self.assertTrue(first["result"]["ok"], first["result"]["detail"])
                self.assertIn("psutil, PIL", _read(installer))
                memory, state = repo_agent.load_memory(tmp)
                self.assertEqual(state, "ok")
                self.assertEqual(memory["history"][-1]["kind"], "sync_installer_probe")
                second = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertEqual(second["chosen"]["kind"], "refresh_tests_cache")
                self.assertTrue(second["result"]["ok"], second["result"]["detail"])
                third = repo_agent.run_cycle({"root": tmp, "check_ci": False})
                self.assertIsNone(third["chosen"])
            checks = {c["name"]: c for c in third["observation"]["checks"]}
            self.assertTrue(checks["installer_probe"]["ok"], checks["installer_probe"]["detail"])
            self.assertTrue(checks["tests_cache"]["ok"], checks["tests_cache"]["detail"])
            self.assertTrue(checks["docs_counts"]["ok"], checks["docs_counts"]["detail"])
            memory, _state = repo_agent.load_memory(tmp)
            self.assertEqual([row["kind"] for row in memory["history"]],
                             ["sync_installer_probe", "refresh_tests_cache"])


if __name__ == "__main__":
    unittest.main()
