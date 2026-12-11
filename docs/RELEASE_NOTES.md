# VANTA 0.5.11

VANTA 0.5.11 refuses a frame when the game bar is covered by another window.
The guard measures the bar contrast and writes the reason to the log:
`frame refused: game bar is covered by another window: contrast 0.0, needs 12`.
A frame that is not 1080-class is refused too, with its own reason.

The sandbox still does not start the live route. The executable is an unsigned
Windows preview.

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.11-win64.zip`, `SHA256SUMS.txt`
and `LICENSE`.
