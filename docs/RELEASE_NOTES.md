# VANTA 0.5.14

VANTA 0.5.13 carries the exact footer `made by ezur` in the About card. The headless gate now passes on a clean machine: capture-only checks skip when the optional frame is absent. Staged
updates are now the default: the app downloads the next release, checks its
SHA-256, applies it after the window closes and starts the new version. The
window still refuses to replace a running session. The README documents
`--touch-limit`, and the quality page states the measured 83% line coverage.

The sandbox still does not start the live route. The executable is an unsigned
Windows preview.

The release job now downloads `VANTA.exe` and `SHA256SUMS.txt` after upload. It checks the bytes against the built checksums and against the digest GitHub reports. A new test fails on any difference. The executable is still unsigned; code signing is pending for Edward.

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.14-win64.zip`, `SHA256SUMS.txt`
and `LICENSE`.
