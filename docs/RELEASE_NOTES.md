# VANTA 0.4.1

The Windows binary is published again from the current source. This build
includes the adb size and timeout fixes that landed after 0.4.0.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.4.1-windows-x64.zip` and
`SHA256SUMS.txt`. It is a one-file PyInstaller build for Windows 10/11 x64 and
needs no Python. It is unsigned, so Windows SmartScreen may warn; verify every
download against `SHA256SUMS.txt`.

## What it is

The app opens on Home and plays a synthetic sandbox match. It does not open
Brawl Stars or send armed input to the game; the live limits are documented in
`docs/LIVE.md`.
