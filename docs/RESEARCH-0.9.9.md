# Research for round 0.9.9

Date: 2026-12-23. Scope: what the farm still misses after 0.9.8.

Sources read: Pyla-RL's README (farm plan queue with build, sort and
import/export; trophy tracking on 1st-4th place end screens; session and
recovery notes), PylaAI's README and `stage_manager.py` (lobby, pick, popup
and reward states), brawlfarm's README (ladder and prestige farm modes,
session scheduler with breaks, safety rails), the VANTA farm logs and the
real captures in `captures/audit`.

## What the other bots and the logs showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Stop loss on trophies | Pyla-RL tracks trophies on every end screen; brawlfarm schedules sessions with breaks and stops instead of playing around the clock. Players use a trophy floor so a bad sitting does not chase the loss. | VANTA had a tilt guard suggestion (loss count), a session time limit and session breaks, but no guard on the trophies actually lost. A sitting could keep playing after a large drop. |
| Plan sort and remove | Pyla-RL's farm plan queue can build, sort and import/export targets. | VANTA could set, clear, copy, paste, export and import a plan, but the order was fixed to insertion order and one brawler could only be removed by replacing the whole plan. |
| Daemon after a finished plan | brawlfarm stops a worker when its work is done; the VANTA daemon restarted the live loop after every exit. | A finished farm plan or a spent stop would make the daemon start the same run again after 15 seconds. |

## What we implemented

1. **Trophy stop** (`vanta/core/trophystop.py`, `vanta/core/farm.py`,
   `vanta/core/live.py`, `vanta/ui/pages/settings.py`): stops are off, 10,
   20, 30 and 50 trophies. `net_trophies` sums only known `trophy_delta`
   values from rows written since the cycle started; a missing or damaged
   read is skipped, never guessed. `FarmCycle` checks the sum after each
   frame and stops with `trophy stop: lost N trophies` and
   `retry_failures=False`. Settings (advanced) has a `trophy stop` row and
   `--trophy-stop N` sets the same guard from the command line. The window
   and daemon commands pass the saved value.
2. **Plan sort and remove** (`vanta/core/farmplan.py`,
   `vanta/core/plan_cli.py`, `vanta/ui/pages/brawlers.py`): `sort_plan`
   orders by target (lowest first) or brawler name. `python -m vanta plan`
   gains `--sort target|name` and `--remove NAME`; the Brawlers page gains a
   `sort plan` button. A bad sort, unknown brawler or brawler not in the plan
   is an error and leaves the saved plan alone.
3. **Daemon clean stop** (`scripts/farm_daemon.py`): `clean_stop_reason`
   reads the last result record in the status file. When the live loop exits
   with code 0 after `farm: plan done` or `farm: trophy stop`, the daemon
   logs the reason and stops instead of restarting. A plain exit still waits
   15 seconds and restarts.
4. **Tests** (`tests/test_round210.py`, 19 checks): the stop cycle and
   damaged values, known-only net trophies, the cap boundary, the farm stop
   and its reason, rows before the cycle, missing reads, the window and
   daemon commands, a bad `--trophy-stop`, settings round trip, plan sort by
   target and name, CLI sort and remove, unknown and missing brawlers, an
   empty sort, the daemon clean stop reason, the daemon stopping after a
   trophy stop, a plain exit still restarting, and the windowed settings row
   and Brawlers sort button.

## What we did not do

- **Push all 1k**: VANTA does not keep a full owned-brawler list with
  trophies, so it cannot queue every brawler under 1000 without guessing.
- **Automatic emulator start**: MuMu stays closed on the owner's PC while
  the crew works.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.
- **Cloud sync or a web UI**: VANTA stays local and sends nothing.

## Sources

- https://github.com/FelipeCagnin2007/borabrawl
- https://github.com/PylaAI/PylaAI
- https://github.com/as9p/brawlfarm
- https://github.com/myddxyz/brawlindustry
