#!/usr/bin/env python3
"""Sign and check the VANTA release manifest.

The manifest lists the version and every release file with its SHA-256 and
size. It is signed with Ed25519. The app carries the public key and refuses
any release from 0.8.0 on without a valid signature.

Commands:

    python scripts/sign_release.py keygen
    python scripts/sign_release.py manifest --folder dist --version 0.8.0
    python scripts/sign_release.py verify --manifest dist/release-manifest.json \\
        --sig dist/release-manifest.json.sig --sums dist/SHA256SUMS.txt --folder dist

The private key comes from the VANTA_SIGNING_KEY environment variable (64
hex characters) or from --key-file. It is never written to the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core import ed25519  # noqa: E402
from vanta.core.updates import (  # noqa: E402
    MANIFEST_NAME,
    MANIFEST_SCHEMA,
    RELEASE_PUBLIC_KEY,
    parse_version,
)

SUM_LINE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")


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
            match = SUM_LINE.match(text)
            if not match:
                raise ValueError("%s:%d is not a SHA-256 line" % (path, number))
            name = match.group(2)
            if name in values:
                raise ValueError("%s:%d lists %s more than once" % (path, number, name))
            values[name] = match.group(1).lower()
    return values


def _seed_from_text(text: str) -> bytes:
    raw = str(text or "").strip()
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("VANTA_SIGNING_KEY="):
            raw = line.split("=", 1)[1].strip()
            break
    try:
        seed = bytes.fromhex(raw)
    except ValueError as exc:
        raise ValueError("the signing key is not 64 hex characters") from exc
    if len(seed) != 32:
        raise ValueError("the signing key is not 64 hex characters")
    return seed


def load_seed(key_file: str | None = None) -> bytes:
    if key_file:
        with open(key_file, encoding="ascii") as handle:
            return _seed_from_text(handle.read())
    value = os.environ.get("VANTA_SIGNING_KEY", "")
    if not value.strip():
        raise ValueError("VANTA_SIGNING_KEY is not set and no --key-file was given")
    return _seed_from_text(value)


def build_manifest(folder: str, version: str, sums_path: str | None = None) -> bytes:
    if parse_version(version) is None:
        raise ValueError("not a semver version: %r" % (version,))
    if sums_path is None:
        candidate = os.path.join(folder, "SHA256SUMS.txt")
        sums_path = candidate if os.path.isfile(candidate) else None
    if sums_path:
        names = sorted(read_sums(sums_path))
        expected = read_sums(sums_path)
    else:
        names = sorted(
            name
            for name in (
                "VANTA.exe",
                "VANTA-Setup-%s.exe" % version,
                "LICENSE",
                "SHA256SUMS.txt",
            )
            if os.path.isfile(os.path.join(folder, name))
        )
        expected = {}
    if not names:
        raise ValueError("no release files were found in %s" % folder)
    assets = []
    for name in names:
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            raise ValueError("missing release file: %s" % path)
        digest = sha256_file(path)
        if expected and expected.get(name) != digest:
            raise ValueError("%s does not match %s" % (name, sums_path))
        assets.append({"name": name, "sha256": digest, "size": os.path.getsize(path)})
    payload = {
        "schema": MANIFEST_SCHEMA,
        "version": version,
        "tag": "v" + version,
        "assets": assets,
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return (text + "\n").encode("utf-8")


def check_manifest(
    manifest_bytes: bytes,
    signature_text: str,
    public_key: str,
    *,
    sums_path: str | None = None,
    folder: str | None = None,
) -> list[str]:
    errors: list[str] = []
    key = ed25519.public_from_hex(public_key)
    if key is None:
        return ["the public key is not 32 hex bytes"]
    signature = ed25519.signature_from_text(signature_text)
    if signature is None:
        return ["the signature is not valid hex or base64"]
    if not ed25519.verify(key, manifest_bytes, signature):
        return ["the manifest signature is not valid"]
    try:
        payload = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ["the manifest is not valid JSON"]
    if not isinstance(payload, dict) or payload.get("schema") != MANIFEST_SCHEMA:
        return ["the manifest has an unknown schema"]
    version = payload.get("version")
    parsed = parse_version(version)
    if parsed is None:
        return ["the manifest has no semver version"]
    tag = payload.get("tag")
    if tag is not None:
        parsed_tag = parse_version(tag)
        if parsed_tag is None or parsed_tag != parsed:
            errors.append("the manifest tag does not match its version")
    entries = payload.get("assets")
    if not isinstance(entries, list) or not entries:
        return errors + ["the manifest has no asset list"]
    listed: dict[str, tuple[str, int]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("an asset entry is not an object")
            continue
        name = entry.get("name")
        digest = str(entry.get("sha256") or "").lower()
        if not isinstance(name, str) or not name or not re.fullmatch(r"[0-9a-f]{64}", digest):
            errors.append("an asset entry has no valid name or SHA-256")
            continue
        try:
            size = int(entry.get("size"))
        except (TypeError, ValueError):
            errors.append("%s has no valid size" % name)
            continue
        if size < 0:
            errors.append("%s has a negative size" % name)
            continue
        if name in listed:
            errors.append("%s is listed more than once" % name)
            continue
        listed[name] = (digest, size)
    if sums_path:
        try:
            sums = read_sums(sums_path)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
        else:
            if set(sums) != set(listed):
                errors.append("the manifest and SHA256SUMS.txt list different files")
            for name, digest in sums.items():
                if name in listed and listed[name][0] != digest:
                    errors.append("%s does not match SHA256SUMS.txt" % name)
    if folder:
        for name, (digest, size) in listed.items():
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                errors.append("missing release file: %s" % path)
                continue
            if os.path.getsize(path) != size:
                errors.append("%s size does not match the manifest" % name)
            if sha256_file(path) != digest:
                errors.append("%s hash does not match the manifest" % name)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("keygen", help="print a new signing key and its public key")

    manifest = sub.add_parser("manifest", help="write and sign release-manifest.json")
    manifest.add_argument("--folder", required=True)
    manifest.add_argument("--version", required=True)
    manifest.add_argument("--sums", default=None)
    manifest.add_argument("--key-file", default=None)
    manifest.add_argument("--out", default=None)

    verify = sub.add_parser("verify", help="check a signed release manifest")
    verify.add_argument("--manifest", required=True)
    verify.add_argument("--sig", required=True)
    verify.add_argument("--public-key", default=RELEASE_PUBLIC_KEY)
    verify.add_argument("--sums", default=None)
    verify.add_argument("--folder", default=None)

    args = parser.parse_args(argv)
    if args.command == "keygen":
        seed = os.urandom(32)
        print("VANTA_SIGNING_KEY=%s" % seed.hex())
        print("RELEASE_PUBLIC_KEY=%s" % ed25519.public_key(seed).hex())
        return 0
    if args.command == "manifest":
        try:
            seed = load_seed(args.key_file)
            data = build_manifest(args.folder, args.version, args.sums)
        except (OSError, ValueError) as exc:
            print("FAIL: %s" % exc, file=sys.stderr)
            return 1
        out = args.out or os.path.join(args.folder, MANIFEST_NAME)
        sig_path = out + ".sig"
        signature = ed25519.sign(seed, data)
        with open(out, "wb") as handle:
            handle.write(data)
        with open(sig_path, "w", encoding="ascii") as handle:
            handle.write(signature.hex() + "\n")
        print("signed %s (%d bytes) -> %s" % (out, len(data), sig_path))
        return 0
    if args.command == "verify":
        try:
            with open(args.manifest, "rb") as handle:
                manifest_bytes = handle.read()
            with open(args.sig, encoding="ascii") as handle:
                signature_text = handle.read()
        except OSError as exc:
            print("FAIL: %s" % exc, file=sys.stderr)
            return 1
        errors = check_manifest(
            manifest_bytes,
            signature_text,
            args.public_key,
            sums_path=args.sums,
            folder=args.folder,
        )
        if errors:
            for error in errors:
                print("FAIL: %s" % error, file=sys.stderr)
            return 1
        print("OK: the release manifest is signed and matches the files")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
