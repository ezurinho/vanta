# Research for round 0.8.0

Date: 2026-12-22. Scope: how a desktop updater should verify a download,
protect against rollback and fail closed. Sources read: The Update Framework
(TUF) specification and security pages, Electron's auto-update security
notes, the minio selfupdate docs, and two 2026 write-ups on auto-update
signing and rollback.

## What the sources agree on

| Rule | What it means for VANTA |
| --- | --- |
| Put the root of trust in the client | The app carries an Ed25519 public key. It does not trust a hash that comes from the same release page as the file. |
| Sign the metadata, not only the file | The signed manifest lists the version, tag, file name, size and SHA-256. A changed manifest, a manifest for another version or a replay of an old signed file cannot pass. |
| Verify before you download | Check the signature and the manifest first, then fetch the big file. A bad release costs no download. |
| Fail closed | No signature, a wrong key, a bad hash, a wrong size or a missing file stops the update and leaves the old version in place. |
| Keep the old version and roll back | The launcher keeps `VANTA.exe.old` and a trial marker. A quick non-zero exit on the first start puts the old exe back. |
| Verify the copy too | Hash every copied file before it replaces the old one. A bad copy rolls back the files already changed. |
| Rollback and freeze protection | The app compares versions against the installed version and the staged manifest. An older release is never offered or applied. |

## What we implemented

1. **Ed25519** (`vanta/core/ed25519.py`): pure Python RFC 8032 sign and
   verify, checked against the RFC test vectors. No new dependency.
2. **Signed manifest** (`vanta/core/updates.py`): `verify_manifest` checks
   `release-manifest.json` and `release-manifest.json.sig` with the pinned
   key, then returns the hash and size for the chosen asset. Releases from
   0.8.0 on without a valid signature raise `SignatureError`. Older releases
   keep the checksum path so an old install can still update.
3. **Verified copies and swap**: `apply_extracted` hashes each copy before
   replacing the old file; `swap_in_place` checks the staged SHA-256 and
   records the installed version.
4. **Trial start**: the launcher marks a trial after an update, clears it on
   a clean start (exit 0 or 20 seconds open), and restores the old exe when
   the new one exits non-zero at once.
5. **Release pipeline**: `scripts/sign_release.py` builds and signs the
   manifest; the Windows release workflow signs with the `VANTA_SIGNING_KEY`
   secret, uploads the manifest and signature, and verifies them after
   upload. A missing secret stops the release.
6. **Tests**: `tests/test_round200.py` (21 checks) covers the RFC vectors,
   the signed path, every failure mode, the cache, the verified copies, the
   swap hash and the trial rollback.

No runtime dependency was added, and no private key is in the tree.
