# VANTA 0.5.31

VANTA 0.5.31 adds a time-of-day card to History. It groups the decided
matches of the last seven days into four six-hour bands and shows wins,
losses and win rate for each band. It reads the timestamp and result that
the saved match logs already hold, so it needs no new capture and no OCR.
A draw, a missing result or an unreadable timestamp is not counted. On a
quiet week the card says that no decided match exists. The bars are flat
and use the same colours as the rest of the window.

The History suite now runs on this Linux host without a system Tk install:
Tk 8.6 is used from local packages and an Xvfb display. The full suite is
green here. The release job still builds and checks the Windows executable.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.31-win64.zip`, `LICENSE` and `SHA256SUMS.txt`. Verify
both files against `SHA256SUMS.txt`. Windows SmartScreen may warn because no
trusted code-signing certificate is configured.

The live route is still unfinished. No armed session has run against Brawl
Stars, and the time card is tested on saved logs, not on a live match.
