"""The six-hour release cache and the quiet automatic check.

A release lookup is one GitHub call per six hours, not one per window. A
failed automatic check leaves the page resting instead of painting a network
error nobody asked for; a click on "check now" still shows the real error.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from unittest import mock

from vanta.core import updates
from vanta.core.update_worker import UpdateController


def sample_check(available: bool = True, version: str = "0.6.0") -> updates.UpdateCheck:
    return updates.UpdateCheck(
        current="0.5.49",
        version=version,
        available=available,
        published="2026-12-14T00:00:00Z",
        changelog="release notes",
        release_url="https://github.com/ezurinho/vanta/releases/tag/v0.6.0",
        asset=updates.ReleaseAsset(
            name="VANTA-0.6.0-win64.zip",
            url="https://github.com/ezurinho/vanta/releases/download/v0.6.0/VANTA-0.6.0-win64.zip",
            size=1234,
        ),
        checksum_asset=updates.ReleaseAsset(
            name="SHA256SUMS.txt",
            url="https://github.com/ezurinho/vanta/releases/download/v0.6.0/SHA256SUMS.txt",
            size=64,
            sha256="a" * 64,
        ),
    )


def wait(controller: UpdateController, deadline: float = 2.0) -> None:
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        controller.poll()
        if not controller.busy:
            # One more poll delivers the last queued event after the thread exits.
            controller.poll()
            return
        time.sleep(0.005)
    raise AssertionError("controller did not settle")


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip_keeps_assets_and_recomputes_availability(self):
        check = sample_check()
        self.assertTrue(updates.write_cached_check(check, data_dir=self.data))
        loaded = updates.read_cached_check("0.5.49", data_dir=self.data)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.version, "0.6.0")
        self.assertTrue(loaded.available)
        self.assertEqual(loaded.release_url, check.release_url)
        self.assertEqual(loaded.asset, check.asset)
        self.assertEqual(loaded.checksum_asset, check.checksum_asset)
        # The installed version moved past the cached release: not an update.
        self.assertFalse(updates.read_cached_check("0.6.0", data_dir=self.data).available)

    def test_cache_expires_after_six_hours(self):
        now = 1_800_000_000.0
        updates.write_cached_check(sample_check(), data_dir=self.data, now=now)
        fresh = updates.read_cached_check("0.5.49", data_dir=self.data, now=now + 6 * 3600 - 1)
        stale = updates.read_cached_check("0.5.49", data_dir=self.data, now=now + 6 * 3600 + 1)
        self.assertIsNotNone(fresh)
        self.assertIsNone(stale)

    def test_a_damaged_or_foreign_cache_is_ignored(self):
        path = os.path.join(updates.update_dir(self.data), updates.CACHE_FILE)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.assertIsNone(updates.read_cached_check("0.5.49", data_dir=self.data))
        updates.write_cached_check(sample_check(), data_dir=self.data)
        self.assertIsNone(
            updates.read_cached_check("0.5.49", repo="someone/else", data_dir=self.data)
        )
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        payload["version"] = "not-semver"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        self.assertIsNone(updates.read_cached_check("0.5.49", data_dir=self.data))

    def test_a_non_https_asset_url_in_the_cache_is_dropped(self):
        updates.write_cached_check(sample_check(), data_dir=self.data)
        path = os.path.join(updates.update_dir(self.data), updates.CACHE_FILE)
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        payload["asset"]["url"] = "http://example.test/file.zip"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        loaded = updates.read_cached_check("0.5.49", data_dir=self.data)
        self.assertIsNotNone(loaded)
        self.assertIsNone(loaded.asset)

    def test_a_failed_cache_write_is_not_an_error(self):
        with mock.patch("vanta.core.updates.tempfile.mkstemp", side_effect=OSError("read-only")):
            self.assertFalse(updates.write_cached_check(sample_check(), data_dir=self.data))


class QuietAutoCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _controller(self):
        return UpdateController(
            current="0.5.49",
            repo="ezurinho/vanta",
            mode="notify",
            data_dir=self.data,
        )

    def test_a_fresh_cache_is_used_without_calling_github(self):
        updates.write_cached_check(sample_check(), data_dir=self.data)
        controller = self._controller()
        with mock.patch("vanta.core.update_worker.check_for_update") as fetch:
            self.assertTrue(controller.start_check(background=True))
            self.assertFalse(fetch.called)
        self.assertEqual(controller.state.phase, "available")
        self.assertEqual(controller.state.latest, "0.6.0")

    def test_check_now_ignores_the_cache(self):
        updates.write_cached_check(
            sample_check(available=False, version="0.5.49"), data_dir=self.data
        )
        controller = self._controller()
        fresh = updates.UpdateCheck(
            current="0.5.49",
            version="0.6.0",
            available=True,
            published="2026-12-14T00:00:00Z",
            changelog="new",
            release_url="https://github.com/ezurinho/vanta/releases/tag/v0.6.0",
        )
        with mock.patch("vanta.core.update_worker.check_for_update", return_value=fresh) as fetch:
            self.assertTrue(controller.start_check(force=True))
            wait(controller)
            self.assertTrue(fetch.called)
        self.assertEqual(controller.state.phase, "available")

    def test_a_background_network_failure_stays_quiet_and_unknown(self):
        controller = self._controller()
        with mock.patch(
            "vanta.core.update_worker.check_for_update",
            side_effect=updates.UpdateNetworkError("offline"),
        ):
            controller.start_check(background=True)
            wait(controller)
        self.assertEqual(controller.state.phase, "idle")
        self.assertEqual(controller.state.error, "")

    def test_check_now_reports_the_real_network_failure(self):
        controller = self._controller()
        with mock.patch(
            "vanta.core.update_worker.check_for_update",
            side_effect=updates.UpdateNetworkError("offline"),
        ):
            controller.start_check(force=True)
            wait(controller)
        self.assertEqual(controller.state.phase, "error")
        self.assertEqual(controller.state.error, "offline")

    def test_a_successful_check_is_written_for_the_next_window(self):
        fresh = updates.UpdateCheck(
            current="0.5.49",
            version="0.6.0",
            available=True,
            published="2026-12-14T00:00:00Z",
            changelog="new",
            release_url="https://github.com/ezurinho/vanta/releases/tag/v0.6.0",
        )
        controller = self._controller()
        with mock.patch("vanta.core.update_worker.check_for_update", return_value=fresh):
            controller.start_check(background=True)
            wait(controller)
        cached = updates.read_cached_check("0.5.49", data_dir=self.data)
        self.assertIsNotNone(cached)
        self.assertEqual(cached.version, "0.6.0")

    def test_stage_mode_cached_update_starts_the_verified_download(self):
        updates.write_cached_check(sample_check(), data_dir=self.data)
        controller = UpdateController(
            current="0.5.49",
            repo="ezurinho/vanta",
            mode="stage",
            data_dir=self.data,
        )
        download = updates.Downloaded(
            check=sample_check(),
            archive=os.path.join(self.data, "archive.zip"),
            root=os.path.join(self.data, "root"),
            sha256="b" * 64,
            temp_dir=os.path.join(self.data, "temp"),
        )
        with mock.patch("vanta.core.update_worker.download_update", return_value=download) as fetch:
            controller.start_check(background=True)
            wait(controller)
            self.assertTrue(fetch.called)


if __name__ == "__main__":
    unittest.main()
