# VANTA 0.5.39

The History page now shows win rate by weekday for the last seven days. It names
the best day and keeps every weekday visible. A draw is not a match. An empty
week says so instead of drawing zeroes.

The Updates page has a Check my setup button. One read-only screen shows the
installed version, the latest release, the game link, the missing data and the
last error. It reads saved state only and changes nothing.

The release workflow does not create a release. It attaches files to a release
that `ezurinho` already created.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.39-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new card and doctor are tested on saved entries, not on a live match.
