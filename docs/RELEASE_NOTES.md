# VANTA 0.5.36

VANTA 0.5.36 splits the History scan into smaller files. The folder listing,
the row builder and the cache each have one owner. Every source file stays
under 400 lines.

The History page adds a flat chart of average net trophies per match for each
weekday. It uses the last 28 days of the farm ledger. It divides the net
trophies of a weekday by its recorded matches, so a day with few matches does
not look better only because it has less play. A weekday with no readable
match stays empty. The chart shows whole trophies and the `made by ezur` line
stays in the page.

The History tests check the split imports, the today/week buckets, an empty
week and the release pages. The full suite also paints the cards with Tk.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.36-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Verify both files against `SHA256SUMS.txt`. Windows SmartScreen may warn
because no trusted code-signing certificate is configured.

The live route is still unfinished. No armed session has run against
Brawl Stars. The new line is tested on saved entries, not on a live match.
