# VANTA 0.5.33

VANTA 0.5.33 adds a trophy heatmap to History. It shows the last seven
days by local hour. A cell is the net trophy change of the matches that
started in that hour. A bright cell is a gain, a dark red cell is a loss, and
a flat cell has no readable match. The row total is the net change of
the day. The card reads the same farm ledger as the trophy-by-day chart.
A match without a readable start time or trophy delta is not counted as
zero. The card says so when the ledger has no readable change. The cells
are flat and use the same colours as the rest of the window.

The History suite checks the hour buckets, negative changes, a missing
delta, a bad date and the empty state. A windowed check paints the 7 by
24 grid and checks the positive, negative and empty cell colours. The
full suite runs on this Linux host with Tk 8.6 from local packages.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.33-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Verify both files against `SHA256SUMS.txt`. Windows SmartScreen may warn
because no trusted code-signing certificate is configured.

The live route is still unfinished. No armed session has run against
Brawl Stars. The card is tested on a saved ledger, not on a live match.
