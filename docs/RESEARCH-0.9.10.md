# Research for round 0.9.10

Date: 2026-12-23. Scope: what the farm still misses after 0.9.9.

Sources read: PylaAI's README, `stage_manager.py` and premium page (win-streak
targets, frozen screen restart after one minute, game mode recovery, Push All
1k, Brawl Stars API trophy autofill, daily wins presents and Buffies, emulator
delay test, five languages, AFK-teammate avoidance), Pyla-RL's README (farm
plan queue, Push All 1k, API trophy autofill, multi-instance, performance
profiles, F8 pause, feed recovery restarting scrcpy on frozen video, idle
dialog, update pill, Discord and Telegram remote), brawlfarm's README and
`docs/api.md` / `docs/install.md` / releases (session scheduler with breaks
through the day, alerts webhook / ntfy / healthchecks, emulator recycle by
memory, open emulator, local panel, stats CSV, Brawl Stars API), borabrawl /
Alyp's README (trophies and wins targets, per-brawler styles, phone battery,
YouTube live) and brawlindustry's README (Discord control, session stats,
trophy observer, star drop long press). VANTA's own code was read for the
farm plan, the live loop, the frame guard, the settings and the night daemon.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Win-streak targets | PylaAI has a win-streak mode: keep one brawler until it wins N matches in a row, then move to the next target. | The farm plan only had trophy targets (`bull=500`). A player who wanted a win run on a brawler had no target for it. |
| Farm hours | brawlfarm schedules sessions through the day instead of playing around the clock. | The night daemon started at logon and played around the clock; the only limits were the session limit, breaks and the trophy stop inside a run. |
| Frozen screen restart | PylaAI restarts Brawl Stars after a minute of frozen screen. | `SwitchingSource` switched scrcpy to adb png on black or frozen frames, and `reload_brawl` skipped the reload when the game process was alive in front. A stuck game process stayed frozen until the daemon saw two 180-second stalls. |

## What we implemented

1. **Win-streak targets** (`vanta/core/streaks.py`,
   `vanta/core/farmplan.py`, `vanta/core/farm.py`, `vanta/core/live.py`,
   `vanta/ui/pages/brawlers.py`, `vanta/core/plan_cli.py`): `STREAKS` holds
   off, 2, 3, 5 and 10. A plan row with `kind: streak` is written `bull=w3`
   in plan text and `--brawler-targets`; `parse_plan_text` reads `w3` and
   refuses `w1`, `w4`, `w0` and `wx`. `current_win_streak` reads ledger rows
   (dicts or objects): `win` and `victory` count, `loss` and `defeat` reset,
   a draw or unknown result is skipped. `FarmCycle` takes `streaks` and keeps
   a brawler until its current run reaches the target, then skips it; a loss
   resets the run and brings the brawler back. The Brawlers page gains a
   `streak` button that cycles the picked brawler's target; the plan note
   writes `Bull w3`, and `python -m vanta plan` prints `bull w3`.
2. **Farm hours** (`vanta/core/schedule.py`, `vanta/core/resources.py`,
   `vanta/ui/pages/settings.py`, `scripts/farm_daemon.py`): `WINDOWS` holds
   off, 22-06, 23-07, 00-08 and 01-09. `in_window` wraps midnight, `next_start`
   and `window_end` return epoch seconds, `seconds_left` returns the time to
   the window end. Settings (advanced) gains a `farm hours` row that cycles
   and saves `farm_hours`. The night daemon waits outside the window in
   one-minute chunks (the stop file still ends it) and inside the window it
   shortens `--live` to the time left, never under 60 seconds. `--once`
   outside the window logs and returns 0. Off is always on; the window Start
   button ignores it.
3. **Frozen screen restart** (`vanta/core/framehealth.py`,
   `vanta/core/live.py`): `FrozenScreen` starts a timer on a frozen reason
   and returns True after 60 seconds; any other reason or a good frame resets
   it. `reload_brawl` restarts Brawl Stars (`am force-stop`, then the hidden
   `monkey` launch) when the timer fires, records `reload_restart` and
   returns True. `LiveSession` gains `on_good_frame`, called on every good
   frame in the main loop and in the step capture.
4. **Tests** (`tests/test_round211.py`, 37 checks): the streak cycle and
   damaged values, `current_win_streak` over dicts and objects, plan
   normalise / text / summary / kind / set / next / reached / next_brawler /
   sort, bad streaks, `FarmCycle` skip, loss reset and finished plan, live
   target parsing and CLI refusal, window and daemon commands, plan CLI set /
   remove / export / import, schedule windows, midnight wrap, next start,
   window end and seconds left, settings round trip, daemon wait chunks,
   stop file, `--once` outside the window, `--live` seconds default and
   floor, `FrozenScreen` timer and reset, the good-frame hook, the bad-frame
   skip, the live route wiring, and the windowed Settings row, Brawlers
   streak button and plan note.

## What we did not do

- **Push all 1k**: VANTA does not keep a full owned-brawler list with
  trophies, so it cannot queue every brawler under 1000 without guessing.
- **Brawl Stars API trophy autofill**: needs an API token and network calls;
  VANTA stays local and reads the screen.
- **Daily wins presents and Buffies**: needs a reward calendar and OCR on
  daily screens; not enough evidence in the captures.
- **Emulator recycle by memory**: MuMu stays closed on the owner's PC while
  the crew works, and the daemon already restarts MuMu after two failures.
- **Discord / Telegram remote and webhooks**: network features outside the
  local-only rule.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.
- **AFK-teammate avoidance**: needs teammate state reads VANTA does not have.

## Sources

- https://github.com/PylaAI/PylaAI
- https://github.com/FelipeCagnin2007/borabrawl
- https://github.com/as9p/brawlfarm
- https://github.com/myddxyz/brawlindustry
- https://github.com/PylaAI/Pyla-RL
