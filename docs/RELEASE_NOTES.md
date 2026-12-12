# VANTA 0.5.37

The weekday card now names the best weekday. It picks the day with the highest
average net trophies per match in the last 28 days. A day with no match is not
counted. The label shows the day and the whole net value next to the subtext.
The card stays flat and keeps the `made by ezur` line.

The release workflow no longer creates a release. It runs only by hand and
attaches the files to a release that `ezurinho` already created. This keeps the
release author `ezurinho`.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.37-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new label is tested on saved entries, not on a live match.
