# VANTA 0.5.27

VANTA 0.5.27 fixes the published checksum list. `SHA256SUMS.txt` named
`VANTA-Launcher.exe` as a separate download, but the release page does not carry
that file. It now lists only `VANTA.exe`, the Windows ZIP and `LICENSE`. The
launcher still travels inside the ZIP with its own checksum file.

The History page keeps the live win and loss record from 0.5.26. The card counts
only decided matches. A failed launch, a manual stop or an open session is not a
loss, and the rate stays hidden until one match is decided.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.27-win64.zip`, `LICENSE` and `SHA256SUMS.txt`. Verify both
files against `SHA256SUMS.txt`. Windows SmartScreen may warn because no trusted
code-signing certificate is configured.

This release stays screen-only. It sends no input without `--live --arm`, and no
armed session has been run against Brawl Stars.
