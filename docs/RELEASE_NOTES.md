# VANTA 0.5.0

This release adds the full-auto cycle around the live route. An armed
`--live` run can now move from the lobby to brawler selection, a match, the
result and the next queue without a person pressing menu buttons.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.0-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What is in this build

- The full-auto state machine, bounded menu actions, recovery limits and local
  rotating log are enabled by `--live --arm`.
- `--shadow --full-auto` rehearses the same cycle without sending input.
- The live route still reads only the screen and sends touches through ADB. It
  does not read memory, patch the client or touch game files.
- The app still opens on its sandbox Home screen. The live route is a separate
  command, documented in `docs/LIVE.md`.

## What is not proven yet

The lobby, brawler-select, result and disconnect menu detectors are tested on
drawn frames, not on real captures. The menu points in `--menu-layout` are
starting values, not measured coordinates. No armed full-auto session has been
run against Brawl Stars. Start with `--shadow --full-auto` and check each
screen with `--shot` before using `--live --arm`.

See `docs/FULLAUTO.md` for the states, timeouts, recovery limits and the
calibration procedure.
