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

- Windows 10 or 11 x64 for `VANTA.exe`; Python 3.11 or 3.12 and Git for a
  source checkout.
- MuMu Player or an Android phone with USB debugging and a working `adb`.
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
2. For live, install Git and Python, then clone the repository and run the
   installer in PowerShell: `git clone https://github.com/ezurinho/vanta.git`,
   `cd vanta`, then
   `powershell -ExecutionPolicy Bypass -File .\install.ps1`.
3. For live, run `.\.venv\Scripts\python.exe -m vanta setup` to find MuMu or
   the phone, then `.\.venv\Scripts\python.exe -m vanta.live --check` until it
   says `READY`. Rehearse with `--shadow` before trying `--live --arm`.

The installer creates a project-local `.venv`, installs the live extras and
writes `install.log`. It never installs Python, starts an emulator or opens the
app.

## Upgrade and rollback

For the packaged app, download the new `VANTA.exe` and replace the old file.
Settings, playstyles and recorded sessions live in `%LOCALAPPDATA%\Vanta`, so
the swap keeps them. The app can also check for or stage a verified update from
Settings. To roll back, download `VANTA.exe` from the release you want and
replace the file again; published tags are never moved.

For a source checkout, run `git pull` and then `install.ps1` again. To roll
back, check out the previous release tag in a separate folder, run the installer
there, and keep the newer folder until you have checked the older one.

## First run

`VANTA.exe` opens on Home. Start plays a sandbox match; it does not open Brawl
Stars. The sandbox is the place to check the interface, maps and playstyles.

For a live rehearsal from a checkout:

```powershell
.\.venv\Scripts\python.exe -m vanta.live --check
.\.venv\Scripts\python.exe -m vanta.live --shadow 20
.\.venv\Scripts\python.exe -m vanta.live --shot frame.png
```

`--shot` saves one frame and prints the detected screen, bars, scene and HUD.
It sends nothing.

Real input is explicit:

```powershell
.\.venv\Scripts\python.exe -m vanta.live --live 15 --arm --allow attack
```

Stop with Ctrl+C, or create `%TEMP%\vanta.stop`. A live run respects
`session.lock`; a second session is refused.

## Problems

If ADB is silent, MuMu is not found, the capture is black, the model is
missing, the game is not detected or the bot stops moving, use
[`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md). Start with
`--check`; every failed line names the next step.

## Documentation

- [Live route](docs/LIVE.md): capture, detection, input, safety and limits.
- [Playstyles](docs/PLAYSTYLE_FORMAT.md): `.pyla` schema, validation, discovery, console editor and dodge parameters.
- [Measured dodging](docs/DODGE_REPORT.md): event schema, failure reasons, success rate, offline trace replay.
- [Full auto](docs/FULLAUTO.md): states, timeouts, recovery and calibration.
- [Releases](docs/RELEASES.md): tags, asset names and checksums.
- [Troubleshooting](docs/TROUBLESHOOTING.md): the common failures.

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.

MIT.
