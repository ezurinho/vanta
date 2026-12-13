# VANTA 0.5.43

The History page now has a trophy underwater card. It follows trophy drawdown
and draws one flat bar for each recorded day below the running peak. The header
states the underwater days, the longest run and the current run. The deepest
fall and the peak are labelled. A day at zero is a new peak. A missing day is a
gap, not a zero, and an empty ledger says so.

The card reads the same saved farm ledger as the drawdown card. It does not
scan the folder again. Unit tests cover the run and depth logic, the card text
and the real chart drawing.

Check my setup now has a plain headline: `Setup ready.` or `Action needed: N
checks.` It has a Copy report button, a `Report copied.` note and Escape to
close. The screen is still read-only. A unit test covers the headline.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.43-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new card is tested on saved entries, not on a live match.
