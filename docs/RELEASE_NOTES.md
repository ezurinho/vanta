# VANTA 0.5.38

The brawler week card now names the best brawler by win rate. It needs at least
three decided matches in the last seven days, so one lucky match cannot win.
The label shows the brawler and the whole win rate next to the subtext. The card
stays flat and keeps the `made by ezur` line.

The release workflow no longer creates a release. It runs only by hand and
attaches the files to a release that `ezurinho` already created. This keeps the
release author `ezurinho`.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.38-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new label is tested on saved entries, not on a live match.
