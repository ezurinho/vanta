# VANTA 0.5.4

VANTA 0.5.4 ships the English-only copy gate and the whole-number display pass
from the ten-repository consistency sweep. Localization resources are unchanged.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.4-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- Primary user-facing copy is checked for English in CI.
- Displayed statistics use whole integers.
- No strategy, detection threshold or input path changed.
