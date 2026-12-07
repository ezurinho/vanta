# VANTA 0.5.2

This release collects the work since 0.5.1: a per-user Windows installer, strict
playstyle documents, an honest GPU/provider bench, live ADB inventory for
emulator and phone profiles, and a real MuMu capture that exercises the capture
path. It also repairs the two window tests that reported X11 geometry from an
unrealised root, so the full suite is a useful gate again instead of a set of
environment-dependent failures.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.2-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- Setup and doctor resolve emulator and phone profiles from live ADB inventory.
  A shared port is named only when a running emulator owns it; a bare `5555` no
  longer becomes an idle BlueStacks profile. Wi-Fi phones stay generic.
- `docs/calibration/real/` stores a real 1920x1080 MuMu capture and the setup,
  doctor, shot and replay output from that run. It is the launcher, not a match.
- The detector bench reports the provider actually in use, keeps a fallback
  reason instead of hiding it, and can measure the Pyla model on DirectML.
- Playstyle documents are strict: duplicate ids, explicit nulls and impossible
  calendar dates are rejected, and an engine dodge setting is preserved when a
  profile is edited. The console editor edits the same documents.
- The Windows installer installs per user with a private Python runtime, so a
  double-click does not depend on a system Python.
- Window tests read the requested geometry on Windows and realise an invisible
  X11 root before reading it, then clear the font cache between roots. This is
  test infrastructure only; the app behaviour is unchanged by it.
- The full local suite is green: 1323 tests, 15 skipped; the Windows and Ubuntu
  release gate runs the headless suite, lint and the documentation checks.

## Upgrade and rollback

Replace the old `VANTA.exe` with the new one. Settings, playstyles and recorded
sessions live in `%LOCALAPPDATA%\Vanta`, not beside the executable, so they
survive the swap. To roll back, download `VANTA.exe` from the previous release
(`v0.5.1`) and replace the file again; do not move a published tag.

## What is not proven yet

No armed full-auto session has been run against Brawl Stars. The real MuMu
capture is the launcher, not a match: the HUD numbers still need a real match
frame, and the lobby, brawler-select, result and disconnect detectors are tested
on drawn frames. Read `docs/FULLAUTO.md` before arming.
