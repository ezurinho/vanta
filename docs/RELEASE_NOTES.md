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

# VANTA 0.4.0

The engine and the window are separate packages now. Nothing changes for a
player: `python -m vanta.gui`, `python -m vanta.live` and `python -m vanta`
keep their commands. This tag is source-only; 0.3.7 is still the latest
Windows binary.

## Layout

- `vanta/core/` holds the engine: the world, the loop, the screen reader, the
  session worker and the data files. It imports no Tk.
- `vanta/ui/` holds the window: the app, the theme, the widgets and the twelve
  pages under `vanta/ui/pages/`.
- 71 files moved; every import, mock target and test was updated. The live
  command stays at `vanta/live.py` as a one-line entry.

## Debug

- A folder that cannot be read says so in its row and under the Files card,
  with the failure class, instead of showing a dash.

## Home

- The gaps follow the app's 4/8 rhythm, and the two hints use one separator
  instead of double spaces.

## Screenshots

- The three README screens come from this build, captured at 1320x860 on a
  private Windows desktop that is never displayed.

## Repository

- The history no longer carries the vendored `.codex` skills, the one-off
  `.qc` dumps or the old PNG screens. `.git` is about 14 MB instead of 50 MB,
  and a fresh clone is about 27 MB. The rewrite left the starting tree
  unchanged. Commits and tags before this one have new hashes; the tagged
  trees lose only the old PNG screens, not source. About 1.2 MB of older
  image blobs stay so earlier commits still check out with their screens and
  calibration frame.

## Limits

The live route has not been run armed against the game. The README lists what
is untested, including other emulators and display scales above 150%.

## Checks

The full suite (972 tests, 1 skip) and ruff pass. The published 0.3.7 release
stays the last tagged build with a Windows binary.
