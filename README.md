# VANTA

VANTA is a screen-only Brawl Stars bot for Windows. It reads frames from an
emulator or Android phone and sends touches through ADB. It does not read game
memory, patch the client or touch game files.

The desktop app runs a synthetic sandbox match. The live route is a separate
command: `python -m vanta.live`. Shadow mode is the default; real input needs
`--arm`.

## What it does

- Plays the sandbox with real maps, kits and playstyles.
- Captures MuMu or a USB phone through scrcpy, window capture or ADB.
- Reads health bars, the HUD, the floor, walls and bushes with the existing
  screen vision.
- Runs the same playstyle in the sandbox and live.
- Can rehearse the full-auto lobby, brawler, match, result and requeue cycle
  with `--shadow --full-auto`; an armed live run enables it.

## What it does not do yet

- No armed full-auto session has been run against Brawl Stars. The lobby,
  brawler-select, result and disconnect menu rules are tested on drawn frames,
  not real captures. Read `docs/FULLAUTO.md` before arming.
- No OCR for brawler names, popups, the mode name, the score or the map.
- No safe or zone detector, so Heist and Hot Zone still play without an
  objective.
- No model weights ship with VANTA. A model is optional, and the operator must
  provide one they have the right to use.
- No account system, cloud queue or telemetry. Logs stay local.

## Requirements

- Windows 10 or 11 x64 or ARM64. The source installer works without Python:
  it downloads a private Python 3.12 runtime into the checkout. Git is optional
  (download the repository ZIP instead).
- MuMu Player, BlueStacks, LDPlayer or an Android phone with USB debugging
  and a working `adb`. `vanta setup` resolves the profile and the live
  resolution, DPI, rotation and ADB port from the device itself.
- scrcpy for the headless capture route. Window capture needs the emulator
  window visible and in front; raw ADB screencap is the slow fallback.
- An ONNX detector is optional. If used, it needs the seven live classes and
  an explicit class order. None is bundled.

## Install in three steps

Choose step 1 for the sandbox app, or steps 2 and 3 for the live route.

1. Download `VANTA.exe` from the
   [latest release](https://github.com/ezurinho/vanta/releases/latest) and run
   it. It is the sandbox app: portable, unsigned Windows, no Python, and it
   cannot run the live route. SmartScreen may warn.
2. For live, download the repository ZIP, extract it, and double-click
   `install.cmd`. No Python, Git, terminal or administrator prompt is needed.
   If the machine already has Python 3.11/3.12, the installer uses a local
   `.venv`; otherwise it downloads the official embeddable runtime into
   `.vanta`, verifies every archive and leaves `vanta.cmd` in the folder.
   The full walkthrough, flags and uninstall steps are in
   [`docs/INSTALL.md`](docs/INSTALL.md).
3. For live, run `vanta.cmd setup` to find MuMu, BlueStacks, LDPlayer or the
   phone, then `vanta.cmd doctor` for the complete environment report and
   `vanta.cmd --check` until it says `READY`. Rehearse with `--shadow` before
   trying `--live --arm`.

`install.cmd` writes `install.log` and never starts an emulator or opens the
app. `vanta.cmd` opens the app with a double click; its arguments are forwarded
to the VANTA command line.

## Upgrade and rollback

For the packaged app, download the new `VANTA.exe` and replace the old file.
Settings, playstyles and recorded sessions live in `%LOCALAPPDATA%\Vanta`, so
the swap keeps them. The app can also check for or stage a verified update from
Settings. To roll back, download `VANTA.exe` from the release you want and
replace the file again; published tags are never moved.

For a source checkout, run `git pull` (or download a newer ZIP) and then
`install.cmd` again. To roll back, check out the previous release tag in a
separate folder, run the installer there, and keep the newer folder until you
have checked the older one.

## First run

`VANTA.exe` opens on Home. Start plays a sandbox match; it does not open Brawl
Stars. The sandbox is the place to check the interface, maps and playstyles.

For a live rehearsal from a checkout:

```powershell
vanta.cmd --check
vanta.cmd --shadow 20
vanta.cmd --shot frame.png
```

`--shot` saves one frame and prints the detected screen, bars, scene and HUD.
It sends nothing.

Real input is explicit:

```powershell
vanta.cmd --live 15 --arm --allow attack
```

Stop with Ctrl+C, or create `%TEMP%\vanta.stop`. A live run respects
`session.lock`; a second session is refused.

## Problems

If ADB is silent, MuMu is not found, the capture is black, the model is
missing, the game is not detected or the bot stops moving, use
[`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md). Start with
`--check`; every failed line names the next step.

## Documentation

- [Install on Windows](docs/INSTALL.md): private runtime, checks, SmartScreen and clean uninstall.
- [Live route](docs/LIVE.md): capture, detection, input, safety and limits.
- [Session capture and replay](docs/CAPTURE.md): record frames once, replay them through the real pipeline with no input, and read geometry changes frame by frame.
- [Pipeline latency](docs/PERFORMANCE_PIPELINE.md): `vanta bench --pipeline`, every stage from grab to command, p50/p95/max, the budget and the before/after numbers.
- [Emulator and phone profiles](docs/EMULATORS.md): adb discovery, TOML profiles, doctor, supported viewports and rotation.
- [Playstyles](docs/PLAYSTYLE_FORMAT.md): `.pyla` schema, validation, discovery, console editor and dodge parameters.
- [Measured dodging](docs/DODGE_REPORT.md): event schema, failure reasons, success rate, offline trace replay.
- [Full auto](docs/FULLAUTO.md): states, timeouts, recovery and calibration.
- [Releases](docs/RELEASES.md): tags, asset names and checksums.
- [Troubleshooting](docs/TROUBLESHOOTING.md): the common failures.

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.

MIT.
