"""The verified download, stage and apply path, end to end in a temp folder."""

import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from contextlib import nullcontext
from unittest import mock

from vanta.core import updates


class Response:
    def __init__(self, payload=b"", headers=None):
        self._stream = io.BytesIO(payload)
        self.headers = headers or {}

    def read(self, size=-1):
        return self._stream.read(size)

    def close(self):
        pass


def release(asset=None, checksum=None):
    return updates.UpdateCheck(
        current="1.0.0", version="1.1.0", available=True,
        published="2026-12-09T00:00:00Z", changelog="notes",
        release_url="https://example.test/release",
        asset=asset, checksum_asset=checksum)


def make_zip(folder):
    archive = os.path.join(folder, "VANTA.zip")
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("VANTA.exe", b"new program")
        bundle.writestr("VANTA/config.json", b"{}")
    return archive


class DownloadTest(unittest.TestCase):
    def test_copy_read_and_hash(self):
        response = Response(b"abc", {"Content-Length": "3"})
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "file")
            seen = []
            self.assertEqual(updates._copy_response(response, path, 0,
                                                    lambda a, b: seen.append((a, b))), 3)
            self.assertEqual(open(path, "rb").read(), b"abc")
            self.assertEqual(seen[-1], (3, 3))
            self.assertEqual(updates.sha256_file(path),
                             hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(updates._read(Response(b"xxxx"), 4), b"xxxx")
        request = updates._request("https://example.test/x")
        self.assertEqual(request.get_header("User-agent"), "VANTA-updater")

    def test_checksum_from_a_file_or_the_body(self):
        digest = "b" * 64
        asset = updates.ReleaseAsset("VANTA.zip", "https://example.test/VANTA.zip", 10)
        check = release(asset=asset,
                        checksum=updates.ReleaseAsset("SHA256SUMS",
                                                     "https://example.test/sums"))
        opener = mock.Mock(return_value=Response((digest + "  VANTA.zip\n").encode()))
        self.assertEqual(updates.expected_sha256(check, opener=opener), digest)
        with self.assertRaises(updates.UpdateNetworkError):
            updates.expected_sha256(check, opener=mock.Mock(side_effect=OSError("down")))
        with self.assertRaises(updates.ReleaseError):
            updates.expected_sha256(release())
        with self.assertRaises(updates.ReleaseError):
            updates.expected_sha256(release(asset=updates.ReleaseAsset("VANTA.zip", "u")))

    def test_extract_refuses_unsafe_paths_and_returns_the_payload(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = make_zip(folder)
            root = updates.extract_zip(archive, os.path.join(folder, "out"))
            self.assertTrue(os.path.isfile(os.path.join(root, "VANTA.exe")))
            self.assertEqual(updates.payload_root(root), root)
            self.assertEqual(updates.payload_root(os.path.join(folder, "absent")), 
                             os.path.join(folder, "absent"))
            unsafe = os.path.join(folder, "unsafe.zip")
            with zipfile.ZipFile(unsafe, "w") as bundle:
                bundle.writestr("../outside.exe", b"x")
            with self.assertRaises(updates.ReleaseError):
                updates.extract_zip(unsafe, os.path.join(folder, "bad"))
            absolute = os.path.join(folder, "absolute.zip")
            with zipfile.ZipFile(absolute, "w") as bundle:
                bundle.writestr("/absolute.exe", b"x")
            with self.assertRaises(updates.ReleaseError):
                updates.extract_zip(absolute, os.path.join(folder, "bad2"))

    def test_download_rejects_a_wrong_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = make_zip(folder)
            payload = open(archive, "rb").read()
            asset = updates.ReleaseAsset("VANTA.zip", "https://example.test/VANTA.zip",
                                         len(payload), "c" * 64)
            check = release(asset=asset)
            with self.assertRaises(updates.ChecksumError):
                updates.download_update(check, opener=lambda *a, **k: Response(payload))
            with self.assertRaises(updates.ReleaseError):
                updates.download_update(release(), opener=lambda *a, **k: Response(payload))

    def test_download_stage_and_apply(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = make_zip(folder)
            payload = open(archive, "rb").read()
            digest = hashlib.sha256(payload).hexdigest()
            asset = updates.ReleaseAsset("VANTA.zip", "https://example.test/VANTA.zip",
                                         len(payload), digest)
            check = release(asset=asset)
            downloaded = updates.download_update(
                check, opener=lambda *a, **k: Response(payload),
                temp_dir=folder)
            self.assertEqual(downloaded.sha256, digest)
            data = os.path.join(folder, "data")
            target = os.path.join(folder, "install")
            manifest = updates.stage_update(downloaded, data_dir=data, target=target)
            self.assertEqual(manifest["version"], "1.1.0")
            pending = updates.pending_update(data)
            self.assertEqual(pending["version"], "1.1.0")
            result = updates.apply_pending_update(
                data_dir=data, target=target, installed="1.0.0")
            self.assertEqual(result.version, "1.1.0")
            self.assertEqual(result.copied,
                             ("VANTA.exe", os.path.join("VANTA", "config.json")))
            self.assertTrue(os.path.isfile(os.path.join(target, "VANTA.exe")))
            self.assertIsNone(updates.pending_update(data))

    def test_an_old_or_missing_stage_is_left_alone(self):
        with tempfile.TemporaryDirectory() as data:
            self.assertIsNone(updates.pending_update(data))
            self.assertIsNone(updates.apply_pending_update(data_dir=data))
            folder = os.path.join(updates.update_dir(data), "pending")
            os.makedirs(os.path.join(folder, "payload"))
            with open(os.path.join(folder, "pending.json"), "w", encoding="utf-8") as handle:
                json.dump({"version": "0.9.0", "current": "1.0.0"}, handle)
            self.assertIsNone(updates.apply_pending_update(data_dir=data,
                                                           installed="1.0.0"))
            self.assertFalse(os.path.isdir(folder))
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "pending.json"), "w", encoding="utf-8") as handle:
                handle.write("{")
            self.assertIsNone(updates.pending_update(data))
            updates.clear_pending(data)

    def test_a_guard_blocks_the_apply(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = make_zip(folder)
            payload = open(archive, "rb").read()
            asset = updates.ReleaseAsset("VANTA.zip", "https://example.test/VANTA.zip", len(payload),
                                         hashlib.sha256(payload).hexdigest())
            downloaded = updates.download_update(
                release(asset=asset), opener=lambda *a, **k: Response(payload),
                temp_dir=folder)
            data = os.path.join(folder, "data")
            target = os.path.join(folder, "install")
            updates.stage_update(downloaded, data_dir=data, target=target)
            with mock.patch("vanta.core.session_lock.update_guard", return_value=nullcontext()), \
                    mock.patch("vanta.core.session_lock.active_session", return_value=None):
                with self.assertRaises(updates.UpdateBlocked):
                    updates.apply_pending_update(data_dir=data, target=target,
                                                 installed="1.0.0",
                                                 guard=lambda: True)
