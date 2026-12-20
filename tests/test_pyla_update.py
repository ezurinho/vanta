"""Update checks work from a mocked release, a temporary cache and real exits.

The network layer is the one function that talks to GitHub. These tests replace
it, so a run needs no network and cannot see the user's real cache.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from vanta.harness import doctor  # noqa: E402
from vanta.harness.pyla_harness import VERSION  # noqa: E402

NOW = 1_800_000_000

def bumped(version: str, step: int) -> str:
    parts = [int(part) for part in version.split(".")]
    parts[-1] += step
    if parts[-1] < 0:
        # 0.6.0 has no valid 0.6.-1 tag: borrow one minor so the older
        # release stays a real version (0.5.9) instead of a broken tag.
        parts[-2] -= 1
        parts[-1] = 9
    return ".".join(str(part) for part in parts)

NEWER = bumped(VERSION, 1)
OLDER = bumped(VERSION, -1)

def fetch_returning(payload):
    def fetch(timeout=4):
        return payload

    return fetch

def failing_fetch(timeout=4):
    raise AssertionError("the network must not be used")

class ResolveReleaseTest(unittest.TestCase):
    def test_a_newer_release_is_an_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "release.json")
            info = doctor.resolve_release(
                path=path,
                now=NOW,
                fetch=fetch_returning({"tag": "v" + NEWER, "url": ""}),
            )
            self.assertEqual(info["tag"], NEWER)
            self.assertEqual(info["state"], "known")
            self.assertEqual(info["source"], "network")
            self.assertTrue(os.path.isfile(path))
        rows = dict(doctor.update_rows(VERSION, info))
        self.assertEqual(rows["Status"], "update available")
        self.assertIn(NEWER, rows["Release page"])

    def test_the_same_release_is_up_to_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = doctor.resolve_release(
                path=os.path.join(tmp, "release.json"),
                now=NOW,
                fetch=fetch_returning({"tag": VERSION, "url": ""}),
            )
        rows = dict(doctor.update_rows(VERSION, info))
        self.assertEqual(rows["Status"], "up to date")
        report = dict(
            doctor.doctor_report(
                {
                    "version": VERSION,
                    "latest": info["tag"],
                    "latest_state": info["state"],
                }
            )
        )
        self.assertEqual(report["Latest release"], VERSION + " - up to date")

    def test_an_older_release_is_not_an_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = doctor.resolve_release(
                path=os.path.join(tmp, "release.json"),
                now=NOW,
                fetch=fetch_returning({"tag": "v" + OLDER, "url": ""}),
            )
        rows = dict(doctor.update_rows(VERSION, info))
        self.assertEqual(rows["Status"], "your copy is newer")
        report = dict(
            doctor.doctor_report(
                {
                    "version": VERSION,
                    "latest": info["tag"],
                    "latest_state": info["state"],
                }
            )
        )
        self.assertEqual(report["Latest release"], OLDER + " - your copy is newer")

    def test_an_invalid_tag_is_unknown_and_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "release.json")
            info = doctor.resolve_release(
                path=path,
                now=NOW,
                fetch=fetch_returning({"tag": "nightly-build", "url": ""}),
            )
            self.assertFalse(os.path.exists(path))
        self.assertEqual(info["state"], "invalid")
        rows = dict(doctor.update_rows(VERSION, info))
        self.assertIn("invalid release tag", rows["Status"])
        report = dict(
            doctor.doctor_report(
                {
                    "version": VERSION,
                    "latest": info["tag"],
                    "latest_state": info["state"],
                }
            )
        )
        self.assertIn("invalid release tag", report["Latest release"])

    def test_offline_without_a_cache_is_unknown_and_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = doctor.resolve_release(
                offline=True,
                path=os.path.join(tmp, "release.json"),
                fetch=failing_fetch,
            )
        self.assertEqual(info["state"], "offline")
        rows = dict(doctor.update_rows(VERSION, info))
        self.assertIn("offline and no fresh cache", rows["Status"])
        report = dict(
            doctor.doctor_report(
                {
                    "version": VERSION,
                    "latest": info["tag"],
                    "latest_state": info["state"],
                }
            )
        )
        self.assertEqual(report["Latest release"], "Not checked - offline")

    def test_a_network_failure_is_unknown_and_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = doctor.resolve_release(
                path=os.path.join(tmp, "release.json"),
                now=NOW,
                fetch=fetch_returning(None),
            )
        self.assertEqual(info["state"], "unknown")
        rows = dict(doctor.update_rows(VERSION, info))
        self.assertIn("network unavailable", rows["Status"])

    def test_a_fresh_cache_answers_without_the_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "release.json")
            doctor.write_cache({"tag": "v" + NEWER, "url": ""}, path=path, now=NOW)
            info = doctor.resolve_release(path=path, now=NOW + 60, fetch=failing_fetch)
        self.assertEqual(info["source"], "cache")
        self.assertEqual(info["tag"], NEWER)
        self.assertIn("/tag/v" + NEWER, info["url"])

    def test_a_stale_cache_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "release.json")
            doctor.write_cache(
                {"tag": OLDER, "url": ""}, path=path, now=NOW - doctor.CACHE_SECONDS - 1
            )
            info = doctor.resolve_release(
                path=path, now=NOW, fetch=fetch_returning({"tag": NEWER, "url": ""})
            )
        self.assertEqual(info["source"], "network")
        self.assertEqual(info["tag"], NEWER)

    def test_a_broken_cache_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "release.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            info = doctor.resolve_release(
                path=path, now=NOW, fetch=fetch_returning({"tag": NEWER, "url": ""})
            )
        self.assertEqual(info["source"], "network")
        self.assertEqual(info["tag"], NEWER)

    def test_a_zip_copy_cannot_apply_a_git_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, message = doctor.apply_update(root=tmp)
        self.assertFalse(ok)
        self.assertIn("not a git checkout", message)

class UpdateCliTest(unittest.TestCase):
    def run_update(self, *args):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYLA_UPDATE_CACHE=os.path.join(tmp, "release.json"))
            return subprocess.run(
                [sys.executable, "-m", "vanta.harness.pyla_harness", "update"] + list(args),
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

    def test_up_to_date_exits_zero(self):
        result = self.run_update("--latest", VERSION)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Status: up to date", result.stdout)
        self.assertIn("Result: up to date.", result.stdout)

    def test_a_newer_release_exits_one_and_names_the_download(self):
        result = self.run_update("--latest", NEWER)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Status: update available", result.stdout)
        self.assertIn("releases/tag/v" + NEWER, result.stdout)
        self.assertIn("VANTA-Setup-%s.exe" % NEWER, result.stdout)
        self.assertIn("VANTA.exe", result.stdout)
        self.assertNotIn("win64.zip", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_an_older_release_exits_zero(self):
        result = self.run_update("--latest", OLDER)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("your copy is newer", result.stdout)

    def test_an_invalid_tag_exits_two_without_a_traceback(self):
        result = self.run_update("--latest", "nightly-build")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid release tag", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_offline_with_no_cache_exits_two(self):
        result = self.run_update("--offline")
        self.assertEqual(result.returncode, 2)
        self.assertIn("offline and no fresh cache", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_a_fresh_cache_answers_an_offline_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "release.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"tag": NEWER, "url": "", "checked_at": time.time()}, handle)
            env = dict(os.environ, PYLA_UPDATE_CACHE=path)
            result = subprocess.run(
                [sys.executable, "-m", "vanta.harness.pyla_harness", "update", "--offline"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Source: six-hour cache", result.stdout)
        self.assertIn("Status: update available", result.stdout)

    def test_apply_with_no_update_does_nothing(self):
        result = self.run_update("--apply", "--latest", VERSION)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Result: no update to apply.", result.stdout)

if __name__ == "__main__":
    unittest.main()
