# VANTA 0.5.42

The History page now shows trophy drawdown: a flat 28-day line of cumulative
net trophies, with the running peak, the largest fall and the current fall.
The peak starts at zero, so a ledger that only loses still shows its risk. A
missing day is a gap, not a zero, and an empty ledger says so.

The new card is built from the same saved farm ledger as the daily trophy card.
It has unit tests and a card render test. The doctor and its saved-data test are
unchanged; the release still attaches files to a release that ezurinho creates.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.42-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new card is tested on saved entries, not on a live match.
