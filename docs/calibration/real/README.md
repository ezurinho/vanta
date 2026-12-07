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
`perfil mumu`, onnxruntime installed, the Pyla model and playstyle loaded.
Exit code 5: only `game` was missing (`com.supercell.brawlstars` was not
running); scrcpy was the only warning. Before the emulator was on, the same
command reported `MuMu Player 12 (solo adb)` with no serial, geometry or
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

- `--shot`: `frame 1920x1080`; screen reader `result (36%) · tiles 10` (a
  launcher is not a match screen, so this is a false positive, not a crash);
  no health bars; no ids; scene `walls 94 · bushes 16 · objective none`;
  player not found. **None of those numbers is meaningful here.** The HUD
  readers did not crash but they guessed on this UI: `read_super` returned
  `0.0` and `read_ammo` `0.67` on launcher icons, and `read_clock` returned
  `None`; the scene reader found wall/bush shapes in the launcher wallpaper.
  The frame proves the code path survives real pixels, not that the HUD or
  scene zones are calibrated.
- Geometry: the profile says `1080x1920` with rotation 1, and the captured
  frame is exactly `1920x1080`; the default normalized touch targets and HUD
  zones all map inside that frame. With an ADB capture there is no window
  title bar or on-screen key overlay, unlike the older window capture in
  `docs/calibration/mumu-default.webp`.
- `--replay` on the saved WebP ran to completion: 49 frames, 12.2 fps over
  4.0 s, stage `LOBBY`, `device 0 moves · 0 actions · 0 commands`, no
  threats. A 3-frame directory of live 1920x1080 PNGs replayed the same way
  (49 frames, stage LOBBY) and is not committed because it is three copies of
  the same launcher frame.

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
the same `/proc/sys/kernel/random/boot_id` and keeps the one on the chosen
emulator's own manager port, independent of the order `adb devices` lists
them and of `psutil` being installed. Before that, an idle BlueStacks
fallback claimed the 5555 serial and doctor reported BlueStacks for a MuMu
device.
