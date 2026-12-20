"""Update path end to end, with no socket and no real process.

One flow: check the latest release, show a short changelog only when the
release is newer, download with a retry after a dropped line, reject a wrong
SHA-256, then stage and apply the new exe while the user's data stays.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from vanta.core import updates


class Response:
    def __init__(self, data, status=200, headers=None, short=False):
        self._stream = io.BytesIO(data)
        self.headers = dict(headers or {})
        self.status = status
        self._short = short
        self.closed = False

    def read(self, amount=-1):
        if self._short and amount and amount > 0:
            amount = max(1, amount // 2)
        return self._stream.read(amount)

    def close(self):
        self.closed = True


def opener_for(routes):
    calls = []

    def opener(request, timeout=0):
        url = getattr(request, "full_url", request)
        calls.append(url)
        key = url.rsplit("/", 1)[-1]
        value = routes.get(key)
        if isinstance(value, list):
            value = value.pop(0) if len(value) > 1 else value[0]
        if isinstance(value, Exception):
            raise value
        if isinstance(value, Response):
            return value
        if isinstance(value, bytes):
            return Response(value)
        raise AssertionError("no fake response for %s" % url)

    opener.calls = calls
    return opener


def release(assets, body="Short notes.", tag="v0.5.91"):
    return {
        "tag_name": tag,
        "published_at": "2026-12-20T00:00:00Z",
        "html_url": "https://github.com/ezurinho/vanta/releases/tag/" + tag,
        "body": body,
        "assets": assets,
    }


def exe_asset(name="VANTA.exe"):
    return {"name": name, "browser_download_url": "https://example.test/" + name, "size": 0}


def sums_asset():
    return {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.test/SHA256SUMS.txt", "size": 0}


class UpdateFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe_bytes = b"MZ" + b"\x01" * 4094
        self.digest = hashlib.sha256(self.exe_bytes).hexdigest()
        self.sums = ("%s  VANTA.exe\n" % self.digest).encode()

    def test_check_shows_a_short_changelog_only_for_a_newer_release(self):
        long_body = "line\n" * 3000
        opener = opener_for({"latest": json.dumps(release([exe_asset(), sums_asset()], body=long_body)).encode()})
        check = updates.check_for_update("0.5.90", opener=opener)
        self.assertTrue(check.available)
        self.assertLessEqual(len(check.changelog), updates.MAX_CHANGELOG + 4)
        self.assertIn("update available", updates.format_check(check).lower())
        same = updates.check_for_update("0.5.91", opener=opener)
        self.assertFalse(same.available)
        self.assertNotIn("Short notes", updates.format_check(same))

    def test_download_retries_after_a_dropped_line_and_verifies(self):
        check = updates.check_for_update(
            "0.5.90", opener=opener_for({"latest": json.dumps(release([exe_asset(), sums_asset()])).encode()}))
        failing = urllib.error.URLError("connection reset")
        opener = opener_for({
            "VANTA.exe": [failing, Response(self.exe_bytes)],
            "SHA256SUMS.txt": Response(self.sums),
        })
        with mock.patch.object(updates.time, "sleep"):
            downloaded = updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(downloaded.sha256, self.digest)
        self.assertTrue(any("VANTA.exe" in url for url in opener.calls))

    def test_a_wrong_sha256_is_rejected(self):
        check = updates.check_for_update(
            "0.5.90", opener=opener_for({"latest": json.dumps(release([exe_asset(), sums_asset()])).encode()}))
        bad = ("%s  VANTA.exe\n" % ("0" * 64)).encode()
        opener = opener_for({"VANTA.exe": Response(self.exe_bytes), "SHA256SUMS.txt": Response(bad)})
        before = set(os.listdir(self.tmp.name))
        with self.assertRaises(updates.ChecksumError):
            updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        self.assertEqual(set(os.listdir(self.tmp.name)), before, "the rejected download is thrown away")

    def test_release_with_setup_and_exe_picks_the_exe_never_the_setup(self):
        # The real release ships VANTA.exe, VANTA-Setup-<ver>.exe, LICENSE and
        # SHA256SUMS.txt, with no zip. The updater must take VANTA.exe (the
        # one-file build), read its hash from SHA256SUMS.txt and stage it as
        # payload/VANTA.exe; the Setup installer is never picked.
        assets = [
            exe_asset(),
            exe_asset("VANTA-Setup-0.5.91.exe"),
            {"name": "LICENSE", "browser_download_url": "https://example.test/LICENSE", "size": 0},
            sums_asset(),
        ]
        check = updates.check_for_update(
            "0.5.90", opener=opener_for({"latest": json.dumps(release(assets)).encode()}))
        self.assertIsNotNone(check.asset)
        self.assertEqual(check.asset.name, "VANTA.exe")
        self.assertEqual(check.checksum_asset.name, "SHA256SUMS.txt")
        self.assertTrue(updates.is_binary_asset(check.asset))
        self.assertEqual(updates._payload_name(check), "VANTA.exe")
        opener = opener_for({"VANTA.exe": Response(self.exe_bytes), "SHA256SUMS.txt": Response(self.sums)})
        downloaded = updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        self.addCleanup(downloaded.cleanup)
        self.assertFalse(any("Setup" in url for url in opener.calls), opener.calls)
        payload = os.path.join(downloaded.root, "VANTA.exe")
        self.assertTrue(os.path.isfile(payload))
        with open(payload, "rb") as handle:
            self.assertEqual(handle.read(), self.exe_bytes)

    def test_apply_installs_the_new_exe_and_keeps_user_data(self):
        check = updates.check_for_update(
            "0.5.90", opener=opener_for({"latest": json.dumps(release([exe_asset(), sums_asset()])).encode()}))
        opener = opener_for({"VANTA.exe": Response(self.exe_bytes), "SHA256SUMS.txt": Response(self.sums)})
        downloaded = updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        self.addCleanup(downloaded.cleanup)
        target = os.path.join(self.tmp.name, "install")
        room = os.path.join(self.tmp.name, "data")
        os.makedirs(target)
        os.makedirs(room)
        with open(os.path.join(target, "VANTA.exe"), "wb") as handle:
            handle.write(b"MZ" + b"\x00" * 100)
        settings = os.path.join(room, "settings.json")
        with open(settings, "w", encoding="utf-8") as handle:
            handle.write('{"armed": false, "playstyle": "mine"}')
        updates.stage_update(downloaded, data_dir=room, target=target)
        result = updates.apply_pending_update(data_dir=room, target=target)
        self.assertIsNotNone(result)
        self.assertEqual(result.version, "0.5.91")
        with open(os.path.join(target, "VANTA.exe"), "rb") as handle:
            self.assertEqual(handle.read(), self.exe_bytes)
        with open(settings, encoding="utf-8") as handle:
            self.assertIn('"playstyle": "mine"', handle.read())
        self.assertEqual(updates.installed_version(room), "0.5.91")
        self.assertIsNone(updates.pending_update(room))


if __name__ == "__main__":
    unittest.main()
