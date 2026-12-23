# Research for round 0.9.7

Date: 2026-12-23. Scope: what a long farm night still needs after 0.9.6.
Sources read: MuMu Player help and MuMuManager CLI notes (`control -v 0
shutdown / launch / restart`), borabrawl's `state_finder.py` and connecting
state notes, PylaAI and Pyla-RL recovery notes, brawlindustry's `main.py`,
the VANTA farm logs under `%LOCALAPPDATA%\Vanta\logs` (`farm-night13`,
`farm-night14`), and the real captures in `captures/audit` and
`captures/reward`.

## What the other bots and the logs showed

| Gap | What the sources or captures show | What VANTA did before this round |
| --- | --- | --- |
| Showdown rank result panel | The real `captures/audit/result-rank4.png` is a 1920x1080 Showdown 4th-place panel with an orange "Rank: 4", a gray PLAY AGAIN and a blue PROCEED. | `ScreenVision` required a yellow PLAY AGAIN, so the panel read as `matchmaking`. The farm waited on it until `lobby stuck for 91s` (seen in `farm-night14`). `result-rank3.png` with a yellow button read `result` correctly. |
| Connecting screen | borabrawl has a `phone_connecting` state (dark screen, progress bar, "Connecting" label) and waits. PylaAI and borabrawl wait on connecting instead of tapping Back. | A dark frame with a thin bright bottom progress bar read as `unknown`. The farm's `_unknown_recovery` sent Android Back and could cancel the reconnect. |
| Wedged emulator | MuMuManager has a documented `control -v 0 restart` command. Pyla-RL and brawlindustry restart the emulator or the game after repeated failures. | `ensure_mumu` launched the same instance after every failure, and the daemon never asked MuMuManager for a clean restart. |
| Wedged game and repeated stalls | Pyla-RL restarts the game after repeated failures; the logs show `result_no_outcome` and `lobby stuck` stops. | The daemon restarted the live child after a stall, but the game process stayed the same. Two stalls in a row did not force-stop or relaunch Brawl Stars. |

## What we implemented

1. **Gray result buttons** (`vanta/core/fullauto.py`): `result_buttons` now
   also accepts a gray PLAY AGAIN row when the PROCEED side is bright, the
   rank corner is bright and coloured, and the defeat title strip is
   present. The signal `gray_buttons` records that path. The real rank 4
   capture now reads `result` with `result_buttons: 1` and `gray_buttons: 1`.
   The outcome stays unknown because VANTA has no OCR. Rank 3 keeps its
   yellow path. `coins-200.png` stays `matchmaking` and `daily-wins.png`
   stays `offer`. A live match has no title strip, so the rule never claims
   combat frames.
2. **Connecting screen** (`vanta/core/fullauto.py`, `vanta/core/farm.py`):
   `_progress_bar` finds one thin bright bar in the bottom band: at least
   18% of the band wide and at most 35% of the band's rows lit. A dark
   centre and a dark border make it `loading` with `connecting: 1` and no
   action, checked before the dialog rules. `FarmPolicy.connecting_timeout`
   is 90 seconds, and `FarmCycle` starts that clock when the bar appears.
   A plain loading screen keeps its 45-second timeout.
3. **Daemon recovery chain** (`scripts/farm_daemon.py`): `next_failure`
   counts failures and triggers on the second one. `restart_mumu` runs
   `MuMuManager control -v 0 restart` with a 90-second timeout. `restart_game`
   runs `am force-stop`, waits 2 seconds and calls `ensure_game`. `main`
   restarts MuMu after two emulator failures, restarts the game after two
   game failures, and restarts the game after two stalled live loops in a
   row. A clean exit resets the stall streak. `recover_screen` uses
   `restart_game` for its final step.
4. **Tests** (`tests/test_round208.py`, 26 checks): the real rank 4 and rank
   3 panels, the reward panels, a live match, a gray row with no title, the
   drawn lobby, the drawn connecting screen at two sizes and with a label,
   the helper against a dialog button and the drawn lobby, real captures
   not read as connecting, the longer connecting wait, the plain loading
   timeout, the connecting clock start, the daemon failure counter, the MuMu
   restart command and its failure log, the game restart command, the MuMu
   and game recovery loops, the stall streak reset, and the dialog restart.

## What we did not do

- **OCR for the result title**: VANTA has no OCR by design. The rank 4
  panel is now accepted as a result, but its outcome stays unknown and the
  farm probes and closes it.
- **Automatic emulator start**: MuMu must stay closed on the owner's PC
  while the crew works. The restart path only runs inside the night daemon.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.
- **Cloud alerts or a web UI**: VANTA stays local and sends nothing.

## Sources

- https://mumu.163.com/help/35047_1170006.html (MuMuManager control
  commands)
- https://github.com/FelipeCagnin2007/borabrawl
- https://github.com/PylaAI/PylaAI
- https://github.com/myddxyz/brawlindustry
- https://github.com/PylaAI/Pyla-RL
