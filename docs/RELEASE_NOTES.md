# VANTA 0.5.26

VANTA 0.5.26 adds a win and loss record to the live sessions card on the History
page. The card counts only decided matches. A failed launch, a manual stop or an
open session is not a loss, and the rate stays hidden until one match is decided.
The numbers come from the same session rows the card already lists, so the record
cannot disagree with them.

The recorded session list, the lobby average, the lobby clock and the seven-day
chart keep their behavior.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.26-win64.zip`, `LICENSE` and `SHA256SUMS.txt`. Verify both
files against `SHA256SUMS.txt`. Windows SmartScreen may warn because no trusted
code-signing certificate is configured.

This release stays screen-only. It sends no input without `--live --arm`, and no
armed session has been run against Brawl Stars.
