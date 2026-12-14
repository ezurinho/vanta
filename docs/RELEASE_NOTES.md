# VANTA 0.5.49

Home's session card now has an optional daily match goal:

- A new flat line under the mode and Start row shows `daily goal`, the big
  `3 / 10`, the remaining count, a determinate 4 px bar and a `goal 10`
  button. The button cycles off, 5, 10, 20 and 50 matches.
- The value is saved in `settings.json` as `match_goal`. It survives a
  restart and needs no new file or network call.
- The line has named states: `reading history…`, `history is not readable`,
  `goal off`, `no matches today`, `7 to go` and `goal reached`. A missing
  read is a dash, not a false zero. When the goal is off, the line still
  shows today's decided matches.
- The bar is support only; the words carry the state and the button is a
  normal focusable control. Under 420 px the bar and note give way first;
  the number and button stay.

The goal reads the same saved history as the Home week brief. It does not
start a match or send input. No live match has run on an emulator or a phone.

The 0.5.48 window check, the History cards and the 1120x700 floor stay as
they were. `VANTA.exe` is an unsigned Windows preview. Windows SmartScreen
may warn.
