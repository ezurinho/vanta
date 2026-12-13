# VANTA 0.5.45

The History page now has a `win rate by mode` card. It groups the decided
matches of the last seven days by mode and draws one flat bar for each mode.
The bars start at zero and share one scale. The mode played most comes first.
The right side of each bar shows the rate and the number of decided matches.
The header names the best mode once it has three decided matches, for example
`best Brawl Ball 67% · 12 decided`. A draw, a failed run, a missing mode and a
match older than seven days are not counted.

The card has a `table` button. It opens a text table with the same rows: mode,
matches, wins and rate. Tab reaches the button, Space or Return opens the
table, and Escape closes it. The button says `hide` while the table is open.
This is the chart's text alternative, not a separate report.

The History card stack now scrolls. The page asked for 2,546 px of cards in a
692 px list, so the lower cards were unreachable. The header and the totals
stay in place; the wheel, the scroll rail, the arrow keys, Page Up/Down, Home
and End move the card stack. The rail hides when the stack fits.

The empty mode week says its message once: the card header states it and the
canvas draws no second copy.

All History charts now queue a resize redraw. Twenty `<Configure>` events in
one burst draw the canvas once, for the final size, instead of twenty times.
The chart still draws immediately when new data arrives. The queue cancels its
idle callback when the chart is destroyed. A unit test drives twenty requests
through a fake widget and asserts one draw.

New tests cover the mode summary: grouping by mode, case-insensitive merge,
the seven-day window, the draw and failed exclusions, the limit and the empty
week. Card tests cover the best-mode line and the counted line. Windowed tests
draw the chart, open the table and scroll the card stack at the 1120x700
minimum.

The executable is an unsigned Windows preview. GitHub Releases carries
`VANTA.exe`, `VANTA-0.5.45-win64.zip`, `LICENSE` and `SHA256SUMS.txt`.
Windows SmartScreen may warn because no trusted code-signing certificate is
configured.

The live route is still unfinished. No armed session has run against Brawl
Stars. The new card is tested on saved entries, not on a live match.
