#!/usr/bin/env python3
"""Check a downloaded release asset against its SHA256 sums.

The release job uses this after it uploads the files. It downloads ``VANTA.exe``
and ``SHA256SUMS.txt`` back from GitHub, then compares:

* the bytes of the downloaded exe with ``dist/SHA256SUMS.txt``;
* the two checksum files;
* the digest GitHub reports for the uploaded asset.

Run it by hand:

    python scripts/verify_release_assets.py --folder dist --sums dist/SHA256SUMS.txt
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys

LINE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_sums(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            text = line.strip()
            if not text:
                continue
            match = LINE.match(text)
            if not match:
                raise ValueError("%s:%d is not a SHA-256 line" % (path, number))
            values[match.group(2)] = match.group(1).lower()
    return values


def api_value(value: str | None) -> str:
    text = (value or "").strip().lower()
    return text.removeprefix("sha256:")


def check(folder: str, sums: str, asset: str,
          api_digest: str | None = None,
          published_sums: str | None = None) -> list[str]:
    errors: list[str] = []
    path = os.path.join(folder, asset)
    if not os.path.isfile(path):
        return ["missing downloaded asset: %s" % path]
    try:
        expected = read_sums(sums).get(asset)
        published = read_sums(published_sums) if published_sums else None
    except (OSError, ValueError) as error:
        return [str(error)]
    if not expected:
        errors.append("%s does not list %s" % (sums, asset))
    actual = sha256_file(path)
    if expected and actual != expected:
        errors.append("%s hash %s does not match %s" % (asset, actual, expected))
    if published is not None:
        if published.get(asset) != actual:
            errors.append("published SHA256SUMS.txt does not match %s" % asset)
        if published != read_sums(sums):
            errors.append("published SHA256SUMS.txt differs from the built file")
    reported = api_value(api_digest)
    if api_digest:
        if not re.fullmatch(r"[0-9a-f]{64}", reported):
            errors.append("GitHub returned no valid digest: %r" % api_digest)
        elif reported != actual:
            errors.append("GitHub digest %s does not match %s" % (reported, actual))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True,
                        help="folder that holds the downloaded asset")
    parser.add_argument("--sums", required=True,
                        help="built SHA256SUMS.txt")
    parser.add_argument("--asset", default="VANTA.exe")
    parser.add_argument("--published-sums", default=None,
                        help="SHA256SUMS.txt downloaded with the asset")
    parser.add_argument("--api-digest", default=None,
                        help="digest GitHub reports for the asset")
    args = parser.parse_args(argv)
    errors = check(args.folder, args.sums, args.asset, args.api_digest,
                   args.published_sums)
    if errors:
        for error in errors:
            print("FAIL: %s" % error)
        return 1
    print("release asset hash matches: %s" % args.asset)
    return 0


if __name__ == "__main__":
    sys.exit(main())
