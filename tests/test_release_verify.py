"""The published release asset must match its checksum and API digest.

These checks use temporary files. They never download a release.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
import zipfile

from scripts.verify_release_assets import check, main, read_sums


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ReleaseAssetTest(unittest.TestCase):
    def make_release(self, folder: str, data: bytes = b"exe") -> tuple[str, str]:
        asset = os.path.join(folder, "VANTA.exe")
        with open(asset, "wb") as handle:
            handle.write(data)
        bundle = os.path.join(folder, "VANTA-0.5.15-win64.zip")
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.writestr("VANTA.exe", data)
        with open(bundle, "rb") as handle:
            zip_data = handle.read()
        sums = os.path.join(folder, "SHA256SUMS.txt")
        with open(sums, "w", encoding="utf-8") as handle:
            handle.write("%s  VANTA.exe\n" % digest(data))
            handle.write("%s  VANTA-0.5.15-win64.zip\n" % digest(zip_data))
        return asset, sums

    def test_a_matching_asset_passes(self):
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            self.assertEqual(check(folder, sums, "VANTA.exe",
                                   "sha256:" + digest(b"exe")), [])


    def test_a_changed_zip_names_the_expected_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            bundle = os.path.join(folder, "VANTA-0.5.15-win64.zip")
            with open(bundle, "ab") as handle:
                handle.write(b"changed")
            errors = check(folder, sums, "VANTA-0.5.15-win64.zip")
            self.assertTrue(errors)
            self.assertIn("does not match", errors[0])

    def test_the_cli_checks_the_exe_and_the_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            with open(os.path.join(folder, "VANTA.exe"), "rb") as handle:
                exe = digest(handle.read())
            with open(os.path.join(folder, "VANTA-0.5.15-win64.zip"), "rb") as handle:
                bundle = digest(handle.read())
            result = main([
                "--folder", folder, "--sums", sums,
                "--asset", "VANTA.exe", "--api-digest", "sha256:" + exe,
                "--asset", "VANTA-0.5.15-win64.zip",
                "--api-digest", "sha256:" + bundle,
            ])
            self.assertEqual(result, 0)

    def test_a_changed_asset_names_the_expected_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            asset, sums = self.make_release(folder)
            with open(asset, "wb") as handle:
                handle.write(b"changed")
            errors = check(folder, sums, "VANTA.exe")
            self.assertTrue(errors)
            self.assertIn("does not match", errors[0])
            self.assertIn(digest(b"exe"), errors[0])

    def test_an_api_digest_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            errors = check(folder, sums, "VANTA.exe", "sha256:" + digest(b"other"))
            self.assertTrue(errors)
            self.assertIn("GitHub digest", errors[0])

    def test_a_published_checksum_file_must_match_the_built_one(self):
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            published = os.path.join(folder, "published.txt")
            with open(published, "w", encoding="utf-8") as handle:
                handle.write("%s  VANTA.exe\n" % digest(b"other"))
            errors = check(folder, sums, "VANTA.exe", published_sums=published)
            self.assertTrue(errors)
            self.assertTrue(any("published SHA256SUMS" in error for error in errors))

    def test_a_missing_asset_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            sums = os.path.join(folder, "SHA256SUMS.txt")
            with open(sums, "w", encoding="utf-8") as handle:
                handle.write("%s  VANTA.exe\n" % digest(b"exe"))
            errors = check(folder, sums, "VANTA.exe")
            self.assertTrue(errors)
            self.assertIn("missing downloaded asset", errors[0])

    def test_the_cli_without_assets_checks_every_listed_file(self):
        # The documented command has no --asset. It used to verify VANTA.exe and
        # print success while the zip could be anything.
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            self.assertEqual(main(["--folder", folder, "--sums", sums]), 0)
            bundle = os.path.join(folder, "VANTA-0.5.15-win64.zip")
            with open(bundle, "ab") as handle:
                handle.write(b"changed")
            self.assertEqual(main(["--folder", folder, "--sums", sums]), 1)

    def test_an_extra_file_beside_the_manifest_is_refused(self):
        # `sha256sum --check` verifies the listed names only; a stray asset in
        # the folder would ship without a checksum while the gate said OK.
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            with open(os.path.join(folder, "STRAY.dll"), "wb") as handle:
                handle.write(b"unverified")
            self.assertEqual(main(["--folder", folder, "--sums", sums]), 1)

    def test_the_published_checksum_copy_is_not_an_extra_asset(self):
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            published = os.path.join(folder, "published.txt")
            with open(sums, encoding="utf-8") as source, open(published, "w", encoding="utf-8") as target:
                target.write(source.read())
            self.assertEqual(main([
                "--folder", folder, "--sums", sums,
                "--published-sums", published,
            ]), 0)

    def test_a_duplicate_checksum_line_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            sums = os.path.join(folder, "SHA256SUMS.txt")
            with open(sums, "w", encoding="utf-8") as handle:
                handle.write("%s  VANTA.exe\n" % digest(b"exe"))
                handle.write("%s  VANTA.exe\n" % digest(b"other"))
            with self.assertRaises(ValueError) as raised:
                read_sums(sums)
            self.assertIn("more than once", str(raised.exception))

    def test_a_bad_checksum_line_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            sums = os.path.join(folder, "SHA256SUMS.txt")
            with open(sums, "w", encoding="utf-8") as handle:
                handle.write("not a checksum\n")
            with self.assertRaises(ValueError):
                read_sums(sums)


if __name__ == "__main__":
    unittest.main()
