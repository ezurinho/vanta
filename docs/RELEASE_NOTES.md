# VANTA 0.5.6

VANTA 0.5.6 unifies the installer status words with the rest of the suite and
checks the Python installer for Spanish copy as well as the PowerShell path.
The app itself is unchanged.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.6-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- Installer labels are `OK`, `MISSING`, `WARN` and `UNVERIFIED`, aligned.
- The English gate now covers `installer.py` and more Spanish words.
- No strategy, detection threshold or input path changed.
