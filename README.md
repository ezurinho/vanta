# VANTA

VANTA is a Windows screen-reading Brawl Stars bot for people testing playstyles in the built-in sandbox or, with an explicit command, on an emulator or USB phone.

Release [0.5.9](https://github.com/ezurinho/vanta/releases/tag/v0.5.9) carries `VANTA.exe`, `VANTA-0.5.9-win64.zip`, `LICENSE` and `SHA256SUMS.txt`. The exe is the sandbox app: portable, unsigned and unable to start the live route.
Every tag and every asset it published is listed in [docs/RELEASES.md](docs/RELEASES.md).

## Run the sandbox

Download `VANTA.exe`, verify it against `SHA256SUMS.txt` and run it. Home starts a sandbox match with the bundled maps and playstyles; it does not open Brawl Stars.

## Run the live route

The live route needs a source checkout and an emulator or phone with USB debugging.

1. Download the repository ZIP, extract it and run `install.cmd`. It creates a private Python runtime and leaves `vanta.cmd` in the folder.
2. Run `vanta.cmd setup --lang en` to find the device, then `vanta.cmd doctor --lang en` for the environment report.
3. Run `vanta.cmd --check --lang en` until it says `READY`.
4. Rehearse without input first:

```powershell
vanta.cmd --shadow 20
vanta.cmd --shot frame.png
```

5. Real input is explicit:

```powershell
vanta.cmd --live 15 --arm --allow attack
```

Stop with Ctrl+C or create `%TEMP%\vanta.stop`. A second live session is refused while `session.lock` exists.

## Check the engine without a device

From an installed source checkout, `vanta.cmd --selftest` runs the headless engine against the bundled playstyle and exits without opening a game or sending input. If you use the Python package directly, the same check is `python -m vanta --selftest`.

## What it does not do

- No armed full-auto session has been run against Brawl Stars. The lobby, brawler-select, result and disconnect rules are tested on drawn frames, not real captures.
- No OCR for brawler names, popups, the mode, the score or the map.
- No safe or zone detector, so Heist and Hot Zone still play without an objective.
- No model weights ship with VANTA. A model is optional and the operator must provide one they may use.
- No account system, cloud queue or telemetry. Logs stay local.

Automating Brawl Stars breaks Supercell's terms of service and can get the account banned. Use an account you are willing to lose.
