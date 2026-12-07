# VANTA 0.5.1

This patch fixes the window at the 1120×700 minimum the app declares, on
Windows as well as on Linux. A 150% or 200% display scale no longer clips a
page, and the Home greeting stays on one line when the compact layout is in
use. The full Windows suite is a blocking CI gate again, so the layout
contracts run instead of being skipped.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.1-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- All eleven pages fit the declared minimum window at 150% and 200%; captions,
  the profile legend and the compact Home hero no longer overlap or clip.
- History no longer keeps a deleted session in its header when Windows leaves
  the logs folder timestamp unchanged. It compares the folder's names with its
  index before trusting the fast path.
- The full Windows test suite (1178 tests) and the documentation counts are
  part of the release gate again, next to the headless suite on both platforms.
- Playstyle aliases, settings migration and the full-auto cycle from 0.5.0 are
  unchanged.

## Upgrade and rollback

Replace the old `VANTA.exe` with the new one. Settings, playstyles and recorded
sessions live in `%LOCALAPPDATA%\Vanta`, not beside the executable, so they
survive the swap. To roll back, download `VANTA.exe` from the previous release
(`v0.5.0`) and replace the file again; do not move a published tag.

## What is not proven yet

No armed full-auto session has been run against Brawl Stars. The lobby,
brawler-select, result and disconnect menu detectors are tested on drawn
frames, not on real captures. Read `docs/FULLAUTO.md` before arming.
