# VANTA

VANTA is a Windows screen-reading Brawl Stars bot for people testing playstyles in the built-in sandbox or, with an explicit command, on an emulator or USB phone.

Release [0.5.53](https://github.com/ezurinho/vanta/releases/tag/v0.5.53) (2026-12-14) carries `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt`. The zip is gone: the one-file exe is the download. The exe is unsigned; code signing is pending for Edward. Home opens with a `last 7 days` brief. Seven flat cells show the days; the line gives the win rate, the record and the net trophies. The Updates page answers from a six-hour cache and only a click on `check now` asks GitHub; a failed background check keeps the last good answer instead of an error. A quiet day is a gap, not a loss. The line has loading, empty and error states, and its `history` button opens the page. The session card has an optional daily match goal: a flat bar, the big `3 / 10`, the remaining count and a `goal` button that cycles off, 5, 10, 20 and 50. The goal and today's count have named empty, loading, error and reached states; the choice is saved with the other settings. A `2d at goal` word counts the recent saved days that met the same goal, ending today. A flat strip of seven cells shows the last seven saved days: filled when the day met the goal, hollow when it did not, and empty for a gap. The `5 of 7 at goal` word carries the same count. A gap or a day under the target stops the run, and an off goal has no streak. The same line shows the required pace to the goal in matches per hour, with a named state for a met goal, an off goal, an unread history and a closed day. Start opens the live route through MuMu; the in-process sandbox stays for tests and for a launch without persistence. The live card shows a lobby clock and polls faster until the first match frame. The History page lists the live sessions of this window with their result, FPS and lobby wait. It also shows the wins, losses and win rate of the decided matches in this window. A flat bar card groups the last seven days by brawler. The card also names the best brawler by win rate once it has three decided matches. A second card groups the same decided matches into four time bands, so the win rate of each part of the day is visible. Both read the brawler and result from the saved match logs. A missing brawler or a draw is not counted. A third card shows the net trophies of each of the last seven days from the farm ledger. It reads the recorded trophy change of each match. A match with no readable change is not a zero, and an empty ledger says so. A fourth card is the 28-day trophy drawdown: one flat line of cumulative net trophies, the running peak, the largest fall and the current fall. A missing day is a gap, not a zero. The underwater card follows it: one flat bar for each recorded day below the peak, the deepest fall, and the longest and current runs below the peak. A day at zero is a new peak. A missing day is a gap and breaks a run. A fifth card is a heatmap of those changes by local hour and day. A sixth card shows the average net trophies per match for each weekday over 28 days, so play volume does not hide the result. A seventh card shows the win rate of the decided matches on each weekday of the last seven days and names the best day. An eighth card shows the last ten decided matches as a flat win/loss strip, with the win rate and the current streak. The Updates page has a read-only Check my setup screen with the installed version, the latest release, the game link, the missing data and the last error. A sixth row, `Goal streak`, names the run, `goal off` or `not read yet`. Its headline says `Setup ready.` or `Action needed: N checks.`. A Copy report button copies the six lines, and Escape closes the screen. A new card shows the win rate of each mode with a decided match in the last seven days. Its bars start at zero and are ordered by matches, so a longer bar is a higher rate. The card names the best mode once it has three decided matches. A `table` button opens the same rows as a text table for keyboard and screen readers, and Escape closes it. A ninth card draws the win rate of each of the last 14 local days as one flat line. A day with no decided match is a gap, not a zero. The header compares the last seven days with the seven before in words, and its `table` button lists every day with matches, wins and rate. The Windows release now runs the packaged window once with `--ui-smoke` before it publishes the exe; an exe that cannot map a window fails the release. If startup fails, `startup-error.log` holds the traceback and a native message box says where it is. The card stack now scrolls, so every History card is reachable at the 1120x700 minimum instead of being clipped below the fourth card. Chart resize events now draw once per burst instead of once per event. The session chart compares today's recorded time with the average of the active days in the last week. The History code is split into scan, week totals, charts, cards and page modules with the same UI.
Every tag and every asset it published is listed in [docs/RELEASES.md](docs/RELEASES.md). To check the setup screen, the weekday card and the recent form, read [docs/VERIFY.md](docs/VERIFY.md).

## Screenshots

| Desktop 1440x900 | Narrow 390x844 |
|---|---|
| ![VANTA desktop](docs/screenshots/vanta-1440x900.png) | ![VANTA narrow](docs/screenshots/vanta-390x844.png) |

## Run the sandbox

The in-process sandbox is for tests and for a launch that must not touch a device. Set `VANTA_SIM=1` before `VANTA.exe` (PowerShell: `$env:VANTA_SIM=1; .\VANTA.exe`) and Home starts a sandbox match with the bundled maps and playstyles. It does not open Brawl Stars.

The normal `VANTA.exe` launch starts the live route through MuMu. If MuMu or Brawl Stars is not ready, Start names the missing piece; the Check my setup screen lists it.

## Commands

The helper commands are `python -m vanta setup`, `python -m vanta doctor`, `python -m vanta pyla`, `python -m vanta capture` and `python -m vanta bench`. The live command accepts `--no-overlay` to skip the second window and `--ui-status PATH` to write the window state log.

## Run the live route

The live route needs a source checkout and an emulator or phone with USB debugging.

**This route is not proven yet.** No session has run on an emulator or a phone. The lobby, brawler, result and disconnect rules are tested on drawn frames, not real captures. Treat the live route as unfinished. Run `vanta.cmd live --check` first, and read the log.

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

## Command-line options

`python -m vanta` accepts `--version`, `--selftest`, `--ui`, `--input-bench`, `--bench`, `--practice`, `--map`, `--no-record`, `--bench-aim`, `--update`, `--check`, `--repo`, `--lang`, `--matches`, `--mode`, `--seed`, `--playstyle`, `--no-lead`, `--solo`, `--brawler` and `--frames`.

`python -m vanta.live` accepts `--version`, `--check`, `--bench`, `--bench-out`, `--shot`, `--step`, `--replay`, `--dodge-replay`, `--dodge-report`, `--crop`, `--shadow`, `--live`, `--arm`, `--allow`, `--max-actions`, `--source`, `--max-size`, `--max-fps`, `--bit-rate`, `--window`, `--serial`, `--layout`, `--hud-layout`, `--playstyle`, `--playstyle-dir`, `--brawler`, `--mode`, `--fps`, `--warmup`, `--slow-capture`, `--keep-playing`, `--full-auto`, `--brawlers`, `--auto-pick`, `--touch-limit`, `--menu-layout`, `--auto-log`, `--model`, `--model-classes`, `--device`, `--json` and `--lang`.

`python -m vanta.gui` accepts `--version`, `--selftest`, `--out`, `--mode`, `--background`, `--minimized`, `--silent` and `--ui-smoke`.

`setup` adds `--profile-dir`. `capture` adds `--record`, `--replay`, `--seconds` and `--max-frames`. `bench` adds `--pipeline`, `--seconds`, `--moving`, `--fixture`, `--scenarios`, `--sizes` and `--budget-ms`.

Automating Brawl Stars breaks Supercell's terms of service and can get the account banned. Use an account you are willing to lose.

Releases before round 47 were published by GitHub Actions. From round 47, ezurinho publishes each release.
