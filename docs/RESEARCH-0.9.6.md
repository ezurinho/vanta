# Research for round 0.9.6

Date: 2026-12-23. Scope: what a full-AFK Brawl Stars bot still needs after
0.9.5, and what other bots do about a lost connection and a frozen loop.
Sources read: borabrawl's `state_finder.py`, `lobby_automation.py`,
`lobby_recovery.py`, `recovery_events.py` and
`docs/tutorials/timers-and-recovery.md`; PylaAI's README and recovery docs;
Pyla-RL's README and timers-and-recovery page; brawlfarm's README and
"survives interruptions" list; brawlindustry's README and `main.py`
(`_reconnect_emulator`, `_verify_frames_flowing`, heartbeat watchdog); the
coc-bot state machine and release notes; and on this machine the saved
VANTA settings, the farm logs under `%LOCALAPPDATA%\Vanta\logs` and the
existing `assets/ui` captures.

## What the other bots handle that VANTA did not

| Gap | What the sources do | What VANTA did before this round |
| --- | --- | --- |
| Connection lost / Try again | borabrawl reads the dark panel and the Try again button (measured at 0.495, 0.898 on 1920x1080), taps it and waits longer between tries. PylaAI presses Reload on disconnect prompts. | `ScreenVision` read a dark connection panel with a bottom button as `unknown`; the generic dialog path tapped the Idle Disconnect RELOAD label, which is left of centre, and then restarted the app. The draw test showed the panel read as `unknown` with no action. |
| Session conflict / Reload | borabrawl reads "another device is connected to this game" and its Reload button at 0.505, 0.897. | Same as above: no connection panel, no bottom-button point. |
| A network drop must not spend the idle budget | coc-bot waits for the internet before tapping Try again instead of restarting the game over and over. borabrawl backs off. | The idle path restarts after two taps and fails after three restarts; a connection dialog could end the night run in under a minute. |
| The night daemon follows the saved plan | PylaAI, borabrawl and brawlfarm all run the farm plan queue built in their UI. | `ui_live.live_command` passed the plan, but `scripts/farm_daemon.py` hard-coded `--brawlers bull,brock`, passed no targets and always used `universal`. The Brawlers page plan never reached the night farm. |
| A frozen loop is restarted | brawlindustry has a heartbeat watchdog (120 s) and verifies that frames keep flowing; Pyla-RL restarts the feed on low IPS. | The daemon waited on `subprocess.run` with no timeout; a hung child kept the night idle until the owner stopped it. |
| Game alive behind another app | PylaAI relaunches Brawl Stars when another app is in front. | `ensure_game` only checked `pidof`; a live game behind the launcher was treated as ready. |

## What we implemented

1. **Connection dialog** (`vanta/core/fullauto.py`, `vanta/core/farm.py`):
   `ScreenVision` names a dark panel with white text and a wide bright
   bottom button as `disconnect` with `dialog_kind: connection`, and returns
   the measured button centre. The drawn test reads (0.504, 0.898). A thin
   progress bar is not a button and a blank dark menu keeps its own label.
   `FarmCycle` retries the button with a growing wait (2, 4, 8, 12, 15 s)
   and its own budget: 8 taps, then one restart, up to 3 restarts. A
   connection dialog that comes back after a restart is answered again. The
   Idle Disconnect path and its counters stay as they were.
2. **Daemon plan and playstyle** (`scripts/farm_daemon.py`):
   `live_command(settings, status_path)` reads the saved `farm_plan`, passes
   `--brawlers`, `--brawler <first>` and `--brawler-targets`, and resolves
   the saved playstyle. With no plan it keeps `bull,brock` and `universal`.
3. **Stuck-loop watchdog** (`scripts/farm_daemon.py`): the daemon passes
   `--ui-status`, starts the child with `Popen` and watches the status file.
   When the file stops changing for 180 seconds (`VANTA_FARM_STALL`), it
   terminates the child, kills it if it does not stop, and starts it again.
   The stop file still ends the daemon.
4. **Foreground and pre-loop recovery** (`scripts/farm_daemon.py`):
   `ensure_game` reads the resumed activity and brings Brawl Stars back to
   the front when another app covers it. `recover_screen` taps the connection
   dialog up to four times with a 2, 4, 8, 8 s wait before it force-stops
   the game.
5. **Tests** (`tests/test_round207.py`, 30 checks): connection dialog at
   640x360 and 1280x720 with a white and a light-blue button, a thin
   progress bar rejected, the drawn lobby and idle dialog unchanged, real
   idle/lobby/result/match captures keeping their labels, the retry backoff,
   the separate budget, the restart path, the stop reason, the idle path
   unchanged, the daemon plan and playstyle, the watchdog outcomes and the
   daemon recovery commands.

## What we did not do

- **Text OCR for the dialogs**: both bots read the words. VANTA has no OCR
  by design, so this round uses the panel shape and the bottom button. A
  dialog with no wide bottom button is not named connection yet.
- **Multi-instance**: PylaAI and brawlfarm run several emulators. One MuMu
  instance and a quiet CPU are the owner rule.
- **Remote control and alerts**: PylaAI has Discord/Telegram and brawlfarm
  has webhooks. VANTA stays local and sends nothing.
- **Auto-claim boxes and quests**: the chore plan names rewards, boxes and
  quests, but the live screen reader still has no fixture for those pages.
  Guessing a tap there would break the no-blind-tap rule.
- **Brawl Stars API trophy sync**: PylaAI fills trophies from the official
  API. VANTA reads the grid from the screen and needs no API key.

## Sources

- https://github.com/FelipeCagnin2007/borabrawl
- https://github.com/PylaAI/PylaAI
- https://github.com/as9p/brawlfarm
- https://github.com/myddxyz/brawlindustry
- https://clashofclansbot.com/en/release-notes/
