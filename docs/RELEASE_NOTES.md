# VANTA 0.5.3

VANTA 0.5.3 ships the work that landed after 0.5.2: combat readings now wait for
a real match, the scene detector no longer calls a store panel a brawler-select
screen, and emulator inventory resolves devices deterministically even when a
boot id cannot be read.

## Download

GitHub Releases carries `VANTA.exe`, `VANTA-0.5.3-win64.zip` and
`SHA256SUMS.txt`. The executable is a one-file PyInstaller build for Windows
10/11 x64 and needs no Python. It is unsigned, so Windows SmartScreen may warn;
check every download against the checksums printed in the release body.

## What changed

- Every combat read is gated on the match stage. Health, ammo, super and clock
  return no reading outside a match, with the reason attached, instead of a
  plausible-looking number read from a menu. The scene detector also refuses to
  read a map without a player bar, so the launcher cannot invent walls.
- The screen classifier now distinguishes an unknown screen with evidence from
  an unknown screen with none. A real MuMu store panel is no longer classified
  as brawler select, the result panel must have texture, and a bottom action
  must be one wide button rather than a row of icons. An unknown screen gets no
  tap.
- Emulator inventory is sorted after the one-device-per-port pass, so a failed
  boot-id read cannot fall back to `adb`'s arbitrary order. The light inventory
  order and its zero boot-id reads are covered by tests.
- The real-frame calibration notes now quote the committed capture log and its
  measured spread instead of a different shot, including the launcher false
  positive the gate is meant to reject.
- Window tests read requested geometry on Windows and realise an invisible X11
  root on X11, then clear the font cache between roots. This is test
  infrastructure only; app behaviour is unchanged.

## Upgrade and rollback

Replace the old `VANTA.exe` with the new one. Settings, playstyles and recorded
sessions live in `%LOCALAPPDATA%\Vanta`, not beside the executable, so they
survive the swap. To roll back, download `VANTA.exe` from the previous release
(`v0.5.2`) and replace the file again; do not move a published tag.

## What is not proven yet

No armed full-auto session has been run against Brawl Stars. The real MuMu
capture is the launcher, not a match: the HUD numbers still need a real match
frame, and the lobby, brawler-select, result and disconnect detectors are tested
on drawn frames. Read `docs/FULLAUTO.md` before arming.
