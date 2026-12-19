"""The updater with the one-file release: VANTA.exe plus SHA256SUMS.txt.

Newer VANTA releases carry the exe and the checksum file, with no zip. The
updater must accept that asset, check its SHA-256, stage it as a payload
folder and let the normal restart swap replace VANTA.exe. No test here opens
a socket or starts a process: the release JSON is a dict and the opener is a
fake response.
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
    def __init__(self, data):
        self._stream = io.BytesIO(data)
        self.headers = {}
        self.closed = False

    def read(self, amount=-1):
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
        if isinstance(value, Exception):
            raise value
        if isinstance(value, Response):
            return value
        if isinstance(value, bytes):
            return Response(value)
        raise AssertionError("no fake response for %s" % url)

    opener.calls = calls
    return opener


def release(assets, body="Changes here."):
    return {
        "tag_name": "v0.5.69",
        "published_at": "2026-12-17T00:00:00Z",
        "html_url": "https://github.com/ezurinho/vanta/releases/tag/v0.5.69",
        "body": body,
        "assets": assets,
    }


def exe_asset(name="VANTA.exe", digest=""):
    item = {
        "name": name,
        "browser_download_url": "https://example.test/" + name,
        "size": 0,
    }
    if digest:
        item["digest"] = "sha256:" + digest
    return item


def sums_asset(name="SHA256SUMS.txt"):
    return {
        "name": name,
        "browser_download_url": "https://example.test/" + name,
        "size": 0,
    }


class ParseTest(unittest.TestCase):
    def test_the_exe_asset_is_the_update_when_there_is_no_zip(self):
        data = release([exe_asset(), sums_asset()])
        check = updates.parse_release(data, "0.5.68")
        self.assertTrue(check.available)
        self.assertIsNotNone(check.asset)
        self.assertEqual(check.asset.name, "VANTA.exe")
        self.assertIsNotNone(check.checksum_asset)
        self.assertEqual(check.checksum_asset.name, "SHA256SUMS.txt")

    def test_another_exe_is_not_the_app(self):
        data = release([exe_asset("VANTA-Launcher.exe"), sums_asset()])
        check = updates.parse_release(data, "0.5.68")
        self.assertIsNone(check.asset)

    def test_a_zip_still_wins_when_both_exist(self):
        data = release([exe_asset(), sums_asset(),
                        {"name": "VANTA-0.5.69-win64.zip",
                         "browser_download_url": "https://example.test/VANTA-0.5.69-win64.zip"}])
        check = updates.parse_release(data, "0.5.68")
        self.assertEqual(check.asset.name, "VANTA-0.5.69-win64.zip")

    def test_the_checksum_in_the_body_is_used_for_the_exe(self):
        data = release([exe_asset()], body="hash: %s  VANTA.exe" % ("b" * 64))
        check = updates.parse_release(data, "0.5.68")
        self.assertEqual(check.asset.sha256, "b" * 64)

    def test_no_exe_and_no_zip_is_still_readable(self):
        check = updates.parse_release(release([sums_asset()]), "0.5.68")
        self.assertTrue(check.available)
        self.assertIsNone(check.asset)
        self.assertIn("VANTA.exe or zip", updates.format_check(check))


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe_bytes = b"MZ" + b"\x00" * 4094
        self.digest = hashlib.sha256(self.exe_bytes).hexdigest()
        self.sums = ("%s  VANTA.exe\n%s  LICENSE\n"
                     % (self.digest, "0" * 64)).encode()

    def test_exe_is_downloaded_verified_and_staged_as_payload(self):
        check = updates.parse_release(release([exe_asset(), sums_asset()]), "0.5.68")
        opener = opener_for({
            "VANTA.exe": Response(self.exe_bytes),
            "SHA256SUMS.txt": Response(self.sums),
        })
        downloaded = updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(downloaded.sha256, self.digest)
        self.assertTrue(os.path.isfile(os.path.join(downloaded.root, "VANTA.exe")))
        with open(os.path.join(downloaded.root, "VANTA.exe"), "rb") as handle:
            self.assertEqual(handle.read(), self.exe_bytes)

    def test_a_bad_hash_for_the_exe_is_discarded(self):
        check = updates.parse_release(release([exe_asset(), sums_asset()]), "0.5.68")
        opener = opener_for({
            "VANTA.exe": Response(self.exe_bytes),
            "SHA256SUMS.txt": Response(("%s  VANTA.exe\n" % ("c" * 64)).encode()),
        })
        with self.assertRaises(updates.ChecksumError):
            updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        leftovers = [name for name in os.listdir(self.tmp.name)
                     if name.startswith("vanta-update-")]
        self.assertEqual(leftovers, [])

    def test_a_missing_hash_for_the_exe_refuses_the_update(self):
        check = updates.parse_release(release([exe_asset(), sums_asset()]), "0.5.68")
        opener = opener_for({
            "VANTA.exe": Response(self.exe_bytes),
            "SHA256SUMS.txt": Response(b"nothing useful\n"),
        })
        with self.assertRaises(updates.ReleaseError):
            updates.download_update(check, opener=opener, temp_dir=self.tmp.name)

    def test_stage_and_swap_replace_the_running_exe(self):
        check = updates.parse_release(release([exe_asset(), sums_asset()]), "0.5.68")
        opener = opener_for({
            "VANTA.exe": Response(self.exe_bytes),
            "SHA256SUMS.txt": Response(self.sums),
        })
        downloaded = updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        self.addCleanup(downloaded.cleanup)
        install = os.path.join(self.tmp.name, "install")
        data = os.path.join(self.tmp.name, "data")
        os.makedirs(install)
        with open(os.path.join(install, "VANTA.exe"), "wb") as handle:
            handle.write(b"MZ" + b"old" * 1024)
        with open(os.path.join(install, "settings.json"), "w", encoding="utf-8") as handle:
            handle.write("keep")
        manifest = updates.stage_update(downloaded, data_dir=data, target=install)
        self.assertEqual(manifest["version"], "0.5.69")
        self.assertEqual(manifest["exe_sha256"], self.digest)
        result = updates.apply_pending_update(data_dir=data, target=install)
        self.assertIsNotNone(result)
        self.assertEqual(result.version, "0.5.69")
        self.assertEqual(result.target, install)
        with open(os.path.join(install, "VANTA.exe"), "rb") as handle:
            self.assertEqual(handle.read(), self.exe_bytes)
        with open(os.path.join(install, "settings.json"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "keep")
        self.assertIsNone(updates.pending_update(data))


class RealReleaseShapeTest(unittest.TestCase):
    """The real v0.5.78 release: LICENSE, SHA256SUMS.txt and VANTA.exe only."""

    def test_the_exe_only_release_offers_the_exe_for_an_older_install(self):
        data = {
            "tag_name": "v0.5.78",
            "published_at": "2026-12-18T17:15:19Z",
            "html_url": "https://github.com/ezurinho/vanta/releases/tag/v0.5.78",
            "body": "# VANTA 0.5.78\r\n\r\nDraft history: the last ten saved draft briefs.",
            "assets": [
                {"name": "LICENSE", "browser_download_url": "https://example.test/LICENSE",
                 "size": 1082},
                {"name": "SHA256SUMS.txt",
                 "browser_download_url": "https://example.test/SHA256SUMS.txt",
                 "size": 150},
                {"name": "VANTA.exe", "browser_download_url": "https://example.test/VANTA.exe",
                 "size": 91455171},
            ],
        }
        same = updates.parse_release(data, "0.5.78")
        self.assertFalse(same.available)
        self.assertEqual(same.version, "0.5.78")
        self.assertEqual(same.asset.name, "VANTA.exe")
        self.assertEqual(same.checksum_asset.name, "SHA256SUMS.txt")
        self.assertIn("Draft history", same.changelog)
        older = updates.parse_release(data, "0.5.77")
        self.assertTrue(older.available)
        self.assertEqual(older.asset.name, "VANTA.exe")
        digest = hashlib.sha256(b"MZ" + b"\x00" * 100).hexdigest()
        sums = ("%s  VANTA.exe\n%s  LICENSE\n" % (digest, "0" * 64)).encode()
        opener = opener_for({"SHA256SUMS.txt": Response(sums)})
        self.assertEqual(updates.expected_sha256(older, opener=opener), digest)

    def test_check_for_update_reads_the_real_api_shape(self):
        payload = json.dumps({
            "tag_name": "v0.5.78",
            "published_at": "2026-12-18T17:15:19Z",
            "html_url": "https://github.com/ezurinho/vanta/releases/tag/v0.5.78",
            "body": "Draft history.",
            "assets": [
                {"name": "LICENSE", "browser_download_url": "https://example.test/LICENSE"},
                {"name": "SHA256SUMS.txt",
                 "browser_download_url": "https://example.test/SHA256SUMS.txt"},
                {"name": "VANTA.exe", "browser_download_url": "https://example.test/VANTA.exe"},
            ],
        }).encode()
        opener = opener_for({"latest": Response(payload)})
        check = updates.check_for_update("0.5.77", opener=opener)
        self.assertTrue(check.available)
        self.assertEqual(check.asset.name, "VANTA.exe")
        self.assertTrue(opener.calls[0].endswith("/repos/ezurinho/vanta/releases/latest"))


if __name__ == "__main__":
    unittest.main()

class DropResponse:
    """A response that carries fewer bytes than its Content-Length promises."""

    def __init__(self, data, status=200, announced=None):
        self._stream = io.BytesIO(data)
        self.status = status
        self.headers = {"Content-Length": str(announced if announced is not None else len(data))}

    def read(self, amount=-1):
        return self._stream.read(amount)

    def close(self):
        pass


class RetryResumeTest(unittest.TestCase):
    """A dropped line retries and resumes with Range from the bytes on disk."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe_bytes = b"MZ" + bytes(range(256)) * 8
        self.digest = hashlib.sha256(self.exe_bytes).hexdigest()
        self.sums = ("%s  VANTA.exe\n" % self.digest).encode()

    def check(self):
        return updates.parse_release(release([exe_asset(), sums_asset()]), "0.5.68")

    def test_a_network_error_retries_and_succeeds(self):
        calls = []

        def opener(request, timeout=0):
            url = getattr(request, "full_url", request)
            calls.append((url, request.get_header("Range")))
            if url.endswith("VANTA.exe"):
                if len([c for c in calls if c[0].endswith("VANTA.exe")]) == 1:
                    raise urllib.error.URLError("connection reset")
                return Response(self.exe_bytes)
            return Response(self.sums)

        with mock.patch.object(updates.time, "sleep"):
            downloaded = updates.download_update(
                self.check(), opener=opener, temp_dir=self.tmp.name, timeout=0.01
            )
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(downloaded.sha256, self.digest)
        exe_calls = [c for c in calls if c[0].endswith("VANTA.exe")]
        self.assertEqual(len(exe_calls), 2)
        self.assertIsNone(exe_calls[0][1])

    def test_a_short_body_resumes_from_the_partial_file(self):
        half = len(self.exe_bytes) // 2
        seen = []

        def opener(request, timeout=0):
            url = getattr(request, "full_url", request)
            if not url.endswith("VANTA.exe"):
                return Response(self.sums)
            header = request.get_header("Range")
            seen.append(header)
            if header is None:
                # Announces the whole file, sends half, then the line drops.
                return DropResponse(self.exe_bytes[:half], status=200,
                                    announced=len(self.exe_bytes))
            start = int(header.split("=")[1].rstrip("-"))
            return DropResponse(self.exe_bytes[start:], status=206)

        with mock.patch.object(updates.time, "sleep"):
            downloaded = updates.download_update(
                self.check(), opener=opener, temp_dir=self.tmp.name, timeout=0.01
            )
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(seen, [None, "bytes=%d-" % half])
        self.assertEqual(downloaded.sha256, self.digest)
        with open(os.path.join(downloaded.root, "VANTA.exe"), "rb") as handle:
            self.assertEqual(handle.read(), self.exe_bytes)

    def test_a_server_that_ignores_range_restarts_cleanly(self):
        seen = []

        def opener(request, timeout=0):
            url = getattr(request, "full_url", request)
            if not url.endswith("VANTA.exe"):
                return Response(self.sums)
            header = request.get_header("Range")
            seen.append(header)
            if header is None:
                return DropResponse(self.exe_bytes[:10], status=200,
                                    announced=len(self.exe_bytes))
            # Ignores Range: answers 200 with the whole body.
            return DropResponse(self.exe_bytes, status=200)

        with mock.patch.object(updates.time, "sleep"):
            downloaded = updates.download_update(
                self.check(), opener=opener, temp_dir=self.tmp.name, timeout=0.01
            )
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(seen, [None, "bytes=10-"])
        self.assertEqual(downloaded.sha256, self.digest)

    def test_a_404_is_not_retried(self):
        calls = []

        def opener(request, timeout=0):
            calls.append(getattr(request, "full_url", request))
            raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)

        with self.assertRaises(updates.UpdateNetworkError) as caught:
            updates.download_update(self.check(), opener=opener,
                                    temp_dir=self.tmp.name, timeout=0.01)
        self.assertEqual(len(calls), 1)
        self.assertIn("HTTP 404", str(caught.exception))

    def test_the_download_gives_up_after_the_attempts(self):
        calls = []

        def opener(request, timeout=0):
            url = getattr(request, "full_url", request)
            calls.append(url)
            if url.endswith("VANTA.exe"):
                raise urllib.error.URLError("offline")
            return Response(self.sums)

        with mock.patch.object(updates.time, "sleep"):
            with self.assertRaises(updates.UpdateNetworkError) as caught:
                updates.download_update(self.check(), opener=opener,
                                        temp_dir=self.tmp.name, timeout=0.01)
        self.assertEqual(len([c for c in calls if c.endswith("VANTA.exe")]),
                         updates.DOWNLOAD_ATTEMPTS)
        self.assertIn("offline", str(caught.exception))
        leftovers = [name for name in os.listdir(self.tmp.name)
                     if name.startswith("vanta-update-")]
        self.assertEqual(leftovers, [])
