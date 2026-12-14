# VANTA 0.5.48

Home now opens with a `last 7 days` brief. It sits under the ready pill and
above the Start strip:

- Seven flat cells, one per local day. Green is a winning day, red is a
  losing day, and a day with no decided match is a quiet gap. A day with the
  same number of wins and losses is neutral.
- The same line gives the win rate, the record and the net trophies from the
  farm ledger. A missing ledger says nothing instead of zero.
- The line has three states: `reading this week…`, `No decided matches in
  the last 7 days.`, and `History is not readable.` with a `retry` action.
  The `history` button opens the page.
- The read runs off the Tk thread. A failed read never stops the window.

The 0.5.47 window check, the History cards and the 1120x700 floor stay as
they were. The new line adds 34 px to the Home hero and still fits at
1120x700 and 1280x720.

The brief reads saved logs only. It does not start a match or send input. No
live match has run on an emulator or a phone.

`VANTA.exe` is an unsigned Windows preview. Windows SmartScreen may warn.
