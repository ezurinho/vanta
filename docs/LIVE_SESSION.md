# The live session: MuMu, off-screen, armed

This page records the session the daemon runs on this machine. It is a map of
the code and the logs, not a results table: match outcomes and rates belong to
`logs/farm-matches.jsonl` and `logs/farm-live.out`.

Nothing here opens a window on the desktop. The emulator is moved off-screen
before it renders its first frame, and the capture is headless.

## 1. The guard comes first

`scripts/mumu_guard.py` runs before the emulator launches. It installs a
WinEvent hook for window create/show, then scans once a second. Every window
whose process image is `MuMuNxDevice.exe` is moved to `-30000,-30000`, marked
`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW` and shown with `SW_SHOWNOACTIVATE`.

It is shown, not hidden: MuMu stops rendering a hidden guest, and a paused
match never ends. The guard writes one line per moved window to
`logs/mumu-guard.log`.

## 2. The emulator and the game

The daemon reads `MuMuManager.exe info -v 0`. If the instance is not started it
runs:

```
MuMuManager.exe control -v 0 launch
```

It waits up to 120 s for `is_android_started`, then connects the documented
serial and requires `get-state` to answer `device`:

```
adb connect 127.0.0.1:16384
adb -s 127.0.0.1:16384 get-state
```

The game check is `adb shell pidof com.supercell.brawlstars`. If the process is
absent, the daemon starts it and waits up to 45 s:

```
adb -s 127.0.0.1:16384 shell am start -n com.supercell.brawlstars/.GameApp
```

The device profile on this machine is 720x1280 at 240 dpi. The game draws
landscape, so the captured frame is 1280x720.

## 3. Screen recovery before the loop

The daemon grabs one frame and reads it with `ScreenVision`. If the screen is
the idle-disconnect dialog, it taps the measured RELOAD point up to three
times. If the dialog survives, it force-stops the game and starts it again.
A lobby or a match is left alone.

## 4. The armed command

`scripts/farm_daemon.py` runs exactly this:

```
.venv\Scripts\python.exe -u -m vanta.live --live 7200 --keep-playing --arm
    --source scrcpy --max-size 1280 --serial 127.0.0.1:16384
    --layout config/mumu-1920.json --playstyle universal
    --brawlers bull,brock --mode auto
    --allow attack --max-actions 5000
    --no-overlay --auto-log logs/farm-auto.jsonl
```

What each part does:

- `--arm` is the only flag that lets the route touch the device. Without it the
  same flags record commands and send nothing.
- `--source scrcpy` starts `scrcpy --no-window --no-playback --record`; the
  recording is decoded with OpenCV. No scrcpy window exists.
- `--max-size 1280` keeps the capture at 1280x720. The previous 720-wide
  capture came back 720x404, and the layout guard refused it because gadget and
  hypercharge were closer than two button radii. At 1280 the guard passes.
- `--playstyle universal` selects the bundled playstyle that reads
  `best_target` and `super_shot`.
- `--allow attack` permits attacks only. The super and the gadget are not sent
  even when the engine proposes them; the input gate blocks them.
- `--keep-playing` watches for the player bar after a match and plays the next
  one instead of exiting.
- `--no-overlay` keeps the click-through farm card off the desktop. The card
  was visible during the 22:05-22:35 run; the flag was added after that.
- `--auto-log` writes the full-auto event log under `logs/`.
- `--auto-pick` is **not** passed: on this build the collection picker does not
  find a SELECT button, and the lobby is classified as `brawler_select`. The
  session relies on the brawler already selected in the lobby.

The environment for the child process is fixed in the daemon: `VANTA_ADB`,
`VANTA_ADB_SERIAL`, `VANTA_SCRCPY`, `VANTA_INPUT=adb` and
`VANTA_INPUT_FLIP_Y=0`.

## 5. Restart and stop

When the live loop exits, the daemon waits 15 s and starts it again. The same
loop repeats the guard, the emulator check, the game check and the screen
recovery first. A stop file at `%TEMP%\vanta.stop` ends the daemon between
runs; it does not interrupt a running match.

## 6. Where the evidence is

| File | What it holds |
|---|---|
| `logs/mumu-guard.log` | each window the guard moved off-screen |
| `logs/farm-daemon.log` | launch, ready, live-loop start/exit, recovery |
| `logs/farm-live.out` | the live route's frames, stage, HUD and dodge lines |
| `logs/farm-auto.jsonl` | the full-auto cycle events |
| `logs/farm-matches.jsonl` | one row per match: brawler, result, trophies, deaths, panel |

## Session result, 2026-12-09

- The guard held MuMu at `-30000,-30000` for the whole session (28 samples
  over 26 minutes); ADB answered `device` in 26 of 26 checks.
- Capture and OCR worked: 10 of 10 `adb` frames at 1280x720, the lobby trophy
  total read as 15668 in 6 samples, and the stage read as lobby or
  `brawler_select` in 8 of 10.
- **0 completed matches.** One match started at 22:47 (Hot Zone) and the game
  disconnected it for idling about 11 s later: the route read `hp n/a` and its
  auto state stayed `lobby`. The log shows 1 attack and 1 move before the stop,
  not a fight.
- The picker logged `pick_step_timeout` and `pick_no_button` dozens of times:
  the lobby is classified as `brawler_select`, the route opens the Brawlers
  collection, and no SELECT button exists there.
- Ranked rejected the account's brawlers (level 11 required); the mode was
  switched to Hot Zone by hand once. The route did not switch it.
- The overlay was visible for about 30 minutes of the 22:05-22:35 run until
  the session was stopped; `--no-overlay` is now in the daemon command.
- No super was sent: `--allow attack` blocks it, and the engine's proposal was
  not logged per match.

## What this page cannot claim

- No match count, trophy delta, dodge rate or super count. Those come from the
  logs above and are measured after the session.
- The 1280 capture is a flag and a guard result, not a promise of a frame
  rate. The live log prints the measured rate for the run.
- The lobby/match classifier is not fixed. A session with real matches needs
  that fix first.
