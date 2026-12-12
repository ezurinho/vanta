# VANTA 0.5.28

VANTA 0.5.28 adds a brawler week card to History. It groups the decided
matches of the last seven days by brawler and shows wins, losses and win rate.
The card reads the brawler and result that the saved match logs already hold.
A missing brawler or a draw is not counted, and the card says when no decided
match exists in the window. The bars are flat and use the same colours as the
rest of the window.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.28-win64.zip`, `LICENSE` and `SHA256SUMS.txt`. Verify
both files against `SHA256SUMS.txt`. Windows SmartScreen may warn because no
trusted code-signing certificate is configured.

The live route is still unfinished. No armed session has run against Brawl
Stars, and the brawler card is tested on saved logs, not on a live match.
