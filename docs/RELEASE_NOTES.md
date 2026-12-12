# VANTA 0.5.34

VANTA 0.5.34 splits the History code into small files. The file scan and its
cache, the weekly totals, the flat charts, the cards and the page now have one
owner each. The UI and the numbers do not change.

The History session chart also compares today with the week. It sums the
recorded seconds of the sessions that started today. It divides the last seven
days by the number of days that have a recorded session. The chart shows both
values in one flat line. An empty week says so instead of showing zero.

The History tests check the split imports, the today/week buckets, an empty
week and the release pages. The full suite also paints the cards with Tk.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.34-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Verify both files against `SHA256SUMS.txt`. Windows SmartScreen may warn
because no trusted code-signing certificate is configured.

The live route is still unfinished. No armed session has run against
Brawl Stars. The new line is tested on saved entries, not on a live match.
