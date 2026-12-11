# VANTA 0.5.19

VANTA 0.5.19 adds a live lobby clock. While the child waits for its first
match frame, the session panel shows `lobby Ns` and polls the log every 100 ms
instead of 200 ms. The match readings appear as soon as the first real frame
arrives.

The panel stays flat: solid colors, one hairline and no gradients or shadows.
The footer still reads `made by ezur`.

The sandbox still does not start the live route. The executable is an unsigned
Windows preview.

The release job now downloads `VANTA.exe`, the release ZIP and `SHA256SUMS.txt` after upload. It checks every binary against the built checksums and against the digest GitHub reports. A new test fails on any difference, including a changed ZIP. The executable is still unsigned; code signing is pending for Edward.

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.19-win64.zip`, `SHA256SUMS.txt`
and `LICENSE`.
