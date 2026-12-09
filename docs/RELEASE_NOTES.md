# VANTA 0.5.9

VANTA 0.5.9 fixes the calibration command's error path and keeps the 720p
calibration from the previous release. A missing menu layout now prints one
short line instead of a traceback.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.9-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- `vanta calibrate --menu-layout` reports a missing or invalid file with exit 1
  and a `calibrate:` line.
- A test covers the missing file before the layout is read.
- No strategy, detection threshold or input path changed.
