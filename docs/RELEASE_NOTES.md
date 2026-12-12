# VANTA 0.5.32

VANTA 0.5.32 adds a trophy-by-day card to History. It shows the net
trophies of each of the last seven days from the farm ledger. The chart
has a zero line: a winning day rises, a losing day falls, and a day with
no recorded change stays flat. A match with no readable trophy change is
not counted as a zero. When the ledger has no readable change, the card
says so. The bars are flat and use the same colours as the rest of the
window.

The History suite now checks the seven days, the order, a missing value
and the empty state. The full suite runs on this Linux host with Tk 8.6
from local packages and an Xvfb display. The release job still builds
and checks the Windows executable.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.32-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Verify both files against `SHA256SUMS.txt`. Windows SmartScreen may warn
because no trusted code-signing certificate is configured.

The live route is still unfinished. No armed session has run against
Brawl Stars. The card is tested on a saved ledger, not on a live match.
