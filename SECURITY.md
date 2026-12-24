# Security policy

## Supported versions

Only the latest release, currently `v0.9.15`, gets fixes. Older releases are
snapshots with no support.

## Reporting a vulnerability

Use the **Report a vulnerability** button under the repository's Security tab.
That opens a private advisory; do not file a public issue for a security
problem.

Include the version from `VANTA.exe --version`, the Windows version, the steps
that reproduce the problem and the expected result. Remove match logs and
account data.

The app reads the screen and, when the live route is started, sends input to the
emulator or phone you name. It has no network listener and no remote input. A
report that shows it reaching a device or file it was not asked to touch is the
most useful kind.

This project has no bug bounty.

## Signed updates

Every release from 0.8.0 on carries `release-manifest.json` and
`release-manifest.json.sig`. The app checks the Ed25519 signature with the
public key built into `vanta/core/updates.py` before it downloads the update.
A release with no valid signature is refused. The private key is kept in the
repository's `VANTA_SIGNING_KEY` secret and is never in the tree.
