# VANTA 0.5.20

VANTA 0.5.20 adds a live session history to the History page. Each finished
live session shows its time, result, average FPS and lobby wait. The card also
shows the average lobby wait for the sessions in this window.

The lobby clock uses the elapsed time from the start of the session, not the
number of polls. A slow poll cannot make the clock drift, and the first frame is
counted once. The 100 ms lobby probe stays in place.

The panel stays flat: solid colors, one hairline and no gradients or shadows.
The footer still reads `made by ezur`.

The sandbox still does not start the live route. The executable is an unsigned
Windows preview. GitHub Releases carries `VANTA.exe`, `VANTA-0.5.20-win64.zip`,
`SHA256SUMS.txt` and `LICENSE`.
