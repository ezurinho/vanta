# VANTA 0.5.50

The daily goal now shows the run behind it:

- A new `2d at goal` word sits next to `3 / 10`. It counts the recent saved
  days that met the same goal, ending today. A gap or a day under the target
  stops the run, and an off goal has no streak.
- The count uses the seven days the Home already reads for the week brief.
  It adds no scan and no network call.
- Under 420 px the streak gives way with the note and the bar; the number
  and the goal button stay.
- **Check my setup** has a sixth read-only row, `Goal streak`. It names the
  run, `goal off` or `not read yet`, and it never prints a false zero.
- The setup headline now counts its own rows, so a later row cannot make
  "five checks" wrong.

No live match has run on an emulator or a phone. The card reads saved logs
only. The app does not start a match, send input or change a file.
