# VANTA 0.5.41

The History page now shows recent form: the last ten decided matches as a flat
strip, with wins, losses, win rate and the current streak. A draw, a failed run
or a match with no start time is not a cell. An empty history says so.

This version also reads the indexed History rows once for all the weekly cards
instead of rebuilding the row list for each card. The doctor and its saved-data
test are unchanged; the release still attaches files to a release that
ezurinho creates.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.41-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new card is tested on saved entries, not on a live match.
