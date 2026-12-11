"""The published release asset must match its checksum and API digest.

These checks use temporary files. They never download a release.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import unittest

from scripts.verify_release_assets import check, read_sums


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ReleaseAssetTest(unittest.TestCase):
    def make_release(self, folder: str, data: bytes = b"exe") -> tuple[str, str]:
        asset = os.path.join(folder, "VANTA.exe")
        with open(asset, "wb") as handle:
            handle.write(data)
        sums = os.path.join(folder, "SHA256SUMS.txt")
        with open(sums, "w", encoding="utf-8") as handle:
            handle.write("%s  VANTA.exe\n" % digest(data))
        return asset, sums

    def test_a_matching_asset_passes(self):
        with tempfile.TemporaryDirectory() as folder:
            _asset, sums = self.make_release(folder)
            self.assertEqual(check(folder, sums, "VANTA.exe",
                                   "sha256:" + digest(b"exe")), [])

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

    def test_a_bad_checksum_line_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            sums = os.path.join(folder, "SHA256SUMS.txt")
            with open(sums, "w", encoding="utf-8") as handle:
                handle.write("not a checksum\n")
            with self.assertRaises(ValueError):
                read_sums(sums)


if __name__ == "__main__":
    unittest.main()
