# VANTA 0.5.17

VANTA 0.5.17 splits the desktop UI into small modules: app updates, navigation,
actions and lifecycle; session, live, queue and brawler cards; the field; the
controls; the charts; and the theme. The panel keeps the same pages, order and
cards. A new contract test builds the hidden panel and checks that shape.

The headless suite passes, and the windowed suite passes with the same coverage
gate. The app still shows the exact footer `made by ezur`. Staged updates and
the unsigned Windows preview are unchanged.

The sandbox still does not start the live route. The executable is an unsigned
Windows preview.

The release job now downloads `VANTA.exe`, the release ZIP and `SHA256SUMS.txt` after upload. It checks every binary against the built checksums and against the digest GitHub reports. A new test fails on any difference, including a changed ZIP. The executable is still unsigned; code signing is pending for Edward.

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.17-win64.zip`, `SHA256SUMS.txt`
and `LICENSE`.
