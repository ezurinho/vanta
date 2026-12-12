# VANTA 0.5.29

VANTA 0.5.29 adds a brawler week card to History. It groups the decided
matches of the last seven days by brawler and shows wins, losses and win rate.
The card reads the brawler and result that the saved match logs already hold.
A missing brawler or a draw is not counted, and the card says when no decided
match exists in the window. The bars are flat and use the same colours as the
rest of the window.

The source fallback test no longer uses a 30 ms sleep against a 20 ms limit.
Windows timer granularity made that race fail at random. The test now moves the
recorded age directly, so it checks the fallback rule without a timing gamble.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.29-win64.zip`, `LICENSE` and `SHA256SUMS.txt`. Verify
both files against `SHA256SUMS.txt`. Windows SmartScreen may warn because no
trusted code-signing certificate is configured.

The live route is still unfinished. No armed session has run against Brawl
Stars, and the brawler card is tested on saved logs, not on a live match.
