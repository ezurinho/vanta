# VANTA 0.5.47

This patch keeps the window check in the public flag list. `--ui-smoke` opens
the real window, proves Tk mapped it and closes it. The README now names it
with the other window flags, so the release gate no longer fails on a hidden
flag. The 0.5.46 feature notes stay below.

History has a new `win rate trend` card. It draws the win rate of each of the
last 14 local days as one flat line. A day with no decided match is a gap,
not a zero-rate day, and the line breaks there. The dashed 50% rule is the
break-even line, not a grid. The last point carries its rate, and both ends
carry their date.

The header compares the last seven days with the seven before them. It shows
both rates and the change in percentage points, for example `this week 62% ·
prior 55% · +7 pts`. A window with no decided match says so instead of
showing 0%. The match count stays visible beside the rate, so a small sample
is not hidden.

The card has a `table` button. It opens every day with matches, wins and
rate as a text table. Tab reaches the button, Space or Return opens the table,
and Escape closes it. A quiet day is shown with `—`, never with a false 0%.

The Windows release now proves the window opens. `VANTA.exe --ui-smoke`
builds the same window a user gets, waits for Tk to map it, reads its real
size, closes it and returns a non-zero code when no window appears. The
release workflow runs this check on the built exe before it publishes the
asset. A failed startup writes `startup-error.log` and shows a native message
box with the last line and the log path, so a windowed build is not silent.

New tests cover the 14-day window, the two-week comparison, a quiet day, a
draw and a failed run, a month boundary, and a 20,000-row log read in one
pass. Card tests cover the compare sentence, the no-prior-sample sentence and
the empty window. A dispatch test proves `--ui-smoke` runs before the main
window.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.47-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new card is tested on saved entries, not on a live match.
