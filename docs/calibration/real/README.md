# Real-frame calibration: MuMu Player 12

One frame captured from a real MuMu instance, used to check the capture,
detector, scene reader and replay path against real pixels instead of a
synthetic image.

- File: `mumu-home-1920x1080.webp` (full resolution, quality 80, ~100 KB).
- Source: MuMu Player 12 (build 6.8.15.0, Android 15), instance `0`,
  `127.0.0.1:16384`, captured with `adb exec-out screencap -p`.
- Device geometry: physical `1080x1920`, density 240, Android rotation 1,
  model `SM-A528B`. The captured frame is `1920x1080` after rotation.
- Content: the MuMu launcher home screen. Brawl Stars is installed but was
  **not running**, so there is no match frame here. No account name, email,
  avatar or account id is visible; only the launcher, the MuMu apps and the
  Brawl Stars icon.

## Doctor and setup with the emulator on

`vanta setup` saved one profile for the instance in the normal store
(`%LOCALAPPDATA%\Vanta\profiles`, no `VANTA_PROFILE_DIR`):

- emulator: MuMu Player 12, adb `nx_main\adb.exe` (selected)
- serial `127.0.0.1:16384` (manager port)
- `1080x1920` physical, 240 dpi, rotation 1
- profile `mumu`

`vanta doctor` then reported `MuMu Player 12`, the same serial and geometry,
`profile mumu`, onnxruntime installed, the Pyla model and playstyle loaded.
Exit code 5: only `game` was missing (`com.supercell.brawlstars` was not
running); scrcpy was the only warning. Before the emulator was on, the same
command reported `MuMu Player 12 (adb only)` with no serial, geometry or
profile.

With only `127.0.0.1:5555` online (16384 disconnected, same boot), setup
still names MuMu because the chosen adb is MuMu's own and its process is
running; doctor's header follows the saved profile. A bare 5555 with no
profile and no running emulator is reported as `Android (ADB)`, never as
BlueStacks.

Raw outputs are saved beside this file: [`setup.txt`](setup.txt),
[`doctor.txt`](doctor.txt), [`adb-devices.txt`](adb-devices.txt),
[`shot.txt`](shot.txt) and [`replay.txt`](replay.txt). The absolute local
paths in them are replaced with `%LOCALAPPDATA%`, `%TEMP%` or `<repo>`.

## Commands

```bat
.\.venv\Scripts\python.exe -m vanta setup
.\.venv\Scripts\python.exe -m vanta doctor
.\.venv\Scripts\python.exe -m vanta.live --shot <path> --source adb --serial 127.0.0.1:16384
.\.venv\Scripts\python.exe -m vanta.live --replay docs/calibration/real/mumu-home-1920x1080.webp --shadow 4
```

`--shot` and `--replay` never send input. `setup` and `doctor` only read the
device.

## What the real frame showed

- `--shot` (saved verbatim in [`shot.txt`](shot.txt)): `stage no_match`,
  and every combat line says so. Before the match gate this same frame read
  `brawler_select (100%)`, ~100 walls, `super 0.0` and `ammo 0.67`; repeated
  shots read `result` at 36% and 34% with 87-117 walls, so the label, its
  confidence and the wall count were all noise. The gate now returns
  `no_match` for the screen, the bars, the map, health, ammo, super, clock and
  enemies, and the detector no longer names a screen on this UI: the store
  card is one connected block, not separated tiles, and the dock is icons
  (widest lit run 0% of the width) rather than one button. The frame proves
  the gate holds on real pixels; the in-match numbers still need a match.
- Geometry: the profile says `1080x1920` with rotation 1, and the captured
  frame is exactly `1920x1080`; the default normalized touch targets and HUD
  zones all map inside that frame. With an ADB capture there is no window
  title bar or on-screen key overlay, unlike the older window capture in
  `docs/calibration/mumu-default.webp`.
- `--replay` on the saved WebP ran to completion: 63-66 frames at ~16 fps
  over 4.0 s (the count moves with the clock), stage
  `LOBBY`, `scene no_match · map not read`,
  `device 0 moves · 0 actions · 0 commands`, no threats.
- `python -m vanta.core.hudprobe <frame>` without `--box` prints
  `stage no_match` and `n/a (no_match)` for hp, ammo, super and clock: the
  probe has no stage machine, so it is closed unless the operator names the
  player's box (`--box`), which is the same evidence `--arm` needs.

## What is still not verified

- Player/health bars, overhead ammo, the super ring and the clock are not
  calibrated *by this launcher capture*; Brawl Stars was not open and starting
  it is out of scope here. `docs/CALIBRATION.md` measures those on a real
  Showdown/duo capture, where health and ammo are calibrated and the super and
  clock are still open.
- Mid-session rotation and window capture, which this ADB path does not use.
- Match detection and armed input against this emulator: the committed duo
  captures exercise the reader and the tests rehearse them, but no input was
  sent here.

## Note: one device, two ADB ports

This MuMu build listens on `127.0.0.1:16384` (manager port) *and*
`127.0.0.1:5555` (the standard emulator port). `adb devices` can list both
serials for the same boot. `vanta setup` now collapses serials that report
the same `/proc/sys/kernel/random/boot_id` and keeps the one on the chosen
emulator's own manager port, independent of the order `adb devices` lists
them and of `psutil` being installed. Before that, an idle BlueStacks
fallback claimed the 5555 serial and doctor reported BlueStacks for a MuMu
device.
