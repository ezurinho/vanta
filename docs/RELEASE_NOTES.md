# VANTA 0.5.5

VANTA 0.5.5 ships the English-only copy gate and the whole-number display pass
from the ten-repository consistency sweep. The installer, its error hints and
the dry-run plan now speak English like the app.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.5-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- The installer report, checks, hints and dry-run plan are English.
- Primary user-facing copy is checked for English in CI.
- Displayed statistics use whole integers.
- No strategy, detection threshold or input path changed.
