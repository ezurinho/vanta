"""0.8.0: signed updates, verified copies and trial rollback.

No test here opens a socket or starts a real app. The release JSON is a
dict, the opener is a fake response, and the launcher's child is a mock.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from scripts import sign_release
from vanta.core import ed25519, launcher, updates

TEST_SEED = bytes.fromhex("2a" * 32)
TEST_PUBLIC = ed25519.public_key(TEST_SEED).hex()


class Response:
    def __init__(self, data, status=200, headers=None):
        self._stream = io.BytesIO(data)
        self.headers = dict(headers or {})
        self.status = status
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


def signed_release(
    version="0.8.0",
    exe_bytes=b"MZ" + b"\x01" * 4094,
    seed=TEST_SEED,
    tamper=None,
    manifest_version=None,
    size_delta=0,
):
    digest = hashlib.sha256(exe_bytes).hexdigest()
    sums = ("%s  VANTA.exe\n" % digest).encode()
    listed_version = manifest_version or version
    manifest = {
        "schema": 1,
        "version": listed_version,
        "tag": "v" + listed_version,
        "assets": [
            {
                "name": "VANTA.exe",
                "sha256": digest,
                "size": len(exe_bytes) + size_delta,
            }
        ],
    }
    manifest_bytes = (
        json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    signature = ed25519.sign(seed, manifest_bytes).hex().encode()
    if tamper == "manifest":
        manifest_bytes = manifest_bytes.replace(digest.encode(), b"0" * 64)
    if tamper == "signature":
        signature = ed25519.sign(bytes.fromhex("33" * 32), manifest_bytes).hex().encode()
    assets = [
        {
            "name": "VANTA.exe",
            "browser_download_url": "https://example.test/VANTA.exe",
            "size": len(exe_bytes),
        },
        {
            "name": "SHA256SUMS.txt",
            "browser_download_url": "https://example.test/SHA256SUMS.txt",
            "size": len(sums),
        },
        {
            "name": "release-manifest.json",
            "browser_download_url": "https://example.test/release-manifest.json",
            "size": len(manifest_bytes),
        },
        {
            "name": "release-manifest.json.sig",
            "browser_download_url": "https://example.test/release-manifest.json.sig",
            "size": len(signature),
        },
    ]
    payload = {
        "tag_name": "v" + version,
        "published_at": "2026-12-22T00:00:00Z",
        "html_url": "https://github.com/ezurinho/vanta/releases/tag/v" + version,
        "body": "Signed update.",
        "assets": assets,
    }
    routes = {
        "VANTA.exe": Response(exe_bytes),
        "SHA256SUMS.txt": Response(sums),
        "release-manifest.json": Response(manifest_bytes),
        "release-manifest.json.sig": Response(signature),
    }
    return payload, routes, digest


def unsigned_release(version, exe_bytes=b"MZ" + b"\x02" * 4094):
    digest = hashlib.sha256(exe_bytes).hexdigest()
    sums = ("%s  VANTA.exe\n" % digest).encode()
    payload = {
        "tag_name": "v" + version,
        "published_at": "2026-12-22T00:00:00Z",
        "html_url": "https://github.com/ezurinho/vanta/releases/tag/v" + version,
        "body": "Unsigned update.",
        "assets": [
            {
                "name": "VANTA.exe",
                "browser_download_url": "https://example.test/VANTA.exe",
                "size": len(exe_bytes),
            },
            {
                "name": "SHA256SUMS.txt",
                "browser_download_url": "https://example.test/SHA256SUMS.txt",
                "size": len(sums),
            },
        ],
    }
    routes = {
        "VANTA.exe": Response(exe_bytes),
        "SHA256SUMS.txt": Response(sums),
    }
    return payload, routes, digest


class Ed25519Test(unittest.TestCase):
    def test_rfc_8032_vectors(self):
        seed = bytes.fromhex(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"
        )
        public = ed25519.public_key(seed)
        self.assertEqual(
            public.hex(),
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        )
        signature = ed25519.sign(seed, b"")
        self.assertEqual(
            signature.hex(),
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
        )
        self.assertTrue(ed25519.verify(public, b"", signature))
        self.assertFalse(ed25519.verify(public, b"x", signature))
        self.assertFalse(ed25519.verify(public, b"", signature[:-1] + b"\x00"))
        self.assertFalse(ed25519.verify(b"\x00" * 32, b"", signature))
        self.assertFalse(ed25519.verify(public, b"", b"short"))

    def test_a_second_vector_and_text_forms(self):
        seed = bytes.fromhex(
            "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb"
        )
        public = ed25519.public_key(seed)
        signature = ed25519.sign(seed, b"\x72")
        self.assertTrue(ed25519.verify(public, b"\x72", signature))
        self.assertTrue(ed25519.verify_hex(public.hex(), b"\x72", signature.hex()))
        encoded = base64.b64encode(signature).decode("ascii")
        self.assertTrue(ed25519.verify_hex(public.hex(), b"\x72", encoded))
        self.assertFalse(ed25519.verify_hex(public.hex(), b"\x72", "not a signature"))
        self.assertIsNone(ed25519.public_from_hex("zz"))
        self.assertIsNone(ed25519.public_from_hex("00" * 31))


class SignedReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_a_signed_release_checks_the_manifest_before_the_exe(self):
        payload, routes, digest = signed_release()
        check = updates.parse_release(payload, "0.7.9")
        self.assertIsNotNone(check.manifest_asset)
        self.assertIsNotNone(check.signature_asset)
        opener = opener_for(routes)
        downloaded = updates.download_update(
            check, opener=opener, temp_dir=self.tmp.name, public_key=TEST_PUBLIC
        )
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(downloaded.sha256, digest)
        self.assertTrue(opener.calls[0].endswith("release-manifest.json"))
        self.assertTrue(opener.calls[1].endswith("release-manifest.json.sig"))
        self.assertTrue(opener.calls[2].endswith("VANTA.exe"))

    def test_a_bad_signature_stops_before_the_download(self):
        payload, routes, _digest = signed_release(tamper="signature")
        check = updates.parse_release(payload, "0.7.9")
        opener = opener_for(routes)
        with self.assertRaises(updates.SignatureError):
            updates.download_update(
                check, opener=opener, temp_dir=self.tmp.name, public_key=TEST_PUBLIC
            )
        self.assertFalse(any(url.endswith("VANTA.exe") for url in opener.calls))

    def test_a_changed_manifest_stops_before_the_download(self):
        payload, routes, _digest = signed_release(tamper="manifest")
        check = updates.parse_release(payload, "0.7.9")
        opener = opener_for(routes)
        with self.assertRaises(updates.SignatureError):
            updates.download_update(
                check, opener=opener, temp_dir=self.tmp.name, public_key=TEST_PUBLIC
            )
        self.assertFalse(any(url.endswith("VANTA.exe") for url in opener.calls))

    def test_a_manifest_for_another_version_is_refused(self):
        payload, routes, _digest = signed_release(manifest_version="0.8.1")
        check = updates.parse_release(payload, "0.7.9")
        opener = opener_for(routes)
        with self.assertRaises(updates.SignatureError):
            updates.download_update(
                check, opener=opener, temp_dir=self.tmp.name, public_key=TEST_PUBLIC
            )
        self.assertFalse(any(url.endswith("VANTA.exe") for url in opener.calls))

    def test_a_wrong_size_in_the_manifest_is_refused(self):
        payload, routes, _digest = signed_release(size_delta=1)
        check = updates.parse_release(payload, "0.7.9")
        opener = opener_for(routes)
        with self.assertRaises(updates.ChecksumError):
            updates.download_update(
                check, opener=opener, temp_dir=self.tmp.name, public_key=TEST_PUBLIC
            )

    def test_a_release_from_0_8_0_without_a_signature_is_refused(self):
        payload, routes, _digest = unsigned_release("0.8.0")
        check = updates.parse_release(payload, "0.7.9")
        self.assertIsNone(check.manifest_asset)
        opener = opener_for(routes)
        with self.assertRaises(updates.SignatureError):
            updates.download_update(
                check, opener=opener, temp_dir=self.tmp.name, public_key=TEST_PUBLIC
            )
        self.assertFalse(any(url.endswith("VANTA.exe") for url in opener.calls))

    def test_an_older_release_without_a_signature_still_uses_the_checksum(self):
        payload, routes, digest = unsigned_release("0.7.9")
        check = updates.parse_release(payload, "0.7.8")
        opener = opener_for(routes)
        downloaded = updates.download_update(
            check, opener=opener, temp_dir=self.tmp.name, public_key=TEST_PUBLIC
        )
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(downloaded.sha256, digest)

    def test_verify_manifest_needs_a_valid_pinned_key(self):
        payload, routes, _digest = signed_release()
        check = updates.parse_release(payload, "0.7.9")
        with self.assertRaises(updates.SignatureError):
            updates.verify_manifest(
                check, opener=opener_for(routes), public_key=""
            )

    def test_the_cache_keeps_the_manifest_and_signature_assets(self):
        payload, _routes, _digest = signed_release()
        check = updates.parse_release(payload, "0.7.9")
        self.assertTrue(updates.write_cached_check(check, data_dir=self.tmp.name))
        loaded = updates.read_cached_check("0.7.9", data_dir=self.tmp.name)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.manifest_asset, check.manifest_asset)
        self.assertEqual(loaded.signature_asset, check.signature_asset)


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def _read(path):
    with open(path, "rb") as handle:
        return handle.read()


class ApplyVerificationTest(unittest.TestCase):
    def test_apply_extracted_refuses_a_file_with_the_wrong_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "source")
            target = os.path.join(folder, "target")
            _write(os.path.join(source, "VANTA.exe"), b"MZnew")
            _write(os.path.join(target, "VANTA.exe"), b"MZold")
            with self.assertRaises(updates.ReleaseError):
                updates.apply_extracted(
                    source, target, expected={"VANTA.exe": "0" * 64}
                )
            self.assertEqual(_read(os.path.join(target, "VANTA.exe")), b"MZold")
            self.assertFalse(
                os.path.exists(os.path.join(target, "VANTA.exe.vanta-new"))
            )

    def test_a_corrupted_copy_rolls_back_the_old_exe(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "source")
            target = os.path.join(folder, "target")
            _write(os.path.join(source, "VANTA.exe"), b"MZnew")
            _write(os.path.join(source, "LICENSE"), b"mit")
            _write(os.path.join(target, "VANTA.exe"), b"MZold")
            real = updates.shutil.copy2

            def corrupt(source_path, target_path, *args, **kwargs):
                result = real(source_path, target_path, *args, **kwargs)
                if str(target_path).endswith(".vanta-new"):
                    with open(target_path, "wb") as handle:
                        handle.write(b"broken")
                return result

            with mock.patch("vanta.core.updates.shutil.copy2", side_effect=corrupt):
                with self.assertRaises(updates.UpdateError):
                    updates.apply_extracted(source, target)
            self.assertEqual(_read(os.path.join(target, "VANTA.exe")), b"MZold")
            self.assertFalse(os.path.exists(os.path.join(target, "LICENSE")))

    def test_swap_in_place_refuses_a_wrong_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            payload = os.path.join(folder, "payload")
            target = os.path.join(folder, "target")
            data = os.path.join(folder, "data")
            _write(os.path.join(payload, "VANTA.exe"), b"MZnew")
            _write(os.path.join(target, "VANTA.exe"), b"MZold")
            result = updates.swap_in_place(
                payload, target, data_dir=data, expected_sha256="0" * 64
            )
            self.assertFalse(result.ok)
            self.assertIn("SHA-256", result.error)
            self.assertEqual(_read(os.path.join(target, "VANTA.exe")), b"MZold")
            self.assertFalse(os.path.exists(os.path.join(target, "VANTA.exe.new")))

    def test_swap_in_place_marks_the_installed_version(self):
        with tempfile.TemporaryDirectory() as folder:
            payload = os.path.join(folder, "payload")
            target = os.path.join(folder, "target")
            data = os.path.join(folder, "data")
            new = b"MZnew"
            _write(os.path.join(payload, "VANTA.exe"), new)
            _write(os.path.join(target, "VANTA.exe"), b"MZold")
            digest = hashlib.sha256(new).hexdigest()
            result = updates.swap_in_place(
                payload,
                target,
                data_dir=data,
                expected_sha256=digest,
                version="0.8.0",
            )
            self.assertTrue(result.ok, result.error)
            self.assertEqual(updates.installed_version(data), "0.8.0")


def _pe(path, marker):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(b"MZ" + b"\0" * 2048 + marker.encode("ascii"))


def _marker(path):
    with open(path, "rb") as handle:
        return handle.read().rsplit(b"\0", 1)[-1].decode("ascii")


def _install(folder):
    target = os.path.join(folder, "install")
    _pe(os.path.join(target, "VANTA.exe"), "old")
    _pe(os.path.join(target, "VANTA-Launcher.exe"), "stable-launcher")
    return target


def _staged(folder, target):
    data = os.path.join(folder, "data")
    payload = os.path.join(folder, "payload")
    _pe(os.path.join(payload, "VANTA.exe"), "new")
    _pe(os.path.join(payload, "launcher", "VANTA-Launcher.exe"), "repair-launcher")
    with open(os.path.join(payload, "LICENSE"), "w", encoding="utf-8") as handle:
        handle.write("mit")
    check = updates.UpdateCheck(
        current="0.7.9",
        version="0.8.0",
        available=True,
        published="",
        changelog="",
        release_url="",
    )
    downloaded = updates.Downloaded(
        check=check, archive="", root=payload, sha256="x" * 64, temp_dir=folder
    )
    updates.stage_update(downloaded, data_dir=data, target=target)
    updates.mark_pending(approved=True, relaunch=True, data_dir=data)
    return data


class TrialRollbackTest(unittest.TestCase):
    def test_apply_after_exit_keeps_the_old_exe_for_the_trial(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            outcome = launcher.apply_after_exit(target, data_dir=data)
            self.assertTrue(outcome.applied, outcome.error)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "new")
            self.assertTrue(os.path.isfile(os.path.join(target, "VANTA.exe.old")))
            trial = updates.trial_update(data)
            self.assertIsNotNone(trial)
            self.assertEqual(trial["version"], "0.8.0")

    def test_a_clean_start_clears_the_trial_and_the_old_exe(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            self.assertTrue(launcher.apply_after_exit(target, data_dir=data).applied)
            with mock.patch.object(launcher, "launch", return_value=0):
                code = launcher.run(target, data_dir=data)
            self.assertEqual(code, 0)
            self.assertIsNone(updates.trial_update(data))
            self.assertFalse(os.path.exists(os.path.join(target, "VANTA.exe.old")))
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "new")

    def test_a_failed_first_start_rolls_back_to_the_old_exe(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            self.assertTrue(launcher.apply_after_exit(target, data_dir=data).applied)
            with mock.patch.object(launcher, "launch", side_effect=[1, 0]) as start:
                code = launcher.run(target, data_dir=data)
            self.assertEqual(code, 0)
            self.assertEqual(start.call_count, 2)
            self.assertEqual(_marker(os.path.join(target, "VANTA.exe")), "old")
            self.assertIsNone(updates.trial_update(data))
            self.assertFalse(os.path.exists(os.path.join(target, "VANTA.exe.old")))

    def test_repair_keeps_the_old_exe_while_a_trial_is_open(self):
        with tempfile.TemporaryDirectory() as folder:
            target = _install(folder)
            data = _staged(folder, target)
            self.assertTrue(launcher.apply_after_exit(target, data_dir=data).applied)
            result = updates.repair_install(target, data_dir=data)
            self.assertTrue(result.ok, result.error)
            self.assertIn("kept VANTA.exe.old for the trial start", result.action)
            self.assertTrue(os.path.isfile(os.path.join(target, "VANTA.exe.old")))


class SignReleaseScriptTest(unittest.TestCase):
    def _release_folder(self, folder):
        for name, data in (("VANTA.exe", b"MZ" + b"\x05" * 2048), ("LICENSE", b"mit")):
            _write(os.path.join(folder, name), data)
        lines = []
        for name in ("VANTA.exe", "LICENSE"):
            digest = hashlib.sha256(_read(os.path.join(folder, name))).hexdigest()
            lines.append("%s  %s" % (digest, name))
        sums = os.path.join(folder, "SHA256SUMS.txt")
        with open(sums, "w", encoding="ascii") as handle:
            handle.write("\n".join(lines) + "\n")
        return sums

    def test_manifest_and_verify_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            sums = self._release_folder(folder)
            key_file = os.path.join(folder, "key.txt")
            with open(key_file, "w", encoding="ascii") as handle:
                handle.write("VANTA_SIGNING_KEY=%s\n" % TEST_SEED.hex())
            self.assertEqual(
                sign_release.main(
                    [
                        "manifest",
                        "--folder",
                        folder,
                        "--version",
                        "0.8.0",
                        "--sums",
                        sums,
                        "--key-file",
                        key_file,
                    ]
                ),
                0,
            )
            manifest = os.path.join(folder, "release-manifest.json")
            signature = manifest + ".sig"
            self.assertTrue(os.path.isfile(manifest))
            self.assertTrue(os.path.isfile(signature))
            args = [
                "verify",
                "--manifest",
                manifest,
                "--sig",
                signature,
                "--public-key",
                TEST_PUBLIC,
                "--sums",
                sums,
                "--folder",
                folder,
            ]
            self.assertEqual(sign_release.main(args), 0)
            with open(manifest, "ab") as handle:
                handle.write(b" ")
            self.assertEqual(sign_release.main(args), 1)

    def test_keygen_prints_both_keys(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sign_release.main(["keygen"]), 0)
        text = out.getvalue()
        self.assertIn("VANTA_SIGNING_KEY=", text)
        self.assertIn("RELEASE_PUBLIC_KEY=", text)


if __name__ == "__main__":
    unittest.main()
