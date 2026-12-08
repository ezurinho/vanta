# VANTA 0.5.8

VANTA 0.5.8 polls the idle session lane at 5 Hz instead of 20 Hz and keeps the
faster lane while a runner is alive. The app looks and plays the same; it just
stops waking the UI twenty times a second when nothing is running.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.8-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- The session queue polls every 200 ms while idle and every 50 ms while a
  runner is alive, instead of every 50 ms in both cases.
- A new test pins both cadences.
- No strategy, detection threshold or input path changed.
