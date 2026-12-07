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

`vanta setup` saved one profile for the instance:

- emulator: MuMu Player 12, adb `nx_main\adb.exe` (selected)
- serial `127.0.0.1:16384` (manager port)
- `1080x1920` physical, 240 dpi, rotation 1
- profile `mumu`

`vanta doctor` then reported `MuMu Player 12`, the same serial and geometry,
`perfil mumu`, onnxruntime installed, the Pyla model and playstyle loaded.
Exit code 5: only `game` was missing (`com.supercell.brawlstars` was not
running); scrcpy was the only warning. Before the emulator was on, the same
command reported `MuMu Player 12 (solo adb)` with no serial, geometry or
profile.

## Commands

```bat
.\.venv\Scripts\python.exe -m vanta setup
.\.venv\Scripts\python.exe -m vanta doctor
.\.venv\Scripts\python.exe -m vanta.live --shot <path> --source adb --serial 127.0.0.1:16384
.\.venv\Scripts\python.exe -m vanta.live --replay docs/calibration/real/mumu-home-1920x1080.webp --shadow 5
```

`--shot` and `--replay` never send input. `setup` and `doctor` only read the
device.

## What the real frame showed

- `--shot`: `frame 1920x1080`; screen reader `result (36%) · tiles 10` (a
  launcher is not a match screen, so this is a false positive, not a crash);
  no health bars; no ids; scene `walls 94 · bushes 16 · objective none`;
  player not found. The HUD and scene readers returned values without an
  exception on a real UI they were never calibrated for.
- Geometry: the profile says `1080x1920` with rotation 1, and the captured
  frame is exactly `1920x1080`; the default normalized touch targets and HUD
  zones all map inside that frame. With an ADB capture there is no window
  title bar or on-screen key overlay, unlike the older window capture in
  `docs/calibration/mumu-default.webp`.
- `--replay` on the saved WebP ran to completion: 61 frames, 12 fps, stage
  `LOBBY`, `device 0 moves · 0 actions · 0 commands`, no threats.

## What is still not verified

- A real match frame: player/health bars, overhead ammo, super ring and clock
  were not calibrated here because Brawl Stars was not open and starting it
  is out of scope for this capture.
- Real mid-session rotation and window capture.
- Real Brawl Stars rendering, match detection and any armed input.

## Note: one device, two ADB ports

This MuMu build listens on `127.0.0.1:16384` (manager port) *and*
`127.0.0.1:5555` (the standard emulator port). `adb devices` can list both
serials for the same boot. `vanta setup` now collapses serials that report
the same `/proc/sys/kernel/random/boot_id`, keeping the one backed by a
running process. Before that, an idle BlueStacks fallback claimed the 5555
serial and doctor reported BlueStacks for a MuMu device.
